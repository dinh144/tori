package vn.tori.shop.feature.visit

import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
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
            TopAppBar(title = { PageTitle(stringResource(R.string.ride_title)) }, navigationIcon = { BackButton(onBack) }, colors = pageBar())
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
        when (val bikes = state.bikes) {
            Load.Loading -> Centred(Modifier.padding(padding)) { Loading() }
            is Load.Failed -> ErrorWithRetry(bikes.error, onRetry, Modifier.padding(padding), R.string.ride_off)
            is Load.Ready -> if (state.bike == null) {
                Centred(Modifier.padding(padding)) { Text(stringResource(R.string.ride_none)) }
            } else {
                Column(
                    Modifier.padding(top = padding.calculateTopPadding()).imePadding().verticalScroll(rememberScrollState())
                        .padding(24.dp).navigationBarsPadding(),
                    verticalArrangement = Arrangement.spacedBy(24.dp),
                ) {
                    Text(stringResource(R.string.ride_note))
                    Wishes(state, bikes.data, state.bike, onStore, onBike, onDay, onTime, onRetryTimes)
                    Send(state, onBook)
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
    onDay: (LocalDate) -> Unit,
    onTime: (String) -> Unit,
    onRetryTimes: () -> Unit,
) {
    val vi = isVietnamese()
    Group(R.string.ride_store) {
        state.stores.filter { store -> bikes.any { it.storeId == store.id } }.forEach { store ->
            Choice(store.name(vi), store.id == bike.storeId, { onStore(store.id) })
        }
    }
    Group(R.string.ride_bike) {
        bikes.filter { it.storeId == bike.storeId }.forEach { item ->
            val options = optionText(mapOf("size" to item.size.orEmpty(), "finish" to item.finish.orEmpty()), vi)
            Choice(options.ifEmpty { if (vi) item.nameVi else item.nameEn }, item.variantId == bike.variantId, { onBike(item) })
        }
    }
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Heading(R.string.ride_day)
        val scroll = rememberScrollState()
        // The chosen day may be far along the row. Before the first layout the row has no width.
        LaunchedEffect(state.day, scroll.maxValue) {
            if (scroll.maxValue != Int.MAX_VALUE) scroll.animateScrollTo(scroll.maxValue * state.days.indexOf(state.day) / (state.days.size - 1))
        }
        Row(Modifier.horizontalScroll(scroll).selectableGroup(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            state.days.forEach { day -> Choice(shopWeekday(day, vi), day == state.day, { onDay(day) }) }
        }
    }
    when (val times = state.times) {
        Load.Loading -> Loading()
        is Load.Failed -> Column {
            Problem(rideProblem(times))
            TextButton(onRetryTimes) { Text(stringResource(R.string.retry)) }
        }
        is Load.Ready -> if (times.data.startsAt.isEmpty()) {
            Text(stringResource(R.string.ride_no_times), Modifier.semantics { liveRegion = LiveRegionMode.Polite })
        } else {
            Group(R.string.ride_time) { times.data.startsAt.forEach { Choice(shopClock(it), it == state.time, { onTime(it) }) } }
        }
    }
}

@Composable
private fun Send(state: TestRideState, onBook: (String) -> Unit) {
    var contact by remember { mutableStateOf("") }
    OutlinedTextField(
        value = contact,
        onValueChange = { contact = it.take(254) },
        modifier = Modifier.fillMaxWidth(),
        label = { Text(stringResource(R.string.ride_contact)) },
        supportingText = { Text(stringResource(R.string.ride_contact_note)) },
        // The mail keyboard has digits too.
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Email, imeAction = ImeAction.Done),
        singleLine = true,
    )
    state.problem?.let { Problem(rideProblem(it)) }
    Button({ onBook(contact.trim()) }, Modifier.fillMaxWidth(), enabled = !state.busy && state.time != null && contact.isNotBlank()) {
        Text(stringResource(R.string.ride_book))
    }
    if (state.busy) Loading()
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Group(title: Int, options: @Composable () -> Unit) = Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
    Heading(title)
    FlowRow(Modifier.selectableGroup(), horizontalArrangement = Arrangement.spacedBy(8.dp)) { options() }
}

@Composable
private fun Heading(title: Int) =
    Text(stringResource(title), Modifier.semantics { heading() }, style = MaterialTheme.typography.titleSmall)
