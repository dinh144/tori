package vn.tori.shop

import androidx.lifecycle.SavedStateHandle
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Rule
import org.junit.Test
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.Session
import vn.tori.shop.feature.request.Ask
import vn.tori.shop.feature.request.Outcome
import vn.tori.shop.feature.request.RequestState
import vn.tori.shop.feature.request.RequestViewModel

class RequestTest {
    @get:Rule
    val shop = FakeShop()

    private fun warranty(unit: String, can: Boolean) =
        """{"unit_id":"$unit","name":"Bike","size":"M","received_at":null,"saved_with_order":true,"requests":[],"can_request":$can,
            "terms":[{"part":{"vi":"Khung","en":"Frame"},"term":"lifetime","ends_on":null},{"part":{"vi":"Phanh","en":"Brakes"},"term":24,"ends_on":"2028-01-01"}]}"""

    private val saved = SavedStateHandle()
    private val session = Session()

    private fun model(): RequestViewModel {
        shop.answers["GET /api/orders/o1"] = {
            shop.reply(orderJson(""","aftercare":{"return_units":[{"unit_id":"u1","cutoff_at":"2026-01-01T00:00:00Z","change_of_mind":false},
                {"unit_id":"u2","cutoff_at":"2099-01-01T00:00:00Z","change_of_mind":true}]}"""))
        }
        shop.answers["GET /api/orders/o1/warranty"] = { shop.reply("[${warranty("u1", true)},${warranty("u2", false)}]") }
        var count = 0
        shop.answers["POST /api/orders/o1/return-photos"] = { shop.reply("""{"id":"p${++count}"}""", 201) }
        shop.answers["POST /api/orders/o1/returns"] = { shop.reply("""{"claim_ids":["c1"]}""", 201) }
        shop.answers["POST /api/orders/o1/warranty-requests"] = { shop.reply("""{"request_id":"w1"}""", 201) }
        return RequestViewModel(shop.api(), "o1", saved, session) { if (it == "broken") null else it.encodeToByteArray() }.apply { settled() }
    }

    private fun RequestViewModel.settled(): RequestState = state.await { !it.busy && it.order !is Load.Loading }
    private fun posts() = shop.asked.filter { it.startsWith("POST") }
    private fun key(path: String) = shop.requests.filter { it.target.endsWith(path) }.map { it.headers["Idempotency-Key"] }

    @Test
    fun `each kind of request offers only the items the shop allows`() {
        val state = model().state.value
        assertEquals(listOf("u1"), state.units(Ask.WARRANTY))
        assertEquals(listOf("u1", "u2"), state.units(Ask.FAULTY))
        assertEquals(listOf("u2"), state.units(Ask.CHANGE_OF_MIND))
    }

    @Test
    fun `the words outlive the app until they are sent or the session changes`() {
        val first = model()
        first.choose(Ask.WARRANTY)
        first.updateText("The frame creaks")
        val again = model()
        assertEquals("The frame creaks", again.state.value.text)
        assertEquals(setOf("text"), saved.keys())

        again.choose(Ask.WARRANTY)
        val answer = shop.answers.getValue("POST /api/orders/o1/warranty-requests")
        shop.answers["POST /api/orders/o1/warranty-requests"] = { shop.reply("oops", 502) }
        again.send(again.state.value.text)
        assertEquals("The frame creaks", again.settled().text)
        shop.answers["POST /api/orders/o1/warranty-requests"] = answer
        again.send(again.state.value.text)
        assertEquals(Outcome.SENT to "", again.settled().let { it.outcome to it.text })
        assertEquals("", model().state.value.text)

        again.updateText("Another fault")
        session.advance()
        assertEquals("", again.state.value.text)
        assertEquals("", model().state.value.text)
    }

    @Test
    fun `a warranty request takes the only item by itself`() {
        val model = model()
        model.choose(Ask.WARRANTY)
        model.send(" The frame creaks ")
        val state = model.settled()
        assertEquals(Outcome.SENT, state.outcome)
        assertNull(state.ask)
        assertEquals(listOf("""POST /api/orders/o1/warranty-requests {"unit_id":"u1","fault":"The frame creaks"}"""), posts())
    }

    @Test
    fun `a faulty item goes with its photos, and with the order as the customer saw it`() {
        val model = model()
        model.choose(Ask.FAULTY)
        model.chooseUnit("u1")
        model.setPhotos(listOf("one", "two", "three", "four"))
        model.send("Cracked")
        assertEquals(Outcome.SENT, model.settled().outcome)
        assertEquals(
            listOf("one", "two", "three").map { "POST /api/orders/o1/return-photos $it" } +
                """POST /api/orders/o1/returns {"revision":4,"unit_ids":["u1"],"reason":"Cracked","issue":"faulty","photo_ids":["p1","p2","p3"]}""",
            posts(),
        )
    }

    @Test
    fun `after a lost answer the request goes again with its key and without its photos`() {
        val model = model()
        model.choose(Ask.FAULTY)
        model.chooseUnit("u1")
        model.setPhotos(listOf("one"))
        val answer = shop.answers.getValue("POST /api/orders/o1/returns")
        shop.answers["POST /api/orders/o1/returns"] = { shop.reply("oops", 502) }
        model.send("Cracked")
        val unsure = model.settled()
        assertEquals(Outcome.UNSURE to listOf("one"), unsure.outcome to unsure.photos)
        shop.answers["POST /api/orders/o1/returns"] = answer
        model.send("Cracked")
        assertEquals(Outcome.SENT, model.settled().outcome)
        assertEquals(1, posts().count { "return-photos" in it })
        assertEquals(1, key("/returns").toSet().size)
    }

    @Test
    fun `other words make another request`() {
        val model = model()
        shop.answers["POST /api/orders/o1/warranty-requests"] = { shop.reply("oops", 500) }
        model.choose(Ask.WARRANTY)
        model.send("One")
        model.settled()
        model.send("Two")
        model.settled()
        assertNotEquals(key("/warranty-requests")[0], key("/warranty-requests")[1])
    }

    @Test
    fun `a photo that cannot be used stops the request and says why`() {
        val model = model()
        model.choose(Ask.FAULTY)
        model.chooseUnit("u1")
        fun outcome(photo: String): Outcome? {
            model.setPhotos(listOf(photo))
            model.send("Cracked")
            return model.settled().outcome
        }
        assertEquals(Outcome.PHOTO_BAD, outcome("broken"))
        for ((status, wanted) in listOf(413 to Outcome.PHOTO_BAD, 422 to Outcome.PHOTO_BAD, 429 to Outcome.PHOTO_LIMIT, 503 to Outcome.PHOTO_FAILED)) {
            shop.answers["POST /api/orders/o1/return-photos"] = { shop.reply("{}", status) }
            assertEquals(wanted, outcome("one"))
        }
        assertEquals(0, posts().count { it.startsWith("POST /api/orders/o1/returns") })
    }

    @Test
    fun `a refused request shows the order as it is now`() {
        val model = model()
        model.choose(Ask.CHANGE_OF_MIND)
        shop.answers["POST /api/orders/o1/returns"] = { shop.refuse("order_changed") }
        shop.answers["GET /api/orders/o1"] = { shop.reply(orderJson()) }
        model.send("Too small")
        val state = model.settled()
        assertEquals(Outcome.REFUSED, state.outcome)
        assertEquals(emptyList<String>(), state.units(Ask.FAULTY))
    }

    @Test
    fun `opened again, the page asks anew and no longer speaks of the last request`() {
        val model = model()
        model.choose(Ask.WARRANTY)
        model.send("The frame creaks")
        assertEquals(Outcome.SENT, model.settled().outcome)
        shop.answers["GET /api/orders/o1"] = { shop.reply(orderJson(""""revision":9""")) }
        model.refresh()
        val state = model.settled()
        assertNull(state.outcome)
        assertEquals(9, (state.order as Load.Ready).data.revision)
    }
}
