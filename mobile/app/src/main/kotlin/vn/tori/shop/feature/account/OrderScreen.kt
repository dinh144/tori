package vn.tori.shop.feature.account

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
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
import androidx.compose.ui.unit.dp
import vn.tori.shop.R
import vn.tori.shop.data.api.Delivery
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.LoadError
import vn.tori.shop.data.api.OrderDetail
import vn.tori.shop.data.api.Store
import vn.tori.shop.data.api.UnitWarranty
import vn.tori.shop.data.api.data
import vn.tori.shop.data.goodsIn
import vn.tori.shop.data.lifetime
import vn.tori.shop.data.optionText
import vn.tori.shop.data.unitName
import vn.tori.shop.ui.common.BackButton
import vn.tori.shop.ui.common.Centred
import vn.tori.shop.ui.common.ErrorWithRetry
import vn.tori.shop.ui.common.Loading
import vn.tori.shop.ui.common.PageTitle
import vn.tori.shop.ui.common.Problem
import vn.tori.shop.ui.common.Soft
import vn.tori.shop.ui.common.formatMoney
import vn.tori.shop.ui.common.isVietnamese
import vn.tori.shop.ui.common.pageBar
import vn.tori.shop.ui.common.shopClock
import vn.tori.shop.ui.common.shopDay
import vn.tori.shop.ui.common.shopTime
import vn.tori.shop.ui.common.stateText
import java.time.OffsetDateTime

/** What was ordered and where it is now. Changing it, and paying, is the shop's own page. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun OrderScreen(
    state: OrderState,
    onBack: () -> Unit,
    onRefresh: () -> Unit,
    onOpenPage: () -> Unit,
    onPay: () -> Unit,
    onSignIn: () -> Unit,
    onRequest: () -> Unit,
    onOpenVisit: (id: String) -> Unit,
    /** For the time to collect the order. */
    reminder: @Composable () -> Unit,
) {
    Scaffold(
        topBar = {
            TopAppBar(title = { PageTitle(stringResource(R.string.order)) }, navigationIcon = { BackButton(onBack) }, colors = pageBar())
        },
    ) { padding ->
        when (val order = state.order) {
            Load.Loading -> Centred(Modifier.padding(padding)) { Loading() }
            is Load.Failed -> if (order.error == LoadError.SIGN_IN) {
                Centred(Modifier.padding(padding)) {
                    Problem(R.string.error_sign_in)
                    Button(onSignIn) { Text(stringResource(R.string.sign_in)) }
                }
            } else {
                ErrorWithRetry(order.error, onRefresh, Modifier.padding(padding), R.string.order_missing)
            }
            is Load.Ready -> Column(
                Modifier.padding(top = padding.calculateTopPadding()).verticalScroll(rememberScrollState()).padding(24.dp).navigationBarsPadding(),
                verticalArrangement = Arrangement.spacedBy(16.dp),
            ) {
                state.problem?.let { Problem(it) }
                Head(order.data, onPay)
                Goods(order.data)
                Parcels(order.data, state)
                Progress(order.data, state.pickupStore, onOpenVisit, reminder)
                Warranty(order.data, state.warranty)
                Claims(order.data)
                if (order.data.aftercare.returnable.isNotEmpty() || state.warranty.data.orEmpty().any { it.canRequest }) {
                    Button(onRequest) { Text(stringResource(R.string.request)) }
                }
                OutlinedButton(onRefresh, enabled = !state.refreshing) { Text(stringResource(R.string.order_refresh)) }
                OutlinedButton(onOpenPage) { Text(stringResource(R.string.order_web)) }
            }
        }
    }
}

@Composable
private fun Head(order: OrderDetail, onPay: () -> Unit) {
    val vi = isVietnamese()
    fun money(amount: Long) = formatMoney(amount, order.currency, vi)
    Text(
        orderState(order.state, order.cancelled),
        Modifier.semantics { heading(); liveRegion = LiveRegionMode.Polite },
        style = MaterialTheme.typography.headlineSmall,
    )
    if (order.state == "pending" && !order.cancelled) {
        Text(stringResource(R.string.order_pending_note))
        if (order.totalMinor > 0) Button(onPay) { Text(stringResource(R.string.order_pay)) }
    }
    order.cash?.takeIf { it.state == "cash_due" }?.let {
        Text(
            if (it.depositMinor > 0) stringResource(R.string.order_deposit, money(it.depositMinor), money(it.amountMinor))
            else stringResource(R.string.order_cash, money(it.amountMinor)),
        )
    }
    Column {
        Text(stringResource(R.string.order_id, order.id))
        order.placedAt?.let { Text(stringResource(R.string.order_placed, shopDay(it, vi))) }
        if (order.feeMinor > 0) Text(stringResource(R.string.order_fee, money(order.feeMinor)))
        Text(stringResource(R.string.order_total, money(order.totalMinor)), style = MaterialTheme.typography.titleMedium)
    }
}

@Composable
private fun Goods(order: OrderDetail) {
    val vi = isVietnamese()
    // A swapped item stays on its line in the records; the customer has the new one.
    val swapped = order.aftercare.claims.filter { it.status == "exchanged" }.map { it.unitId }.toSet()
    Section(
        R.string.order_goods,
        order.lines.mapNotNull { line ->
            val quantity = line.quantity - order.units.count { it.lineId == line.id && it.id in swapped }
            if (quantity < 1) null else "$quantity × " + listOf(line.name, optionText(line.options, vi)).filter(String::isNotEmpty).joinToString(" · ")
        },
    )
}

@Composable
private fun Parcels(order: OrderDetail, state: OrderState) {
    if (order.shipments.isEmpty()) return
    val vi = isVietnamese()
    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Text(stringResource(R.string.delivery), Modifier.semantics { heading() }, style = MaterialTheme.typography.titleMedium)
        order.shipments.forEach { parcel ->
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text(
                    listOfNotNull(
                        stateText(parcel.status),
                        stringResource(R.string.shipment_promised, shopDay(parcel.promisedOn, vi)).takeIf { parcel.status in setOf("preparing", "allocated", "shipped") },
                        parcel.tracking?.let { stringResource(R.string.shipment_tracking, it) },
                    ).joinToString(" · "),
                )
                if (order.shipments.size > 1) goodsIn(order, parcel, vi).takeIf { it.isNotEmpty() }?.let { Soft(it) }
                if (parcel.status == "returning" || parcel.status == "returned") Text(stringResource(R.string.shipment_given_up))
                else if (parcel.status == "shipped" && parcel.missed > 0) Text(stringResource(R.string.shipment_missed))
                state.deliveries?.let { seen -> seen.deliveries.find { it.shipmentId == parcel.id }?.let { Ride(it, seen.serverTime) } }
            }
        }
        if (order.shipments.any { it.hasLeft }) {
            if (state.deliveriesLate) Problem(R.string.trip_late)
            if (state.deliveries?.deliveries?.isNotEmpty() == true) Soft(stringResource(R.string.trip_simulated))
        }
    }
}

/** Where the parcel is, in the words of frontend/src/delivery-trip.tsx. The road and its map stay on the website. */
@Composable
private fun Ride(delivery: Delivery, serverTime: String) {
    val trip = delivery.trip
    val now = when (trip.state) {
        "moving" -> when (trip.step) {
            "left" -> R.string.trip_left
            "on_way" -> R.string.trip_on_way
            else -> R.string.trip_near
        }
        "paused" -> R.string.trip_paused
        "arrived" -> R.string.trip_arrived
        "failed" -> R.string.trip_failed
        else -> null
    }
    now?.let { Text(stringResource(it), Modifier.semantics { liveRegion = LiveRegionMode.Polite }, style = MaterialTheme.typography.titleSmall) }
    if (trip.state == "moving") {
        Text(stringResource(R.string.trip_expected, shopClock(OffsetDateTime.parse(serverTime).toInstant().plusSeconds(trip.remainingSeconds.toLong()))))
    }
    if (trip.state == "arrived") Text(stringResource(R.string.trip_waiting))
    if (trip.failedReason != null) Text(stringResource(R.string.trip_reason, trip.failedReason))
    if (trip.attempt > 1) Text(stringResource(R.string.trip_attempt, trip.attempt))
    val times = trip.steps.associate { it.step to it.at } + ("delivered" to delivery.deliveredAt)
    listOf(
        "left" to R.string.trip_step_left, "on_way" to R.string.trip_on_way, "near" to R.string.trip_near, "delivered" to R.string.state_delivered,
    ).forEach { (step, name) -> times[step]?.let { Soft("${shopClock(it)} · ${stringResource(name)}") } }
}

/** When each part's warranty ends; it says so when the shop cannot know. */
@Composable
private fun Warranty(order: OrderDetail, warranty: Load<List<UnitWarranty>>) {
    if (warranty is Load.Failed) return Text(stringResource(R.string.warranty_failed))
    val units = warranty.data.orEmpty()
    if (units.isEmpty()) return
    val vi = isVietnamese()
    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Text(stringResource(R.string.warranty), Modifier.semantics { heading() }, style = MaterialTheme.typography.titleMedium)
        units.forEach { unit ->
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text(unitName(order, unit.unitId, vi), style = MaterialTheme.typography.titleSmall)
                Soft(unit.receivedAt?.let { stringResource(R.string.warranty_received, shopDay(it, vi)) } ?: stringResource(R.string.warranty_not_received))
                if (unit.terms.isEmpty()) Soft(stringResource(R.string.warranty_none))
                else if (!unit.savedWithOrder) Soft(stringResource(R.string.warranty_today))
                if (unit.receivedAt != null) {
                    unit.terms.forEach { term ->
                        val ends = when {
                            term.endsOn != null -> stringResource(R.string.warranty_until, shopDay(term.endsOn, vi))
                            term.lifetime -> stringResource(R.string.warranty_lifetime)
                            else -> stringResource(R.string.warranty_unknown)
                        }
                        Text("${if (vi) term.part.vi else term.part.en}: $ends")
                    }
                }
                unit.requests.forEach { request ->
                    Text(stringResource(R.string.warranty_request, shopDay(request.requestedAt, vi), warrantyState(request.status)))
                    Soft(request.fault)
                    request.note?.let { Text(stringResource(R.string.warranty_note, it)) }
                }
            }
        }
    }
}

@Composable
private fun Claims(order: OrderDetail) {
    val vi = isVietnamese()
    Section(
        R.string.claims,
        order.aftercare.claims.map { "${unitName(order, it.unitId, vi)} · ${claimState(it.status)} · ${shopDay(it.requestedAt, vi)}" },
    )
}

@Composable
private fun warrantyState(status: String): String = when (status) {
    "requested" -> R.string.warranty_requested
    "accepted" -> R.string.warranty_accepted
    "refused" -> R.string.warranty_refused
    "sent_to_brand" -> R.string.warranty_sent
    "repaired" -> R.string.warranty_repaired
    "closed" -> R.string.order_state_closed
    else -> null
}?.let { stringResource(it) } ?: status

@Composable
private fun claimState(status: String): String = when (status) {
    "requested" -> R.string.claim_requested
    "approved" -> R.string.claim_approved
    "received" -> R.string.claim_received
    "rejected" -> R.string.claim_rejected
    "completed" -> R.string.claim_completed
    "withdrawn" -> R.string.claim_withdrawn
    "exchanged" -> R.string.claim_exchanged
    else -> null
}?.let { stringResource(it) } ?: status

@Composable
private fun Progress(order: OrderDetail, pickupStore: Store?, onOpenVisit: (String) -> Unit, reminder: @Composable () -> Unit) {
    val vi = isVietnamese()
    if (order.appointment != null || order.canBook || order.pickupStoreId != null) {
        val visit = order.appointment
        Section(
            R.string.pickup,
            listOfNotNull(
                pickupStore?.name(vi),
                visit?.let { stateText(if (it.ready) "ready" else it.state) },
                visit?.startsAt?.takeIf { visit.state !in setOf("collected", "released") }?.let { shopTime(it, vi) },
                if (order.canBook) stringResource(R.string.order_can_book) else null,
            ),
        )
    }
    if (order.appointment?.state == "booked") reminder()
    if (order.workshop.isNotEmpty()) {
        Column {
            Text(stringResource(R.string.workshop), Modifier.semantics { heading() }, style = MaterialTheme.typography.titleMedium)
            order.workshop.forEach { visit ->
                val words = "${visit.name} · ${shopTime(visit.startsAt, vi)} · ${stateText(visit.state)}"
                if (visit.state == "booked") TextButton({ onOpenVisit(visit.id) }) { Text(words) } else Text(words)
            }
        }
    }
    Section(R.string.refunds, order.refunds.map { "${formatMoney(it.amountMinor, order.currency, vi)} · ${refundText(it.status)}" })
}

@Composable
private fun Section(title: Int, rows: List<String>) {
    if (rows.isEmpty()) return
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Text(stringResource(title), Modifier.semantics { heading() }, style = MaterialTheme.typography.titleMedium)
        rows.forEach { Text(it) }
    }
}

@Composable
private fun refundText(status: String): String = when (status) {
    "due" -> R.string.refund_due
    "cash_due" -> R.string.refund_cash_due
    "checking" -> R.string.refund_checking
    "blocked", "needs_review" -> R.string.refund_review
    "succeeded" -> R.string.refund_done
    else -> null
}?.let { stringResource(it) } ?: status
