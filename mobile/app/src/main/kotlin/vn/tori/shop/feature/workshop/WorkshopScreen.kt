package vn.tori.shop.feature.workshop

import androidx.compose.foundation.BorderStroke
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
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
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
import vn.tori.shop.data.api.Service
import vn.tori.shop.data.api.UsdRate
import vn.tori.shop.feature.cart.CartState
import vn.tori.shop.feature.cart.noticeText
import vn.tori.shop.ui.common.Centred
import vn.tori.shop.ui.common.Choice
import vn.tori.shop.ui.common.ErrorWithRetry
import vn.tori.shop.ui.common.Loading
import vn.tori.shop.ui.common.PageTitle
import vn.tori.shop.ui.common.Problem
import vn.tori.shop.ui.common.RateCredit
import vn.tori.shop.ui.common.Soft
import vn.tori.shop.ui.common.isVietnamese
import vn.tori.shop.ui.common.pageBar
import vn.tori.shop.ui.common.shopClock
import vn.tori.shop.ui.common.shopWeekday
import vn.tori.shop.ui.common.usdMinor
import vn.tori.shop.ui.common.workshopPrice
import java.time.LocalDate

private fun serviceScopeRes(code: String): Int? = when (code) {
    "quick-check" -> R.string.workshop_scope_quick_check
    "ride-ready" -> R.string.workshop_scope_ride_ready
    "repair-assessment" -> R.string.workshop_scope_repair_assessment
    "fit-basics" -> R.string.workshop_scope_fit_basics
    "build-check" -> R.string.workshop_scope_build_check
    else -> null
}

private fun bookingProblem(problem: Load.Failed): Int = when {
    problem.code == BOOKING_NOT_SENT -> R.string.ride_not_sent
    problem.code == "service_unavailable" -> R.string.workshop_off
    problem.code == "workshop_unavailable" -> R.string.ride_time_taken
    problem.code == "assessment_day_limit" -> R.string.ride_day_limit
    problem.code == "assessment_open_limit" -> R.string.workshop_open_limit
    problem.status == 422 -> R.string.ride_contact_wrong
    problem.error == LoadError.OFFLINE -> R.string.error_offline
    problem.error == LoadError.BUSY -> R.string.error_busy
    problem.code == "customer_session_required" -> R.string.ride_customer_only
    problem.error == LoadError.SIGN_IN -> R.string.error_sign_in
    else -> R.string.error_server
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun WorkshopScreen(
    state: WorkshopState,
    cart: CartState,
    onRetry: () -> Unit,
    onFaultWords: (String) -> Unit,
    onSuggest: () -> Unit,
    onChooseService: (Service) -> Unit,
    onChooseSuggested: (String) -> Unit,
    onChooseStore: (Int) -> Unit,
    onChooseDay: (LocalDate) -> Unit,
    onChooseTime: (String) -> Unit,
    onRetryTimes: () -> Unit,
    onBookAssessment: (String) -> Unit,
    onContact: (String) -> Unit = {},
    onAddPaidService: () -> Unit,
    onOpenCart: () -> Unit,
    identity: Load<*> = Load.Ready(Unit),
    onVerify: () -> Unit = {},
) {
    val vi = isVietnamese()
    Scaffold(
        topBar = { TopAppBar(title = { PageTitle(stringResource(R.string.workshop_title)) }, colors = pageBar()) },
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
        when (val catalogue = state.catalogue) {
            Load.Loading -> Centred(Modifier.padding(padding)) { Loading() }
            is Load.Failed -> ErrorWithRetry(catalogue.error, onRetry, Modifier.padding(padding), R.string.workshop_off)
            is Load.Ready -> {
                if (state.services.isEmpty() || state.stores.isEmpty()) {
                    Centred(Modifier.padding(padding)) { Text(stringResource(R.string.workshop_off)) }
                    return@Scaffold
                }
                Column(
                    Modifier
                        .padding(top = padding.calculateTopPadding())
                        .imePadding()
                        .verticalScroll(rememberScrollState())
                        .padding(16.dp)
                        .navigationBarsPadding(),
                    verticalArrangement = Arrangement.spacedBy(20.dp),
                ) {
                    Text(stringResource(R.string.workshop_lead))
                    FaultCard(
                        state = state,
                        vi = vi,
                        onFaultWords = onFaultWords,
                        onSuggest = onSuggest,
                        onChooseSuggested = onChooseSuggested,
                    )
                    ServiceList(state.services, state.selectedService, catalogue.data.usdRate, vi, onChooseService)
                    val service = state.selectedService
                    if (service != null) {
                        SlotSection(
                            state = state,
                            service = service,
                            vi = vi,
                            onChooseStore = onChooseStore,
                            onChooseDay = onChooseDay,
                            onChooseTime = onChooseTime,
                            onRetryTimes = onRetryTimes,
                        )
                        ActionSection(
                            state = state,
                            service = service,
                            cart = cart,
                            onBookAssessment = onBookAssessment,
                            onContact = onContact,
                            onAddPaidService = onAddPaidService,
                            onOpenCart = onOpenCart,
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun FaultCard(
    state: WorkshopState,
    vi: Boolean,
    onFaultWords: (String) -> Unit,
    onSuggest: () -> Unit,
    onChooseSuggested: (String) -> Unit,
) {
    val suggested = if (state.unsafe) {
        state.services.find { it.code == "repair-assessment" }
    } else {
        state.suggestedCode?.let { code -> state.services.find { it.code == code } }
    }
    Card(colors = CardDefaults.cardColors(MaterialTheme.colorScheme.surface)) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            OutlinedTextField(
                value = state.faultWords,
                onValueChange = onFaultWords,
                modifier = Modifier.fillMaxWidth(),
                label = { Text(stringResource(R.string.workshop_fault_label)) },
                minLines = 2,
                maxLines = 4,
            )
            Soft(stringResource(R.string.workshop_fault_safety))
            Soft(stringResource(R.string.workshop_fault_privacy))
            if (state.unsafe) {
                Card(
                    colors = CardDefaults.cardColors(MaterialTheme.colorScheme.errorContainer),
                    modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite },
                ) {
                    Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        Text(
                            stringResource(R.string.workshop_unsafe_title),
                            style = MaterialTheme.typography.titleSmall,
                            color = MaterialTheme.colorScheme.onErrorContainer,
                        )
                        Text(
                            stringResource(R.string.workshop_unsafe_body),
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onErrorContainer,
                        )
                    }
                }
            }
            if (suggested != null) {
                val name = if (vi) suggested.nameVi else suggested.nameEn
                Text(
                    stringResource(R.string.workshop_suggested, name),
                    Modifier.semantics { liveRegion = LiveRegionMode.Polite },
                    style = MaterialTheme.typography.bodyMedium,
                )
                Button({ onChooseSuggested(suggested.code) }) {
                    Text(stringResource(R.string.workshop_choose_suggested))
                }
            } else if (state.suggestionReplied != null) {
                Soft(
                    stringResource(
                        if (state.suggestionReplied == true) R.string.workshop_suggest_none else R.string.workshop_suggest_unavailable,
                    ),
                    Modifier.semantics { liveRegion = LiveRegionMode.Polite },
                )
            }
            val askable = state.faultWords.isNotBlank() && !state.unsafe && state.suggestionReplied == null
            if (askable) {
                OutlinedButton(onSuggest, enabled = !state.suggestionBusy) {
                    Text(stringResource(if (state.suggestionBusy) R.string.workshop_suggesting else R.string.workshop_ask_ai))
                }
                Soft(stringResource(R.string.workshop_ai_privacy))
            }
        }
    }
}

@Composable
private fun ServiceList(
    services: List<Service>,
    selected: Service?,
    usdRate: UsdRate?,
    vi: Boolean,
    onChoose: (Service) -> Unit,
) {
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Text(stringResource(R.string.workshop_services_heading), Modifier.semantics { heading() }, style = MaterialTheme.typography.titleLarge)
        services.forEach { service ->
            val picked = service.code == selected?.code
            Card(
                onClick = { onChoose(service) },
                modifier = Modifier.fillMaxWidth(),
                colors = CardDefaults.cardColors(
                    if (picked) MaterialTheme.colorScheme.surfaceVariant else MaterialTheme.colorScheme.surface,
                ),
                border = if (picked) BorderStroke(2.dp, MaterialTheme.colorScheme.primary) else null,
            ) {
                Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    val price = if (service.assessment || service.priceVnd == 0L) {
                        stringResource(R.string.workshop_free)
                    } else {
                        workshopPrice(service.priceVnd, usdRate, vi)
                    }
                    Soft(stringResource(R.string.workshop_service_meta, service.minutes, price))
                    Text(if (vi) service.nameVi else service.nameEn, style = MaterialTheme.typography.titleMedium)
                    serviceScopeRes(service.code)?.let { Soft(stringResource(it)) }
                }
            }
        }
        if (services.any { !it.assessment && it.priceVnd > 0 } && usdMinor(1, usdRate) != null) {
            RateCredit(usdRate)
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun SlotSection(
    state: WorkshopState,
    service: Service,
    vi: Boolean,
    onChooseStore: (Int) -> Unit,
    onChooseDay: (LocalDate) -> Unit,
    onChooseTime: (String) -> Unit,
    onRetryTimes: () -> Unit,
) {
    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Text(if (vi) service.nameVi else service.nameEn, Modifier.semantics { heading() }, style = MaterialTheme.typography.titleLarge)
        Soft(stringResource(if (service.assessment) R.string.workshop_assessment_terms else R.string.workshop_paid_terms))
        Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Text(stringResource(R.string.ride_store), Modifier.semantics { heading() }, style = MaterialTheme.typography.titleMedium)
            FlowRow(Modifier.selectableGroup(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                state.stores.forEach { store ->
                    Choice(store.name(vi), store.id == state.selectedStoreId, { onChooseStore(store.id) })
                }
            }
        }
        Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Text(stringResource(R.string.ride_day), Modifier.semantics { heading() }, style = MaterialTheme.typography.titleMedium)
            Row(Modifier.horizontalScroll(rememberScrollState()).selectableGroup(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                state.days.forEach { day -> Choice(shopWeekday(day, vi), day == state.day, { onChooseDay(day) }) }
            }
        }
        when (val times = state.times) {
            Load.Loading -> Loading()
            is Load.Failed -> Column {
                Problem(bookingProblem(times))
                TextButton(onRetryTimes) { Text(stringResource(R.string.retry)) }
            }
            is Load.Ready -> if (times.data.startsAt.isEmpty()) {
                Text(stringResource(R.string.ride_no_times), Modifier.semantics { liveRegion = LiveRegionMode.Polite })
            } else {
                Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    Text(stringResource(R.string.ride_time), Modifier.semantics { heading() }, style = MaterialTheme.typography.titleMedium)
                    FlowRow(Modifier.selectableGroup(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        times.data.startsAt.forEach { slot -> Choice(shopClock(slot), slot == state.time, { onChooseTime(slot) }) }
                    }
                }
            }
        }
    }
}

@Composable
private fun ActionSection(
    state: WorkshopState,
    service: Service,
    cart: CartState,
    onBookAssessment: (String) -> Unit,
    onContact: (String) -> Unit,
    onAddPaidService: () -> Unit,
    onOpenCart: () -> Unit,
) {
    val contact = state.contact
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        if (service.assessment) {
            OutlinedTextField(
                value = contact,
                onValueChange = onContact,
                modifier = Modifier.fillMaxWidth(),
                label = { Text(stringResource(R.string.ride_contact)) },
                supportingText = { Text(stringResource(R.string.ride_contact_note)) },
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Text, imeAction = ImeAction.Done),
                singleLine = true,
            )
            state.problem?.let { Problem(bookingProblem(it)) }
            Button(
                onClick = { onBookAssessment(contact) },
                modifier = Modifier.fillMaxWidth(),
                enabled = !state.busy && state.time != null && contact.isNotBlank(),
            ) {
                Text(stringResource(R.string.ride_book))
            }
            if (state.busy) Loading()
        } else {
            // The cart is shared: a notice about another item is not for this page.
            cart.notice?.takeIf { cart.adding == service.code }?.let { Text(noticeText(it), Modifier.semantics { liveRegion = LiveRegionMode.Polite }, color = MaterialTheme.colorScheme.error) }
            if (state.addedToCart) {
                Text(stringResource(R.string.workshop_added_to_cart), Modifier.semantics { liveRegion = LiveRegionMode.Polite })
                OutlinedButton(onOpenCart, Modifier.fillMaxWidth()) { Text(stringResource(R.string.cart_view)) }
            }
            Button(
                onClick = onAddPaidService,
                modifier = Modifier.fillMaxWidth(),
                enabled = !cart.busy && state.time != null,
            ) {
                Text(stringResource(R.string.workshop_add_to_cart))
            }
            if (cart.busy) Loading()
        }
    }
}
