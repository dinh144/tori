package vn.tori.shop

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import com.github.takahirom.roborazzi.ExperimentalRoborazziApi
import com.github.takahirom.roborazzi.captureScreenRoboImage
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import vn.tori.shop.data.api.AccountOrder
import vn.tori.shop.data.api.AssistantCard
import vn.tori.shop.data.api.AssistantProposal
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.Profile
import vn.tori.shop.data.visitOf
import vn.tori.shop.feature.account.AccountScreen
import vn.tori.shop.feature.account.AccountState
import vn.tori.shop.feature.account.OrderScreen
import vn.tori.shop.feature.assistant.AssistantScreen
import vn.tori.shop.feature.assistant.AssistantState
import vn.tori.shop.feature.assistant.ChatTurn
import vn.tori.shop.feature.assistant.TurnState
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
import vn.tori.shop.feature.web.WebScreen
import vn.tori.shop.feature.workshop.WorkshopScreen
import vn.tori.shop.feature.workshop.WorkshopState
import vn.tori.shop.ui.common.Tab
import vn.tori.shop.ui.common.TabRail
import vn.tori.shop.ui.common.Tabs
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

    @Test
    @Config(qualifiers = "+vi")
    fun checkoutLoadingVietnamese() = capture {
        WebScreen("https://shop.example", "/checkout", "vi", stringResource(R.string.checkout_title), {})
    }

    @Test
    @Config(qualifiers = "vi-w1440dp-h900dp-land-night-mdpi")
    fun checkoutLoadingWideVietnameseDark() = capture {
        WebScreen("https://shop.example", "/checkout?payment=fixture", "vi", stringResource(R.string.checkout_title), {})
    }

    @Composable
    private fun Catalogue(state: CatalogueState) =
        CatalogueScreen(state, {}, {}, {}, {}, onOpen3dSample = null, onAssistant = {})

    @Composable
    private fun PhoneCatalogue(state: CatalogueState) {
        Column {
            Box(Modifier.weight(1f)) { Catalogue(state) }
            Tabs(if (state.gear) Tab.GEAR else Tab.BIKES, 0) {}
        }
    }

    @Test
    fun catalogueEnglish() = capture { PhoneCatalogue(catalogue()) }

    @Test
    @Config(qualifiers = "+vi")
    fun catalogueVietnamese() = capture { PhoneCatalogue(catalogue(vi = true)) }

    @Test
    @Config(qualifiers = "vi-w1440dp-h900dp-land-night-mdpi")
    fun catalogueWideVietnameseDark() = capture {
        Row {
            TabRail(Tab.BIKES, 0) {}
            Box(Modifier.weight(1f)) { Catalogue(catalogue(vi = true)) }
        }
    }

    @Test
    @Config(qualifiers = "+vi")
    fun gearVietnamese() = capture { PhoneCatalogue(gearCatalogue(vi = true)) }

    @Test
    @Config(qualifiers = "vi-w1440dp-h900dp-land-night-mdpi")
    fun gearWideVietnameseDark() = capture {
        Row {
            TabRail(Tab.GEAR, 0) {}
            Box(Modifier.weight(1f)) { Catalogue(gearCatalogue(vi = true)) }
        }
    }

    @Test
    fun filterSheet() = capture {
        FilterSheet(filterCatalogue().copy(filters = Filters(inStock = true, sizes = listOf("M"))), {}, {}, {})
    }

    @Test
    @Config(qualifiers = "vi-w390dp-h844dp-mdpi")
    fun filterSheetVietnamese() = capture {
        FilterSheet(filterCatalogue(vi = true).copy(filters = Filters(sizes = listOf("High handlebar"))), {}, {}, {})
    }

    @Test
    @Config(qualifiers = "vi-w1440dp-h900dp-land-night-mdpi")
    fun filterPanelWideVietnameseDark() = capture {
        Row {
            TabRail(Tab.BIKES, 0) {}
            Box(Modifier.weight(1f)) {
                Catalogue(filterCatalogue(vi = true).copy(filters = Filters(sizes = listOf("52"))))
            }
        }
    }

    @Test
    fun bikeLight() = capture {
        BikeScreen(bikeState().copy(deliveryArea = null, delivery = null), {}, {}, { _, _ -> }, {}, {}, CartState(), {}, {}, {}, {})
    }

    @Test
    @Config(qualifiers = "+night")
    fun bikeDark() = capture {
        BikeScreen(bikeState().copy(deliveryArea = null, delivery = null), {}, {}, { _, _ -> }, {}, {}, CartState(), {}, {}, {}, {})
    }

    @Test
    @Config(qualifiers = "vi-w1440dp-h900dp-land-night-mdpi")
    fun bikeWideConfirmed() = capture {
        BikeScreen(
            bikeState().copy(deliveryArea = null, delivery = null),
            {}, {}, { _, _ -> }, {}, {},
            CartState(cart = cart, adding = bike.variants.first().sku),
            {}, {}, {}, {}, onAssistant = {},
        )
    }

    @Test
    @Config(qualifiers = "vi-w390dp-h844dp-mdpi")
    fun gearDetailVietnamese() = capture {
        BikeScreen(
            gearState(vi = true).copy(deliveryArea = null, delivery = null),
            {}, {}, { _, _ -> }, {}, {}, CartState(), {}, {}, {}, {}, onAssistant = {},
        )
    }

    @Test
    @Config(qualifiers = "vi-w1440dp-h900dp-land-night-mdpi")
    fun gearDetailWideVietnameseDark() = capture {
        BikeScreen(
            gearState(vi = true), {}, {}, { _, _ -> }, {}, {},
            CartState(cart = cart, adding = "BOTTLE"),
            {}, {}, {}, {}, onAssistant = {},
        )
    }

    @Test
    fun cartLight() = capture {
        CartScreen(CartState(cart, cards = cartCards), {}, { _, _ -> }, {}, {}, {}, {}, {}, onAssistant = {})
    }

    @Test
    @Config(qualifiers = "vi-w390dp-h844dp-mdpi")
    fun cartVietnamese() = capture {
        Column {
            Box(Modifier.weight(1f)) {
                CartScreen(CartState(cart, cards = cartCards), {}, { _, _ -> }, {}, {}, {}, {}, {}, onAssistant = {})
            }
            Tabs(Tab.CART, cart.count) {}
        }
    }

    @Test
    @Config(qualifiers = "vi-w1440dp-h900dp-land-night-mdpi")
    fun cartWideVietnameseDark() = capture {
        Row {
            TabRail(Tab.CART, cart.count) {}
            Box(Modifier.weight(1f)) {
                CartScreen(CartState(cart.copy(cardLimitVnd = 10_000_000), cards = cartCards), {}, { _, _ -> }, {}, {}, {}, {}, {}, onAssistant = {})
            }
        }
    }

    @Test
    @Config(qualifiers = "+vi")
    fun signInVietnamese() = capture { AccountScreen(AccountState(Load.Ready(null)), {}, { _, _ -> }, {}, {}, {}, emptyList(), {}) }

    @Test
    @Config(qualifiers = "vi-w1440dp-h900dp-land-night-mdpi")
    fun signInWideVietnameseDark() = capture {
        Row {
            TabRail(Tab.ACCOUNT, 0) {}
            Box(Modifier.weight(1f)) {
                AccountScreen(AccountState(Load.Ready(null)), {}, { _, _ -> }, {}, {}, {}, listOf(visitOf(booking)), {})
            }
        }
    }

    @Test
    @Config(qualifiers = "vi-w390dp-h844dp-mdpi")
    fun twoStepVietnamese() = capture {
        AccountScreen(AccountState(Load.Ready(null), twoStep = true), {}, { _, _ -> }, {}, {}, {}, emptyList(), {})
    }

    @Test
    @Config(qualifiers = "vi-w1440dp-h900dp-land-night-mdpi")
    fun twoStepExpiredWideVietnameseDark() = capture {
        AccountScreen(
            AccountState(Load.Ready(null), twoStep = true, expiredCode = true),
            {}, { _, _ -> }, {}, {}, {}, emptyList(), {},
        )
    }

    @Composable
    private fun AccountHistory() {
        val history = AccountState(
            Load.Ready(Profile("an@example.test", "customer")),
            Load.Ready(listOf(AccountOrder("o1", "kept", false, "VND", 500_000, "2026-12-24T18:30:00Z", "Bình nước"))),
        )
        AccountScreen(history, {}, { _, _ -> }, {}, {}, {}, listOf(visitOf(booking)), {})
    }

    @Test
    @Config(qualifiers = "vi-w390dp-h844dp-mdpi")
    fun accountHistoryVietnamese() = capture {
        Column {
            Box(Modifier.weight(1f)) { AccountHistory() }
            Tabs(Tab.ACCOUNT, 0) {}
        }
    }

    @Test
    @Config(qualifiers = "vi-w1440dp-h900dp-land-night-mdpi")
    fun accountHistoryWideVietnameseDark() = capture {
        Row {
            TabRail(Tab.ACCOUNT, 0) {}
            Box(Modifier.weight(1f)) { AccountHistory() }
        }
    }

    @Test
    @Config(qualifiers = "+night")
    fun orderDark() = capture { OrderScreen(orderOnItsWay, {}, {}, {}, {}, {}, {}, {}, {}) }

    @Test
    @Config(qualifiers = "+vi-w1280dp-h800dp-land")
    fun orderWideVietnamese() = capture { OrderScreen(orderOnItsWay, {}, {}, {}, {}, {}, {}, {}, {}) }

    @Test
    @Config(qualifiers = "+vi")
    fun requestLargeTextVietnamese() {
        RuntimeEnvironment.setFontScale(2f)
        capture { RequestScreen(request.copy(ask = Ask.FAULTY, unitId = "u1"), {}, {}, {}, {}, {}, {}, {}) }
    }

    @Test
    @Config(qualifiers = "+vi")
    fun testRideVietnamese() = capture { TestRideScreen(ride.copy(time = "2026-12-28T03:15:00Z"), {}, {}, {}, {}, {}, {}, {}, {}) }

    @Test
    @Config(qualifiers = "vi-w1440dp-h900dp-land-night-mdpi")
    fun testRideWideVietnameseDark() = capture {
        TestRideScreen(rideLong.copy(time = "2026-12-28T06:45:00Z"), {}, {}, {}, {}, {}, {}, {}, {})
    }

    @Composable
    private fun Assistant(turn: ChatTurn) {
        AssistantScreen(
            state = AssistantState(turns = listOf(turn)),
            viewingSlug = null,
            onBack = {},
            onSend = {},
            onDraft = {},
            onStop = {},
            onReset = {},
            onOpenProduct = { _, _ -> },
            onConfirmProposal = { _, _ -> },
            onDismissProposal = {},
            onOpenCart = {},
            onOpenStaff = {},
            onRate = { _, _ -> },
        )
    }

    @Test
    @Config(qualifiers = "vi-w390dp-h844dp-mdpi")
    fun assistantVietnameseHandoff() = capture {
        Assistant(ChatTurn(question = "Mua rồi đổi trả thế nào?", noticeCode = "no_model", state = TurnState.FAILED))
    }

    @Test
    @Config(qualifiers = "vi-w1440dp-h900dp-land-night-mdpi")
    fun assistantWideVietnameseProposal() = capture {
        Assistant(
            ChatTurn(
                question = "Thêm xe này vào giỏ giúp mình.",
                text = "Bạn có thể kiểm tra xe và xác nhận thêm vào giỏ.",
                sources = listOf("Danh mục xe đạp"),
                cards = listOf(AssistantCard(bike.slug, "bike", "gravel", bike.name)),
                proposal = AssistantProposal(
                    id = "sample-offer",
                    slug = bike.slug,
                    sku = bike.variants.first().sku,
                    name = bike.name,
                    unitVnd = 19_900_000,
                    quantity = 1,
                    expiresAt = "2027-01-03T00:00:00Z",
                ),
                turnId = "sample",
                state = TurnState.DONE,
            )
        )
    }

    @Composable
    private fun Workshop(state: WorkshopState) {
        WorkshopScreen(
            state = state,
            cart = CartState(),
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
        )
    }

    @Test
    @Config(qualifiers = "vi-w390dp-h844dp-mdpi")
    fun workshopVietnamese() = capture {
        Column {
            Box(Modifier.weight(1f)) { Workshop(workshopFixture()) }
            Tabs(Tab.WORKSHOP, 0) {}
        }
    }

    @Test
    @Config(qualifiers = "vi-w1440dp-h900dp-land-night-mdpi")
    fun workshopWideVietnameseDark() = capture {
        Row {
            TabRail(Tab.WORKSHOP, 0) {}
            Box(Modifier.weight(1f)) { Workshop(workshopFixture(paid = true)) }
        }
    }

    @Test
    @Config(qualifiers = "+night")
    fun requestDark() = capture { RequestScreen(request.copy(ask = Ask.FAULTY, unitId = "u1"), {}, {}, {}, {}, {}, {}, {}) }
}
