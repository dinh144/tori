package vn.tori.shop

import androidx.compose.material3.Text
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.assertIsOff
import androidx.compose.ui.test.assertIsOn
import androidx.compose.ui.test.assertIsSelected
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.isToggleable
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextInput
import java.time.Duration
import java.time.Instant
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import vn.tori.shop.data.BOOKING_NOT_SENT
import vn.tori.shop.data.Visit
import vn.tori.shop.data.Visits
import vn.tori.shop.data.api.Booking
import vn.tori.shop.data.api.Both
import vn.tori.shop.data.api.FreeTimes
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.LoadError
import vn.tori.shop.data.visitOf
import vn.tori.shop.feature.visit.ReminderSwitch
import vn.tori.shop.feature.visit.TestRideScreen
import vn.tori.shop.feature.visit.TestRideState
import vn.tori.shop.feature.visit.VisitScreen
import vn.tori.shop.ui.theme.ToriTheme

@RunWith(RobolectricTestRunner::class)
@Config(qualifiers = PHONE)
class VisitScreenTest {
    @get:Rule
    val rule = screenRule()

    private val done = mutableListOf<String>()
    private val identity = mutableStateOf<Load<*>>(Load.Ready(Unit))

    private fun show(first: TestRideState) = rule.setContent {
        var state by remember { mutableStateOf(first) }
        ToriTheme {
            TestRideScreen(
                state,
                onBack = { done += "back" },
                onRetry = { done += "retry" },
                onStore = { done += "store $it" },
                onBike = { done += "bike ${it.sku}" },
                onDay = { done += "day $it" },
                onTime = { done += "time $it" },
                onRetryTimes = { done += "times" },
                onBook = { done += "book $it" },
                identity = identity.value,
                onContact = { state = state.copy(contact = it) },
            )
        }
    }

    private fun show(booking: Load<Booking>) = rule.setContent {
        ToriTheme { VisitScreen(booking, { done += "back" }, { done += "refresh" }, { done += "page" }) { Text("a reminder") } }
    }

    @Test
    fun `a ride needs a time and a way to reach the visitor`() {
        val state = mutableStateOf(ride)
        rule.setContent {
            ToriTheme {
                TestRideScreen(
                    state.value, {}, {}, { done += "store $it" }, { done += "bike ${it.sku}" }, { done += "day $it" }, { done += "time $it" }, {}, { done += "book $it" },
                    onContact = { state.value = state.value.copy(contact = it) },
                )
            }
        }
        rule.onNodeWithText("Size S, Green").assertIsSelected()
        rule.onNodeWithText("Hanoi").performClick()
        rule.onNodeWithText("Size L, Grey").performClick()
        rule.onNodeWithText("Tue 29/12").performScrollTo().performClick()
        // 02:00 UTC by the shop's clock.
        rule.onNodeWithText("09:00").performScrollTo().performClick()
        rule.onNodeWithText("Phone number or email").performScrollTo().performTextInput(" 0901234567 ")
        rule.onNodeWithText("Confirm the time").performScrollTo().assertIsNotEnabled()
        state.value = state.value.copy(time = "2026-12-28T02:00:00Z")
        rule.onNodeWithText("Confirm the time").performClick()
        assertEquals(listOf("store 2", "bike SC3-Grey-L", "day 2026-12-29", "time 2026-12-28T02:00:00Z", "book 0901234567"), done)
    }

    @Test
    @Config(qualifiers = "en-rUS-w1440dp-h900dp-night")
    fun `test ride hides the typed contact while identity is being checked or offline, and keeps it`() {
        show(ride.copy(time = "2026-12-28T02:00:00Z"))
        rule.onNodeWithText("Phone number or email").performScrollTo().performTextInput("0901234567")
        identity.value = Load.Loading
        rule.onNode(hasSetTextAction()).assertDoesNotExist()
        identity.value = Load.Failed(LoadError.OFFLINE)
        rule.onNodeWithText("No connection. Check your network and try again.").assertIsDisplayed()
        rule.onNode(hasSetTextAction()).assertDoesNotExist()
        identity.value = Load.Ready(Unit)
        rule.onNodeWithText("0901234567").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Confirm the time").performScrollTo().performClick()
        assertEquals(listOf("book 0901234567"), done)
    }

    @Test
    fun `the shop's reasons are told in words`() {
        val state = mutableStateOf(ride)
        rule.setContent { ToriTheme { TestRideScreen(state.value, {}, {}, {}, {}, {}, {}, {}, {}) } }
        for ((problem, words) in listOf(
            Load.Failed(LoadError.SERVER, "workshop_unavailable", 409) to "That time is no longer free. Choose another time.",
            Load.Failed(LoadError.BUSY, "assessment_day_limit", 429) to "This network has booked today's free visits. Try again tomorrow, or visit the store.",
            Load.Failed(LoadError.SERVER, "assessment_open_limit", 409) to "You already have two test rides to come. Move or cancel one first.",
            Load.Failed(LoadError.SERVER, status = 422) to "Check the phone number or email and the time, then try again.",
            Load.Failed(LoadError.OFFLINE) to "No connection. Check your network and try again.",
            Load.Failed(LoadError.SERVER, BOOKING_NOT_SENT) to "Your booking was not sent. Choose a time and try again.",
        )) {
            state.value = ride.copy(problem = problem)
            rule.onNodeWithText(words).performScrollTo().assertIsDisplayed()
        }
    }

    @Test
    fun `no bike, no time and a closed book are three different things`() {
        val state = mutableStateOf(ride.copy(times = Load.Ready(FreeTimes(1, emptyList()))))
        rule.setContent { ToriTheme { TestRideScreen(state.value, {}, {}, {}, {}, {}, {}, {}, {}) } }
        rule.onNodeWithText("No free times on this day. Choose another day.").performScrollTo().assertIsDisplayed()
        state.value = ride.copy(bikes = Load.Ready(emptyList()), bike = null)
        rule.onNodeWithText("No store has this bike to ride right now.").assertIsDisplayed()
        state.value = ride.copy(bikes = Load.Failed(LoadError.MISSING, "service_unavailable", 404))
        rule.onNodeWithText("The shop is not taking test rides right now.").assertIsDisplayed()
    }

    @Test
    @Config(qualifiers = "+vi")
    fun `twice as large Vietnamese text still reaches the button`() {
        RuntimeEnvironment.setFontScale(2f)
        show(ride.copy(time = "2026-12-28T02:00:00Z"))
        rule.onNodeWithText("Số điện thoại hoặc email").performScrollTo().performTextInput("an@example.test")
        rule.onNodeWithText("Xác nhận giờ hẹn").performScrollTo().assertIsDisplayed().performClick()
        assertEquals(listOf("book an@example.test"), done)
    }

    @Test
    fun `a booked visit has its time, a reminder and the way to move it`() {
        show(Load.Ready(booking))
        rule.onNodeWithText("Test ride: Sample City 3").assertIsDisplayed()
        rule.onNodeWithText("Size M, Grey").assertIsDisplayed()
        rule.onNodeWithText("Mon 28/12, 10:00, Vietnam time").assertIsDisplayed()
        rule.onNodeWithText("a reminder").assertIsDisplayed()
        rule.onNodeWithText("Move or cancel on the shop's page").performClick()
        assertEquals(listOf("page"), done)
    }

    @Test
    fun `a cancelled visit has no reminder and nothing to move`() {
        show(Load.Ready(booking.copy(state = "cancelled_by_shop")))
        rule.onNodeWithText("Cancelled by the shop").assertIsDisplayed()
        rule.onNodeWithText("a reminder").assertDoesNotExist()
        rule.onNodeWithText("Move or cancel on the shop's page").assertDoesNotExist()
    }

    @Test
    fun `the reminder turns on and off, and says when the phone keeps it silent`() {
        val visits = Visits({ null }, {}, {})
        val visit = visitOf(booking.copy(startsAt = Instant.now().plus(Duration.ofDays(3)).toString()))
        val app = RuntimeEnvironment.getApplication()
        val notifications = shadowOf(app.getSystemService(android.app.NotificationManager::class.java))
        shadowOf(app).grantPermissions(android.Manifest.permission.POST_NOTIFICATIONS)
        notifications.setNotificationsEnabled(true)
        rule.setContent { ToriTheme { ReminderSwitch(visits, visit) } }
        rule.onNode(isToggleable()).assertIsOff().performClick().assertIsOn()
        assertTrue(visits.all.value.single().remind)
        rule.onNode(isToggleable()).performClick().assertIsOff()
        assertFalse(visits.all.value.single().remind)
    }

    @Test
    fun `a visit within two hours offers no reminder`() {
        rule.setContent {
            ToriTheme { ReminderSwitch(Visits({ null }, {}, {}), visitOf(booking.copy(startsAt = Instant.now().plus(Duration.ofHours(1)).toString()))) }
        }
        rule.onNodeWithText("Remind me on this phone").assertDoesNotExist()
    }

    @Test
    fun `a time moved on the shop's page moves its reminder`() {
        val visits = Visits({ null }, {}, {})
        val far = Visit("o1", pickup = true, Both("", ""), Both("Hà Nội", "Hanoi"), Instant.now().plus(Duration.ofDays(9)).toString())
        val soon = far.copy(startsAt = Instant.now().plus(Duration.ofDays(3)).toString())
        visits.remind(far, on = true)
        val shown = mutableStateOf(far)
        rule.setContent { ToriTheme { ReminderSwitch(visits, shown.value) } }
        shown.value = soon
        rule.waitForIdle()
        assertEquals(soon.startsAt to true, visits.all.value.single().let { it.startsAt to it.remind })
    }
}
