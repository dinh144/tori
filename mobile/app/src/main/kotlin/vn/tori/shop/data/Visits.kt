package vn.tori.shop.data

import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withTimeoutOrNull
import kotlinx.serialization.Serializable
import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json
import vn.tori.shop.data.api.Booking
import vn.tori.shop.data.api.Both
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.LoadError
import vn.tori.shop.data.api.OrderDetail
import vn.tori.shop.data.api.Session
import vn.tori.shop.data.api.data
import vn.tori.shop.data.api.Store
import vn.tori.shop.data.api.ToriApi
import vn.tori.shop.data.api.load
import java.time.Duration
import java.time.Instant
import java.time.OffsetDateTime
import java.time.format.DateTimeParseException

internal const val BOOKING_NOT_SENT = "booking_not_sent"

/** What the server sent as a time, or null when this app cannot read it. */
fun instantOf(time: String): Instant? = try {
    OffsetDateTime.parse(time).toInstant()
} catch (_: DateTimeParseException) {
    null
}

/**
 * A time at a store that this phone keeps: the shop has no list of a visitor's test rides, and a reminder must work offline.
 * [id] is a booking, or the order for a [pickup]. No contact or price is kept.
 */
@Serializable
data class Visit(
    val id: String,
    val pickup: Boolean,
    /** Empty for a pickup, which the app names itself. */
    val title: Both,
    val store: Both,
    val startsAt: String,
    val remind: Boolean = false,
    /** Seconds since 1970: reminders up to here are done. */
    val told: Long = 0,
) {
    /** Null when it cannot be read: such a visit stays in the list, without reminders. */
    val start: Instant? get() = instantOf(startsAt)

    /** The reminders that are still to come, a day and two hours before. */
    val reminders get() = listOf(Duration.ofDays(1), Duration.ofHours(2)).mapNotNull { start?.minus(it) }.filter { it.epochSecond > told }
}

fun visitOf(booking: Booking): Visit {
    fun title(service: String, bike: String?) = listOfNotNull(service, bike).joinToString(": ")
    return Visit(
        booking.id, pickup = false,
        Both(title(booking.nameVi, booking.visit?.get("name_vi")), title(booking.nameEn, booking.visit?.get("name_en"))),
        Both(booking.storeVi, booking.storeEn), booking.startsAt,
    )
}

/** The booked time to collect an order, if there is one. */
fun pickupOf(order: OrderDetail, store: Store?): Visit? {
    val time = order.appointment?.takeIf { it.state == "booked" }?.startsAt ?: return null
    return Visit(order.id, pickup = true, Both("", ""), Both(store?.nameVi.orEmpty(), store?.nameEn.orEmpty()), time)
}

/** The visits this phone knows. [write] keeps the text of [read] on the phone, and [plan] sets the next alarm. */
class Visits(read: () -> String?, private val write: (String) -> Unit, private val plan: (Instant?) -> Unit) {
    private val mutableAll = MutableStateFlow(
        try {
            read()?.let { json.decodeFromString<List<Visit>>(it) }.orEmpty()
        } catch (_: SerializationException) {
            // Written by another version of the app; a new booking starts the list again.
            emptyList()
        },
    )
    val all: StateFlow<List<Visit>> = mutableAll.asStateFlow()
    val session = Session()

    val sessionVersion: Long get() = session.bookingVersion

    internal var onBookingUnauthorized: (Long, String?) -> Unit = { _, _ -> }

    fun invalidateSession() = session.advance()

    internal suspend fun book(api: ToriApi, version: Long, retention: Long, work: suspend () -> Booking): Load<Booking>? {
        if (version != session.version) return bookingNotSent(retention)
        val visitor = load { api.startVisitor() }
        if (version != session.version) return bookingNotSent(retention)
        val answer = if (visitor is Load.Failed) visitor else load(work)
        val booking = answer.data
        if (retention != sessionVersion) return null
        if (version != session.version && booking == null) return null
        if (answer is Load.Failed && answer.error == LoadError.SIGN_IN) onBookingUnauthorized(version, answer.code)
        if (booking != null) {
            keep(visitOf(booking))
            return Load.Ready(booking)
        }
        return answer as? Load.Failed
    }

    /** A guest signing in keeps their bookings and can be told that this attempt never reached the shop. */
    private fun bookingNotSent(retention: Long): Load.Failed? =
        if (retention == sessionVersion) Load.Failed(LoadError.SERVER, BOOKING_NOT_SENT) else null

    /** Keeps what the shop says now; whether to remind stays as it was. */
    fun keep(visit: Visit) = edit { list ->
        val old = list.find { it.id == visit.id }
        list.filter { it.id != visit.id } + visit.copy(remind = old?.remind ?: visit.remind, told = old?.told ?: visit.told)
    }

    fun remind(visit: Visit, on: Boolean, now: Instant = Instant.now()) = edit { list ->
        list.filter { it.id != visit.id } + visit.copy(remind = on, told = now.epochSecond)
    }

    fun forget(id: String) = edit { list -> list.filter { it.id != id } }

    /** Somebody signed out: these visits are theirs. */
    fun clear(advance: Boolean = true) {
        edit { emptyList() }
        if (advance) invalidateSession()
    }

    fun planNext(now: Instant = Instant.now()) =
        plan(all.value.filter { it.remind && (it.start ?: now) > now }.flatMap(Visit::reminders).minOrNull())

    /** Asks the shop about every visit: one may have been moved or cancelled on the website. */
    suspend fun refresh(api: ToriApi) {
        val version = session.version
        all.value.forEach {
            if (version != session.version) return
            ask(api, it, version)
        }
    }

    /** Tells about each visit whose time has come, unless the shop says that it is off, and sets the next alarm. */
    suspend fun remindNow(api: ToriApi, now: Instant = Instant.now(), tell: (Visit) -> Unit) = telling.withLock {
        val version = session.version
        all.value.filter { it.due(now) }.forEach { old ->
            ask(api, old, version)
            if (version != session.version) return@withLock
            val visit = all.value.find { it.id == old.id } ?: return@forEach
            if (visit.due(now)) tell(visit)
            edit { list -> list.map { if (it.id == visit.id) it.copy(told = now.epochSecond) else it } }
        }
        planNext(now)
    }

    /** An alarm can come again while the shop is still being asked; the second must see what the first told. */
    private val telling = Mutex()

    private fun Visit.due(now: Instant) = remind && (start ?: now) > now && reminders.any { it <= now }

    /** Without an answer the visit stays as it was. */
    private suspend fun ask(api: ToriApi, visit: Visit, version: Long) {
        val answer: Load<String?> = withTimeoutOrNull(ANSWER_WITHIN) {
            load {
                if (visit.pickup) api.order(visit.id).appointment?.takeIf { it.state == "booked" }?.startsAt
                else api.booking(visit.id).takeIf { it.state == "booked" }?.startsAt
            }
        } ?: return
        if (version != session.version) return
        if (answer is Load.Ready || answer is Load.Failed && answer.error in setOf(LoadError.MISSING, LoadError.SIGN_IN)) {
            val time = (answer as? Load.Ready)?.data
            edit { list -> list.mapNotNull { if (it.id != visit.id) it else time?.let { start -> it.copy(startsAt = start) } } }
        }
    }

    @Synchronized
    private fun edit(change: (List<Visit>) -> List<Visit>) {
        val now = Instant.now()
        val next = change(mutableAll.value).filter { (it.start ?: now) > now.minus(Duration.ofDays(1)) }.sortedBy { it.start }
        if (next == mutableAll.value) return
        mutableAll.value = next
        write(json.encodeToString(next))
        planNext(now)
    }

    private companion object {
        val json = Json { ignoreUnknownKeys = true }

        /** Milliseconds. Android gives a reminder ten seconds for everything. */
        const val ANSWER_WITHIN = 5_000L
    }
}
