package vn.tori.shop

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.shadows.ShadowLog
import vn.tori.shop.feature.bike.logModelLoadFailure

@RunWith(RobolectricTestRunner::class)
class Bike3dScreenTest {
    @Test
    fun `failed signed model only logs the address without its query or fragment`() {
        logModelLoadFailure("https://example.test/bike.glb?token=private#also-private")
        val log = ShadowLog.getLogsForTag("Tori3d").single()
        assertEquals("Could not load https://example.test/bike.glb", log.msg)
        assertNull(log.throwable)
    }
}
