package vn.tori.shop

import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import kotlinx.coroutines.test.runTest
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.LoadError
import vn.tori.shop.data.api.data
import vn.tori.shop.feature.account.OrderState
import vn.tori.shop.feature.account.OrderViewModel
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/** An order as the server sends it; what [more] names again wins. */
fun orderJson(more: String = ""): String {
    val plain = """{"id":"o1","revision":4,"state":"kept","cancelled":false,"placed_at":null,"currency":"VND","total_minor":5,"payment_status":"paid","fee_minor":0,
        "cash":null,"pickup_store_id":null,"appointment":null,"can_book":false,"lines":[],"units":[],"shipments":[],"workshop":[],
        "refunds":[],"aftercare":{}}"""
    val changes = if (more.isEmpty()) emptyMap() else Json.parseToJsonElement("{${more.removePrefix(",")}}").jsonObject
    return JsonObject(Json.parseToJsonElement(plain).jsonObject + changes).toString()
}

class OrderTest {
    @get:Rule
    val shop = FakeShop()

    private fun loaded(): OrderViewModel {
        shop.answers["GET /api/orders/o1"] = { shop.reply(orderJson()) }
        return OrderViewModel(shop.api(), "o1").apply { refresh(); settled() }
    }

    private fun OrderViewModel.settled(): OrderState = state.await { !it.refreshing && it.order !is Load.Loading }

    @Test
    fun `an order stays on the page when the connection is lost`() {
        val model = loaded()
        assertNotNull(model.state.value.order.data)
        shop.close()
        model.refresh()
        val state = model.settled()
        assertNotNull(state.order.data)
        assertEquals(LoadError.OFFLINE, state.problem)
    }

    @Test
    fun `an order that is no longer this customer's leaves the page`() {
        val model = loaded()
        shop.answers["GET /api/orders/o1"] = { shop.reply("""{"detail":{"code":"order_not_found"}}""", 404) }
        model.refresh()
        assertEquals(LoadError.MISSING, (model.settled().order as Load.Failed).error)
    }

    private fun trips(status: String, state: String, failed: String? = null) = shop.reply(
        """{"server_time":"2026-12-25T03:00:00Z","deliveries":[{"shipment_id":"s1","status":"$status","delivered_at":null,"trip":{"attempt":1,
            "state":"$state","step":"on_way","steps":[{"step":"left","at":"2026-12-25T02:50:00Z"},{"step":"near","at":null}],
            "remaining_seconds":600,"failed_at":${failed?.let { "\"$it\"" }},"failed_reason":null}}]}""",
    )

    @Test
    fun `a parcel is followed until it is delivered, and then the order is asked again`() = runTest {
        val model = loaded()
        shop.answers["GET /api/orders/o1/trips"] = { trips("shipped", "moving") }
        val following = launch { model.follow() }
        model.state.first { it.deliveries != null }
        shop.answers["GET /api/orders/o1/trips"] = { shop.reply("oops", 502) }
        val late = model.state.first { it.deliveriesLate }
        assertEquals("moving", late.deliveries!!.deliveries.single().trip.state)
        shop.asked.clear()
        shop.answers["GET /api/orders/o1/trips"] = { trips("delivered", "delivered") }
        following.join()
        assertEquals(false, model.state.value.deliveriesLate)
        model.settled()
        assertTrue("GET /api/orders/o1" in shop.asked)
    }

    @Test
    fun `the store of an approved return is known without a pickup`() {
        shop.answers["GET /api/stores"] = { shop.reply("""[{"id":2,"code":"hn","name_vi":"Hà Nội","name_en":"Hanoi"}]""") }
        shop.answers["GET /api/orders/o1"] = {
            shop.reply(orderJson(""""aftercare":{"return_claims":[{"id":"c1","unit_id":"u1","status":"approved","requested_at":"2026-12-25T00:00:00Z"}]}"""))
        }
        val model = OrderViewModel(shop.api(), "o1").apply { refresh() }
        assertEquals(listOf(2), model.state.await { it.stores.isNotEmpty() }.stores.map { it.id })
    }

    @Test
    fun `a warranty 401 clears the order from the screen`() {
        shop.answers["GET /api/orders/o1"] = { shop.reply(orderJson()) }
        val release = CountDownLatch(1)
        shop.answers["GET /api/orders/o1/warranty"] = {
            release.await(5, TimeUnit.SECONDS)
            shop.refuse("customer_session_required", 401)
        }
        val model = OrderViewModel(shop.api(), "o1")
        try {
            model.refresh()
            assertNotNull(model.settled().order.data)
        } finally {
            release.countDown()
        }
        val refused = model.state.await { it.order is Load.Failed }
        assertEquals(LoadError.SIGN_IN, (refused.order as Load.Failed).error)
        assertNull(refused.order.data)
    }
}
