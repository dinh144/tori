package vn.tori.shop

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.cancelAndJoin
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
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
import vn.tori.shop.feature.bike.modelHttp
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

    @Test
    fun `a model above the limit is not read, with or without its length`() = MockWebServer().use { server ->
        server.start()
        server.enqueue(MockResponse.Builder().body("12345").build())
        server.enqueue(MockResponse.Builder().chunkedBody("12345", 2).build())
        server.enqueue(MockResponse.Builder().chunkedBody("1234", 2).build())
        val url = server.url("/bike.glb").toString()
        runBlocking {
            assertNull(loadBikeModel(url, limit = 4) { "read" })
            assertNull(loadBikeModel(url, limit = 4) { "read" })
            assertEquals(4, loadBikeModel(url, limit = 4) { it.remaining() })
        }
    }

    @Test
    fun `leaving the page ends the download`() = MockWebServer().use { server ->
        server.start()
        server.enqueue(MockResponse.Builder().body("slow").bodyDelay(8, TimeUnit.SECONDS).build())
        runBlocking {
            val loading = launch(Dispatchers.IO) { loadBikeModel(server.url("/bike.glb").toString()) { "read" } }
            server.takeRequest()
            loading.cancelAndJoin()
            withTimeout(3_000) { while (modelHttp.dispatcher.runningCallsCount() > 0) delay(20) }
        }
    }
}
