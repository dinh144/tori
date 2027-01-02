package vn.tori.shop.feature.catalogue

import android.content.res.Configuration
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyGridState
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.itemsIndexed
import androidx.compose.foundation.lazy.grid.rememberLazyGridState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.InputChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusProperties
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.launch
import vn.tori.shop.R
import vn.tori.shop.data.api.BikeCard
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.Store
import vn.tori.shop.data.api.data
import vn.tori.shop.data.isHandlebar
import vn.tori.shop.data.isRealSize
import vn.tori.shop.data.sizeRange
import vn.tori.shop.ui.common.CardPhoto
import vn.tori.shop.ui.common.Choice
import vn.tori.shop.ui.common.ErrorWithRetry
import vn.tori.shop.ui.common.PageTitle
import vn.tori.shop.ui.common.RateCredit
import vn.tori.shop.ui.common.Soft
import vn.tori.shop.ui.common.formatVnd
import vn.tori.shop.ui.common.isVietnamese
import vn.tori.shop.ui.common.isWide
import vn.tori.shop.ui.common.pageBar
import vn.tori.shop.ui.common.priceText

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun CatalogueScreen(
    state: CatalogueState,
    onFilter: (Filters) -> Unit,
    onRetry: () -> Unit,
    onSwitchLanguage: () -> Unit,
    onOpen: (BikeCard) -> Unit,
    onOpen3dSample: ((model: String, name: String) -> Unit)?,
    onAssistant: (() -> Unit)? = null,
) {
    var sheet by rememberSaveable { mutableStateOf(false) }
    val configuration = LocalConfiguration.current
    val scrollToolbar = state.gear &&
        configuration.orientation == Configuration.ORIENTATION_LANDSCAPE && configuration.screenHeightDp < 480
    val toolbar: @Composable () -> Unit = {
        TopAppBar(
            title = { PageTitle(stringResource(if (state.gear) R.string.gear else R.string.bikes)) },
            modifier = Modifier.widthIn(max = 1200.dp),
            actions = {
                TextButton(onSwitchLanguage) { Text(stringResource(R.string.other_language)) }
                if (onAssistant != null) {
                    IconButton(onAssistant) {
                        Icon(painterResource(R.drawable.ic_assistant), stringResource(R.string.assistant_open))
                    }
                }
            },
            colors = pageBar(),
            windowInsets = if (scrollToolbar) WindowInsets(0, 0, 0, 0) else TopAppBarDefaults.windowInsets,
        )
    }
    Scaffold(
        topBar = {
            if (!scrollToolbar) {
                Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.TopCenter) { toolbar() }
            }
        },
    ) { padding ->
        Box(
            Modifier.fillMaxSize().padding(padding).consumeWindowInsets(padding).imePadding(),
            contentAlignment = Alignment.TopCenter,
        ) {
            BoxWithConstraints(Modifier.widthIn(max = 1200.dp).fillMaxSize().padding(horizontal = 16.dp)) {
                val fontScale = LocalDensity.current.fontScale
                val wide = maxWidth >= 1000.dp
                val showFacets = wide && !scrollToolbar
                val grid = rememberLazyGridState()
                val scope = rememberCoroutineScope()
                val focusManager = LocalFocusManager.current
                var focusResult by remember { mutableStateOf(false) }
                val columns = when {
                    state.gear && maxWidth < 600.dp && fontScale >= 1.3f -> 1
                    fontScale > 1.5f -> if (wide) 2 else 1
                    wide -> 4
                    maxWidth >= 600.dp -> 3
                    else -> 2
                }
                Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    if (showFacets) Search(state.filters, onFilter)
                    Row(horizontalArrangement = Arrangement.spacedBy(24.dp)) {
                        if (showFacets) {
                            FilterPanel(
                                state, onFilter, onRetry,
                                onResults = {
                                    focusManager.clearFocus()
                                    scope.launch {
                                        // The catalogue controls occupy the first grid row.
                                        grid.scrollToItem(1)
                                        focusResult = true
                                    }
                                },
                                modifier = Modifier.width(264.dp).padding(bottom = 16.dp),
                            )
                        }
                        CatalogueGrid(
                            state, columns, wide, showFacets, onFilter, onRetry, onOpen, onOpen3dSample,
                            onOpenSheet = { sheet = true },
                            modifier = Modifier.weight(1f),
                            toolbar = toolbar.takeIf { scrollToolbar },
                            grid = grid,
                            focusResult = focusResult,
                            onResultFocused = { focusResult = false },
                        )
                    }
                }
                if (sheet && !showFacets) FilterSheet(state, onFilter, onRetry, onClose = { sheet = false })
            }
        }
    }
}

@Composable
private fun CatalogueGrid(
    state: CatalogueState,
    columns: Int,
    wide: Boolean,
    showFacets: Boolean,
    onFilter: (Filters) -> Unit,
    onRetry: () -> Unit,
    onOpen: (BikeCard) -> Unit,
    onOpen3dSample: ((model: String, name: String) -> Unit)?,
    onOpenSheet: () -> Unit,
    modifier: Modifier,
    toolbar: (@Composable () -> Unit)?,
    grid: LazyGridState,
    focusResult: Boolean,
    onResultFocused: () -> Unit,
) {
    val bikes = state.shown
    val products = bikes.data.orEmpty()
    val empty = bikes is Load.Ready && products.isEmpty()
    val filters = state.filters
    val vi = isVietnamese()
    val showVndNotice = !vi && products.any { it.fromPriceUsdMinor == null && it.fromPriceVnd != null }
    val store = state.stores.find { it.code == filters.store }
    val firstResult = remember { FocusRequester() }
    LazyVerticalGrid(
        GridCells.Fixed(columns),
        modifier,
        state = grid,
        contentPadding = PaddingValues(bottom = 16.dp),
        horizontalArrangement = Arrangement.spacedBy(if (wide) 24.dp else 12.dp),
        verticalArrangement = Arrangement.spacedBy(if (wide) 24.dp else 12.dp),
    ) {
        item(span = { GridItemSpan(maxLineSpan) }) {
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                toolbar?.invoke()
                if (!showFacets) Search(filters, onFilter)
                FilterBar(state, onFilter, onOpenSheet.takeUnless { showFacets }, onOpen3dSample, showClearFilters = !empty && !showFacets)
                if (showFacets && showVndNotice) {
                    Small(stringResource(R.string.price_vnd_notice))
                }
            }
        }
        when (bikes) {
            is Load.Failed -> if (!showFacets || filters.count == 0) item(span = { GridItemSpan(maxLineSpan) }) {
                ErrorWithRetry(
                    bikes.error, onRetry,
                    server = if (state.gear) R.string.products_load_error else R.string.error_server,
                    scrollable = false,
                )
            }
            is Load.Loading -> if (!filters.swapped && (!showFacets || filters.count == 0)) {
                item(span = { GridItemSpan(maxLineSpan) }) {
                    if (state.gear) {
                        Box(Modifier.fillMaxWidth().heightIn(min = 120.dp), contentAlignment = Alignment.Center) {
                            CatalogueStatus(stringResource(R.string.products_loading))
                        }
                    } else {
                        CatalogueStatus(stringResource(R.string.bikes_loading))
                    }
                }
            }
            is Load.Ready -> if (empty) {
                item(span = { GridItemSpan(maxLineSpan) }) {
                    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        CatalogueStatus(stringResource(if (state.gear) R.string.products_none_match else R.string.bikes_none_match))
                        when {
                            filters.query.isNotBlank() && (!state.bikes.data.isNullOrEmpty() || filters.count == 0) ->
                                TextButton({ onFilter(filters.copy(query = "")) }) { Text(stringResource(R.string.search_clear)) }
                            filters.count > 0 && !showFacets ->
                                TextButton({ onFilter(Filters(query = filters.query)) }) { Text(stringResource(R.string.filters_clear)) }
                        }
                    }
                }
            }
        }
        if (!showFacets && showVndNotice) {
            item(span = { GridItemSpan(maxLineSpan) }) { Small(stringResource(R.string.price_vnd_notice)) }
        }
        itemsIndexed(products, key = { _, bike -> bike.slug }) { index, bike ->
            // A tile takes no focus in touch mode by itself.
            val focus = if (index == 0) Modifier.focusRequester(firstResult).focusProperties { canFocus = true } else Modifier
            BikeTile(bike, state.gear, filters.category == null, store, focus) { onOpen(bike) }
            if (index == 0 && focusResult) {
                LaunchedEffect(bike.slug) {
                    firstResult.requestFocus()
                    onResultFocused()
                }
            }
        }
        products.firstNotNullOfOrNull { it.usdRate }?.let { rate ->
            item(span = { GridItemSpan(maxLineSpan) }) { RateCredit(rate) }
        }
    }
}

@Composable
internal fun CatalogueStatus(text: String) =
    Text(text, Modifier.semantics { liveRegion = LiveRegionMode.Polite })

/** The four pilot models on the shop's site. No product uses them, so only testers see this menu. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun Samples(categories: List<Pair<String, String>>, onOpen: (model: String, name: String) -> Unit) {
    var open by remember { mutableStateOf(false) }
    val samples = categories.filter { (key) -> key in setOf("city", "road", "gravel", "mtb") }
    if (samples.isEmpty()) return
    val rows = @Composable {
        Column(Modifier.padding(horizontal = 16.dp).padding(bottom = 16.dp)) {
            Text(stringResource(R.string.bike_3d_samples), Modifier.semantics { heading() }, style = MaterialTheme.typography.titleLarge)
            Soft(stringResource(R.string.bike_3d_samples_note), Modifier.padding(vertical = 8.dp))
            samples.forEach { (key, name) ->
                TextButton({ open = false; onOpen("/pilot/$key.glb", name) }, Modifier.fillMaxWidth()) {
                    Text(stringResource(R.string.bike_3d_sample_open, name), Modifier.fillMaxWidth())
                }
            }
        }
    }
    Box {
        TextButton({ open = true }) { Text(stringResource(R.string.bike_3d_sample)) }
        if (isWide(LocalConfiguration.current.screenWidthDp.dp)) DropdownMenu(open, { open = false }, Modifier.width(360.dp)) { rows() }
        else if (open) ModalBottomSheet({ open = false }) { Column(Modifier.verticalScroll(rememberScrollState())) { rows() } }
    }
}

@Composable
private fun Search(filters: Filters, onFilter: (Filters) -> Unit) {
    val query = filters.query
    val clear = stringResource(R.string.search_clear)
    OutlinedTextField(
        value = query,
        onValueChange = { onFilter(filters.copy(query = it.take(100))) },
        modifier = Modifier.fillMaxWidth(),
        label = { Text(stringResource(R.string.search)) },
        trailingIcon = if (query.isEmpty()) null else ({
            TextButton({ onFilter(filters.copy(query = "")) }) { Text("×", Modifier.semantics { contentDescription = clear }) }
        }),
        keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
        keyboardActions = KeyboardActions(onSearch = { defaultKeyboardAction(ImeAction.Done) }),
        singleLine = true,
        shape = MaterialTheme.shapes.extraLarge,
    )
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun FilterBar(
    state: CatalogueState,
    onFilter: (Filters) -> Unit,
    onOpenSheet: (() -> Unit)?,
    onOpen3dSample: ((model: String, name: String) -> Unit)?,
    showClearFilters: Boolean,
) {
    val filters = state.filters
    val vi = isVietnamese()
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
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
            if (onOpenSheet != null) {
                OutlinedButton(onOpenSheet) {
                    Text(stringResource(R.string.filters) + if (filters.count > 0) " (${filters.count})" else "")
                }
            }
            if (onOpenSheet != null) {
                val status = when (val bikes = state.shown) {
                    is Load.Ready ->
                        pluralStringResource(if (state.gear) R.plurals.products_count else R.plurals.bikes_count, bikes.data.size, bikes.data.size)
                    else -> if (filters.swapped) stringResource(R.string.price_swapped) else ""
                }
                if (status.isNotEmpty()) CatalogueStatus(status)
            }
            onOpen3dSample?.let { Samples(state.categories, it) }
        }
        if (filters.count > 0) {
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                state.categories.find { it.first == filters.category }?.let { (_, name) -> Active(name) { onFilter(filters.copy(category = null, sizes = emptyList())) } }
                if (filters.sizes.isNotEmpty()) {
                    val label = state.sizeFilters(vi).find { it.values == filters.sizes }?.label ?: filters.sizes.first()
                    val group = if (filters.sizes.all(::isHandlebar)) R.string.filters_handlebar else R.string.size
                    Active("${stringResource(group)} $label") { onFilter(filters.copy(sizes = emptyList())) }
                }
                filters.minPrice?.let { Active(stringResource(R.string.price_above, formatVnd(it, vi))) { onFilter(filters.copy(minPrice = null)) } }
                filters.maxPrice?.let { Active(stringResource(R.string.price_below, formatVnd(it, vi))) { onFilter(filters.copy(maxPrice = null)) } }
                if (filters.inStock) Active(stringResource(R.string.in_stock)) { onFilter(filters.copy(inStock = false)) }
                state.stores.find { it.code == filters.store }?.let { store ->
                    Active(stringResource(R.string.in_stock_at, store.name(vi))) { onFilter(filters.copy(store = null)) }
                }
                if (showClearFilters) {
                    TextButton({ onFilter(Filters(query = filters.query)) }) { Text(stringResource(R.string.filters_clear)) }
                }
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
private fun BikeTile(bike: BikeCard, gear: Boolean, showCategory: Boolean, store: Store?, modifier: Modifier, onClick: () -> Unit) {
    val vi = isVietnamese()
    val action = stringResource(if (gear) R.string.product_open else R.string.bike_open)
    val shape = RoundedCornerShape(16.dp)
    val sizes = bike.sizes.orEmpty().let { if (gear) it.filter(::isRealSize) else it }
    Card(shape = shape, colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
        Column(modifier.clickable(onClickLabel = action, role = Role.Button, onClick = onClick)) {
            CardPhoto(bike, Modifier.fillMaxWidth().aspectRatio(3f / 2f))
            Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text(
                    priceText(bike.fromPriceVnd, bike.fromPriceUsdMinor, bike.priceConverted, fallbackToVnd = true),
                    style = MaterialTheme.typography.labelLarge.copy(fontFeatureSettings = "tnum"),
                    color = MaterialTheme.colorScheme.primary,
                )
                Text(bike.name, style = MaterialTheme.typography.titleMedium)
                if (showCategory) Small(bike.categoryName)
                if (sizes.isNotEmpty()) Small(sizeRange(sizes, vi))
                val stock = if (bike.available > 0) {
                    stringResource(if (gear) R.string.stock_items else R.string.stock_bikes, bike.available)
                } else {
                    stringResource(R.string.out_of_stock)
                }
                Small(if (store == null) stock else stringResource(R.string.stock_at, stock, store.name(vi)))
            }
        }
    }
}

@Composable
private fun Small(text: String) =
    Text(text, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
