package vn.tori.shop.feature.catalogue

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Checkbox
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.SheetValue
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.error
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import vn.tori.shop.R
import vn.tori.shop.data.SizeFilter
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.LoadError
import vn.tori.shop.data.api.data
import vn.tori.shop.data.isHandlebar
import vn.tori.shop.ui.common.Choice
import vn.tori.shop.ui.common.isVietnamese

/** Every filter works at once, so closing the sheet by any means keeps what was chosen. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun FilterSheet(state: CatalogueState, onFilter: (Filters) -> Unit, onRetry: () -> Unit, onClose: () -> Unit) {
    ModalBottomSheet(
        onDismissRequest = onClose,
        sheetState = rememberBottomSheetState(SheetValue.Hidden, setOf(SheetValue.Hidden, SheetValue.Expanded)),
    ) {
        FilterPanel(
            state, onFilter, onRetry, onClose,
            Modifier.imePadding().padding(horizontal = 16.dp).padding(bottom = 12.dp),
            inSheet = true,
        )
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun FilterPanel(
    state: CatalogueState,
    onFilter: (Filters) -> Unit,
    onRetry: () -> Unit,
    onResults: () -> Unit,
    modifier: Modifier = Modifier,
    inSheet: Boolean = false,
) {
    val filters = state.filters
    val shown = state.shown
    val count = shown.data?.size?.takeUnless { filters.swapped }
    val empty = count == 0
    val clear = { onFilter(Filters(query = filters.query)) }
    val maximum = remember { FocusRequester() }
    Column(modifier) {
        FlowRow(
            Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            itemVerticalAlignment = Alignment.CenterVertically,
        ) {
            Text(stringResource(R.string.filters), Modifier.semantics { heading() }, style = MaterialTheme.typography.titleLarge)
            if (empty && filters.count > 0) {
                Button(clear) { Text(stringResource(R.string.filters_clear)) }
            } else {
                TextButton(clear, enabled = filters.count > 0) { Text(stringResource(R.string.filters_clear)) }
            }
        }
        HorizontalDivider()
        Column(Modifier.weight(1f, fill = false).verticalScroll(rememberScrollState()).padding(vertical = 12.dp)) {
            FilterFields(state, onFilter, maximum)
        }
        HorizontalDivider()
        Column(Modifier.fillMaxWidth().padding(top = 8.dp)) {
            when {
                filters.swapped -> Unit
                shown is Load.Failed && (inSheet || filters.count > 0) -> {
                    CatalogueStatus(stringResource(R.string.filters_failed))
                    if (shown.error != LoadError.MISSING) TextButton(onRetry) { Text(stringResource(R.string.retry)) }
                }
                shown is Load.Loading && (inSheet || filters.count > 0) -> CatalogueStatus(stringResource(R.string.filters_loading))
                empty -> CatalogueStatus(stringResource(R.string.filters_empty))
                !inSheet && count != null -> CatalogueStatus(
                    pluralStringResource(if (state.gear) R.plurals.products_count else R.plurals.bikes_count, count, count),
                )
            }
            val label = if (inSheet && count != null) {
                stringResource(R.string.filters_show_count, count)
            } else {
                stringResource(R.string.filters_show)
            }
            val show: () -> Unit = {
                if (filters.swapped) maximum.requestFocus() else onResults()
            }
            when {
                filters.swapped || inSheet && (empty || count == null) ->
                    OutlinedButton(show, Modifier.fillMaxWidth()) { Text(label) }
                count != null && count > 0 ->
                    Button(show, Modifier.fillMaxWidth()) { Text(label) }
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun FilterFields(state: CatalogueState, onFilter: (Filters) -> Unit, maximum: FocusRequester) {
    val filters = state.filters
    val vi = isVietnamese()
    val (handlebars, frameSizes) = state.sizeFilters(vi).partition { it.values.all(::isHandlebar) }
    val (numbers, letters) = frameSizes.partition { it.label.all(Char::isDigit) }
    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        if (frameSizes.isNotEmpty() || handlebars.isNotEmpty()) {
            Column(Modifier.selectableGroup(), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                if (frameSizes.isNotEmpty()) {
                    Title(stringResource(R.string.size))
                    SizeChoices(letters, filters, onFilter)
                    SizeChoices(numbers, filters, onFilter)
                }
                if (handlebars.isNotEmpty()) {
                    Title(stringResource(R.string.filters_handlebar))
                    SizeChoices(handlebars, filters, onFilter)
                }
            }
        }

        Title(stringResource(R.string.price_vnd))
        BoxWithConstraints(Modifier.fillMaxWidth()) {
            val stacked = maxWidth < 240.dp || LocalDensity.current.fontScale >= 1.5f
            val min: @Composable (Modifier) -> Unit = { modifier ->
                PriceField(
                    stringResource(R.string.price_min), filters.minPrice, modifier,
                    imeAction = ImeAction.Next, keyboardActions = KeyboardActions(onNext = { maximum.requestFocus() }),
                ) { onFilter(filters.copy(minPrice = it)) }
            }
            val max: @Composable (Modifier) -> Unit = { modifier ->
                PriceField(
                    stringResource(R.string.price_max), filters.maxPrice, modifier.focusRequester(maximum), invalid = filters.swapped,
                ) { onFilter(filters.copy(maxPrice = it)) }
            }
            if (stacked) {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    min(Modifier.fillMaxWidth())
                    max(Modifier.fillMaxWidth())
                }
            } else {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    min(Modifier.weight(1f))
                    max(Modifier.weight(1f))
                }
            }
        }
        if (filters.swapped) {
            Text(
                stringResource(R.string.price_swapped),
                Modifier.semantics { liveRegion = LiveRegionMode.Polite },
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.error,
            )
        }

        Row(
            Modifier.fillMaxWidth().heightIn(min = 48.dp)
                .toggleable(filters.inStock, role = Role.Checkbox) { onFilter(filters.copy(inStock = it)) },
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Checkbox(filters.inStock, onCheckedChange = null)
            Text(stringResource(R.string.in_stock))
        }

        if (state.storeFilters.isNotEmpty()) {
            Title(stringResource(R.string.in_stock_at_title))
            FlowRow(Modifier.selectableGroup(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                state.storeFilters.forEach { store ->
                    val chosen = store.code == filters.store
                    Choice(store.name(vi), chosen, { onFilter(filters.copy(store = if (chosen) null else store.code)) })
                }
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun SizeChoices(sizes: List<SizeFilter>, filters: Filters, onFilter: (Filters) -> Unit) {
    if (sizes.isEmpty()) return
    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        sizes.forEach { (label, values) ->
            val chosen = values == filters.sizes
            Choice(label, chosen, { onFilter(filters.copy(sizes = if (chosen) emptyList() else values)) })
        }
    }
}

@Composable
private fun Title(text: String) = Text(text, Modifier.semantics { heading() }, style = MaterialTheme.typography.titleSmall)

@Composable
private fun PriceField(
    label: String,
    value: Long?,
    modifier: Modifier,
    invalid: Boolean = false,
    imeAction: ImeAction = ImeAction.Done,
    keyboardActions: KeyboardActions = KeyboardActions.Default,
    onChange: (Long?) -> Unit,
) {
    val validation = if (invalid) stringResource(R.string.price_swapped) else null
    OutlinedTextField(
        value = value?.toString().orEmpty(),
        // 15 digits, as on the web: more would not fit the server's number.
        onValueChange = { text -> onChange(text.filter(Char::isDigit).take(15).toLongOrNull()) },
        modifier = if (validation == null) modifier else modifier.semantics { error(validation) },
        label = { Text(label) },
        isError = invalid,
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number, imeAction = imeAction),
        keyboardActions = keyboardActions,
        singleLine = true,
    )
}
