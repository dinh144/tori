package vn.tori.shop.feature.account

import androidx.compose.foundation.text.input.TextFieldState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import vn.tori.shop.data.api.AccountOrder
import vn.tori.shop.data.api.Credentials
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.LoadError
import vn.tori.shop.data.api.Profile
import vn.tori.shop.data.api.Session
import vn.tori.shop.data.api.SignInCode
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
    val twoStep: Boolean = false,
    val invalidCode: Boolean = false,
    val expiredCode: Boolean = false,
    val recoveryCodesLeft: Int? = null,
    val leavingTwoStep: Boolean = false,
) {
    val hidesPrivateContent: Boolean get() = twoStep || leavingTwoStep
}

/** What a visitor typed to sign in. Only in memory: saved state would write the password to disk. */
class SignInDraft {
    var email by mutableStateOf("")
    val password = TextFieldState()
}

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

    var draft by mutableStateOf(SignInDraft())
        private set

    private var job: Job? = null
    private var leavingTwoStep: Job? = null
    private var expiryCheck: Job? = null
    private var sessionStarted = false
    private var role: String? = null

    /** A new draft, because an emptied field could still undo to the password. */
    fun clearDraft() {
        draft = SignInDraft()
    }

    /** Called each time the page opens; what is shown stays until the answer is here. */
    fun refresh() {
        if (state.value.busy || state.value.hidesPrivateContent) return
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
        if (version != session.version || owner == null || state.value.hidesPrivateContent) return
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
        if (handOver(null)) changed()
        mutableState.update { AccountState(profile = Load.Ready(null), error = it.error) }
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
        clearDraft()
        session.advance(keepBookings)
        onSession()
    }

    /** Verify the cookie before revealing cached private content. */
    suspend fun verifyIdentity(): Load<Profile> = session.run {
        if (state.value.hidesPrivateContent) return@run Load.Failed(LoadError.SIGN_IN)
        val answer = load { api.me() }
        if (state.value.hidesPrivateContent) return@run Load.Failed(LoadError.SIGN_IN)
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

    fun signIn(email: String, password: String) {
        if (state.value.twoStep) return
        // The server trims and lowers the address itself.
        change({ api.signIn(Credentials(email, password)) }) { result ->
            when {
                result.twoStepRequired == true -> {
                    clearDraft()
                    mutableState.value = AccountState(profile = Load.Ready(null), twoStep = true)
                }
                result.email != null && result.role != null -> signedIn(Profile(result.email, result.role))
                else -> mutableState.update { it.copy(busy = false, error = LoadError.SERVER) }
            }
        }
    }

    fun verifyTwoStep(code: String) {
        if (!state.value.twoStep || state.value.expiredCode) return
        change({ api.verifyTwoStep(SignInCode(code)) }) {
            signedIn(Profile(it.email, it.role), it.recoveryCodesLeft)
        }
    }

    fun leaveTwoStep(clearCookies: () -> Unit = {}) {
        if (state.value.busy || !state.value.twoStep) return
        mutableState.value = AccountState(profile = Load.Ready(null), leavingTwoStep = true)
        leavingTwoStep = session.launch(viewModelScope) {
            if (load { api.signOut() } is Load.Failed) clearCookies()
            if (handOver(null)) changed()
            mutableState.update { it.copy(leavingTwoStep = false) }
        }
    }

    fun signOut() = change({ api.signOut() }) { signedIn(null) }

    private fun <T> change(work: suspend () -> T, done: (T) -> Unit) {
        if (state.value.busy) return
        job?.cancel()
        expiryCheck?.cancel()
        sessionStarted = false
        mutableState.update { it.copy(busy = true, error = null, invalidCode = false, expiredCode = false) }
        job = viewModelScope.launch {
            leavingTwoStep?.join()
            val answer = session.run { load(work) }
            if (answer is Load.Failed) {
                mutableState.update {
                    it.copy(
                        busy = false,
                        error = answer.error,
                        invalidCode = answer.code == "two_step_invalid",
                        expiredCode = answer.code == "two_step_expired",
                    )
                }
                return@launch
            }
            if (answer is Load.Ready) done(answer.data)
        }
    }

    private fun signedIn(user: Profile?, recoveryCodesLeft: Int? = null) {
        val fromGuest = owner == null && user != null
        handOver(user?.email)
        role = user?.role
        // Clear the old session before publishing the new profile.
        changed(keepBookings = fromGuest)
        mutableState.value = AccountState(profile = Load.Ready(user), recoveryCodesLeft = recoveryCodesLeft)
        refresh()
    }
}
