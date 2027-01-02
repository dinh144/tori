package vn.tori.shop.feature.visit

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import vn.tori.shop.data.Visits
import vn.tori.shop.data.api.Booking
import vn.tori.shop.data.api.FreeTimes
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.Store
import vn.tori.shop.data.api.TestRideAsk
import vn.tori.shop.data.api.TestRideBike
import vn.tori.shop.data.api.ToriApi
import vn.tori.shop.data.api.data
import vn.tori.shop.data.api.load
import vn.tori.shop.ui.common.shopToday
import java.time.LocalDate
import java.util.UUID

data class TestRideState(
    val days: List<LocalDate>,
    /** The sizes and colours of one bike that stand in a store today. */
    val bikes: Load<List<TestRideBike>> = Load.Loading,
    val stores: List<Store> = emptyList(),
    val bike: TestRideBike? = null,
    val needsBikeChoice: Boolean = false,
    val day: LocalDate = days.first(),
    val times: Load<FreeTimes> = Load.Loading,
    val time: String? = null,
    val contact: String = "",
    val busy: Boolean = false,
    val problem: Load.Failed? = null,
    val booked: Booking? = null,
)

/** The steps of TestRide in frontend/src/workshop.tsx: a bike in a store, a day, a time, and how to reach the visitor. */
class TestRideViewModel(
    private val api: ToriApi,
    private val visits: Visits,
    private val slug: String,
    /** The size and colour the customer looked at. */
    private val sku: String?,
    private val today: () -> LocalDate = ::shopToday,
) : ViewModel() {
    private val mutableState = MutableStateFlow(TestRideState(days = availableDays()))
    val state: StateFlow<TestRideState> = mutableState.asStateFlow()

    private var timesJob: Job? = null
    private var bikesJob: Job? = null

    /** The visitor chose the day; keep it as long as it is still offered. */
    private var picked = false

    /** The last try. The same wishes keep their key, so sending them again never books twice. */
    private var sent: Pair<List<Any>, String>? = null
    private var bookingAttempt = 0L

    init {
        visits.session.onChange(viewModelScope) {
            sent = null
            mutableState.update { it.copy(booked = null, busy = false, problem = null, contact = "", time = null) }
        }
        refresh()
    }

    fun refresh() {
        updateDays()
        bikesJob?.cancel()
        timesJob?.cancel()
        mutableState.update { it.copy(bikes = Load.Loading, times = Load.Loading, time = null) }
        bikesJob = viewModelScope.launch {
            val stores = load { api.stores() }
            val bikes = if (stores is Load.Failed) stores else load { api.testRideBikes(slug) }
            mutableState.update { old ->
                val list = bikes.data.orEmpty()
                val previous = old.bike
                val preferredSku = previous?.sku ?: sku
                val bike = list.find { it.sku == preferredSku && it.storeId == previous?.storeId }
                    ?: list.find { it.storeId == previous?.storeId }
                    ?: list.find { it.sku == preferredSku }
                    ?: list.firstOrNull()
                val needsChoice = (previous != null && old.needsBikeChoice) || (preferredSku != null && bike?.sku != preferredSku)
                old.copy(bikes = bikes, stores = stores.data.orEmpty(), bike = bike, needsBikeChoice = needsChoice)
            }
            loadTimes()
        }
    }

    fun resume() {
        if (updateDays() && state.value.bikes is Load.Ready) loadTimes()
    }

    private fun availableDays() = today().let { first -> List(DAYS) { first.plusDays(it.toLong()) } }

    private fun updateDays(): Boolean {
        val days = availableDays()
        val old = state.value
        if (old.days == days) return false
        picked = picked && old.day in days
        mutableState.update { it.copy(days = days, day = if (picked) it.day else days.first(), time = null, times = Load.Loading) }
        return true
    }

    /** The same size and colour there, if that store has it. */
    fun chooseStore(id: Int) {
        val now = state.value
        if (now.busy || id == now.bike?.storeId) return
        val here = now.bikes.data.orEmpty().filter { it.storeId == id }
        val bike = here.find { it.sku == now.bike?.sku } ?: here.firstOrNull() ?: return
        val needsChoice = now.needsBikeChoice || bike.sku != now.bike?.sku
        selectBike(bike, needsChoice)
        loadTimes()
    }

    fun chooseBike(bike: TestRideBike) {
        val now = state.value
        if (now.busy || bike.storeId != now.bike?.storeId || bike !in now.bikes.data.orEmpty()) return
        if (bike == now.bike && !now.needsBikeChoice) return
        // The returned slots are shared across variants at this store, but the visitor must choose a time again.
        selectBike(bike, needsChoice = false)
    }

    private fun selectBike(bike: TestRideBike, needsChoice: Boolean) = mutableState.update {
        it.copy(
            bike = bike,
            needsBikeChoice = needsChoice,
            time = null,
            times = if (bike.storeId == it.bike?.storeId) it.times else Load.Loading,
            problem = null,
        )
    }

    fun chooseDay(day: LocalDate) {
        if (state.value.busy || day !in state.value.days) return
        picked = true
        mutableState.update { it.copy(day = day, time = null, times = Load.Loading, problem = null) }
        loadTimes()
    }

    fun chooseTime(time: String) = mutableState.update {
        if (it.busy || it.needsBikeChoice || time !in it.times.data?.startsAt.orEmpty()) it
        else it.copy(time = time, problem = null)
    }

    fun updateContact(text: String) = mutableState.update { it.copy(contact = text.take(254)) }

    /** As on the website: until the visitor picks a day, the first one with a free time, or the first day when none has. */
    fun loadTimes() {
        updateDays()
        val storeId = state.value.bike?.storeId ?: return
        timesJob?.cancel()
        mutableState.update { it.copy(times = Load.Loading, time = null) }
        timesJob = viewModelScope.launch {
            suspend fun ask(day: LocalDate) = day to load { api.freeTimes(storeId, day.toString(), "test-ride") }
            val days = if (picked) listOf(state.value.day) else state.value.days
            val first = ask(days.first())
            var found = first
            for (day in days.drop(1)) {
                if (found.second.data?.startsAt?.isEmpty() != true) break
                found = ask(day)
            }
            if (found.second.data?.startsAt?.isEmpty() == true) found = first
            mutableState.update { it.copy(day = found.first, times = found.second) }
        }
    }

    fun book(contact: String) {
        val now = state.value
        val bike = now.bike ?: return
        val time = now.time ?: return
        val times = now.times.data ?: return
        if (now.busy || now.needsBikeChoice || time !in times.startsAt || contact.isBlank()) return
        val revision = times.serviceRevision
        val version = visits.session.version
        val retention = visits.sessionVersion
        val wishes = listOf(contact, bike.storeId, time, revision, bike.variantId, retention)
        val key = sent?.takeIf { it.first == wishes }?.second ?: UUID.randomUUID().toString()
        sent = wishes to key
        val attempt = ++bookingAttempt
        mutableState.update { it.copy(busy = true, problem = null) }
        viewModelScope.launch {
            val answer = visits.book(api, version, retention) {
                api.bookTestRide(key, TestRideAsk(contact, bike.storeId, time, revision, bike.variantId))
            } ?: return@launch
            if (attempt != bookingAttempt) return@launch
            mutableState.update { it.copy(busy = false, booked = answer.data, problem = answer as? Load.Failed) }
            when ((answer as? Load.Failed)?.code) {
                "workshop_unavailable", "service_changed" -> loadTimes()
                "test_ride_unavailable" -> refresh()
            }
        }
    }

    private companion object {
        /** shortcut: two weeks of days as buttons; a calendar once the shop opens its book further ahead. */
        const val DAYS = 14
    }
}
