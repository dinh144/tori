package vn.tori.shop

import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.getUnclippedBoundsInRoot
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import vn.tori.shop.data.DeliveryOffer
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.LoadError
import vn.tori.shop.feature.bike.BikeScreen
import vn.tori.shop.feature.bike.BikeState
import vn.tori.shop.feature.bike.Moved
import vn.tori.shop.feature.cart.CartNotice
import vn.tori.shop.feature.cart.CartState
import vn.tori.shop.ui.theme.ToriTheme

@RunWith(RobolectricTestRunner::class)
@Config(qualifiers = PHONE)
class BikeScreenTest {
    @get:Rule
    val rule = screenRule()

    private val chosen = mutableListOf<Pair<String, String>>()
    private val done = mutableListOf<String>()
    private lateinit var assistantLabel: String

    private fun show(state: BikeState = bikeState(), cart: CartState = CartState()) = rule.setContent {
        ToriTheme {
            assistantLabel = LocalContext.current.getString(R.string.assistant_open)
            BikeScreen(
                state,
                onBack = { done += "back" },
                onRetry = { done += "retry" },
                onChoose = { key, value -> chosen += key to value },
                onRetryNearby = { done += "nearby" },
                onOpen3d = { done += "3d" },
                cart = cart,
                onAdd = { done += "add $it" },
                onOpenCart = { done += "cart" },
                onTestRide = { done += "ride" },
                onDeliveryArea = { done += "deliver to $it" },
                onAssistant = { done += "assistant" },
            )
        }
    }

    @Test
    fun `shows the chosen variant's price, stock, stores, pickup and delivery`() {
        show()
        rule.onNodeWithText("Sample City 3").assertIsDisplayed()
        rule.onNodeWithText("Colour: Green").assertIsDisplayed()
        rule.onNodeWithText("$490.00").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("2 in stock").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Ho Chi Minh City: 2 in stock").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Hanoi: none").performScrollTo().assertIsDisplayed()
        // The shop's clock: 03:00 UTC is 10:00 in Ho Chi Minh City.
        rule.onNodeWithText("from Mon 28/12, 10:00, Ho Chi Minh City").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Estimated delivery to Ho Chi Minh City: 28/12/2026 to 30/12/2026.").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Delivery area: Ho Chi Minh City").performScrollTo().performClick()
        rule.onNodeWithText("Hanoi").performClick()
        assertEquals(listOf("deliver to hn"), done)
    }

    @Test
    fun `delivery waits for the customer to choose an area`() {
        show(bikeState().copy(deliveryArea = null, delivery = null))
        rule.onNodeWithText("Choose delivery area").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Estimated delivery", substring = true).assertDoesNotExist()
        rule.onNodeWithText("Store pickup only").assertDoesNotExist()
    }

    @Test
    @Config(qualifiers = "+vi-night")
    fun `without an estimate delivery dates are unavailable and pickup still shows`() {
        show(bikeState().copy(delivery = Load.Ready(null)))
        rule.onNodeWithText("Chưa có ngày giao dự kiến cho sản phẩm này.").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Nhận tại cửa hàng").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Chỉ nhận tại cửa hàng").assertDoesNotExist()
    }

    @Test
    fun `a delivery refusal gives pickup as the alternative and keeps the area choice`() {
        show(bikeState().copy(deliveryArea = "hn", delivery = Load.Ready(DeliveryOffer.Refused("stock_unavailable"))))
        rule.onNodeWithText("Store pickup only").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Delivery area: Hanoi").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Estimated delivery", substring = true).assertDoesNotExist()
    }

    @Test
    fun `colours and sizes are chosen, and a size that is not made cannot be`() {
        show()
        rule.onNodeWithText("Grey").performClick()
        rule.onNodeWithText("M (out of stock)").performScrollTo().performClick()
        rule.onNodeWithText("L (not made)").assertIsNotEnabled()
        assertEquals(listOf("finish" to "Grey", "size" to "M"), chosen)
    }

    @Test
    fun `a size lost with another colour is told`() {
        show(bikeState().copy(moved = Moved(picked = "Grey", lost = "S", now = "M")))
        rule.onNodeWithText("Grey is not made in S. M is chosen.").performScrollTo().assertIsDisplayed()
    }

    @Test
    fun `back and add to cart reach their actions`() {
        show()
        rule.onNodeWithText("Recall notice · 10 December 2026").assertDoesNotExist()
        rule.onNodeWithContentDescription("Back").performClick()
        rule.onNodeWithText("Add to cart").performScrollTo().performClick()
        rule.onNodeWithText("Book a free test ride").performScrollTo().performClick()
        assertEquals(listOf("back", "add SC3-Green-S", "ride"), done)
    }

    @Test
    @Config(qualifiers = "+vi-night")
    fun `the ride and assistant buttons have separate touch targets`() {
        show()
        val ride = rule.onNodeWithText("Đặt lịch thử xe miễn phí").performScrollTo().assertIsDisplayed()
        val assistant = rule.onNodeWithContentDescription(assistantLabel).assertIsDisplayed()
        assertTrue(assistant.getUnclippedBoundsInRoot().bottom <= ride.getUnclippedBoundsInRoot().top)
        ride.performClick()
        assistant.performClick()
        assertEquals(listOf("ride", "assistant"), done)
    }

    @Test
    fun `the Marlin recall links sit above the working add to cart button`() {
        show(bikeState().copy(bike = Load.Ready(bike.copy(slug = "trek-marlin-6-gen-3"))))
        rule.onNodeWithText("Recall notice · 10 December 2026").performScrollTo().assertIsDisplayed()
        val links = rule.onNodeWithText("Check the serial number (WTU) at Trek · CPSC notice 27-126")
        links.performScrollTo().assertIsDisplayed()
        val buy = rule.onNodeWithText("Add to cart").performScrollTo()
        assertTrue(links.getUnclippedBoundsInRoot().bottom <= buy.getUnclippedBoundsInRoot().top)
        buy.performClick()
        assertEquals(listOf("add SC3-Green-S"), done)
    }

    @Test
    @Config(qualifiers = "+vi")
    fun `the Vietnamese Marlin recall is shown even without a variant`() {
        val marlin = bike.copy(slug = "trek-marlin-6-gen-3", variants = emptyList())
        show(bikeState().copy(bike = Load.Ready(marlin), variant = null))
        rule.onNodeWithText("Thông báo thu hồi · 10/12/2026").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Kiểm tra số sê-ri (WTU) tại Trek · Thông báo CPSC 27-126")
            .performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Thêm vào giỏ").assertDoesNotExist()
    }

    @Test
    fun `what the cart said about this variant stands below the button`() {
        show(cart = CartState(adding = "SC3-Green-S"))
        rule.onNodeWithText("Added to your cart.").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("View cart").performScrollTo().performClick()
        assertEquals(listOf("cart"), done)
    }

    @Test
    fun `a full cart says so, and nothing is added while the last change is under way`() {
        val cart = mutableStateOf(CartState(adding = "SC3-Green-S", notice = CartNotice.FULL))
        rule.setContent { ToriTheme { BikeScreen(bikeState(), {}, {}, { _, _ -> }, {}, {}, cart.value, {}, {}, {}, {}) } }
        rule.onNodeWithText("Your cart already holds 10 different items. Order these first.").performScrollTo().assertIsDisplayed()
        cart.value = CartState(busy = true, adding = "SC3-Green-S")
        rule.onNodeWithText("Add to cart").assertIsNotEnabled()
        // Another variant's answer does not belong here.
        cart.value = CartState(adding = "SC3-Grey-L")
        rule.onNodeWithText("Added to your cart.").assertDoesNotExist()
    }

    @Test
    fun `gear shows its own facts and says when it cannot be sent`() {
        val gear = bike.copy(
            specs = Json.parseToJsonElement("""{"capacity_ml": 620, "source_note": "x"}""").jsonObject,
            variants = listOf(bike.variants[0].copy(pickupOnly = true)),
        )
        show(BikeState(Load.Ready(gear), gear.variants[0], nearby = Load.Ready(nearby), gear = true))
        rule.onNodeWithText("Book a free test ride").assertDoesNotExist()
        rule.onNodeWithText("Store pickup only").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Delivery").assertDoesNotExist()
        rule.onNodeWithText("620 ml").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Every specification from the maker", substring = true).assertDoesNotExist()
    }

    @Test
    fun `a bike above the shop's limit names the deposit and promises no delivery`() {
        val dear = bike.copy(cardLimitVnd = 12_899_999)
        show(bikeState().copy(bike = Load.Ready(dear)))
        rule.onNodeWithText("Orders above ₫12,899,999: 10% deposit online", substring = true).performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Delivery").assertDoesNotExist()
    }

    @Test
    @Config(qualifiers = "+vi-night")
    fun `the shipping fee can refuse VND delivery but an exact card limit is allowed`() {
        val selected = bike.variants[0].copy(priceVnd = 99_950_000)
        val detail = bike.copy(cardLimitVnd = 99_999_999)
        val state = mutableStateOf(bikeState().copy(
            bike = Load.Ready(detail), variant = selected,
            nearby = Load.Ready(nearby.copy(areas = mapOf("hcm" to "Thành phố Hồ Chí Minh"))),
        ))
        rule.setContent { ToriTheme { BikeScreen(state.value, {}, {}, { _, _ -> }, {}, {}, CartState(), {}, {}, {}, {}) } }
        rule.onNodeWithText("Chỉ nhận tại cửa hàng").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Dự kiến giao đến", substring = true).assertDoesNotExist()
        val quote = (state.value.delivery as Load.Ready).data as DeliveryOffer.Quote
        rule.runOnIdle { state.value = state.value.copy(delivery = Load.Ready(quote.copy(feeVnd = 49_999))) }
        rule.onNodeWithText("Dự kiến giao đến Thành phố Hồ Chí Minh: 28/12/2026 đến 30/12/2026.").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Chỉ nhận tại cửa hàng").assertDoesNotExist()
    }

    @Test
    fun `stores that did not answer are asked again`() {
        show(bikeState().copy(nearby = Load.Failed(LoadError.SERVER)))
        rule.onNodeWithText("Stock by store could not be loaded.").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Try again").performClick()
        assertEquals(listOf("nearby"), done)
    }

    @Test
    fun `every specification is one tap away`() {
        show()
        rule.onNodeWithText("Frame").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Weight").assertDoesNotExist()
        rule.onNodeWithText("Every specification from the maker (4)").performScrollTo().performClick()
        rule.onNodeWithText("13.2").performScrollTo().assertIsDisplayed()
    }

    @Test
    fun `a bike that is gone says so without a retry`() {
        show(BikeState(bike = Load.Failed(LoadError.MISSING)))
        rule.onNodeWithText("This bike is no longer in the shop.").assertIsDisplayed()
        rule.onNodeWithText("Try again").assertDoesNotExist()
        assertTrue(done.isEmpty())
    }

    @Test
    fun `a size that cannot be bought still leads to a test ride of another one`() {
        val soldOut = bike.variants[1]
        show(bikeState().copy(variant = soldOut))
        rule.onNodeWithText("Add to cart").assertDoesNotExist()
        rule.onNodeWithText("Book a free test ride").performScrollTo().performClick()
        assertEquals(listOf("ride"), done)
    }
}
