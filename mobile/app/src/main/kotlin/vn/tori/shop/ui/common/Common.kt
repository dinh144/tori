package vn.tori.shop.ui.common

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import coil3.compose.AsyncImage
import vn.tori.shop.BuildConfig
import vn.tori.shop.R
import vn.tori.shop.data.api.BikeCard
import vn.tori.shop.data.api.LoadError
import vn.tori.shop.data.api.UsdRate
import vn.tori.shop.data.api.assetUrl
import vn.tori.shop.data.instantOf
import java.math.BigDecimal
import java.math.RoundingMode
import java.text.NumberFormat
import java.time.Instant
import java.time.LocalDate
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.format.DateTimeParseException
import java.util.Currency
import java.util.Locale

/** True when the app speaks Vietnamese. Follows the texts, so it can never disagree with them. */
@Composable
fun isVietnamese() = stringResource(R.string.api_locale) == "vi"

/** The bar has the colour of the page, as --header on the web. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun pageBar() = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.background)

/** The title in the bar, a heading for TalkBack. */
@Composable
fun PageTitle(text: String) = Text(text, Modifier.semantics { heading() })

@Composable
fun Loading(modifier: Modifier = Modifier) {
    val loading = stringResource(R.string.loading)
    CircularProgressIndicator(modifier.semantics { contentDescription = loading })
}

@Composable
fun Problem(error: LoadError) = Problem(
    when (error) {
        LoadError.OFFLINE -> R.string.error_offline
        LoadError.COOKIE -> R.string.error_cookie
        else -> R.string.error_server
    },
)

@Composable
fun Problem(text: Int) =
    Text(stringResource(text), Modifier.semantics { liveRegion = LiveRegionMode.Polite }, color = MaterialTheme.colorScheme.error)

/** The words of frontend/src/customer-order.tsx; a state this version does not know is shown as it came. */
@Composable
fun stateText(state: String): String = when (state) {
    "held", "reserved" -> R.string.state_held
    "booked" -> R.string.state_booked
    "ready" -> R.string.state_ready
    "collected" -> R.string.state_collected
    "released" -> R.string.state_released
    "preparing", "allocated" -> R.string.state_preparing
    "shipped" -> R.string.state_shipped
    "delivered" -> R.string.state_delivered
    "returning" -> R.string.state_returning
    "returned" -> R.string.state_returned
    "cancelled", "cancelled_by_customer" -> R.string.state_cancelled
    "cancelled_by_shop" -> R.string.state_cancelled_by_shop
    "checked_in" -> R.string.state_checked_in
    "completed" -> R.string.state_completed
    "no_show" -> R.string.state_no_show
    "corrected" -> R.string.state_corrected
    else -> null
}?.let { stringResource(it) } ?: state

@Composable
fun ErrorWithRetry(
    error: LoadError,
    onRetry: () -> Unit,
    modifier: Modifier = Modifier,
    missing: Int = R.string.error_missing,
    server: Int = R.string.error_server,
    scrollable: Boolean = true,
) {
    Centred(modifier, scrollable = scrollable) {
        Text(
            stringResource(
                when (error) {
                    LoadError.OFFLINE -> R.string.error_offline
                    LoadError.BUSY -> R.string.error_busy
                    LoadError.MISSING -> missing
                    LoadError.SIGN_IN -> R.string.error_sign_in
                    LoadError.COOKIE -> R.string.error_cookie
                    LoadError.SERVER -> server
                },
            ),
            Modifier.semantics { liveRegion = LiveRegionMode.Polite },
            textAlign = TextAlign.Center,
        )
        if (error != LoadError.MISSING) Button(onRetry) { Text(stringResource(R.string.retry)) }
    }
}

@Composable
fun Centred(
    modifier: Modifier = Modifier,
    scrollable: Boolean = true,
    content: @Composable () -> Unit,
) {
    val bounds = if (scrollable) Modifier.fillMaxSize().verticalScroll(rememberScrollState()) else Modifier.fillMaxWidth()
    Column(
        modifier.then(bounds).padding(24.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp, Alignment.CenterVertically),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) { content() }
}

/** A photo from the shop or a maker's site; says so when it does not arrive. */
@Composable
fun ShopImage(path: String, description: String?, modifier: Modifier = Modifier) {
    var failed by remember(path) { mutableStateOf(false) }
    Box(modifier, Alignment.Center) {
        AsyncImage(assetUrl(BuildConfig.ORIGIN, path), description, Modifier.fillMaxSize(), onError = { failed = true })
        // Black on the photos' white ground, in both themes.
        if (failed) Text(stringResource(R.string.photo_failed), Modifier.padding(8.dp), Color.Black, textAlign = TextAlign.Center)
    }
}

/** The photo of a product, without a description: the name beside it says what it shows. A quiet drawing when there is no photo. */
@Composable
fun CardPhoto(card: BikeCard, modifier: Modifier = Modifier) {
    // The makers' photos have a white ground, in the dark theme too.
    if (card.posterPath != null) return ShopImage(card.posterPath, description = null, modifier.background(Color.White))
    Box(modifier.background(MaterialTheme.colorScheme.surfaceVariant), Alignment.Center) {
        Icon(
            painterResource(if (card.kind == "bike") R.drawable.ic_bike else R.drawable.ic_gear),
            stringResource(R.string.photo_none),
            Modifier.size(40.dp),
            tint = MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}

/** For a text button among texts: its words, 12 dp inside the button, line up with theirs. */
val LineUp = Modifier.offset(x = (-12).dp)

@Composable
fun BackButton(onBack: () -> Unit, modifier: Modifier = Modifier) {
    IconButton(onBack, modifier) { Icon(painterResource(R.drawable.ic_back), stringResource(R.string.back)) }
}

/** One of several answers to a question; [description] replaces the label for TalkBack. */
@Composable
fun Choice(
    label: String,
    selected: Boolean,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    description: String? = null,
) {
    FilterChip(
        selected = selected,
        onClick = onClick,
        label = { Text(label, if (description == null) Modifier else Modifier.semantics { contentDescription = description }) },
        modifier = modifier.semantics { role = Role.RadioButton },
        enabled = enabled,
        shape = MaterialTheme.shapes.extraLarge,
    )
}

/** Dong in Vietnamese and dollars in English, as on the web; ≈ marks a price converted from the maker's price abroad. */
@Composable
fun priceText(vnd: Long?, usdMinor: Long?, converted: Boolean, fallbackToVnd: Boolean = false): String {
    val vi = isVietnamese()
    val prefix = if (converted) "≈\u00a0" else ""
    return when {
        !vi && usdMinor != null -> prefix + formatUsd(usdMinor)
        vnd == null -> stringResource(R.string.price_unverified)
        vi || fallbackToVnd -> prefix + formatVnd(vnd, vi)
        else -> stringResource(R.string.price_no_usd)
    }
}

fun formatVnd(amount: Long, vi: Boolean): String =
    NumberFormat.getCurrencyInstance(if (vi) Locale.forLanguageTag("vi-VN") else Locale.US).apply {
        currency = Currency.getInstance("VND")
        maximumFractionDigits = 0
    }.format(amount)

/** What a customer paid or will pay, in the currency of the order. */
fun formatMoney(minor: Long, currency: String, vi: Boolean) = if (currency == "USD") formatUsd(minor) else formatVnd(minor, vi)

/** US cents for a price in dong, rounded as the server does (charge_minor in backend/tori/rates.py): half up, at least one cent. */
fun usdMinor(vnd: Long, rate: UsdRate?): Long? {
    val perUsd = rate?.vndPerUsd?.toBigDecimalOrNull()?.takeIf { it > BigDecimal.ZERO } ?: return null
    val rounded = runCatching {
        BigDecimal.valueOf(vnd).movePointRight(2).divide(perUsd, 0, RoundingMode.HALF_UP).longValueExact()
    }.getOrNull() ?: return null
    return if (vnd > 0) maxOf(1L, rounded) else rounded
}

/** Dong in Vietnamese; in English, dollars by the server's rate, or dong when there is no rate. */
fun workshopPrice(vnd: Long, rate: UsdRate?, vi: Boolean): String {
    if (vi) return formatVnd(vnd, true)
    return usdMinor(vnd, rate)?.let { formatMoney(it, "USD", false) } ?: formatVnd(vnd, false)
}

/** Always the shop's own clock, wherever the phone is. [time] is what the server sent; what cannot be read is shown as it came. */
fun shopTime(time: String, vi: Boolean): String = instantOf(time)?.let { shopTime(it, vi) } ?: time

fun shopTime(time: Instant, vi: Boolean): String =
    DateTimeFormatter.ofPattern("EEE d/M, HH:mm", language(vi)).format(time.atZone(shopZone))

/** Only the hour, by the shop's clock. */
fun shopClock(time: String): String = instantOf(time)?.let { shopClock(it) } ?: time

fun shopClock(time: Instant): String = clock.format(time.atZone(shopZone))

fun shopHour(time: String): Int? = instantOf(time)?.atZone(shopZone)?.hour

fun shopToday(): LocalDate = LocalDate.now(shopZone)

fun shopWeekday(day: LocalDate, vi: Boolean): String = DateTimeFormatter.ofPattern("EEE d/M", language(vi)).format(day)

/** A day with its year: a date such as "2026-12-28", or a time by the shop's clock. */
fun shopDay(value: String, vi: Boolean): String = try {
    val day = if ('T' in value) OffsetDateTime.parse(value).atZoneSameInstant(shopZone).toLocalDate() else LocalDate.parse(value)
    DateTimeFormatter.ofPattern("d/M/yyyy", language(vi)).format(day)
} catch (_: DateTimeParseException) {
    value
}

private val clock = DateTimeFormatter.ofPattern("HH:mm", Locale.ROOT)
private val shopZone = ZoneId.of("Asia/Ho_Chi_Minh")
private fun language(vi: Boolean) = if (vi) Locale.forLanguageTag("vi-VN") else Locale.UK

@Composable
fun Soft(text: String, modifier: Modifier = Modifier) =
    Text(text, modifier, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)

private fun formatUsd(minor: Long): String = NumberFormat.getCurrencyInstance(Locale.US).format(minor.toBigDecimal().movePointLeft(2))

/** Whose exchange rate the dollar prices use. The source asks for this line. */
@Composable
fun RateCredit(rate: UsdRate?, modifier: Modifier = Modifier) {
    if (rate == null || isVietnamese()) return
    val source = if (rate.source == "ExchangeRate-API") "Rates By Exchange Rate API (exchangerate-api.com)" else rate.source
    Text(
        stringResource(R.string.rate_credit, source, rate.effectiveOn),
        modifier,
        style = MaterialTheme.typography.bodySmall,
        color = MaterialTheme.colorScheme.onSurfaceVariant,
    )
}
