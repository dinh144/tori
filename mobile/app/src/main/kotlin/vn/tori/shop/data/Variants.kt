package vn.tori.shop.data

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import vn.tori.shop.data.api.BikeDetail
import vn.tori.shop.data.api.Variant

// The rules of frontend/src/variant-choices.ts and media.tsx; change both together.

/** One thing the buyer chooses: the colour, the size, or an option only this maker has. */
data class Question(val key: String, val values: List<String>)

private val width = Regex("""^\d+\s*mm$""")

/** The options a buyer chooses one after the other: the colour first, the size last. */
fun questions(variants: List<Variant>): List<Question> = variants
    .flatMap { it.options.keys }.distinct()
    .sortedBy { if (it == "finish") 0 else if (it == "size") 2 else 1 }
    .map { key ->
        val values = variants.mapNotNull { it.options[key] }.filter { it.isNotEmpty() && it != "standard" }.distinct()
        Question(key, if (key == "size") sortSizes(values) else values)
    }
    .filter { it.values.isNotEmpty() }

/** The variant with this value and everything else as chosen now; null when the shop has no such pair. */
fun pairedVariant(variants: List<Variant>, current: Variant, key: String, value: String): Variant? =
    (current.options + (key to value)).let { wanted -> variants.find { it.options == wanted } }

/** The variant to show after choosing this value: the same pair when it exists, or else one that can be bought. */
fun chooseVariant(variants: List<Variant>, current: Variant, key: String, value: String): Variant {
    val having = variants.filter { it.options[key] == value }
    return pairedVariant(variants, current, key, value) ?: having.find { it.purchasable } ?: having.firstOrNull() ?: current
}

/** What a visitor sees first: something in stock, in a colour that has a photo. */
fun firstVariant(bike: BikeDetail): Variant? {
    val inStock = bike.variants.filter { it.available > 0 }
    val pictured = cataloguePhotos(bike).mapNotNull { it.colour }
    return inStock.find { it.options["finish"] in pictured } ?: inStock.firstOrNull() ?: bike.variants.firstOrNull()
}

fun questionName(question: Question, vi: Boolean) = when {
    question.key == "size" && question.values.any(::isHandlebar) -> if (vi) "Tay lái" else "Handlebar"
    question.key == "size" -> if (vi) "Cỡ" else "Size"
    question.key == "finish" && question.values.all(width::matches) -> if (vi) "Bề rộng" else "Width"
    question.key == "finish" -> if (vi) "Màu" else "Colour"
    else -> question.key
}

data class Photo(val url: String, val colour: String?, val alt: String? = null)

/** The staff's own photos, else the reviewed ones of this colour, else the catalogue's with the chosen colour first. */
fun photos(bike: BikeDetail, variant: Variant?): List<Photo> {
    if (bike.photos.isNotEmpty()) return bike.photos.map { Photo(it.url, null, it.alt) }
    variant?.media?.let { media -> return (listOf(media.posterPath) + media.anglePaths).map { Photo(it, null) } }
    val finish = variant?.options?.get("finish")
    return cataloguePhotos(bike).sortedBy { it.colour == null || it.colour != finish }.distinctBy { it.url }
}

/** Only files on the shop's own server, as on the web. */
private fun cataloguePhotos(bike: BikeDetail) = (bike.provenance["photos"] as? JsonArray).orEmpty().mapNotNull { item ->
    val photo = item as? JsonObject
    val url = photo.text("url")?.takeIf { it.startsWith("/photos/") } ?: return@mapNotNull null
    Photo(url, photo.text("color"))
}

fun isConverted(bike: BikeDetail) =
    ((bike.provenance["price"] as? JsonObject)?.get("converted") as? JsonPrimitive)?.booleanOrNull == true

private fun JsonObject?.text(key: String) = (this?.get(key) as? JsonPrimitive)?.takeIf { it.isString }?.content

/** The options of one bought variant in a line: "Cỡ M, Bronze". */
fun optionText(options: Map<String, String>, vi: Boolean): String =
    options.keys.sortedBy { if (it == "size") 0 else if (it == "finish") 2 else 1 }
        .mapNotNull { key -> options.getValue(key).takeIf { it.isNotEmpty() && it != "standard" }?.let { key to it } }
        .joinToString { (key, value) ->
            when {
                key == "size" && !isRealSize(value) -> if (vi) "Một cỡ" else "One size"
                key == "finish" && !width.matches(value) -> value
                else -> "${questionName(Question(key, listOf(value)), vi)} ${sizeName(value, vi)}"
            }
        }
