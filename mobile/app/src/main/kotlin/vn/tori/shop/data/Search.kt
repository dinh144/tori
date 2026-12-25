package vn.tori.shop.data

import vn.tori.shop.data.api.BikeCard
import java.text.Normalizer
import java.util.Locale

private val marks = Regex("\\p{Mn}+")

/** Lower case without accents, so "xe dap" finds "Xe đạp". */
private fun plain(text: String) =
    Normalizer.normalize(text, Normalizer.Form.NFD).replace(marks, "").lowercase(Locale.ROOT).replace('đ', 'd')

/** The products that have every typed word in their name, maker or type. */
fun search(cards: List<BikeCard>, query: String): List<BikeCard> {
    val words = plain(query).split(' ').filter { it.isNotEmpty() }
    return if (words.isEmpty()) cards else cards.filter { card ->
        val text = plain("${card.name} ${card.brand.orEmpty()} ${card.categoryName}")
        words.all { it in text }
    }
}
