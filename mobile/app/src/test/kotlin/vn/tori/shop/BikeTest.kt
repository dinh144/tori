package vn.tori.shop

import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonObject
import mockwebserver3.Dispatcher
import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import mockwebserver3.RecordedRequest
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import vn.tori.shop.data.DeliveryOffer
import vn.tori.shop.data.Photo
import vn.tori.shop.data.Question
import vn.tori.shop.data.allSpecs
import vn.tori.shop.data.api.BikeDetail
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.LoadError
import vn.tori.shop.data.api.Media
import vn.tori.shop.data.api.PublicPhoto
import vn.tori.shop.data.api.Variant
import vn.tori.shop.data.api.data
import vn.tori.shop.data.api.toriApi
import vn.tori.shop.data.deliveryOffer
import vn.tori.shop.data.firstVariant
import vn.tori.shop.data.mainParts
import vn.tori.shop.data.nearby
import vn.tori.shop.data.photos
import vn.tori.shop.data.questions
import vn.tori.shop.feature.bike.BikeState
import vn.tori.shop.feature.bike.BikeViewModel
import vn.tori.shop.feature.bike.Moved
import java.time.Instant

class BikeTest {
    private val server = MockWebServer()
    private val answers = mutableMapOf<String, String>()

    @Before
    fun start() {
        startMain()
        server.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse {
                val body = answers[request.target.substringBefore("&locale")]
                return MockResponse.Builder().code(if (body == null) 404 else 200).body(body.orEmpty()).build()
            }
        }
        server.start()
    }

    @After
    fun stop() {
        server.close()
    }

    private val api by lazy { toriApi(server.url("/").toString()) }

    private fun json(text: String) = Json.parseToJsonElement(text).jsonObject

    private fun variant(finish: String, size: String, available: Int, media: Media? = null) =
        Variant("$finish-$size", mapOf("finish" to finish, "size" to size), media, 1, null, available > 0, available)

    private fun bike(vararg variants: Variant, provenance: JsonObject = json("{}")) =
        BikeDetail("a", "A", "city", "City", "", false, provenance, emptyList(), json("{}"), null, variants.toList())

    @Test
    fun `colour is asked first and size last`() {
        val variants = listOf(variant("Red", "L", 1), variant("standard", "S", 1))
        assertEquals(listOf(Question("finish", listOf("Red")), Question("size", listOf("S", "L"))), questions(variants))
    }

    @Test
    fun `the chosen colour's photo comes first, and only the shop's own files show, each once`() {
        val photos = json(
            """{"photos":[{"url":"/photos/a.webp","color":"Red"},{"url":"/photos/a.webp"},{"url":"https://m.example/c.jpg"},
                {"url":"/photos/b.webp","color":"Blue"},{"wrong":1}]}""",
        )
        val red = variant("Red", "S", 0)
        val blue = variant("Blue", "S", 1)
        val bike = bike(red, blue, provenance = photos)
        assertEquals(blue, firstVariant(bike))
        assertEquals(listOf("/photos/b.webp", "/photos/a.webp"), photos(bike, blue).map { it.url })
        val own = variant("Red", "M", 1, Media("/pilot/city.webp", listOf("/pilot/city-side.webp")))
        assertEquals(listOf("/pilot/city.webp", "/pilot/city-side.webp"), photos(bike, own).map { it.url })
        val staff = bike.copy(photos = listOf(PublicPhoto("/api/photos/1", "Front")))
        assertEquals(listOf(Photo("/api/photos/1", null, "Front")), photos(staff, own))
    }

    @Test
    fun `parts get one name, and what the maker did not say is left out`() {
        val specs = json("""{"Khung":" Nhôm ","FRAME":"Alu","Củ đề sau":["Shimano","Altus"],"Weight":1234.5,"Phanh":null,"Bell":true,"Box":{}}""")
        assertEquals(listOf("Khung" to "Alu", "Bộ đề" to "Shimano, Altus"), mainParts(specs, true))
        assertEquals(listOf("Khung", "Khung", "Đề sau", "Khối lượng", "Chuông"), allSpecs(specs, true).map { it.first })
        assertTrue("Khối lượng" to "1.234,5" in allSpecs(specs, true) && "Bell" to "Yes" in allSpecs(specs, false))
    }

    @Test
    fun `known specification values use the same translation as the web`() {
        val load = "Trọng lượng tối đa giới hạn: 125kg (gồm trọng lượng xe, người đạp xe, và hàng hóa vận chuyển trên xe)"
        val specs = json("""{"Tải trọng":"  $load  ","Saddle":["Trek Line Comp, khóa vặn nhựa nylon.","Bontrager"]}""")
        assertEquals(
            listOf("Maximum load" to "Maximum weight 125 kg (bike, rider and cargo together)", "Saddle" to "Trek Line Comp, nylon lock-on., Bontrager"),
            allSpecs(specs, false),
        )
        assertEquals("Tải trọng tối đa" to load, allSpecs(specs, true).first())
    }

    @Test
    fun `pickup uses stocked stores but delivery requires an explicitly chosen area and honours refusals`() = runBlocking {
        answers["/api/stores"] = """[{"id":1,"code":"hcmc","name_vi":"Thành phố Hồ Chí Minh","name_en":"HCMC"},{"id":2,"code":"hanoi","name_vi":"Hà Nội","name_en":"Hanoi"}]"""
        answers["/api/stock?store=hcmc&sku=x"] = """{"entries":[{"sku":"x","available":2}]}"""
        answers["/api/stock?store=hanoi&sku=x"] = """{"entries":[]}"""
        answers["/api/pickup-slots?store_id=1"] = """[{"starts_at":"soon","available":1},{"starts_at":"2026-12-23T07:59:00Z","available":1},
            {"starts_at":"2026-12-23T09:00:00Z","available":0},{"starts_at":"2026-12-24T16:00:00+07:00","available":3}]"""
        answers["/api/pickup-slots?store_id=2"] = """[{"starts_at":"2026-12-23T08:00:00Z","available":1}]"""
        answers["/api/zones"] = """[{"lead_days":3,"locality":"south","store_id":1,"name_en":"South","name_vi":"Miền Nam"},
            {"lead_days":2,"locality":"north","store_id":2,"name_en":"North","name_vi":"Miền Bắc"},
            {"lead_days":1,"locality":"south","store_id":2,"name_en":"South","name_vi":"Miền Nam"},
            {"lead_days":1,"locality":"unnamed","store_id":1,"name_en":null,"name_vi":null}]"""
        val slower = "/api/delivery-estimate?sku=x&locality=south"
        val estimate = """{"earliest":"2026-12-27","latest":"2026-12-30"}"""
        answers[slower] = """{"estimate":$estimate,"fee_vnd":100000}"""
        answers["/api/delivery-estimate?sku=x&locality=north"] =
            """{"refusal":"stock_unavailable","estimate":null,"fee_vnd":null,"fee_usd_minor":null}"""
        answers["/api/delivery-estimate?sku=unknown&locality=south"] = "null"
        val now = Instant.parse("2026-12-22T08:00:00Z")
        val all = nearby(api, "x", now)
        assertEquals(listOf(2, 0), all.stores.map { it.count })
        assertEquals("hcmc" to Instant.parse("2026-12-24T09:00:00Z"), all.soonest!!.let { it.store.code to it.slot })
        assertEquals(mapOf("north" to "Miền Bắc", "south" to "Miền Nam"), all.areas)
        assertEquals(6, server.requestCount)
        val quote = deliveryOffer(api, "x", "south") as DeliveryOffer.Quote
        assertEquals("2026-12-27", quote.estimate.earliest)
        assertEquals("2026-12-30", quote.estimate.latest)
        assertEquals(100_000L, quote.feeVnd)
        assertEquals(DeliveryOffer.Refused("stock_unavailable"), deliveryOffer(api, "x", "north"))
        answers[slower] = """{"estimate":$estimate}"""
        assertNull(deliveryOffer(api, "x", "south"))
        assertNull(deliveryOffer(api, "unknown", "south"))

        answers -= listOf("/api/zones", "/api/stock?store=hcmc&sku=x")
        val less = nearby(api, "x", now)
        assertTrue(less.areas.isEmpty())
        assertNull(less.stores[0].count)
        assertNull(less.soonest)
    }

    private fun BikeViewModel.settled() = runBlocking { withTimeout(5_000) { state.first { it.bike !is Load.Loading } } }

    @Test
    fun `changing area and size replaces the delivery quote`() {
        fun variant(size: String) =
            """{"sku":"x-$size","options":{"size":"$size"},"media":null,"price_vnd":1,"price_usd_minor":null,"purchasable":true,"available":1}"""
        fun offer(day: Int) =
            """{"estimate":{"earliest":"2026-12-$day","latest":"2026-12-$day"},"fee_vnd":100000}"""
        answers["/api/bikes/a?locale=en"] = """{"slug":"a","name":"A","category":"city","category_name":"City","photos":[],"description":"","demo":false,"provenance":{},"specs":{},
            "usd_rate":null,"variants":[${variant("S")},${variant("M")}]}"""
        answers["/api/stores"] = "[]"
        answers["/api/zones"] = """[{"locality":"south","name_en":"South","name_vi":"Miền Nam"},{"locality":"north","name_en":"North","name_vi":"Miền Bắc"}]"""
        answers["/api/delivery-estimate?sku=x-S&locality=south"] = offer(27)
        answers["/api/delivery-estimate?sku=x-S&locality=north"] = offer(28)
        answers["/api/delivery-estimate?sku=x-M&locality=north"] = offer(29)

        val model = BikeViewModel(api, "a").apply { show("en") }
        assertNull(model.state.await { it.nearby is Load.Ready }.delivery)
        model.chooseDeliveryArea("unknown")
        assertNull(model.state.value.deliveryArea)
        assertEquals(3, server.requestCount)

        fun expectQuote(area: String, sku: String, day: Int) {
            val state = model.state.await { it.delivery is Load.Ready }
            assertEquals(area, state.deliveryArea)
            assertEquals(sku, state.variant?.sku)
            assertEquals("2026-12-$day", (state.delivery?.data as DeliveryOffer.Quote).estimate.earliest)
        }
        model.chooseDeliveryArea("south")
        expectQuote("south", "x-S", 27)
        model.chooseDeliveryArea("north")
        expectQuote("north", "x-S", 28)
        model.choose("size", "M")
        expectQuote("north", "x-M", 29)
    }

    @Test
    fun `a colour without the chosen size says which size it took, and the choice survives a reload`() {
        fun variant(finish: String, size: String) =
            """{"sku":"$finish-$size","options":{"finish":"$finish","size":"$size"},"media":null,"price_vnd":1,"price_usd_minor":null,"purchasable":true,"available":1}"""
        answers["/api/bikes/a?locale=vi"] = """{"slug":"a","name":"A","category":"city","category_name":"City","photos":[],"description":"","demo":false,"provenance":{},"specs":{},
            "usd_rate":null,"variants":[${variant("Red", "S")},${variant("Red", "M")},${variant("Blue", "M")}]}"""
        val model = BikeViewModel(api, "a").apply { show("vi") }
        assertEquals("Red-S", model.settled().variant!!.sku)
        model.choose("finish", "Blue")
        assertEquals("Blue-M" to Moved("Blue", "S", "M"), model.state.value.run { variant!!.sku to moved })
        model.choose("finish", "Red")
        assertEquals("Red-M" to null, model.state.value.run { variant!!.sku to moved })
        model.show("vi")
        assertEquals("Red-M", model.settled().variant!!.sku)
    }

    @Test
    fun `a bike that is gone is not a connection problem`() {
        val state: BikeState = BikeViewModel(api, "gone").apply { show("vi") }.settled()
        assertEquals(Load.Failed(LoadError.MISSING, status = 404), state.bike)
        assertNull(state.bike.data)
    }
}
