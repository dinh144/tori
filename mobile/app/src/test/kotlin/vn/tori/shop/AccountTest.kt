package vn.tori.shop

import androidx.compose.foundation.text.input.setTextAndPlaceCursorAtEnd
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.runBlocking
import mockwebserver3.MockResponse
import okhttp3.Cookie
import okhttp3.CookieJar
import okhttp3.HttpUrl
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import vn.tori.shop.data.Visit
import vn.tori.shop.data.Visits
import vn.tori.shop.data.api.AssessmentAsk
import vn.tori.shop.data.api.AssistantClient
import vn.tori.shop.data.api.Both
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.LoadError
import vn.tori.shop.data.api.Session
import vn.tori.shop.data.api.data
import vn.tori.shop.data.api.load
import vn.tori.shop.data.api.toriApi
import vn.tori.shop.data.api.toriClient
import vn.tori.shop.feature.account.AccountState
import vn.tori.shop.feature.account.AccountViewModel
import vn.tori.shop.feature.account.OrderViewModel
import vn.tori.shop.feature.assistant.AssistantViewModel
import vn.tori.shop.feature.cart.CartViewModel
import vn.tori.shop.feature.workshop.WorkshopViewModel
import java.time.LocalDate
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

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
    fun `the typed sign-in stays after a refusal and goes on two-step, on sign-in and on leaving`() {
        serve()
        val login = shop.answers.getValue("POST /api/auth/login")
        fun type() {
            model.draft.email = "an@example.test"
            model.draft.password.setTextAndPlaceCursorAtEnd("a long password")
        }
        fun typed() = model.draft.email to model.draft.password.text.toString()
        fun send() = model.signIn(model.draft.email, model.draft.password.text.toString())

        type()
        shop.answers["POST /api/auth/login"] = { shop.reply("""{"detail":"Wrong"}""", 401) }
        send()
        settled { it.error != null }
        assertEquals("an@example.test" to "a long password", typed())
        model.clearDraft()
        assertEquals("" to "", typed())

        type()
        shop.answers["POST /api/auth/login"] = { shop.reply("""{"two_step_required":true}""", 202) }
        send()
        settled { it.twoStep }
        assertEquals("" to "", typed())
        model.leaveTwoStep()
        settled { !it.hidesPrivateContent }

        type()
        shop.answers["POST /api/auth/login"] = login
        send()
        settled { it.profile.data != null }
        assertEquals("" to "", typed())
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
    fun `a rejected sign in cookie keeps orders and identity private`() {
        serve()
        val rejectsCookies = object : CookieJar {
            override fun saveFromResponse(url: HttpUrl, cookies: List<Cookie>) = Unit
            override fun loadForRequest(url: HttpUrl) = emptyList<Cookie>()
        }
        val account = AccountViewModel(shop.api(rejectsCookies), ::owner) { changes++ }
        account.refresh()
        account.state.await { it.profile is Load.Ready }
        account.signIn("an@example.test", "a long password")
        val state = account.state.await { !it.busy && it.error != null }
        assertEquals(LoadError.COOKIE, state.error)
        assertNull(state.profile.data)
        assertNull(owner)
        assertEquals(Load.Loading, state.orders)
        assertEquals(0, changes)
        assertEquals(listOf("/api/me", "/api/auth/login"), shop.requests.map { it.target })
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
        val cleared = CountDownLatch(1)
        model.leaveTwoStep { cleared.countDown() }
        assertNull(settled { !it.hidesPrivateContent }.profile.data)
        assertTrue(sent.await(5, TimeUnit.SECONDS))
        assertEquals(0L, cleared.count)
        assertNull(model.state.value.error)
        assertEquals(0, changes)
    }

    @Test
    fun `a guest keeps their visits after two-step sign-in`() {
        serve()
        Cookies.kept = emptyList()
        val api = shop.api(Cookies)
        val visits = Visits({ null }, {}, {})
        val account = accountModel(api, ::owner, visits, CartViewModel(api), AssistantViewModel(api, shop.assistant(Cookies)))
        visits.keep(Visit("guest", false, Both("Thử xe", "Test ride"), Both("Hà Nội", "Hanoi"), "2099-01-02T03:00:00Z"))
        val bookingVersion = visits.sessionVersion
        val sessionVersion = visits.session.version
        shop.answers["POST /api/auth/login"] = { shop.reply("""{"two_step_required":true}""", 202) }
        shop.answers["POST /api/auth/two-step"] = {
            cookie("secret", 600, """{"email":"an@example.test","role":"customer"}""", 200)
        }

        account.signIn("an@example.test", "a long password")
        assertNull(account.state.await { it.twoStep }.profile.data)
        assertNull(owner)
        assertEquals(sessionVersion, visits.session.version)
        account.verifyTwoStep("123456")
        account.state.await { !it.busy && it.orders is Load.Ready }
        assertEquals("an@example.test", owner)
        assertEquals(listOf("guest"), visits.all.value.map { it.id })
        assertEquals(bookingVersion, visits.sessionVersion)
        assertEquals(sessionVersion + 1, visits.session.version)
    }

    @Test
    fun `another customer must complete two-step before taking over the phone`() {
        serve()
        Cookies.kept = emptyList()
        val api = shop.api(Cookies)
        val visits = Visits({ null }, {}, {})
        val assistant = AssistantViewModel(api, shop.assistant(Cookies))
        val account = accountModel(api, ::owner, visits, CartViewModel(api), assistant)
        account.signIn("an@example.test", "a long password")
        account.state.await { it.orders is Load.Ready }
        visits.keep(Visit("old", false, Both("Thử xe", "Test ride"), Both("Hà Nội", "Hanoi"), "2099-01-02T03:00:00Z"))
        assistant.updateDraft("Private order question")
        val sessionVersion = visits.session.version
        shop.answers["POST /api/auth/login"] = { shop.reply("""{"two_step_required":true}""", 202) }
        val newProfile = """{"email":"binh@example.test","role":"customer"}"""
        shop.answers["POST /api/auth/two-step"] = { cookie("other", 600, newProfile, 200) }

        account.signIn("binh@example.test", "a long password")
        val pending = account.state.await { it.twoStep }
        assertNull(pending.profile.data)
        assertNull(pending.orders.data)
        assertNull(runBlocking { account.verifyIdentity() }.data)
        assertEquals("an@example.test", owner)
        assertEquals(sessionVersion, visits.session.version)

        shop.answers["GET /api/me"] = { shop.reply(newProfile) }
        shop.answers["GET /api/me/orders"] = { shop.reply("[]") }
        account.verifyTwoStep("123456")
        val signedIn = account.state.await { it.orders is Load.Ready }
        assertEquals("binh@example.test", signedIn.profile.data?.email)
        assertEquals("binh@example.test", owner)
        assertEquals(emptyList<String>(), signedIn.orders.data?.map { it.id })
        assertTrue(visits.all.value.isEmpty())
        assertEquals("", assistant.state.value.draft)
        assertEquals(sessionVersion + 1, visits.session.version)
    }

    @Test
    fun `going back from an expired code signs the previous customer out before another login`() {
        serve()
        Cookies.kept = emptyList()
        lateinit var account: AccountViewModel
        val session = Session()
        val client = toriClient(shop.origin, Cookies, session) { version, code -> account.sessionExpired(version, code) }
        account = AccountViewModel(toriApi(shop.origin, client = client, session = session), ::owner, session = session) {}
        account.signIn("an@example.test", "a long password")
        account.state.await { it.orders is Load.Ready }
        shop.answers["POST /api/auth/login"] = { shop.reply("""{"two_step_required":true}""", 202) }
        shop.answers["POST /api/auth/two-step"] = { shop.refuse("two_step_expired", 401) }
        account.signIn("binh@example.test", "a long password")
        account.state.await { it.twoStep }
        account.verifyTwoStep("123456")
        val expired = account.state.await { it.expiredCode }
        assertTrue(expired.twoStep)
        assertNull(expired.profile.data)
        assertEquals("an@example.test", owner)

        val sent = CountDownLatch(1)
        val release = CountDownLatch(1)
        shop.answers["POST /api/logout"] = {
            sent.countDown()
            release.await(5, TimeUnit.SECONDS)
            cookie("", 0, "", 204)
        }
        account.leaveTwoStep()
        try {
            assertTrue(sent.await(5, TimeUnit.SECONDS))
            assertFalse(account.state.value.twoStep)
            assertNull(account.state.value.profile.data)
            assertNull(runBlocking { account.verifyIdentity() }.data)
            account.signIn("binh@example.test", "a long password")
            assertEquals(2, shop.asked.count { it.startsWith("POST /api/auth/login") })
        } finally {
            release.countDown()
        }
        account.state.await { it.twoStep && !it.busy }
        assertEquals(3, shop.asked.count { it.startsWith("POST /api/auth/login") })
        assertNull(shop.requests.last { it.target == "/api/auth/login" }.headers["Cookie"])
        assertNull(owner)
        assertNull(account.state.value.profile.data)
        assertTrue(Cookies.kept.isEmpty())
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
    fun `a refused identity check drops the visible profile and cached orders until retry`() {
        serve()
        model.signIn("an@example.test", "a long password")
        settled { it.orders is Load.Ready }
        shop.answers["GET /api/me"] = { shop.reply("offline", 502) }
        val orderReads = shop.asked.count { it == "GET /api/me/orders" }
        model.refresh()
        val state = settled { it.profile is Load.Failed }
        assertEquals(LoadError.SERVER, (state.profile as Load.Failed).error)
        assertEquals(Load.Loading, state.orders)
        assertEquals(orderReads, shop.asked.count { it == "GET /api/me/orders" })
        assertEquals("an@example.test", owner)

        serve()
        model.refresh()
        val restored = settled { it.orders is Load.Ready }
        assertEquals("an@example.test", restored.profile.data?.email)
        assertEquals(listOf("o1"), restored.orders.data?.map { it.id })
    }

    @Test
    fun `a verified account gets a list error when orders cannot be loaded again`() {
        serve()
        model.signIn("an@example.test", "a long password")
        settled { it.orders is Load.Ready }
        shop.answers["GET /api/me/orders"] = { shop.reply("offline", 502) }
        model.refresh()
        val state = settled { it.orders is Load.Failed }
        assertEquals("an@example.test", state.profile.data?.email)
        assertEquals(LoadError.SERVER, (state.orders as Load.Failed).error)
        assertNull(state.orders.data)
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
    fun `an ended session takes its cookies along, so that the next visitor is a guest`() {
        serve()
        model.signIn("an@example.test", "a long password")
        settled { it.orders is Load.Ready }
        Cookies.kept += Cookie.Builder().name("__Host-tori-guest").value("old").domain("localhost").build()
        shop.answers["GET /api/me"] = { shop.reply("""{"detail":"Sign-in required"}""", 401) }
        model.refresh()
        settled { it.profile is Load.Ready && it.profile.data == null }
        assertEquals(emptyList<Cookie>(), Cookies.kept)
    }

    @Test
    fun `a refused cart drops an ended session, also when nobody is known to be signed in`() {
        Cookies.kept = listOf(Cookie.Builder().name("__Host-tori").value("ended").domain("localhost").build())
        shop.answers["GET /api/cart"] = { shop.refuse("customer_session_required", 401) }
        runBlocking { load { shop.api(Cookies).cart() } }
        assertEquals(1, Cookies.kept.size)
        shop.answers["GET /api/cart"] = { shop.refuse("session_required", 401) }
        runBlocking { load { shop.api(Cookies).cart() } }
        assertEquals(emptyList<Cookie>(), Cookies.kept)
    }

    @Test
    fun `a guest keeps the guest cookie when the shop says that nobody is signed in`() {
        serve()
        model
        Cookies.kept = listOf(Cookie.Builder().name("__Host-tori-guest").value("g").domain("localhost").build())
        model.refresh()
        settled { it.profile is Load.Ready }
        assertEquals(listOf("g"), Cookies.kept.map { it.value })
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

    @Test
    fun `an orders 401 ends the session and clears visits and private chat`() {
        serve()
        Cookies.kept = emptyList()
        val visits = Visits({ null }, {}, {})
        val cart = CartViewModel(shop.api(Cookies))
        val assistant = AssistantViewModel(shop.api(Cookies), shop.assistant(Cookies))
        val account = accountModel(shop.api(Cookies), ::owner, visits, cart, assistant)
        shop.answers["GET /api/cart"] = { shop.reply("""{"checkout_id":"c1","revision":1,"lines":[]}""") }
        shop.answers["POST /api/chat/stream"] = {
            shop.reply("event: done\ndata: {\"mode\":\"model\",\"product_ids\":[],\"sources\":[],\"turn_id\":\"t1\"}\n\n", 200, "text/event-stream")
        }

        account.signIn("an@example.test", "a long password")
        account.state.await { !it.busy && it.orders is Load.Ready }
        visits.keep(Visit("v1", false, Both("Thử xe", "Test ride"), Both("Hà Nội", "Hanoi"), "2099-01-02T03:00:00Z"))
        assistant.send("My orders?", "en")
        assistant.state.await { !it.busy && it.turns.size == 1 }
        val versionBefore = visits.sessionVersion

        shop.answers["GET /api/me/orders"] = { shop.reply("""{"detail":"Sign-in required"}""", 401) }
        account.refresh()
        val expired = account.state.await { !it.busy && it.profile is Load.Ready && it.profile.data == null }
        assertEquals(Load.Loading, expired.orders)
        assertNull(owner)
        assertTrue(visits.all.value.isEmpty())
        assertTrue(visits.sessionVersion > versionBefore)
        assertTrue(assistant.state.value.turns.isEmpty())
    }

    @Test
    fun `expired customer requests end the session and a refused login leaves it alone`() {
        serve()
        Cookies.kept = emptyList()
        val visits = Visits({ null }, {}, {})
        lateinit var account: AccountViewModel
        val unauthorized = CopyOnWriteArrayList<String>()
        val client = toriClient(shop.origin, Cookies, visits.session) { version, code ->
            unauthorized += code.orEmpty()
            account.sessionExpired(version, code)
        }
        val api = toriApi(shop.origin, client = client)
        val cart = CartViewModel(api)
        val assistant = AssistantViewModel(api, AssistantClient(shop.origin, client))
        account = accountModel(api, ::owner, visits, cart, assistant)
        shop.answers["GET /api/cart"] = { shop.reply("""{"checkout_id":"c1","revision":1,"lines":[]}""") }
        shop.answers["POST /api/chat/stream"] = {
            shop.reply("event: done\ndata: {\"mode\":\"model\",\"product_ids\":[],\"sources\":[],\"turn_id\":\"t1\"}\n\n", 200, "text/event-stream")
        }

        // Wrong password on login must not fire onUnauthorized.
        shop.answers["POST /api/auth/login"] = { shop.reply("""{"detail":"Invalid credentials"}""", 401) }
        account.signIn("an@example.test", "wrong")
        account.state.await { !it.busy && it.error == LoadError.SIGN_IN }
        assertTrue(unauthorized.isEmpty())
        serve()

        // Signed-in customer gets 401 on an order detail call.
        account.signIn("an@example.test", "a long password")
        account.state.await { !it.busy && it.orders is Load.Ready }
        visits.keep(Visit("v1", false, Both("Thử xe", "Test ride"), Both("Hà Nội", "Hanoi"), "2099-01-02T03:00:00Z"))
        assistant.send("Status?", "en")
        assistant.state.await { !it.busy && it.turns.size == 1 }
        val versionBeforeOrder401 = visits.sessionVersion

        shop.answers["GET /api/orders/o1"] = { shop.refuse("customer_session_required", 401) }
        val orderModel = OrderViewModel(api, "o1")
        orderModel.refresh()
        orderModel.state.await { !it.refreshing && it.order is Load.Failed }
        assertNull(owner)
        assertNull(account.state.value.profile.data)
        assertTrue(visits.all.value.isEmpty())
        assertTrue(visits.sessionVersion > versionBeforeOrder401)
        assertTrue(assistant.state.value.turns.isEmpty())

        // Signed-in customer gets 401 on workshop assessment-session call.
        account.signIn("an@example.test", "a long password")
        account.state.await { !it.busy && it.orders is Load.Ready }
        visits.keep(Visit("v2", false, Both("Đánh giá", "Assessment"), Both("Hà Nội", "Hanoi"), "2099-01-02T03:00:00Z"))
        assistant.send("Workshop?", "en")
        assistant.state.await { !it.busy && it.turns.size == 1 }
        val versionBeforeWorkshop401 = visits.sessionVersion

        shop.answers["GET /api/services"] = {
            shop.reply("""{"services":[{"code":"repair-assessment","name_vi":"Đánh giá","name_en":"Assessment","minutes":30,"price_vnd":0,"assessment":true,"active":true,"revision":1}],"stores":[{"id":1,"name_vi":"Hà Nội","name_en":"Hanoi"}],"usd_rate":null}""")
        }
        shop.answers["GET /api/workshop/availability"] = { shop.reply("""{"service_revision":1,"starts_at":["2099-01-02T03:00:00Z"]}""") }
        shop.answers["POST /api/bookings/assessment-session"] = { shop.refuse("session_required", 401) }
        val workshop = WorkshopViewModel(api, visits) { LocalDate.of(2099, 1, 1) }
        workshop.chooseService(workshop.state.await { it.catalogue is Load.Ready }.catalogue.data!!.services.single())
        workshop.state.await { !it.busy && it.times is Load.Ready }
        workshop.chooseTime("2099-01-02T03:00:00Z")
        workshop.updateContact("0901234567")
        workshop.bookAssessment(workshop.state.value.contact)
        val refused = workshop.state.await { !it.busy && it.problem != null }
        assertEquals(LoadError.SIGN_IN, refused.problem?.error)
        assertEquals("", refused.contact)
        assertNull(refused.booked)
        assertTrue(shop.asked.none { it.startsWith("POST /api/bookings/assessments") })
        assertNull(owner)
        assertNull(account.state.value.profile.data)
        assertTrue(visits.all.value.isEmpty())
        assertTrue(visits.sessionVersion > versionBeforeWorkshop401)
        assertTrue(assistant.state.value.turns.isEmpty())
    }

    @Test
    fun `customer-only refusals preserve admin and staff sign-ins while expiry clears them`() {
        Cookies.kept = emptyList()
        lateinit var account: AccountViewModel
        val session = Session()
        val client = toriClient(shop.origin, Cookies, session) { version, code -> account.sessionExpired(version, code) }
        val api = toriApi(shop.origin, client = client)
        val cart = CartViewModel(api)
        account = AccountViewModel(api, ::owner, session = session) {}
        for (role in listOf("admin", "staff")) {
            serve(role)
            shop.answers["GET /api/cart"] = { shop.refuse("customer_session_required", 401) }
            account.signIn("an@example.test", "a long password")
            account.state.await { !it.busy && it.profile.data?.role == role }
            cart.refresh()
            cart.state.await { !it.busy && it.notice != null }
            assertNull(cart.state.value.cart)
            assertEquals("an@example.test", owner)
            assertEquals(role, account.state.value.profile.data?.role)

            shop.answers["GET /api/cart"] = { shop.refuse("session_required", 401) }
            cart.refresh()
            account.state.await { it.profile is Load.Ready && it.profile.data == null }
            assertNull(owner)
            cart.state.await { !it.busy }
        }
    }

    @Test
    fun `another customer cannot see the previous workshop fault description or suggestion`() {
        serve()
        Cookies.kept = emptyList()
        val api = shop.api(Cookies)
        val visits = Visits({ null }, {}, {})
        val workshop = WorkshopViewModel(api, visits)
        val account = accountModel(api, ::owner, visits, CartViewModel(api), AssistantViewModel(api, shop.assistant(Cookies)))
        account.signIn("an@example.test", "a long password")
        account.state.await { !it.busy && it.orders is Load.Ready }
        workshop.updateFaultWords("A private fault description")
        shop.answers["POST /api/workshop/suggestion"] = { shop.reply("""{"service":null,"answered":true}""") }
        workshop.suggestService()
        workshop.state.await { it.suggestionReplied == true }
        account.signOut()
        account.state.await { !it.busy && it.profile is Load.Ready && it.profile.data == null }

        val cleared = workshop.state.await { it.faultWords.isEmpty() }
        assertNull(cleared.suggestionReplied)
        shop.answers["GET /api/me"] = { shop.reply("""{"email":"binh@example.test","role":"customer"}""") }
        account.refresh()
        account.state.await { it.profile.data?.email == "binh@example.test" }
        assertEquals("", workshop.state.value.faultWords)
    }

    @Test
    fun `a session refusal inside a successful chat stream ends the session and drops every turn`() {
        serve()
        Cookies.kept = emptyList()
        val api = shop.api(Cookies)
        val visits = Visits({ null }, {}, {})
        lateinit var account: AccountViewModel
        val assistant = AssistantViewModel(api, shop.assistant(Cookies), onSessionExpired = { account.sessionExpired() })
        account = accountModel(api, ::owner, visits, CartViewModel(api), assistant)
        account.signIn("an@example.test", "a long password")
        account.state.await { !it.busy && it.orders is Load.Ready }
        shop.answers["POST /api/chat/stream"] = {
            shop.reply(
                "event: text\ndata: \"Private order details\"\n\nevent: done\ndata: {\"mode\":\"model\",\"turn_id\":\"t1\"}\n\n",
                contentType = "text/event-stream",
            )
        }
        assistant.send("Show my order", "en")
        assertEquals("Private order details", assistant.state.await { !it.busy && it.turns.isNotEmpty() }.turns.single().text)
        val started = CountDownLatch(1)
        val release = CountDownLatch(1)
        shop.answers["POST /api/chat/stream"] = {
            started.countDown()
            release.await(5, TimeUnit.SECONDS)
            shop.reply(
                "event: notice\ndata: {\"code\":\"session_required\"}\n\nevent: done\ndata: {\"mode\":\"fallback\",\"turn_id\":\"t2\"}\n\n",
                contentType = "text/event-stream",
            )
        }
        assistant.send("Any updates?", "en")
        try {
            assertTrue(started.await(5, TimeUnit.SECONDS))
            assistant.updateDraft("Private follow-up")
        } finally {
            release.countDown()
        }

        account.state.await { it.profile is Load.Ready && it.profile.data == null }
        assertNull(owner)
        assertTrue(assistant.state.value.turns.isEmpty())
        assertEquals("", assistant.state.value.draft)
    }

    @Test
    fun `signing in inside web checkout clears guest chat while keeping guest visits`() {
        serve()
        Cookies.kept = emptyList()
        val visits = Visits({ null }, {}, {})
        val cart = CartViewModel(shop.api(Cookies))
        val assistant = AssistantViewModel(shop.api(Cookies), shop.assistant(Cookies))
        val account = accountModel(shop.api(Cookies), ::owner, visits, cart, assistant)
        shop.answers["GET /api/cart"] = { shop.reply("""{"checkout_id":"c1","revision":1,"lines":[]}""") }
        shop.answers["POST /api/chat/stream"] = {
            shop.reply("event: done\ndata: {\"mode\":\"model\",\"product_ids\":[],\"sources\":[],\"turn_id\":\"g1\"}\n\n", 200, "text/event-stream")
        }

        visits.keep(Visit("g1", false, Both("Thử xe", "Test ride"), Both("Hà Nội", "Hanoi"), "2099-01-02T03:00:00Z"))
        assistant.send("Guest question", "en")
        assistant.state.await { !it.busy && it.turns.size == 1 }
        val versionBefore = visits.sessionVersion

        // Web checkout sets __Host-tori while retaining __Host-tori-guest.
        shop.answers["GET /api/me"] = { shop.reply("""{"email":"an@example.test","role":"customer"}""") }
        onWebClosed("__Host-tori-guest=g", "__Host-tori=s; __Host-tori-guest=g", account)
        assertTrue(assistant.state.value.turns.isEmpty())
        assertEquals(listOf("g1"), visits.all.value.map { it.id })
        assertEquals(versionBefore, visits.sessionVersion)
        account.state.await { !it.busy && it.orders is Load.Ready }
        assertEquals("an@example.test", owner)
        assertEquals(listOf("g1"), visits.all.value.map { it.id })
    }

    @Test
    fun `first-owner handover on refresh starts a new session without forgetting guest visits`() {
        serve()
        shop.answers["GET /api/me"] = { shop.reply("""{"email":"an@example.test","role":"customer"}""") }
        model.refresh()
        settled { it.orders is Load.Ready }
        assertEquals("an@example.test", owner)
        assertEquals(0, forgotten)
        assertEquals(1, changes)
        assertFalse(owner == null)
    }

    @Test
    fun verifyingAnExpiredCookieClearsAssistantAndWorkshopDrafts() {
        serve()
        Cookies.kept = emptyList()
        val api = shop.api(Cookies)
        val visits = Visits({ null }, {}, {})
        val assistant = AssistantViewModel(api, shop.assistant(Cookies))
        val account = accountModel(api, ::owner, visits, CartViewModel(api), assistant)
        shop.answers["POST /api/chat/stream"] = {
            shop.reply(
                "event: text\ndata: \"Private order details\"\n\nevent: done\ndata: {\"mode\":\"model\",\"turn_id\":\"a1\"}\n\n",
                contentType = "text/event-stream",
            )
        }
        account.signIn("an@example.test", "a long password")
        account.state.await { it.orders is Load.Ready }
        assistant.send("My order", "en")
        assistant.state.await { !it.busy && it.turns.isNotEmpty() }
        assistant.updateDraft("Private draft")
        val workshop = WorkshopViewModel(api, visits)
        workshop.state.await { it.catalogue !is Load.Loading }
        workshop.updateContact("0901234567")
        workshop.updateFaultWords("Private fault description")

        Cookies.kept = emptyList()
        val checked = runBlocking { account.verifyIdentity() }
        assertEquals(LoadError.SIGN_IN, (checked as? Load.Failed)?.error)
        assertTrue(assistant.state.value.turns.isEmpty())
        assertEquals("", assistant.state.value.draft)
        assertEquals("", workshop.state.value.contact)
        assertEquals("", workshop.state.value.faultWords)
        assertNull(account.state.value.profile.data)
    }

    @Test
    fun lateUnauthorizedReplyCannotSignOutTheNextCustomer() {
        serve()
        Cookies.kept = emptyList()
        val visits = Visits({ null }, {}, {})
        lateinit var account: AccountViewModel
        val client = toriClient(shop.origin, Cookies, visits.session) { version, code -> account.sessionExpired(version, code) }
        val api = toriApi(shop.origin, client = client)
        val assistant = AssistantViewModel(api, AssistantClient(shop.origin, client))
        account = accountModel(api, ::owner, visits, CartViewModel(api), assistant)
        shop.answers["POST /api/chat/stream"] = {
            shop.reply("event: done\ndata: {\"mode\":\"model\",\"turn_id\":\"b1\"}\n\n", contentType = "text/event-stream")
        }
        account.signIn("an@example.test", "a long password")
        account.state.await { it.orders is Load.Ready }
        val started = CountDownLatch(3)
        val release = CountDownLatch(1)
        val refuse = {
            started.countDown()
            release.await(5, TimeUnit.SECONDS)
            shop.refuse("session_required", 401)
        }
        shop.answers["GET /api/orders/a1"] = refuse
        shop.answers["POST /api/bookings/assessment-session"] = { shop.reply(code = 204) }
        shop.answers["POST /api/bookings/assessments"] = refuse
        shop.answers["GET /api/orders/success"] = {
            started.countDown()
            release.await(5, TimeUnit.SECONDS)
            shop.reply(orderJson())
        }
        val staleOrder = OrderViewModel(api, "success", visits.session)
        staleOrder.refresh()
        val version = visits.session.version
        val retention = visits.sessionVersion

        runBlocking {
            val pending = async(Dispatchers.IO) { load { api.order("a1") } }
            val booking = async(Dispatchers.IO) {
                visits.book(api, version, retention) {
                    api.bookAssessment("a1", AssessmentAsk("0901234567", 1, "2099-01-02T03:00:00Z", 1))
                }
            }
            try {
                assertTrue(started.await(5, TimeUnit.SECONDS))
                account.signOut()
                account.state.await { it.profile is Load.Ready && it.profile.data == null }
                val profile = """{"email":"binh@example.test","role":"customer"}"""
                shop.answers["POST /api/auth/login"] = { cookie("b", 600, profile, 200) }
                shop.answers["GET /api/me"] = { shop.reply(profile) }
                account.signIn("binh@example.test", "a long password")
                account.state.await { it.orders is Load.Ready && it.profile.data?.email == "binh@example.test" }
                visits.keep(Visit("b1", false, Both("Thử xe", "Test ride"), Both("Hà Nội", "Hanoi"), "2099-01-02T03:00:00Z"))
                assistant.send("B's question", "en")
                assistant.state.await { !it.busy && it.turns.isNotEmpty() }
            } finally {
                release.countDown()
            }
            assertEquals(LoadError.SIGN_IN, (pending.await() as? Load.Failed)?.error)
            assertNull(booking.await())
        }
        assertEquals(LoadError.SIGN_IN, (staleOrder.state.value.order as? Load.Failed)?.error)
        assertEquals("binh@example.test", account.state.value.profile.data?.email)
        assertEquals(listOf("b1"), visits.all.value.map { it.id })
        assertEquals("B's question", assistant.state.value.turns.single().question)
    }

}
