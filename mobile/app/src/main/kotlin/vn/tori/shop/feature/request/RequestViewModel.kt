package vn.tori.shop.feature.request

import androidx.lifecycle.SavedStateHandle
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.RequestBody.Companion.toRequestBody
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.LoadError
import vn.tori.shop.data.api.OrderDetail
import vn.tori.shop.data.api.ReturnAsk
import vn.tori.shop.data.api.Session
import vn.tori.shop.data.api.ToriApi
import vn.tori.shop.data.api.UnitWarranty
import vn.tori.shop.data.api.WarrantyAsk
import vn.tori.shop.data.api.data
import vn.tori.shop.data.api.load
import java.util.UUID

/** What a customer can ask for. [issue] is the server's word for a kind of return; a repair under warranty is no return. */
enum class Ask(val issue: String?) { WARRANTY(null), FAULTY("faulty"), WRONG("wrong"), WRONG_FIT("wrong_fit"), CHANGE_OF_MIND("change_of_mind") }

/** How the last request went. After [UNSURE] nobody knows whether it arrived; the same request can be sent again. */
enum class Outcome { SENT, REFUSED, UNSURE, PHOTO_BAD, PHOTO_LIMIT, PHOTO_FAILED }

const val MAX_PHOTOS = 3
private const val TEXT = "text"

data class RequestState(
    val order: Load<OrderDetail> = Load.Loading,
    val warranty: List<UnitWarranty> = emptyList(),
    val ask: Ask? = null,
    val unitId: String? = null,
    val text: String = "",
    val photos: List<String> = emptyList(),
    val busy: Boolean = false,
    val outcome: Outcome? = null,
) {
    /** The items that can be asked about in this way, by the server's own rules. */
    fun units(ask: Ask): List<String> = when (ask) {
        Ask.WARRANTY -> warranty.filter { it.canRequest }.map { it.unitId }
        else -> order.data?.aftercare?.returnable.orEmpty().filter { ask != Ask.CHANGE_OF_MIND || it.changeOfMind }.map { it.unitId }
    }

    val asks get() = Ask.entries.filter { units(it).isNotEmpty() }
}

/** [saved] keeps the typed words when Android closes the app. [read] turns the address of a chosen photo into a small JPEG, or null when it is no picture. */
class RequestViewModel(
    private val api: ToriApi,
    private val orderId: String,
    private val saved: SavedStateHandle,
    private val session: Session = Session(),
    private val read: suspend (photo: String) -> ByteArray?,
) : ViewModel() {
    private val mutableState = MutableStateFlow(RequestState(text = saved[TEXT] ?: ""))
    val state: StateFlow<RequestState> = mutableState.asStateFlow()

    private var job: Job? = null

    /** The names the server gave to photos that arrived; the next try does not send them again. */
    private val uploaded = mutableMapOf<String, String>()

    /** The last request with its key: the same request again never makes a second one. */
    private var sent: Pair<Any, String>? = null

    init {
        session.onChange(viewModelScope) {
            job?.cancel()
            sent = null
            uploaded.clear()
            saved.remove<String>(TEXT)
            mutableState.value = RequestState(order = Load.Failed(LoadError.SIGN_IN))
        }
        refresh()
    }

    fun refresh() {
        job?.cancel()
        mutableState.update { it.copy(order = Load.Loading, outcome = null) }
        job = session.launch(viewModelScope) { reload() }
    }

    private suspend fun reload() {
        val order = load { api.order(orderId) }
        val warranty = if (order is Load.Ready) load { api.warranty(orderId) } else Load.Loading
        mutableState.update { it.copy(order = if (warranty is Load.Failed) warranty else order, warranty = warranty.data.orEmpty()) }
    }

    fun choose(ask: Ask) = mutableState.update { old ->
        val units = old.units(ask)
        old.copy(ask = ask, unitId = old.unitId.takeIf { it in units } ?: units.singleOrNull(), outcome = null)
    }

    fun chooseUnit(id: String) = mutableState.update { it.copy(unitId = id, outcome = null) }

    fun updateText(text: String) {
        val kept = text.take(1000)
        saved[TEXT] = kept
        mutableState.update { it.copy(text = kept) }
    }

    fun setPhotos(photos: List<String>) = mutableState.update { it.copy(photos = photos.take(MAX_PHOTOS), outcome = null) }

    fun send(text: String) {
        val now = state.value
        val ask = now.ask ?: return
        val unit = now.unitId ?: return
        val order = now.order.data ?: return
        if (now.busy || text.isBlank()) return
        mutableState.update { it.copy(busy = true, outcome = null) }
        job = session.launch(viewModelScope) {
            val photos = if (ask == Ask.FAULTY) now.photos else emptyList()
            val failed = photos.firstNotNullOfOrNull { upload(it) }
            if (failed != null) {
                mutableState.update { it.copy(busy = false, outcome = failed) }
                return@launch
            }
            val body: Any = if (ask.issue == null) WarrantyAsk(unit, text.trim())
            else ReturnAsk(order.revision, listOf(unit), text.trim(), ask.issue, photos.map(uploaded::getValue).ifEmpty { null })
            val key = sent?.takeIf { it.first == body }?.second ?: UUID.randomUUID().toString()
            sent = body to key
            val answer = load { if (body is ReturnAsk) api.askReturn(orderId, key, body) else api.askWarranty(orderId, key, body as WarrantyAsk) }
            if (answer is Load.Failed && !answer.refused) {
                mutableState.update { it.copy(busy = false, outcome = Outcome.UNSURE) }
                return@launch
            }
            if (answer is Load.Ready) updateText("")
            // Either way the order is another one now.
            reload()
            mutableState.update {
                it.copy(busy = false, ask = null, unitId = null, photos = emptyList(), outcome = if (answer is Load.Ready) Outcome.SENT else Outcome.REFUSED)
            }
        }
    }

    private suspend fun upload(photo: String): Outcome? {
        if (photo in uploaded) return null
        val picture = read(photo)
        Session.checkReply()
        if (picture == null) return Outcome.PHOTO_BAD
        return when (val answer = load { api.sendPhoto(orderId, picture.toRequestBody("application/octet-stream".toMediaType())) }) {
            is Load.Ready -> null.also { uploaded[photo] = answer.data.id }
            is Load.Failed -> when {
                answer.error == LoadError.BUSY -> Outcome.PHOTO_LIMIT
                answer.status in setOf(413, 415, 422) -> Outcome.PHOTO_BAD
                else -> Outcome.PHOTO_FAILED
            }
            Load.Loading -> null
        }
    }
}
