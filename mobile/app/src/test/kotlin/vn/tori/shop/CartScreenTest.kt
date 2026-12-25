package vn.tori.shop

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsNotEnabled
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
import vn.tori.shop.data.api.LineStock
import vn.tori.shop.feature.cart.CartNotice
import vn.tori.shop.feature.cart.CartScreen
import vn.tori.shop.feature.cart.CartState
import vn.tori.shop.ui.common.Tab
import vn.tori.shop.ui.common.Tabs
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
            )
        }
    }

    @Test
    fun `quantities change by named buttons, and the sum leads to checkout`() {
        show(CartState(cart))
        rule.onNodeWithText("Size S, Green").assertIsDisplayed()
        rule.onNodeWithContentDescription("Decrease quantity: Sample City 3").assertIsNotEnabled()
        rule.onNodeWithContentDescription("Increase quantity: Sample City 3").performClick()
        rule.onNodeWithContentDescription("Remove: Sample Bottle").performScrollTo().performClick()
        // 490 for the bike and two bottles of 8.
        rule.onNodeWithText("$506.00", substring = true).performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Continue to checkout").performScrollTo().performClick()
        assertEquals(listOf("SC3-Green-S 2", "BOTTLE 0", "checkout"), done)
    }

    @Test
    fun `what cannot be bought stops the checkout and says why`() {
        val short = cart.copy(lines = listOf(cart.lines[0].copy(stock = listOf(LineStock(0))), cart.lines[1].copy(stock = listOf(LineStock(1)))))
        show(CartState(short))
        rule.onNodeWithText(
            "Sample City 3 is sold out. Only 1 of Sample Bottle left; your cart has 2. Reduce the quantity or remove the item to check out.",
        ).performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Continue to checkout").assertDoesNotExist()
    }

    @Test
    fun `nothing can be pressed twice while a change is under way`() {
        show(CartState(cart, busy = true))
        rule.onNodeWithContentDescription("Increase quantity: Sample City 3").assertIsNotEnabled()
        rule.onNodeWithText("Continue to checkout").performScrollTo().assertIsNotEnabled()
    }

    @Test
    fun `an empty cart leads to the bikes`() {
        show(CartState(cart.copy(lines = emptyList())))
        rule.onNodeWithText("Your cart is empty.").assertIsDisplayed()
        rule.onNodeWithText("Shop bikes").performClick()
        assertEquals(listOf("shop"), done)
    }

    @Test
    fun `without a connection the cart is asked for again`() {
        show(CartState(notice = CartNotice.OFFLINE))
        rule.onNodeWithText("No connection. Check your network and try again.").assertIsDisplayed()
        rule.onNodeWithText("Refresh cart").performClick()
        assertEquals(listOf("refresh"), done)
    }

    @Test
    fun `an ended session leads to the sign-in`() {
        show(CartState(notice = CartNotice.SIGN_IN))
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
    fun `the bar names four pages and counts the cart`() {
        val chosen = mutableListOf<Tab>()
        rule.setContent { ToriTheme { Tabs(Tab.BIKES, inCart = 3) { chosen += it } } }
        listOf("Gear", "Cart (3)", "Account").forEach { rule.onNodeWithText(it).performClick() }
        assertEquals(listOf(Tab.GEAR, Tab.CART, Tab.ACCOUNT), chosen)
    }
}
