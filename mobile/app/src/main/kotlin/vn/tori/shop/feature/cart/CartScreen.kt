package vn.tori.shop.feature.cart

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import vn.tori.shop.R
import vn.tori.shop.data.api.BikeCard
import vn.tori.shop.data.api.Cart
import vn.tori.shop.data.api.CartLine
import vn.tori.shop.data.api.Service
import vn.tori.shop.data.optionText
import vn.tori.shop.ui.common.CardPhoto
import vn.tori.shop.ui.common.Centred
import vn.tori.shop.ui.common.LineUp
import vn.tori.shop.ui.common.Loading
import vn.tori.shop.ui.common.RateCredit
import vn.tori.shop.ui.common.Soft
import vn.tori.shop.ui.common.formatVnd
import vn.tori.shop.ui.common.isVietnamese
import vn.tori.shop.ui.common.PageTitle
import vn.tori.shop.ui.common.pageBar
import vn.tori.shop.ui.common.priceText
import vn.tori.shop.ui.common.shopTime

@Composable
fun noticeText(notice: CartNotice) = stringResource(
    when (notice) {
        CartNotice.OFFLINE -> R.string.error_offline
        CartNotice.BUSY -> R.string.error_busy
        CartNotice.ERROR -> R.string.cart_error
        CartNotice.COOKIE -> R.string.error_cart_cookie
        CartNotice.SIGN_IN -> R.string.cart_sign_in
        CartNotice.CHANGED -> R.string.cart_changed
        CartNotice.STOCK -> R.string.cart_stock
        CartNotice.PRICE -> R.string.price_unverified
        CartNotice.FULL -> R.string.cart_full
        CartNotice.LIMIT -> R.string.cart_limit
    },
)

/** The goods and what they cost. Paying is the shop's own page, see WebScreen. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun CartScreen(
    state: CartState,
    onRefresh: () -> Unit,
    onQuantity: (sku: String, quantity: Int) -> Unit,
    onRemoveService: (id: String) -> Unit,
    onOpen: (CartLine) -> Unit,
    onShop: () -> Unit,
    onSignIn: () -> Unit,
    onCheckout: () -> Unit,
) {
    Scaffold(topBar = { TopAppBar(title = { PageTitle(stringResource(R.string.cart)) }, colors = pageBar()) }) { padding ->
        val cart = state.cart
        if (cart == null) {
            Centred(Modifier.padding(padding)) {
                if (state.busy || state.notice == null) Loading()
                else {
                    Notice(state.notice)
                    if (state.notice == CartNotice.SIGN_IN) Button(onSignIn) { Text(stringResource(R.string.sign_in)) }
                    else Button(onRefresh) { Text(stringResource(R.string.cart_refresh)) }
                }
            }
            return@Scaffold
        }
        if (cart.count == 0) {
            Centred(Modifier.padding(padding)) {
                state.notice?.let { Notice(it) }
                Text(stringResource(R.string.cart_empty))
                Button(onShop) { Text(stringResource(R.string.shop_bikes)) }
            }
            return@Scaffold
        }
        Column(
            Modifier.padding(padding).verticalScroll(rememberScrollState()).padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            Soft(stringResource(R.string.cart_no_hold))
            state.notice?.let { Notice(it) }
            cart.lines.forEach { line ->
                Line(line, state.cards[line.productSlug], !state.busy, { onQuantity(line.sku, it) }, { onOpen(line) })
                HorizontalDivider()
            }
            Services(cart, state.services, !state.busy, onRemoveService)
            Summary(cart, state, onCheckout)
        }
    }
}

@Composable
private fun Notice(notice: CartNotice) =
    Text(noticeText(notice), Modifier.semantics { liveRegion = LiveRegionMode.Polite }, color = MaterialTheme.colorScheme.error)

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Line(line: CartLine, card: BikeCard?, enabled: Boolean, onQuantity: (Int) -> Unit, onOpen: () -> Unit) {
    val vi = isVietnamese()
    val name = line.name(vi)
    val converted = card?.priceConverted == true
    Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        Box(Modifier.size(88.dp, 66.dp)) { card?.let { CardPhoto(it, Modifier.fillMaxSize()) } }
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            if (line.productSlug == null) Text(name, style = MaterialTheme.typography.titleMedium)
            else TextButton(onOpen, LineUp) { Text(name, style = MaterialTheme.typography.titleMedium) }
            optionText(line.options, vi).takeIf { it.isNotEmpty() }?.let { Soft(it) }
            Soft(if (line.available < line.quantity) stringResource(R.string.cart_stock) else stringResource(R.string.stock_items, line.available))
            if (line.weightGrams == null) Soft(stringResource(R.string.pickup_only) + ". " + stringResource(R.string.pickup_only_text))
            Text(
                priceText(line.unitVnd?.times(line.quantity), line.unitUsdMinor?.times(line.quantity), converted),
                style = MaterialTheme.typography.labelLarge,
            )
            if (line.quantity > 1 && line.unitVnd != null) {
                Soft(stringResource(R.string.price_each, priceText(line.unitVnd, line.unitUsdMinor, converted)))
            }
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), itemVerticalAlignment = Alignment.CenterVertically) {
                val free = enabled && line.bikeUnitId == null
                Step("−", stringResource(R.string.quantity_less, name), free && line.quantity > 1) { onQuantity(line.quantity - 1) }
                val quantity = stringResource(R.string.quantity, line.quantity)
                Text(
                    line.quantity.toString(),
                    Modifier.semantics { contentDescription = quantity; liveRegion = LiveRegionMode.Polite },
                )
                val most = minOf(line.available, MAX_QUANTITY)
                Step("+", stringResource(R.string.quantity_more, name), free && line.quantity < most && line.unitVnd != null) {
                    onQuantity(line.quantity + 1)
                }
                Remove(name, enabled) { onQuantity(0) }
            }
        }
    }
}

@Composable
private fun Step(sign: String, description: String, enabled: Boolean, onClick: () -> Unit) =
    OutlinedButton(onClick, enabled = enabled) { Text(sign, Modifier.semantics { contentDescription = description }) }

@Composable
private fun Remove(name: String, enabled: Boolean, modifier: Modifier = Modifier, onClick: () -> Unit) {
    val description = stringResource(R.string.remove_item, name)
    TextButton(onClick, modifier, enabled) { Text(stringResource(R.string.remove), Modifier.semantics { contentDescription = description }) }
}

@Composable
private fun Services(cart: Cart, names: Map<String, Service>, enabled: Boolean, onRemove: (String) -> Unit) {
    if (cart.services.isEmpty()) return
    val vi = isVietnamese()
    Heading(stringResource(R.string.workshop))
    cart.services.forEach { service ->
        val name = names[service.service]?.let { if (vi) it.nameVi else it.nameEn } ?: stringResource(R.string.workshop)
        Column {
            Text(name)
            Soft(shopTime(service.startsAt, vi))
            Remove(name, enabled, LineUp) { onRemove(service.id) }
        }
    }
}

@Composable
private fun Summary(cart: Cart, state: CartState, onCheckout: () -> Unit) {
    val vi = isVietnamese()
    // A part of the goods is no subtotal: without every price there is only the reason below.
    if (cart.lines.isNotEmpty() && cart.lines.all { it.unitVnd != null }) {
        Column(Modifier.semantics(mergeDescendants = true) {}) {
            Heading(stringResource(R.string.subtotal))
            Text(
                priceText(
                    cart.lines.sumOf { it.unitVnd!! * it.quantity },
                    if (cart.lines.all { it.unitUsdMinor != null }) cart.lines.sumOf { it.unitUsdMinor!! * it.quantity } else null,
                    cart.lines.any { state.cards[it.productSlug]?.priceConverted == true },
                ),
                style = MaterialTheme.typography.headlineSmall,
            )
        }
    }
    Soft(stringResource(R.string.subtotal_note))
    // The server decides by the same sum, in either language.
    cart.cardLimitVnd?.takeIf { limit -> cart.lines.sumOf { (it.unitVnd ?: 0) * it.quantity } > limit }
        ?.let { Text(stringResource(R.string.deposit_rule, formatVnd(it, vi))) }
    RateCredit(cart.usdRate)
    val problems = cart.lines.mapNotNull { line ->
        val name = line.name(vi)
        when {
            line.available == 0 -> stringResource(R.string.problem_sold_out, name)
            line.available < line.quantity -> stringResource(R.string.problem_short, line.available, name, line.quantity)
            line.unitVnd == null -> stringResource(R.string.problem_price, name)
            else -> null
        }
    }
    if (problems.isEmpty()) {
        Button(onCheckout, Modifier.fillMaxWidth(), enabled = !state.busy) { Text(stringResource(R.string.checkout)) }
    } else {
        Text((problems + stringResource(R.string.problem_advice)).joinToString(" "), Modifier.semantics { liveRegion = LiveRegionMode.Polite })
    }
}

@Composable
private fun Heading(text: String) = Text(text, Modifier.semantics { heading() }, style = MaterialTheme.typography.titleMedium)
