package vn.tori.shop.feature.account

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import vn.tori.shop.data.api.Deliveries
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.LoadError
import vn.tori.shop.data.api.OrderDetail
import vn.tori.shop.data.api.Shipment
import vn.tori.shop.data.api.Store
import vn.tori.shop.data.api.Session
import vn.tori.shop.data.api.ToriApi
import vn.tori.shop.data.api.UnitWarranty
import vn.tori.shop.data.api.data
import vn.tori.shop.data.api.load

data class OrderState(
    val order: Load<OrderDetail> = Load.Loading,
    val pickupStore: Store? = null,
    val deliveries: Deliveries? = null,
    /** The last question about the parcels got no answer. */
    val deliveriesLate: Boolean = false,
    val warranty: Load<List<UnitWarranty>> = Load.Loading,
    /** Asking again while the last answer is still on the page. */
    val refreshing: Boolean = false,
    /** Why the page still shows an older answer. */
    val problem: LoadError? = null,
    /** Known only when the order names one. */
    val stores: List<Store> = emptyList(),
)

/** The parcel has left, so the shop knows where it is. */
val Shipment.hasLeft get() = status in setOf("shipped", "delivered", "returning", "returned")

class OrderViewModel(private val api: ToriApi, private val id: String, private val session: Session = Session()) : ViewModel() {
    private val mutableState = MutableStateFlow(OrderState())
    val state: StateFlow<OrderState> = mutableState.asStateFlow()

    private var job: Job? = null

    init {
        session.onChange(viewModelScope) {
            job?.cancel()
            mutableState.value = OrderState(order = Load.Failed(LoadError.SIGN_IN))
        }
    }

    fun refresh() {
        job?.cancel()
        mutableState.update { it.copy(order = if (it.order is Load.Failed) Load.Loading else it.order, refreshing = true, problem = null) }
        job = session.launch(viewModelScope) {
            val order = load { api.order(id) }
            if (order is Load.Failed && order.error == LoadError.SIGN_IN) {
                mutableState.value = OrderState(order = order)
                return@launch
            }
            if (order is Load.Failed && order.error != LoadError.MISSING && state.value.order.data != null) {
                mutableState.update { it.copy(refreshing = false, problem = order.error) }
                return@launch
            }
            mutableState.update { it.copy(order = order, refreshing = false) }
            if (order !is Load.Ready) return@launch
            val warranty = load { api.warranty(id) }
            if (warranty is Load.Failed && warranty.error == LoadError.SIGN_IN) {
                mutableState.value = OrderState(order = warranty)
                return@launch
            }
            mutableState.update { if (warranty is Load.Failed && it.warranty.data != null) it else it.copy(warranty = warranty) }
            val storeId = order.data.pickupStoreId
            if (storeId == null && order.data.aftercare.claims.none { it.status == "approved" }) return@launch
            // Without the stores only their names are missing.
            val stores = load { api.stores() }.data ?: return@launch
            mutableState.update { it.copy(stores = stores, pickupStore = stores.find { store -> store.id == storeId }) }
        }
    }

    /**
     * Asks where the parcels are for as long as it runs, by the rules of frontend/src/delivery-trip.tsx:
     * every 15 seconds while one is under way, every minute after a missed visit.
     */
    suspend fun follow() = session.run { followCurrent() }

    private suspend fun followCurrent() {
        while (true) {
            val answer = load { api.trips(id) }
            if (answer is Load.Failed && answer.error == LoadError.SIGN_IN) {
                mutableState.value = OrderState(order = answer)
                return
            }
            val before = state.value.deliveries
            mutableState.update { it.copy(deliveries = answer.data ?: it.deliveries, deliveriesLate = answer is Load.Failed) }
            var pause = 15_000L
            if (answer is Load.Ready) {
                // Staff delivered a parcel or missed the customer: the rest of the page has to say so too.
                if (before != null && outcome(before) != outcome(answer.data)) refresh()
                val sent = answer.data.deliveries.filter { it.status == "shipped" }
                if (sent.isEmpty()) return
                if (sent.all { it.trip.failedAt != null }) pause = 60_000L
            }
            delay(pause)
        }
    }

    private fun outcome(seen: Deliveries) = seen.deliveries.map { it.shipmentId to it.status to it.trip.failedAt }
}
