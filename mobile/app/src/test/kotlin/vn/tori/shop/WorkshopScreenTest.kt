package vn.tori.shop

import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasSetTextAction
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
import vn.tori.shop.data.api.FreeTimes
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.LoadError
import vn.tori.shop.data.api.Service
import vn.tori.shop.data.api.Services
import vn.tori.shop.data.api.UsdRate
import vn.tori.shop.data.api.WorkshopStore
import vn.tori.shop.feature.cart.CartNotice
import vn.tori.shop.feature.cart.CartState
import vn.tori.shop.feature.workshop.WorkshopScreen
import vn.tori.shop.feature.workshop.WorkshopState
import vn.tori.shop.ui.common.usdMinor
import vn.tori.shop.ui.theme.ToriTheme
import java.time.LocalDate

@RunWith(RobolectricTestRunner::class)
@Config(qualifiers = PHONE)
class WorkshopScreenTest {
    @get:Rule
    val rule = screenRule()

    private val services = listOf(
        Service("repair-assessment", "Đánh giá sửa chữa", "Repair assessment", minutes = 30, priceVnd = 0, assessment = true),
        Service("quick-check", "Kiểm tra nhanh", "Quick check", minutes = 30, priceVnd = 150_000, assessment = false),
    )

    private val workshopStores = listOf(WorkshopStore(1, "Hà Nội", "Hanoi"))

    private fun workshopState(rate: UsdRate?) = WorkshopState(
        days = listOf(LocalDate.of(2026, 12, 28)),
        catalogue = Load.Ready(Services(services, workshopStores, usdRate = rate)),
        selectedService = services.first(),
        selectedStoreId = 1,
        times = Load.Ready(FreeTimes(1, listOf("2026-12-28T03:00:00Z"))),
    )

    private val identity = mutableStateOf<Load<*>>(Load.Ready(Unit))
    private var retries = 0

    private fun show(state: WorkshopState, cart: CartState = CartState()) = rule.setContent {
        ToriTheme {
            WorkshopScreen(
                state = state,
                cart = cart,
                onRetry = {},
                onFaultWords = {},
                onSuggest = {},
                onChooseService = {},
                onChooseSuggested = {},
                onChooseStore = {},
                onChooseDay = {},
                onChooseTime = {},
                onRetryTimes = {},
                onBookAssessment = {},
                onAddPaidService = {},
                onOpenCart = {},
                identity = identity.value,
                onVerify = { retries++ },
            )
        }
    }

    @Test
    fun `workshop hides retained contact and fault text until identity is verified`() {
        identity.value = Load.Loading
        show(workshopState(null).copy(faultWords = "Private fault description", contact = "0901234567"))
        rule.onNode(hasSetTextAction()).assertDoesNotExist()
        identity.value = Load.Failed(LoadError.OFFLINE)
        rule.onNodeWithText("No connection. Check your network and try again.").assertIsDisplayed()
        rule.onNode(hasSetTextAction()).assertDoesNotExist()
        rule.onNodeWithText("0901234567").assertDoesNotExist()
        rule.onNodeWithText("Private fault description").assertDoesNotExist()
        rule.onNodeWithText("Confirm the time").assertDoesNotExist()
        rule.onNodeWithText("Try again").performClick()
        rule.runOnIdle { assertEquals(1, retries) }
        identity.value = Load.Ready(Unit)
        rule.onNodeWithText("Private fault description").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("0901234567").performScrollTo().assertIsDisplayed()
    }

    @Test
    @Config(qualifiers = "vi-w390dp-h844dp-night")
    fun `workshop tells the visitor when their booking was not sent`() {
        show(workshopState(null).copy(problem = Load.Failed(LoadError.SERVER, BOOKING_NOT_SENT)))
        rule.onNodeWithText("Yêu cầu đặt lịch chưa được gửi. Hãy chọn giờ rồi thử lại.").performScrollTo().assertIsDisplayed()
    }

    @Test
    fun `two open repair assessments are not called test rides`() {
        show(workshopState(null).copy(problem = Load.Failed(LoadError.SERVER, "assessment_open_limit", 409)))
        rule.onNodeWithText("You already have two repair assessments to come. Move or cancel one first.").performScrollTo().assertIsDisplayed()
    }

    @Test
    fun `a cart notice about another item is not shown, one about this service is`() {
        val cart = mutableStateOf(CartState(notice = CartNotice.LIMIT, adding = "bike"))
        rule.setContent {
            ToriTheme { WorkshopScreen(workshopState(null).copy(selectedService = services[1]), cart.value, {}, {}, {}, {}, {}, {}, {}, {}, {}, {}, {}, {}, {}) }
        }
        rule.onNodeWithText("You can order at most 10 of one item.").assertDoesNotExist()
        cart.value = CartState(notice = CartNotice.FULL, adding = "quick-check")
        rule.onNodeWithText("Add service to cart").performScrollTo()
        rule.onNodeWithText(RuntimeEnvironment.getApplication().getString(R.string.cart_full)).performScrollTo().assertIsDisplayed()
    }

    @Test
    fun `english workshop shows USD with the server rate and rate credit`() {
        show(workshopState(UsdRate("ExchangeRate-API", "2026-12-01", "25000")))
        rule.onNodeWithText("30 min · Free").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("30 min · $6.00").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("USD prices are estimates", substring = true).performScrollTo().assertIsDisplayed()
    }

    @Test
    fun `english workshop falls back to VND when there is no rate`() {
        show(workshopState(null))
        rule.onNodeWithText("30 min · ₫150,000").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("USD prices are estimates", substring = true).assertDoesNotExist()
    }

    @Test
    @Config(qualifiers = "+vi")
    fun `vietnamese workshop shows VND even when a USD rate is present`() {
        show(workshopState(UsdRate("ExchangeRate-API", "2026-12-01", "25000")))
        rule.onNodeWithText("30 phút · Miễn phí").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("30 phút · 150.000", substring = true).performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("$6.00", substring = true).assertDoesNotExist()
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
