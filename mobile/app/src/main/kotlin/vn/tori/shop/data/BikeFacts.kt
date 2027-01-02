package vn.tori.shop.data

import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.doubleOrNull
import retrofit2.HttpException
import vn.tori.shop.data.api.DeliveryEstimate
import vn.tori.shop.data.api.Store
import vn.tori.shop.data.api.ToriApi
import vn.tori.shop.data.api.data
import vn.tori.shop.data.api.load
import java.text.NumberFormat
import java.time.Duration
import java.time.Instant
import java.util.Locale

private class Part(val vi: String, val en: String, vararg names: String) {
    val names = names.map { Regex(it, RegexOption.IGNORE_CASE) }
}

// The table of frontend/src/bike-facts.ts; change both together.
// Makers name the same part in many ways. The first name a bike has wins.
private val parts = listOf(
    Part("Khung", "Frame", "^frame$", "^khung( xe)?$", "khung/frame$", "^main frame$", "^frameset$", "^material$"),
    Part("Phuộc", "Fork", "^fork$", "^phuộc( trước)?$", "^phuộc/fork$", "^suspension fork$", "^suspension$"),
    Part("Bộ đề", "Gears", "^rear derailleur$", "^(củ )?đề sau$", "/rear derailleur$", "^drivetrain$", "^derailleur$", "^speed$"),
    Part("Líp", "Cassette", "^cassette$", "^(ổ )?líp$", "/cassette$", "^sprockets$"),
    Part("Phanh", "Brakes", "^brakes$", "^phanh$", "^bộ thắng$", "^thắng xe$", "^hệ thống thắng$", "/brakes$", "^disc brake$", "^shift-/ brake lever$"),
    Part("Vành", "Rims", "^rims$", "^vành( xe)?$", "/rims$", "^front wheel$", "^bánh (xe|trước)$"),
    Part("Lốp", "Tyres", "^ty?i?res?$", "^lốp( xe)?$", "/tires$", "^wheels & tires$"),
    Part("Yên", "Saddle", "^saddle$", "^yên( xe)?$", "/saddle$"),
)

/** The parts every buyer compares, under one name whatever the maker calls them. Missing parts are left out. */
fun mainParts(specs: JsonObject, vi: Boolean): List<Pair<String, String>> = parts.mapNotNull { part ->
    part.names.firstNotNullOfOrNull { name ->
        specs.keys.find { name.containsMatchIn(it.trim()) }?.let { specValue(specs.getValue(it), vi) }
    }?.let { (if (vi) part.vi else part.en) to it }
}

private class GearSpec(val key: String, val vi: String, val en: String, val unit: String? = null)

private val gearSpecs = listOf(
    GearSpec("vents", "Lỗ thông gió", "Vents"),
    GearSpec("shell", "Vỏ", "Shell"),
    GearSpec("adjustment", "Chỉnh cỡ", "Adjustment"),
    GearSpec("material", "Chất liệu", "Material"),
    GearSpec("capacity_ml", "Dung tích", "Capacity", "ml"),
    GearSpec("capacity_l", "Dung tích", "Capacity", "l"),
    GearSpec("quantity", "Số lượng", "Quantity"),
    GearSpec("functions", "Chức năng", "Functions"),
    GearSpec("display", "Màn hình", "Display"),
    GearSpec("storage_gb", "Bộ nhớ", "Storage", "GB"),
    GearSpec("battery_life_hours_max", "Pin dùng tối đa", "Battery life up to", "h"),
    GearSpec("battery", "Pin", "Battery"),
    GearSpec("connectivity", "Kết nối", "Connection"),
)

/** What buyers of gear look at first; the other names are the shop's own and mean little to them. */
fun gearFacts(specs: JsonObject, vi: Boolean): List<Pair<String, String>> = gearSpecs.mapNotNull { spec ->
    specs[spec.key]?.let { specValue(it, vi) }?.let { value ->
        (if (vi) spec.vi else spec.en) to if (spec.unit == null) value else "$value ${spec.unit}"
    }
}

// Keep the catalogue labels in step with frontend/src/spec-words.ts.
private val specNames = listOf(
    listOf("Kích cỡ", "Sizes"),
    listOf("Màu sắc", "Colours", "Colors"),
    listOf("Sơn", "Paint"),
    listOf("Mẫu", "Model"),
    listOf("Tên mẫu trước đây", "Previous model name"),
    listOf("Đời xe", "Generation"),
    listOf("Năm", "Year"),
    listOf("Kiểu đi", "World"),
    listOf("Dáng xe", "Style"),
    listOf("Hợp nhất với", "Best for"),
    listOf("Chất liệu", "Material"),
    listOf("Thông tin sản phẩm", "Product Details"),
    listOf("Mã sản phẩm", "Product codes"),
    listOf("Khung", "Frame", "Khung xe", "Chất liệu khung"),
    listOf("Khung chính", "Main Frame"),
    listOf("Khung sau", "Rear Frame"),
    listOf("Khung và phuộc", "Frameset"),
    listOf("Phuộc", "Fork", "Phuộc trước"),
    listOf("Phuộc nhún trước", "Suspension Fork"),
    listOf("Mẫu phuộc nhún", "Suspension Fork Model"),
    listOf("Hãng phuộc nhún", "Suspension Brand"),
    listOf("Giảm xóc", "Suspension"),
    listOf("Phuộc sau", "Rear Shock", "Shock Absorber", "Shock"),
    listOf("Ghi đông", "Handlebar", "Tay lái"),
    listOf("Khu vực lái", "Cockpit"),
    listOf("Pô tăng", "Stem", "Cổ lái"),
    listOf("Tay nắm", "Grips", "Bao tay nắm", "Bao tay"),
    listOf("Dây quấn ghi đông", "Handlebar Tape", "Dây quấn", "Dây quấn tay lái"),
    listOf("Bộ điều khiển trên ghi đông", "Handlebar Control"),
    listOf("Chén cổ", "Headset", "Bạc đạn cổ"),
    listOf("Nắp chén cổ", "Top cap"),
    listOf("Vòng đệm cổ", "Spacer"),
    listOf("Yên", "Saddle", "Yên xe"),
    listOf("Cốt yên", "Seatpost", "Cọc yên"),
    listOf("Kẹp cốt yên", "Seatpost Clamp", "Seatclamp"),
    listOf("Cốt yên nâng hạ", "Dropper Post"),
    listOf("Kẹp bản lề", "Hinge Clamps"),
    listOf("Bàn đạp", "Pedals"),
    listOf("Bộ truyền động", "Drivetrain"),
    listOf("Số tốc độ", "Speed"),
    listOf("Số cấp số", "Number of gears"),
    listOf("Tay đề", "Shifters", "Shift Lever"),
    listOf("Tay đề và tay phanh", "Shift-/ Brake Lever"),
    listOf("Đề trước", "Front Derailleur", "Chuyển dĩa"),
    listOf("Đề sau", "Rear Derailleur", "Chuyển líp", "Gạt líp sau", "Củ đề sau"),
    listOf("Bộ đề", "Derailleur"),
    listOf("Hãng đề sau", "Rear Derailleur Brand"),
    listOf("Loại đề sau", "Rear Derailleur Type"),
    listOf("Mẫu đề sau", "Rear Derailleur Model"),
    listOf("Pat đề", "Derailleur hanger", "Pat đề (Transmission hanger)"),
    listOf("Dẫn cáp", "Cable guide"),
    listOf("Giò đĩa", "Crankset", "Giò dĩa", "Giò đạp", "Chainset", "Crank"),
    listOf("Đĩa xích", "Chainring"),
    listOf("Số đĩa xích", "Number of Chainrings"),
    listOf("Cỡ đĩa xích tối đa", "Max Chainring Size"),
    listOf("Chắn xích", "Chainguard"),
    listOf("Trục giữa", "Bottom Bracket", "B.B", "Chén trục giữa", "Chén trục giữa BB"),
    listOf("Líp", "Cassette", "Bộ líp", "Ổ líp"),
    listOf("Nhông", "Sprockets"),
    listOf("Số răng đĩa xích", "Chainring teeth", "chainring_teeth"),
    listOf("Số răng nhông", "Sprocket teeth", "sprockets_teeth"),
    listOf("Xích", "Chain", "Sên", "Sên xe"),
    listOf("Phanh", "Brakes", "Bộ thắng", "Thắng Xe", "Hệ thống thắng"),
    listOf("Phanh đĩa", "Disc Brake"),
    listOf("Loại phanh", "Brake Type"),
    listOf("Hãng phanh", "Brake Brand"),
    listOf("Tay phanh", "Brake Levers", "Tay thắng"),
    listOf("Tay phanh trước", "Front brake lever"),
    listOf("Tay phanh sau", "Rear brake lever"),
    listOf("Đĩa phanh", "Brake Rotor", "Đĩa thắng"),
    listOf("Bánh xe", "Wheels"),
    listOf("Bánh trước", "Front Wheel"),
    listOf("Bánh sau", "Rear Wheel"),
    listOf("Hãng bánh xe", "Wheel Brand"),
    listOf("Chất liệu bánh xe", "Wheel Material"),
    listOf("Bánh và lốp", "Wheels & Tires"),
    listOf("Vành", "Rims", "Vành xe"),
    listOf("Băng vành", "Rim strip"),
    listOf("Đùm", "Hubs"),
    listOf("Đùm trước", "Front hub", "Moay-ơ trước"),
    listOf("Đùm sau", "Rear hub", "Moay-ơ sau"),
    listOf("Căm", "Spokes", "Căm xe"),
    listOf("Trục", "Thru Axle"),
    listOf("Trục đùm trước", "Front axle"),
    listOf("Trục đùm sau", "Rear axle", "Trục sau"),
    listOf("Trục đùm trước và sau", "Front and rear axles"),
    listOf("Lốp", "Tyres", "Tires", "Tyre", "Lốp xe"),
    listOf("Săm", "Tubes", "Ruột"),
    listOf("Cỡ lốp tối đa", "Max Tire Clearance", "Kích thước tối đa"),
    listOf("Cỡ lốp tối đa của khung", "Frame tyre clearance"),
    listOf("Cỡ lốp tối đa của phuộc", "Fork tyre clearance"),
    listOf("Pin", "Battery"),
    listOf("Dây pin", "Battery Cable"),
    listOf("Động cơ", "Motor"),
    listOf("Hãng động cơ", "Motor Brand"),
    listOf("Mẫu động cơ", "Motor Model"),
    listOf("Đèn", "Lighting"),
    listOf("Chuông", "Bells"),
    listOf("Bơm", "Pump"),
    listOf("Chắn bùn", "Mudguards"),
    listOf("Baga", "Rack"),
    listOf("Giá chở phía trước", "Front Carrier"),
    listOf("Bánh lăn", "Roller Wheels"),
    listOf("Chân chống", "Kickstand"),
    listOf("Phụ kiện", "Accessories"),
    listOf("Phụ kiện trên xe", "On Bike Accessories"),
    listOf("Đi kèm", "Included", "Extras"),
    listOf("Khối lượng tham khảo", "Reference weight", "Trọng lượng tham khảo"),
    listOf("Khối lượng không pin", "Weight without battery"),
    listOf("Tải trọng tối đa", "Maximum load", "Tải trọng"),
    listOf("Lưu ý của hãng", "Disclaimer"),
    listOf("Ghi chú", "Notes"),
    listOf("Thay thế", "Substitutions"),
    listOf("Khối lượng", "Weight", "Trọng lượng"),
    listOf("Chuông", "Bell"),
).flatMap { row -> row.map { it.lowercase() to (row[0] to row[1]) } }.toMap()

private fun specName(key: String, vi: Boolean): String {
    val plain = key.trim().lowercase()
    val label = specNames[plain] ?: specNames[plain.substringAfterLast('/').trim()]
    return label?.let { if (vi) it.first else it.second } ?: key
}

/** Everything the maker lists, with known labels in the page's language. */
fun allSpecs(specs: JsonObject, vi: Boolean): List<Pair<String, String>> =
    specs.mapNotNull { (key, value) -> specValue(value, vi)?.let { specName(key, vi) to it } }

private fun specValue(value: JsonElement, vi: Boolean): String? = when (value) {
    is JsonArray -> value.map { specValue(it, vi) ?: return null }.joinToString().ifEmpty { null }
    is JsonPrimitive -> when {
        value.isString -> value.content.trim().ifEmpty { null }
        value.booleanOrNull != null -> if (value.booleanOrNull == true) (if (vi) "Có" else "Yes") else if (vi) "Không" else "No"
        else -> value.doubleOrNull?.let { NumberFormat.getNumberInstance(if (vi) Locale.forLanguageTag("vi-VN") else Locale.US).format(it) }
    }
    else -> null
}

/** [count] and [slot] are null when the shop did not say; nothing is guessed. */
data class StoreStock(val store: Store, val count: Int?, val slot: Instant?)

data class Nearby(val stores: List<StoreStock>, val delivery: DeliveryEstimate?) {
    val soonest get() = stores.filter { it.slot != null && (it.count ?: 0) > 0 }.minByOrNull { it.slot!! }
}

/** Stock and pickup times per store, and how soon a delivery is ready. Fails only when the stores are unknown. */
suspend fun nearby(api: ToriApi, sku: String, now: Instant = Instant.now(), bike: Boolean = true, locale: String = "vi"): Nearby = coroutineScope {
    // The shop needs a day to build up a bike, as checkout does.
    val ready = if (bike) now + Duration.ofDays(1) else now
    val zones = async { load { api.zones() }.data }
    val stores = api.stores().map { store ->
        async {
            val slots = async { load { api.pickupSlots(store.id) }.data }
            val stock = load { api.stock(store.code, sku) }.data
            StoreStock(
                store,
                count = stock?.let { it.entries.find { entry -> entry.sku == sku }?.available ?: 0 },
                slot = slots.await().orEmpty().filter { it.available > 0 }
                    .mapNotNull { instantOf(it.startsAt) }.filter { it >= ready }.minOrNull(),
            )
        }
    }.awaitAll()
    val stocked = stores.filter { (it.count ?: 0) > 0 }.map { it.store.id }.toSet()
    val routes = zones.await().orEmpty()
    val namedAreas = routes.filter { !(if (locale == "vi") it.nameVi else it.nameEn).isNullOrEmpty() }
        .map { it.locality }.toSet()
    val namedRoutes = routes.filter { it.locality in namedAreas }.sortedBy { it.leadDays }
    val area = (namedRoutes.firstOrNull { it.storeId in stocked } ?: namedRoutes.firstOrNull())?.locality
    val answer = area?.let {
        load {
            val response = api.deliveryEstimate(sku, it)
            if (!response.isSuccessful) throw HttpException(response)
            response.body()
        }.data
    }
    Nearby(stores, answer?.takeIf { it.refusal == null }?.estimate)
}
