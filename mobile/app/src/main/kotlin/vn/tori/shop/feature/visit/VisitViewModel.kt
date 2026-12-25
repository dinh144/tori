package vn.tori.shop.feature.visit

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import vn.tori.shop.data.Visits
import vn.tori.shop.data.api.Booking
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.LoadError
import vn.tori.shop.data.api.ToriApi
import vn.tori.shop.data.api.load
import vn.tori.shop.data.visitOf

class VisitViewModel(private val api: ToriApi, private val visits: Visits, private val id: String) : ViewModel() {
    private val mutableState = MutableStateFlow<Load<Booking>>(Load.Loading)
    val state: StateFlow<Load<Booking>> = mutableState.asStateFlow()

    private var job: Job? = null

    fun refresh() {
        job?.cancel()
        if (state.value is Load.Failed) mutableState.value = Load.Loading
        job = viewModelScope.launch {
            val answer = load { api.booking(id) }
            mutableState.value = answer
            // A visit that was moved or cancelled on the shop's page takes its reminder with it.
            val known = visits.all.value.find { it.id == id }
            if (known != null && (answer is Load.Ready || answer is Load.Failed && answer.error == LoadError.MISSING)) {
                if (answer is Load.Ready && answer.data.state == "booked") visits.keep(visitOf(answer.data)) else visits.forget(id)
            }
        }
    }
}
