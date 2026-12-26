package vn.tori.shop

import org.junit.Assert.assertEquals
import org.junit.Test
import vn.tori.shop.data.search

class SearchTest {
    private val list = cards(vi = true) + cards(vi = true)[0].copy(slug = "helmet", name = "Kudo MIPS", brand = "Fizik", categoryName = "Mũ bảo hiểm")

    private fun found(query: String) = search(list, query).map { it.slug }

    @Test
    fun `words are found without accents, in any order and in the maker's name`() {
        assertEquals(listOf("sample-road", "sample-gravel"), found("sample duong")) // "Đường trường" and "Đường sỏi"
        assertEquals(listOf("sample-road"), found(" ROAD  sample"))
        assertEquals(listOf("helmet"), found("fizik mu"))
        assertEquals(emptyList<String>(), found("sample fizik"))
    }

    @Test
    fun `nothing typed shows everything`() = assertEquals(list, search(list, "  "))
}
