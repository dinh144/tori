package vn.tori.shop.feature.workshop

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import vn.tori.shop.data.Visits
import vn.tori.shop.data.api.AssessmentAsk
import vn.tori.shop.data.api.Booking
import vn.tori.shop.data.api.FaultProblem
import vn.tori.shop.data.api.FreeTimes
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.Service
import vn.tori.shop.data.api.Services
import vn.tori.shop.data.api.ToriApi
import vn.tori.shop.data.api.WorkshopStore
import vn.tori.shop.data.api.data
import vn.tori.shop.data.api.load
import vn.tori.shop.feature.cart.CartViewModel
import vn.tori.shop.ui.common.shopToday
import java.time.LocalDate
import java.util.UUID

private const val REPAIR_ASSESSMENT = "repair-assessment"

private fun Service.bookableInWorkshop() = active && (!assessment || code == REPAIR_ASSESSMENT)

data class WorkshopState(
    val days: List<LocalDate>,
    val catalogue: Load<Services> = Load.Loading,
    val selectedService: Service? = null,
    val selectedStoreId: Int? = null,
    val day: LocalDate = days.first(),
    val times: Load<FreeTimes> = Load.Loading,
    val time: String? = null,
    val faultWords: String = "",
    val contact: String = "",
    val suggestionBusy: Boolean = false,
    val suggestedCode: String? = null,
    val suggestionReplied: Boolean? = null,
    val busy: Boolean = false,
    val problem: Load.Failed? = null,
    val booked: Booking? = null,
    val addedToCart: Boolean = false,
) {
    val services: List<Service> get() = catalogue.data?.services.orEmpty().filter { it.bookableInWorkshop() }
    val stores: List<WorkshopStore> get() = catalogue.data?.stores.orEmpty()
    val unsafe: Boolean get() = unsafeToRide(faultWords)
}

class WorkshopViewModel(
    private val api: ToriApi,
    private val visits: Visits,
    private val today: () -> LocalDate = ::shopToday,
) : ViewModel() {
    private val mutableState = MutableStateFlow(WorkshopState(days = availableDays()))
    val state: StateFlow<WorkshopState> = mutableState.asStateFlow()

    private var timesJob: Job? = null
    private var suggestJob: Job? = null
    private var suggestToken = 0
    private var picked = false
    private var sent: Pair<List<Any>, String>? = null
    private var bookingAttempt = 0L

    init {
        visits.session.onChange(viewModelScope) {
            sent = null
            updateFaultWords("")
            mutableState.update { it.copy(booked = null, busy = false, problem = null, addedToCart = false, contact = "", time = null) }
        }
        refresh()
    }

    fun refresh() {
        updateDays()
        timesJob?.cancel()
        mutableState.update { it.copy(catalogue = Load.Loading, times = Load.Loading, time = null, problem = null) }
        viewModelScope.launch {
            val loaded = load { api.services() }
            mutableState.update { old ->
                val services = loaded.data?.services.orEmpty().filter { it.bookableInWorkshop() }
                val stores = loaded.data?.stores.orEmpty()
                val service = services.find { it.code == old.selectedService?.code }
                val storeId = stores.find { it.id == old.selectedStoreId }?.id ?: stores.firstOrNull()?.id
                old.copy(catalogue = loaded, selectedService = service, selectedStoreId = storeId)
            }
            loadTimes()
        }
    }

    fun resume() {
        if (updateDays() && state.value.catalogue is Load.Ready) loadTimes()
    }

    private fun availableDays() = today().let { first -> List(DAYS) { first.plusDays(it.toLong()) } }

    private fun updateDays(): Boolean {
        val days = availableDays()
        val old = state.value
        if (old.days == days) return false
        picked = picked && old.day in days
        mutableState.update {
            it.copy(days = days, day = if (picked) it.day else days.first(), time = null, times = Load.Loading, addedToCart = false)
        }
        return true
    }

    fun chooseService(service: Service?) {
        val now = state.value
        val chosen = service?.let { input -> now.services.find { it.code == input.code } ?: return }
        if (now.busy || chosen?.code == now.selectedService?.code) return
        timesJob?.cancel()
        mutableState.update {
            it.copy(selectedService = chosen, times = Load.Loading, time = null, problem = null, addedToCart = false)
        }
        loadTimes()
    }

    fun chooseServiceByCode(code: String) {
        state.value.services.find { it.code == code }?.let(::chooseService)
    }

    fun chooseStore(storeId: Int) {
        if (storeId == state.value.selectedStoreId) return
        mutableState.update { it.copy(selectedStoreId = storeId, problem = null, addedToCart = false) }
        loadTimes()
    }

    fun chooseDay(day: LocalDate) {
        if (day !in state.value.days) return
        picked = true
        mutableState.update { it.copy(day = day, problem = null, addedToCart = false) }
        loadTimes()
    }

    fun chooseTime(time: String) {
        mutableState.update { it.copy(time = time, problem = null, addedToCart = false) }
    }

    fun updateFaultWords(words: String) {
        val trimmed = words.take(MAX_PROBLEM_LENGTH)
        suggestToken++
        suggestJob?.cancel()
        suggestJob = null
        mutableState.update {
            it.copy(
                faultWords = trimmed,
                suggestionBusy = false,
                suggestedCode = null,
                suggestionReplied = null,
            )
        }
    }

    fun suggestService() {
        val words = state.value.faultWords.trim()
        if (words.isEmpty() || unsafeToRide(words) || state.value.suggestionBusy) return
        val token = ++suggestToken
        suggestJob?.cancel()
        mutableState.update { it.copy(suggestionBusy = true, suggestedCode = null, suggestionReplied = null) }
        suggestJob = visits.session.launch(viewModelScope) {
            val answer = load { api.suggestService(FaultProblem(words)) }
            if (suggestToken != token) return@launch
            val matched = answer.data?.service?.takeIf { code -> state.value.services.any { it.code == code } }
            mutableState.update {
                it.copy(
                    suggestionBusy = false,
                    suggestedCode = matched,
                    suggestionReplied = answer.data?.answered ?: false,
                )
            }
        }
    }

    fun loadTimes() {
        updateDays()
        val service = state.value.selectedService ?: return
        val storeId = state.value.selectedStoreId ?: return
        timesJob?.cancel()
        mutableState.update { it.copy(times = Load.Loading, time = null, addedToCart = false) }
        timesJob = viewModelScope.launch {
            suspend fun ask(day: LocalDate) = day to load { api.freeTimes(storeId, day.toString(), service.code) }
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

    fun updateContact(text: String) = mutableState.update { it.copy(contact = text.take(254)) }

    fun bookAssessment(contact: String) {
        val now = state.value
        val service = now.selectedService?.takeIf { it.active && it.assessment && it.code == REPAIR_ASSESSMENT } ?: return
        val storeId = now.selectedStoreId ?: return
        val time = now.time ?: return
        val revision = now.times.data?.serviceRevision ?: service.revision
        if (now.busy) return
        val trimmedContact = contact.trim()
        if (trimmedContact.isEmpty()) return
        val version = visits.session.version
        val retention = visits.sessionVersion
        val wishes = listOf(trimmedContact, storeId, time, revision, service.code, retention)
        val key = sent?.takeIf { it.first == wishes }?.second ?: UUID.randomUUID().toString()
        sent = wishes to key
        val attempt = ++bookingAttempt
        mutableState.update { it.copy(busy = true, problem = null) }
        viewModelScope.launch {
            val answer = visits.book(api, version, retention) {
                api.bookAssessment(key, AssessmentAsk(trimmedContact, storeId, time, revision))
            } ?: return@launch
            if (attempt != bookingAttempt) return@launch
            mutableState.update { it.copy(busy = false, booked = answer.data, problem = answer as? Load.Failed) }
            when ((answer as? Load.Failed)?.code) {
                "workshop_unavailable", "service_changed" -> loadTimes()
                "service_unavailable" -> refresh()
            }
        }
    }

    fun addPaidService(cart: CartViewModel, onAdded: () -> Unit = {}) {
        if (cart.state.value.busy) return
        val now = state.value
        val service = now.selectedService?.takeIf { !it.assessment } ?: return
        val storeId = now.selectedStoreId ?: return
        val time = now.time ?: return
        mutableState.update { it.copy(problem = null, addedToCart = false) }
        cart.addService(storeId, time, service.code) {
            val current = state.value
            if (current.selectedService?.code == service.code && current.selectedStoreId == storeId && current.time == time) {
                mutableState.update { it.copy(addedToCart = true) }
                onAdded()
            }
        }
    }

    fun clearAddedNotice() = mutableState.update { it.copy(addedToCart = false) }

    fun clearBooked() = mutableState.update { it.copy(booked = null) }

    private companion object {
        const val DAYS = 14
        const val MAX_PROBLEM_LENGTH = 500
    }
}
