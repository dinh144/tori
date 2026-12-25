package vn.tori.shop.feature.catalogue

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Checkbox
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.SheetValue
import androidx.compose.material3.Text
import androidx.compose.material3.rememberBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import vn.tori.shop.R
import vn.tori.shop.data.api.data
import vn.tori.shop.ui.common.Choice
import vn.tori.shop.ui.common.isVietnamese

/** Every filter works at once, so closing the sheet by any means keeps what was chosen. */
@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
fun FilterSheet(state: CatalogueState, onFilter: (Filters) -> Unit, onClose: () -> Unit) {
    val filters = state.filters
    val vi = isVietnamese()
    ModalBottomSheet(onClose, sheetState = rememberBottomSheetState(SheetValue.Hidden, setOf(SheetValue.Hidden, SheetValue.Expanded))) {
        Column(
            Modifier.verticalScroll(rememberScrollState()).padding(horizontal = 24.dp).padding(bottom = 16.dp).navigationBarsPadding(),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Text(stringResource(R.string.filters), Modifier.semantics { heading() }, style = MaterialTheme.typography.titleLarge)

            val sizes = state.sizeFilters(vi)
            if (sizes.isNotEmpty()) {
                Title(stringResource(R.string.size))
                FlowRow(Modifier.selectableGroup(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    sizes.forEach { (label, values) ->
                        val chosen = values == filters.sizes
                        Choice(label, chosen, { onFilter(filters.copy(sizes = if (chosen) emptyList() else values)) })
                    }
                }
            }

            Title(stringResource(R.string.price_vnd))
            PriceField(stringResource(R.string.price_min), filters.minPrice, filters.swapped) { onFilter(filters.copy(minPrice = it)) }
            PriceField(stringResource(R.string.price_max), filters.maxPrice, filters.swapped) { onFilter(filters.copy(maxPrice = it)) }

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

            FlowRow(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                if (filters.count > 0) OutlinedButton({ onFilter(Filters(query = filters.query)) }) { Text(stringResource(R.string.filters_clear)) }
                Button(onClose) {
                    Text(stringResource(if (state.gear) R.string.products_show else R.string.bikes_show) + (state.shown.data?.let { " (${it.size})" } ?: ""))
                }
            }
        }
    }
}

@Composable
private fun Title(text: String) = Text(text, Modifier.semantics { heading() }, style = MaterialTheme.typography.titleSmall)

@Composable
private fun PriceField(label: String, value: Long?, swapped: Boolean, onChange: (Long?) -> Unit) {
    OutlinedTextField(
        value = value?.toString().orEmpty(),
        // 15 digits, as on the web: more would not fit the server's number.
        onValueChange = { text -> onChange(text.filter(Char::isDigit).take(15).toLongOrNull()) },
        modifier = Modifier.fillMaxWidth(),
        label = { Text(label) },
        isError = swapped,
        supportingText = if (swapped) ({ Text(stringResource(R.string.price_swapped)) }) else null,
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
        singleLine = true,
    )
}
