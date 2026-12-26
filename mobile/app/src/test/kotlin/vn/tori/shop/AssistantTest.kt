package vn.tori.shop

import mockwebserver3.MockResponse
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import vn.tori.shop.data.api.LoadError
import vn.tori.shop.feature.assistant.AssistantViewModel
import vn.tori.shop.feature.assistant.Turn

class AssistantTest {
    @get:Rule
    val shop = FakeShop()

    private var added = 0
    private fun model() = AssistantViewModel(shop.api()) { added++ }

    private val trek = """{"slug":"trek-fx","kind":"bike","category":"city","name":"Trek FX","poster_path":null,"from_price_vnd":15000000,"available":3}"""
    private val bell = """{"slug":"bell","kind":"accessory","category":"bell","name":"Bell","poster_path":null,"from_price_vnd":null,"available":null,"specs":{"a":1}}"""

    /** Each pair is the name of an event and its JSON. */
    private fun stream(vararg events: Pair<String, String>): MockResponse =
        MockResponse.Builder().setHeader("Content-Type", "text/event-stream")
            .body(": ping\n\n" + events.joinToString("") { (name, data) -> "event: $name\ndata: $data\n\n" }).build()

    private fun done(vararg slugs: String) =
        "done" to """{"mode":"model","product_ids":[${slugs.joinToString { "\"$it\"" }}],"sources":[],"turn_id":"t1"}"""

    private fun AssistantViewModel.answer(question: String, viewing: String? = null): Turn {
        ask(question, "vi", viewing)
        return state.await { it.turns.lastOrNull()?.asking == false }.turns.last()
    }

    private fun answers(answer: () -> MockResponse) {
        shop.answers["POST /api/chat/stream"] = answer
    }

    @Test
    fun `an answer comes with its products, and the next question carries them along`() {
        answers {
            stream(
                "status" to """{"stage":"thinking"}""",
                "text" to "\"Có hai chiếc:\\n\"", "text" to "\"- Trek FX.\"", "text" to "\"Bạn thử nhé.\"",
                "cards" to """{"items":[$trek,$bell],"comparison":false}""",
                "something new" to "1",
                done("trek-fx", "bell"),
            )
        }
        val model = model()
        val turn = model.answer("  Xe nào rẻ? ", viewing = "giant")
        assertEquals("Xe nào rẻ?", turn.question)
        assertEquals("Có hai chiếc:\n- Trek FX. Bạn thử nhé.", turn.text)
        assertEquals(listOf("trek-fx", "bell"), turn.cards.map { it.slug })
        assertNull(turn.notice ?: turn.error)
        model.answer("Còn cỡ M?")
        assertEquals(
            listOf(
                """POST /api/chat/stream {"message":"Xe nào rẻ?","locale":"vi","product_ids":["giant"],"viewing":"giant"}""",
                """POST /api/chat/stream {"message":"Còn cỡ M?","locale":"vi","product_ids":["trek-fx","bell"]}""",
            ),
            shop.asked,
        )
    }

    @Test
    fun `an assistant that is off gives the shop's stored answer and says why`() {
        answers {
            stream(
                "notice" to """{"code":"no_model"}""", "text" to "\"Đổi trả trong 7 ngày.\"",
                "cards" to """{"items":[],"comparison":false}""", done(),
            )
        }
        val turn = model().answer("Đổi trả?")
        assertEquals("no_model", turn.notice)
        assertEquals("Đổi trả trong 7 ngày.", turn.text)
        assertFalse(turn.cut)
    }

    @Test
    fun `a notice in the middle of an answer marks it as cut and takes the products away`() {
        answers {
            stream(
                "text" to "\"Chiếc rẻ nhất\"", "cards" to """{"items":[$trek],"comparison":true}""",
                "notice" to """{"code":"timeout"}""", "cards" to """{"items":[],"comparison":false}""", done(),
            )
        }
        val turn = model().answer("Rẻ nhất?")
        assertTrue(turn.cut && turn.cards.isEmpty())
    }

    @Test
    fun `too many questions, a broken stream and no connection are told apart, and asking again replaces the failure`() {
        val model = model()
        answers { shop.reply("{}", 429) }
        assertEquals(LoadError.BUSY, model.answer("a").error)
        answers { stream("text" to "\"Một nửa\"") }
        val half = model.answer("b")
        assertTrue(half.cut && half.error != null)
        answers { stream("error" to "{}") }
        assertEquals(LoadError.OFFLINE, model.answer("b").error)
        answers { stream("cards" to "[]") }
        assertEquals(LoadError.SERVER, model.answer("b").error)
        answers { stream("text" to "\"Xong\"", done()) }
        model.answer("b")
        assertEquals(listOf("a", "b"), model.state.value.turns.map { it.question })
        assertNull(model.state.value.turns.last().error)
    }

    @Test
    fun `only the first 640 letters are sent, blanks are not, and a second question waits for the first answer`() {
        answers { stream(done()) }
        val model = model()
        model.ask("  ", "vi")
        assertTrue(model.state.value.turns.isEmpty())
        assertEquals(640, model.answer("x".repeat(700)).question.length)
        answers { MockResponse.Builder().headersDelay(1, java.util.concurrent.TimeUnit.MINUTES).build() }
        model.ask("one", "vi")
        model.ask("two", "vi")
        assertEquals("one", model.state.value.turns.last().question)
    }

    @Test
    fun `the cart changes only after the visitor confirms`() {
        val offer = """{"id":"p1","sku":"SC-1","name":"Trek FX","options":{"size":"M"},"unit_vnd":15000000,"quantity":1,"previous_quantity":1,"expires_at":"2026-12-28T03:00:00Z"}"""
        answers { stream("text" to "\"Bấm nút nhé.\"", "proposal" to offer, "notice" to """{"code":"handover","reason":"product"}""", done()) }
        val model = model()
        val turn = model.answer("Thêm cỡ M vào giỏ")
        assertEquals("SC-1", turn.offer?.sku)
        assertTrue(turn.staff && turn.notice == null)
        assertEquals(0, added)
        shop.answers["POST /api/chat/proposals/p1/confirm"] = { shop.refuse("cart_changed") }
        model.confirm(turn)
        assertEquals(false, model.state.await { it.turns.last().inCart != null }.turns.last().inCart)
        assertNull(model.state.value.turns.last().offer)
        shop.answers["POST /api/chat/proposals/p1/confirm"] = { shop.reply("""{"revision":4}""") }
        val again = model.answer("Thêm lại")
        model.confirm(again)
        assertEquals(true, model.state.await { it.turns.last().inCart != null }.turns.last().inCart)
        assertEquals(1, added)
        assertEquals("""POST /api/chat/proposals/p1/confirm {"confirmed":true}""", shop.asked.last())
    }

    @Test
    fun `a new chat is forgotten here and in the shop, and a sign-out forgets it here`() {
        answers { stream("text" to "\"Chào bạn\"", done("trek-fx")) }
        shop.answers["DELETE /api/chat/history"] = { shop.reply(code = 204) }
        val model = model()
        model.answer("Chào")
        model.restart()
        assertTrue(model.state.value.turns.isEmpty())
        model.answer("Lại nào")
        assertFalse("trek-fx" in shop.asked.last())
        model.clear()
        assertTrue(model.state.value.turns.isEmpty())
        assertEquals(1, shop.asked.count { it == "DELETE /api/chat/history" })
    }
}
