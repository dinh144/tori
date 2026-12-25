package vn.tori.shop

import android.app.Application
import android.content.Context
import androidx.core.app.NotificationManagerCompat
import vn.tori.shop.data.Visits
import vn.tori.shop.data.api.ToriApi
import vn.tori.shop.data.api.WebCookies
import vn.tori.shop.data.api.toriApi
import vn.tori.shop.feature.visit.setAlarm

class App : Application() {
    val api: ToriApi by lazy { toriApi(BuildConfig.ORIGIN, WebCookies()) }

    private val kept by lazy { getSharedPreferences("visits", Context.MODE_PRIVATE) }

    /** Whose visits these are after a sign-in; see AccountViewModel. */
    var owner: String?
        get() = kept.getString("owner", null)
        set(value) = kept.edit().putString("owner", value).apply()

    val visits: Visits by lazy {
        Visits({ kept.getString("all", null) }, { kept.edit().putString("all", it).apply() }, { setAlarm(this, it) })
    }

    /** Somebody signed out: their visits go, and the reminders already shown with them. */
    fun forgetVisits() {
        visits.clear()
        NotificationManagerCompat.from(this).cancelAll()
    }

    override fun onCreate() {
        super.onCreate()
        // Android drops the alarms of an app that was stopped by force.
        visits.planNext()
    }
}
