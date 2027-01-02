package vn.tori.shop.data.api

import android.webkit.CookieManager
import okhttp3.Cookie
import okhttp3.CookieJar
import okhttp3.HttpUrl
import okhttp3.Request
import okhttp3.Response
import java.io.IOException

private const val SHOP_COOKIE_PREFIX = "__Host-tori"

internal class ShopCookieRejected : IOException("Could not keep the shop's cookie")

/** Check after OkHttp has handed the reply's cookies to the same store as checkout. */
internal fun CookieJar.rejectedShopCookie(response: Response): Boolean {
    if (this === CookieJar.NO_COOKIES || !response.isSuccessful) return false
    val url = response.request.url
    val expected = Cookie.parseAll(url, response.headers).filter {
        it.name.startsWith(SHOP_COOKIE_PREFIX) && it.value.isNotEmpty() && it.expiresAt > System.currentTimeMillis()
    }
    if (expected.isEmpty()) return false
    val kept = loadForRequest(url)
    return expected.any { cookie -> kept.none { it.name == cookie.name && it.value == cookie.value } }
}

/**
 * Forgets the sign-in that the shop refused as ended in [sent]; sent again, it would block the visitor's cart, chat and bookings.
 * The guest and order cookies beside it are from before that sign-in. A sign-in that is newer than [sent] stays.
 */
internal fun CookieJar.dropEndedSession(sent: Request) {
    val ended = cookieValue(sent.header("Cookie"), SHOP_COOKIE_PREFIX) ?: return
    if (loadForRequest(sent.url).none { it.name == SHOP_COOKIE_PREFIX && it.value == ended }) return
    val gone = listOf(SHOP_COOKIE_PREFIX, "$SHOP_COOKIE_PREFIX-guest", "$SHOP_COOKIE_PREFIX-order")
    saveFromResponse(sent.url, gone.mapNotNull { Cookie.parse(sent.url, "$it=; Max-Age=0; Path=/; Secure; HttpOnly; SameSite=Lax") })
}

private fun cookieValue(cookies: String?, name: String) =
    cookies.orEmpty().split("; ").find { it.startsWith("$name=") }?.substringAfter('=')?.ifEmpty { null }

/** Whether the shop's page inside the app ended the visit: [before] and [now] are the shop's cookies around it. */
fun signedOut(before: String?, now: String?): Boolean {
    val guest = cookieValue(before, "__Host-tori-guest")
    // The shop gives the next visitor another guest cookie at once. A changed sign-in alone can be a new password.
    return cookieValue(before, "__Host-tori") != null && cookieValue(now, "__Host-tori") == null ||
        guest != null && guest != cookieValue(now, "__Host-tori-guest")
}

/** Whether a guest signed in on the shop's page inside the app, keeping any guest cookie. */
fun signedIn(before: String?, now: String?): Boolean =
    cookieValue(before, "__Host-tori") == null && cookieValue(now, "__Host-tori") != null

internal fun replacedSignIn(before: String?, now: String?): Boolean {
    val previous = cookieValue(before, "__Host-tori") ?: return false
    val current = cookieValue(now, "__Host-tori") ?: return false
    return current != previous
}

/**
 * The cookies of the app's web pages. Sharing them lets the shop's checkout page show the cart and the sign-in
 * of the app, and Android keeps them when the app closes.
 */
class WebCookies : CookieJar {
    // Lazy: the first use loads the phone's web engine.
    private val store by lazy { CookieManager.getInstance() }

    override fun saveFromResponse(url: HttpUrl, cookies: List<Cookie>) {
        cookies.filter { url.isHttps || !it.name.startsWith(SHOP_COOKIE_PREFIX) }
            .forEach { store.setCookie(url.toString(), it.toString()) }
        store.flush()
    }

    override fun loadForRequest(url: HttpUrl): List<Cookie> =
        store.getCookie(url.toString())?.split("; ").orEmpty().mapNotNull { Cookie.parse(url, it) }
            .filter { url.isHttps || !it.name.startsWith(SHOP_COOKIE_PREFIX) }
}
