package vn.tori.shop.feature.catalogue

import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.InputChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import vn.tori.shop.R
import vn.tori.shop.data.api.BikeCard
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.Store
import vn.tori.shop.data.api.data
import vn.tori.shop.data.sizeRange
import vn.tori.shop.ui.common.CardPhoto
import vn.tori.shop.ui.common.Choice
import vn.tori.shop.ui.common.ErrorWithRetry
import vn.tori.shop.ui.common.Loading
import vn.tori.shop.ui.common.RateCredit
import vn.tori.shop.ui.common.formatVnd
import vn.tori.shop.ui.common.isVietnamese
import vn.tori.shop.ui.common.PageTitle
import vn.tori.shop.ui.common.pageBar
import vn.tori.shop.ui.common.priceText

/** The server reads at most this many letters of a search. */
private const val MAX_QUERY = 80

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun CatalogueScreen(
    state: CatalogueState,
    onFilter: (Filters) -> Unit,
    onRetry: () -> Unit,
    onSwitchLanguage: () -> Unit,
    onOpen: (BikeCard) -> Unit,
    onAsk: () -> Unit,
    onSearchOther: () -> Unit,
    onOpen3dSample: ((model: String, name: String) -> Unit)?,
) {
    var sheet by rememberSaveable { mutableStateOf(false) }
    Scaffold(
        topBar = {
            TopAppBar(
                title = { PageTitle(stringResource(if (state.gear) R.string.gear else R.string.bikes)) },
                actions = {
                    if (false) TextButton(onAsk) { Text(stringResource(R.string.chat_ask)) }
                    TextButton(onSwitchLanguage) { Text(stringResource(R.string.other_language)) }
                },
                colors = pageBar(),
            )
        },
    ) { padding ->
        when (val bikes = state.bikes) {
            is Load.Failed -> ErrorWithRetry(bikes.error, onRetry, Modifier.padding(padding))
            else -> LazyVerticalGrid(
                // Two in a row on a phone; one when the reader asks for much larger text.
                GridCells.Adaptive(minSize = 156.dp * LocalDensity.current.fontScale.coerceAtLeast(1f)),
                Modifier.fillMaxSize(),
                contentPadding = PaddingValues(16.dp, padding.calculateTopPadding(), 16.dp, padding.calculateBottomPadding() + 16.dp),
                horizontalArrangement = Arrangement.spacedBy(12.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                item(span = { GridItemSpan(maxLineSpan) }) { FilterBar(state, onFilter, onOpenSheet = { sheet = true }, onOpen3dSample) }
                if (bikes is Load.Loading && !state.filters.swapped) {
                    item(span = { GridItemSpan(maxLineSpan) }) { Box(Modifier.padding(48.dp), Alignment.Center) { Loading() } }
                }
                if (false && state.filters.query.isNotBlank()) {
                    item(span = { GridItemSpan(maxLineSpan) }) {
                        OutlinedButton(onSearchOther) {
                            Text(stringResource(R.string.search_other, stringResource(if (state.gear) R.string.bikes else R.string.gear)))
                        }
                    }
                }
                items(bikes.data.orEmpty(), key = { it.slug }) { bike ->
                    BikeTile(bike, state.gear, state.stores.find { it.code == state.filters.store }) { onOpen(bike) }
                }
                item(span = { GridItemSpan(maxLineSpan) }) { RateCredit(bikes.data?.firstOrNull()?.usdRate) }
            }
        }
    }
    if (sheet) FilterSheet(state, onFilter, onClose = { sheet = false })
}

/** The four pilot models on the shop's site. No product uses them, so only testers see this menu. */
@Composable
private fun Samples(categories: List<Pair<String, String>>, onOpen: (model: String, name: String) -> Unit) {
    var open by remember { mutableStateOf(false) }
    Box {
        TextButton({ open = true }) { Text(stringResource(R.string.bike_3d_sample)) }
        DropdownMenu(open, { open = false }) {
            categories.filter { (key) -> key in setOf("city", "road", "gravel", "mtb") }.forEach { (key, name) ->
                DropdownMenuItem({ Text(name) }, { open = false; onOpen("/pilot/$key.glb", name) })
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun FilterBar(
    state: CatalogueState,
    onFilter: (Filters) -> Unit,
    onOpenSheet: () -> Unit,
    onOpen3dSample: ((model: String, name: String) -> Unit)?,
) {
    val filters = state.filters
    val vi = isVietnamese()
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        val query = filters.query
        val clear = stringResource(R.string.search_clear)
        OutlinedTextField(
            value = query,
            onValueChange = { onFilter(filters.copy(query = it.take(MAX_QUERY))) },
            modifier = Modifier.fillMaxWidth(),
            label = { Text(stringResource(R.string.search)) },
            trailingIcon = if (query.isEmpty()) null else ({
                TextButton({ onFilter(filters.copy(query = "")) }) { Text("×", Modifier.semantics { contentDescription = clear }) }
            }),
            keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
            singleLine = true,
            shape = MaterialTheme.shapes.extraLarge,
        )
        Row(
            Modifier.horizontalScroll(rememberScrollState()).selectableGroup(),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            // A size of another type would only give an empty list, so it goes with the type.
            fun pick(category: String?) = onFilter(filters.copy(category = category, sizes = emptyList()))
            Choice(stringResource(R.string.all), filters.category == null, { pick(null) })
            state.categories.forEach { (key, name) ->
                Choice(name, filters.category == key, { pick(key.takeIf { it != filters.category }) })
            }
        }
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), itemVerticalAlignment = Alignment.CenterVertically) {
            OutlinedButton(onOpenSheet) {
                Text(stringResource(R.string.filters) + if (filters.count > 0) " (${filters.count})" else "")
            }
            if (false) SortMenu(filters.sort) { onFilter(filters.copy(sort = it)) }
            val status = when (val bikes = state.bikes) {
                is Load.Ready -> if (bikes.data.isEmpty()) {
                    stringResource(R.string.bikes_none_match)
                } else {
                    pluralStringResource(if (state.gear) R.plurals.products_count else R.plurals.bikes_count, bikes.data.size, bikes.data.size)
                }
                else -> if (filters.swapped) stringResource(R.string.price_swapped) else ""
            }
            Text(status, Modifier.semantics { liveRegion = LiveRegionMode.Polite })
            onOpen3dSample?.let { Samples(state.categories, it) }
        }
        if (filters.count > 0) {
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                state.categories.find { it.first == filters.category }?.let { (_, name) -> Active(name) { onFilter(filters.copy(category = null, sizes = emptyList())) } }
                if (filters.sizes.isNotEmpty()) {
                    val label = state.sizeFilters(vi).find { it.values == filters.sizes }?.label ?: filters.sizes.first()
                    Active("${stringResource(R.string.size)} $label") { onFilter(filters.copy(sizes = emptyList())) }
                }
                filters.minPrice?.let { Active(stringResource(R.string.price_above, formatVnd(it, vi))) { onFilter(filters.copy(minPrice = null)) } }
                filters.maxPrice?.let { Active(stringResource(R.string.price_below, formatVnd(it, vi))) { onFilter(filters.copy(maxPrice = null)) } }
                if (filters.inStock) Active(stringResource(R.string.in_stock)) { onFilter(filters.copy(inStock = false)) }
                state.stores.find { it.code == filters.store }?.let { store ->
                    Active(stringResource(R.string.in_stock_at, store.name(vi))) { onFilter(filters.copy(store = null)) }
                }
                filters.brand?.takeIf { false }?.let { Active("${stringResource(R.string.brand)} $it") { onFilter(filters.copy(brand = null)) } }
                filters.colour?.takeIf { false }?.let { Active("${stringResource(R.string.colour)} ${colourName(it)}") { onFilter(filters.copy(colour = null)) } }
                TextButton({ onFilter(filters.cleared) }) { Text(stringResource(R.string.filters_clear)) }
            }
        }
    }
}

@Composable
private fun SortMenu(chosen: Sort?, onChoose: (Sort?) -> Unit) {
    var open by remember { mutableStateOf(false) }
    val names = listOf(null to R.string.sort_default, Sort.PRICE_UP to R.string.sort_price_up, Sort.PRICE_DOWN to R.string.sort_price_down)
    val name = stringResource(names.first { it.first == chosen }.second)
    val description = stringResource(R.string.sort_by, name)
    Box {
        OutlinedButton({ open = true }) {
            Text(if (chosen == null) stringResource(R.string.sort) else name, Modifier.semantics { contentDescription = description })
        }
        DropdownMenu(open, { open = false }) {
            names.forEach { (sort, label) ->
                DropdownMenuItem(
                    { Text(stringResource(label), fontWeight = if (sort == chosen) FontWeight.Bold else null) },
                    { open = false; onChoose(sort) },
                    Modifier.semantics { selected = sort == chosen },
                )
            }
        }
    }
}

/** A filter in use; a tap removes it. */
@Composable
private fun Active(label: String, onRemove: () -> Unit) {
    val description = stringResource(R.string.filter_remove, label)
    InputChip(
        selected = false,
        onClick = onRemove,
        label = { Text("$label  ×", Modifier.semantics { contentDescription = description }) },
        shape = MaterialTheme.shapes.extraLarge,
    )
}

@Composable
private fun BikeTile(bike: BikeCard, gear: Boolean, store: Store?, onClick: () -> Unit) {
    val vi = isVietnamese()
    Card(onClick, colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
        CardPhoto(bike, Modifier.fillMaxWidth().aspectRatio(4f / 3f))
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Small(bike.categoryName)
            Text(bike.name, style = MaterialTheme.typography.titleMedium)
            Text(priceText(bike.fromPriceVnd, bike.fromPriceUsdMinor, bike.priceConverted), style = MaterialTheme.typography.labelLarge)
            if (!bike.sizes.isNullOrEmpty()) Small(sizeRange(bike.sizes, vi))
            val stock = if (bike.available > 0) stringResource(if (gear) R.string.stock_items else R.string.stock_bikes, bike.available) else stringResource(R.string.out_of_stock)
            Small(if (store == null) stock else stringResource(R.string.stock_at, stock, store.name(vi)))
        }
    }
}

@Composable
private fun Small(text: String) =
    Text(text, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
