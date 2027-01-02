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
import java.text.Collator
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

// Known maker values from frontend/src/spec-words.ts; keep the two tables in step.
private val englishSpecValues = mapOf(
    "Trọng lượng tối đa giới hạn: 125kg (gồm trọng lượng xe, người đạp xe, và hàng hóa vận chuyển trên xe)" to
        "Maximum weight 125 kg (bike, rider and cargo together)",
    "Trọng lượng tối đa giới hạn: 136kg (gồm trọng lượng xe, người đạp xe, và hàng hóa vận chuyển trên xe)" to
        "Maximum weight 136 kg (bike, rider and cargo together)",
    "Kích cỡ XS: Hợp kim nhôm Alpha Silver, ống ngang uốn cong, đi dây âm trong khung cho tăng tốc và cọc yên thủy lực, sẵn sàng gắn baga, chân chống, trục sau ThruSkew 135 x 5 mm. Kích cỡ S – XXL: Hợp kim nhôm Alpha Silver, đi dây âm trong khung cho tăng tốc và cọc yên thủy lực, sẵn sàng gắn baga, chân chống, trục sau ThruSkew 135 x 5 mm." to
        "Size XS: Alpha Silver aluminium, curved top tube, internal routing for the derailleur and dropper post, rack and kickstand mounts, 135 x 5 mm ThruSkew rear axle. Sizes S – XXL: Alpha Silver aluminium, internal routing for the derailleur and dropper post, rack and kickstand mounts, 135 x 5 mm ThruSkew rear axle.",
    "Kích cỡ XS, S: RockShox Judy – lò xo cơ học, chỉnh độ nén, khóa hành trình TurnKey, offset 42 mm cho bánh 27.5\", hành trình 100 mm, trục nhanh 100 mm. Kích cỡ M – XXL: RockShox Judy – lò xo cơ học, chỉnh độ nén, khóa hành trình TurnKey, offset 46 mm cho bánh 29\", hành trình 100 mm, trục nhanh 100 mm." to
        "Sizes XS, S: RockShox Judy, coil spring, preload, TurnKey lockout, 42 mm offset for 27.5\" wheels, 100 mm travel, 100 mm quick release. Sizes M – XXL: RockShox Judy, coil spring, preload, TurnKey lockout, 46 mm offset for 29\" wheels, 100 mm travel, 100 mm quick release.",
    "Formula DC-20, vỏ nhôm, 6 lỗ đĩa, trục ThruSkew 100 mm." to "Formula DC-20, alloy, 6-bolt disc, 100 mm ThruSkew axle.",
    "Kích cỡ XS, S: Formula DC-22, vỏ nhôm, 6 lỗ đĩa, tương thích líp Shimano 8/9/10, trục nhanh 135 x 5 mm. Kích cỡ M – XXL: Formula DC-22, vỏ nhôm, 6 lỗ đĩa, tương thích líp Shimano 8/9/10, trục nhanh 135 x 5 mm." to
        "Sizes XS, S: Formula DC-22, alloy, 6-bolt disc, for Shimano 8/9/10 cassettes, 135 x 5 mm quick release. Sizes M – XXL: Formula DC-22, alloy, 6-bolt disc, for Shimano 8/9/10 cassettes, 135 x 5 mm quick release.",
    "Trục nhanh 173 x 5 mm." to "Quick release, 173 x 5 mm.",
    "Kích cỡ XS – XXL: Bontrager Kovee, vành đôi, Tubeless Ready, van Presta, rộng trong 23 mm. Kích cỡ M – XXL: 32 lỗ; Các cỡ khác: 28 lỗ." to
        "Sizes XS – XXL: Bontrager Kovee, double-wall, Tubeless Ready, Presta valve, 23 mm internal width. Sizes M – XXL: 32 holes; other sizes: 28 holes.",
    "Kích cỡ XS, S: Maxxis Ikon, Tubeless Ready, vỏ EXO, gấp, 60 TPI, 27.5 x 2.35. Kích cỡ M – XXL: Maxxis Rekon Race, Tubeless Ready, vỏ EXO, gấp, 60 TPI, 29 x 2.35." to
        "Sizes XS, S: Maxxis Ikon, Tubeless Ready, EXO casing, folding, 60 TPI, 27.5 x 2.35. Sizes M – XXL: Maxxis Rekon Race, Tubeless Ready, EXO casing, folding, 60 TPI, 29 x 2.35.",
    "Shimano U6000, 10 tốc độ." to "Shimano U6000, 10-speed.",
    "Kích cỡ XS – ML: Shimano U4000, 1 đĩa 30 răng, chiều dài 170 mm. Kích cỡ L – XXL: Shimano U4000, 1 đĩa 30 răng, chiều dài 175 mm." to
        "Sizes XS – ML: Shimano U4000, single 30T ring, 170 mm length. Sizes L – XXL: Shimano U4000, single 30T ring, 175 mm length.",
    "Shimano, lắp ren, rộng 73 mm, trục 122,5 mm." to "Shimano, threaded, 73 mm wide, 122.5 mm axle.",
    "Shimano CUES LG300, LINKGLIDE, 11–48 răng, 10 tốc độ." to "Shimano CUES LG300, LINKGLIDE, 11–48T, 10-speed.",
    "VP-536, bản nhựa Nylon." to "VP-536, nylon platform.",
    "Bontrager Verse Short, thanh yên thép không gỉ." to "Bontrager Verse Short, stainless steel rails.",
    "Kích cỡ XS, S: TranzX JD-YSI34, hành trình 100 mm, đi dây âm, đường kính 34.9 mm, dài 350 mm. Kích cỡ M: Hành trình 125 mm, dài 405 mm. Kích cỡ ML – XL: Hành trình 150 mm, dài 456 mm. Kích cỡ XXL: Hành trình 170 mm, dài 500 mm." to
        "Sizes XS, S: TranzX JD-YSI34, 100 mm travel, internal routing, 34.9 mm diameter, 350 mm length. Size M: 125 mm travel, 405 mm length. Sizes ML – XL: 150 mm travel, 456 mm length. Size XXL: 170 mm travel, 500 mm length.",
    "Kích cỡ XS: Bontrager, hợp kim nhôm, đường kính 31.8 mm, độ vênh 5 mm, rộng 690 mm. Kích cỡ S: Rộng 720 mm, độ vênh 15 mm. Kích cỡ M – XXL: Rộng 750 mm, độ vênh 15 mm." to
        "Size XS: Bontrager alloy, 31.8 mm diameter, 5 mm rise, 690 mm width. Size S: 720 mm width, 15 mm rise. Sizes M – XXL: 750 mm width, 15 mm rise.",
    "Trek Line Comp, khóa vặn nhựa nylon." to "Trek Line Comp, nylon lock-on.",
    "Kích cỡ XS, S: Bontrager Comp, dài 35 mm, 7°, đường kính 31.8 mm. Kích cỡ M – L: Dài 50 mm, tương thích Blendr. XL: Dài 60 mm; XXL: Dài 70 mm." to
        "Sizes XS, S: Bontrager Comp, 35 mm length, 7°, 31.8 mm diameter. Sizes M – L: 50 mm length, Blendr compatible. XL: 60 mm length; XXL: 70 mm length.",
    "Loại bán tích hợp, đường kính 1-1/8\"." to "Semi-integrated, 1-1/8\".",
    "Đĩa thủy lực Shimano MT200." to "Shimano MT200 hydraulic disc.",
    "Tất cả kích cỡ: Shimano RT26, 6 lỗ, 160 mm. Kích cỡ M – XXL: Đĩa trước nâng lên 180 mm." to
        "All sizes: Shimano RT26, 6-bolt, 160 mm. Sizes M – XXL: 180 mm front rotor.",
    "Kích cỡ M – 15.00 kg (33.07 lbs)." to "Size M – 15.00 kg (33.07 lbs).",
    "Tổng trọng lượng tối đa (xe + người + hành lý): 136 kg." to "Maximum total weight (bike + rider + luggage): 136 kg.",
    "Alpha Silver Aluminum, khung xe trẻ em 20\"" to "Alpha Silver Aluminum, 20\" kids' frame",
    "Phuộc giảm xóc, cổ lái không ren, hành trình 35mm" to "Suspension fork, threadless steerer, 35mm travel",
    "Pat đề kiểu Trek ATB, 1 bu lông, màu bạc (không kèm đai ốc)" to "Trek ATB hanger, 1 bolt, silver (nut not included)",
    "Đệm 10mm, 1-1/8\", màu đen" to "10mm spacer, 1-1/8\", black",
    "FP-H801S, không ren, 1-1/8\", bạc đạn rời" to "FP-H801S, threadless, 1-1/8\", loose bearings",
    "Top cap 1-1/8\", màu đen" to "Top cap 1-1/8\", black",
    "Dẫn cáp dưới trục giữa" to "Cable guide under the bottom bracket",
    "Màu Marianas Blue TK547-P, bóng" to "Marianas Blue TK547-P, gloss",
    "Trek hợp kim cho xe 20\", dài 235mm" to "Trek alloy for 20\" bikes, 235mm length",
    "Shimano RV300, 7 tốc độ (dạng vặn)" to "Shimano RV300, 7-speed (twist)",
    "Shimano Tourney RD-TY300, 6/7 tốc độ" to "Shimano Tourney RD-TY300, 6/7-speed",
    "SunRun 14–28T, 7 tốc độ" to "SunRun 14–28T, 7-speed",
    "ProWheel hợp kim, đĩa 32T, có chắn đĩa, dài 127mm" to "ProWheel alloy, 32T ring with guard, 127mm length",
    "KMC Z7, 7 tốc độ" to "KMC Z7, 7-speed",
    "Trek platform cho trẻ em, ren 9/16" to "Trek kids' platform, 9/16 thread",
    "20\", moay-ơ đen, vành đen, 32 lỗ" to "20\", black hub, black rim, 32 holes",
    "Trục 3/8\"-26T, 32H" to "3/8\"-26T axle, 32H",
    "Trục 3/8\"-26T, 7-speed" to "3/8\"-26T axle, 7-speed",
    "Hợp kim 20\", 32 lỗ, van Schrader" to "Alloy 20\", 32 holes, Schrader valve",
    "20x2.25, van Schrader" to "20x2.25, Schrader valve",
    "Phanh V (V-brake) trước & sau" to "V-brakes, front & rear",
    "VBL212A, màu đen" to "VBL212A, black",
    "Thép, rộng 560mm, nâng 40mm, kẹp 25.4mm" to "Steel, 560mm width, 40mm rise, 25.4mm clamp",
    "Bontrager, kẹp 25.4mm, góc 15°, dài 60mm" to "Bontrager, 25.4mm clamp, 15°, 60mm length",
    "Tay nắm trẻ em, dài 130mm" to "Kids' grips, 130mm length",
    "Trek Precaliber 20, tích hợp tay cầm, cọc yên 27.2mm" to "Trek Precaliber 20, built-in handle, 27.2mm seatpost",
    "W591884, W230026, W579649… (tùy linh kiện)" to "W591884, W230026, W579649… (depends on the part)",
    "Một số linh kiện không có sẵn, chỉ mang tính tham khảo" to "Some parts are not available; for reference only",
    "Có thể thay thế linh kiện tương đương" to "Equivalent parts may be substituted",
)

/** Everything the maker lists, with known labels and values in the page's language. */
fun allSpecs(specs: JsonObject, vi: Boolean): List<Pair<String, String>> =
    specs.mapNotNull { (key, value) -> specValue(value, vi)?.let { specName(key, vi) to it } }

private fun specValue(value: JsonElement, vi: Boolean): String? {
    return when (value) {
        is JsonArray -> value.map { specValue(it, vi) ?: return null }.joinToString().ifEmpty { null }
        is JsonPrimitive -> when {
            value.isString -> value.content.trim().ifEmpty { null }?.let { if (vi) it else englishSpecValues[it] ?: it }
            value.booleanOrNull != null -> if (value.booleanOrNull == true) (if (vi) "Có" else "Yes") else if (vi) "Không" else "No"
            else -> value.doubleOrNull?.let { NumberFormat.getNumberInstance(if (vi) Locale.forLanguageTag("vi-VN") else Locale.US).format(it) }
        }
        else -> null
    }
}

/** [count] and [slot] are null when the shop did not say; nothing is guessed. */
data class StoreStock(val store: Store, val count: Int?, val slot: Instant?)

data class Nearby(val stores: List<StoreStock>, val areas: Map<String, String>) {
    val soonest get() = stores.filter { it.slot != null && (it.count ?: 0) > 0 }.minByOrNull { it.slot!! }
}

/** Stock and pickup times per store, and the named localities the customer can choose. */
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
    val collator = Collator.getInstance(Locale.forLanguageTag(locale))
    val areas = zones.await().orEmpty().mapNotNull { zone ->
        val name = if (locale == "vi") zone.nameVi else zone.nameEn
        name?.takeIf { it.isNotBlank() }?.let { zone.locality to it }
    }.sortedWith { a, b -> collator.compare(a.second, b.second) }.toMap()
    Nearby(stores, areas)
}

sealed interface DeliveryOffer {
    data class Quote(val estimate: DeliveryEstimate, val feeVnd: Long) : DeliveryOffer
    data class Refused(val reason: String) : DeliveryOffer
}

/** An offer covers one item and only the locality the customer selected. */
suspend fun deliveryOffer(api: ToriApi, sku: String, locality: String): DeliveryOffer? {
    val response = api.deliveryEstimate(sku, locality)
    if (!response.isSuccessful) throw HttpException(response)
    val answer = response.body() ?: return null
    answer.refusal?.let { return DeliveryOffer.Refused(it) }
    val estimate = answer.estimate ?: return null
    val fee = answer.feeVnd?.takeIf { it >= 0 } ?: return null
    return DeliveryOffer.Quote(estimate, fee)
}
