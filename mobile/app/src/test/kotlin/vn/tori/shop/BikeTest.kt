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
    fun `pickup and delivery use the stores that have the bike and delivery honours refusals`() = runBlocking {
        answers["/api/stores"] = """[{"id":1,"code":"hcmc","name_vi":"Thành phố Hồ Chí Minh","name_en":"HCMC"},{"id":2,"code":"hanoi","name_vi":"Hà Nội","name_en":"Hanoi"}]"""
        answers["/api/stock?store=hcmc&sku=x"] = """{"entries":[{"sku":"x","available":2}]}"""
        answers["/api/stock?store=hanoi&sku=x"] = """{"entries":[]}"""
        answers["/api/pickup-slots?store_id=1"] = """[{"starts_at":"soon","available":1},{"starts_at":"2026-12-23T07:59:00Z","available":1},
            {"starts_at":"2026-12-23T09:00:00Z","available":0},{"starts_at":"2026-12-24T16:00:00+07:00","available":3}]"""
        answers["/api/pickup-slots?store_id=2"] = """[{"starts_at":"2026-12-23T08:00:00Z","available":1}]"""
        answers["/api/zones"] = """[{"lead_days":3,"locality":"south","store_id":1,"name_en":"South","name_vi":"Miền Nam"},
            {"lead_days":2,"locality":"north","store_id":2,"name_en":"North","name_vi":"Miền Bắc"}]"""
        val slower = "/api/delivery-estimate?sku=x&locality=south"
        answers[slower] = """{"estimate":{"earliest":"2026-12-27","latest":"2026-12-30"},"refusal":null}"""
        answers["/api/delivery-estimate?sku=x&locality=north"] = """{"refusal":"stock_unavailable","estimate":null}"""
        val now = Instant.parse("2026-12-22T08:00:00Z")
        val all = nearby(api, "x", now)
        assertEquals(listOf(2, 0), all.stores.map { it.count })
        assertEquals("hcmc" to Instant.parse("2026-12-24T09:00:00Z"), all.soonest!!.let { it.store.code to it.slot })
        assertEquals("2026-12-27", all.delivery?.earliest)
        assertEquals("2026-12-30", all.delivery?.latest)
        answers[slower] = """{"estimate":null,"refusal":"delivery_weight_unserved"}"""
        assertNull(nearby(api, "x", now).delivery)
        answers[slower] = "null"
        assertNull(nearby(api, "x", now).delivery)

        answers -= listOf("/api/zones", "/api/stock?store=hcmc&sku=x")
        val less = nearby(api, "x", now)
        assertNull(less.delivery)
        assertNull(less.stores[0].count)
        assertNull(less.soonest)
    }

    private fun BikeViewModel.settled() = runBlocking { withTimeout(5_000) { state.first { it.bike !is Load.Loading } } }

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
