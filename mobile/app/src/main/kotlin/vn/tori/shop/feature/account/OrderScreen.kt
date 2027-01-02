package vn.tori.shop.feature.account

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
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
import kotlinx.serialization.json.intOrNull
import vn.tori.shop.R
import vn.tori.shop.data.api.Delivery
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.LoadError
import vn.tori.shop.data.api.OrderDetail
import vn.tori.shop.data.api.Store
import vn.tori.shop.data.api.UnitWarranty
import vn.tori.shop.data.api.data
import vn.tori.shop.data.goodsIn
import vn.tori.shop.data.instantOf
import vn.tori.shop.data.lifetime
import vn.tori.shop.data.optionText
import vn.tori.shop.data.unitName
import vn.tori.shop.ui.common.BackButton
import vn.tori.shop.ui.common.Centred
import vn.tori.shop.ui.common.ErrorWithRetry
import vn.tori.shop.ui.common.LineUp
import vn.tori.shop.ui.common.Loading
import vn.tori.shop.ui.common.PageTitle
import vn.tori.shop.ui.common.Panel
import vn.tori.shop.ui.common.Problem
import vn.tori.shop.ui.common.Soft
import vn.tori.shop.ui.common.TwoPanes
import vn.tori.shop.ui.common.formatMoney
import vn.tori.shop.ui.common.isVietnamese
import vn.tori.shop.ui.common.pageBar
import vn.tori.shop.ui.common.shopClock
import vn.tori.shop.ui.common.shopDay
import vn.tori.shop.ui.common.shopTime
import vn.tori.shop.ui.common.stateText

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
            is Load.Ready -> TwoPanes(
                Modifier.padding(padding),
                leadWidth = 360.dp,
                leadAtEnd = true,
                lead = { wide ->
                    state.problem?.let { Problem(it) }
                    Panel {
                        Head(order.data)
                        if (wide) Adjustments(order.data)
                        Terms(order.data)
                        val rest = actions(order.data, state, onPay, onOpenVisit, onRequest, onOpenPage)
                        rest.first().let { (name, go) -> Button(go, Modifier.fillMaxWidth()) { Text(stringResource(name)) } }
                        if (wide) Links(rest.drop(1), state, onRefresh)
                    }
                },
                detail = { wide ->
                    Parcels(order.data, state, onRefresh)
                    PickupTime(order.data, state.pickupStore, reminder)
                    Goods(order.data)
                    if (!wide && order.data.hasAdjustments) Panel(R.string.order_price) { Adjustments(order.data) }
                    Visits(order.data, onOpenVisit)
                    Refunds(order.data)
                    Warranty(order.data, state.warranty)
                    Claims(order.data, state.stores)
                    if (!wide) Links(actions(order.data, state, onPay, onOpenVisit, onRequest, onOpenPage).drop(1), state, onRefresh)
                },
            )
        }
    }
}

/** What can be done with this order now, the most useful first. */
private fun actions(
    order: OrderDetail,
    state: OrderState,
    onPay: () -> Unit,
    onOpenVisit: (String) -> Unit,
    onRequest: () -> Unit,
    onOpenPage: () -> Unit,
): List<Pair<Int, () -> Unit>> = buildList {
    if (order.state == "pending" && !order.cancelled && order.paymentStatus == "unpaid" && order.totalMinor > 0) add(R.string.order_pay to onPay)
    order.workshop.filter { it.state == "booked" }.minByOrNull { it.startsAt }?.let { add(R.string.order_visit to { onOpenVisit(it.id) }) }
    if (order.aftercare.returnable.isNotEmpty() || state.warranty.data.orEmpty().any { it.canRequest }) add(R.string.order_request to onRequest)
    add(R.string.order_web to onOpenPage)
}

@Composable
private fun Links(actions: List<Pair<Int, () -> Unit>>, state: OrderState, onRefresh: () -> Unit) = Column {
    actions.forEach { (name, go) -> TextButton(go, LineUp) { Text(stringResource(name)) } }
    TextButton(onRefresh, LineUp, enabled = !state.refreshing) { Text(stringResource(R.string.order_refresh)) }
}

@Composable
private fun Head(order: OrderDetail) {
    val vi = isVietnamese()
    fun money(amount: Long) = formatMoney(amount, order.currency, vi)
    Text(
        orderState(order.state, order.cancelled),
        Modifier.semantics { heading(); liveRegion = LiveRegionMode.Polite },
        style = MaterialTheme.typography.headlineSmall,
    )
    Column {
        Soft(stringResource(R.string.order_id, order.id))
        order.placedAt?.let { Soft(stringResource(R.string.order_placed, shopDay(it, vi))) }
    }
    Text(stringResource(R.string.order_total, money(order.totalMinor)), style = MaterialTheme.typography.titleLarge)
    val deposit = order.depositMinor
    val rest = order.totalMinor - deposit
    if (deposit > 0 && order.state != "closed") {
        Column {
            Text(stringResource(if (order.cash == null) R.string.deposit_card else R.string.deposit_card_paid, money(deposit)))
            Text(stringResource(if (order.cash?.state == "cash_received") R.string.deposit_rest_paid else R.string.deposit_rest, money(rest)))
        }
    }
    Payment(order)
}

private val OrderDetail.hasAdjustments get() = feeMinor > 0 || discountMinor > 0 || rewardMinor > 0 || tradeInMinor > 0

/** What makes the total differ from the price of the goods. */
@Composable
private fun Adjustments(order: OrderDetail) {
    val vi = isVietnamese()
    if (order.hasAdjustments) Column {
        listOf(
            R.string.order_fee to order.feeMinor, R.string.order_discount to order.discountMinor,
            R.string.order_points to order.rewardMinor, R.string.order_trade_in to order.tradeInMinor,
        ).forEach { (name, amount) -> if (amount > 0) Text(stringResource(name, formatMoney(amount, order.currency, vi))) }
    }
}

/** What is still to be paid and until when, and what became of an old bike. */
@Composable
private fun Terms(order: OrderDetail) {
    val vi = isVietnamese()
    fun money(amount: Long) = formatMoney(amount, order.currency, vi)
    order.tradeInRefusal?.let {
        Text(stringResource(R.string.refused_handover, it.reason))
        Text(stringResource(if (it.creditKept) R.string.refused_credit_kept else R.string.refused_credit_ended))
    }
    val deposit = order.depositMinor
    val rest = order.totalMinor - deposit
    order.cash?.takeIf { it.state == "cash_due" }?.let { cash ->
        Text(
            if (cash.depositMinor > 0) stringResource(R.string.deposit_paid, money(cash.depositMinor), money(cash.amountMinor))
            else stringResource(R.string.order_cash, money(cash.amountMinor)),
        )
        if (cash.method == "cash_delivery") Text(stringResource(R.string.order_cash_courier))
        else order.deadline?.let { Text(stringResource(R.string.order_cash_until, shopTime(it, vi))) }
    }
    if (deposit > 0) {
        if (order.state == "pending" || order.state == "checking") Text(stringResource(R.string.deposit_note, money(deposit), money(rest)))
        if (order.state == "closed" && order.refunds.isNotEmpty()) Text(stringResource(R.string.deposit_back, money(deposit)))
    }
}

/** The words of frontend/src/customer-order.tsx. A status this version does not know says nothing: a guess about money misleads. */
@Composable
private fun Payment(order: OrderDetail) {
    val (status, note) = when (order.paymentStatus) {
        "unpaid" -> R.string.payment_unpaid to when {
            order.cancelled || order.state == "closed" || order.cash?.state == "void" -> R.string.payment_closed
            order.cash == null -> R.string.payment_card
            else -> null
        }
        "checking" -> R.string.payment_checking to R.string.payment_checking_note
        "deposit_paid" -> R.string.payment_deposit_paid to null
        "paid" -> R.string.payment_paid to R.string.payment_paid_note
        "no_charge" -> R.string.payment_no_charge to R.string.payment_no_charge_note
        "partly_refunded" -> R.string.payment_partly_refunded to R.string.payment_partly_refunded_note
        "refunded" -> R.string.payment_refunded to R.string.payment_refunded_note
        else -> return
    }
    Column {
        // The headline already says that the payment is being checked.
        if (order.state != "checking" || order.paymentStatus != "checking") Text(stringResource(status), style = MaterialTheme.typography.titleMedium)
        note?.let { Text(stringResource(it)) }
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
private fun Parcels(order: OrderDetail, state: OrderState, onRefresh: () -> Unit) {
    if (order.shipments.isEmpty()) return
    val vi = isVietnamese()
    Panel(R.string.delivery) {
        if (order.shipments.any { it.hasLeft }) {
            // Before the journey, so that nobody takes it for a real one.
            if (state.deliveries?.deliveries?.isNotEmpty() == true) Soft(stringResource(R.string.trip_simulated))
            if (state.deliveriesLate) {
                Problem(R.string.trip_late)
                TextButton(onRefresh, LineUp, enabled = !state.refreshing) { Text(stringResource(R.string.trip_refresh)) }
            }
        }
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
                // Without cash the goods are paid by card, and what was paid for them comes back.
                val card = order.cash == null
                when {
                    parcel.status == "returning" -> if (card) R.string.shipment_returning_card else R.string.shipment_given_up
                    parcel.status == "returned" -> if (card) R.string.shipment_returned_card else R.string.shipment_given_up
                    parcel.status == "shipped" && parcel.missed > 0 -> if (card) R.string.shipment_missed_card else R.string.shipment_missed
                    else -> null
                }?.let { Text(stringResource(it)) }
                state.deliveries?.let { seen -> seen.deliveries.find { it.shipmentId == parcel.id }?.let { Ride(it, seen.serverTime) } }
            }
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
    val arrives = instantOf(serverTime)?.plusSeconds(trip.remainingSeconds.toLong())
    if (trip.state == "moving" && arrives != null) {
        val until = if (trip.pace == "real") " – " + shopClock(arrives.plusSeconds(15 * 60)) else ""
        Text(stringResource(R.string.trip_expected, shopClock(arrives) + until))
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
    Panel(R.string.warranty) {
        units.forEach { unit ->
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text(unitName(order, unit.unitId, vi), style = MaterialTheme.typography.titleSmall)
                Soft(unit.receivedAt?.let { stringResource(R.string.warranty_received, shopDay(it, vi)) } ?: stringResource(R.string.warranty_not_received))
                if (unit.terms.isEmpty()) Soft(stringResource(R.string.warranty_none))
                else if (!unit.savedWithOrder) Soft(stringResource(R.string.warranty_today))
                if (unit.receivedAt != null) {
                    unit.terms.forEach { term ->
                        if (term.term.intOrNull == 0) {
                            Text(stringResource(R.string.warranty_no_shop))
                        } else {
                            val ends = when {
                                term.endsOn != null -> stringResource(R.string.warranty_until, shopDay(term.endsOn, vi))
                                term.lifetime -> stringResource(R.string.warranty_lifetime)
                                else -> stringResource(R.string.warranty_unknown)
                            }
                            Text("${if (vi) term.part.vi else term.part.en}: $ends")
                        }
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
private fun Claims(order: OrderDetail, stores: List<Store>) {
    val vi = isVietnamese()
    @Composable
    fun store(unitId: String): String {
        val parcel = order.shipments.find { parcel -> parcel.id == order.units.find { it.id == unitId }?.shipmentId }
        return stores.find { it.id == (parcel?.storeId ?: order.pickupStoreId) }?.name(vi) ?: stringResource(R.string.the_store)
    }
    Section(
        R.string.claims,
        order.aftercare.claims.map { "${unitName(order, it.unitId, vi)} · ${if (it.status == "approved") stringResource(R.string.claim_approved, store(it.unitId)) else claimState(it.status)} · ${shopDay(it.requestedAt, vi)}" },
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
    "received" -> R.string.claim_received
    "rejected" -> R.string.claim_rejected
    "completed" -> R.string.claim_completed
    "withdrawn" -> R.string.claim_withdrawn
    "exchanged" -> R.string.claim_exchanged
    else -> null
}?.let { stringResource(it) } ?: status

@Composable
private fun PickupTime(order: OrderDetail, pickupStore: Store?, reminder: @Composable () -> Unit) {
    val vi = isVietnamese()
    if (order.appointment != null || order.canBook || order.pickupStoreId != null) {
        val visit = order.appointment
        Panel(R.string.pickup) {
            listOfNotNull(
                visit?.startsAt?.takeIf { visit.state !in setOf("collected", "released") }?.let { shopTime(it, vi) },
                pickupStore?.name(vi),
                visit?.let { stateText(if (it.ready) "ready" else it.state) },
                if (order.canBook) stringResource(R.string.order_can_book) else null,
            ).forEach { Text(it) }
            if (visit?.state == "booked") reminder()
        }
    }
}

@Composable
private fun Visits(order: OrderDetail, onOpenVisit: (String) -> Unit) {
    if (order.workshop.isEmpty()) return
    val vi = isVietnamese()
    Panel(R.string.workshop) {
        order.workshop.forEach { visit ->
            val words = "${visit.name(vi)} · ${shopTime(visit.startsAt, vi)} · ${stateText(visit.state)}"
            if (visit.state == "booked") TextButton({ onOpenVisit(visit.id) }, LineUp) { Text(words) } else Text(words)
        }
    }
}

@Composable
private fun Refunds(order: OrderDetail) {
    val vi = isVietnamese()
    Section(
        R.string.refunds,
        order.refunds.map {
            listOfNotNull(
                formatMoney(it.amountMinor, order.currency, vi), refundText(it.status),
                if (it.includesDeliveryFee) stringResource(R.string.refund_with_fee) else null,
            ).joinToString(" · ")
        },
    )
}

@Composable
private fun Section(title: Int, rows: List<String>) {
    if (rows.isEmpty()) return
    Panel(title) { rows.forEach { Text(it) } }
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
