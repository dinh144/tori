package vn.tori.shop.feature.web

import android.annotation.SuppressLint
import android.app.Activity
import android.content.ActivityNotFoundException
import android.content.Intent
import android.graphics.Bitmap
import android.net.Uri
import android.webkit.RenderProcessGoneDetail
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Toast
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.ActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.viewinterop.AndroidView
import kotlinx.serialization.json.JsonPrimitive
import vn.tori.shop.R
import vn.tori.shop.data.api.LoadError
import vn.tori.shop.ui.common.BackButton
import vn.tori.shop.ui.common.ErrorWithRetry
import vn.tori.shop.ui.common.Loading
import vn.tori.shop.ui.common.PageTitle
import vn.tori.shop.ui.common.pageBar

/** What the app does with an address that a page wants to go to. */
enum class Way { STAY, NO_SOCIAL, NOWHERE }

/**
 * The bank's pages for a card payment can be on any site, so every secure address stays here.
 * Google refuses to sign anyone in inside an app, and its page would be a dead end.
 */
fun way(origin: String, address: String): Way = when {
    address.startsWith("$origin/api/auth/") -> Way.NO_SOCIAL
    address.startsWith("https://") || address == origin || address.startsWith("$origin/") -> Way.STAY
    else -> Way.NOWHERE
}

/**
 * A first page that sets the language the website keeps in the browser, then goes to [path].
 * It is loaded with the shop's own address, so it may write there.
 */
fun entryPage(path: String, locale: String): String {
    fun quoted(text: String) = JsonPrimitive(text).toString().replace("<", "\\u003c")
    return "<!doctype html><script>localStorage.setItem('tori-locale',${quoted(locale)});location.replace(${quoted(path)})</script>"
}

/** The part of [address] after the shop's own name, or null for any other site, such as a bank. */
fun shopPath(origin: String, address: String): String? = address.removePrefix(origin).takeIf { address.startsWith("$origin/") }

/** What the person chose in the phone's own file page: one file, or several. */
private fun chosenFiles(result: ActivityResult): Array<Uri>? {
    val data = result.data?.takeIf { result.resultCode == Activity.RESULT_OK } ?: return null
    val several = data.clipData?.let { clip -> List(clip.itemCount) { clip.getItemAt(it).uri } }
    return (several ?: listOfNotNull(data.data)).toTypedArray()
}

/** One page of the shop with the app's cart and sign-in, see WebCookies. The app never sees a card number. */
@OptIn(ExperimentalMaterial3Api::class)
@SuppressLint("SetJavaScriptEnabled") // The shop's page is a script; the app gives it no functions of its own.
@Composable
fun WebScreen(origin: String, path: String, locale: String, title: String, onBack: () -> Unit) {
    var page by remember { mutableStateOf<WebView?>(null) }
    // Where to begin again after Android closed the app, for example while the bank's own app was open.
    var at by rememberSaveable { mutableStateOf(path) }
    var stopped by remember { mutableStateOf(false) }
    var choosing by remember { mutableStateOf<ValueCallback<Array<Uri>>?>(null) }
    val chooser = rememberLauncherForActivityResult(ActivityResultContracts.StartActivityForResult()) {
        choosing?.onReceiveValue(chosenFiles(it))
        choosing = null
    }
    var failed by remember { mutableStateOf(false) }
    var loading by remember { mutableStateOf(true) }
    var canGoBack by remember { mutableStateOf(false) }
    BackHandler(canGoBack && !failed && !stopped) { page?.goBack() }
    Scaffold(
        topBar = { TopAppBar(title = { PageTitle(title) }, navigationIcon = { BackButton(onBack) }, colors = pageBar()) },
    ) { padding ->
        Box(Modifier.padding(padding).imePadding().fillMaxSize(), Alignment.Center) {
            if (!stopped) AndroidView(
                factory = { context ->
                    WebView(context).apply {
                        settings.javaScriptEnabled = true
                        settings.domStorageEnabled = true
                        settings.allowFileAccess = false
                        settings.allowContentAccess = false
                        webViewClient = object : WebViewClient() {
                            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                                if (!request.isForMainFrame) return false
                                val way = way(origin, request.url.toString())
                                if (way == Way.NO_SOCIAL) Toast.makeText(context, R.string.social_in_app, Toast.LENGTH_LONG).show()
                                return way != Way.STAY
                            }

                            override fun onPageStarted(view: WebView, url: String, favicon: Bitmap?) {
                                loading = true
                            }

                            override fun onPageFinished(view: WebView, url: String) {
                                loading = false
                            }

                            override fun doUpdateVisitedHistory(view: WebView, url: String, isReload: Boolean) {
                                canGoBack = view.canGoBack()
                                shopPath(origin, url)?.let { at = it }
                            }

                            override fun onReceivedError(view: WebView, request: WebResourceRequest, error: WebResourceError) {
                                if (request.isForMainFrame) failed = true
                            }

                            // Android stops the web engine when memory is short; without an answer it closes the app too.
                            override fun onRenderProcessGone(view: WebView, detail: RenderProcessGoneDetail): Boolean {
                                page = null
                                stopped = true
                                return true
                            }
                        }
                        webChromeClient = object : WebChromeClient() {
                            override fun onShowFileChooser(view: WebView, answer: ValueCallback<Array<Uri>>, asked: FileChooserParams): Boolean {
                                choosing?.onReceiveValue(null)
                                choosing = answer
                                val several = asked.mode == FileChooserParams.MODE_OPEN_MULTIPLE
                                try {
                                    chooser.launch(asked.createIntent().putExtra(Intent.EXTRA_ALLOW_MULTIPLE, several))
                                } catch (_: ActivityNotFoundException) {
                                    // Taking back the promise to answer: the page then goes on without a file.
                                    choosing = null
                                    return false
                                }
                                return true
                            }
                        }
                        loadDataWithBaseURL("$origin/", entryPage(at, locale), "text/html", "utf-8", null)
                        page = this
                    }
                },
                modifier = Modifier.fillMaxSize(),
                onRelease = { it.destroy() },
            )
            if (failed || stopped) {
                Surface(Modifier.fillMaxSize()) {
                    ErrorWithRetry(if (stopped) LoadError.SERVER else LoadError.OFFLINE, {
                        failed = false
                        stopped = false
                        page?.loadDataWithBaseURL("$origin/", entryPage(at, locale), "text/html", "utf-8", null)
                    })
                }
            } else if (loading) {
                Loading()
            }
        }
    }
}
