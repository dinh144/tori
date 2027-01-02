package vn.tori.shop

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import vn.tori.shop.data.Visits
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.LoadError
import vn.tori.shop.data.api.data
import vn.tori.shop.feature.assistant.AssistantViewModel
import vn.tori.shop.feature.cart.CartViewModel
import vn.tori.shop.feature.visit.TestRideState
import vn.tori.shop.feature.visit.TestRideViewModel
import java.time.LocalDate
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

class TestRideTest {
    @get:Rule
    val shop = FakeShop()

    private val visits = Visits({ null }, {}, {})
    private val time = "2099-01-02T03:00:00Z"

    private fun bike(variant: Int, sku: String, store: Int) =
        """{"variant_id":$variant,"sku":"$sku","product":"city","name_en":"City","name_vi":"Xe phố","size":"M","finish":"Red","store_id":$store,"available":1}"""

    private var today = LocalDate.of(2099, 1, 1)
    private var owner: String? = null

    private fun model(sku: String = "B"): TestRideViewModel {
        shop.answers["GET /api/stores"] = {
            shop.reply("""[{"id":1,"code":"hcm","name_vi":"Hồ Chí Minh","name_en":"Ho Chi Minh City"},{"id":2,"code":"hn","name_vi":"Hà Nội","name_en":"Hanoi"}]""")
        }
        shop.answers["GET /api/test-rides/bikes"] = { shop.reply("[${bike(1, "A", 1)},${bike(2, "B", 1)},${bike(2, "B", 2)}]") }
        shop.answers["GET /api/workshop/availability"] = { shop.reply("""{"service_revision":3,"starts_at":["$time"]}""") }
        shop.answers["POST /api/bookings/assessment-session"] = { shop.reply(code = 204) }
        shop.answers["POST /api/bookings/test-rides"] = {
            shop.reply("""{"id":"v1","service_code":"test-ride","name_en":"Test ride","name_vi":"Thử xe","store_name_en":"Hanoi","store_name_vi":"Hà Nội",
                "starts_at":"$time","state":"booked","visit":{"name_en":"City","name_vi":"Xe phố"}}""", 201)
        }
        return TestRideViewModel(shop.api(), visits, "city", sku) { today }.apply { settled() }
    }

    private fun TestRideViewModel.settled(): TestRideState = state.await { !it.busy && it.bikes !is Load.Loading && (it.bike == null || it.times !is Load.Loading) }
    private fun keys() = shop.requests.filter { it.target == "/api/bookings/test-rides" }.map { it.headers["Idempotency-Key"] }

    @Test
    fun `late test ride response is discarded after account change`() {
        val model = model()
        val answer = shop.answers.getValue("POST /api/bookings/test-rides")
        val started = CountDownLatch(1)
        val release = CountDownLatch(1)
        shop.answers["POST /api/bookings/test-rides"] = {
            started.countDown()
            release.await(5, TimeUnit.SECONDS)
            answer()
        }
        model.chooseTime(time)
        model.book("a@b.vn")
        try {
            assertTrue(started.await(5, TimeUnit.SECONDS))
            visits.invalidateSession()
        } finally {
            release.countDown()
        }
        assertNull(model.settled().booked)
        assertTrue(visits.all.value.isEmpty())
    }

    @Test
    fun `guest signing in while a test ride booking is in flight keeps and shows it`() {
        val model = model()
        owner = null
        shop.answers["GET /api/cart"] = { shop.reply("""{"checkout_id":"c1","revision":1,"lines":[]}""") }
        shop.answers["POST /api/auth/login"] = { shop.reply("""{"email":"an@example.test","role":"customer"}""") }
        shop.answers["GET /api/me"] = { shop.reply("""{"email":"an@example.test","role":"customer"}""") }
        shop.answers["GET /api/me/orders"] = { shop.reply("[]") }
        val cart = CartViewModel(shop.api())
        val assistant = AssistantViewModel(shop.api(), shop.assistant())
        val account = accountModel(shop.api(), ::owner, visits, cart, assistant)

        val answer = shop.answers.getValue("POST /api/bookings/test-rides")
        val started = CountDownLatch(1)
        val release = CountDownLatch(1)
        shop.answers["POST /api/bookings/test-rides"] = {
            started.countDown()
            release.await(5, TimeUnit.SECONDS)
            answer()
        }
        model.chooseTime(time)
        model.book("a@b.vn")
        try {
            assertTrue(started.await(5, TimeUnit.SECONDS))
            account.signIn("an@example.test", "a long password")
            account.state.await { !it.busy && it.orders is Load.Ready }
        } finally {
            release.countDown()
        }
        assertEquals("v1", model.state.await { it.booked != null }.booked?.id)
        assertEquals(listOf("v1"), visits.all.value.map { it.id })
    }

    @Test
    fun `the typed contact stays until the session changes`() {
        val model = model()
        model.updateContact("0901234567")
        model.resume()
        assertEquals("0901234567", model.state.value.contact)
        visits.invalidateSession()
        assertEquals("", model.state.value.contact)
    }

    @Test
    fun `resume expires yesterday's test ride selection`() {
        val model = model()
        model.chooseDay(today)
        model.settled()
        model.chooseTime(time)
        today = today.plusDays(1)
        model.resume()
        val ready = model.settled()
        assertEquals(today, ready.days.first())
        assertEquals(today, ready.day)
        assertNull(ready.time)
    }

    @Test
    fun `the size on the product page is chosen, and another store keeps it`() {
        val model = model()
        assertEquals("B" to 1, model.state.value.bike!!.let { it.sku to it.storeId })
        assertEquals("GET /api/workshop/availability?store_id=1&day=2099-01-01&service=test-ride", shop.asked.last())
        model.chooseStore(2)
        assertEquals("B" to 2, model.settled().bike!!.let { it.sku to it.storeId })
        model.chooseDay(LocalDate.of(2099, 1, 2))
        model.settled()
        assertEquals("GET /api/workshop/availability?store_id=2&day=2099-01-02&service=test-ride", shop.asked.last())
    }

    @Test
    fun `an unavailable SKU requires a bike choice before a booking can be sent`() {
        val model = model(sku = "not-available")
        val state = model.state.value
        assertTrue(state.needsBikeChoice)
        model.chooseTime(time)
        model.book("0901234567")
        assertNull(model.state.value.time)
        assertTrue(keys().isEmpty())

        model.chooseBike(state.bikes.data!!.first())
        model.chooseTime(time)
        model.book("0901234567")
        assertEquals("v1", model.settled().booked?.id)
    }

    @Test
    fun `changing bikes clears the selected time and rejects options outside the offer`() {
        val model = model()
        val offered = model.state.value.bikes.data!!
        model.chooseTime(time)
        model.chooseBike(offered.last())
        assertEquals(1, model.state.value.bike?.storeId)
        assertEquals(time, model.state.value.time)

        model.chooseBike(offered.first())
        assertEquals("A", model.state.value.bike?.sku)
        assertNull(model.state.value.time)
        model.chooseTime("2099-01-02T03:15:00Z")
        model.book("0901234567")
        assertNull(model.state.value.time)
        assertTrue(keys().isEmpty())

        model.chooseTime(time)
        model.chooseStore(2)
        val state = model.settled()
        assertEquals(2, state.bike?.storeId)
        assertTrue(state.needsBikeChoice)
        assertNull(state.time)
    }

    private fun freeOn(vararg days: String) {
        shop.answers["GET /api/workshop/availability"] = {
            val day = shop.requests.last().target.substringAfter("day=").substringBefore('&')
            shop.reply("""{"service_revision":3,"starts_at":[${if (day in days) "\"${day}T03:00:00Z\"" else ""}]}""")
        }
    }

    @Test
    fun `the first day with a free time is chosen, until the visitor picks one`() {
        val model = model()
        freeOn("2099-01-04", "2099-01-06")
        model.chooseStore(2)
        assertEquals(LocalDate.of(2099, 1, 4), model.settled().day)
        assertEquals(listOf("2099-01-04T03:00:00Z"), model.settled().times.data!!.startsAt)

        model.chooseDay(LocalDate.of(2099, 1, 5))
        val state = model.settled()
        assertEquals(LocalDate.of(2099, 1, 5), state.day)
        assertEquals(emptyList<String>(), state.times.data!!.startsAt)
        model.chooseStore(1)
        assertEquals(LocalDate.of(2099, 1, 5), model.settled().day)
    }

    @Test
    fun `without a free time on any day the first day stays`() {
        val model = model()
        freeOn()
        shop.asked.clear()
        model.chooseStore(2)
        val state = model.settled()
        assertEquals(LocalDate.of(2099, 1, 1), state.day)
        assertEquals(emptyList<String>(), state.times.data!!.startsAt)
        assertEquals(state.days.size, shop.asked.size)
    }

    @Test
    fun `a booked ride is kept on the phone without the contact`() {
        val model = model()
        model.chooseTime(time)
        model.book("0901234567")
        assertEquals("v1", model.settled().booked!!.id)
        assertEquals(
            listOf("POST /api/bookings/assessment-session", """POST /api/bookings/test-rides {"contact":"0901234567","store_id":1,"starts_at":"$time","service_revision":3,"variant_id":2}"""),
            shop.asked.takeLast(2),
        )
        val visit = visits.all.value.single()
        assertEquals("Test ride: City" to "Thử xe: Xe phố", visit.title.en to visit.title.vi)
        assertEquals("Hanoi", visit.store.en)
    }

    @Test
    fun `after a lost answer the same wish is sent with the same key, another wish with a new one`() {
        val model = model()
        val answer = shop.answers.getValue("POST /api/bookings/test-rides")
        shop.answers["POST /api/bookings/test-rides"] = { shop.reply("oops", 502) }
        model.chooseTime(time)
        model.book("a@b.vn")
        assertEquals(LoadError.SERVER, model.settled().problem!!.error)
        shop.answers["POST /api/bookings/test-rides"] = answer
        model.book("a@b.vn")
        model.settled()
        model.book("c@d.vn")
        model.settled()
        assertEquals(3, keys().size)
        assertEquals(keys()[0], keys()[1])
        assertNotEquals(keys()[1], keys()[2])
    }

    @Test
    fun `a time that somebody else took is asked anew`() {
        val model = model()
        model.chooseTime(time)
        shop.answers["POST /api/bookings/test-rides"] = { shop.refuse("workshop_unavailable") }
        shop.answers["GET /api/workshop/availability"] = { shop.reply("""{"service_revision":3,"starts_at":[]}""") }
        model.book("0901234567")
        val state = model.state.await { !it.busy && it.times.data?.startsAt?.isEmpty() == true }
        assertEquals("workshop_unavailable", state.problem!!.code)
        assertNull(state.time)
        model.chooseTime(time)
        model.book("0901234567")
        assertEquals(1, keys().size)
    }
}
