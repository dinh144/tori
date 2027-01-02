package vn.tori.shop.feature.visit

import android.Manifest
import android.app.AlarmManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.selection.toggleable
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import androidx.core.app.NotificationChannelCompat
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import vn.tori.shop.App
import vn.tori.shop.MainActivity
import vn.tori.shop.R
import vn.tori.shop.data.Visit
import vn.tori.shop.data.Visits
import vn.tori.shop.ui.common.Problem
import vn.tori.shop.ui.common.Soft
import vn.tori.shop.ui.common.shopTime
import java.time.Instant

private const val CHANNEL = "visits"

/** Of the visit that a tapped reminder opens. */
const val EXTRA_VISIT = "visit"

/** The phone's own alarm, so no push service is needed. It may come some minutes late, which needs no special permission. */
fun setAlarm(context: Context, at: Instant?) {
    val alarms = context.getSystemService(AlarmManager::class.java)
    val ring = PendingIntent.getBroadcast(
        context, 0, Intent(context, ReminderReceiver::class.java), PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
    )
    if (at == null) alarms.cancel(ring) else alarms.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at.toEpochMilli(), ring)
}

/** Runs at the time of a reminder, and after a restart, which forgets alarms. */
class ReminderReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val app = context.applicationContext as App
        val work = goAsync()
        // Posting and clearing notifications both run on the main thread.
        CoroutineScope(Dispatchers.Main).launch {
            try {
                app.visits.remindNow(app.api) { showReminder(app, it) }
            } finally {
                work.finish()
            }
        }
    }
}

fun showReminder(context: Context, visit: Visit) {
    if (ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) return
    // Outside a page the app's own language has to be asked for.
    val words = ContextCompat.getContextForLanguage(context)
    val vi = words.getString(R.string.api_locale) == "vi"
    val open = Intent(context, MainActivity::class.java).putExtra(EXTRA_VISIT, visit.id)
        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP)
    val number = visit.id.hashCode()
    val tap = PendingIntent.getActivity(context, number, open, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
    val notifications = NotificationManagerCompat.from(context)
    notifications.createNotificationChannel(
        NotificationChannelCompat.Builder(CHANNEL, NotificationManagerCompat.IMPORTANCE_DEFAULT).setName(words.getString(R.string.visits)).build(),
    )
    notifications.notify(
        number,
        NotificationCompat.Builder(context, CHANNEL)
            .setSmallIcon(R.drawable.ic_bike)
            .setContentTitle(if (visit.pickup) words.getString(R.string.pickup) else if (vi) visit.title.vi else visit.title.en)
            .setContentText(listOf(shopTime(visit.startsAt, vi), if (vi) visit.store.vi else visit.store.en).filter(String::isNotEmpty).joinToString(" · "))
            .setContentIntent(tap)
            .addAction(0, words.getString(if (visit.pickup) R.string.order else R.string.order_visit), tap)
            .setAutoCancel(true)
            .build(),
    )
}

/** Asks for the permission only when somebody wants a reminder. Not shown when every reminder time is over. */
@Composable
fun ReminderSwitch(visits: Visits, visit: Visit) {
    val context = LocalContext.current
    val all by visits.all.collectAsStateWithLifecycle()
    LaunchedEffect(visit.startsAt) {
        // The shop's page may have moved it; what is kept about the store stays.
        visits.all.value.find { it.id == visit.id }?.let { visits.keep(it.copy(startsAt = visit.startsAt)) }
    }
    val on = all.any { it.id == visit.id && it.remind }
    if (!on && visit.copy(told = Instant.now().epochSecond).reminders.isEmpty()) return
    fun allowed() = NotificationManagerCompat.from(context).areNotificationsEnabled()
    var refused by rememberSaveable { mutableStateOf(false) }
    fun turnOn() {
        refused = !allowed()
        if (!refused) visits.remind(visit, on = true)
    }
    val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { turnOn() }
    Column {
        Row(
            Modifier.fillMaxWidth().toggleable(on, role = Role.Switch) { wanted ->
                when {
                    !wanted -> visits.remind(visit, on = false)
                    Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU && !allowed() -> ask.launch(Manifest.permission.POST_NOTIFICATIONS)
                    else -> turnOn()
                }
            },
            horizontalArrangement = Arrangement.spacedBy(16.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(Modifier.weight(1f)) {
                Text(stringResource(R.string.reminder))
                Soft(stringResource(R.string.reminder_note))
            }
            Switch(on, onCheckedChange = null)
        }
        if ((on || refused) && !allowed()) Problem(R.string.reminder_off)
    }
}
