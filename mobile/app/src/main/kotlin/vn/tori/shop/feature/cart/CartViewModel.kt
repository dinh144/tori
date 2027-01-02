package vn.tori.shop.feature.cart

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import vn.tori.shop.data.api.BikeCard
import vn.tori.shop.data.api.Cart
import vn.tori.shop.data.api.CartEdit
import vn.tori.shop.data.api.CartServiceEdit
import vn.tori.shop.data.api.CartVersion
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.LoadError
import vn.tori.shop.data.api.Service
import vn.tori.shop.data.api.Session
import vn.tori.shop.data.api.ToriApi
import vn.tori.shop.data.api.data
import vn.tori.shop.data.api.load
import vn.tori.shop.data.instantOf

/** The server takes at most this many of one item. */
const val MAX_QUANTITY = 10

/** [refused]: the shop said no by a rule, so the cart is as it was. After any other failure nobody knows. */
enum class CartNotice(val refused: Boolean = false) {
    OFFLINE, BUSY, ERROR, COOKIE, SIGN_IN, CHANGED(true), STOCK(true), PRICE(true), FULL(true), LIMIT(true)
}

data class CartState(
    /** Null until the shop has answered, and again when an edit may or may not have arrived. */
    val cart: Cart? = null,
    val busy: Boolean = false,
    val notice: CartNotice? = null,
    /** The item of the last "Add to cart", whose page shows how it went. */
    val adding: String? = null,
    /** Photo and price source of each product by its slug; the cart itself does not carry them. */
    val cards: Map<String, BikeCard> = emptyMap(),
    /** Workshop services by their code. */
    val services: Map<String, Service> = emptyMap(),
)

internal fun Cart?.includesAppointment(storeId: Int, startsAt: String, service: String): Boolean {
    val start = instantOf(startsAt) ?: return false
    return this?.services.orEmpty().any { it.storeId == storeId && it.service == service && instantOf(it.startsAt) == start }
}

/** The rules of frontend/src/cart.tsx: one change at a time, and the server's answer is the cart. */
class CartViewModel(private val api: ToriApi, private val session: Session = Session()) : ViewModel() {
    private val mutableState = MutableStateFlow(CartState())
    val state: StateFlow<CartState> = mutableState.asStateFlow()

    private var job: Job? = null
    private var cardsJob: Job? = null
    private var cardsLocale: String? = null

    /** The cart as it is now. A change under way goes first. */
    fun refresh() = run(null)

    /** Somebody signed in or out: what is on the screen or on its way belongs to somebody else. */
    fun restart() {
        job?.cancel()
        mutableState.update { CartState(cards = it.cards) }
        refresh()
    }

    fun add(sku: String) {
        if (state.value.busy) return
        val present = state.value.cart?.lines?.find { it.sku == sku }?.quantity ?: 0
        if (present >= MAX_QUANTITY) {
            mutableState.update { it.copy(adding = sku, notice = CartNotice.LIMIT) }
            return
        }
        run(sku) { cart ->
            val quantity = cart.lines.find { it.sku == sku }?.quantity ?: 0
            api.setCartLine(sku, CartEdit(cart.checkoutId, cart.revision, quantity + 1))
        }
    }

    fun setQuantity(sku: String, quantity: Int) = run(null) { cart ->
        if (quantity == 0) api.removeCartLine(sku, cart.checkoutId, cart.revision)
        else api.setCartLine(sku, CartEdit(cart.checkoutId, cart.revision, quantity))
    }

    fun removeService(id: String) = run(null) { cart ->
        api.removeCartService(id, CartVersion(cart.checkoutId, cart.revision))
    }

    fun addService(storeId: Int, startsAt: String, service: String, onAdded: () -> Unit = {}) {
        run(service, onSuccess = {
            if (state.value.cart.includesAppointment(storeId, startsAt, service)) onAdded()
            else mutableState.update { it.copy(notice = CartNotice.ERROR) }
        }) { cart ->
            if (cart.includesAppointment(storeId, startsAt, service)) cart
            else api.addCartService(CartServiceEdit(cart.checkoutId, cart.revision, service, storeId, startsAt))
        }
    }

    fun loadCards(locale: String) {
        if (locale == cardsLocale) return
        cardsLocale = locale
        cardsJob?.cancel()
        cardsJob = viewModelScope.launch {
            val cards = load {
                buildList {
                    do {
                        val page = api.products(locale, offset = size)
                        addAll(page)
                    } while (page.size == 100)
                }
            }.data
            // Without them only the photos are missing; the next visit asks again.
            if (cards == null) cardsLocale = null
            else mutableState.update { it.copy(cards = cards.associateBy(BikeCard::slug)) }
        }
    }

    private fun run(adding: String?, onSuccess: () -> Unit = {}, edit: (suspend (Cart) -> Cart)? = null) {
        if (state.value.busy) return
        mutableState.update { it.copy(busy = true, notice = null, adding = adding) }
        job = session.launch(viewModelScope) {
            val before = state.value.cart.takeIf { edit != null }?.let { Load.Ready(it) } ?: load { api.cart() }
            val after = if (edit != null && before is Load.Ready) load { edit(before.data) } else before
            val editNotice = (after as? Load.Failed)?.let(::notice)
            val checked = if (editNotice?.refused == true) load { api.cart() } else after
            val cart = checked.data
            val notice = (checked as? Load.Failed)?.let(::notice) ?: editNotice
            mutableState.update { it.copy(cart = cart, busy = false, notice = notice) }
            if (after is Load.Ready && notice == null) onSuccess()
            if (cart?.services.isNullOrEmpty() || state.value.services.isNotEmpty()) return@launch
            // Without an answer the page says "Workshop services" in their place.
            load { api.services() }.data?.let { all -> mutableState.update { it.copy(services = all.services.associateBy(Service::code)) } }
        }
    }

    private fun notice(failed: Load.Failed) = when (failed.code) {
        "cart_changed" -> CartNotice.CHANGED
        "stock_unavailable" -> CartNotice.STOCK
        "price_unverified" -> CartNotice.PRICE
        "cart_full" -> CartNotice.FULL
        else -> when (failed.error) {
            LoadError.OFFLINE -> CartNotice.OFFLINE
            LoadError.BUSY -> CartNotice.BUSY
            LoadError.SIGN_IN -> CartNotice.SIGN_IN
            LoadError.COOKIE -> CartNotice.COOKIE
            LoadError.MISSING, LoadError.SERVER -> CartNotice.ERROR
        }
    }
}
