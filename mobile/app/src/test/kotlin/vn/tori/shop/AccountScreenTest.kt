package vn.tori.shop

import androidx.compose.material3.Text
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsFocused
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.getUnclippedBoundsInRoot
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isHeading
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performImeAction
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextInput
import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import vn.tori.shop.data.Visit
import vn.tori.shop.data.api.AccountOrder
import vn.tori.shop.data.api.Aftercare
import vn.tori.shop.data.api.Cash
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.LoadError
import vn.tori.shop.data.api.OrderDetail
import vn.tori.shop.data.api.Pickup
import vn.tori.shop.data.api.Profile
import vn.tori.shop.data.api.ReturnClaim
import vn.tori.shop.data.api.TripStep
import vn.tori.shop.data.api.WorkshopVisit
import vn.tori.shop.data.visitOf
import vn.tori.shop.feature.account.AccountScreen
import vn.tori.shop.feature.account.AccountState
import vn.tori.shop.feature.account.OrderScreen
import vn.tori.shop.feature.account.OrderState
import vn.tori.shop.feature.account.SignInDraft
import vn.tori.shop.ui.theme.ToriTheme

@RunWith(RobolectricTestRunner::class)
@Config(qualifiers = PHONE)
class AccountScreenTest {
    @get:Rule
    val rule = screenRule()

    private val done = mutableListOf<String>()
    private val customer = Load.Ready(Profile("an@example.test", "customer"))
    private val identity = mutableStateOf<Load<*>>(Load.Ready(Unit))
    private val draft = SignInDraft()
    private val account = mutableStateOf(AccountState())

    private fun show(state: AccountState, visits: List<Visit> = emptyList()) {
        account.value = state
        rule.setContent {
            ToriTheme {
                AccountScreen(
                    account.value,
                    onRefresh = { done += "refresh" },
                    onSignIn = { email, password -> done += "$email/$password" },
                    onSignOut = { done += "out" },
                    onOpenOrder = { done += "order $it" },
                    onOpenWeb = { done += it },
                    visits = visits,
                    onOpenVisit = { done += "visit ${it.id}" },
                    onTwoStep = { done += "verify $it" },
                    onLeaveTwoStep = { done += "leave" },
                    identity = identity.value,
                    draft = draft,
                )
            }
        }
    }

    private fun show(state: OrderState) = rule.setContent {
        ToriTheme { OrderScreen(state, { done += "back" }, { done += "refresh" }, { done += "page" }, { done += "pay" }, { done += "sign in" }, { done += "request" }, { done += "visit $it" }, { Text("a reminder") }) }
    }

    @Test
    fun `sign-in needs both fields and trims the address`() {
        show(AccountState(Load.Ready(null)))
        val button = rule.onNode(hasText("Sign in") and hasClickAction())
        button.assertIsNotEnabled()
        rule.onNodeWithText("Email address").performTextInput(" an@example.test ")
        rule.onNodeWithText("Password").performTextInput("a long password")
        button.performScrollTo().performClick()
        rule.onNodeWithText("Create an account on the website").performScrollTo().performClick()
        assertEquals(listOf("an@example.test/a long password", "account/signup"), done)
    }

    @Test
    fun `recovery is by the password and provider help opens only on demand`() {
        show(AccountState(Load.Ready(null)))
        val recovery = rule.onNodeWithText("Forgot your password?")
        val submit = rule.onNode(hasText("Sign in") and hasClickAction())
        assertTrue(rule.onNodeWithText("Password").getUnclippedBoundsInRoot().bottom <= recovery.getUnclippedBoundsInRoot().top)
        assertTrue(recovery.getUnclippedBoundsInRoot().bottom <= submit.getUnclippedBoundsInRoot().top)
        recovery.performClick()
        rule.onNodeWithText("Set a password on the website").assertDoesNotExist()
        rule.onNodeWithText("Use Google or Facebook?").performScrollTo().performClick()
        rule.onNodeWithText("Set a password on the website").performScrollTo().performClick()
        assertEquals(listOf("account/forgot", "account/security"), done)
    }

    @Test
    fun `unverified identity hides the sign-in fields, and what was typed comes back`() {
        show(AccountState(Load.Ready(null)))
        rule.onNodeWithText("Email address").performTextInput("an@example.test")
        rule.onNodeWithText("Password").performTextInput("a long password")
        identity.value = Load.Failed(LoadError.OFFLINE)
        rule.onNodeWithText("No connection. Check your network and try again.").assertIsDisplayed()
        rule.onNode(hasSetTextAction()).assertDoesNotExist()
        rule.onNodeWithText("an@example.test").assertDoesNotExist()
        identity.value = Load.Ready(Unit)
        rule.onNode(hasText("Sign in") and hasClickAction()).performScrollTo().performClick()
        assertEquals(listOf("an@example.test/a long password"), done)
    }

    @Test
    fun `a wrong password says so`() {
        show(AccountState(Load.Ready(null), error = LoadError.SIGN_IN))
        rule.onNodeWithText("The email address or password is not right.").performScrollTo().assertIsDisplayed()
        rule.onNode(hasText("Sign in") and hasClickAction()).assertIsNotEnabled()
        rule.onNodeWithText("Try again").assertDoesNotExist()
        assertTrue(done.isEmpty())
    }

    @Test
    fun `a shop that does not answer keeps the sign-in draft for manual retry`() {
        show(AccountState(Load.Ready(null)))
        rule.onNodeWithText("Email address").performTextInput("an@example.test")
        rule.onNodeWithText("Password").performTextInput("a long password")
        account.value = account.value.copy(busy = true)
        rule.onNodeWithText("Signing in…").assertIsNotEnabled()
        account.value = account.value.copy(busy = false, error = LoadError.OFFLINE)
        rule.onNodeWithText("The shop hasn’t responded.").performScrollTo().assertIsDisplayed()
        assertTrue(done.isEmpty())
        rule.onNodeWithText("Try again").performScrollTo().performClick()
        assertEquals(listOf("an@example.test/a long password"), done)
    }

    @Test
    fun `an invalid recovery code clears and refocuses the field after verification`() {
        show(AccountState(Load.Ready(null), twoStep = true), visits = listOf(visitOf(booking)))
        val field = rule.onNodeWithText("Verification or recovery code")
        val verify = rule.onNodeWithText("Verify")
        verify.assertIsNotEnabled()
        rule.onNodeWithText("Test ride: Sample City 3").assertDoesNotExist()
        field.performTextInput("aB12-cD34")
        field.performImeAction()
        account.value = account.value.copy(busy = true)
        rule.onNodeWithText("Verifying…").assertIsNotEnabled()
        rule.onNodeWithText("Back to sign-in").assertIsNotEnabled()
        rule.onNodeWithText("aB12-cD34").assertExists()

        account.value = account.value.copy(busy = false, invalidCode = true, error = LoadError.SERVER)
        field.assertIsFocused()
        rule.onNodeWithText("aB12-cD34").assertDoesNotExist()
        val feedback = rule.onNodeWithText("That code is invalid or has already been used. Try a new code.")
        assertTrue(field.getUnclippedBoundsInRoot().bottom <= feedback.getUnclippedBoundsInRoot().top)
        verify.assertIsNotEnabled()
        assertEquals(listOf("verify aB12-cD34"), done)
    }

    @Test
    fun `an expired challenge can only return to sign-in without exposing a saved visit`() {
        show(AccountState(Load.Ready(null), twoStep = true, expiredCode = true), visits = listOf(visitOf(booking)))
        rule.onNodeWithText("Your verification session expired.").assertIsDisplayed()
        rule.onNode(hasSetTextAction()).assertDoesNotExist()
        rule.onNodeWithText("Verify").assertDoesNotExist()
        rule.onNodeWithText("Test ride: Sample City 3").assertDoesNotExist()
        rule.onNodeWithText("Sign in again").performClick()
        assertEquals(listOf("leave"), done)
    }

    @Test
    fun `a staff member sees when the last recovery code was used`() {
        val cached = Load.Ready(listOf(AccountOrder("private-order", "kept", false, "VND", 500_000)))
        show(AccountState(Load.Ready(Profile("an@example.test", "staff")), cached, recoveryCodesLeft = 0))
        rule.onNodeWithText("Recovery codes left: 0.").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Orders").assertDoesNotExist()
        rule.onNodeWithText("private-order").assertDoesNotExist()
    }

    @Test
    fun `own orders are listed with their state`() {
        val orders = listOf(
            AccountOrder("o1", "kept", false, "VND", 500_000),
            AccountOrder("o2", "kept", true, "USD", 1250),
            AccountOrder("o3", "pending", false, "VND", 1),
        )
        show(AccountState(customer, Load.Ready(orders)))
        rule.onNodeWithText("Confirmed").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Payment pending").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("$12.50").performScrollTo().assertIsDisplayed()
        rule.onNode(hasText("Cancelled") and hasText("View order") and hasClickAction()).performScrollTo().performClick()
        rule.onNodeWithText("Sign out").performScrollTo().performClick()
        assertEquals(listOf("order o2", "out"), done)
    }

    @Test
    fun `orders that did not load are asked for again`() {
        show(AccountState(customer), visits = listOf(visitOf(booking)))
        rule.onNodeWithText("Loading orders…").assertIsDisplayed()
        account.value = account.value.copy(orders = Load.Failed(LoadError.OFFLINE))
        rule.onNodeWithText("Couldn’t load orders.").assertIsDisplayed()
        rule.onNodeWithText("Test ride: Sample City 3").assertExists()
        rule.onNodeWithText("Try again").performScrollTo().performClick()
        assertEquals(listOf("refresh"), done)
    }

    @Test
    fun `a visit jump focuses the device list below identity and orders`() {
        val orders = Load.Ready(listOf(AccountOrder("o1", "kept", false, "VND", 500_000)))
        show(AccountState(customer, orders), visits = listOf(visitOf(booking)))
        val email = rule.onNodeWithText("an@example.test")
        val orderSection = rule.onNode(hasText("Orders") and isHeading())
        val visitSection = rule.onNode(hasText("Visits on this phone") and isHeading())
        assertTrue(email.getUnclippedBoundsInRoot().bottom <= orderSection.getUnclippedBoundsInRoot().top)
        assertTrue(orderSection.getUnclippedBoundsInRoot().bottom <= visitSection.getUnclippedBoundsInRoot().top)
        rule.onNodeWithText("Go to saved visits").performClick()
        visitSection.assertIsFocused()
    }

    @Test
    fun `empty orders and saved visits are explained separately`() {
        show(AccountState(customer, Load.Ready(emptyList())))
        rule.onNodeWithText("No orders yet.").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("No saved visits.").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Go to saved visits").assertDoesNotExist()
    }

    @Test
    fun `a failed identity refresh hides cached orders and phone visits`() {
        val orders = Load.Ready(listOf(AccountOrder("private-order", "kept", false, "VND", 500_000)))
        show(AccountState(customer, orders), visits = listOf(visitOf(booking)))
        rule.onNodeWithText("private-order").assertExists()
        account.value = account.value.copy(profile = Load.Failed(LoadError.OFFLINE))
        rule.onNodeWithText("an@example.test").assertDoesNotExist()
        rule.onNodeWithText("private-order").assertDoesNotExist()
        rule.onNodeWithText("Test ride: Sample City 3").assertDoesNotExist()
        rule.onNodeWithText("Try again").performClick()
        assertEquals(listOf("refresh"), done)
    }

    @Test
    fun `an order shows its goods without the swapped one, its parcel and its refund`() {
        show(orderState)
        rule.onNodeWithText("Confirmed").assertIsDisplayed()
        // 18:30 UTC is already the next day in the shop.
        rule.onNodeWithText("Ordered on 25/12/2026").assertIsDisplayed()
        rule.onNodeWithText("1 × Sample Bottle · Clear").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Shipped · expected 28/12/2026 · tracking T-1").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Refund due, not yet refunded", substring = true).performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Refresh status").performScrollTo().performClick()
        assertEquals(listOf("refresh"), done)
    }

    @Test
    fun `a refund says when the delivery fee is in it`() {
        show(OrderState(Load.Ready(sent(""""refunds":[{"amount_minor":50000,"status":"succeeded","includes_delivery_fee":true},{"amount_minor":70000,"status":"succeeded","includes_delivery_fee":false}]"""))))
        said("₫50,000 · Refunded · Includes delivery fee")
        rule.onNodeWithText("₫70,000 · Refunded").assertExists()
    }

    @Test
    @Config(qualifiers = "+vi")
    fun `a refund says so in Vietnamese too`() {
        show(OrderState(Load.Ready(sent(""""refunds":[{"amount_minor":50000,"status":"succeeded","includes_delivery_fee":true},{"amount_minor":70000,"status":"succeeded","includes_delivery_fee":false}]"""))))
        said("Đã hoàn tiền · Bao gồm phí giao hàng")
    }

    @Test
    fun `an unpaid order leads back to the payment page`() {
        show(OrderState(Load.Ready(order.copy(state = "pending", paymentStatus = "unpaid"))))
        said("Not paid")
        said("If you have not paid, tap Pay. Do not place another order.")
        rule.onNode(hasText("Pay") and hasClickAction()).performClick()
        assertEquals(listOf("pay"), done)
    }

    @Test
    fun `a pickup shows the store, its time by the shop's clock and the cash to bring`() {
        val pickup = order.copy(
            cash = Cash("cash_pickup", "cash_due", 430_000), pickupStoreId = 2, shipments = emptyList(),
            appointment = Pickup("booked", "2026-12-28T03:00:00Z", ready = true),
        )
        show(OrderState(Load.Ready(pickup), stores[1]))
        rule.onNodeWithText("in cash when you receive the order.", substring = true).assertIsDisplayed()
        rule.onNodeWithText("Hanoi").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Ready to collect").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Mon 28/12, 10:00").performScrollTo().assertIsDisplayed()
    }

    @Test
    fun `an order that is not this customer's has no retry`() {
        show(OrderState(Load.Failed(LoadError.MISSING)))
        rule.onNodeWithText("Could not find this order in your account.").assertIsDisplayed()
        rule.onNodeWithText("Try again").assertDoesNotExist()
    }

    @Test
    fun `an order page whose session has ended leads to the sign-in`() {
        show(OrderState(Load.Failed(LoadError.SIGN_IN)))
        rule.onNode(hasText("Sign in") and hasClickAction()).performClick()
        assertEquals(listOf("sign in"), done)
    }

    @Test
    fun `an older answer says that the connection is lost`() {
        show(orderState.copy(problem = LoadError.OFFLINE))
        rule.onNodeWithText("No connection. Check your network and try again.").assertIsDisplayed()
        rule.onNodeWithText("Confirmed").assertIsDisplayed()
    }

    @Test
    fun `an order says where its parcel is, and that the ride is simulated`() {
        show(orderState)
        rule.onNode(hasText("On its way") and SemanticsMatcher.keyIsDefined(SemanticsProperties.LiveRegion)).performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Expected at 10:40").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("10:00 · Left the store").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Simulated delivery", substring = true).performScrollTo().assertIsDisplayed()
    }

    @Test
    fun `a missed parcel says what comes next`() {
        val trip = deliveries.deliveries[0].trip.copy(state = "failed", failedAt = "2026-12-28T03:40:00Z", failedReason = "Nobody home")
        show(
            orderState.copy(
                order = Load.Ready(order.copy(shipments = listOf(order.shipments[0].copy(missed = 1)))),
                deliveries = deliveries.copy(deliveries = listOf(deliveries.deliveries[0].copy(trip = trip))),
                deliveriesLate = true,
            ),
        )
        rule.onNodeWithText("We missed you on the first visit.", substring = true).performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Reason: Nobody home").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Expected at", substring = true).assertDoesNotExist()
        rule.onNodeWithText("Tracking update unavailable").performScrollTo().assertIsDisplayed()
    }

    @Test
    fun `an order shows its warranty, what was asked, and the way to ask`() {
        show(orderState)
        rule.onNodeWithText("Body: until 28/12/2028").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Lid: no end date").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Request of 29/12/2026: Refused").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Store: The lid was open").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Sample Bottle · Clear · item 2 · Exchanged · 25/12/2026").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Submit a request").performScrollTo().performClick()
        assertEquals(listOf("request"), done)
    }

    @Test
    fun `paying comes before a visit, and a visit before a request`() {
        val visits = listOf(WorkshopVisit("w1", "Quick check", "2026-12-28T03:00:00Z", "booked"))
        val state = mutableStateOf(orderState.copy(order = Load.Ready(order.copy(workshop = visits))))
        rule.setContent { ToriTheme { OrderScreen(state.value, {}, {}, {}, { done += "pay" }, {}, {}, { done += "visit $it" }, {}) } }
        rule.onNodeWithText("View appointment").assertIsDisplayed().performClick()
        state.value = orderState.copy(order = Load.Ready(order.copy(workshop = visits, state = "pending", paymentStatus = "unpaid")))
        rule.onNodeWithText("Pay").assertIsDisplayed().performClick()
        assertEquals(listOf("visit w1", "pay"), done)
    }

    @Test
    fun `an order with nothing to return or repair offers no request`() {
        show(OrderState(Load.Ready(order.copy(aftercare = Aftercare())), warranty = Load.Ready(warranty.map { it.copy(canRequest = false) })))
        rule.onNodeWithText("Submit a request").assertDoesNotExist()
    }

    @Test
    fun `workshop visits open, and only a booked pickup has a reminder`() {
        val visits = listOf(WorkshopVisit("w1", "Quick check", "2026-12-28T03:00:00Z", "booked"))
        val state = mutableStateOf(OrderState(Load.Ready(order.copy(workshop = visits, appointment = Pickup("booked", "2026-12-28T03:00:00Z", false)))))
        rule.setContent { ToriTheme { OrderScreen(state.value, {}, {}, {}, {}, {}, {}, { done += "visit $it" }, { Text("a reminder") }) } }
        rule.onNodeWithText("a reminder").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Quick check", substring = true).performScrollTo().performClick()
        assertEquals(listOf("visit w1"), done)
        state.value = OrderState(Load.Ready(order.copy(appointment = Pickup("collected", "2026-12-28T03:00:00Z", false))))
        rule.onNodeWithText("a reminder").assertDoesNotExist()
    }

    @Test
    fun `a visitor without an account finds the visit again`() {
        show(AccountState(Load.Ready(null)), visits = listOf(visitOf(booking)))
        rule.onNodeWithText("Mon 28/12, 10:00", substring = true).performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Test ride: Sample City 3").performScrollTo().performClick()
        rule.onNodeWithText("Email address").performScrollTo().assertIsDisplayed()
        assertEquals(listOf("visit v1"), done)
    }

    @Test
    fun `TalkBack can jump to the title of a page`() {
        show(AccountState(customer, Load.Ready(emptyList())))
        rule.onNode(hasText("Account") and isHeading()).assertIsDisplayed()
    }

    /** An order as the server sends it. */
    private fun sent(more: String) = Json { ignoreUnknownKeys = true }.decodeFromString<OrderDetail>(orderJson(more))
    private fun said(words: String) = rule.onNodeWithText(words, substring = true).performScrollTo().assertIsDisplayed()

    @Test
    fun `the total is explained by the fee, the discount, the points and the old bike`() {
        show(OrderState(Load.Ready(sent(""""total_minor":1000000,"fee_minor":30000,"discount_minor":50000,"reward_minor":20000,"trade_in_minor":400000"""))))
        said("Delivery fee: ₫30,000")
        said("Discount: ₫50,000")
        said("Points discount: ₫20,000")
        said("Trade-in credit: ₫400,000")
    }

    @Test
    fun `an order paid at the counter says until when the store waits`() {
        show(OrderState(Load.Ready(sent(""""cash":{"method":"cash_pickup","state":"cash_due","amount_minor":500000},"deadline":"2026-12-28T03:00:00Z""""))))
        said("Not paid yet. Pay ₫500,000 in cash when you receive the order.")
        said("Pay at the counter of the pickup store by Mon 28/12, 10:00. After that the order is cancelled.")
    }

    @Test
    fun `a paid deposit is not called unpaid, and only the rest is asked for`() {
        show(
            OrderState(
                Load.Ready(
                    sent(
                        """"total_minor":100000000,"payment_status":"deposit_paid","deposit_minor":20000000,"deadline":"2026-12-28T03:00:00Z",
                        "cash":{"method":"cash_pickup","state":"cash_due","amount_minor":80000000,"deposit_minor":20000000}""",
                    ),
                ),
            ),
        )
        said("Deposit paid by card, the rest is due at the store")
        said("Deposit of ₫20,000,000 paid. Pay the remaining ₫80,000,000 at the store.")
        said("Deposit paid by card: ₫20,000,000")
        said("Rest, paid at the store: ₫80,000,000")
        rule.onNodeWithText("Not paid", substring = true).assertDoesNotExist()
    }

    @Test
    fun `a payment that is being checked is not to be paid again`() {
        show(OrderState(Load.Ready(sent(""""state":"checking","payment_status":"checking","total_minor":100000000,"deposit_minor":20000000"""))))
        said("Wait for confirmation; do not pay again.")
        // The headline has said it.
        rule.onNodeWithText("Payment being checked").assertDoesNotExist()
        rule.onNodeWithText("Pay").assertDoesNotExist()
        said("The deposit by card is ₫20,000,000, the remaining ₫80,000,000 is paid at the store.")
    }

    @Test
    fun `an order says whether it is paid, in the words of the website`() {
        val state = mutableStateOf(OrderState(Load.Ready(sent(""))))
        rule.setContent { ToriTheme { OrderScreen(state.value, {}, {}, {}, {}, {}, {}, {}, {}) } }
        fun says(more: String, vararg words: String) {
            state.value = OrderState(Load.Ready(sent(more)))
            words.forEach { rule.onNodeWithText(it).assertIsDisplayed() }
        }
        says(""""payment_status":"paid"""", "Paid", "No further payment is needed for this order.")
        says(""""payment_status":"no_charge"""", "No payment needed", "This order does not require payment.")
        says(""""payment_status":"partly_refunded"""", "Partly refunded", "The refunded amount is under Refunds below.")
        says(""""payment_status":"refunded"""", "Refunded", "The money has been refunded.")
        // The bank is asked again about an order that is already confirmed.
        says(""""payment_status":"checking"""", "Payment being checked", "Wait for confirmation; do not pay again.")
        val free = "You do not need to pay anything for this order."
        says(""""payment_status":"unpaid","cancelled":true""", "Not paid", free)
        says(""""payment_status":"unpaid","state":"closed"""", "Not paid", free)
        says(""""payment_status":"unpaid","cash":{"method":"cash_delivery","state":"void","amount_minor":5}""", "Not paid", free)
        // The amount to bring stands below; there is no card to pay with.
        says(""""payment_status":"unpaid","cash":{"method":"cash_delivery","state":"cash_due","amount_minor":5}""", "Not paid")
        rule.onNodeWithText("Pay").assertDoesNotExist()
        rule.onNodeWithText(free).assertDoesNotExist()
    }

    @Test
    fun `a payment status from a newer server claims nothing`() {
        show(OrderState(Load.Ready(sent(""""state":"pending","payment_status":"something_new""""))))
        rule.onNodeWithText("Payment pending").assertIsDisplayed()
        listOf("aid", "efunded", "something_new", "tap Pay").forEach { rule.onNodeWithText(it, substring = true).assertDoesNotExist() }
    }

    @Test
    fun `words from a newer server never break the page`() {
        val time = "2026-12-28T03:00:00Z"
        val state = OrderState(
            Load.Ready(
                sent(
                    """"state":"new_state","payment_status":"new_status","pickup_store_id":9,"new_field":{"a":[1]},
                    "cash":{"method":"new_method","state":"new_cash","amount_minor":5},
                    "appointment":{"state":"new_pickup","starts_at":"$time","ready":false},
                    "lines":[{"id":"l1","name":"Sample Bottle","options":{"new_option":"x"},"quantity":1}],
                    "units":[{"id":"u1","line_id":"l1","shipment_id":"s1","disposition":"new_disposition"}],
                    "shipments":[{"id":"s1","status":"new_parcel","promised_on":"2026-12-28","tracking":null,"cash_delivery_attempts":0}],
                    "workshop":[{"id":"w1","name":"Quick check","starts_at":"$time","state":"new_visit"}],
                    "refunds":[{"amount_minor":5,"status":"new_refund"}],
                    "aftercare":{"return_claims":[{"unit_id":"u1","status":"new_claim","requested_at":"$time"}]}""",
                ),
            ),
            deliveries = deliveries.copy(deliveries = deliveries.deliveries.map { it.copy(status = "new_ride", trip = it.trip.copy(state = "new_trip", step = "new_step", pace = "new_pace")) }),
            warranty = Load.Ready(warranty.map { unit -> unit.copy(requests = unit.requests.map { it.copy(status = "new_request") }) }),
        )
        show(state)
        listOf("new_state", "new_pickup", "new_parcel", "new_visit", "new_refund", "new_claim", "new_request").forEach(::said)
    }

    @Test
    fun `a time the app cannot read is shown as it came`() {
        show(
            OrderState(
                Load.Ready(
                    sent(
                        """"placed_at":"placed-raw","cash":{"method":"cash_pickup","state":"cash_due","amount_minor":5},"deadline":"until-raw",
                        "appointment":{"state":"booked","starts_at":"pickup-raw","ready":false},
                        "lines":[{"id":"l1","name":"Sample Bottle","options":{},"quantity":1}],
                        "units":[{"id":"u1","line_id":"l1","shipment_id":"s1","disposition":"kept"}],
                        "shipments":[{"id":"s1","status":"shipped","promised_on":"day-raw","tracking":null,"cash_delivery_attempts":0}],
                        "workshop":[{"id":"w1","name":"Quick check","starts_at":"visit-raw","state":"booked"}],
                        "aftercare":{"return_claims":[{"unit_id":"u1","status":"requested","requested_at":"Then-raw"}]}""",
                    ),
                ),
                deliveries = deliveries.copy(serverTime = "now-raw", deliveries = deliveries.deliveries.map { it.copy(trip = it.trip.copy(steps = listOf(TripStep("left", "left-raw")))) }),
            ),
        )
        listOf("placed-raw", "until-raw", "pickup-raw", "day-raw", "visit-raw", "Then-raw", "left-raw").forEach(::said)
        // No arrival can be worked out from it.
        rule.onNodeWithText("now-raw", substring = true).assertDoesNotExist()
    }

    @Test
    fun `a kept visit with a time the app cannot read is still listed`() {
        show(AccountState(Load.Ready(null)), visits = listOf(visitOf(booking.copy(startsAt = "visit-raw"))))
        rule.onNodeWithText("visit-raw", substring = true).assertIsDisplayed()
    }

    @Test
    fun `a parcel that came back says what happens to the money, by card and in cash`() {
        fun parcel(status: String, missed: Int, cash: Boolean) = OrderState(
            Load.Ready(order.copy(cash = Cash("cash_delivery", "cash_due", 430_000).takeIf { cash }, shipments = listOf(order.shipments[0].copy(status = status, missed = missed)))),
        )
        val state = mutableStateOf(parcel("returning", 2, cash = false))
        rule.setContent { ToriTheme { OrderScreen(state.value, {}, {}, {}, {}, {}, {}, {}, {}) } }
        said("Once it is back at the store, what you paid for its items is refunded; the delivery fee is not.")
        state.value = parcel("returned", 2, cash = false)
        said("The parcel is back at the store. What you paid for its items is refunded; the delivery fee is not.")
        state.value = parcel("shipped", 1, cash = false)
        said("the parcel goes back to the store and its items are refunded, without the delivery fee.")
        rule.onNodeWithText("nothing to pay", substring = true).assertDoesNotExist()
        state.value = parcel("returned", 2, cash = true)
        said("we will not send it again. You have nothing to pay.")
        state.value = parcel("shipped", 1, cash = true)
        said("the order is cancelled and you have nothing to pay.")
        rule.onNodeWithText("the delivery fee", substring = true).assertDoesNotExist()
    }

    @Test
    fun `an order that ended because of the old bike says why`() {
        val refusal = """"trade_in_refusal":{"problem":"not_as_quoted","reason":"The frame is cracked","credit_kept":false}"""
        show(OrderState(Load.Ready(sent(""""cancelled":true,$refusal"""))))
        said("Reason: The frame is cracked")
        said("The trade-in credit has ended.")
    }

    @Test
    fun `a parcel does not list what was given back`() {
        show(
            OrderState(
                Load.Ready(
                    sent(
                        """"lines":[{"id":"l1","name":"Bottle","options":{},"quantity":2}],
                        "units":[{"id":"u1","line_id":"l1","shipment_id":"s1","disposition":"active"},{"id":"u2","line_id":"l1","shipment_id":"s1","disposition":"restored"}],
                        "shipments":[{"id":"s1","status":"delivered","promised_on":"2026-12-28","tracking":null,"cash_delivery_attempts":0},
                        {"id":"s2","status":"preparing","promised_on":"2026-12-28","tracking":null,"cash_delivery_attempts":0}]""",
                    ),
                ),
            ),
        )
        said("1 × Bottle")
    }

    @Test
    fun `a real ride has a quarter of an hour of play`() {
        val slow = deliveries.deliveries[0].let { it.copy(trip = it.trip.copy(pace = "real")) }
        show(orderState.copy(deliveries = deliveries.copy(deliveries = listOf(slow))))
        said("Expected at 10:40 – 10:55")
    }

    @Test
    fun `an approved return names the store that takes it`() {
        val approved = order.copy(
            shipments = listOf(order.shipments[0].copy(storeId = 2)),
            aftercare = Aftercare(claims = listOf(ReturnClaim("u1", "approved", "2026-12-24T19:00:00Z"))),
        )
        show(OrderState(Load.Ready(approved), stores = stores))
        said("Approved, bring the item to Hanoi")
    }

    @Test
    fun `a workshop visit has its name in the language of the app`() {
        show(OrderState(Load.Ready(sent(""""workshop":[{"id":"w1","name":"Kiểm tra nhanh","name_vi":"Kiểm tra nhanh","name_en":"Quick check","starts_at":"2026-12-28T03:00:00Z","state":"completed"}]"""))))
        said("Quick check")
    }

    @Test
    fun `an order in the list is named by its day and its goods`() {
        val named = AccountOrder("o1", "kept", false, "VND", 500_000, "2026-12-24T18:30:00Z", "Bình nước", "Sample Bottle", 3)
        show(AccountState(customer, Load.Ready(listOf(named))))
        said("25/12/2026 · Sample Bottle · 3 items")
        said("Order reference: o1")
    }
}
