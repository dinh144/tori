package vn.tori.shop.data.api

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.runInterruptible
import okhttp3.ResponseBody
import java.io.EOFException

/** What the assistant sends while it answers, one after the other; the events of frontend/src/assistant-stream.ts. */
sealed interface ChatEvent {
    /** A whole sentence. One that ends a line keeps its line end. */
    data class Said(val sentence: String) : ChatEvent
    data class Goods(val cards: List<ChatCard>) : ChatEvent
    data class Offered(val offer: Offer) : ChatEvent
    data class Noticed(val code: String) : ChatEvent
    data class Done(val productIds: List<String>) : ChatEvent
}

/** Reads until the answer is complete; an end before that is a lost connection. Events of a newer server are skipped. */
suspend fun ResponseBody.readChat(show: (ChatEvent) -> Unit) = use { body ->
    val lines = body.source()
    var name = ""
    var data = ""
    while (true) {
        val line = runInterruptible(Dispatchers.IO) { lines.readUtf8Line() } ?: throw EOFException()
        when {
            line.startsWith("event:") -> name = line.removePrefix("event:").trim()
            line.startsWith("data:") -> data += line.removePrefix("data:")
            line.isEmpty() -> {
                val event = chatEvent(name, data)
                name = ""
                data = ""
                if (event != null) show(event)
                if (event is ChatEvent.Done) return@use
            }
        }
    }
}

private fun chatEvent(name: String, data: String): ChatEvent? = when (name) {
    "text" -> ChatEvent.Said(json.decodeFromString(data))
    "cards" -> ChatEvent.Goods(json.decodeFromString<ChatCards>(data).items)
    "proposal" -> ChatEvent.Offered(json.decodeFromString(data))
    "notice" -> ChatEvent.Noticed(json.decodeFromString<ChatNotice>(data).code)
    "done" -> ChatEvent.Done(json.decodeFromString<ChatDone>(data).productIds)
    else -> null
}
