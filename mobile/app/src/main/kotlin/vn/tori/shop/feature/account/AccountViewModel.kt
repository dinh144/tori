package vn.tori.shop.feature.account

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import vn.tori.shop.data.api.AccountOrder
import vn.tori.shop.data.api.Credentials
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.LoadError
import vn.tori.shop.data.api.Session
import vn.tori.shop.data.api.Profile
import vn.tori.shop.data.api.ToriApi
import vn.tori.shop.data.api.data
import vn.tori.shop.data.api.load
import kotlin.reflect.KMutableProperty0

data class AccountState(
    /** Ready with null for a visitor who has not signed in. */
    val profile: Load<Profile?> = Load.Loading,
    val orders: Load<List<AccountOrder>> = Load.Loading,
    /** Signing in or out. */
    val busy: Boolean = false,
    /** Why the last sign-in, sign-out or refresh did not work. */
    val error: LoadError? = null,
    val email: String = "",
)

/**
 * [owner] is the address of who signed in last on this phone, kept when the app closes: a session can end meanwhile.
 * [onSession] runs after every sign-in and sign-out, because the cart then belongs to somebody else.
 */
class AccountViewModel(
    private val api: ToriApi,
    owner: KMutableProperty0<String?>,
    private val onSignOut: () -> Unit = {},
    val session: Session = Session(),
    private val onSession: () -> Unit,
) : ViewModel() {
    private var owner by owner
    private val mutableState = MutableStateFlow(AccountState())
    val state: StateFlow<AccountState> = mutableState.asStateFlow()

    private var job: Job? = null
    private var expiryCheck: Job? = null
    private var sessionStarted = false
    private var role: String? = null

    /** Called each time the page opens; what is shown stays until the answer is here. */
    fun refresh() {
        if (state.value.busy) return
        if (state.value.profile is Load.Failed) mutableState.update { it.copy(profile = Load.Loading) }
        if (state.value.orders is Load.Failed) mutableState.update { it.copy(orders = Load.Loading) }
        job?.cancel()
        job = session.launch(viewModelScope) {
            val answer = verifyIdentity()
            if (answer is Load.Failed && answer.error == LoadError.SIGN_IN) return@launch
            if (answer is Load.Failed && state.value.profile.data != null) {
                mutableState.update { it.copy(error = answer.error) }
                return@launch
            }
            mutableState.update { it.copy(profile = answer, error = null) }
            // The shop keeps no orders for its own staff.
            if (answer is Load.Ready && answer.data.role == "customer") {
                val orders = session.run { load { api.orders() } }
                if (orders is Load.Failed && orders.error == LoadError.SIGN_IN) {
                    endExpiredSession()
                    return@launch
                }
                mutableState.update {
                    if (orders is Load.Failed && it.orders.data != null) it.copy(error = orders.error) else it.copy(orders = orders)
                }
            }
        }
    }

    /** The shop's page inside the app signed somebody out. */
    fun ended() {
        job?.cancel()
        expiryCheck?.cancel()
        sessionStarted = false
        role = null
        mutableState.value = AccountState()
        owner = null
        onSignOut()
        changed()
        refresh()
    }

    /** The shop's page inside the app signed a visitor in. */
    fun started() {
        job?.cancel()
        expiryCheck?.cancel()
        sessionStarted = true
        mutableState.value = AccountState()
        changed(keepBookings = owner == null)
        refresh()
    }

    /** A customer endpoint can refuse an otherwise valid staff or admin session. */
    fun sessionExpired(version: Long = session.version, code: String? = null) {
        if (version != session.version || owner == null) return
        if (code == "customer_session_required" && role != "customer") {
            if (expiryCheck?.isActive != true) {
                expiryCheck = session.launch(viewModelScope) {
                    val answer = load { api.me() }
                    if (answer is Load.Failed && answer.error == LoadError.SIGN_IN) endExpiredSession()
                }
            }
            return
        }
        endExpiredSession()
    }

    private fun endExpiredSession() {
        job?.cancel()
        sessionStarted = false
        val switched = handOver(null)
        if (switched) changed()
        mutableState.update { AccountState(profile = Load.Ready(null), error = it.error, email = if (switched) "" else it.email) }
    }

    /** From now on this is the phone of [email], or of nobody. True when what the phone kept for the one before is gone. */
    private fun handOver(email: String?): Boolean {
        val other = owner != null && owner != email
        if (owner != email) expiryCheck?.cancel()
        owner = email
        if (other) onSignOut()
        if (email == null) role = null
        return other
    }

    private fun changed(keepBookings: Boolean = false) {
        session.advance(keepBookings)
        onSession()
    }

    /** Verify the cookie before revealing cached private content. */
    suspend fun verifyIdentity(): Load<Profile> = session.run {
        val answer = load { api.me() }
        when (answer) {
            is Load.Ready -> {
                val previous = owner
                val switched = handOver(answer.data.email)
                role = answer.data.role
                if (switched || (previous == null && !sessionStarted)) {
                    mutableState.value = AccountState()
                    changed(keepBookings = previous == null)
                }
                sessionStarted = false
            }
            is Load.Failed -> if (answer.error == LoadError.SIGN_IN) endExpiredSession()
            Load.Loading -> Unit
        }
        answer
    }

    fun updateEmail(text: String) = mutableState.update { it.copy(email = text.take(254)) }

    fun signIn(email: String, password: String) = change {
        // The server trims and lowers the address itself.
        api.signIn(Credentials(email, password))
    }

    fun signOut() = change {
        api.signOut()
        null
    }

    private fun change(work: suspend () -> Profile?) {
        if (state.value.busy) return
        job?.cancel()
        expiryCheck?.cancel()
        sessionStarted = false
        mutableState.update { it.copy(busy = true, error = null) }
        job = session.launch(viewModelScope) {
            val answer = load(work)
            if (answer is Load.Failed) {
                mutableState.update { it.copy(busy = false, error = answer.error) }
                return@launch
            }
            val fromGuest = owner == null && answer.data != null
            handOver(answer.data?.email)
            role = answer.data?.role
            // First, so that no page shows the new account beside the old cart.
            changed(keepBookings = fromGuest)
            mutableState.value = AccountState(profile = answer)
            refresh()
        }
    }
}
