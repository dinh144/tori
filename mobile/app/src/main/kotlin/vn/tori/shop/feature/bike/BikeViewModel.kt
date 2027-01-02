package vn.tori.shop.feature.bike

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import vn.tori.shop.data.DeliveryOffer
import vn.tori.shop.data.Nearby
import vn.tori.shop.data.api.BikeDetail
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.ToriApi
import vn.tori.shop.data.api.Variant
import vn.tori.shop.data.api.data
import vn.tori.shop.data.api.load
import vn.tori.shop.data.chooseVariant
import vn.tori.shop.data.deliveryOffer
import vn.tori.shop.data.firstVariant
import vn.tori.shop.data.nearby

/** The buyer picked [picked], which does not exist in [lost]; the page went to [now] instead. */
data class Moved(val picked: String, val lost: String, val now: String?)

data class BikeState(
    val bike: Load<BikeDetail> = Load.Loading,
    val variant: Variant? = null,
    val moved: Moved? = null,
    val nearby: Load<Nearby> = Load.Loading,
    val gear: Boolean = false,
    val deliveryArea: String? = null,
    val delivery: Load<DeliveryOffer?>? = null,
)

class BikeViewModel(private val api: ToriApi, private val slug: String, private val gear: Boolean = false) : ViewModel() {
    private val mutableState = MutableStateFlow(BikeState(gear = gear))
    val state: StateFlow<BikeState> = mutableState.asStateFlow()

    private var locale: String? = null
    private var bikeJob: Job? = null
    private var nearbyJob: Job? = null
    private var deliveryJob: Job? = null

    /** Called each time the page opens: price and stock are asked again, the chosen variant stays. */
    fun show(locale: String) {
        if (locale != this.locale || state.value.bike is Load.Failed) mutableState.update { it.copy(bike = Load.Loading) }
        this.locale = locale
        bikeJob?.cancel()
        bikeJob = viewModelScope.launch {
            val bike = load { if (gear) api.product(slug, locale) else api.bike(slug, locale) }
            mutableState.update { old ->
                val variants = bike.data?.variants.orEmpty()
                old.copy(bike = bike, variant = variants.find { it.sku == old.variant?.sku } ?: bike.data?.let(::firstVariant), delivery = null)
            }
            if (bike is Load.Ready) loadNearby()
        }
    }

    fun choose(key: String, value: String) {
        val old = state.value.variant ?: return
        val next = chooseVariant(state.value.bike.data?.variants.orEmpty(), old, key, value)
        if (next.sku == old.sku) return
        val lost = old.options.keys.find { it != key && next.options[it] != old.options[it] }
        mutableState.update { it.copy(variant = next, moved = lost?.let { name -> Moved(value, old.options.getValue(name), next.options[name]) }, delivery = null) }
        loadNearby()
    }

    fun loadNearby() {
        val sku = state.value.variant?.sku ?: return
        nearbyJob?.cancel()
        deliveryJob?.cancel()
        mutableState.update { it.copy(nearby = Load.Loading, delivery = null) }
        nearbyJob = viewModelScope.launch {
            val nearby = load { nearby(api, sku, bike = !gear, locale = locale ?: "vi") }
            mutableState.update { it.copy(nearby = nearby) }
            state.value.deliveryArea?.let(::chooseDeliveryArea)
        }
    }

    fun chooseDeliveryArea(locality: String) {
        val current = state.value
        if (locality !in current.nearby.data?.areas.orEmpty()) return
        val variant = current.variant ?: return
        if (!variant.purchasable || variant.pickupOnly) return
        deliveryJob?.cancel()
        mutableState.update { it.copy(deliveryArea = locality, delivery = Load.Loading) }
        deliveryJob = viewModelScope.launch {
            val offer = load { deliveryOffer(api, variant.sku, locality) }
            mutableState.update { it.copy(delivery = offer) }
        }
    }
}
