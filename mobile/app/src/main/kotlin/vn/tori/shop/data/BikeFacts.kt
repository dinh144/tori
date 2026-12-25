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
import vn.tori.shop.data.api.Store
import vn.tori.shop.data.api.ToriApi
import vn.tori.shop.data.api.data
import vn.tori.shop.data.api.load
import java.text.NumberFormat
import java.time.Duration
import java.time.Instant
import java.time.OffsetDateTime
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

/** Everything the maker lists, under the maker's own names. */
fun allSpecs(specs: JsonObject, vi: Boolean): List<Pair<String, String>> =
    specs.mapNotNull { (key, value) -> specValue(value, vi)?.let { key to it } }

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

data class Nearby(val stores: List<StoreStock>, val leadDays: Int?) {
    val soonest get() = stores.filter { it.slot != null && (it.count ?: 0) > 0 }.minByOrNull { it.slot!! }
}

/** Stock and pickup times per store, and how soon a delivery is ready. Fails only when the stores are unknown. */
suspend fun nearby(api: ToriApi, sku: String, now: Instant = Instant.now(), bike: Boolean = true): Nearby = coroutineScope {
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
                    .map { OffsetDateTime.parse(it.startsAt).toInstant() }.filter { it >= ready }.minOrNull(),
            )
        }
    }.awaitAll()
    Nearby(stores, zones.await()?.minOfOrNull { it.leadDays })
}
