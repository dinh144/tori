package vn.tori.shop

import android.content.ComponentName
import android.content.pm.ActivityInfo
import android.net.Uri
import android.view.View
import android.view.ViewGroup
import android.webkit.RenderProcessGoneDetail
import android.webkit.WebChromeClient
import android.webkit.WebView
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.StateRestorationTester
import androidx.compose.ui.test.onNodeWithText
import org.junit.Assert.assertEquals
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

    private fun open() = restoration.setContent {
        window = LocalView.current.rootView
        ToriTheme { WebScreen(origin, "/checkout", "en", "Checkout", {}) }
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
    fun `a web page that Android stopped can be opened again and does not close the app`() {
        open()
        val gone = object : RenderProcessGoneDetail() {
            override fun didCrash() = false
            override fun rendererPriorityAtExit() = 0
        }
        assertTrue(rule.runOnIdle { shadowOf(page()).webViewClient.onRenderProcessGone(page(), gone) })
        rule.onNodeWithText("Try again").assertIsDisplayed()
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
}
