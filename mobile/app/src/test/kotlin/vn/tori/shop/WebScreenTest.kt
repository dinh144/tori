package vn.tori.shop

import android.app.Activity
import android.content.ClipData
import android.content.ComponentName
import android.content.Intent
import android.content.pm.ActivityInfo
import android.net.Uri
import android.view.View
import android.view.ViewGroup
import android.webkit.RenderProcessGoneDetail
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import androidx.activity.compose.LocalActivity
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.StateRestorationTester
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import vn.tori.shop.feature.web.WebScreen
import vn.tori.shop.ui.theme.ToriTheme

@RunWith(RobolectricTestRunner::class)
@Config(qualifiers = PHONE)
class WebScreenTest {
    @get:Rule
    val rule = screenRule()

    private val origin = "https://shop.example"
    private val restoration by lazy { StateRestorationTester(rule) }
    private lateinit var window: View
    private lateinit var activity: Activity

    private fun open(onCart: () -> Unit = {}) = restoration.setContent {
        window = LocalView.current.rootView
        activity = LocalActivity.current!!
        ToriTheme { WebScreen(origin, "/checkout", "en", "Checkout", {}, onCart) }
    }

    private fun views(view: View): List<View> =
        listOf(view) + if (view is ViewGroup) (0 until view.childCount).flatMap { views(view.getChildAt(it)) } else emptyList()

    private fun page(): WebView = rule.runOnIdle { views(window).filterIsInstance<WebView>().single() }

    @Test
    fun `turning the phone does not build the page anew in the middle of a payment`() {
        val app = RuntimeEnvironment.getApplication()
        val kept = app.packageManager.getActivityInfo(ComponentName(app, MainActivity::class.java), 0).configChanges
        val turned = ActivityInfo.CONFIG_ORIENTATION or ActivityInfo.CONFIG_SCREEN_SIZE or
            ActivityInfo.CONFIG_SMALLEST_SCREEN_SIZE or ActivityInfo.CONFIG_SCREEN_LAYOUT
        assertEquals(turned, kept and turned)
    }

    @Test
    fun `after Android closed the app the page opens where it was, but never at a bank`() {
        open()
        val client = shadowOf(page()).webViewClient
        rule.runOnIdle {
            client.doUpdateVisitedHistory(page(), "$origin/checkout?payment=o1", false)
            client.doUpdateVisitedHistory(page(), "https://bank.example/3ds?token=t", false)
        }
        restoration.emulateSavedInstanceStateRestore()
        val first = shadowOf(page()).lastLoadDataWithBaseURL.data
        assertTrue(first, "location.replace(\"/checkout?payment=o1\")" in first)
    }

    @Test
    fun `a page outside the shop is named by its site, and the shop's own by its title`() {
        open()
        val client = shadowOf(page()).webViewClient
        rule.onNodeWithText("Checkout").assertIsDisplayed()
        rule.runOnIdle { client.doUpdateVisitedHistory(page(), "https://bank.example/3ds?token=t", false) }
        rule.onNodeWithText("bank.example").assertIsDisplayed()
        rule.onNodeWithText("Checkout").assertDoesNotExist()
        rule.runOnIdle { client.doUpdateVisitedHistory(page(), "$origin/checkout?payment=o1", false) }
        rule.onNodeWithText("Checkout").assertIsDisplayed()
    }

    @Test
    fun `a map opened from an order goes to the phone's browser, and the bank's page does not`() {
        open()
        val view = page()
        fun leaves(from: String, address: String) = rule.runOnIdle {
            view.loadUrl(from)
            val asked = object : WebResourceRequest {
                override fun getUrl() = Uri.parse(address)
                override fun isForMainFrame() = true
                override fun isRedirect() = false
                override fun hasGesture() = true
                override fun getMethod() = "GET"
                override fun getRequestHeaders() = emptyMap<String, String>()
            }
            shadowOf(view).webViewClient.shouldOverrideUrlLoading(view, asked)
        }
        assertEquals(false, leaves("$origin/checkout?payment=o1", "https://bank.example/3ds"))
        assertNull(shadowOf(activity).nextStartedActivity)
        assertEquals(true, leaves("$origin/orders/o1", "https://maps.example/dir"))
        assertEquals("https://maps.example/dir", shadowOf(activity).nextStartedActivity.dataString)
    }

    @Test
    fun `only a cart tap in the shop checkout returns to the native cart`() {
        var cartOpens = 0
        open { cartOpens++ }
        val view = page()
        fun opensCart(from: String, gesture: Boolean) = rule.runOnIdle {
            view.loadUrl(from)
            val request = object : WebResourceRequest {
                override fun getUrl() = Uri.parse("$origin/cart")
                override fun isForMainFrame() = true
                override fun isRedirect() = false
                override fun hasGesture() = gesture
                override fun getMethod() = "GET"
                override fun getRequestHeaders() = emptyMap<String, String>()
            }
            shadowOf(view).webViewClient.shouldOverrideUrlLoading(view, request)
        }
        assertEquals(false, opensCart("https://bank.example/3ds", true))
        assertEquals(false, opensCart("$origin/checkout", false))
        assertEquals(true, opensCart("$origin/checkout", true))
        assertEquals(1, cartOpens)
    }

    @Test
    fun `a web page that Android stopped can be opened again and does not close the app`() {
        open()
        val gone = object : RenderProcessGoneDetail() {
            override fun didCrash() = false
            override fun rendererPriorityAtExit() = 0
        }
        assertTrue(rule.runOnIdle { shadowOf(page()).webViewClient.onRenderProcessGone(page(), gone) })
        rule.onNodeWithText("Couldn’t load checkout").assertIsDisplayed()
        rule.onNodeWithText("Try again").assertIsDisplayed()
    }

    @Test
    fun `checkout shows its own loading and failure and retries the order address`() {
        open()
        rule.onNodeWithText("Loading order…").assertIsDisplayed()
        val view = page()
        val address = "$origin/checkout?payment=o1"
        val client = shadowOf(view).webViewClient
        fun request(main: Boolean) = object : WebResourceRequest {
            override fun getUrl() = Uri.parse(address)
            override fun isForMainFrame() = main
            override fun isRedirect() = false
            override fun hasGesture() = false
            override fun getMethod() = "GET"
            override fun getRequestHeaders() = emptyMap<String, String>()
        }
        val failed = WebResourceResponse("text/html", "utf-8", 503, "Unavailable", emptyMap(), null)
        rule.runOnIdle {
            client.doUpdateVisitedHistory(view, address, false)
            client.onReceivedHttpError(view, request(false), failed)
        }
        rule.onNodeWithText("Couldn’t load checkout").assertDoesNotExist()
        rule.runOnIdle { client.onReceivedHttpError(view, request(true), failed) }
        rule.onNodeWithText("Couldn’t load checkout").assertIsDisplayed()
        rule.onNodeWithText("Try again").performClick()
        assertTrue("location.replace(\"/checkout?payment=o1\")" in shadowOf(view).lastLoadDataWithBaseURL.data)
    }

    @Test
    fun `a page can ask for a photo`() {
        open()
        val asked = object : WebChromeClient.FileChooserParams() {
            override fun getMode() = MODE_OPEN_MULTIPLE
            override fun getAcceptTypes() = arrayOf("image/jpeg", "image/png")
            override fun isCaptureEnabled() = false
            override fun getTitle() = null
            override fun getFilenameHint() = null
            override fun createIntent() = android.content.Intent(android.content.Intent.ACTION_GET_CONTENT).setType("image/*")
        }
        assertTrue(rule.runOnIdle { shadowOf(page()).webChromeClient?.onShowFileChooser(page(), { _: Array<Uri>? -> }, asked) == true })
    }

    @Test
    fun `a file page cannot hand the shop's page a file of the app itself`() {
        open()
        var given: Array<Uri>? = null
        val asked = object : WebChromeClient.FileChooserParams() {
            override fun getMode() = MODE_OPEN_MULTIPLE
            override fun getAcceptTypes() = arrayOf("image/jpeg")
            override fun isCaptureEnabled() = false
            override fun getTitle() = null
            override fun getFilenameHint() = null
            override fun createIntent() = Intent(Intent.ACTION_GET_CONTENT).setType("image/*")
        }
        rule.runOnIdle { shadowOf(page()).webChromeClient!!.onShowFileChooser(page(), { answer: Array<Uri>? -> given = answer }, asked) }
        val photo = Uri.parse("content://media/photo/1")
        val chosen = ClipData.newRawUri("", Uri.parse("file:///data/data/vn.tori.shop/app_webview/Default/Cookies")).apply { addItem(ClipData.Item(photo)) }
        rule.runOnIdle {
            val shadow = shadowOf(activity)
            shadow.receiveResult(shadow.nextStartedActivityForResult.intent, Activity.RESULT_OK, Intent().apply { clipData = chosen })
        }
        assertEquals(listOf(photo), given?.toList())
    }

    @Test
    fun `the dark theme of the evening does not build the page anew either`() {
        val app = RuntimeEnvironment.getApplication()
        val kept = app.packageManager.getActivityInfo(ComponentName(app, MainActivity::class.java), 0).configChanges
        assertEquals(ActivityInfo.CONFIG_UI_MODE, kept and ActivityInfo.CONFIG_UI_MODE)
    }
}
