package vn.tori.shop

import androidx.compose.ui.MotionDurationScale
import androidx.compose.ui.test.ComposeUiTestConfig
import androidx.compose.ui.test.junit4.v2.createComposeRule
import com.github.takahirom.roborazzi.RobolectricDeviceQualifiers
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonObject
import vn.tori.shop.data.DeliveryOffer
import vn.tori.shop.data.Nearby
import vn.tori.shop.data.StoreStock
import vn.tori.shop.data.api.Aftercare
import vn.tori.shop.data.api.BikeCard
import vn.tori.shop.data.api.BikeDetail
import vn.tori.shop.data.api.DeliveryEstimate
import vn.tori.shop.data.api.Booking
import vn.tori.shop.data.api.Both
import vn.tori.shop.data.api.Cart
import vn.tori.shop.data.api.CartLine
import vn.tori.shop.data.api.Deliveries
import vn.tori.shop.data.api.Delivery
import vn.tori.shop.data.api.FreeTimes
import vn.tori.shop.data.api.LineStock
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.OrderDetail
import vn.tori.shop.data.api.OrderLine
import vn.tori.shop.data.api.OrderUnit
import vn.tori.shop.data.api.Refund
import vn.tori.shop.data.api.Service
import vn.tori.shop.data.api.Services
import vn.tori.shop.data.api.ReturnClaim
import vn.tori.shop.data.api.ReturnUnit
import vn.tori.shop.data.api.Shipment
import vn.tori.shop.data.api.Store
import vn.tori.shop.data.api.TestRideBike
import vn.tori.shop.data.api.Trip
import vn.tori.shop.data.api.TripStep
import vn.tori.shop.data.api.UnitWarranty
import vn.tori.shop.data.api.UsdRate
import vn.tori.shop.data.api.Variant
import vn.tori.shop.data.api.WarrantyRequest
import vn.tori.shop.data.api.WarrantyTerm
import vn.tori.shop.data.api.WorkshopStore
import vn.tori.shop.feature.account.OrderState
import vn.tori.shop.feature.bike.BikeState
import vn.tori.shop.feature.catalogue.CatalogueState
import vn.tori.shop.feature.request.RequestState
import vn.tori.shop.feature.visit.TestRideState
import vn.tori.shop.feature.workshop.WorkshopState
import java.time.Instant
import java.time.LocalDate

// Fixed sample data for the screen tests. No photos, so nothing waits on the network.

/** One phone and one language for every screen test; a test adds "+vi" or "+night" on top. */
const val PHONE = "en-rUS-" + RobolectricDeviceQualifiers.Pixel5

/** Animations jump to their end, so every frame the tests see is a settled one. */
private object NoMotion : MotionDurationScale {
    override val scaleFactor = 0f
}

fun screenRule() = createComposeRule(ComposeUiTestConfig(effectContext = NoMotion))

private val rate = UsdRate("ExchangeRate-API", "2026-12-01")

val stores = listOf(Store(1, "hcm", "Thành phố Hồ Chí Minh", "Ho Chi Minh City"), Store(2, "hn", "Hà Nội", "Hanoi"))

/** The names of the types are those of the server, see product_categories in backend/migrations. */
fun cards(vi: Boolean = false) = listOf(
    BikeCard(
        "sample-city", "Sample City 3", "city", if (vi) "Thành phố" else "City", null,
        12_900_000, 49_000, rate, 4, sizes = listOf("S", "M", "L"),
    ),
    BikeCard(
        "sample-road", "Sample Road 2", "road", if (vi) "Đường trường" else "Road", null,
        24_500_000, 93_000, rate, 0, sizes = listOf("52", "54", "56"),
    ),
    BikeCard(
        "sample-gravel", "Sample Gravel 1", "gravel", if (vi) "Đường sỏi" else "Gravel", null,
        31_000_000, null, rate, 2, priceConverted = true, sizes = listOf("M"),
    ),
)

fun catalogue(vi: Boolean = false) = cards(vi).let { CatalogueState(bikes = Load.Ready(it), all = it, stores = stores) }

fun filterCatalogue(vi: Boolean = false): CatalogueState {
    val (city, road, gravel) = cards(vi)
    val folder = BikeCard(
        "sample-folding", "Sample Folder", "folding", if (vi) "Xe gấp" else "Folding", null,
        35_000_000, 134_000, rate, 3, sizes = listOf("Low", "Low handlebar", "Mid handlebar", "High handlebar"),
    )
    val bikes = listOf(
        city.copy(sizes = listOf("2XS", "XS", "S", "M", "M/L", "L", "XL", "2XL")),
        road.copy(sizes = listOf("44", "49", "52", "54", "56", "58", "61")),
        gravel,
        folder,
    )
    return CatalogueState(bikes = Load.Ready(bikes), all = bikes, stores = stores)
}

fun gearCatalogue(vi: Boolean = false): CatalogueState {
    val products = listOf(
        BikeCard(
            "sample-clamp", if (vi) "Kẹp gắn gọng bình nước" else "Handlebar bottle cage clamp",
            "accessory", if (vi) "Phụ kiện" else "Accessories", null,
            125_000, null, null, 62, sizes = listOf("OSFM"), kind = "accessory",
        ),
        BikeCard(
            "sample-pannier", if (vi) "Túi đôi" else "Double pannier",
            "accessory", if (vi) "Phụ kiện" else "Accessories", null,
            2_300_000, null, null, 4, sizes = listOf("M"), kind = "accessory",
        ),
        BikeCard(
            "sample-helmet", if (vi) "Mũ đi phố" else "City helmet",
            "helmet", if (vi) "Mũ bảo hiểm" else "Helmets", null,
            null, null, null, 0, sizes = listOf("M"), kind = "helmet",
        ),
        BikeCard(
            "sample-pump", if (vi) "Bơm tay" else "Hand pump",
            "tool", if (vi) "Dụng cụ" else "Tools", null,
            150_000, 600, null, 3, kind = "tool",
        ),
    )
    return CatalogueState(bikes = Load.Ready(products), all = products, stores = stores, gear = true)
}

private fun json(text: String): JsonObject = Json.parseToJsonElement(text).jsonObject

private fun variant(finish: String, size: String, available: Int) =
    Variant("SC3-$finish-$size", mapOf("finish" to finish, "size" to size), null, 12_900_000, 49_000, available > 0, available)

/** Green is made in S and M, Grey only in M and L. */
val bike = BikeDetail(
    slug = "sample-city",
    name = "Sample City 3",
    category = "city",
    categoryName = "City",
    description = "An upright city bike with a rack and mudguards.",
    demo = false,
    provenance = json("{}"),
    photos = emptyList(),
    specs = json("""{"Frame": "Aluminium", "Fork": "Steel", "Brakes": "Rim brakes", "Weight": 13.2}"""),
    usdRate = rate,
    variants = listOf(variant("Green", "S", 2), variant("Green", "M", 0), variant("Grey", "M", 1), variant("Grey", "L", 3)),
)

val nearby = Nearby(
    listOf(StoreStock(stores[0], 2, Instant.parse("2026-12-28T03:00:00Z")), StoreStock(stores[1], 0, null)),
    areas = mapOf("hcm" to "Ho Chi Minh City", "hn" to "Hanoi"),
)

fun bikeState() = BikeState(
    Load.Ready(bike), bike.variants[0], nearby = Load.Ready(nearby), deliveryArea = "hcm",
    delivery = Load.Ready(DeliveryOffer.Quote(DeliveryEstimate("2026-12-28", "2026-12-30"), 100_000)),
)

fun gearState(vi: Boolean = false): BikeState {
    val bottle = Variant("BOTTLE", mapOf("size" to "OSFM", "finish" to "standard"), null, 200_000, 800, true, 2)
    val detail = bike.copy(
        slug = "sample-bottle",
        name = if (vi) "Bình nước mẫu" else "Sample Bottle",
        category = "bottle",
        categoryName = if (vi) "Bình nước" else "Water bottles",
        description = if (vi) "Bình có nắp vặn." else "Bottle with a screw cap.",
        specs = json("""{"capacity_ml":620}"""),
        usdRate = null,
        variants = listOf(bottle),
    )
    val areas = if (vi) mapOf("hcm" to "TP. Hồ Chí Minh", "hn" to "Hà Nội") else nearby.areas
    return bikeState().copy(bike = Load.Ready(detail), variant = bottle, nearby = Load.Ready(nearby.copy(areas = areas)), gear = true)
}

val cart = Cart(
    "c1", 3,
    listOf(
        CartLine(
            "SC3-Green-S", mapOf("finish" to "Green", "size" to "S"), 1, 12_900_000, listOf(LineStock(2), LineStock(0)), 49_000,
            "sample-city", "Xe Sample City 3", "Sample City 3", 13_200,
        ),
        CartLine("BOTTLE", emptyMap(), 2, 200_000, listOf(LineStock(5)), 800, "sample-bottle", "Bình nước", "Sample Bottle", null, false),
    ),
    usdRate = rate,
)

/** The photo and the type of what is in [cart]. */
val cartCards = (cards() + BikeCard("sample-bottle", "Sample Bottle", "bottle", "Water bottles", null, 200_000, 800, rate, 5, kind = "accessory"))
    .associateBy { it.slug }

/** Two bottles were bought and one was swapped. The parcel still says "shipped", for the tests of the ride; see [orderOnItsWay]. */
val order = OrderDetail(
    "0b9c", 4, "kept", false, "2026-12-24T18:30:00Z", "VND", 430_000, "paid", 30_000, null, null, null, false,
    listOf(OrderLine("l1", "Sample Bottle", mapOf("finish" to "Clear"), 2)),
    listOf(OrderUnit("u1", "l1", "s1"), OrderUnit("u2", "l1", "s1")),
    listOf(Shipment("s1", "shipped", "2026-12-28", "T-1", 0)),
    emptyList(),
    listOf(Refund(200_000, "due")),
    Aftercare(
        listOf(ReturnUnit("u1", "2026-12-31T17:00:00Z", changeOfMind = true)),
        listOf(ReturnClaim("u2", "exchanged", "2026-12-24T19:00:00Z")),
    ),
)

/** The parcel left at 10:00 by the shop's clock and has ten minutes to go. */
val deliveries = Deliveries(
    "2026-12-28T03:30:00Z",
    listOf(
        Delivery(
            "s1", "shipped", null,
            Trip(1, "moving", "on_way", listOf(TripStep("left", "2026-12-28T03:00:00Z"), TripStep("on_way", "2026-12-28T03:04:00Z"), TripStep("near", null), TripStep("arrived", null)), 600, null, null),
        ),
    ),
)

val warranty = listOf(
    UnitWarranty(
        "u1", "Sample Bottle", null, "2026-12-28T04:00:00Z", savedWithOrder = true,
        terms = listOf(
            WarrantyTerm(Both("Thân bình", "Body"), JsonPrimitive(24), "2028-12-28"),
            WarrantyTerm(Both("Nắp", "Lid"), JsonPrimitive("lifetime"), null),
        ),
        requests = listOf(WarrantyRequest("refused", "It leaks", "The lid was open", "2026-12-29T03:00:00Z")),
        canRequest = true,
    ),
)

val orderState = OrderState(Load.Ready(order), deliveries = deliveries, warranty = Load.Ready(warranty))

/** The same order before it arrived: nothing is received, swapped, refunded or asked for yet. */
val orderOnItsWay = orderState.copy(
    order = Load.Ready(order.copy(refunds = emptyList(), aftercare = Aftercare())),
    warranty = Load.Ready(order.units.map { warranty[0].copy(unitId = it.id, receivedAt = null, requests = emptyList(), canRequest = false) }),
)

val rideBikes = listOf(
    TestRideBike(1, "SC3-Green-S", "Sample City 3", "Xe Sample City 3", "S", "Green", 1),
    TestRideBike(2, "SC3-Grey-L", "Sample City 3", "Xe Sample City 3", "L", "Grey", 1),
    TestRideBike(2, "SC3-Grey-L", "Sample City 3", "Xe Sample City 3", "L", "Grey", 2),
)

val ride = TestRideState(
    days = List(14) { LocalDate.of(2026, 12, 28).plusDays(it.toLong()) }, bikes = Load.Ready(rideBikes), stores = stores, bike = rideBikes[0],
    times = Load.Ready(FreeTimes(1, listOf("2026-12-28T02:00:00Z", "2026-12-28T03:15:00Z"))),
)

val rideLong = ride.copy(
    bikes = Load.Ready(rideBikes + rideBikes[0].copy(variantId = 3, sku = "SC3-Blue-M", size = "M", finish = "Blue")),
    times = Load.Ready(FreeTimes(1, listOf("2026-12-28T02:00:00Z", "2026-12-28T06:00:00Z", "2026-12-28T06:45:00Z", "2026-12-28T11:30:00Z"))),
)

val booking = Booking(
    "v1", "test-ride", "Test ride", "Thử xe", "Hanoi", "Hà Nội", "2026-12-28T03:00:00Z", "booked",
    mapOf("name_en" to "Sample City 3", "name_vi" to "Xe Sample City 3", "size" to "M", "finish" to "Grey", "variant_id" to "2"),
)

val request = RequestState(Load.Ready(order), warranty)

val workshopServices = listOf(
    Service("repair-assessment", "Đánh giá sửa chữa", "Repair assessment", minutes = 30, priceVnd = 0, assessment = true),
    Service("quick-check", "Kiểm tra nhanh", "Quick check", minutes = 30, priceVnd = 150_000),
)
const val workshopTime = "2026-12-28T03:00:00Z"

fun workshopFixture(rate: UsdRate? = null, paid: Boolean = false) = WorkshopState(
    days = List(14) { LocalDate.of(2026, 12, 28).plusDays(it.toLong()) },
    catalogue = Load.Ready(Services(workshopServices, listOf(WorkshopStore(1, "Hà Nội", "Hanoi")), usdRate = rate)),
    selectedService = workshopServices.last().takeIf { paid },
    selectedStoreId = 1,
    times = Load.Ready(FreeTimes(1, listOf(workshopTime))),
    time = workshopTime.takeIf { paid },
)
