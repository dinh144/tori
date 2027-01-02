package vn.tori.shop.feature.visit

import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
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
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import vn.tori.shop.R
import vn.tori.shop.data.BOOKING_NOT_SENT
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.LoadError
import vn.tori.shop.data.api.TestRideBike
import vn.tori.shop.data.optionText
import vn.tori.shop.ui.common.BackButton
import vn.tori.shop.ui.common.Centred
import vn.tori.shop.ui.common.Choice
import vn.tori.shop.ui.common.ErrorWithRetry
import vn.tori.shop.ui.common.Loading
import vn.tori.shop.ui.common.PageTitle
import vn.tori.shop.ui.common.Problem
import vn.tori.shop.ui.common.isVietnamese
import vn.tori.shop.ui.common.pageBar
import vn.tori.shop.ui.common.shopClock
import vn.tori.shop.ui.common.shopHour
import vn.tori.shop.ui.common.shopTime
import vn.tori.shop.ui.common.shopWeekday
import java.time.LocalDate

/** The words of errorCopy in frontend/src/workshop.tsx. */
private fun rideProblem(problem: Load.Failed): Int = when {
    problem.code == BOOKING_NOT_SENT -> R.string.ride_not_sent
    problem.code == "service_unavailable" -> R.string.ride_off
    problem.code == "workshop_unavailable" -> R.string.ride_time_taken
    problem.code == "assessment_day_limit" -> R.string.ride_day_limit
    problem.code == "assessment_open_limit" -> R.string.ride_open_limit
    problem.code == "test_ride_unavailable" -> R.string.ride_bike_gone
    problem.status == 422 -> R.string.ride_contact_wrong
    problem.error == LoadError.OFFLINE -> R.string.error_offline
    problem.error == LoadError.BUSY -> R.string.error_busy
    problem.code == "customer_session_required" -> R.string.ride_customer_only
    problem.error == LoadError.SIGN_IN -> R.string.error_sign_in
    else -> R.string.error_server
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun TestRideScreen(
    state: TestRideState,
    onBack: () -> Unit,
    onRetry: () -> Unit,
    onStore: (Int) -> Unit,
    onBike: (TestRideBike) -> Unit,
    onDay: (LocalDate) -> Unit,
    onTime: (String) -> Unit,
    onRetryTimes: () -> Unit,
    onBook: (contact: String) -> Unit,
    identity: Load<*> = Load.Ready(Unit),
    onVerify: () -> Unit = {},
) {
    Scaffold(
        topBar = {
            TopAppBar(title = { PageTitle(stringResource(R.string.ride_page)) }, navigationIcon = { BackButton(onBack) }, colors = pageBar())
        },
    ) { padding ->
        when (identity) {
            Load.Loading -> {
                Centred(Modifier.padding(padding)) { Loading() }
                return@Scaffold
            }
            is Load.Failed -> {
                ErrorWithRetry(identity.error, onVerify, Modifier.padding(padding))
                return@Scaffold
            }
            is Load.Ready -> Unit
        }
        var contact by remember { mutableStateOf("") }
        when (val bikes = state.bikes) {
            Load.Loading -> Centred(Modifier.padding(padding)) { Loading() }
            is Load.Failed -> ErrorWithRetry(bikes.error, onRetry, Modifier.padding(padding), R.string.ride_off)
            is Load.Ready -> if (state.bike == null) {
                Centred(Modifier.padding(padding)) { Text(stringResource(R.string.ride_none)) }
            } else {
                BoxWithConstraints(
                    Modifier.fillMaxSize().padding(padding).consumeWindowInsets(padding).imePadding(),
                    contentAlignment = Alignment.TopCenter,
                ) {
                    val wide = maxWidth >= 1080.dp
                    val form = Modifier.widthIn(max = if (wide) 1200.dp else 640.dp).fillMaxWidth()
                        .verticalScroll(rememberScrollState()).padding(if (wide) 24.dp else 16.dp)
                    val wishes: @Composable () -> Unit = { Wishes(state, bikes.data, state.bike, onStore, onBike) }
                    val schedule: @Composable () -> Unit = { Schedule(state, onDay, onTime, onRetryTimes) }
                    val send: @Composable () -> Unit = {
                        Send(state, state.bike, contact, { contact = it.take(254) }, onBook, recapFirst = wide)
                    }
                    if (wide) {
                        Row(form, horizontalArrangement = Arrangement.spacedBy(24.dp)) {
                            Column(Modifier.width(320.dp), verticalArrangement = Arrangement.spacedBy(16.dp)) { wishes() }
                            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(16.dp)) { schedule() }
                            Column(Modifier.width(320.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) { send() }
                        }
                    } else {
                        Column(form, verticalArrangement = Arrangement.spacedBy(12.dp)) {
                            wishes()
                            schedule()
                            send()
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun Wishes(
    state: TestRideState,
    bikes: List<TestRideBike>,
    bike: TestRideBike,
    onStore: (Int) -> Unit,
    onBike: (TestRideBike) -> Unit,
) {
    val vi = isVietnamese()
    val variants = bikes.filter { it.storeId == bike.storeId }
    var expanded by remember(bike.storeId) { mutableStateOf(false) }
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Text(bike.name(vi), Modifier.semantics { heading() }, style = MaterialTheme.typography.headlineSmall)
        Text(stringResource(R.string.ride_note), color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
    Group(R.string.ride_store) {
        state.stores.filter { store -> bikes.any { it.storeId == store.id } }.forEach { store ->
            Choice(store.name(vi), store.id == bike.storeId, { onStore(store.id) }, Modifier.heightIn(min = 48.dp), !state.busy)
        }
    }
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Heading(R.string.ride_bike)
        if (state.needsBikeChoice) Problem(R.string.ride_variant_unavailable)
        if (variants.size > 2 && !expanded) {
            Selection(
                if (state.needsBikeChoice) null else bike.options(vi),
                R.string.ride_change_bike, !state.busy,
            ) { expanded = true }
        } else {
            Options {
                variants.forEach { item ->
                    Choice(
                        item.options(vi), item == bike && !state.needsBikeChoice,
                        {
                            onBike(item)
                            expanded = false
                        }, Modifier.heightIn(min = 48.dp), !state.busy,
                    )
                }
            }
        }
    }
}

@Composable
private fun Schedule(
    state: TestRideState,
    onDay: (LocalDate) -> Unit,
    onTime: (String) -> Unit,
    onRetryTimes: () -> Unit,
) {
    val vi = isVietnamese()
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Heading(R.string.ride_date)
        val scroll = rememberScrollState()
        LaunchedEffect(state.day, scroll.maxValue) {
            if (scroll.maxValue != Int.MAX_VALUE && state.days.size > 1) {
                scroll.scrollTo(scroll.maxValue * state.days.indexOf(state.day).coerceAtLeast(0) / (state.days.size - 1))
            }
        }
        Row(Modifier.horizontalScroll(scroll).selectableGroup(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            state.days.forEach { day ->
                Choice(shopWeekday(day, vi), day == state.day, { onDay(day) }, Modifier.heightIn(min = 48.dp), !state.busy)
            }
        }
    }
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Heading(R.string.ride_time)
        val lostTime = state.problem?.code == "workshop_unavailable"
        if (lostTime) Problem(R.string.ride_time_taken)
        when (val times = state.times) {
            Load.Loading -> Text(stringResource(R.string.ride_loading_times), Modifier.semantics { liveRegion = LiveRegionMode.Polite })
            is Load.Failed -> Problem(rideProblem(times))
            is Load.Ready -> if (times.data.startsAt.isEmpty()) {
                Text(stringResource(R.string.ride_no_times), Modifier.semantics { liveRegion = LiveRegionMode.Polite })
            } else {
                AvailableTimes(times.data.startsAt, state.time, !state.busy && !state.needsBikeChoice, onTime)
            }
        }
        if (state.times !is Load.Loading && (lostTime || state.times is Load.Failed)) {
            TextButton(onRetryTimes, Modifier.heightIn(min = 48.dp), enabled = !state.busy) {
                Text(stringResource(if (lostTime) R.string.ride_reload_times else R.string.retry))
            }
        }
    }
}

@Composable
internal fun AvailableTimes(
    starts: List<String>,
    selected: String?,
    enabled: Boolean,
    onTime: (String) -> Unit,
    changeLabel: Int = R.string.ride_change_time,
) {
    val groups = remember(starts) { starts.groupBy(::period).toSortedMap() }
    val selectedPeriod = selected?.let(::period)
    var group by remember(groups, selectedPeriod) { mutableStateOf(selectedPeriod ?: groups.firstKey()) }
    var expanded by remember(selected) { mutableStateOf(selected == null) }
    if (selected != null && !expanded) {
        Selection(shopClock(selected), changeLabel, enabled) { expanded = true }
    } else {
        if (groups.size > 1) {
            Options {
                groups.keys.forEach { period ->
                    Choice(stringResource(period.label), group == period, { group = period }, Modifier.heightIn(min = 48.dp), enabled)
                }
            }
        } else if (group != Period.OTHER) {
            Text(stringResource(group.label), style = MaterialTheme.typography.titleSmall)
        }
        Options {
            groups.getValue(group).forEach { time ->
                Choice(shopClock(time), time == selected, {
                    onTime(time)
                    expanded = false
                }, Modifier.heightIn(min = 48.dp), enabled)
            }
        }
    }
}

private enum class Period(val label: Int) {
    MORNING(R.string.ride_morning),
    AFTERNOON(R.string.ride_afternoon),
    EVENING(R.string.ride_evening),
    OTHER(R.string.ride_other_times),
}

private fun period(time: String): Period {
    val hour = shopHour(time) ?: return Period.OTHER
    return when {
        hour < 12 -> Period.MORNING
        hour < 18 -> Period.AFTERNOON
        else -> Period.EVENING
    }
}

@Composable
private fun Send(
    state: TestRideState,
    bike: TestRideBike,
    contact: String,
    onContact: (String) -> Unit,
    onBook: (String) -> Unit,
    recapFirst: Boolean,
) {
    val recap: @Composable () -> Unit = {
        if (!state.needsBikeChoice && state.time != null) Recap(state, bike, state.time)
    }
    if (recapFirst) recap()
    OutlinedTextField(
        value = contact,
        onValueChange = onContact,
        modifier = Modifier.fillMaxWidth(),
        label = { Text(stringResource(R.string.ride_contact)) },
        supportingText = { Text(stringResource(R.string.ride_contact_note)) },
        // The mail keyboard has digits too.
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Email, imeAction = ImeAction.Done),
        singleLine = true,
        enabled = !state.busy,
    )
    if (!recapFirst) recap()
    state.problem?.takeUnless { it.code == "workshop_unavailable" }?.let { Problem(rideProblem(it)) }
    Button(
        { onBook(contact.trim()) }, Modifier.fillMaxWidth().heightIn(min = 48.dp),
        enabled = !state.busy && !state.needsBikeChoice && state.time != null && contact.isNotBlank(),
    ) {
        Text(stringResource(if (state.problem?.error == LoadError.OFFLINE) R.string.retry else R.string.ride_confirm))
    }
    if (state.busy) Loading()
}

@Composable
private fun Recap(state: TestRideState, bike: TestRideBike, time: String) {
    val vi = isVietnamese()
    Surface(Modifier.fillMaxWidth(), shape = MaterialTheme.shapes.large) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Heading(R.string.ride_recap)
            state.stores.firstOrNull { it.id == bike.storeId }?.let { Text(it.name(vi)) }
            Text(shopTime(time, vi))
            Text(bike.options(vi))
        }
    }
}

@Composable
private fun Group(title: Int, options: @Composable () -> Unit) = Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
    Heading(title)
    Options(options)
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Options(options: @Composable () -> Unit) =
    FlowRow(Modifier.selectableGroup(), horizontalArrangement = Arrangement.spacedBy(8.dp)) { options() }

@Composable
private fun Selection(value: String?, action: Int, enabled: Boolean, onChange: () -> Unit) {
    val name = stringResource(action)
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        if (value != null) Text(value, Modifier.weight(1f))
        TextButton(onChange, Modifier.heightIn(min = 48.dp).semantics { contentDescription = name }, enabled = enabled) {
            Text(stringResource(R.string.ride_change))
        }
    }
}

private fun TestRideBike.name(vi: Boolean) = if (vi) nameVi else nameEn

private fun TestRideBike.options(vi: Boolean) =
    optionText(mapOf("size" to size.orEmpty(), "finish" to finish.orEmpty()), vi).ifEmpty { name(vi) }

@Composable
private fun Heading(title: Int) =
    Text(stringResource(title), Modifier.semantics { heading() }, style = MaterialTheme.typography.titleSmall)
