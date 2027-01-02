package vn.tori.shop

import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextInput
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import vn.tori.shop.data.api.FreeTimes
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.LoadError
import vn.tori.shop.feature.visit.TestRideScreen
import vn.tori.shop.feature.visit.TestRideState
import vn.tori.shop.ui.theme.ToriTheme

@RunWith(RobolectricTestRunner::class)
@Config(qualifiers = "en-rUS-w390dp-h844dp")
class TestRideScreenTest {
    @get:Rule
    val rule = screenRule()

    private val state = mutableStateOf(rideLong)
    private val identity = mutableStateOf<Load<*>>(Load.Ready(Unit))
    private val sent = mutableListOf<String>()
    private var retries = 0

    private fun show(ride: TestRideState = rideLong) {
        state.value = ride
        rule.setContent {
            ToriTheme {
                TestRideScreen(
                    state = state.value,
                    onBack = {},
                    onRetry = {},
                    onStore = {},
                    onBike = { state.value = state.value.copy(bike = it, needsBikeChoice = false) },
                    onDay = {},
                    onTime = { state.value = state.value.copy(time = it) },
                    onRetryTimes = { retries++ },
                    onBook = { sent.add(it) },
                    identity = identity.value,
                    onContact = { state.value = state.value.copy(contact = it) },
                )
            }
        }
    }

    @Test
    fun `long variants open on demand`() {
        show()
        rule.onNodeWithText("Sample City 3").assertIsDisplayed()
        rule.onNodeWithText("Size M, Blue").assertDoesNotExist()
        rule.onNodeWithContentDescription("Change bike variant").performScrollTo().performClick()
        rule.onNodeWithText("Size M, Blue").performScrollTo().performClick()
        rule.onNodeWithText("Size M, Blue").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Size S, Green").assertDoesNotExist()
    }

    @Test
    fun `times use Vietnam periods and collapse to a recap after selection`() {
        show()
        rule.onNodeWithText("09:00").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("13:45").assertDoesNotExist()
        rule.onNodeWithText("Afternoon").performScrollTo().performClick()
        rule.onNodeWithText("13:00").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("13:15").assertDoesNotExist()
        rule.onNodeWithText("13:45").performScrollTo().performClick()
        rule.onNodeWithText("13:00").assertDoesNotExist()
        rule.onNodeWithText("Mon 28/12, 13:45").performScrollTo().assertIsDisplayed()
        rule.onNodeWithContentDescription("Change ride time").performScrollTo().performClick()
        rule.onNodeWithText("Evening").performScrollTo().performClick()
        rule.onNodeWithText("18:30").performScrollTo().assertIsDisplayed()
    }

    @Test
    fun `a lost slot has reload while a connection failure has retry`() {
        show(ride.copy(times = Load.Ready(FreeTimes(1, emptyList())), problem = Load.Failed(LoadError.SERVER, "workshop_unavailable")))
        rule.onNodeWithText("Reload times").performScrollTo().performClick()
        rule.onNodeWithText("That time is no longer free. Choose another time.").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Confirm test ride").assertIsNotEnabled()
        rule.runOnIdle { state.value = ride.copy(times = Load.Failed(LoadError.OFFLINE)) }
        rule.onNodeWithText("Reload times").assertDoesNotExist()
        rule.onNodeWithText("Try again").performScrollTo().performClick()
        rule.runOnIdle { assertEquals(2, retries) }
    }

    @Test
    fun `identity failure hides typed contact and the booking action`() {
        show(ride.copy(time = "2026-12-28T03:15:00Z"))
        rule.onNode(hasSetTextAction()).performScrollTo().performTextInput("customer@example.test")
        rule.onNodeWithText("customer@example.test").assertIsDisplayed()
        rule.runOnIdle { identity.value = Load.Failed(LoadError.OFFLINE) }
        rule.onNodeWithText("customer@example.test").assertDoesNotExist()
        rule.onNode(hasSetTextAction()).assertDoesNotExist()
        rule.onNodeWithText("Confirm test ride").assertDoesNotExist()
        rule.runOnIdle { identity.value = Load.Ready(Unit) }
        // The typed contact is kept: it was only hidden.
        rule.onNodeWithText("customer@example.test").performScrollTo().assertIsDisplayed()
        rule.runOnIdle { assertEquals(emptyList<String>(), sent) }
    }

    @Test
    fun `the contact draft survives refreshing the offered bikes`() {
        show()
        rule.onNode(hasSetTextAction()).performScrollTo().performTextInput("customer@example.test")
        rule.runOnIdle { state.value = state.value.copy(bikes = Load.Loading) }
        rule.onNode(hasSetTextAction()).assertDoesNotExist()
        rule.runOnIdle { state.value = state.value.copy(bikes = rideLong.bikes) }
        rule.onNodeWithText("customer@example.test").performScrollTo().assertIsDisplayed()
    }
}
