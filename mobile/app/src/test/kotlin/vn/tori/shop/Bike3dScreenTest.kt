package vn.tori.shop

import kotlinx.coroutines.runBlocking
import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.shadows.ShadowLog
import vn.tori.shop.feature.bike.loadBikeModel
import java.nio.charset.StandardCharsets
import java.util.concurrent.TimeUnit

@RunWith(RobolectricTestRunner::class)
class Bike3dScreenTest {
    @Test
    fun `signed model hands the decoder only bytes and never logs a failed download or parse with the token`() {
        MockWebServer().use { server ->
            server.start()
            server.enqueue(MockResponse.Builder().body("malformed GLB").build())
            server.enqueue(MockResponse.Builder().code(403).build())
            val url = server.url("/bike.glb?token=fixture-token").toString()
            val parsed = mutableListOf<String>()
            runBlocking {
                assertNull(loadBikeModel<String>(url) { bytes ->
                    parsed += StandardCharsets.UTF_8.decode(bytes).toString()
                    throw Exception("Could not parse $url")
                })
                assertNull(loadBikeModel(url) { "Unexpected model" })
                assertEquals(listOf("malformed GLB"), parsed)
                assertEquals(2, server.requestCount)
                assertEquals("/bike.glb?token=fixture-token", server.takeRequest(1, TimeUnit.SECONDS)?.target)
                val warnings = ShadowLog.getLogsForTag("Tori3d")
                assertEquals(2, warnings.size)
                assertFalse(ShadowLog.getLogs().any { "fixture-token" in it.msg.orEmpty() })
                warnings.forEach { assertNull(it.throwable) }
            }
        }
    }
}
