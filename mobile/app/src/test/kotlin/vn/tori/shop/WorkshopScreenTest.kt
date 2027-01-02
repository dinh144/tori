package vn.tori.shop

import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import vn.tori.shop.data.BOOKING_NOT_SENT
import vn.tori.shop.data.api.CartService
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.LoadError
import vn.tori.shop.data.api.UsdRate
import vn.tori.shop.feature.cart.CartNotice
import vn.tori.shop.feature.cart.CartState
import vn.tori.shop.feature.workshop.WorkshopScreen
import vn.tori.shop.feature.workshop.WorkshopState
import vn.tori.shop.ui.common.usdMinor
import vn.tori.shop.ui.theme.ToriTheme

@RunWith(RobolectricTestRunner::class)
@Config(qualifiers = PHONE)
class WorkshopScreenTest {
    @get:Rule
    val rule = screenRule()

    private val identity = mutableStateOf<Load<*>>(Load.Ready(Unit))
    private val state = mutableStateOf(workshopFixture())
    private val cartState = mutableStateOf(CartState())
    private var retries = 0
    private var cartOpens = 0
    private val bookings = mutableListOf<String>()

    private fun show(initial: WorkshopState) {
        state.value = initial
        rule.setContent {
            ToriTheme {
                WorkshopScreen(
                    state = state.value,
                    cart = cartState.value,
                    onRetry = {},
                    onFaultWords = {},
                    onSuggest = {},
                    onChooseService = { state.value = state.value.copy(selectedService = it, time = null) },
                    onChooseSuggested = {},
                    onChooseStore = {},
                    onChooseDay = {},
                    onChooseTime = { state.value = state.value.copy(time = it) },
                    onRetryTimes = { retries++ },
                    onBookAssessment = { bookings.add(it) },
                    onAddPaidService = {},
                    onOpenCart = { cartOpens++ },
                    identity = identity.value,
                    onVerify = { retries++ },
                )
            }
        }
    }

    @Test
    fun `workshop hides retained contact and fault text until identity is verified`() {
        identity.value = Load.Loading
        show(workshopFixture().copy(selectedService = workshopServices.first(), faultWords = "Private fault description", contact = "0901234567"))
        rule.onNode(hasSetTextAction()).assertDoesNotExist()
        identity.value = Load.Failed(LoadError.OFFLINE)
        rule.onNodeWithText("No connection. Check your network and try again.").assertIsDisplayed()
        rule.onNode(hasSetTextAction()).assertDoesNotExist()
        rule.onNodeWithText("0901234567").assertDoesNotExist()
        rule.onNodeWithText("Private fault description").assertDoesNotExist()
        rule.onNodeWithText("Book assessment").assertDoesNotExist()
        rule.onNodeWithText("What’s wrong with the bike?").assertDoesNotExist()
        rule.onNodeWithText("Try again").performClick()
        rule.runOnIdle { assertEquals(1, retries) }
        identity.value = Load.Ready(Unit)
        rule.onNodeWithText("What’s wrong with the bike?").performScrollTo().performClick()
        rule.onNodeWithText("Private fault description").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("0901234567").performScrollTo().assertIsDisplayed()
    }

    @Test
    @Config(qualifiers = "vi-w390dp-h844dp-night")
    fun `workshop tells the visitor when their booking was not sent`() {
        show(workshopFixture().copy(selectedService = workshopServices.first(), problem = Load.Failed(LoadError.SERVER, BOOKING_NOT_SENT)))
        rule.onNodeWithText("Yêu cầu đặt lịch chưa được gửi. Hãy chọn giờ rồi thử lại.").performScrollTo().assertIsDisplayed()
    }

    @Test
    fun `two open repair assessments are not called test rides`() {
        show(workshopFixture().copy(selectedService = workshopServices.first(), problem = Load.Failed(LoadError.SERVER, "assessment_open_limit", 409)))
        rule.onNodeWithText("You already have two repair assessments to come. Move or cancel one first.").performScrollTo().assertIsDisplayed()
    }

    @Test
    fun `a cart notice about another item is not shown, one about this service is`() {
        val cart = mutableStateOf(CartState(notice = CartNotice.LIMIT, adding = "bike"))
        rule.setContent {
            ToriTheme { WorkshopScreen(workshopFixture(paid = true), cart.value, {}, {}, {}, {}, {}, {}, {}, {}, {}, {}, {}, {}, {}) }
        }
        rule.onNodeWithText("You can order at most 10 of one item.").assertDoesNotExist()
        cart.value = CartState(notice = CartNotice.FULL, adding = "quick-check")
        rule.onNodeWithText("Add service to cart").performScrollTo()
        rule.onNodeWithText(RuntimeEnvironment.getApplication().getString(R.string.cart_full)).performScrollTo().assertIsDisplayed()
    }

    @Test
    fun `english workshop shows USD with the server rate and rate credit`() {
        show(workshopFixture(UsdRate("ExchangeRate-API", "2026-12-01", "25000")))
        rule.onNodeWithText("30 min · Free assessment").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("30 min · $6.00").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("USD prices are estimates", substring = true).performScrollTo().assertIsDisplayed()
    }

    @Test
    fun `english workshop falls back to VND when there is no rate`() {
        show(workshopFixture(null))
        rule.onNodeWithText("30 min · ₫150,000").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("USD prices are estimates", substring = true).assertDoesNotExist()
    }

    @Test
    @Config(qualifiers = "+vi")
    fun `vietnamese workshop shows VND even when a USD rate is present`() {
        show(workshopFixture(UsdRate("ExchangeRate-API", "2026-12-01", "25000")))
        rule.onNodeWithText("30 phút · Đánh giá miễn phí").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("30 phút · 150.000", substring = true).performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("$6.00", substring = true).assertDoesNotExist()
    }

    @Test
    fun `phone chooser gives way to one assessment and a contact gated action`() {
        show(workshopFixture())
        rule.onNodeWithText("If the brakes", substring = true).assertIsDisplayed()
        rule.onNode(hasSetTextAction()).assertDoesNotExist()
        rule.onNodeWithText("Book assessment").assertDoesNotExist()
        rule.onNodeWithText("Repair assessment").performScrollTo().performClick()
        rule.onNodeWithText("Choose a service").assertDoesNotExist()
        rule.onNodeWithText("Quick check").assertDoesNotExist()
        rule.onNodeWithText("No payment to book.", substring = true).performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("10:00").performScrollTo().performClick()
        rule.onNodeWithContentDescription("Change workshop time").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Your workshop visit").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Book assessment").assertIsNotEnabled()
        rule.runOnIdle {
            assertEquals(emptyList<String>(), bookings)
            state.value = state.value.copy(contact = "0901234567")
        }
        rule.onNodeWithText("Book assessment").performScrollTo().performClick()
        rule.runOnIdle { assertEquals(listOf("0901234567"), bookings) }
        rule.onNodeWithText("Change service").performScrollTo().performClick()
        rule.onNodeWithText("Quick check").performScrollTo().assertIsDisplayed()
    }

    @Test
    fun `unsafe advice remains visible when the private description is collapsed`() {
        show(workshopFixture().copy(faultWords = "Front brake will not stop"))
        rule.onNodeWithText("Do not ride it. Bring it in.").assertIsDisplayed()
        rule.onNodeWithText("Front brake will not stop").assertDoesNotExist()
        rule.onNodeWithText("What’s wrong with the bike?").performClick()
        rule.onNodeWithText("Front brake will not stop").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Choose this service").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Ask the", substring = true).assertDoesNotExist()
    }

    @Test
    fun `time failure keeps the service and offers a retry without an enabled purchase`() {
        show(workshopFixture().copy(selectedService = workshopServices.last(), times = Load.Failed(LoadError.OFFLINE)))
        rule.onNodeWithText("Quick check").assertIsDisplayed()
        rule.onNodeWithText("Couldn’t load workshop times").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Try again").performScrollTo().performClick()
        rule.onNodeWithText("Add service to cart").assertIsNotEnabled()
        rule.runOnIdle { assertEquals(1, retries) }
    }

    @Test
    fun `paid terms use one percent and only confirmed service replaces the add action`() {
        val service = workshopServices.last()
        val appointment = CartService("s1", service.code, workshopTime, 1)
        show(workshopFixture().copy(selectedService = service, time = workshopTime))
        rule.onNodeWithText("A 30% no-show fee applies.", substring = true).performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Book assessment").assertDoesNotExist()
        rule.onNodeWithText("Add service to cart").performScrollTo().assertIsDisplayed()

        rule.runOnIdle { cartState.value = CartState(notice = CartNotice.FULL, adding = service.code) }
        rule.onNodeWithText("Your cart already holds 10 different items.", substring = true).performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("View cart").assertDoesNotExist()

        rule.runOnIdle { cartState.value = CartState(notice = CartNotice.ERROR, adding = service.code) }
        rule.onNodeWithText("Check cart").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("View cart").assertDoesNotExist()

        rule.runOnIdle {
            state.value = state.value.copy(addedToCart = true)
            cartState.value = CartState(cart = cart.copy(services = listOf(appointment)))
        }
        rule.onNodeWithText("Add service to cart").assertDoesNotExist()
        rule.onNodeWithText("View cart").performScrollTo().performClick()
        rule.runOnIdle { assertEquals(1, cartOpens) }
    }

    @Test
    @Config(qualifiers = "vi-w1440dp-h900dp-land-night-mdpi")
    fun `wide workshop retains the service chooser next to terms and times`() {
        show(workshopFixture().copy(selectedService = workshopServices.last()))
        rule.onNode(hasText("Kiểm tra nhanh") and hasClickAction()).assertIsDisplayed()
        rule.onNodeWithText("Chọn dịch vụ").assertIsDisplayed()
        rule.onNodeWithText("Nếu vắng mặt, xưởng giữ 30% phí dịch vụ.", substring = true).assertIsDisplayed()
        rule.onNodeWithText("Giờ Việt Nam").assertIsDisplayed()
        rule.onNodeWithText("Đổi dịch vụ").assertDoesNotExist()
    }

    @Test
    fun `usdMinor matches server rounding and rejects missing or invalid rates`() {
        val rate = UsdRate("Test", "2026-12-01", "25000")
        assertEquals(600L, usdMinor(150_000, rate))
        assertEquals(1L, usdMinor(125, rate))
        assertEquals(2L, usdMinor(375, rate))
        assertEquals(1L, usdMinor(1, rate))
        assertEquals(0L, usdMinor(0, rate))
        assertEquals(591L, usdMinor(150_000, UsdRate("Test", "2026-12-01", "25400")))
        assertNull(usdMinor(150_000, null))
        assertNull(usdMinor(150_000, UsdRate("Test", "2026-12-01", null)))
        assertNull(usdMinor(150_000, UsdRate("Test", "2026-12-01", "0")))
        assertNull(usdMinor(150_000, UsdRate("Test", "2026-12-01", "bad")))
    }
}
