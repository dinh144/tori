package vn.tori.shop

import android.webkit.CookieManager
import okhttp3.Cookie
import okhttp3.HttpUrl.Companion.toHttpUrl
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import vn.tori.shop.data.api.WebCookies
import vn.tori.shop.feature.web.Way
import vn.tori.shop.feature.web.entryPage
import vn.tori.shop.feature.web.shopPath
import vn.tori.shop.feature.web.way

@RunWith(RobolectricTestRunner::class)
class WebTest {
    private val origin = "https://shop.example"

    @Test
    fun `the shop and a bank stay in the page, a social sign-in and other apps do not open`() {
        assertEquals(Way.STAY, way(origin, "$origin/checkout"))
        assertEquals(Way.STAY, way(origin, "https://bank.example/3ds"))
        assertEquals(Way.NO_SOCIAL, way(origin, "$origin/api/auth/google/start"))
        assertEquals(Way.NOWHERE, way(origin, "http://bank.example/"))
        assertEquals(Way.NOWHERE, way(origin, "intent://scan/#Intent;end"))
        // The shop on this computer has no https; another port or a longer name is not the shop.
        assertEquals(Way.STAY, way("http://localhost:5173", "http://localhost:5173/checkout"))
        assertEquals(Way.NOWHERE, way("http://localhost:5173", "http://localhost:51730/"))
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
}
