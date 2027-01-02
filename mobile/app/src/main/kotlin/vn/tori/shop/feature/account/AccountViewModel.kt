package vn.tori.shop.feature.account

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
)

/**
 * [owner] is the address of who signed in last on this phone, kept when the app closes: a session can end meanwhile.
 * [onSession] runs after every sign-in and sign-out, because the cart then belongs to somebody else.
 */
class AccountViewModel(
    private val api: ToriApi,
    owner: KMutableProperty0<String?>,
    private val onSignOut: () -> Unit = {},
    private val onSession: () -> Unit,
) : ViewModel() {
    private var owner by owner
    private val mutableState = MutableStateFlow(AccountState())
    val state: StateFlow<AccountState> = mutableState.asStateFlow()

    private var job: Job? = null
    private var leavingTwoStep: Job? = null

    /** Called each time the page opens; what is shown stays until the answer is here. */
    fun refresh() {
        if (state.value.busy) return
        if (state.value.profile is Load.Failed) mutableState.update { it.copy(profile = Load.Loading) }
        if (state.value.orders is Load.Failed) mutableState.update { it.copy(orders = Load.Loading) }
        job?.cancel()
        job = viewModelScope.launch {
            val answer = load { api.me() }
            if (answer is Load.Failed && answer.error == LoadError.SIGN_IN) {
                // The same as a sign-out, unless nobody was signed in: a visitor keeps the visits.
                if (handOver(null)) onSession()
                mutableState.update { it.copy(profile = Load.Ready(null), orders = Load.Loading, recoveryCodesLeft = null) }
                return@launch
            }
            if (answer is Load.Failed && state.value.profile.data != null) {
                mutableState.update { it.copy(error = answer.error) }
                return@launch
            }
            if (answer is Load.Ready && handOver(answer.data.email)) {
                // Somebody else signed in on the shop's page inside the app.
                mutableState.value = AccountState()
                onSession()
            }
            mutableState.update { it.copy(profile = answer, error = null) }
            // The shop keeps no orders for its own staff.
            if (answer is Load.Ready && answer.data.role == "customer") {
                val orders = load { api.orders() }
                mutableState.update {
                    if (orders is Load.Failed && it.orders.data != null) it.copy(error = orders.error) else it.copy(orders = orders)
                }
            }
        }
    }

    /** The shop's page inside the app signed somebody out. */
    fun ended() {
        job?.cancel()
        mutableState.value = AccountState()
        onSignOut()
        owner = null
        onSession()
        refresh()
    }

    /** From now on this is the phone of [email], or of nobody. True when what the phone kept for the one before is gone. */
    private fun handOver(email: String?): Boolean {
        val other = owner != null && owner != email
        if (other) onSignOut()
        owner = email
        return other
    }

    fun signIn(email: String, password: String) {
        if (state.value.busy) return
        job?.cancel()
        mutableState.update { it.copy(busy = true, error = null) }
        job = viewModelScope.launch {
            leavingTwoStep?.join()
            when (val answer = load { api.signIn(Credentials(email, password)) }) {
                is Load.Failed -> mutableState.update { it.copy(busy = false, error = answer.error) }
                is Load.Ready -> {
                    val result = answer.data
                    when {
                        result.twoStepRequired == true -> mutableState.update {
                            it.copy(profile = Load.Ready(null), busy = false, twoStep = true)
                        }
                        result.email != null && result.role != null -> signedIn(Profile(result.email, result.role))
                        else -> mutableState.update { it.copy(busy = false, error = LoadError.SERVER) }
                    }
                }
                Load.Loading -> Unit
            }
        }
    }

    fun verifyTwoStep(code: String) = change(
        { api.verifyTwoStep(SignInCode(code)) },
    ) { signedIn(Profile(it.email, it.role), it.recoveryCodesLeft) }

    fun leaveTwoStep() {
        if (state.value.busy || !state.value.twoStep) return
        leavingTwoStep = viewModelScope.launch { load { api.signOut() } }
        mutableState.update {
            it.copy(twoStep = false, error = null, invalidCode = false, expiredCode = false)
        }
    }

    fun signOut() = change({ api.signOut() }) { signedIn(null) }

    private fun <T> change(work: suspend () -> T, done: (T) -> Unit) {
        if (state.value.busy) return
        job?.cancel()
        mutableState.update { it.copy(busy = true, error = null, invalidCode = false, expiredCode = false) }
        job = viewModelScope.launch {
            val answer = load(work)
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
        handOver(user?.email)
        onSession()
        mutableState.value = AccountState(profile = Load.Ready(user), recoveryCodesLeft = recoveryCodesLeft)
        refresh()
    }
}
