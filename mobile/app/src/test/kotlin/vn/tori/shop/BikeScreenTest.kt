package vn.tori.shop

import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.getUnclippedBoundsInRoot
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.unit.Density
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
import vn.tori.shop.data.api.PublicPhoto
import vn.tori.shop.data.api.data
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
        rule.onNodeWithText("Sample City 3").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Colour: Green").performScrollTo().assertIsDisplayed()
        val price = rule.onNodeWithText("$490.00").performScrollTo().assertIsDisplayed()
        val size = rule.onNodeWithText("Size: S").performScrollTo().assertIsDisplayed()
        assertTrue(price.getUnclippedBoundsInRoot().bottom <= size.getUnclippedBoundsInRoot().top)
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
        rule.onNodeWithText("Grey").performScrollTo().performClick()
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
        rule.onNodeWithText("Add to cart").assertIsDisplayed().performClick()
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
    fun `an acknowledged addition replaces the visible primary action`() {
        show(cart = CartState(cart = cart, adding = "SC3-Green-S"))
        rule.onNodeWithText("Added to your cart.").assertIsDisplayed()
        rule.onNodeWithText("Add to cart").assertDoesNotExist()
        rule.onNodeWithText("View cart").assertIsDisplayed().performClick()
        assertEquals(listOf("cart"), done)
    }

    @Test
    fun `an answer without the requested item cannot confirm an addition`() {
        show(cart = CartState(cart = cart.copy(lines = cart.lines.drop(1)), adding = "SC3-Green-S"))
        rule.onNodeWithText("Could not confirm the addition.").assertIsDisplayed()
        rule.onNodeWithText("Added to your cart.").assertDoesNotExist()
        rule.onNodeWithText("View cart").assertDoesNotExist()
        rule.onNodeWithText("Add to cart").assertDoesNotExist()
        rule.onNodeWithText("Check cart").performClick()
        assertEquals(listOf("cart"), done)
    }

    @Test
    fun `the product price uses the supplied VND amount when USD is missing`() {
        show(bikeState().copy(variant = bike.variants[0].copy(priceUsdMinor = null)))
        rule.onNodeWithText("Prices shown in VND").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("12,900,000", substring = true).performScrollTo().assertIsDisplayed()
    }

    @Test
    fun `an unpriced variant shows the shop refusal and cannot be added`() {
        val unpriced = bike.variants.first().copy(priceVnd = null, priceUsdMinor = null, purchasable = false)
        show(bikeState().copy(variant = unpriced))
        rule.onNodeWithText("Price unverified").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Prices shown in VND").assertDoesNotExist()
        rule.onNodeWithText("Add to cart").assertDoesNotExist()
    }

    @Test
    fun `a full cart says so, and nothing is added while the last change is under way`() {
        val cart = mutableStateOf(CartState(adding = "SC3-Green-S", notice = CartNotice.FULL))
        rule.setContent { ToriTheme { BikeScreen(bikeState(), {}, {}, { _, _ -> }, {}, {}, cart.value, {}, {}, {}, {}) } }
        rule.onNodeWithText("Your cart already holds 10 different items. Order these first.").assertIsDisplayed()
        rule.onNodeWithText("View cart").assertDoesNotExist()
        rule.onNodeWithText("Added to your cart.").assertDoesNotExist()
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
    @Config(qualifiers = "en-rUS-w390dp-h844dp-mdpi")
    fun `single option gear places the working add between stock and fulfilment`() {
        show(gearState())
        val price = rule.onNodeWithText("$8.00").assertIsDisplayed()
        val stock = rule.onNodeWithText("2 in stock").assertIsDisplayed()
        val add = rule.onNodeWithText("Add to cart").assertIsDisplayed()
        val fulfilment = rule.onNodeWithText("Fulfilment")
        assertTrue(price.getUnclippedBoundsInRoot().bottom <= stock.getUnclippedBoundsInRoot().top)
        assertTrue(stock.getUnclippedBoundsInRoot().bottom <= add.getUnclippedBoundsInRoot().top)
        assertTrue(add.getUnclippedBoundsInRoot().bottom <= fulfilment.getUnclippedBoundsInRoot().top)
        rule.onNodeWithText("One size").assertDoesNotExist()
        rule.onNodeWithText("Book a free test ride").assertDoesNotExist()
        rule.onNodeWithText("Gear").assertIsDisplayed()
        rule.onNodeWithContentDescription(assistantLabel).performClick()
        add.performClick()
        rule.onNodeWithText("Product details").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Changed your mind").performScrollTo().assertIsDisplayed()
        assertEquals(listOf("assistant", "add BOTTLE"), done)
    }

    @Test
    @Config(qualifiers = "vi-w1440dp-h900dp-land-night-mdpi")
    fun `wide gear keeps actual sizes and confirmed purchase beside the product facts`() {
        val state = gearState(vi = true)
        val selected = requireNotNull(state.variant).copy(options = mapOf("size" to "M"))
        val other = selected.copy(sku = "BOTTLE-L", options = mapOf("size" to "L"))
        val detail = requireNotNull(state.bike.data).copy(variants = listOf(selected, other))
        show(state.copy(bike = Load.Ready(detail), variant = selected), CartState(cart = cart, adding = "BOTTLE"))
        val facts = rule.onNodeWithText("Thông tin sản phẩm").assertIsDisplayed()
        val fulfilment = rule.onNodeWithText("Nhận hàng").assertIsDisplayed()
        assertTrue(facts.getUnclippedBoundsInRoot().right <= fulfilment.getUnclippedBoundsInRoot().left)
        rule.onNodeWithText("Cỡ: M").assertIsDisplayed()
        rule.onNodeWithText("L").performClick()
        rule.onNodeWithText("Đã thêm vào giỏ hàng.").assertIsDisplayed()
        rule.onNodeWithText("Xem giỏ hàng").performClick()
        assertEquals(listOf("size" to "L"), chosen)
        assertEquals(listOf("cart"), done)
    }

    @Test
    @Config(qualifiers = "vi-w768dp-h900dp-night-mdpi")
    fun `gear purchase and delivery stay reachable with doubled text`() {
        rule.setContent {
            ToriTheme {
                CompositionLocalProvider(LocalDensity provides Density(LocalDensity.current.density, fontScale = 2f)) {
                    BikeScreen(
                        gearState(vi = true).copy(deliveryArea = null, delivery = null),
                        {}, {}, { _, _ -> }, {}, {}, CartState(), { done += "add $it" }, {}, {}, {},
                    )
                }
            }
        }
        rule.onNodeWithText("Thêm vào giỏ").performScrollTo().assertIsDisplayed().performClick()
        rule.onNodeWithText("Chọn khu vực giao hàng").performScrollTo().assertIsDisplayed()
        assertEquals(listOf("add BOTTLE"), done)
    }

    @Test
    fun `gear addition without the selected SKU only offers to check the cart`() {
        show(gearState(), CartState(cart = cart.copy(lines = cart.lines.filterNot { it.sku == "BOTTLE" }), adding = "BOTTLE"))
        rule.onNodeWithText("Could not confirm the addition.").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("View cart").assertDoesNotExist()
        rule.onNodeWithText("Check cart").performScrollTo().performClick()
        assertEquals(listOf("cart"), done)
    }

    @Test
    fun `unverified gear price prevents purchase`() {
        val state = gearState()
        val unpriced = requireNotNull(state.variant).copy(priceVnd = null, priceUsdMinor = null, purchasable = false)
        show(state.copy(variant = unpriced))
        rule.onNodeWithText("Price unverified").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Add to cart").assertDoesNotExist()
        rule.onNodeWithText("View cart").assertDoesNotExist()
    }

    @Test
    fun `sold out gear displays stock and does not show add`() {
        val state = gearState()
        show(state.copy(variant = requireNotNull(state.variant).copy(available = 0, purchasable = false)))
        rule.onNodeWithText("Out of stock").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Add to cart").assertDoesNotExist()
    }

    @Test
    fun `gear with an area lookup failure can retry without losing purchase`() {
        show(gearState().copy(delivery = Load.Failed(LoadError.SERVER)))
        rule.onNodeWithText("Couldn’t check delivery for this area.").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Delivery area: Ho Chi Minh City").assertIsDisplayed()
        rule.onNodeWithText("Estimated delivery", substring = true).assertDoesNotExist()
        rule.onNodeWithText("Try again").performScrollTo().performClick()
        rule.onNodeWithText("Add to cart").performScrollTo().performClick()
        assertEquals(listOf("deliver to hcm", "add BOTTLE"), done)
    }

    @Test
    fun `gear load error offers retry`() {
        show(BikeState(bike = Load.Failed(LoadError.SERVER), gear = true))
        rule.onNodeWithText("Couldn’t load product").assertIsDisplayed()
        rule.onNodeWithText("Try again").performClick()
        assertEquals(listOf("retry"), done)
    }

    @Test
    fun `loading gear keeps purchase unavailable`() {
        show(BikeState(gear = true))
        rule.onNodeWithText("Loading product…").assertIsDisplayed()
        rule.onNodeWithText("Add to cart").assertDoesNotExist()
    }

    @Test
    @Config(qualifiers = "+vi")
    fun `missing gear offers back and no retry`() {
        show(BikeState(bike = Load.Failed(LoadError.MISSING), gear = true))
        rule.onNodeWithText("Không còn sản phẩm này").assertIsDisplayed()
        rule.onNodeWithText("Thử lại").assertDoesNotExist()
        rule.onNodeWithContentDescription("Quay lại").performClick()
        assertEquals(listOf("back"), done)
    }

    @Test
    fun `gear gallery has named actions that move the count without a swipe`() {
        val state = gearState()
        val detail = requireNotNull(state.bike.data).copy(photos = listOf(
            PublicPhoto("file:///front.png", "Front"),
            PublicPhoto("file:///side.png", "Side"),
        ))
        show(state.copy(bike = Load.Ready(detail)))
        rule.onNodeWithText("1 / 2").assertIsDisplayed()
        rule.onNodeWithContentDescription("Previous photo").assertIsNotEnabled()
        rule.onNodeWithContentDescription("Next photo").performClick()
        rule.onNodeWithText("2 / 2").assertIsDisplayed()
        rule.onNodeWithContentDescription("Next photo").assertIsNotEnabled()
        rule.onNodeWithContentDescription("Previous photo").performClick()
        rule.onNodeWithText("1 / 2").assertIsDisplayed()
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
