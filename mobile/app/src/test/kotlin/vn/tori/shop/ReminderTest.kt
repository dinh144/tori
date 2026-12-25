package vn.tori.shop

import android.Manifest
import android.app.AlarmManager
import android.app.Application
import android.app.NotificationManager
import android.content.Intent
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import vn.tori.shop.data.Visit
import vn.tori.shop.data.api.Both
import vn.tori.shop.feature.visit.EXTRA_VISIT
import vn.tori.shop.feature.visit.ReminderReceiver
import vn.tori.shop.feature.visit.setAlarm
import vn.tori.shop.feature.visit.showReminder
import java.time.Instant

@RunWith(RobolectricTestRunner::class)
@Config(qualifiers = PHONE)
class ReminderTest {
    private val app: Application = RuntimeEnvironment.getApplication()
    private val alarms = shadowOf(app.getSystemService(AlarmManager::class.java))
    private val notifications = shadowOf(app.getSystemService(NotificationManager::class.java))
    private val visit = Visit("v1", false, Both("Thử xe: Xe phố", "Test ride: City"), Both("Hà Nội", "Hanoi"), "2026-12-28T03:00:00Z")

    @Test
    fun `there is one alarm, and none when nothing is left to say`() {
        setAlarm(app, Instant.ofEpochSecond(2_000_000_000))
        setAlarm(app, Instant.ofEpochSecond(1_900_000_000))
        val alarm = alarms.scheduledAlarms.single()
        assertEquals(1_900_000_000_000, alarm.triggerAtMs)
        assertEquals(ReminderReceiver::class.java.name, shadowOf(alarm.operation).savedIntent.component!!.className)
        setAlarm(app, null)
        assertEquals(0, alarms.scheduledAlarms.size)
    }

    @Test
    fun `a reminder says what, when and where, and opens the visit`() {
        shadowOf(app).grantPermissions(Manifest.permission.POST_NOTIFICATIONS)
        showReminder(app, visit)
        val shown = notifications.allNotifications.single()
        assertEquals("Test ride: City", shadowOf(shown).contentTitle.toString())
        assertEquals("Mon 28/12, 10:00 · Hanoi", shadowOf(shown).contentText.toString())
        assertEquals("v1", shadowOf(shown.contentIntent).savedIntent.getStringExtra(EXTRA_VISIT))
    }

    @Test
    fun `without the permission nothing is shown and nothing breaks`() {
        shadowOf(app).denyPermissions(Manifest.permission.POST_NOTIFICATIONS)
        showReminder(app, visit)
        assertEquals(0, notifications.allNotifications.size)
    }

    @Test
    fun `a restart of the phone reaches the reminders`() {
        val found = app.packageManager.queryBroadcastReceivers(Intent(Intent.ACTION_BOOT_COMPLETED).setPackage(app.packageName), 0)
        assertEquals(listOf(ReminderReceiver::class.java.name), found.map { it.activityInfo.name })
        assertNull(found.single().activityInfo.permission)
    }
}
