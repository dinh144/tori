package vn.tori.shop

import android.app.Application
import android.content.Context
import vn.tori.shop.data.Visits
import vn.tori.shop.data.api.ToriApi
import vn.tori.shop.data.api.WebCookies
import vn.tori.shop.data.api.toriApi
import vn.tori.shop.feature.visit.setAlarm

class App : Application() {
    val api: ToriApi by lazy { toriApi(BuildConfig.ORIGIN, WebCookies()) }

    val visits: Visits by lazy {
        val kept = getSharedPreferences("visits", Context.MODE_PRIVATE)
        Visits({ kept.getString("all", null) }, { kept.edit().putString("all", it).apply() }, { setAlarm(this, it) })
    }

    override fun onCreate() {
        super.onCreate()
        // Android drops the alarms of an app that was stopped by force.
        visits.planNext()
    }
}
