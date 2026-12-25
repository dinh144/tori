package vn.tori.shop.feature.catalogue

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import vn.tori.shop.data.SizeFilter
import vn.tori.shop.data.api.BikeCard
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.Store
import vn.tori.shop.data.api.ToriApi
import vn.tori.shop.data.api.data
import vn.tori.shop.data.api.load
import vn.tori.shop.data.filterSizes
import vn.tori.shop.data.search

data class Filters(
    val category: String? = null,
    /** Every way makers write the chosen size; empty for all sizes. */
    val sizes: List<String> = emptyList(),
    val minPrice: Long? = null,
    val maxPrice: Long? = null,
    val inStock: Boolean = false,
    val store: String? = null,
    /** Typed words. The app looks for them in the list it has; it is not counted as a filter. */
    val query: String = "",
) {
    val swapped get() = minPrice != null && maxPrice != null && minPrice > maxPrice
    val count get() = listOf(category != null, sizes.isNotEmpty(), minPrice != null, maxPrice != null, inStock, store != null).count { it }
}

data class CatalogueState(
    val filters: Filters = Filters(),
    /** The bikes that match, in the server's order. */
    val bikes: Load<List<BikeCard>> = Load.Loading,
    /** Every bike of the shop, to know which filters have something to show. */
    val all: List<BikeCard> = emptyList(),
    val stores: List<Store> = emptyList(),
    /** Gear is grouped by kind, bikes by type. */
    val gear: Boolean = false,
) {
    /** The bikes that match, with the typed words too. */
    val shown: Load<List<BikeCard>> get() = if (bikes is Load.Ready) Load.Ready(search(bikes.data, filters.query)) else bikes

    /** The types that have a bike, as key and name; types the shop added itself come last. */
    val categories get() = all.associate { it.category to it.categoryName }.toList()
        .sortedBy { (key) -> categoryOrder.indexOf(key).takeIf { it >= 0 } ?: categoryOrder.size }

    fun sizeFilters(vi: Boolean): List<SizeFilter> =
        filterSizes(all.filter { filters.category == null || it.category == filters.category }.flatMap { it.sizes.orEmpty() }, vi)

    /** The server that lists sizes is also the first one that can filter by store. */
    val storeFilters get() = if (all.any { it.sizes != null }) stores else emptyList()
}

// The names of frontend/src/gear.tsx; change both together.
private val gearKinds = linkedMapOf(
    "accessory" to ("Phụ kiện" to "Accessories"),
    "helmet" to ("Mũ bảo hiểm" to "Helmets"),
    "wear" to ("Trang phục" to "Apparel"),
    "electronics" to ("Thiết bị điện tử" to "Electronics"),
    "part" to ("Phụ tùng" to "Parts"),
    "tool" to ("Dụng cụ" to "Tools"),
)

// The order of the wheel on the web: smallest to largest load.
private val categoryOrder = listOf("kids", "city", "road", "gravel", "mtb", "folding", "e-bike") + gearKinds.keys

class CatalogueViewModel(private val api: ToriApi, private val gear: Boolean = false) : ViewModel() {
    private val mutableState = MutableStateFlow(CatalogueState(gear = gear))
    val state: StateFlow<CatalogueState> = mutableState.asStateFlow()

    private var locale: String? = null
    private var job: Job? = null

    /** Safe to call on every composition: rotating the phone does not load the same list again. */
    fun show(locale: String) {
        if (locale == this.locale) return
        this.locale = locale
        mutableState.update { it.copy(all = emptyList()) }
        reload()
    }

    fun filter(filters: Filters) {
        val old = mutableState.value.filters
        mutableState.update { it.copy(filters = filters) }
        if (old == filters.copy(query = old.query)) return
        val typing = old.minPrice != filters.minPrice || old.maxPrice != filters.maxPrice
        reload(if (typing) 400 else 0)
    }

    fun reload(pause: Long = 0) {
        val locale = locale ?: return
        val filters = mutableState.value.filters
        job?.cancel()
        mutableState.update { it.copy(bikes = Load.Loading) }
        if (filters.swapped) return
        job = viewModelScope.launch {
            delay(pause)
            if (mutableState.value.all.isEmpty()) {
                val all = load { ask(locale, Filters(), null) }
                mutableState.update { it.copy(all = all.data.orEmpty()) }
                if (all is Load.Failed) {
                    mutableState.update { it.copy(bikes = all) }
                    return@launch
                }
            }
            val bikes = if (filters.count == 0) Load.Ready(mutableState.value.all) else load { matching(locale, filters) }
            mutableState.update { it.copy(bikes = bikes) }
            if (mutableState.value.stores.isEmpty()) {
                // Without the stores only their filter is missing.
                val stores = load { api.stores() }.data.orEmpty()
                mutableState.update { it.copy(stores = stores) }
            }
        }
    }

    private suspend fun matching(locale: String, filters: Filters): List<BikeCard> = coroutineScope {
        filters.sizes.ifEmpty { listOf(null) }.map { size ->
            async { ask(locale, filters, size) }
        }.awaitAll().flatten().distinctBy { it.slug }
    }

    private suspend fun ask(locale: String, filters: Filters, size: String?): List<BikeCard> {
        val inStock = if (filters.inStock) true else null
        if (!gear) return api.bikes(locale, filters.category, size, filters.minPrice, filters.maxPrice, inStock, filters.store)
        return coroutineScope {
            gearKinds.filterKeys { filters.category == null || it == filters.category }.map { (kind, names) ->
                async {
                    api.products(locale, kind, size, filters.minPrice, filters.maxPrice, inStock, filters.store)
                        .map { it.copy(category = kind, categoryName = if (locale == "vi") names.first else names.second) }
                }
            }.awaitAll().flatten()
        }
    }
}
