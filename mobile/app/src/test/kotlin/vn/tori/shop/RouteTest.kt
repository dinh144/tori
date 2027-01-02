package vn.tori.shop

import android.net.Uri
import androidx.activity.compose.LocalActivityResultRegistryOwner
import androidx.activity.result.ActivityResultRegistry
import androidx.activity.result.ActivityResultRegistryOwner
import androidx.activity.result.contract.ActivityResultContract
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextInput
import androidx.core.app.ActivityOptionsCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleOwner
import androidx.lifecycle.LifecycleRegistry
import androidx.lifecycle.compose.LocalLifecycleOwner
import mockwebserver3.MockResponse
import org.junit.Assert.assertEquals
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import vn.tori.shop.data.api.ToriApi
import vn.tori.shop.data.api.toriApi
import vn.tori.shop.ui.theme.ToriTheme

/** The pages with private content check the session each time the app comes back, before they show anything. */
@RunWith(RobolectricTestRunner::class)
@Config(qualifiers = PHONE)
class RouteTest {
    @get:Rule(order = 0)
    val shop = FakeShop()

    @get:Rule(order = 1)
    val rule = screenRule()

    private val owner = object : LifecycleOwner {
        override val lifecycle = LifecycleRegistry(this)
    }
    private val broken: () -> MockResponse = { shop.reply("oops", 503) }
    private val customer: () -> MockResponse = { shop.reply("""{"email":"an@example.test","role":"customer"}""") }

    @Before
    fun serve() {
        val app = RuntimeEnvironment.getApplication() as App
        val api: Lazy<ToriApi> = lazyOf(toriApi(shop.origin, session = app.visits.session))
        App::class.java.getDeclaredField("api\$delegate").apply { isAccessible = true }.set(app, api)
        shop.answers["GET /api/me"] = customer
        shop.answers["GET /api/me/orders"] = { shop.reply("[]") }
        shop.answers["GET /api/orders/o1"] = {
            shop.reply(orderJson(""""aftercare":{"return_units":[{"unit_id":"u1","cutoff_at":"2099-01-01T00:00:00Z","change_of_mind":true}]}"""))
        }
        shop.answers["GET /api/orders/o1/warranty"] = { shop.reply("[]") }
    }

    private fun show(route: @Composable () -> Unit) {
        rule.runOnUiThread { owner.lifecycle.currentState = Lifecycle.State.RESUMED }
        rule.setContent { ToriTheme { CompositionLocalProvider(LocalLifecycleOwner provides owner) { route() } } }
    }

    private fun move(state: Lifecycle.State) {
        rule.runOnUiThread { owner.lifecycle.currentState = state }
        rule.waitForIdle()
    }

    private fun appears(text: String) = rule.waitUntil(5_000) { rule.onAllNodes(hasText(text)).fetchSemanticsNodes().isNotEmpty() }
    private fun calls(path: String) = shop.asked.count { it == "GET $path" }

    /** [shown] goes when the check fails after a return, and comes back with the next one that works. */
    private fun hiddenUntilChecked(shown: String) {
        appears(shown)
        move(Lifecycle.State.CREATED)
        shop.answers["GET /api/me"] = broken
        move(Lifecycle.State.RESUMED)
        appears("Try again")
        rule.onNodeWithText(shown).assertDoesNotExist()
        shop.answers["GET /api/me"] = customer
    }

    @Test
    fun `an order is hidden until the session is checked, then asked for again`() {
        show { OrderRoute("o1", {}, { _, _ -> }, {}, {}, {}) }
        hiddenUntilChecked("Confirmed")
        val before = calls("/api/orders/o1")
        rule.onNodeWithText("Try again").performClick()
        appears("Confirmed")
        rule.waitUntil(5_000) { calls("/api/orders/o1") == before + 1 }
    }

    @Test
    fun `a visit is hidden until the session is checked`() {
        shop.answers["GET /api/bookings/v1"] = {
            shop.reply("""{"id":"v1","service_code":"test-ride","name_en":"Test ride","name_vi":"Thử xe","store_name_en":"Hanoi","store_name_vi":"Hà Nội",
                "starts_at":"2099-01-02T03:00:00Z","state":"booked","visit":{"name_en":"City","name_vi":"Xe phố"}}""")
        }
        show { VisitRoute("v1", {}, {}) }
        hiddenUntilChecked("Hanoi")
        rule.onNodeWithText("Try again").performClick()
        appears("Hanoi")
    }

    @Test
    fun `the cart is hidden until the session is checked, then asked for again`() {
        shop.answers["GET /api/cart"] = {
            shop.reply("""{"checkout_id":"c1","revision":1,"server_time":"2026-12-25T00:00:00Z","lines":[]}""")
        }
        val app = RuntimeEnvironment.getApplication() as App
        show { CartRoute(app.cart, { _, _ -> }, {}, {}) }
        val empty = "Your cart is empty."
        appears(empty)
        move(Lifecycle.State.CREATED)
        shop.answers["GET /api/me"] = broken
        val before = calls("/api/cart")
        move(Lifecycle.State.RESUMED)
        appears("Refresh cart")
        rule.onNodeWithText(empty).assertDoesNotExist()
        assertEquals(before, calls("/api/cart"))
        shop.answers["GET /api/me"] = customer
        rule.onNodeWithText("Refresh cart").performClick()
        appears(empty)
        rule.waitUntil(5_000) { calls("/api/cart") == before + 1 }
    }

    @Test
    fun `a request keeps its words and takes the photos that arrive before the check`() {
        var request = 0
        val registry = object : ActivityResultRegistry() {
            override fun <I, O> onLaunch(code: Int, contract: ActivityResultContract<I, O>, input: I, options: ActivityOptionsCompat?) {
                request = code
            }
        }
        val results = object : ActivityResultRegistryOwner {
            override val activityResultRegistry = registry
        }
        show { CompositionLocalProvider(LocalActivityResultRegistryOwner provides results) { RequestRoute("o1", {}) } }
        appears("Return: faulty")
        rule.onNodeWithText("Return: faulty").performClick()
        rule.onNodeWithText("Describe the fault").performScrollTo().performTextInput("Cracked")
        rule.onNodeWithText("Choose photos of the fault").performScrollTo().performClick()
        move(Lifecycle.State.CREATED)
        shop.answers["GET /api/me"] = broken
        move(Lifecycle.State.RESUMED)
        appears("Try again")
        rule.onNodeWithText("Cracked").assertDoesNotExist()
        rule.runOnUiThread { registry.dispatchResult(request, listOf(Uri.parse("content://photo/1"))) }
        shop.answers["GET /api/me"] = customer
        rule.onNodeWithText("Try again").performClick()
        appears("Cracked")
        rule.onNodeWithContentDescription("Photo 1 of 1").performScrollTo().assertIsDisplayed()
    }
}
