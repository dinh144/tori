package vn.tori.shop

import android.webkit.CookieManager
import okhttp3.Cookie
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.Request
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import vn.tori.shop.data.api.WebCookies
import vn.tori.shop.data.api.dropEndedSession
import vn.tori.shop.data.api.signedIn
import vn.tori.shop.data.api.signedOut
import vn.tori.shop.feature.web.Way
import vn.tori.shop.feature.web.entryPage
import vn.tori.shop.feature.web.shopPath
import vn.tori.shop.feature.web.way

@RunWith(RobolectricTestRunner::class)
class WebTest {
    private val origin = "https://shop.example"

    @Test
    fun `the shop and a bank stay in the page, a social sign-in and other apps do not open`() {
        assertEquals(Way.STAY, way(origin, "$origin/checkout", "$origin/checkout"))
        assertEquals(Way.STAY, way(origin, "$origin/checkout", "https://bank.example/3ds"))
        assertEquals(Way.STAY, way(origin, "https://bank.example/3ds", "https://bank.example/2"))
        assertEquals(Way.STAY, way(origin, "https://bank.example/3ds", "$origin/checkout?payment=o1"))
        assertEquals(Way.NO_SOCIAL, way(origin, "$origin/checkout", "$origin/api/auth/google/start"))
        assertEquals(Way.NOWHERE, way(origin, "$origin/checkout", "http://bank.example/"))
        assertEquals(Way.NOWHERE, way(origin, "$origin/checkout", "intent://scan/#Intent;end"))
        // The shop on this computer has no https; another port or a longer name is not the shop.
        assertEquals(Way.STAY, way("http://localhost:5173", "http://localhost:5173/checkout", "http://localhost:5173/checkout"))
        assertEquals(Way.NOWHERE, way("http://localhost:5173", "http://localhost:5173/checkout", "http://localhost:51730/"))
    }

    @Test
    fun `another site opens in the phone's browser, except from the checkout`() {
        val maps = "https://maps.example/dir"
        assertEquals(Way.BROWSER, way(origin, "$origin/orders/o1", maps))
        assertEquals(Way.BROWSER, way(origin, "$origin/orders/o1?next=/checkout", maps))
        assertEquals(Way.BROWSER, way(origin, "$origin/", maps))
        assertEquals(Way.STAY, way(origin, "$origin/checkout?payment=o1#pay", maps))
        assertEquals(Way.STAY, way(origin, "$origin/orders/o1", "$origin/api/orders/o1/return-photos/p1"))
        assertEquals(Way.NOWHERE, way(origin, "$origin/orders/o1", "http://maps.example/"))
    }

    @Test
    fun `only the shop's own places are remembered`() {
        assertEquals("/checkout?payment=o1", shopPath(origin, "$origin/checkout?payment=o1"))
        assertNull(shopPath(origin, "https://bank.example/3ds?token=t"))
        assertNull(shopPath(origin, "${origin}.evil.example/checkout"))
        assertNull(shopPath(origin, "about:blank"))
    }

    @Test
    fun `the first page cannot be broken out of`() {
        val page = entryPage("/orders/</script><script>alert(\"x\")", "en")
        assertEquals(1, Regex("</script>").findAll(page).count())
        assertTrue("localStorage.setItem('tori-locale',\"en\")" in page)
        assertTrue("sessionStorage.setItem('tori-embedded','android')" in page)
        assertTrue("\\\"x\\\"" in page)
    }

    @Test
    fun `calls and web pages share their cookies, and a sign-out empties them`() {
        val url = "$origin/api/cart".toHttpUrl()
        val cookies = WebCookies()
        fun save(header: String) = cookies.saveFromResponse(url, listOf(Cookie.parse(url, header)!!))
        save("__Host-tori-guest=g; Max-Age=600; Path=/; Secure; HttpOnly; SameSite=lax")
        save("__Host-tori=s; Max-Age=600; Path=/; Secure; HttpOnly; SameSite=lax")
        assertEquals(setOf("__Host-tori-guest" to "g", "__Host-tori" to "s"), cookies.loadForRequest(url).map { it.name to it.value }.toSet())
        assertTrue("__Host-tori=s" in CookieManager.getInstance().getCookie("$origin/checkout"))
        save("__Host-tori=; Max-Age=0; Path=/; Secure; HttpOnly; SameSite=lax")
        // Robolectric's cookie store keeps no ages, so here an ended cookie stays, but empty.
        assertEquals(listOf("g"), cookies.loadForRequest(url).map { it.value }.filter { it.isNotEmpty() })
        assertEquals(emptyList<Cookie>(), cookies.loadForRequest("https://bank.example/".toHttpUrl()))
    }

    @Test
    fun `an ended session leaves the phone, a newer one stays`() {
        val url = "https://ended.example/api/me".toHttpUrl()
        val cookies = WebCookies()
        fun values() = cookies.loadForRequest(url).map { it.value }.filter { it.isNotEmpty() }
        for (name in listOf("__Host-tori", "__Host-tori-guest")) {
            cookies.saveFromResponse(url, listOf(Cookie.parse(url, "$name=new; Max-Age=600; Path=/; Secure; HttpOnly")!!))
        }
        cookies.dropEndedSession(Request.Builder().url(url).header("Cookie", "__Host-tori=old").build())
        assertEquals(listOf("new", "new"), values())
        cookies.dropEndedSession(Request.Builder().url(url).header("Cookie", "__Host-tori-guest=new; __Host-tori=new").build())
        assertEquals(emptyList<String>(), values())
    }

    @Test
    fun `shop cookies are neither stored nor sent over HTTP`() {
        val cookies = WebCookies()
        val https = "https://local-cookie-check.example/api/cart".toHttpUrl()
        val http = https.newBuilder().scheme("http").build()
        val header = "__Host-tori-guest=guest; Max-Age=600; Path=/; Secure; HttpOnly"
        val guest = Cookie.parse(https, header)!!
        cookies.saveFromResponse(http, listOf(guest))
        assertTrue(cookies.loadForRequest(https).isEmpty())
        cookies.saveFromResponse(https, listOf(guest))
        assertEquals("guest", cookies.loadForRequest(https).single().value)
        assertTrue(cookies.loadForRequest(http).isEmpty())
    }

    @Test
    fun `a sign-out on the shop's page is noticed, a sign-in and a new guest are not one`() {
        assertTrue(signedOut("__Host-tori=s; __Host-tori-guest=g", null))
        // The page asks for the cart at once, and the next person is a new guest.
        assertTrue(signedOut("__Host-tori-guest=g", "__Host-tori-guest=h"))
        assertTrue(signedOut("__Host-tori=s", "__Host-tori-guest=h"))
        assertTrue(signedOut("__Host-tori=s", "__Host-tori="))
        assertFalse(signedOut(null, null))
        assertFalse(signedOut(null, "__Host-tori-guest=g"))
        assertFalse(signedOut("__Host-tori-guest=g", "__Host-tori=s; __Host-tori-guest=g"))
        // A new password gives the same person a new session.
        assertFalse(signedOut("__Host-tori=s; other=1", "other=2; __Host-tori=t"))
    }

    @Test
    fun `a sign-in on the shop's page is noticed even when the guest cookie stays`() {
        assertTrue(signedIn(null, "__Host-tori=s"))
        assertTrue(signedIn("__Host-tori-guest=g", "__Host-tori=s; __Host-tori-guest=g"))
        assertTrue(signedIn("__Host-tori=", "__Host-tori=s"))
        assertFalse(signedIn(null, null))
        assertFalse(signedIn(null, "__Host-tori-guest=g"))
        assertFalse(signedIn("__Host-tori=s", "__Host-tori=t"))
        assertFalse(signedIn("__Host-tori=s", null))
    }
}
