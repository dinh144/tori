package vn.tori.shop.data.api

import android.webkit.CookieManager
import okhttp3.Cookie
import okhttp3.CookieJar
import okhttp3.HttpUrl

/** Whether the shop's page inside the app ended the visit: [before] and [now] are the shop's cookies around it. */
fun signedOut(before: String?, now: String?): Boolean {
    fun value(cookies: String?, name: String) =
        cookies.orEmpty().split("; ").find { it.startsWith("$name=") }?.substringAfter('=')?.ifEmpty { null }
    val guest = value(before, "__Host-tori-guest")
    // The shop gives the next visitor another guest cookie at once. A changed sign-in alone can be a new password.
    return value(before, "__Host-tori") != null && value(now, "__Host-tori") == null ||
        guest != null && guest != value(now, "__Host-tori-guest")
}

/**
 * The cookies of the app's web pages. Sharing them lets the shop's checkout page show the cart and the sign-in
 * of the app, and Android keeps them when the app closes.
 */
class WebCookies : CookieJar {
    // Lazy: the first use loads the phone's web engine.
    private val store by lazy { CookieManager.getInstance() }

    override fun saveFromResponse(url: HttpUrl, cookies: List<Cookie>) {
        cookies.forEach { store.setCookie(url.toString(), it.toString()) }
        store.flush()
    }

    override fun loadForRequest(url: HttpUrl): List<Cookie> =
        store.getCookie(url.toString())?.split("; ").orEmpty().mapNotNull { Cookie.parse(url, it) }
}
