package vn.tori.shop

import kotlinx.coroutines.delay
import kotlinx.coroutines.runBlocking
import okhttp3.CookieJar
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import vn.tori.shop.data.api.AssistantClient
import vn.tori.shop.data.api.toriClient
import vn.tori.shop.feature.assistant.AssistantState
import vn.tori.shop.feature.assistant.AssistantViewModel
import vn.tori.shop.feature.assistant.ProposalOutcome
import vn.tori.shop.feature.assistant.RatingChoice
import vn.tori.shop.feature.assistant.TurnState
import java.io.BufferedInputStream
import java.io.IOException
import java.net.ServerSocket
import java.nio.charset.StandardCharsets
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import kotlin.concurrent.thread

class AssistantTest {
    @get:Rule
    val shop = FakeShop()

    private fun sse(vararg frames: Pair<String, String>): String =
        frames.joinToString("") { (event, data) -> "event: $event\ndata: $data\n\n" }

    private fun AssistantViewModel.settled(): AssistantState = state.await { !it.busy && it.turns.isNotEmpty() }

    @Test
    fun `streams status, text, cards, proposal, and done and remembers recent products`() {
        shop.answers["POST /api/chat/stream"] = {
            shop.reply(
                sse(
                    "status" to """{"stage":"reading","tool":"search_products"}""",
                    "text" to "\"Trek FX 2 Gen 4 có giá 19.900.000 ₫.\"",
                    "text" to "\"Xe hiện còn hàng.\"",
                    "cards" to """{"items":[{"slug":"trek-fx-2-gen-4","kind":"bike","category":"city","name":"Trek FX 2 Gen 4","poster_path":"/p.webp","from_price_vnd":19900000,"available":4}],"comparison":false}""",
                    "proposal" to """{"id":"p1","sku":"FX2-M-BLK","slug":"trek-fx-2-gen-4","name":"Trek FX 2 Gen 4","options":{"size":"M"},"unit_vnd":19900000,"quantity":1,"previous_quantity":0,"expires_at":"2026-12-30T00:00:00Z"}""",
                    "done" to """{"mode":"model","product_ids":["trek-fx-2-gen-4"],"sources":["Cửa hàng"],"turn_id":"t1"}""",
                ),
                200,
                "text/event-stream",
            )
        }
        shop.answers["POST /api/chat/proposals/p1/confirm"] = { shop.reply("""{"revision":2}""") }
        shop.answers["POST /api/chat/turns/t1/rating"] = { shop.reply(code = 204) }
        shop.answers["DELETE /api/chat/history"] = { shop.reply(code = 204) }

        val model = AssistantViewModel(shop.api(), shop.assistant())
        model.send("Xe đi làm dưới 20 triệu", "vi", viewing = "giant-escape-disc-2")
        val state = model.settled()
        val turn = state.turns.single()
        assertEquals(TurnState.DONE, turn.state)
        assertEquals("Trek FX 2 Gen 4 có giá 19.900.000 ₫. Xe hiện còn hàng.", turn.text)
        assertEquals(listOf("trek-fx-2-gen-4"), turn.cards.map { it.slug })
        assertEquals("FX2-M-BLK", turn.proposal?.sku)
        assertEquals("t1", turn.turnId)
        assertEquals(listOf("trek-fx-2-gen-4"), state.recentProducts)

        var cartRefreshed = false
        model.confirmProposal(turn.key, "p1") { cartRefreshed = true }
        val confirmed = model.state.await { it.confirmingKey == null && it.turns.single().proposalOutcome == ProposalOutcome.ADDED }
        assertTrue(cartRefreshed)
        assertNull(confirmed.turns.single().proposal)

        model.rate(turn.key, true)
        val rated = model.state.await { it.turns.single().rating == RatingChoice.HELPFUL }
        assertEquals(RatingChoice.HELPFUL, rated.turns.single().rating)

        model.send("Cỡ nào hợp?", "vi")
        model.state.await { !it.busy && it.turns.size == 2 }
        assertTrue(shop.asked.last().contains("\"product_ids\":[\"trek-fx-2-gen-4\"]"))

        model.reset()
        model.state.await { !it.historyClearing && !it.historyClearFailed && it.turns.isEmpty() }
    }

    @Test
    fun `new chat waits for deletion and refuses to send until a retry succeeds`() {
        val started = CountDownLatch(1)
        val release = CountDownLatch(1)
        shop.answers["DELETE /api/chat/history"] = {
            started.countDown()
            release.await(5, TimeUnit.SECONDS)
            shop.reply(code = 503)
        }
        val model = AssistantViewModel(shop.api(), shop.assistant())
        model.reset()
        try {
            assertTrue(started.await(5, TimeUnit.SECONDS))
            model.send("Before deletion", "en")
            assertTrue(model.state.value.turns.isEmpty())
        } finally {
            release.countDown()
        }
        model.state.await { it.historyClearFailed }
        model.send("After refusal", "en")
        assertTrue(model.state.value.turns.isEmpty())
        assertFalse(shop.asked.any { it.startsWith("POST /api/chat/stream") })

        shop.answers["DELETE /api/chat/history"] = { shop.reply(code = 204) }
        shop.answers["POST /api/chat/stream"] = {
            shop.reply(sse("done" to """{"mode":"model","product_ids":[],"sources":[],"turn_id":"new"}"""), contentType = "text/event-stream")
        }
        model.reset()
        model.state.await { !it.historyClearing && !it.historyClearFailed }
        model.send("After deletion", "en")
        assertEquals("new", model.settled().turns.single().turnId)
        assertEquals(listOf("DELETE", "DELETE", "POST"), shop.asked.map { it.substringBefore(' ') })
    }

    @Test
    fun `handles fallback notice, handover, rate limit, and bot paused`() {
        shop.answers["POST /api/chat/stream"] = {
            shop.reply(
                sse(
                    "notice" to """{"code":"no_model"}""",
                    "text" to "\"Trả lời trong 7 ngày.\"",
                    "done" to """{"mode":"fallback","product_ids":[],"sources":["Chính sách đổi trả"],"turn_id":"t2","answer_matched":true}""",
                ),
                200,
                "text/event-stream",
            )
        }
        val model = AssistantViewModel(shop.api(), shop.assistant())
        model.send("Đổi trả thế nào?", "vi")
        val fallback = model.settled().turns.single()
        assertEquals(TurnState.DONE, fallback.state)
        assertEquals("no_model", fallback.noticeCode)
        assertNull(fallback.turnId)
        assertEquals("Trả lời trong 7 ngày.", fallback.text)

        shop.answers["POST /api/chat/stream"] = { shop.reply("""{"detail":"bot_paused"}""", 409) }
        model.send("Cần gặp nhân viên", "vi")
        val paused = model.state.await { !it.busy && it.turns.size == 2 }.turns.last()
        assertEquals(TurnState.FAILED, paused.state)
        assertEquals("bot_paused", paused.noticeCode)

        shop.answers["POST /api/chat/stream"] = { shop.reply("{}", 429) }
        model.send("Hỏi thêm", "vi")
        val limited = model.state.await { !it.busy && it.turns.size == 3 }.turns.last()
        assertEquals(TurnState.FAILED, limited.state)
        assertEquals("too_many", limited.noticeCode)
    }

    @Test
    fun `legacy fallback text and source are discarded without an explicit match`() {
        shop.answers["POST /api/chat/stream"] = {
            shop.reply(
                sse(
                    "notice" to """{"code":"no_model"}""",
                    "text" to "\"Trả góp tại cửa hàng.\"",
                    "done" to """{"mode":"fallback","sources":["Trả góp tại cửa hàng"],"turn_id":"old"}""",
                ),
                200,
                "text/event-stream",
            )
        }
        val model = AssistantViewModel(shop.api(), shop.assistant())
        model.send("Mua rồi đổi trả thế nào?", "vi")
        val turn = model.settled().turns.single()
        assertEquals(TurnState.FAILED, turn.state)
        assertEquals("", turn.text)
        assertTrue(turn.sources.isEmpty())
    }

    @Test
    fun `interrupted proposal cannot reach the cart`() {
        shop.answers["POST /api/chat/stream"] = {
            shop.reply(
                sse(
                    "text" to "\"I found a bike.\"",
                    "proposal" to """{"id":"p1","sku":"FX2","unit_vnd":19900000,"quantity":1,"expires_at":"2027-01-03T00:00:00Z"}""",
                ),
                200,
                "text/event-stream",
            )
        }
        val model = AssistantViewModel(shop.api(), shop.assistant())
        model.send("Add the bike", "en")
        val turn = model.settled().turns.single()
        assertTrue(turn.cut)
        assertTrue(turn.retryable)
        assertEquals("I found a bike.", turn.text)
        assertNull(turn.proposal)
        model.confirmProposal(turn.key, "p1")
        assertNull(model.state.value.confirmingKey)
        assertEquals(1, shop.asked.size)
    }

    private fun readHttpRequest(input: BufferedInputStream) {
        val headerBytes = ByteArray(8192)
        var headerLen = 0
        while (headerLen < headerBytes.size) {
            val b = input.read()
            if (b < 0) break
            headerBytes[headerLen++] = b.toByte()
            if (headerLen >= 4 &&
                headerBytes[headerLen - 4] == '\r'.code.toByte() &&
                headerBytes[headerLen - 3] == '\n'.code.toByte() &&
                headerBytes[headerLen - 2] == '\r'.code.toByte() &&
                headerBytes[headerLen - 1] == '\n'.code.toByte()
            ) {
                break
            }
        }
        val headers = String(headerBytes, 0, headerLen, StandardCharsets.US_ASCII)
        val contentLength = Regex("(?im)^Content-Length:\\s*(\\d+)")
            .find(headers)?.groupValues?.get(1)?.toIntOrNull() ?: 0
        var remaining = contentLength
        while (remaining > 0) {
            if (input.read() < 0) break
            remaining--
        }
    }

    @Test
    fun `stopping an open stream cancels OkHttp call and keeps turn STOPPED`() {
        val server = ServerSocket(0)
        val serverClosed = CountDownLatch(1)
        val worker = thread(isDaemon = true) {
            try {
                server.accept().use { socket ->
                    socket.soTimeout = 10_000
                    val input = BufferedInputStream(socket.getInputStream())
                    readHttpRequest(input)

                    val out = socket.getOutputStream()
                    val head = (
                        "HTTP/1.1 200 OK\r\n" +
                            "Content-Type: text/event-stream; charset=utf-8\r\n" +
                            "Transfer-Encoding: chunked\r\n" +
                            "Connection: close\r\n" +
                            "\r\n"
                        ).toByteArray(StandardCharsets.US_ASCII)
                    val frame = "event: text\ndata: \"Đang kiểm tra xe.\"\n\n".toByteArray(StandardCharsets.UTF_8)
                    val chunk = "${frame.size.toString(16)}\r\n".toByteArray(StandardCharsets.US_ASCII) +
                        frame +
                        "\r\n".toByteArray(StandardCharsets.US_ASCII)
                    out.write(head)
                    out.write(chunk)
                    out.flush()

                    try {
                        while (input.read() >= 0) {
                            // Hold open until call.cancel() closes the TCP socket.
                        }
                    } catch (_: IOException) {
                        // Client cancelled connection.
                    } finally {
                        serverClosed.countDown()
                    }
                }

                // Serve a follow-up request cleanly after the first stream was stopped.
                server.accept().use { socket ->
                    socket.soTimeout = 10_000
                    readHttpRequest(BufferedInputStream(socket.getInputStream()))
                    val sseBody = sse(
                        "text" to "\"Câu trả lời mới.\"",
                        "done" to """{"mode":"model","product_ids":[],"sources":[],"turn_id":"t4"}""",
                    ).toByteArray(StandardCharsets.UTF_8)
                    val reply = (
                        "HTTP/1.1 200 OK\r\n" +
                            "Content-Type: text/event-stream; charset=utf-8\r\n" +
                            "Content-Length: ${sseBody.size}\r\n" +
                            "Connection: close\r\n" +
                            "\r\n"
                        ).toByteArray(StandardCharsets.US_ASCII) + sseBody
                    socket.getOutputStream().apply {
                        write(reply)
                        flush()
                    }
                }
            } catch (_: IOException) {
                serverClosed.countDown()
            }
        }

        try {
            val origin = "http://127.0.0.1:${server.localPort}"
            val client = AssistantClient(origin, toriClient(origin, CookieJar.NO_COOKIES))
            val model = AssistantViewModel(shop.api(), client)

            model.send("Xe này nặng bao nhiêu?", "vi")
            val streaming = model.state.await { it.turns.singleOrNull()?.text == "Đang kiểm tra xe." }
            assertTrue(streaming.busy)
            assertEquals(TurnState.ASKING, streaming.turns.single().state)
            model.reset()
            assertEquals(streaming, model.state.value)

            model.stop()
            assertTrue(serverClosed.await(5, TimeUnit.SECONDS))
            runBlocking { delay(150) }

            val afterStop = model.state.value
            val stoppedTurn = afterStop.turns.single()
            assertFalse(afterStop.busy)
            assertEquals(TurnState.STOPPED, stoppedTurn.state)
            assertTrue(stoppedTurn.cut)
            assertNull(stoppedTurn.noticeCode)
            assertEquals("Đang kiểm tra xe.", stoppedTurn.text)

            model.send("Hỏi lại", "vi")
            val recovered = model.state.await { !it.busy && it.turns.size == 2 }
            assertEquals(TurnState.STOPPED, recovered.turns[0].state)
            assertEquals(TurnState.DONE, recovered.turns[1].state)
            assertEquals("Câu trả lời mới.", recovered.turns[1].text)
            assertEquals("t4", recovered.turns[1].turnId)
        } finally {
            server.close()
            worker.join(5_000)
        }
    }

    @Test
    fun `clearLocal wipes turns and recent products without deleting server chat history`() {
        shop.answers["POST /api/chat/stream"] = {
            shop.reply(
                sse(
                    "text" to "\"Đơn #1 của bạn đang giao.\"",
                    "done" to """{"mode":"model","product_ids":["trek-fx-2-gen-4"],"sources":["Đơn hàng"],"turn_id":"t3"}""",
                ),
                200,
                "text/event-stream",
            )
        }
        val model = AssistantViewModel(shop.api(), shop.assistant())
        model.send("Đơn của tôi đâu?", "vi")
        val ready = model.settled()
        assertEquals(1, ready.turns.size)
        assertEquals(listOf("trek-fx-2-gen-4"), ready.recentProducts)

        model.clearLocal()
        val cleared = model.state.value
        assertTrue(cleared.turns.isEmpty())
        assertTrue(cleared.recentProducts.isEmpty())
        assertFalse(cleared.busy)
        runBlocking { delay(100) }
        assertFalse(shop.asked.any { it.startsWith("DELETE /api/chat/history") })
    }

    @Test
    fun `failed history deletion survives restart and blocks sending until delete succeeds`() {
        var clearPending = false
        shop.answers["DELETE /api/chat/history"] = { shop.reply(code = 503) }

        val first = AssistantViewModel(shop.api(), shop.assistant(), { clearPending }, { clearPending = it })
        first.reset()
        first.state.await { it.historyClearFailed }
        assertTrue(clearPending)
        assertFalse(first.state.value.canSend)

        // Simulate process death while the server is still down: the new instance deletes first and blocks Send.
        val started = CountDownLatch(1)
        val release = CountDownLatch(1)
        shop.answers["DELETE /api/chat/history"] = {
            started.countDown()
            release.await(5, TimeUnit.SECONDS)
            shop.reply(code = 503)
        }
        val second = AssistantViewModel(shop.api(), shop.assistant(), { clearPending }, { clearPending = it })
        try {
            assertTrue(started.await(5, TimeUnit.SECONDS))
            assertFalse(second.state.value.canSend)
            second.send("During retry after start", "en")
            assertTrue(second.state.value.turns.isEmpty())
        } finally {
            release.countDown()
        }
        second.state.await { it.historyClearFailed }
        assertTrue(clearPending)
        assertFalse(second.state.value.canSend)
        second.send("Still blocked after failed retry", "en")
        assertTrue(second.state.value.turns.isEmpty())
        assertFalse(shop.asked.any { it.startsWith("POST /api/chat/stream") })

        // Simulate another restart once the server is reachable: DELETE runs before the first question.
        shop.asked.clear()
        shop.answers["DELETE /api/chat/history"] = { shop.reply(code = 204) }
        shop.answers["POST /api/chat/stream"] = {
            shop.reply(sse("done" to """{"mode":"model","product_ids":[],"sources":[],"turn_id":"after"}"""), contentType = "text/event-stream")
        }
        val third = AssistantViewModel(shop.api(), shop.assistant(), { clearPending }, { clearPending = it })
        third.state.await { !it.historyClearing && !it.historyClearFailed && it.canSend }
        assertFalse(clearPending)
        third.send("First question after start", "en")
        assertEquals("after", third.settled().turns.single().turnId)
        assertEquals(listOf("DELETE", "POST"), shop.asked.map { it.substringBefore(' ') })
    }
}
