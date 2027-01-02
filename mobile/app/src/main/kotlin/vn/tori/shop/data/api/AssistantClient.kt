package vn.tori.shop.data.api

import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.awaitCancellation
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.IOException
import java.util.concurrent.TimeUnit

@Serializable
data class ChatAsk(
    val message: String,
    val locale: String,
    @SerialName("product_ids") val productIds: List<String> = emptyList(),
    val viewing: String? = null,
)

@Serializable
data class AssistantStatusData(
    val stage: String? = null,
    val sources: List<String> = emptyList(),
    val tool: String? = null,
)

@Serializable
data class AssistantCard(
    val slug: String,
    val kind: String,
    val category: String,
    val name: String,
    @SerialName("poster_path") val posterPath: String? = null,
    @SerialName("from_price_vnd") val fromPriceVnd: Long? = null,
    val available: Int? = null,
)

@Serializable
data class AssistantCardsData(
    val items: List<AssistantCard> = emptyList(),
    val comparison: Boolean = false,
)

@Serializable
data class AssistantProposal(
    val slug: String = "",
    val id: String,
    val sku: String,
    val name: String = "",
    val options: Map<String, String> = emptyMap(),
    @SerialName("unit_vnd") val unitVnd: Long,
    val quantity: Int,
    @SerialName("previous_quantity") val previousQuantity: Int = 0,
    @SerialName("expires_at") val expiresAt: String,
)

@Serializable
data class AssistantNoticeData(
    val code: String,
    val reason: String? = null,
)

@Serializable
data class AssistantDoneData(
    val mode: String,
    @SerialName("product_ids") val productIds: List<String> = emptyList(),
    val sources: List<String> = emptyList(),
    @SerialName("turn_id") val turnId: String,
    @SerialName("answer_matched") val answerMatched: Boolean = false,
)

sealed interface AssistantEvent {
    data class Status(val data: AssistantStatusData) : AssistantEvent
    data class Text(val text: String) : AssistantEvent
    data class Cards(val data: AssistantCardsData) : AssistantEvent
    data class Proposal(val data: AssistantProposal) : AssistantEvent
    data class Notice(val data: AssistantNoticeData) : AssistantEvent
    data class Done(val data: AssistantDoneData) : AssistantEvent
}

class AssistantStreamException(val code: String) : Exception(code)

class AssistantClient(private val origin: String, client: OkHttpClient, private val session: Session? = null) {
    private val streamClient = client.newBuilder().readTimeout(30, TimeUnit.SECONDS).build()
    private val sseJson = Json { ignoreUnknownKeys = true }

    suspend fun stream(ask: ChatAsk, onEvent: suspend (AssistantEvent) -> Unit) {
        val body = sseJson.encodeToString(ask).toRequestBody("application/json; charset=utf-8".toMediaType())
        val request = Request.Builder()
            .url("${origin.trimEnd('/')}/api/chat/stream")
            .header("Accept", "text/event-stream")
            .post(body)
            .build()
        val stamped = session?.stamp(request) ?: request
        withContext(Dispatchers.IO) { readStream(stamped, onEvent) }
    }

    private suspend fun readStream(request: Request, onEvent: suspend (AssistantEvent) -> Unit): Unit = coroutineScope {
        val call = streamClient.newCall(request)
        val canceller = launch {
            try {
                awaitCancellation()
            } finally {
                call.cancel()
            }
        }
        try {
            call.execute().use { response ->
                if (!response.isSuccessful) {
                    val errorBody = response.body.string()
                    currentCoroutineContext().ensureActive()
                    if (response.code == 409 && isBotPaused(errorBody)) {
                        throw AssistantStreamException("bot_paused")
                    }
                    throw AssistantStreamException(if (response.code == 429) "too_many" else "assistant_unavailable")
                }
                val contentType = response.header("Content-Type").orEmpty()
                if (!contentType.startsWith("text/event-stream", ignoreCase = true)) {
                    throw AssistantStreamException("expected_event_stream")
                }
                val source = response.body.source()
                var eventName: String? = null
                val dataLines = mutableListOf<String>()
                var finished = false
                suspend fun flush() {
                    val name = eventName
                    val raw = dataLines.joinToString("\n")
                    eventName = null
                    dataLines.clear()
                    if (name == "error") throw AssistantStreamException("assistant_error")
                    if (name == null || raw.isEmpty()) return
                    val event = parseEvent(name, raw) ?: return
                    onEvent(event)
                    if (event is AssistantEvent.Done) finished = true
                }
                while (!finished && currentCoroutineContext().isActive) {
                    val line = source.readUtf8Line() ?: break
                    when {
                        line.isEmpty() -> flush()
                        line.startsWith("event:") -> eventName = line.removePrefix("event:").trim()
                        line.startsWith("data:") -> dataLines += line.removePrefix("data:").removePrefix(" ")
                    }
                }
                currentCoroutineContext().ensureActive()
                if (!finished && (eventName != null || dataLines.isNotEmpty())) flush()
                currentCoroutineContext().ensureActive()
                if (!finished) throw AssistantStreamException("assistant_interrupted")
            }
        } catch (error: CancellationException) {
            throw error
        } catch (error: AssistantStreamException) {
            currentCoroutineContext().ensureActive()
            throw error
        } catch (_: IOException) {
            currentCoroutineContext().ensureActive()
            throw AssistantStreamException("offline")
        } catch (_: SerializationException) {
            currentCoroutineContext().ensureActive()
            throw AssistantStreamException("assistant_unavailable")
        } finally {
            canceller.cancel()
        }
    }

    private fun isBotPaused(raw: String): Boolean = try {
        val obj = sseJson.parseToJsonElement(raw) as? JsonObject
        (obj?.get("detail") as? JsonPrimitive)?.content == "bot_paused"
    } catch (_: SerializationException) {
        false
    }

    private fun parseEvent(name: String, raw: String): AssistantEvent? = when (name) {
        "status" -> AssistantEvent.Status(sseJson.decodeFromString(raw))
        "text" -> AssistantEvent.Text(sseJson.decodeFromString<String>(raw))
        "cards" -> AssistantEvent.Cards(sseJson.decodeFromString(raw))
        "proposal" -> AssistantEvent.Proposal(sseJson.decodeFromString(raw))
        "notice" -> AssistantEvent.Notice(sseJson.decodeFromString(raw))
        "done" -> AssistantEvent.Done(sseJson.decodeFromString(raw))
        else -> null
    }
}
