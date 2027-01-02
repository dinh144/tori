package vn.tori.shop.feature.cart

import androidx.compose.foundation.focusable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.painterResource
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
import vn.tori.shop.ui.common.PageTitle
import vn.tori.shop.ui.common.RateCredit
import vn.tori.shop.ui.common.Soft
import vn.tori.shop.ui.common.formatVnd
import vn.tori.shop.ui.common.isVietnamese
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
    onAssistant: (() -> Unit)? = null,
) {
    val cart = state.cart
    val firstBlocker = cart?.lines?.firstOrNull { it.blocksCheckout }?.sku
    val blockerFocus = remember { FocusRequester() }
    val goodsSubtotal = cart?.lines?.takeIf { lines -> lines.isNotEmpty() && lines.all { it.unitVnd != null } }
        ?.sumOf { it.unitVnd!! * it.quantity }
    val depositLimit = cart?.cardLimitVnd?.takeIf { goodsSubtotal != null && goodsSubtotal > it }

    BoxWithConstraints(Modifier.fillMaxSize()) {
        val wide = maxWidth >= 840.dp
        val pinSummary = !wide && maxHeight >= 560.dp && LocalDensity.current.fontScale <= 1.3f
        Scaffold(
            topBar = {
                TopAppBar(
                    title = { PageTitle(stringResource(R.string.cart)) },
                    actions = {
                        if (onAssistant != null) {
                            IconButton(onAssistant) {
                                Icon(painterResource(R.drawable.ic_assistant), stringResource(R.string.assistant_open))
                            }
                        }
                    },
                    colors = pageBar(),
                )
            },
            bottomBar = {
                if (pinSummary && cart != null && cart.count > 0 && firstBlocker == null) {
                    Surface(color = MaterialTheme.colorScheme.surfaceContainerLow, shadowElevation = 2.dp) {
                        Column(
                            Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp),
                            verticalArrangement = Arrangement.spacedBy(4.dp),
                        ) {
                            goodsSubtotal?.let { GoodsTotal(cart, state.cards, it, compact = true) }
                            depositLimit?.let { DepositNote(it) }
                            CheckoutAction(state.busy, onCheckout)
                        }
                    }
                }
            },
        ) { padding ->
            if (cart == null || cart.count == 0) {
                Centred(Modifier.padding(padding)) {
                    when {
                        state.busy || (cart == null && state.notice == null) -> {
                            CartChecking()
                            Loading()
                        }
                        state.notice == CartNotice.SIGN_IN -> {
                            Notice(CartNotice.SIGN_IN)
                            Button(onSignIn) { Text(stringResource(R.string.sign_in)) }
                        }
                        cart == null -> {
                            Notice(CartNotice.ERROR)
                            state.notice?.takeIf { it != CartNotice.ERROR }?.let { Notice(it) }
                            Button(onRefresh) { Text(stringResource(R.string.cart_refresh)) }
                        }
                        else -> {
                            state.notice?.let { Notice(it) }
                            Heading(stringResource(R.string.cart_empty))
                            Button(onShop) { Text(stringResource(R.string.shop_bikes)) }
                        }
                    }
                }
                return@Scaffold
            }
            Box(Modifier.padding(padding).fillMaxSize(), contentAlignment = Alignment.TopCenter) {
                Row(
                    Modifier.widthIn(max = 1200.dp).fillMaxWidth().fillMaxHeight()
                        .padding(horizontal = if (wide) 24.dp else 16.dp),
                    horizontalArrangement = Arrangement.spacedBy(24.dp),
                ) {
                    Column(
                        Modifier.weight(1f).fillMaxHeight().verticalScroll(rememberScrollState()).padding(vertical = 16.dp),
                        verticalArrangement = Arrangement.spacedBy(16.dp),
                    ) {
                        if (state.busy) CartChecking()
                        state.notice?.let { Notice(it) }
                        Soft(stringResource(R.string.cart_no_hold))
                        if (cart.lines.isNotEmpty()) Heading(stringResource(R.string.cart_items))
                        cart.lines.forEach { line ->
                            Line(
                                line,
                                state.cards[line.productSlug],
                                !state.busy,
                                { onQuantity(line.sku, it) },
                                { onOpen(line) },
                                if (line.sku == firstBlocker) Modifier.focusRequester(blockerFocus).focusable() else Modifier,
                            )
                            HorizontalDivider()
                        }
                        Services(cart, state.services, !state.busy, onRemoveService)
                        if (!wide) {
                            Summary(
                                cart, state, goodsSubtotal, depositLimit, firstBlocker == null,
                                pinAction = pinSummary, onCheckout = onCheckout,
                            )
                        }
                    }
                    if (wide) {
                        Column(Modifier.width(360.dp).verticalScroll(rememberScrollState()).padding(vertical = 16.dp)) {
                            Summary(
                                cart, state, goodsSubtotal, depositLimit, firstBlocker == null,
                                pinAction = false, onCheckout = onCheckout,
                            )
                        }
                    }
                }
            }
            LaunchedEffect(firstBlocker, state.busy, wide) {
                if (firstBlocker != null && !state.busy) blockerFocus.requestFocus()
            }
        }
    }
}

private val CartLine.blocksCheckout get() = available == 0 || available < quantity || unitVnd == null

@Composable
private fun CartChecking() = Text(
    stringResource(R.string.cart_checking),
    Modifier.semantics { liveRegion = LiveRegionMode.Polite },
    style = MaterialTheme.typography.labelLarge,
)

@Composable
private fun Notice(notice: CartNotice) =
    Text(noticeText(notice), Modifier.semantics { liveRegion = LiveRegionMode.Polite }, color = MaterialTheme.colorScheme.error)

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Line(
    line: CartLine,
    card: BikeCard?,
    enabled: Boolean,
    onQuantity: (Int) -> Unit,
    onOpen: () -> Unit,
    blocker: Modifier,
) {
    val vi = isVietnamese()
    val name = line.name(vi)
    val converted = card?.priceConverted == true
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            Box(Modifier.size(80.dp, 60.dp)) { card?.let { CardPhoto(it, Modifier.fillMaxSize()) } }
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                if (line.productSlug == null) Text(name, style = MaterialTheme.typography.titleMedium)
                else TextButton(onOpen, LineUp) { Text(name, style = MaterialTheme.typography.titleMedium) }
                optionText(line.options, vi).takeIf { it.isNotEmpty() }?.let { Soft(it) }
                line.unitVnd?.let { unit ->
                    Text(
                        priceText(unit * line.quantity, line.unitUsdMinor?.times(line.quantity), converted, fallbackToVnd = true),
                        style = MaterialTheme.typography.labelLarge,
                    )
                    if (line.quantity > 1) {
                        Soft(stringResource(R.string.price_each, priceText(unit, line.unitUsdMinor, converted, fallbackToVnd = true)))
                    }
                }
            }
        }
        if (line.blocksCheckout) {
            val stockProblem = when {
                line.available == 0 -> stringResource(R.string.problem_sold_out, name)
                line.available < line.quantity -> stringResource(R.string.problem_short, line.available, name, line.quantity)
                else -> null
            }
            val priceProblem = if (line.unitVnd == null) stringResource(R.string.problem_price, name) else null
            Text(
                listOfNotNull(stockProblem, priceProblem).joinToString(" "),
                blocker.semantics { liveRegion = LiveRegionMode.Polite },
                color = MaterialTheme.colorScheme.error,
            )
        } else {
            Soft(stringResource(R.string.stock_items, line.available))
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
        if (line.weightGrams == null) Soft(stringResource(R.string.pickup_only) + ". " + stringResource(R.string.pickup_only_text))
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
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Heading(stringResource(R.string.workshop))
        cart.services.forEach { service ->
            Column {
                val name = names[service.service]?.let { if (vi) it.nameVi else it.nameEn } ?: stringResource(R.string.workshop)
                Text(name, style = MaterialTheme.typography.titleMedium)
                Soft(shopTime(service.startsAt, vi))
                Remove(name, enabled, LineUp) { onRemove(service.id) }
                HorizontalDivider()
            }
        }
    }
}

@Composable
private fun Summary(
    cart: Cart,
    state: CartState,
    goodsSubtotal: Long?,
    depositLimit: Long?,
    canCheckout: Boolean,
    pinAction: Boolean,
    onCheckout: () -> Unit,
) {
    val pinned = pinAction && canCheckout
    if (cart.lines.isEmpty() && pinned) return
    Surface(shape = MaterialTheme.shapes.medium, color = MaterialTheme.colorScheme.surfaceContainerLow) {
        Column(
            Modifier.fillMaxWidth().padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            if (goodsSubtotal != null) {
                if (!pinned) GoodsTotal(cart, state.cards, goodsSubtotal)
                Soft(stringResource(R.string.subtotal_note))
                if (!pinned) depositLimit?.let { DepositNote(it) }
            }
            RateCredit(cart.usdRate)
            if (canCheckout && !pinned) {
                CheckoutAction(state.busy, onCheckout)
            } else if (!canCheckout) {
                Text(stringResource(R.string.problem_advice), Modifier.semantics { liveRegion = LiveRegionMode.Polite })
            }
        }
    }
}

@Composable
private fun DepositNote(limit: Long) = Soft(stringResource(R.string.deposit_rule, formatVnd(limit, isVietnamese())))

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun GoodsTotal(cart: Cart, cards: Map<String, BikeCard>, amount: Long, compact: Boolean = false) {
    val amountUsd = if (cart.lines.all { it.unitUsdMinor != null }) cart.lines.sumOf { it.unitUsdMinor!! * it.quantity } else null
    val price = priceText(amount, amountUsd, cart.lines.any { cards[it.productSlug]?.priceConverted == true }, fallbackToVnd = true)
    if (compact) {
        FlowRow(
            Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            itemVerticalAlignment = Alignment.CenterVertically,
        ) {
            Heading(stringResource(R.string.subtotal))
            Text(price, style = MaterialTheme.typography.titleMedium)
        }
    } else {
        Column {
            Heading(stringResource(R.string.subtotal))
            Text(price, style = MaterialTheme.typography.headlineSmall)
        }
    }
}

@Composable
private fun CheckoutAction(busy: Boolean, onCheckout: () -> Unit) {
    Button(onCheckout, Modifier.fillMaxWidth().heightIn(min = 48.dp), enabled = !busy) { Text(stringResource(R.string.checkout)) }
}

@Composable
private fun Heading(text: String) = Text(text, Modifier.semantics { heading() }, style = MaterialTheme.typography.titleMedium)
