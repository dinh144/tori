package vn.tori.shop

import androidx.compose.runtime.Composable
import com.github.takahirom.roborazzi.ExperimentalRoborazziApi
import com.github.takahirom.roborazzi.captureScreenRoboImage
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import vn.tori.shop.data.api.Load
import vn.tori.shop.feature.account.AccountScreen
import vn.tori.shop.feature.account.AccountState
import vn.tori.shop.feature.account.OrderScreen
import vn.tori.shop.feature.assistant.AssistantScreen
import vn.tori.shop.feature.assistant.AssistantState
import vn.tori.shop.feature.assistant.Turn
import vn.tori.shop.feature.bike.BikeScreen
import vn.tori.shop.feature.cart.CartScreen
import vn.tori.shop.feature.cart.CartState
import vn.tori.shop.feature.catalogue.CatalogueScreen
import vn.tori.shop.feature.catalogue.CatalogueState
import vn.tori.shop.feature.catalogue.FilterSheet
import vn.tori.shop.feature.catalogue.Filters
import vn.tori.shop.feature.request.Ask
import vn.tori.shop.feature.request.RequestScreen
import vn.tori.shop.feature.visit.TestRideScreen
import vn.tori.shop.ui.theme.ToriTheme

/**
 * One picture per screen, compared with src/test/screenshots by `verifyRoborazziDebug`.
 * Plain `testDebugUnitTest` skips the pictures. AR and 3D draw natively, so they are left out.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(qualifiers = PHONE)
@OptIn(ExperimentalRoborazziApi::class)
class ScreenshotTest {
    @get:Rule
    val rule = screenRule()

    private fun capture(content: @Composable () -> Unit) {
        rule.setContent { ToriTheme(content) }
        rule.waitForIdle()
        // The whole window with its dialogs, so the filter sheet is in the picture.
        captureScreenRoboImage()
    }

    @Composable
    private fun Catalogue(state: CatalogueState) = CatalogueScreen(state, {}, {}, {}, {}, onAsk = {}, onSearchOther = {}, onOpen3dSample = null)

    @Test
    fun catalogueEnglish() = capture { Catalogue(catalogue()) }

    @Test
    @Config(qualifiers = "+vi")
    fun catalogueVietnamese() = capture { Catalogue(catalogue(vi = true)) }

    @Test
    fun filterSheet() = capture {
        val all = cards().map { it.copy(brand = "Sample", colours = listOf("black", "green")) }
        FilterSheet(catalogue().copy(filters = Filters(category = "city", inStock = true, colour = "green"), all = all), {}, {})
    }

    @Test
    fun bikeLight() = capture { BikeScreen(bikeState(), {}, {}, { _, _ -> }, {}, {}, CartState(), {}, {}, {}, {}) }

    @Test
    @Config(qualifiers = "+night")
    fun bikeDark() = capture { BikeScreen(bikeState(), {}, {}, { _, _ -> }, {}, {}, CartState(), {}, {}, {}, {}) }

    @Test
    fun cartLight() = capture { CartScreen(CartState(cart, cards = cartCards), {}, { _, _ -> }, {}, {}, {}, {}, {}) }

    @Test
    @Config(qualifiers = "+vi")
    fun signInVietnamese() = capture { AccountScreen(AccountState(Load.Ready(null)), {}, { _, _ -> }, {}, {}, {}, {}, emptyList(), {}) }

    @Test
    @Config(qualifiers = "+night")
    fun orderDark() = capture { OrderScreen(orderOnItsWay, {}, {}, {}, {}, {}, {}, {}, {}) }

    @Test
    @Config(qualifiers = "+vi")
    fun testRideVietnamese() = capture { TestRideScreen(ride.copy(time = "2026-12-28T03:15:00Z"), {}, {}, {}, {}, {}, {}, {}, {}) }

    @Test
    @Config(qualifiers = "+night")
    fun requestDark() = capture { RequestScreen(request.copy(ask = Ask.FAULTY, unitId = "u1"), {}, {}, {}, {}, {}, {}, {}) }

    @Test
    fun assistantLight() = capture { AssistantScreen(AssistantState(listOf(answered)), {}, {}, {}, { _, _ -> }, {}, {}, {}, {}) }

    @Test
    @Config(qualifiers = "+vi-night")
    fun assistantOffDark() = capture {
        AssistantScreen(AssistantState(listOf(Turn(1, "Đổi trả thế nào?", notice = "no_model", asking = false))), {}, {}, {}, { _, _ -> }, {}, {}, {}, {})
    }
}
