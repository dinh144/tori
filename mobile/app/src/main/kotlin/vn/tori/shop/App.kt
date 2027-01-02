package vn.tori.shop

import android.app.Application
import android.content.Context
import androidx.core.app.NotificationManagerCompat
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import vn.tori.shop.data.Visits
import vn.tori.shop.data.api.AssistantClient
import vn.tori.shop.data.api.ToriApi
import vn.tori.shop.data.api.WebCookies
import vn.tori.shop.data.api.toriApi
import vn.tori.shop.data.api.toriClient
import vn.tori.shop.feature.account.AccountViewModel
import vn.tori.shop.feature.assistant.AssistantViewModel
import vn.tori.shop.feature.cart.CartViewModel
import vn.tori.shop.feature.visit.setAlarm
import kotlin.reflect.KMutableProperty0

class App : Application() {
    private val scope = CoroutineScope(Dispatchers.Main)
    private val httpClient by lazy {
        toriClient(BuildConfig.ORIGIN, WebCookies(), visits.session) { version, code ->
            scope.launch {
                account.sessionExpired(version, code)
            }
        }
    }
    val api: ToriApi by lazy { toriApi(BuildConfig.ORIGIN, client = httpClient, session = visits.session) }
    val cart by lazy { CartViewModel(api, visits.session) }
    val assistant by lazy {
        AssistantViewModel(
            api, AssistantClient(BuildConfig.ORIGIN, httpClient, visits.session), { chatClearPending }, { chatClearPending = it },
            session = visits.session,
        ) {
            account.sessionExpired()
        }
    }
    val account: AccountViewModel by lazy {
        accountModel(api, ::owner, visits, cart, assistant) {
            NotificationManagerCompat.from(this).cancelAll()
        }
    }

    private val kept by lazy { getSharedPreferences("visits", Context.MODE_PRIVATE) }

    /** Whose visits these are after a sign-in; see AccountViewModel. */
    var owner: String?
        get() = kept.getString("owner", null)
        set(value) = kept.edit().putString("owner", value).apply()

    /** True while an older assistant chat still needs to be deleted on the server. */
    var chatClearPending: Boolean
        get() = kept.getBoolean("chat_clear_pending", false)
        set(value) = kept.edit().putBoolean("chat_clear_pending", value).apply()

    val visits: Visits by lazy {
        Visits({ kept.getString("all", null) }, { kept.edit().putString("all", it).apply() }, { setAlarm(this, it) })
    }

    override fun onCreate() {
        super.onCreate()
        // Android drops the alarms of an app that was stopped by force.
        visits.planNext()
    }
}

internal fun accountModel(
    api: ToriApi,
    owner: KMutableProperty0<String?>,
    visits: Visits,
    cart: CartViewModel,
    assistant: AssistantViewModel,
    onForget: () -> Unit = {},
) = AccountViewModel(
    api,
    owner,
    onSignOut = {
        visits.clear(advance = false)
        onForget()
    },
    session = visits.session,
    onSession = {
        assistant.clearLocal()
        cart.restart()
    },
).also { account ->
    visits.onBookingUnauthorized = account::sessionExpired
}
