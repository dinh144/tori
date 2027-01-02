package vn.tori.shop

import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import vn.tori.shop.data.Visit
import vn.tori.shop.data.Visits
import vn.tori.shop.data.api.Both
import vn.tori.shop.data.api.toriApi
import vn.tori.shop.data.api.toriClient
import vn.tori.shop.feature.account.AccountViewModel
import java.time.Duration
import java.time.Instant
import java.time.temporal.ChronoUnit

class VisitsTest {
    @get:Rule
    val shop = FakeShop()

    private val now = Instant.now().truncatedTo(ChronoUnit.SECONDS)
    private var saved: String? = null
    private var alarm: Instant? = null
    private var owner: String? = null
    private val told = mutableListOf<String>()

    private fun visits() = Visits({ saved }, { saved = it }, { alarm = it })
    private fun visit(id: String, start: Instant, pickup: Boolean = false) =
        Visit(id, pickup, Both("Thử xe", "Test ride"), Both("Hà Nội", "Hanoi"), start.toString())

    private fun hours(count: Long) = now.plus(Duration.ofHours(count))
    private fun bookingAnswers(id: String, start: Instant, state: String = "booked") {
        shop.answers["GET /api/bookings/$id"] = { shop.reply("""{"id":"$id","service_code":"test-ride","starts_at":"$start","state":"$state"}""") }
    }

    private fun Visits.remindAt(time: Instant) = runBlocking { remindNow(shop.api(), time) { told += it.id } }

    @Test
    fun `a visit is told about a day and two hours before, each once`() {
        val visits = visits()
        visits.remind(visit("a", hours(48)), on = true, now)
        bookingAnswers("a", hours(48))
        assertEquals(hours(24), alarm)
        visits.remindAt(hours(24))
        assertEquals(listOf("a"), told)
        assertEquals(hours(46), alarm)
        visits.remindAt(hours(25))
        assertEquals(listOf("a"), told)
        visits.remindAt(hours(46))
        assertEquals(listOf("a", "a"), told)
        assertNull(alarm)
    }

    @Test
    fun `the list and its next alarm are the same after the phone was off`() {
        visits().remind(visit("a", hours(48)), on = true, now)
        alarm = null
        val again = visits()
        assertEquals(listOf("a"), again.all.value.map { it.id })
        again.planNext(now)
        assertEquals(hours(24), alarm)
        bookingAnswers("a", hours(48))
        // Off for the whole day before: one reminder late, while there is still time.
        again.remindAt(hours(47))
        assertEquals(listOf("a"), told)
        assertNull(alarm)
    }

    @Test
    fun `a visit cancelled on the website is not told about, and a moved one waits for its new time`() {
        val visits = visits()
        visits.remind(visit("gone", hours(30)), on = true, now)
        visits.remind(visit("moved", hours(30)), on = true, now)
        bookingAnswers("gone", hours(30), "cancelled_by_shop")
        bookingAnswers("moved", hours(100))
        visits.remindAt(hours(6))
        assertEquals(emptyList<String>(), told)
        assertEquals(listOf("moved"), visits.all.value.map { it.id })
        assertEquals(hours(76), alarm)
    }

    @Test
    fun `without a connection the reminder still comes`() {
        val visits = visits()
        visits.remind(visit("a", hours(30)), on = true, now)
        shop.close()
        visits.remindAt(hours(6))
        assertEquals(listOf("a"), told)
    }

    @Test
    fun `a rejected background visit is forgotten and never announced`() {
        val visits = visits()
        visits.remind(visit("a", hours(30)), on = true, now)
        shop.answers["GET /api/bookings/a"] = { shop.refuse("session_required", 401) }

        visits.remindAt(hours(6))

        assertTrue(told.isEmpty())
        assertTrue(visits.all.value.isEmpty())
        assertNull(alarm)
        assertEquals("[]", saved)
    }

    @Test
    fun `an alarm discovering expiry clears all visits without an account screen`() {
        owner = "an@example.test"
        val visits = visits()
        lateinit var account: AccountViewModel
        val client = toriClient(shop.origin, session = visits.session) { version, code -> account.sessionExpired(version, code) }
        val api = toriApi(shop.origin, client = client)
        account = AccountViewModel(api, ::owner, onSignOut = { visits.clear(advance = false) }, session = visits.session) {}
        visits.remind(visit("due", hours(30)), on = true, now)
        visits.remind(visit("later", hours(48)), on = true, now)
        shop.answers["GET /api/bookings/due"] = { shop.refuse("session_required", 401) }

        runBlocking { visits.remindNow(api, hours(6)) { told += it.id } }

        assertNull(owner)
        assertTrue(told.isEmpty())
        assertTrue(visits.all.value.isEmpty())
        assertNull(alarm)
        assertEquals("[]", saved)
    }

    @Test
    fun `a collected order is no longer a visit`() {
        val visits = visits()
        visits.remind(visit("o1", hours(30), pickup = true), on = true, now)
        shop.answers["GET /api/orders/o1"] = {
            shop.reply(orderJson(""","appointment":{"state":"collected","starts_at":"${hours(30)}","ready":false,"slot_id":1}"""))
        }
        runBlocking { visits.refresh(shop.api()) }
        assertEquals(emptyList<Visit>(), visits.all.value)
        assertNull(alarm)
    }

    @Test
    fun `signing out and turning it off take the alarm away, and what the shop says later keeps the choice`() {
        val visits = visits()
        visits.remind(visit("a", hours(48)), on = true, now)
        visits.keep(visit("a", hours(72)))
        assertTrue(visits.all.value.single().remind)
        assertEquals(hours(48), alarm)
        visits.remind(visits.all.value.single(), on = false, now)
        assertNull(alarm)
        visits.remind(visits.all.value.single(), on = true, now)
        visits.clear()
        assertNull(alarm)
        assertEquals("[]", saved)
    }

    @Test
    fun `a visit with an unreadable time stays, without reminders, and the others keep theirs`() {
        val visits = visits()
        visits.remind(visit("odd", hours(48)).copy(startsAt = "soon"), on = true, now)
        visits.remind(visit("a", hours(48)), on = true, now)
        assertEquals(setOf("odd", "a"), visits.all.value.map { it.id }.toSet())
        assertEquals(hours(24), alarm)
        bookingAnswers("a", hours(48))
        visits.remindAt(hours(24))
        assertEquals(listOf("a"), told)
    }

    @Test
    fun `yesterday's visits and an unreadable list are left behind`() {
        saved = "{oops"
        val visits = visits()
        visits.keep(visit("old", hours(-30)))
        visits.keep(visit("a", hours(3)))
        assertEquals(listOf("a"), visits.all.value.map { it.id })
        // Two hours before is still to come, a day before is not.
        visits.remind(visits.all.value.single(), on = true, now)
        assertEquals(hours(1), alarm)
    }
}
