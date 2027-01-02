package vn.tori.shop.feature.workshop

import androidx.compose.foundation.BorderStroke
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
import androidx.compose.foundation.layout.widthIn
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
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.selected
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
import vn.tori.shop.feature.cart.CartNotice
import vn.tori.shop.feature.cart.CartState
import vn.tori.shop.feature.cart.includesAppointment
import vn.tori.shop.feature.cart.noticeText
import vn.tori.shop.feature.visit.AvailableTimes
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
import vn.tori.shop.ui.common.shopTime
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
    onChooseService: (Service?) -> Unit,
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
            Load.Loading -> Centred(Modifier.padding(padding)) {
                Text(stringResource(R.string.workshop_loading), Modifier.semantics { liveRegion = LiveRegionMode.Polite })
            }
            is Load.Failed -> ErrorWithRetry(catalogue.error, onRetry, Modifier.padding(padding), R.string.workshop_off)
            is Load.Ready -> {
                if (state.services.isEmpty() || state.stores.isEmpty()) {
                    Centred(Modifier.padding(padding)) { Text(stringResource(R.string.workshop_empty)) }
                    return@Scaffold
                }

                BoxWithConstraints(
                    Modifier.fillMaxSize().padding(padding).consumeWindowInsets(padding).imePadding(),
                    contentAlignment = Alignment.TopCenter,
                ) {
                    val wide = maxWidth >= 1080.dp
                    val service = state.selectedService
                    val rate = catalogue.data.usdRate
                    val enabled = !state.busy && !cart.busy
                    val chooser: @Composable () -> Unit = {
                        FaultCard(state, vi, enabled, onFaultWords, onSuggest, onChooseSuggested)
                        if (wide || service == null) ServiceList(state.services, service, rate, vi, enabled, onChooseService)
                    }
                    val details: @Composable () -> Unit = {
                        if (service == null) {
                            Text(stringResource(R.string.workshop_pick_prompt))
                        } else {
                            ServiceSummary(service, rate, vi, if (wide) null else ({ onChooseService(null) }), enabled)
                            SlotSection(state, vi, enabled, onChooseStore, onChooseDay, onChooseTime, onRetryTimes)
                            ActionSection(state, service, cart, vi, onBookAssessment, onContact, onAddPaidService, onOpenCart)
                        }
                    }
                    if (wide) {
                        Row(
                            Modifier.widthIn(max = 1200.dp).fillMaxSize().padding(horizontal = 24.dp),
                            horizontalArrangement = Arrangement.spacedBy(24.dp),
                        ) {
                            Column(
                                Modifier.weight(0.42f).verticalScroll(rememberScrollState()).padding(vertical = 24.dp),
                                verticalArrangement = Arrangement.spacedBy(16.dp),
                            ) { chooser() }
                            Column(
                                Modifier.weight(0.58f).verticalScroll(rememberScrollState()).padding(vertical = 24.dp),
                                verticalArrangement = Arrangement.spacedBy(16.dp),
                            ) { details() }
                        }
                    } else {
                        val scroll = rememberScrollState()
                        LaunchedEffect(service?.code) { scroll.scrollTo(0) }
                        Column(
                            Modifier.widthIn(max = 640.dp).fillMaxWidth().verticalScroll(scroll).padding(16.dp),
                            verticalArrangement = Arrangement.spacedBy(12.dp),
                        ) {
                            chooser()
                            if (service != null) details()
                        }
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
    enabled: Boolean,
    onFaultWords: (String) -> Unit,
    onSuggest: () -> Unit,
    onChooseSuggested: (String) -> Unit,
) {
    var expanded by remember(state.selectedService?.code) { mutableStateOf(false) }
    val unsafe = state.unsafe
    Card(colors = CardDefaults.cardColors(MaterialTheme.colorScheme.surface)) {
        Column(Modifier.fillMaxWidth().padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            if (unsafe) {
                Column(Modifier.semantics { liveRegion = LiveRegionMode.Polite }) {
                    Text(
                        stringResource(R.string.workshop_unsafe_title),
                        style = MaterialTheme.typography.titleSmall,
                        color = MaterialTheme.colorScheme.error,
                    )
                    Soft(stringResource(R.string.workshop_unsafe_body))
                }
            } else {
                Soft(stringResource(R.string.workshop_fault_safety))
            }
            TextButton(
                onClick = { expanded = !expanded },
                modifier = Modifier.heightIn(min = 48.dp),
            ) {
                Text(stringResource(if (expanded) R.string.workshop_hide_fault else R.string.workshop_show_fault))
            }
            if (expanded) {
                OutlinedTextField(
                    value = state.faultWords,
                    onValueChange = onFaultWords,
                    modifier = Modifier.fillMaxWidth(),
                    label = { Text(stringResource(R.string.workshop_fault_label)) },
                    minLines = 2,
                    maxLines = 4,
                    enabled = enabled,
                )
                Soft(stringResource(R.string.workshop_fault_privacy))
                val suggested = if (unsafe) {
                    state.services.find { it.assessment }
                } else {
                    state.services.find { it.code == state.suggestedCode }
                }
                if (suggested != null) {
                    Text(
                        stringResource(R.string.workshop_suggested, if (vi) suggested.nameVi else suggested.nameEn),
                        Modifier.semantics { liveRegion = LiveRegionMode.Polite },
                        style = MaterialTheme.typography.bodyMedium,
                    )
                    OutlinedButton(
                        onClick = {
                            onChooseSuggested(suggested.code)
                            expanded = false
                        },
                        modifier = Modifier.heightIn(min = 48.dp),
                        enabled = enabled,
                    ) {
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
                val askable = state.faultWords.isNotBlank() && !unsafe && state.suggestionReplied == null
                if (askable) {
                    OutlinedButton(
                        onSuggest,
                        Modifier.heightIn(min = 48.dp),
                        enabled = enabled && !state.suggestionBusy,
                    ) {
                        Text(stringResource(if (state.suggestionBusy) R.string.workshop_suggesting else R.string.workshop_ask_ai))
                    }
                    Soft(stringResource(R.string.workshop_ai_privacy))
                }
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
    enabled: Boolean,
    onChoose: (Service) -> Unit,
) {
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Text(stringResource(R.string.workshop_services_heading), Modifier.semantics { heading() }, style = MaterialTheme.typography.titleLarge)
        services.forEach { service ->
            val picked = service.code == selected?.code
            Card(
                onClick = { onChoose(service) },
                modifier = Modifier.fillMaxWidth().semantics { this.selected = picked },
                enabled = enabled,
                colors = CardDefaults.cardColors(
                    if (picked) MaterialTheme.colorScheme.surfaceVariant else MaterialTheme.colorScheme.surface,
                ),
                border = BorderStroke(1.dp, if (picked) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.outlineVariant),
            ) {
                Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    ServiceDescription(service, usdRate, vi, asHeading = false)
                }
            }
        }
        if (services.any { !it.assessment && it.priceVnd > 0 } && !vi && usdMinor(1, usdRate) != null) {
            RateCredit(usdRate)
        }
    }
}

@Composable
private fun ServiceDescription(service: Service, usdRate: UsdRate?, vi: Boolean, asHeading: Boolean) {
    val price = when {
        service.assessment -> stringResource(R.string.workshop_free_assessment)
        service.priceVnd == 0L -> stringResource(R.string.workshop_free)
        else -> workshopPrice(service.priceVnd, usdRate, vi)
    }
    Text(
        if (vi) service.nameVi else service.nameEn,
        if (asHeading) Modifier.semantics { heading() } else Modifier,
        style = if (asHeading) MaterialTheme.typography.titleLarge else MaterialTheme.typography.titleMedium,
    )
    Text(
        stringResource(R.string.workshop_service_meta, service.minutes, price),
        color = MaterialTheme.colorScheme.primary,
        style = MaterialTheme.typography.labelLarge,
    )
    serviceScopeRes(service.code)?.let { Soft(stringResource(it)) }
}

@Composable
private fun ServiceSummary(service: Service, rate: UsdRate?, vi: Boolean, onChange: (() -> Unit)?, enabled: Boolean) {
    Surface(Modifier.fillMaxWidth(), shape = MaterialTheme.shapes.large) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            ServiceDescription(service, rate, vi, asHeading = true)
            Soft(stringResource(if (service.assessment) R.string.workshop_assessment_terms else R.string.workshop_paid_terms))
            if (!vi && !service.assessment && service.priceVnd > 0 && usdMinor(1, rate) != null && onChange != null) {
                RateCredit(rate)
            }
            if (onChange != null) {
                TextButton(onChange, Modifier.heightIn(min = 48.dp), enabled = enabled) {
                    Text(stringResource(R.string.workshop_change_service))
                }
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun SlotSection(
    state: WorkshopState,
    vi: Boolean,
    enabled: Boolean,
    onChooseStore: (Int) -> Unit,
    onChooseDay: (LocalDate) -> Unit,
    onChooseTime: (String) -> Unit,
    onRetryTimes: () -> Unit,
) {
    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Text(stringResource(R.string.ride_store), Modifier.semantics { heading() }, style = MaterialTheme.typography.titleMedium)
            FlowRow(Modifier.selectableGroup(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                state.stores.forEach { store ->
                    Choice(store.name(vi), store.id == state.selectedStoreId, { onChooseStore(store.id) }, Modifier.heightIn(min = 48.dp), enabled)
                }
            }
        }
        Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Text(stringResource(R.string.ride_day), Modifier.semantics { heading() }, style = MaterialTheme.typography.titleMedium)
            var choosingDay by remember { mutableStateOf(false) }
            TextButton({ choosingDay = !choosingDay }, Modifier.heightIn(min = 48.dp), enabled = enabled) {
                Text(stringResource(R.string.workshop_change_day, shopWeekday(state.day, vi)))
            }
            if (choosingDay) {
                FlowRow(Modifier.selectableGroup(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    state.days.forEach { day ->
                        Choice(shopWeekday(day, vi), day == state.day, {
                            onChooseDay(day)
                            choosingDay = false
                        }, Modifier.heightIn(min = 48.dp), enabled)
                    }
                }
            }
        }
        Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Text(stringResource(R.string.ride_time), Modifier.semantics { heading() }, style = MaterialTheme.typography.titleMedium)
            if (state.problem?.code == "workshop_unavailable") Problem(R.string.ride_time_taken)
            when (val times = state.times) {
                Load.Loading -> Text(stringResource(R.string.ride_loading_times), Modifier.semantics { liveRegion = LiveRegionMode.Polite })
                is Load.Failed -> {
                    Problem(R.string.workshop_times_failed)
                    TextButton(onRetryTimes, Modifier.heightIn(min = 48.dp), enabled = enabled) {
                        Text(stringResource(R.string.retry))
                    }
                }
                is Load.Ready -> if (times.data.startsAt.isEmpty()) {
                    Text(stringResource(R.string.ride_no_times), Modifier.semantics { liveRegion = LiveRegionMode.Polite })
                } else {
                    AvailableTimes(times.data.startsAt, state.time, enabled, onChooseTime, R.string.workshop_change_time)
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
    vi: Boolean,
    onBookAssessment: (String) -> Unit,
    onContact: (String) -> Unit,
    onAddPaidService: () -> Unit,
    onOpenCart: () -> Unit,
) {
    val contact = state.contact
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        state.time?.let { time ->
            Surface(Modifier.fillMaxWidth(), shape = MaterialTheme.shapes.large) {
                Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    Text(stringResource(R.string.workshop_recap), Modifier.semantics { heading() }, style = MaterialTheme.typography.titleMedium)
                    state.stores.find { it.id == state.selectedStoreId }?.let { Text(it.name(vi)) }
                    Text(shopTime(time, vi))
                }
            }
        }
        if (service.assessment) {
            OutlinedTextField(
                value = contact,
                onValueChange = onContact,
                modifier = Modifier.fillMaxWidth(),
                label = { Text(stringResource(R.string.ride_contact)) },
                supportingText = { Text(stringResource(R.string.ride_contact_note)) },
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Text, imeAction = ImeAction.Done),
                singleLine = true,
                enabled = !state.busy,
            )
            state.problem?.takeUnless { it.code == "workshop_unavailable" }?.let { Problem(bookingProblem(it)) }
            Button(
                onClick = { onBookAssessment(contact) },
                modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp),
                enabled = !state.busy && state.time != null && contact.isNotBlank(),
            ) {
                Text(stringResource(R.string.workshop_book_assessment))
            }
            if (state.busy) Loading()
        } else {
            // The cart is shared: a notice about another item is not for this page.
            val notice = cart.notice?.takeIf { cart.adding == service.code }
            val confirmed = state.addedToCart && state.selectedStoreId?.let { store ->
                state.time?.let { cart.cart.includesAppointment(store, it, service.code) }
            } == true
            if (notice != null) {
                val message = if (notice == CartNotice.ERROR) stringResource(R.string.cart_unconfirmed) else noticeText(notice)
                Text(message, Modifier.semantics { liveRegion = LiveRegionMode.Polite }, color = MaterialTheme.colorScheme.error)
            }
            if (confirmed) {
                Text(stringResource(R.string.workshop_added_to_cart), Modifier.semantics { liveRegion = LiveRegionMode.Polite })
                Button(onOpenCart, Modifier.fillMaxWidth().heightIn(min = 48.dp)) { Text(stringResource(R.string.cart_view)) }
            } else if (notice == CartNotice.ERROR) {
                Button(onOpenCart, Modifier.fillMaxWidth().heightIn(min = 48.dp)) { Text(stringResource(R.string.cart_check)) }
            } else {
                Button(
                    onClick = onAddPaidService,
                    modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp),
                    enabled = !cart.busy && state.time != null,
                ) {
                    Text(stringResource(R.string.workshop_add_to_cart))
                }
                if (cart.busy && cart.adding == service.code) Loading()
            }
        }
    }
}
