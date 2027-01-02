package vn.tori.shop.feature.bike

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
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
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.rotate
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
import kotlinx.coroutines.launch
import vn.tori.shop.R
import vn.tori.shop.data.DeliveryOffer
import vn.tori.shop.data.Nearby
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

private const val MARLIN_RECALL_SLUG = "trek-marlin-6-gen-3"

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
    val bike = state.bike.data
    val variant = state.variant
    // Gear keeps purchase with the selected part. For the recalled bike the warning goes first.
    val inlineBuy = state.gear || bike?.slug == MARLIN_RECALL_SLUG
    val buy: @Composable () -> Unit = {
        if (bike != null && variant != null && variant.purchasable) {
            Buy(variant, cart, onAdd, onOpenCart)
        }
    }
    BoxWithConstraints(Modifier.fillMaxSize()) {
        val wide = maxWidth >= 840.dp
        Scaffold(
            topBar = {
                TopAppBar(
                    title = { Text(stringResource(if (state.gear) R.string.gear else R.string.bike_title)) },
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
            },
            bottomBar = {
                if (!wide && !inlineBuy && bike != null && variant?.purchasable == true) {
                    OnWheel {
                        Surface { Column(Modifier.navigationBarsPadding().padding(horizontal = 16.dp)) { buy() } }
                    }
                }
            },
        ) { padding ->
            when (val load = state.bike) {
                Load.Loading -> Column(
                    Modifier.padding(padding).fillMaxSize().verticalScroll(rememberScrollState()),
                    horizontalAlignment = Alignment.CenterHorizontally,
                ) {
                    Box(Modifier.widthIn(max = 640.dp).then(photoFrame()).background(MaterialTheme.colorScheme.surfaceVariant), Alignment.Center) {
                        Loading()
                    }
                    Text(stringResource(if (state.gear) R.string.product_loading else R.string.bike_loading), Modifier.padding(16.dp))
                }
                is Load.Failed -> ErrorWithRetry(
                    load.error, onRetry, Modifier.padding(padding), if (state.gear) R.string.error_product_missing else R.string.error_missing,
                    server = if (state.gear) R.string.error_product_load else R.string.error_server,
                )
                is Load.Ready -> Box(Modifier.fillMaxSize().padding(padding), Alignment.TopCenter) {
                    val product = load.data
                    val photos = photos(product, variant)
                    val gallery: @Composable () -> Unit = {
                        Photos(photos, product.name, variant?.media?.glbPath, onOpen3d, gear = state.gear)
                    }
                    val returnsWithFacts = state.gear && variant?.purchasable == true
                    val details: @Composable () -> Unit = {
                        Head(product)
                        if (!state.gear) Price(product, variant)
                        Wheel(product, state, photos, onChoose, onRetryNearby, if (inlineBuy) buy else null)
                        if (state.gear && variant != null) {
                            Surface(shape = MaterialTheme.shapes.large) {
                                Padded {
                                    Text(
                                        stringResource(R.string.gear_fulfilment),
                                        Modifier.semantics { heading() },
                                        style = MaterialTheme.typography.titleLarge,
                                    )
                                    NearbyStock(state.nearby, onRetryNearby)
                                    if (variant.purchasable) Promises(state, variant, product.cardLimitVnd, onDeliveryArea)
                                }
                            }
                        } else if (variant != null) {
                            OutlinedButton(onTestRide, Modifier.fillMaxWidth()) { Text(stringResource(R.string.ride_title)) }
                            if (variant.purchasable) {
                                Promises(state, variant, product.cardLimitVnd, onDeliveryArea)
                                Promise(R.string.returns, stringResource(R.string.returns_text))
                            }
                        }
                    }
                    if (wide) {
                        Row(
                            Modifier.widthIn(max = 1200.dp).fillMaxSize().padding(horizontal = 24.dp),
                            horizontalArrangement = Arrangement.spacedBy(24.dp),
                        ) {
                            Column(Modifier.weight(if (state.gear) 0.60f else 0.58f).verticalScroll(rememberScrollState())) {
                                gallery()
                                Facts(product, state.gear, returnsWithFacts)
                            }
                            Column(Modifier.weight(if (state.gear) 0.40f else 0.42f)) {
                                Padded(Modifier.weight(1f).verticalScroll(rememberScrollState())) { details() }
                                if (!inlineBuy) OnWheel { buy() }
                            }
                        }
                    } else {
                        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState())) {
                            gallery()
                            Padded { details() }
                            Facts(product, state.gear, returnsWithFacts)
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun Head(bike: BikeDetail) {
    Column {
        Soft(if (bike.demo) "${bike.categoryName} · ${stringResource(R.string.demo)}" else bike.categoryName)
        Text(bike.name, Modifier.semantics { heading() }, style = MaterialTheme.typography.headlineMedium)
    }
}

@Composable
private fun Price(bike: BikeDetail, variant: Variant?) {
    if (variant != null) {
        Text(
            priceText(variant.priceVnd, variant.priceUsdMinor, isConverted(bike), fallbackToVnd = true),
            Modifier.semantics { liveRegion = LiveRegionMode.Polite },
            style = MaterialTheme.typography.headlineSmall,
        )
        if (!isVietnamese() && variant.priceUsdMinor == null && variant.priceVnd != null) {
            Soft(stringResource(R.string.price_vnd_notice))
        } else {
            RateCredit(bike.usdRate)
        }
    }
}

private fun photoFrame() = Modifier.fillMaxWidth().aspectRatio(3f / 2f)

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Photos(photos: List<Photo>, name: String, model: String?, onOpen3d: (String) -> Unit, gear: Boolean) {
    val pager = rememberPagerState { photos.size }
    if (photos.isEmpty()) {
        Box(photoFrame().background(MaterialTheme.colorScheme.surfaceVariant), Alignment.Center) {
            Text(stringResource(R.string.photo_none), color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    } else {
        // Another colour puts its own photo first.
        LaunchedEffect(photos) { pager.scrollToPage(0) }
        HorizontalPager(pager, photoFrame().background(Color.White)) { page ->
            photos.getOrNull(page)?.let {
                ShopImage(it.url, stringResource(R.string.photo_of, page + 1, photos.size, it.alt ?: name), Modifier.fillMaxSize())
            }
        }
    }
    val showCount = photos.size > 1 || gear && photos.isNotEmpty()
    if (showCount || model != null) {
        FlowRow(Modifier.padding(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(12.dp), verticalArrangement = Arrangement.Center) {
            val count = "${pager.currentPage + 1} / ${photos.size}"
            if (gear && photos.size > 1) {
                val scope = rememberCoroutineScope()
                Row(verticalAlignment = Alignment.CenterVertically) {
                    IconButton(
                        onClick = { scope.launch { pager.scrollToPage((pager.currentPage - 1).coerceAtLeast(0)) } },
                        enabled = pager.currentPage > 0,
                    ) { Icon(painterResource(R.drawable.ic_back), stringResource(R.string.photo_previous)) }
                    Soft(count)
                    IconButton(
                        onClick = { scope.launch { pager.scrollToPage((pager.currentPage + 1).coerceAtMost(photos.lastIndex)) } },
                        enabled = pager.currentPage < photos.lastIndex,
                    ) { Icon(painterResource(R.drawable.ic_back), stringResource(R.string.photo_next), Modifier.rotate(180f)) }
                }
            } else if (showCount) {
                Soft(count, Modifier.padding(vertical = 12.dp))
            }
            if (model != null) OutlinedButton({ onOpen3d(model) }) { Text(stringResource(R.string.bike_view_3d)) }
        }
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

@Composable
private fun Wheel(
    bike: BikeDetail,
    state: BikeState,
    photos: List<Photo>,
    onChoose: (String, String) -> Unit,
    onRetryNearby: () -> Unit,
    buy: (@Composable () -> Unit)?,
) {
    val variant = state.variant
    if (state.gear) {
        if (variant == null) {
            Text(stringResource(R.string.variants_none))
            return
        }
        Options(bike, state, variant, photos, onChoose)
        Price(bike, variant)
        Stock(variant, R.string.stock_items)
        buy?.invoke()
        return
    }
    OnWheel {
        Surface(Modifier.fillMaxWidth(), shape = MaterialTheme.shapes.large) {
            Padded {
                if (variant == null) {
                    Text(stringResource(R.string.variants_none))
                    RecallNotice(bike.slug)
                    return@Padded
                }
                Options(bike, state, variant, photos, onChoose)
                Column {
                    Stock(variant, R.string.stock_bikes)
                    NearbyStock(state.nearby, onRetryNearby)
                }
                RecallNotice(bike.slug)
                buy?.invoke()
            }
        }
    }
}

@Composable
private fun Options(
    bike: BikeDetail, state: BikeState, variant: Variant, photos: List<Photo>, onChoose: (String, String) -> Unit,
) {
    questions(bike.variants).forEach { question ->
        if (question.key == "size") {
            if (state.gear && question.values.singleOrNull()?.let { !isRealSize(it) } == true) return@forEach
            Sizes(bike, question, variant, state.moved, onChoose)
        } else {
            Ask(question, variant.options[question.key]) { value, chosen ->
                val exists = question.key == "finish" || pairedVariant(bike.variants, variant, question.key, value) != null
                val label = if (exists) value else stringResource(R.string.not_made, value)
                Choice(label, chosen, { onChoose(question.key, value) }, enabled = exists)
            }
        }
    }
    val finish = variant.options["finish"]
    val shown = photos.firstOrNull()?.colour
    if (finish != null && shown != null && finish != shown) {
        Soft(stringResource(R.string.photo_other_colour, shown, finish))
    }
}

@Composable
private fun Stock(variant: Variant, inStock: Int) {
    Text(if (variant.available > 0) stringResource(inStock, variant.available) else stringResource(R.string.out_of_stock))
}

@Composable
private fun NearbyStock(nearby: Load<Nearby>, onRetry: () -> Unit) = Column {
    val vi = isVietnamese()
    when (nearby) {
        Load.Loading -> Soft(stringResource(R.string.nearby_loading))
        is Load.Failed -> {
            Soft(stringResource(R.string.nearby_failed))
            TextButton(onRetry) { Text(stringResource(R.string.retry)) }
        }
        is Load.Ready -> nearby.data.stores.forEach { (store, count) ->
            if (count != null) {
                val stock = if (count > 0) stringResource(R.string.store_has, count) else stringResource(R.string.store_none)
                Soft("${store.name(vi)}: $stock")
            }
        }
    }
}

@Composable
internal fun RecallNotice(slug: String) {
    if (slug != MARLIN_RECALL_SLUG) return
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

@Composable
private fun Buy(variant: Variant, cart: CartState, onAdd: (String) -> Unit, onOpenCart: () -> Unit) {
    val adding = cart.adding == variant.sku
    val confirmed = adding && !cart.busy && cart.notice == null &&
        cart.cart?.lines?.any { it.sku == variant.sku && it.quantity > 0 } == true
    val unconfirmed = adding && !cart.busy && !confirmed && cart.notice?.refused != true
    Column(Modifier.fillMaxWidth().padding(vertical = 8.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
        if (adding) {
            val status = when {
                cart.busy -> stringResource(R.string.cart_updating)
                cart.notice != null -> noticeText(cart.notice)
                confirmed -> stringResource(R.string.added_to_cart)
                else -> stringResource(R.string.cart_unconfirmed)
            }
            Text(status, Modifier.semantics { liveRegion = LiveRegionMode.Polite })
        }
        Button(
            onClick = if (confirmed || unconfirmed) onOpenCart else ({ onAdd(variant.sku) }),
            modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp),
            enabled = !cart.busy,
        ) {
            Text(stringResource(when {
                confirmed -> R.string.cart_view
                unconfirmed -> R.string.cart_check
                else -> R.string.add_to_cart
            }))
        }
    }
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
    val price = variant.priceVnd ?: 0L
    val pickupOnly = when {
        limit != null && price > limit -> stringResource(R.string.deposit_rule, formatVnd(limit, vi))
        variant.pickupOnly -> stringResource(R.string.pickup_only_text)
        else -> null
    }
    val pickup = nearby?.let {
        val soonest = it.soonest
        if (soonest == null) stringResource(R.string.pickup_none)
        else stringResource(R.string.pickup_from, shopTime(soonest.slot!!, vi), soonest.store.name(vi))
    }
    if (pickupOnly != null) {
        Promise(R.string.pickup_only, listOfNotNull(pickup, pickupOnly).joinToString("\n"))
    } else if (nearby != null && pickup != null) {
        Promise(R.string.pickup, pickup)
        Delivery(nearby.areas, state, price, limit, onDeliveryArea)
    }
}

@Composable
private fun Delivery(areas: Map<String, String>, state: BikeState, price: Long, limit: Long?, onDeliveryArea: (String) -> Unit) {
    val vi = isVietnamese()
    val selectedArea = state.deliveryArea
    val area = selectedArea?.let(areas::get)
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
        if (selectedArea == null || area == null) return@Column
        Column(Modifier.semantics { liveRegion = LiveRegionMode.Polite }) {
            val offer = state.delivery?.data
            when {
                state.delivery == Load.Loading -> Soft(stringResource(R.string.delivery_loading))
                state.gear && state.delivery is Load.Failed -> {
                    Soft(stringResource(R.string.delivery_failed))
                    TextButton({ onDeliveryArea(selectedArea) }) { Text(stringResource(R.string.retry)) }
                }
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
private fun Facts(bike: BikeDetail, gear: Boolean, showReturns: Boolean) {
    val vi = isVietnamese()
    val main = if (gear) gearFacts(bike.specs, vi) else mainParts(bike.specs, vi)
    val all = if (gear) main else allSpecs(bike.specs, vi)
    var everything by rememberSaveable { mutableStateOf(false) }
    Padded {
        if (bike.description.isNotBlank() || all.isNotEmpty()) {
            Text(stringResource(if (gear) R.string.details else R.string.facts), Modifier.semantics { heading() }, style = MaterialTheme.typography.titleLarge)
            if (bike.description.isNotBlank()) Text(bike.description)
            Specs(if (everything) all else main)
            if (all.size > main.size) {
                TextButton({ everything = !everything }, Modifier.heightIn(min = 48.dp)) {
                    Text(if (everything) stringResource(R.string.facts_less) else stringResource(R.string.facts_all, all.size))
                }
            }
        }
        if (showReturns) Promise(R.string.returns, stringResource(R.string.returns_text))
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
    Column(modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp), content = content)
