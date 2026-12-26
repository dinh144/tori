package vn.tori.shop.data

// The rules of frontend/src/variant-choices.ts; change both together.

private val letters = listOf("XXS", "2XS", "XS", "S", "S/M", "M", "ML", "M/L", "L", "XL", "XXL", "2XL", "XXXL", "3XL")
// Makers write one size in two ways; the shop shows one name for both.
private val sameSize = mapOf("XXS" to "2XS", "ML" to "M/L", "XXL" to "2XL", "XXXL" to "3XL")
private val order = listOf("Low", "Small", "Mid", "Medium", "High", "Large")
private val names = mapOf(
    "Low" to ("Thấp" to "Low"), "Mid" to ("Vừa" to "Mid"), "High" to ("Cao" to "High"),
    "Small" to ("S" to "S"), "Medium" to ("M" to "M"), "Large" to ("L" to "L"),
)
private val leadingNumber = Regex("""^\s*\d+(\.\d+)?""")
private val realSize = Regex("""^[^(]*\d[^(]*$|^(ML|Regular|(X{0,3}[SL]|M)(/(X{0,3}[SL]|M))?( \(.*)?)$""")
private val handlebar = Regex("""^(Low|Mid|High)( handlebar)?$""")

private fun plain(size: String) = size.removeSuffix(" handlebar")
private fun number(size: String) = leadingNumber.find(size)?.value?.trim()?.toDouble() ?: 0.0

/** Smallest first; sizes without a known order keep the shop's, and then the same list comes back. */
fun sortSizes(sizes: List<String>): List<String> {
    for (known in listOf(letters, order)) {
        if (sizes.all { plain(it) in known }) return sizes.sortedBy { known.indexOf(plain(it)) }
    }
    return if (sizes.all { number(it) > 0 }) sizes.sortedBy(::number) else sizes
}

/** A size as the shop writes it. Brompton sizes are handlebar heights. */
fun sizeName(size: String, vi: Boolean): String =
    sameSize[size] ?: names[plain(size)]?.let { if (vi) it.first else it.second } ?: size

/** False for what makers write when a product has one size: "OSFM", "Unisize", a colour name. */
fun isRealSize(size: String) = plain(size) in names || realSize.containsMatchIn(size)

fun isHandlebar(size: String) = handlebar.matches(size)

/** One filter button. Makers write one size in more than one way ("S", "Small"); it stands for all of them. */
data class SizeFilter(val label: String, val values: List<String>)

/** Letters, then numbers, then handlebar heights. One-size marks are left out. */
fun filterSizes(sizes: List<String>, vi: Boolean): List<SizeFilter> {
    val heights = listOf("Low", "Thấp", "Mid", "Vừa", "High", "Cao")
    fun rank(label: String) = when {
        label in letters -> letters.indexOf(label)
        else -> label.toIntOrNull()?.takeIf { it != 0 } ?: (1000 + heights.indexOf(label))
    }
    return sizes.distinct()
        .filter { it in letters || it.all(Char::isDigit) && it.isNotEmpty() || plain(it) in names }
        .groupBy { sizeName(it, vi) }
        .map { (label, values) -> SizeFilter(label, values) }
        .sortedBy { rank(it.label) }
}

/** The sizes of one product in a few words. */
fun sizeRange(sizes: List<String>, vi: Boolean): String {
    val sorted = sortSizes(sizes)
    val shown = sorted.map { sizeName(it, vi) }.distinct()
    val title = if (sizes.any(::isHandlebar)) (if (vi) "Tay lái" else "Handlebar") else if (vi) "Cỡ" else "Size"
    return when {
        shown.size < 2 -> if (shown.isNotEmpty() && isRealSize(sizes[0])) "$title ${shown[0]}" else if (vi) "Một cỡ" else "One size"
        sizes.any(::isHandlebar) -> "$title: ${shown.joinToString()}"
        sorted === sizes -> if (vi) "${shown.size} cỡ" else "${shown.size} sizes"
        else -> if (vi) "Cỡ ${shown.first()} đến ${shown.last()}" else "Sizes ${shown.first()} to ${shown.last()}"
    }
}
