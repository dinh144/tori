package vn.tori.shop.feature.bike

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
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
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.LinkAnnotation
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextLinkStyles
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.withLink
import androidx.compose.ui.unit.dp
import vn.tori.shop.R
import vn.tori.shop.data.DeliveryOffer
import vn.tori.shop.data.Photo
import vn.tori.shop.data.Question
import vn.tori.shop.data.allSpecs
import vn.tori.shop.data.api.BikeDetail
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.Variant
import vn.tori.shop.data.api.data
import vn.tori.shop.data.gearFacts
import vn.tori.shop.data.isConverted
import vn.tori.shop.data.isRealSize
import vn.tori.shop.data.mainParts
import vn.tori.shop.data.pairedVariant
import vn.tori.shop.data.photos
import vn.tori.shop.data.questionName
import vn.tori.shop.data.questions
import vn.tori.shop.data.sizeName
import vn.tori.shop.feature.cart.CartState
import vn.tori.shop.feature.cart.noticeText
import vn.tori.shop.ui.common.BackButton
import vn.tori.shop.ui.common.Centred
import vn.tori.shop.ui.common.Choice
import vn.tori.shop.ui.common.ErrorWithRetry
import vn.tori.shop.ui.common.Loading
import vn.tori.shop.ui.common.RateCredit
import vn.tori.shop.ui.common.ShopImage
import vn.tori.shop.ui.common.Soft
import vn.tori.shop.ui.common.formatVnd
import vn.tori.shop.ui.common.isVietnamese
import vn.tori.shop.ui.common.pageBar
import vn.tori.shop.ui.common.priceText
import vn.tori.shop.ui.common.shopTime
import vn.tori.shop.ui.theme.OnWheel

/** The order of the web page: photo, name, colour, size, price, stock, buying, pickup and delivery, specifications. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun BikeScreen(
    state: BikeState,
    onBack: () -> Unit,
    onRetry: () -> Unit,
    onChoose: (key: String, value: String) -> Unit,
    onRetryNearby: () -> Unit,
    onOpen3d: (model: String) -> Unit,
    cart: CartState,
    onAdd: (sku: String) -> Unit,
    onOpenCart: () -> Unit,
    onTestRide: () -> Unit,
    onDeliveryArea: (String) -> Unit,
    onAssistant: (() -> Unit)? = null,
) {
    Scaffold(topBar = {
        TopAppBar(
            title = {},
            navigationIcon = { BackButton(onBack) },
            actions = {
                if (onAssistant != null) {
                    IconButton(onAssistant) {
                        Icon(painterResource(R.drawable.ic_assistant), stringResource(R.string.assistant_open))
                    }
                }
            },
            colors = pageBar(),
        )
    }) { padding ->
        when (val load = state.bike) {
            Load.Loading -> Centred(Modifier.padding(padding)) { Loading() }
            is Load.Failed -> ErrorWithRetry(
                load.error, onRetry, Modifier.padding(padding), if (state.gear) R.string.error_product_missing else R.string.error_missing,
            )
            is Load.Ready -> Column(
                Modifier.padding(top = padding.calculateTopPadding()).verticalScroll(rememberScrollState()),
            ) {
                val bike = load.data
                Head(bike, state, onChoose, onOpen3d)
                Wheel(bike, state, onChoose, onRetryNearby, onTestRide, onDeliveryArea) { Buy(it, cart, onAdd, onOpenCart) }
                Facts(bike, state.gear)
            }
        }
    }
}

@Composable
private fun Head(bike: BikeDetail, state: BikeState, onChoose: (String, String) -> Unit, onOpen3d: (String) -> Unit) {
    val vi = isVietnamese()
    val variant = state.variant
    val photos = photos(bike, variant)
    Photos(photos, bike.name)
    Padded {
        val model = variant?.media?.glbPath
        if (model != null) OutlinedButton({ onOpen3d(model) }) { Text(stringResource(R.string.bike_view_3d)) }
        Column {
            Soft(if (bike.demo) "${bike.categoryName} · ${stringResource(R.string.demo)}" else bike.categoryName)
            Text(bike.name, Modifier.semantics { heading() }, style = MaterialTheme.typography.headlineMedium)
        }
        questions(bike.variants).filter { it.key != "size" }.forEach { question ->
            Ask(question, variant?.options?.get(question.key)) { value, chosen ->
                // Another colour may exist in other sizes only; the page then changes the size and says so.
                val exists = question.key == "finish" || variant != null && pairedVariant(bike.variants, variant, question.key, value) != null
                val label = if (exists) value else stringResource(R.string.not_made, value)
                Choice(label, chosen, { onChoose(question.key, value) }, enabled = exists)
            }
        }
        val finish = variant?.options?.get("finish")
        val shown = photos.firstOrNull()?.colour
        if (finish != null && shown != null && finish != shown) Soft(stringResource(R.string.photo_other_colour, shown, finish))
    }
}

@Composable
private fun Photos(photos: List<Photo>, name: String) {
    if (photos.isEmpty()) {
        Box(Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.surfaceVariant).padding(48.dp), Alignment.Center) {
            Text(stringResource(R.string.photo_none), color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        return
    }
    val pager = rememberPagerState { photos.size }
    // Another colour puts its own photo first.
    LaunchedEffect(photos) { pager.scrollToPage(0) }
    // The makers' photos have a white ground, in the dark theme too.
    HorizontalPager(pager, Modifier.fillMaxWidth().aspectRatio(4f / 3f).background(Color.White)) { page ->
        photos.getOrNull(page)?.let {
            ShopImage(it.url, stringResource(R.string.photo_of, page + 1, photos.size, it.alt ?: name), Modifier.fillMaxSize())
        }
    }
    if (photos.size > 1) {
        Soft("${pager.currentPage + 1} / ${photos.size}", Modifier.padding(start = 24.dp, top = 8.dp))
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Ask(question: Question, chosen: String?, option: @Composable (value: String, chosen: Boolean) -> Unit) {
    val vi = isVietnamese()
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        val value = chosen?.let { if (question.key == "size") sizeName(it, vi) else it }
        Text(
            questionName(question, vi) + if (value == null) "" else ": $value",
            Modifier.semantics { heading() },
            style = MaterialTheme.typography.titleSmall,
        )
        if (question.values.size > 1) {
            FlowRow(Modifier.selectableGroup(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                question.values.forEach { option(it, it == chosen) }
            }
        }
    }
}

/** The dark wheel of the web page: size, price, stock, buying, pickup and delivery. */
@Composable
private fun Wheel(
    bike: BikeDetail,
    state: BikeState,
    onChoose: (String, String) -> Unit,
    onRetryNearby: () -> Unit,
    onTestRide: () -> Unit,
    onDeliveryArea: (String) -> Unit,
    buy: @Composable (Variant) -> Unit,
) {
    val vi = isVietnamese()
    val variant = state.variant
    OnWheel {
        Surface(Modifier.fillMaxWidth(), shape = MaterialTheme.shapes.large) {
            Padded {
                if (variant == null) {
                    Text(stringResource(R.string.variants_none))
                    if (!state.gear) RecallNotice(bike.slug)
                    return@Padded
                }
                questions(bike.variants).find { it.key == "size" }?.let { Sizes(bike, it, variant, state.moved, onChoose) }
                Text(
                    priceText(variant.priceVnd, variant.priceUsdMinor, isConverted(bike)),
                    Modifier.semantics { liveRegion = LiveRegionMode.Polite },
                    style = MaterialTheme.typography.headlineSmall,
                )
                RateCredit(bike.usdRate)
                Column {
                    Text(if (variant.available > 0) stringResource(if (state.gear) R.string.stock_items else R.string.stock_bikes, variant.available) else stringResource(R.string.out_of_stock))
                    when (val nearby = state.nearby) {
                        Load.Loading -> Soft(stringResource(R.string.nearby_loading))
                        is Load.Failed -> {
                            Soft(stringResource(R.string.nearby_failed))
                            TextButton(onRetryNearby) { Text(stringResource(R.string.retry)) }
                        }
                        is Load.Ready -> nearby.data.stores.forEach { (store, count) ->
                            if (count != null) {
                                val stock = if (count > 0) stringResource(R.string.store_has, count) else stringResource(R.string.store_none)
                                Soft("${store.name(vi)}: $stock")
                            }
                        }
                    }
                }
                if (!state.gear) RecallNotice(bike.slug)
                if (variant.purchasable) {
                    buy(variant)
                    Promises(state, variant, bike.cardLimitVnd, onDeliveryArea)
                    Promise(R.string.returns, stringResource(R.string.returns_text))
                }
                // Also for a size that is sold out: a store may have another one to try.
                if (!state.gear) OutlinedButton(onTestRide, Modifier.fillMaxWidth()) { Text(stringResource(R.string.ride_title)) }
            }
        }
    }
}

@Composable
internal fun RecallNotice(slug: String) {
    if (slug != "trek-marlin-6-gen-3") return
    val check = stringResource(R.string.recall_check)
    val source = stringResource(R.string.recall_source)
    val linkStyle = TextLinkStyles(SpanStyle(textDecoration = TextDecoration.Underline))
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Text(
            stringResource(R.string.recall_title),
            Modifier.semantics { heading() },
            style = MaterialTheme.typography.titleMedium,
        )
        Text(stringResource(R.string.recall_text))
        Text(buildAnnotatedString {
            withLink(LinkAnnotation.Url("https://www.trekbikes.com/us/en_US/marlin-recall-inquiry/", linkStyle)) { append(check) }
            append(" · ")
            withLink(LinkAnnotation.Url(
                "https://www.cpsc.gov/Recalls/2027/Trek-Bicycle-Recalls-Marlin-Bicycles-Due-to-Risk-of-Serious-Injury-from-Fall-Hazard",
                linkStyle,
            )) { append(source) }
        })
    }
}

/** The button, and below it how the last tap on it went. */
@Composable
private fun Buy(variant: Variant, cart: CartState, onAdd: (String) -> Unit, onOpenCart: () -> Unit) {
    Button({ onAdd(variant.sku) }, Modifier.fillMaxWidth(), enabled = !cart.busy) { Text(stringResource(R.string.add_to_cart)) }
    if (cart.adding != variant.sku) return
    Text(
        when {
            cart.busy -> stringResource(R.string.cart_updating)
            cart.notice != null -> noticeText(cart.notice)
            else -> stringResource(R.string.added_to_cart)
        },
        Modifier.semantics { liveRegion = LiveRegionMode.Polite },
    )
    if (!cart.busy) OutlinedButton(onOpenCart) { Text(stringResource(R.string.cart_view)) }
}

@Composable
private fun Sizes(bike: BikeDetail, sizes: Question, variant: Variant, moved: Moved?, onChoose: (String, String) -> Unit) {
    val vi = isVietnamese()
    if (sizes.values.size == 1 && !isRealSize(sizes.values[0])) {
        Text(stringResource(R.string.one_size))
        return
    }
    Ask(sizes, variant.options["size"]) { value, chosen ->
        val pair = pairedVariant(bike.variants, variant, "size", value)
        val name = sizeName(value, vi)
        val label = when {
            pair == null -> stringResource(R.string.not_made, name)
            pair.available < 1 -> stringResource(R.string.size_out, name)
            else -> name
        }
        Choice(label, chosen, { onChoose("size", value) }, enabled = pair != null)
    }
    moved?.let {
        val lost = sizeName(it.lost, vi)
        val now = it.now?.let { size -> sizeName(size, vi) }
        Text(
            stringResource(R.string.moved, sizeName(it.picked, vi), lost) + if (now == null) "" else " " + stringResource(R.string.moved_to, now),
            Modifier.semantics { liveRegion = LiveRegionMode.Polite },
        )
    }
}

@Composable
private fun Promises(state: BikeState, variant: Variant, limit: Long?, onDeliveryArea: (String) -> Unit) {
    val vi = isVietnamese()
    val nearby = state.nearby.data
    if (nearby != null) {
        val soonest = nearby.soonest
        Promise(
            R.string.pickup,
            if (soonest == null) stringResource(R.string.pickup_none) else stringResource(R.string.pickup_from, shopTime(soonest.slot!!, vi), soonest.store.name(vi)),
        )
    }
    val price = variant.priceVnd ?: 0L
    when {
        limit != null && price > limit -> Promise(R.string.pickup_only, stringResource(R.string.deposit_rule, formatVnd(limit, vi)))
        variant.pickupOnly -> Promise(R.string.pickup_only, stringResource(R.string.pickup_only_text))
        nearby != null -> Delivery(nearby.areas, state, price, limit, onDeliveryArea)
    }
}

@Composable
private fun Delivery(areas: Map<String, String>, state: BikeState, price: Long, limit: Long?, onDeliveryArea: (String) -> Unit) {
    val vi = isVietnamese()
    val area = state.deliveryArea?.let(areas::get)
    var open by remember { mutableStateOf(false) }
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Text(stringResource(R.string.delivery), style = MaterialTheme.typography.titleSmall)
        if (areas.isEmpty()) {
            Soft(stringResource(R.string.delivery_none))
            return@Column
        }
        BoxWithConstraints(Modifier.fillMaxWidth()) {
            OutlinedButton({ open = true }, Modifier.fillMaxWidth()) {
                Text(if (area == null) stringResource(R.string.delivery_choose_area) else stringResource(R.string.delivery_area, area))
            }
            DropdownMenu(open, { open = false }, Modifier.width(maxWidth)) {
                areas.forEach { (code, name) ->
                    DropdownMenuItem({ Text(name) }, { open = false; onDeliveryArea(code) })
                }
            }
        }
        if (area == null) return@Column
        Column(Modifier.semantics { liveRegion = LiveRegionMode.Polite }) {
            val offer = state.delivery?.data
            when {
                state.delivery == Load.Loading -> Soft(stringResource(R.string.delivery_loading))
                offer is DeliveryOffer.Refused -> Promise(R.string.pickup_only, stringResource(when (offer.reason) {
                    "delivery_weight_missing" -> R.string.pickup_only_text
                    "delivery_weight_unserved" -> R.string.delivery_weight_unserved
                    "stock_unavailable" -> R.string.delivery_stock_unavailable
                    else -> R.string.delivery_unserved
                }))
                offer is DeliveryOffer.Quote && vi && limit != null && offer.feeVnd > limit - price ->
                    Promise(R.string.pickup_only, stringResource(R.string.delivery_above_limit, formatVnd(limit, vi)))
                else -> {
                    val estimate = (offer as? DeliveryOffer.Quote)?.estimate
                    val earliest = estimate?.earliest?.let(::deliveryDate)
                    val latest = estimate?.latest?.let(::deliveryDate)
                    val text = if (earliest != null && latest != null) {
                        stringResource(R.string.delivery_range, area, earliest, latest)
                    } else stringResource(R.string.delivery_none)
                    Soft(text)
                }
            }
        }
    }
}

private fun deliveryDate(raw: String): String? = try {
    java.time.LocalDate.parse(raw).format(java.time.format.DateTimeFormatter.ofPattern("d/M/yyyy"))
} catch (_: java.time.format.DateTimeParseException) {
    null
}

@Composable
private fun Promise(title: Int, text: String) = Column(Modifier.semantics(mergeDescendants = true) {}) {
    Text(stringResource(title), style = MaterialTheme.typography.titleSmall)
    Soft(text)
}

/** What the maker says: the usual parts first, every raw line on request. */
@Composable
private fun Facts(bike: BikeDetail, gear: Boolean) {
    val vi = isVietnamese()
    val main = if (gear) gearFacts(bike.specs, vi) else mainParts(bike.specs, vi)
    val all = if (gear) main else allSpecs(bike.specs, vi)
    var everything by rememberSaveable { mutableStateOf(false) }
    Padded(Modifier.navigationBarsPadding()) {
        if (bike.description.isBlank() && all.isEmpty()) return@Padded
        Text(stringResource(if (gear) R.string.details else R.string.facts), Modifier.semantics { heading() }, style = MaterialTheme.typography.titleLarge)
        if (bike.description.isNotBlank()) Text(bike.description)
        Specs(if (everything) all else main)
        if (all.size > main.size) {
            TextButton({ everything = !everything }, Modifier.heightIn(min = 48.dp)) {
                Text(if (everything) stringResource(R.string.facts_less) else stringResource(R.string.facts_all, all.size))
            }
        }
    }
}

@Composable
private fun Specs(rows: List<Pair<String, String>>) = Column {
    rows.forEach { (name, value) ->
        // One under the other, so long values and large text need no second layout.
        Column(Modifier.fillMaxWidth().padding(vertical = 8.dp).semantics(mergeDescendants = true) {}) {
            Soft(name)
            Text(value)
        }
        HorizontalDivider()
    }
}

@Composable
private fun Padded(modifier: Modifier = Modifier, content: @Composable ColumnScope.() -> Unit) =
    Column(modifier.fillMaxWidth().padding(24.dp), verticalArrangement = Arrangement.spacedBy(16.dp), content = content)
