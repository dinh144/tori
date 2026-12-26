package vn.tori.shop

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import mockwebserver3.Dispatcher
import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import mockwebserver3.RecordedRequest
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import vn.tori.shop.data.api.BikeCard
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.LoadError
import vn.tori.shop.data.api.assetUrl
import vn.tori.shop.data.api.data
import vn.tori.shop.data.api.toriApi
import vn.tori.shop.feature.catalogue.CatalogueState
import vn.tori.shop.feature.catalogue.CatalogueViewModel
import vn.tori.shop.feature.catalogue.Filters
import vn.tori.shop.feature.catalogue.Sort
import java.util.concurrent.CopyOnWriteArrayList

class CatalogueViewModelTest {
    private val server = MockWebServer()
    private val asked = CopyOnWriteArrayList<String>()
    private var answer: (String) -> MockResponse = { list() }

    @Before
    fun start() {
        startMain()
        server.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse {
                if (request.target == "/api/stores") return reply("""[{"id":1,"code":"hcmc","name_vi":"Thành phố Hồ Chí Minh","name_en":"HCMC"}]""")
                asked += request.target
                return answer(request.target)
            }
        }
        server.start()
    }

    @After
    fun stop() {
        server.close()
    }

    private fun reply(body: String, code: Int = 200) = MockResponse.Builder().code(code).body(body).build()

    private fun list(vararg bikes: String) = reply(bikes.joinToString(",", "[", "]"))

    private fun bike(slug: String, category: String = "city", extra: String = "") =
        """{"kind":"bike","slug":"$slug","category":"$category","category_name":"Loại $category","name":"Xe $slug","demo":false,"revision":1,"poster_path":null,
            "from_price_vnd":12500000,"from_price_usd_minor":null,"usd_rate":null,"available":2$extra}"""

    private fun model() = CatalogueViewModel(toriApi(server.url("/").toString()))

    private fun CatalogueViewModel.settled(ready: (CatalogueState) -> Boolean = { true }) = runBlocking {
        withTimeout(5_000) { state.first { it.bikes !is Load.Loading && ready(it) } }
    }

    private fun shown(model: CatalogueViewModel = model()) = model.apply { show("vi") }.settled()

    @Test
    fun `reads the backend's list and asks in the shown language`() {
        answer = { list(bike("city-1")) }
        val bike = shown().bikes.data!!.single()
        assertEquals("Xe city-1", bike.name)
        assertEquals(12_500_000L, bike.fromPriceVnd)
        assertEquals(listOf("/api/bikes?locale=vi&limit=100"), asked)
    }

    @Test
    fun `too many requests, a broken answer and no connection are told apart`() {
        answer = { reply("{}", 429) }
        assertEquals(Load.Failed(LoadError.BUSY, status = 429), shown().bikes)
        // A server that is starting again answers with a page, not with JSON.
        answer = { MockResponse.Builder().code(503).setHeader("Retry-After", "5").body("<html>").build() }
        assertEquals(Load.Failed(LoadError.SERVER, status = 503), shown().bikes)
        answer = { reply("""{"not":"a list"}""") }
        assertEquals(Load.Failed(LoadError.SERVER), shown().bikes)
        val unreachable = model()
        server.close()
        assertEquals(Load.Failed(LoadError.OFFLINE), shown(unreachable).bikes)
    }

    @Test
    fun `the same language is loaded once, another one again`() {
        answer = { list(bike("city-1")) }
        val model = model()
        shown(model)
        shown(model)
        model.show("en")
        model.settled()
        assertEquals(listOf("/api/bikes?locale=vi&limit=100", "/api/bikes?locale=en&limit=100"), asked)
    }

    @Test
    fun `filters go to the server, and both spellings of a size give each bike once`() {
        answer = { if ("size=Small" in it) list(bike("a"), bike("b")) else list(bike("a")) }
        val model = model()
        shown(model)
        asked.clear()
        model.filter(Filters("city", listOf("S", "Small"), inStock = true))
        assertEquals(listOf("a", "b"), model.settled().bikes.data!!.map { it.slug })
        assertEquals(
            setOf(
                "/api/bikes?locale=vi&category=city&size=S&in_stock=true&limit=100",
                "/api/bikes?locale=vi&category=city&size=Small&in_stock=true&limit=100",
            ),
            asked.toSet(),
        )
    }

    @Test
    fun `a minimum above the maximum asks nothing`() {
        answer = { list(bike("a")) }
        val model = model()
        shown(model)
        asked.clear()
        model.filter(Filters(minPrice = 20, maxPrice = 10))
        assertTrue(model.state.value.bikes is Load.Loading)
        assertTrue(asked.isEmpty())
        model.filter(Filters(minPrice = 10, maxPrice = 20))
        model.settled()
        assertEquals(listOf("/api/bikes?locale=vi&min_price_vnd=10&max_price_vnd=20&limit=100"), asked)
    }

    @Test
    fun `size and store filters appear only with a server that knows them`() {
        answer = { list(bike("n", "tandem"), bike("a"), bike("k", "kids")) }
        val old = model().apply { show("vi") }.settled { it.stores.isNotEmpty() }
        assertEquals(listOf("kids", "city", "tandem"), old.categories.map { it.first })
        assertEquals("Loại kids", old.categories.first().second)
        assertTrue(old.sizeFilters(true).isEmpty() && old.storeFilters.isEmpty())

        answer = { list(bike("a", extra = ""","sizes":["M","Small"],"price_converted":true""")) }
        val new = model().apply { show("vi") }.settled { it.stores.isNotEmpty() }
        assertEquals(listOf("S", "M"), new.sizeFilters(true).map { it.label })
        assertEquals(listOf("TP. Hồ Chí Minh"), new.storeFilters.map { it.name(true) })
    }

    @Test
    fun `typed words, the order, a brand and a colour go to the server`() {
        answer = { list(bike("a")) }
        val model = model()
        shown(model)
        asked.clear()
        model.filter(Filters(query = " TORI-12 ", sort = Sort.PRICE_UP, brand = "Trek", colour = "black"))
        model.settled()
        assertEquals(listOf("/api/bikes?locale=vi&q=TORI-12&sort=price_asc&brand=Trek&colour=black&limit=100"), asked)
        asked.clear()
        model.filter(Filters())
        assertEquals(listOf("a"), model.settled().bikes.data!!.map { it.slug })
        assertTrue("the whole list is already here", asked.isEmpty())
    }

    @Test
    fun `only the last typed words are asked for, and a blank alone asks nothing`() {
        answer = { list(bike("a")) }
        val model = model()
        shown(model)
        asked.clear()
        "tre".indices.forEach { model.filter(Filters(query = "tre".take(it + 1))) }
        model.settled()
        model.filter(Filters(query = "tre "))
        assertTrue(model.state.value.bikes is Load.Ready)
        assertEquals(listOf("/api/bikes?locale=vi&q=tre&limit=100"), asked)
    }

    @Test
    fun `lists of several sizes are put in one order, without a price last, and the cheapest price of a bike counts`() {
        val prices = mapOf("size=S&" to listOf("a" to 30, "b" to 20, "x" to null), "size=Small&" to listOf("c" to 25, "a" to 10))
        answer = { target ->
            val found = prices.entries.find { it.key in target }?.value.orEmpty()
            list(*found.map { (slug, price) -> bike(slug).replace("12500000", price.toString()) }.toTypedArray())
        }
        val model = model()
        shown(model)
        fun order(sort: Sort?) = model.apply { filter(Filters(sizes = listOf("S", "Small"), sort = sort)) }.settled().bikes.data!!.map { it.slug }
        assertEquals(listOf("a", "b", "c", "x"), order(Sort.PRICE_UP))
        assertEquals(listOf("c", "b", "a", "x"), order(Sort.PRICE_DOWN))
        assertEquals(listOf("a", "b", "x", "c"), order(null))
    }

    @Test
    fun `the best match comes first across the kinds of gear`() {
        fun gear(slug: String, rank: Int) = bike(slug, extra = ""","search_rank":$rank""")
        answer = { if ("kind=helmet" in it) list(gear("best", 0), gear("weak", 3)) else if ("kind=tool" in it) list(gear("good", 1)) else list() }
        val model = CatalogueViewModel(toriApi(server.url("/").toString()), gear = true)
        shown(model)
        model.filter(Filters(query = "pump"))
        assertEquals(listOf("best", "good", "weak"), model.settled().bikes.data!!.map { it.slug })
    }

    @Test
    fun `brands and colours are those left with the other choices, and only from a server that knows them`() {
        val old = CatalogueState(all = listOf(card("a", "Trek", null)))
        assertTrue(old.brands.isEmpty() && old.colours.isEmpty())
        val all = listOf(card("a", "Trek", listOf("red", "black")), card("b", "brompton", listOf("blue")), card("c", null, listOf("a new one")))
        fun state(filters: Filters) = CatalogueState(filters, all = all)
        assertEquals(listOf("brompton", "Trek"), state(Filters()).brands)
        assertEquals(listOf("black", "red", "blue"), state(Filters()).colours)
        assertEquals(listOf("Trek"), state(Filters(colour = "red")).brands)
        assertEquals(listOf("blue"), state(Filters(brand = "brompton")).colours)
        // What is chosen can always be taken back.
        assertEquals(listOf("Trek"), state(Filters(brand = "Trek", category = "kids")).brands)
        assertEquals(listOf("red"), state(Filters(colour = "red", category = "kids")).colours)
    }

    private fun card(slug: String, brand: String?, colours: List<String>?) =
        BikeCard(slug, slug, "city", "City", null, 1, null, null, 1, brand = brand, colours = colours)

    @Test
    fun `pictures come from the shop or from a maker's site`() {
        assertEquals("http://localhost:5173/pilot/city.webp", assetUrl("http://localhost:5173", "/pilot/city.webp"))
        assertEquals("https://maker.example/a.jpg?c=1", assetUrl("http://localhost:5173", "https://maker.example/a.jpg?c=1"))
    }
}
