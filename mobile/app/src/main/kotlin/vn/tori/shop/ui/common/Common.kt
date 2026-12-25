package vn.tori.shop.ui.common

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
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
import vn.tori.shop.data.api.LoadError
import vn.tori.shop.data.api.UsdRate
import vn.tori.shop.data.api.assetUrl
import java.text.NumberFormat
import java.time.Instant
import java.time.LocalDate
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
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
fun Problem(error: LoadError) = Problem(if (error == LoadError.OFFLINE) R.string.error_offline else R.string.error_server)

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
fun ErrorWithRetry(error: LoadError, onRetry: () -> Unit, modifier: Modifier = Modifier, missing: Int = R.string.error_missing) {
    Centred(modifier) {
        Text(
            stringResource(
                when (error) {
                    LoadError.OFFLINE -> R.string.error_offline
                    LoadError.BUSY -> R.string.error_busy
                    LoadError.MISSING -> missing
                    LoadError.SIGN_IN -> R.string.error_sign_in
                    LoadError.SERVER -> R.string.error_server
                },
            ),
            Modifier.semantics { liveRegion = LiveRegionMode.Polite },
            textAlign = TextAlign.Center,
        )
        if (error != LoadError.MISSING) Button(onRetry) { Text(stringResource(R.string.retry)) }
    }
}

@Composable
fun Centred(modifier: Modifier = Modifier, content: @Composable () -> Unit) {
    Column(
        modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(24.dp),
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
fun priceText(vnd: Long?, usdMinor: Long?, converted: Boolean): String {
    val vi = isVietnamese()
    val amount = if (vi) vnd else usdMinor
    return when {
        amount != null -> (if (converted) "≈\u00a0" else "") + if (vi) formatVnd(amount, true) else formatUsd(amount)
        vnd == null -> stringResource(R.string.price_unverified)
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

/** Always the shop's own clock, wherever the phone is. [time] is what the server sent. */
fun shopTime(time: String, vi: Boolean) = shopTime(OffsetDateTime.parse(time).toInstant(), vi)

fun shopTime(time: Instant, vi: Boolean): String =
    DateTimeFormatter.ofPattern("EEE d/M, HH:mm", language(vi)).format(time.atZone(shopZone))

/** Only the hour, by the shop's clock. */
fun shopClock(time: String): String = clock.format(OffsetDateTime.parse(time).atZoneSameInstant(shopZone))

fun shopClock(time: Instant): String = clock.format(time.atZone(shopZone))

fun shopToday(): LocalDate = LocalDate.now(shopZone)

fun shopWeekday(day: LocalDate, vi: Boolean): String = DateTimeFormatter.ofPattern("EEE d/M", language(vi)).format(day)

/** A day with its year: a date such as "2026-12-28", or a time by the shop's clock. */
fun shopDay(value: String, vi: Boolean): String {
    val day = if ('T' in value) OffsetDateTime.parse(value).atZoneSameInstant(shopZone).toLocalDate() else LocalDate.parse(value)
    return DateTimeFormatter.ofPattern("d/M/yyyy", language(vi)).format(day)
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
