package vn.tori.shop

import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import mockwebserver3.MockResponse
import okhttp3.Cookie
import okhttp3.CookieJar
import okhttp3.HttpUrl
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.LoadError
import vn.tori.shop.data.api.data
import vn.tori.shop.feature.account.AccountState
import vn.tori.shop.feature.account.AccountViewModel

class AccountTest {
    @get:Rule
    val shop = FakeShop()

    /** Keeps the cookies of one test, as the phone's web engine does. */
    private object Cookies : CookieJar {
        @Volatile
        var kept = emptyList<Cookie>()
        override fun saveFromResponse(url: HttpUrl, cookies: List<Cookie>) { kept = cookies.filter { it.expiresAt > System.currentTimeMillis() } }
        override fun loadForRequest(url: HttpUrl) = kept
    }

    @Volatile
    private var changes = 0

    @Volatile
    private var forgotten = 0

    /** What the phone remembers when the app closes. */
    @Volatile
    private var owner: String? = null
    private val signedIn get() = shop.requests.last().headers["Cookie"] == "__Host-tori=secret"
    private val model by lazy {
        Cookies.kept = emptyList()
        AccountViewModel(shop.api(Cookies), ::owner, onSignOut = { forgotten++ }) { changes++ }
    }

    private fun cookie(value: String, age: Int, body: String, code: Int): MockResponse =
        shop.reply(body, code).newBuilder().addHeader("Set-Cookie", "__Host-tori=$value; Max-Age=$age; Path=/; Secure; HttpOnly; SameSite=lax").build()

    private fun serve(role: String = "customer") {
        val profile = """{"email":"an@example.test","role":"$role"}"""
        shop.answers["GET /api/me"] = { if (signedIn) shop.reply(profile) else shop.reply("""{"detail":"Sign-in required"}""", 401) }
        shop.answers["POST /api/auth/login"] = { cookie("secret", 600, profile, 200) }
        shop.answers["POST /api/logout"] = { cookie("", 0, "", 204) }
        shop.answers["GET /api/me/orders"] = {
            shop.reply("""[{"order_id":"o1","state":"kept","cancelled":false,"currency":"VND","total_minor":500,"deadline":"2026-12-25T00:00:00Z"}]""")
        }
    }

    private fun settled(ready: (AccountState) -> Boolean) = model.state.await { !it.busy && ready(it) }

    @Test
    fun `a visitor without a session is asked to sign in, not shown an error`() {
        serve()
        model.refresh()
        assertNull(settled { it.profile is Load.Ready }.profile.data)
        assertEquals(listOf("GET /api/me"), shop.asked)
        // A visitor's own test rides stay on the phone.
        assertEquals(0, forgotten)
    }

    @Test
    fun `signing in shows the customer's orders, and signing out forgets them`() {
        serve()
        model.signIn("an@example.test", "a long password")
        val state = settled { it.orders is Load.Ready }
        assertEquals("an@example.test", state.profile.data!!.email)
        assertEquals(listOf("o1"), state.orders.data!!.map { it.id })
        assertEquals("""POST /api/auth/login {"email":"an@example.test","password":"a long password"}""", shop.asked.first())

        model.signOut()
        val out = settled { it.profile is Load.Ready && it.profile.data == null }
        assertEquals(Load.Loading, out.orders)
        assertEquals(2, changes)
        assertEquals(1, forgotten)
        assertEquals(emptyList<Cookie>(), Cookies.kept)
    }

    @Test
    fun `a wrong password and too many attempts are told apart`() {
        serve()
        shop.answers["POST /api/auth/login"] = { shop.reply("""{"detail":"Invalid credentials"}""", 401) }
        model.signIn("an@example.test", "wrong")
        assertEquals(LoadError.SIGN_IN, settled { it.error != null }.error)
        shop.answers["POST /api/auth/login"] = { shop.reply("""{"detail":"Too many sign-in attempts"}""", 429) }
        model.signIn("an@example.test", "wrong")
        assertEquals(LoadError.BUSY, settled { it.error != null }.error)
        assertEquals(0, changes)
    }

    @Test
    fun `staff stay signed out until the second step succeeds`() {
        serve(role = "staff")
        val profile = """{"email":"an@example.test","role":"staff","recovery_codes_left":0}"""
        shop.answers["POST /api/auth/login"] = { shop.reply("""{"two_step_required":true}""", 202) }
        shop.answers["POST /api/auth/two-step"] = {
            shop.reply("""{"detail":{"code":"two_step_invalid"}}""", 400)
        }
        model.signIn("an@example.test", "a long password")
        assertNull(settled { it.twoStep }.profile.data)
        assertEquals(0, changes)
        model.verifyTwoStep("123456")
        assertNull(settled { it.invalidCode }.profile.data)
        assertEquals(0, changes)
        shop.answers["POST /api/auth/two-step"] = {
            cookie("secret", 600, profile, 200)
        }
        model.verifyTwoStep("654321")
        val signedIn = settled { it.profile.data != null }
        assertEquals("staff", signedIn.profile.data!!.role)
        assertEquals(0, signedIn.recoveryCodesLeft)
        assertEquals(1, changes)
    }

    @Test
    fun `going back sends sign-out and an unavailable server does not keep the prompt open`() {
        serve(role = "staff")
        shop.answers["POST /api/auth/login"] = { shop.reply("""{"two_step_required":true}""", 202) }
        val sent = CountDownLatch(1)
        shop.answers["POST /api/logout"] = {
            sent.countDown()
            shop.reply(code = 503)
        }
        model.signIn("an@example.test", "a long password")
        settled { it.twoStep }
        model.leaveTwoStep()
        assertNull(settled { !it.twoStep }.profile.data)
        assertTrue(sent.await(5, TimeUnit.SECONDS))
        assertNull(model.state.value.error)
        assertEquals(0, changes)
    }

    @Test
    fun `a sign-out that did not arrive keeps the account on the page`() {
        serve()
        model.signIn("an@example.test", "a long password")
        settled { it.orders is Load.Ready }
        shop.close()
        model.signOut()
        val state = settled { it.error != null }
        assertEquals(LoadError.OFFLINE, state.error)
        assertEquals("an@example.test", state.profile.data!!.email)
    }

    @Test
    fun `staff are not asked for orders`() {
        serve(role = "staff")
        model.signIn("staff@example.test", "a long password")
        settled { it.profile.data != null }
        model.refresh()
        settled { it.profile.data?.role == "staff" }
        assertEquals(emptyList<String>(), shop.asked.filter { "orders" in it })
    }

    @Test
    fun `the account and its orders stay on the page when the connection is lost`() {
        serve()
        model.signIn("an@example.test", "a long password")
        settled { it.orders is Load.Ready }
        shop.close()
        model.refresh()
        val state = settled { it.error != null }
        assertEquals("an@example.test", state.profile.data?.email)
        assertEquals(1, state.orders.data?.size)
    }

    @Test
    fun `somebody else who signed in on the shop's page never sees the orders before`() {
        serve()
        model.signIn("an@example.test", "a long password")
        settled { it.orders is Load.Ready }
        val before = changes
        shop.answers["GET /api/me"] = { shop.reply("""{"email":"binh@example.test","role":"customer"}""") }
        shop.answers["GET /api/me/orders"] = { shop.reply("oops", 502) }
        model.refresh()
        val state = settled { it.profile.data?.email == "binh@example.test" && it.orders !is Load.Loading }
        assertNull(state.orders.data)
        assertEquals(1, forgotten)
        assertEquals(before + 1, changes)
    }

    @Test
    fun `a session that ended forgets the same as a sign-out`() {
        serve()
        model.signIn("an@example.test", "a long password")
        settled { it.orders is Load.Ready }
        val before = changes
        Cookies.kept = emptyList()
        model.refresh()
        settled { it.profile is Load.Ready && it.profile.data == null }
        assertEquals(1, forgotten)
        assertEquals(before + 1, changes)
        assertNull(owner)
    }

    @Test
    fun `a session that ended while the app was closed is forgotten too`() {
        serve()
        owner = "an@example.test"
        model.refresh()
        settled { it.profile is Load.Ready }
        assertEquals(1, forgotten)
    }

    @Test
    fun `the next person to sign in never finds the visits of the one before`() {
        serve()
        owner = "binh@example.test"
        model.signIn("an@example.test", "a long password")
        settled { it.orders is Load.Ready }
        assertEquals(1, forgotten)
        assertEquals("an@example.test", owner)
    }

    @Test
    fun `the same person's visits stay when the app opens again`() {
        serve()
        shop.answers["GET /api/me"] = { shop.reply("""{"email":"an@example.test","role":"customer"}""") }
        owner = "an@example.test"
        model.refresh()
        settled { it.orders is Load.Ready }
        assertEquals(0, forgotten)
    }

    @Test
    fun `a sign-out on the shop's page forgets the same as the app's own button`() {
        serve()
        model.signIn("an@example.test", "a long password")
        settled { it.orders is Load.Ready }
        val before = changes
        shop.close()
        model.ended()
        val state = settled { it.profile !is Load.Loading }
        assertNull(state.profile.data)
        assertNull(state.orders.data)
        assertEquals(1, forgotten)
        assertEquals(before + 1, changes)
    }
}
