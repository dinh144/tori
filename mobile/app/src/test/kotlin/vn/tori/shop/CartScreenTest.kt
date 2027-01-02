package vn.tori.shop

import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.test.assertCountEquals
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsFocused
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.assertLeftPositionInRootIsEqualTo
import androidx.compose.ui.test.getUnclippedBoundsInRoot
import androidx.compose.ui.test.onAllNodesWithContentDescription
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import vn.tori.shop.data.api.CartService
import vn.tori.shop.data.api.LineStock
import vn.tori.shop.data.api.Service
import vn.tori.shop.feature.cart.CartNotice
import vn.tori.shop.feature.cart.CartScreen
import vn.tori.shop.feature.cart.CartState
import vn.tori.shop.ui.common.Tab
import vn.tori.shop.ui.common.Tabs
import vn.tori.shop.ui.common.formatVnd
import vn.tori.shop.ui.theme.ToriTheme

@RunWith(RobolectricTestRunner::class)
@Config(qualifiers = PHONE)
class CartScreenTest {
    @get:Rule
    val rule = screenRule()

    private val done = mutableListOf<String>()

    private fun show(state: CartState) = rule.setContent {
        ToriTheme {
            CartScreen(
                state,
                onRefresh = { done += "refresh" },
                onQuantity = { sku, quantity -> done += "$sku $quantity" },
                onRemoveService = { done += "service $it" },
                onOpen = { done += "open ${it.productSlug}" },
                onShop = { done += "shop" },
                onSignIn = { done += "sign in" },
                onCheckout = { done += "checkout" },
                onAssistant = { done += "assistant" },
            )
        }
    }

    @Test
    fun `quantities change by named buttons, and the sum leads to checkout`() {
        show(CartState(cart))
        rule.onNodeWithText("Size S, Green").assertIsDisplayed()
        rule.onNodeWithText("Continue to checkout").assertIsDisplayed()
        rule.onNodeWithContentDescription("Decrease quantity: Sample City 3").assertIsNotEnabled()
        rule.onNodeWithContentDescription("Increase quantity: Sample City 3").performClick()
        rule.onNodeWithContentDescription("Remove: Sample Bottle").performScrollTo().performClick()
        // 490 for the bike and two bottles of 8.
        rule.onNodeWithText("$506.00").assertIsDisplayed()
        rule.onNodeWithText("Continue to checkout").performClick()
        assertEquals(listOf("SC3-Green-S 2", "BOTTLE 0", "checkout"), done)
    }

    @Test
    fun `assistant sits in the app bar and opens from there`() {
        show(CartState(cart))
        val title = rule.onNodeWithText("Cart").getUnclippedBoundsInRoot()
        val help = rule.onNodeWithContentDescription(RuntimeEnvironment.getApplication().getString(R.string.assistant_open))
        val bounds = help.getUnclippedBoundsInRoot()
        check(bounds.right > title.right && bounds.top < title.bottom && bounds.bottom > title.top)
        help.performClick()
        assertEquals(listOf("assistant"), done)
    }

    // Only the native mode knows how wide words are; a narrow button centres them.
    @Test
    @GraphicsMode(GraphicsMode.Mode.NATIVE)
    fun `the name of a product lines up with the text below it`() {
        show(CartState(cart))
        val below = rule.onNodeWithText("Size S, Green").getUnclippedBoundsInRoot().left
        rule.onNodeWithText("Sample City 3", useUnmergedTree = true).assertLeftPositionInRootIsEqualTo(below)
    }

    @Test
    fun `a product without a photo says so once the photos are known`() {
        val state = mutableStateOf(CartState(cart))
        rule.setContent { ToriTheme { CartScreen(state.value, {}, { _, _ -> }, {}, {}, {}, {}, {}) } }
        rule.onNodeWithContentDescription("No photo yet").assertDoesNotExist()
        state.value = CartState(cart, cards = cartCards)
        rule.onAllNodesWithContentDescription("No photo yet").assertCountEquals(2)
    }

    @Test
    fun `what cannot be bought stops the checkout and says why`() {
        val short = cart.copy(lines = listOf(cart.lines[0].copy(stock = listOf(LineStock(0))), cart.lines[1].copy(stock = listOf(LineStock(1)))))
        show(CartState(short))
        rule.onNodeWithText("Sample City 3 is sold out.").assertIsFocused().assertIsDisplayed()
        rule.onNodeWithText("Only 1 of Sample Bottle left; your cart has 2.").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Reduce the quantity or remove the item to check out.").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Continue to checkout").assertDoesNotExist()
    }

    @Test
    fun `one missing price prevents a partial subtotal or deposit quote`() {
        val unpriced = cart.copy(
            lines = listOf(cart.lines[0], cart.lines[1].copy(unitVnd = null)),
            cardLimitVnd = 1,
        )
        show(CartState(unpriced))
        rule.onNodeWithText("Sample Bottle has no verified price.").assertIsFocused()
        rule.onNodeWithText("$16.00").assertDoesNotExist()
        rule.onNodeWithText("Goods subtotal").assertDoesNotExist()
        rule.onNodeWithText("deposit", substring = true).assertDoesNotExist()
        rule.onNodeWithContentDescription("Increase quantity: Sample Bottle").assertIsNotEnabled()
        rule.onNodeWithText("Continue to checkout").assertDoesNotExist()
    }

    @Test
    @Config(qualifiers = "en-rUS-w1440dp-h900dp-land-night-mdpi")
    fun `a missing dollar estimate uses the verified dong subtotal beside the items`() {
        val dong = cart.copy(lines = listOf(cart.lines[0], cart.lines[1].copy(unitUsdMinor = null)))
        show(CartState(dong))
        rule.onNodeWithText(formatVnd(13_300_000, vi = false)).assertIsDisplayed()
        val items = rule.onNodeWithText("Items").getUnclippedBoundsInRoot()
        val subtotal = rule.onNodeWithText("Goods subtotal").getUnclippedBoundsInRoot()
        check(subtotal.left > items.right)
        rule.onNodeWithText("Continue to checkout").performClick()
        assertEquals(listOf("checkout"), done)
    }

    @Test
    fun `nothing can be pressed twice while a change is under way`() {
        show(CartState(cart, busy = true))
        rule.onNodeWithContentDescription("Increase quantity: Sample City 3").assertIsNotEnabled()
        rule.onNodeWithText("Checking cart…").assertIsDisplayed()
        rule.onNodeWithText("Continue to checkout").assertIsNotEnabled()
    }

    @Test
    fun `an empty cart leads to the bikes`() {
        show(CartState(cart.copy(lines = emptyList())))
        rule.onNodeWithText("Your cart is empty.").assertIsDisplayed()
        rule.onNodeWithText("Browse bikes").performClick()
        assertEquals(listOf("shop"), done)
    }

    @Test
    fun `without a connection the cart is asked for again`() {
        show(CartState(notice = CartNotice.OFFLINE))
        rule.onNodeWithText("Couldn’t verify your cart.").assertIsDisplayed()
        rule.onNodeWithText("No connection. Check your network and try again.").assertIsDisplayed()
        rule.onNodeWithText("Your cart is empty.").assertDoesNotExist()
        rule.onNodeWithText("Continue to checkout").assertDoesNotExist()
        rule.onNodeWithText("Reload cart").performClick()
        assertEquals(listOf("refresh"), done)
    }

    @Test
    fun `an ended session leads to the sign-in`() {
        show(CartState(notice = CartNotice.SIGN_IN))
        rule.onNodeWithText("Couldn’t verify your cart.").assertDoesNotExist()
        rule.onNodeWithText("Reload cart").assertDoesNotExist()
        rule.onNodeWithText("Continue to checkout").assertDoesNotExist()
        rule.onNodeWithText("Sign in").performClick()
        assertEquals(listOf("sign in"), done)
    }

    @Test
    @Config(qualifiers = "+vi")
    fun `twice as large text still reaches every button`() {
        RuntimeEnvironment.setFontScale(2f)
        show(CartState(cart))
        rule.onNodeWithContentDescription("Tăng số lượng: Bình nước").performScrollTo().performClick()
        rule.onNodeWithText("Tiếp tục thanh toán").performScrollTo().assertIsDisplayed().performClick()
        assertEquals(listOf("BOTTLE 3", "checkout"), done)
    }

    @Test
    fun `the cart tab has a count and the other tabs remain reachable`() {
        val chosen = mutableListOf<Tab>()
        rule.setContent { ToriTheme { Tabs(Tab.BIKES, inCart = 3) { chosen += it } } }
        listOf("Gear", "Cart (3)", "Account").forEach { rule.onNodeWithText(it).performClick() }
        assertEquals(listOf(Tab.GEAR, Tab.CART, Tab.ACCOUNT), chosen)
    }

    @Test
    @GraphicsMode(GraphicsMode.Mode.NATIVE)
    fun `the button below a workshop service lines up with its name`() {
        show(CartState(cart.copy(lines = emptyList(), services = listOf(CartService("v1", "quick-check", "2026-12-28T03:00:00Z", 1)))))
        val above = rule.onNodeWithText("Mon 28/12, 10:00").getUnclippedBoundsInRoot().left
        rule.onNodeWithText("Remove", useUnmergedTree = true).assertLeftPositionInRootIsEqualTo(above)
    }

    @Test
    fun `only a cart above the shop's limit names the deposit`() {
        val state = mutableStateOf(CartState(cart.copy(cardLimitVnd = 13_300_000)))
        rule.setContent { ToriTheme { CartScreen(state.value, {}, { _, _ -> }, {}, {}, {}, {}, {}) } }
        rule.onNodeWithText("deposit", substring = true).assertDoesNotExist()
        state.value = CartState(cart.copy(cardLimitVnd = 13_299_999))
        rule.onNodeWithText("Orders above ₫13,299,999: 10% deposit online in Vietnamese dong, store pickup only, goods held 7 days.")
            .assertIsDisplayed()
    }

    @Test
    fun `a workshop service is shown by its name`() {
        val service = CartService("v1", "quick-check", "2026-12-28T03:00:00Z", 1)
        show(CartState(cart.copy(services = listOf(service)), services = mapOf("quick-check" to Service("quick-check", "Kiểm tra nhanh", "Quick check"))))
        rule.onNodeWithText("Quick check").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("quick-check").assertDoesNotExist()
    }

    @Test
    fun `a workshop-only cart goes to checkout without a goods subtotal`() {
        val service = CartService("v1", "quick-check", "2026-12-28T03:00:00Z", 1)
        show(CartState(cart.copy(lines = emptyList(), services = listOf(service))))
        rule.onNodeWithText("Goods subtotal").assertDoesNotExist()
        rule.onNodeWithText("Continue to checkout").assertIsDisplayed().performClick()
        assertEquals(listOf("checkout"), done)
    }

    @Test
    fun `a previously empty cart is checked before offering to browse`() {
        show(CartState(cart.copy(lines = emptyList()), busy = true))
        rule.onNodeWithText("Checking cart…").assertIsDisplayed()
        rule.onNodeWithText("Your cart is empty.").assertDoesNotExist()
        rule.onNodeWithText("Browse bikes").assertDoesNotExist()
    }
}
