package vn.tori.shop.data.api

import android.webkit.CookieManager
import okhttp3.Cookie
import okhttp3.CookieJar
import okhttp3.HttpUrl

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
