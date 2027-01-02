package vn.tori.shop

import okhttp3.Cookie
import okhttp3.CookieJar
import okhttp3.HttpUrl
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Rule
import org.junit.Test
import vn.tori.shop.feature.cart.CartNotice
import vn.tori.shop.feature.cart.CartState
import vn.tori.shop.feature.cart.CartViewModel

class CartTest {
    @get:Rule
    val shop = FakeShop()

    private fun line(sku: String, quantity: Int) =
        """{"sku":"$sku","size":null,"finish":null,"options":{},"quantity":$quantity,"unit_vnd":100,"variant_revision":1,
            "stock":[{"store_id":1,"available":2,"revision":1},{"store_id":2,"available":3,"revision":1}]}"""

    private fun cart(revision: Int, vararg lines: String) =
        shop.reply("""{"checkout_id":"c1","revision":$revision,"server_time":"2026-12-25T00:00:00Z","lines":[${lines.joinToString()}]}""")

    private fun CartViewModel.settled(): CartState = state.await { !it.busy }

    private fun loaded(vararg lines: String): CartViewModel {
        shop.answers["GET /api/cart"] = { cart(1, *lines) }
        return CartViewModel(shop.api()).apply { refresh(); settled(); shop.asked.clear() }
    }

    @Test
    fun `adding sends one more than the cart has, with the cart's revision`() {
        val model = loaded(line("A", 1))
        shop.answers["PUT /api/cart/lines/A"] = { cart(2, line("A", 2)) }
        model.add("A")
        val state = model.settled()
        assertEquals(listOf("""PUT /api/cart/lines/A {"checkout_id":"c1","revision":1,"quantity":2}"""), shop.asked)
        assertEquals(2, state.cart!!.count)
        assertEquals(5, state.cart.lines.single().available)
        assertEquals("A" to null, state.adding to state.notice)
        // The server refuses every change that does not come from its own pages.
        assertEquals(shop.origin, shop.requests.last().headers["Origin"])
    }

    @Test
    fun `the first item is added without having seen the cart`() {
        shop.answers["GET /api/cart"] = { cart(1) }
        shop.answers["PUT /api/cart/lines/A"] = { cart(2, line("A", 1)) }
        val model = CartViewModel(shop.api())
        model.add("A")
        assertEquals(1, model.settled().cart!!.count)
        assertEquals(listOf("GET /api/cart", """PUT /api/cart/lines/A {"checkout_id":"c1","revision":1,"quantity":1}"""), shop.asked)
    }

    @Test
    fun `opening the cart checks the same checkout and uses the returned quantity for its badge`() {
        val model = loaded(line("A", 1))
        shop.answers["PUT /api/cart/lines/A"] = { cart(2, line("A", 2)) }
        model.add("A")
        assertEquals(2, model.settled().cart?.count)

        shop.answers["GET /api/cart"] = { cart(3, line("A", 3)) }
        model.refresh()
        val fresh = requireNotNull(model.settled().cart)
        assertEquals("c1", fresh.checkoutId)
        assertEquals("A" to 3, fresh.lines.single().let { it.sku to it.quantity })
        assertEquals(3, fresh.count)
        assertEquals("GET /api/cart", shop.asked.last())
    }

    @Test
    fun `a guest cart with a rejected cookie does not report an added item`() {
        val rejectsCookies = object : CookieJar {
            override fun saveFromResponse(url: HttpUrl, cookies: List<Cookie>) = Unit
            override fun loadForRequest(url: HttpUrl) = emptyList<Cookie>()
        }
        shop.answers["GET /api/cart"] = { cart(1) }
        shop.answers["PUT /api/cart/lines/A"] = {
            cart(2, line("A", 1)).newBuilder()
                .addHeader("Set-Cookie", "__Host-tori-guest=guest; Max-Age=600; Path=/; Secure; HttpOnly")
                .build()
        }
        val model = CartViewModel(shop.api(rejectsCookies))
        model.add("A")
        val state = model.settled()
        assertEquals("A", state.adding)
        assertEquals(CartNotice.COOKIE, state.notice)
        assertNull(state.cart)
    }

    @Test
    fun `none of an item removes it`() {
        val model = loaded(line("A", 1))
        shop.answers["DELETE /api/cart/lines/A"] = { cart(2) }
        model.setQuantity("A", 0)
        assertEquals(0, model.settled().cart!!.count)
        assertEquals(listOf("DELETE /api/cart/lines/A?checkout_id=c1&revision=1"), shop.asked)
    }

    @Test
    fun `a refused change says why and shows the cart as it is now`() {
        val model = loaded(line("A", 1))
        shop.answers["GET /api/cart"] = { cart(7, line("A", 3)) }
        for ((code, notice) in listOf(
            "cart_changed" to CartNotice.CHANGED, "stock_unavailable" to CartNotice.STOCK,
            "price_unverified" to CartNotice.PRICE, "cart_full" to CartNotice.FULL,
        )) {
            shop.answers["PUT /api/cart/lines/A"] = { shop.refuse(code) }
            model.setQuantity("A", 2)
            val state = model.settled()
            assertEquals(notice, state.notice)
            assertEquals(7, state.cart!!.revision)
        }
    }

    @Test
    fun `after a change that may have arrived the cart is unknown until it is asked again`() {
        val model = loaded(line("A", 1))
        shop.answers["PUT /api/cart/lines/A"] = { shop.reply("oops", 500) }
        model.setQuantity("A", 2)
        assertEquals(CartNotice.ERROR, model.settled().notice)
        assertNull(model.state.value.cart)
        model.refresh()
        assertEquals(1, model.settled().cart!!.count)
        assertNull(model.state.value.notice)
    }

    @Test
    fun `an expired session during refusal recovery hides the cart and asks for sign-in`() {
        val model = loaded(line("A", 1))
        shop.answers["PUT /api/cart/lines/A"] = { shop.refuse("cart_changed") }
        shop.answers["GET /api/cart"] = { shop.refuse("session_required", 401) }
        model.setQuantity("A", 2)
        val state = model.settled()
        assertNull(state.cart)
        assertEquals(CartNotice.SIGN_IN, state.notice)
    }

    @Test
    fun `an ended session and no connection are told apart`() {
        shop.answers["GET /api/cart"] = { shop.refuse("session_required", 401) }
        val model = CartViewModel(shop.api())
        model.refresh()
        assertEquals(CartNotice.SIGN_IN, model.settled().notice)
        shop.close()
        model.refresh()
        assertEquals(CartNotice.OFFLINE, model.settled().notice)
    }

    @Test
    fun `an eleventh of one item is not asked for`() {
        val model = loaded(line("A", 10))
        model.add("A")
        assertEquals(CartNotice.LIMIT, model.settled().notice)
        assertEquals(emptyList<String>(), shop.asked)
    }

    @Test
    fun `products are read page by page for the photos`() {
        fun card(slug: Int) =
            """{"kind":"tool","slug":"$slug","category":"t","category_name":"T","name":"N","brand":null,"poster_path":"/photos/$slug.webp",
                "from_price_vnd":1,"from_price_usd_minor":null,"price_converted":false,"sizes":[],"usd_rate":null,"available":1}"""
        val pages = mutableListOf(1..100, 101..102)
        shop.answers["GET /api/products"] = { shop.reply(pages.removeAt(0).joinToString(",", "[", "]", transform = ::card)) }
        val model = CartViewModel(shop.api())
        model.loadCards("en")
        assertEquals("/photos/102.webp", model.state.await { it.cards.isNotEmpty() }.cards.getValue("102").posterPath)
        model.loadCards("en")
        assertEquals(listOf("GET /api/products?locale=en&offset=0&limit=100", "GET /api/products?locale=en&offset=100&limit=100"), shop.asked)
    }

    @Test
    fun `a workshop service gets its name, not the shop's code`() {
        shop.answers["GET /api/services"] = {
            shop.reply("""{"services":[{"code":"quick-check","name_vi":"Kiểm tra nhanh","name_en":"Quick check"}],"stores":[]}""")
        }
        shop.answers["GET /api/cart"] = {
            shop.reply("""{"checkout_id":"c1","revision":1,"lines":[],"services":[{"id":"v1","service":"quick-check","store_id":1,"starts_at":"2026-12-28T03:00:00Z"}]}""")
        }
        val model = CartViewModel(shop.api()).apply { refresh() }
        assertEquals("Quick check", model.state.await { it.services.isNotEmpty() }.services["quick-check"]?.nameEn)
    }

    @Test
    fun `repeat paid appointment is not posted even after losing the first response`() {
        val time = "2099-01-02T03:00:00Z"
        val committed = """{"checkout_id":"c1","revision":2,"lines":[],"services":[{"id":"v1","service":"quick-check","store_id":1,"starts_at":"2099-01-02T10:00:00+07:00"}]}"""
        val model = loaded()
        shop.answers["POST /api/cart/services"] = { shop.reply(code = 502) }
        model.addService(1, time, "quick-check") { error("Unconfirmed change") }
        assertNull(model.settled().cart)

        shop.answers["GET /api/cart"] = { shop.reply(committed) }
        model.addService(1, time, "quick-check")
        assertEquals("v1", model.settled().cart?.services?.single()?.id)
        model.addService(1, time, "quick-check")
        assertEquals("v1", model.settled().cart?.services?.single()?.id)
        assertEquals(1, shop.asked.count { it.startsWith("POST /api/cart/services") })

        shop.answers["POST /api/cart/services"] = { shop.refuse("cart_changed") }
        model.addService(2, time, "quick-check") { error("Refused change") }
        assertEquals(CartNotice.CHANGED, model.settled().notice)
        assertEquals(2, shop.asked.count { it.startsWith("POST /api/cart/services") })
    }
}
