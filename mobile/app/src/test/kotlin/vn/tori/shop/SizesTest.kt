package vn.tori.shop

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import vn.tori.shop.data.SizeFilter
import vn.tori.shop.data.filterSizes
import vn.tori.shop.data.isRealSize
import vn.tori.shop.data.sizeName
import vn.tori.shop.data.sizeRange
import vn.tori.shop.data.sortSizes

class SizesTest {
    @Test
    fun `sizes are sorted from small to large`() {
        assertEquals(listOf("XS", "S", "M/L", "XL"), sortSizes(listOf("XL", "S", "XS", "M/L")))
        assertEquals(listOf("48", "52", "56cm"), sortSizes(listOf("56cm", "48", "52")))
        assertEquals(listOf("Low handlebar", "Mid", "High"), sortSizes(listOf("High", "Low handlebar", "Mid")))
        assertEquals(listOf("Red", "Blue"), sortSizes(listOf("Red", "Blue")))
    }

    @Test
    fun `filter buttons join spellings and leave out one-size marks`() {
        assertEquals(
            listOf(SizeFilter("S", listOf("Small", "S")), SizeFilter("52", listOf("52")), SizeFilter("Thấp", listOf("Low"))),
            filterSizes(listOf("Low", "52", "Small", "OSFM", "S", "52"), vi = true),
        )
    }

    @Test
    fun `the range reads like the web`() {
        assertEquals("Cỡ S đến XL", sizeRange(listOf("XL", "S", "M"), true))
        assertEquals("Size 52", sizeRange(listOf("52"), false))
        assertEquals("Một cỡ", sizeRange(listOf("OSFM"), true))
        assertEquals("Handlebar: Low, High", sizeRange(listOf("High", "Low"), false))
        assertEquals("2 cỡ", sizeRange(listOf("Red", "Blue"), true))
        assertTrue(isRealSize("Mid handlebar"))
        assertFalse(isRealSize("Unisize"))
    }

    @Test
    fun `a size is told from the mark of a product with one size`() {
        for (size in listOf("S/M", "L/XL", "M/L", "ML", "M (54)", "S/M (51-57)", "L (29\")", "Regular", "XXXL", "56", "M/L 53-61CM", "Small", "Low handlebar")) {
            assertTrue(size, isRealSize(size))
        }
        for (size in listOf("OSFM", "Unisize", "One Size", "Black", "Black/Red", "UY (50", "S/", "Matte Black (M)", "")) {
            assertFalse(size, isRealSize(size))
        }
        assertEquals("Cỡ S/M", sizeRange(listOf("S/M"), true))
    }

    @Test
    fun `a size written in two ways has one filter button, up to 3XL`() {
        assertEquals(
            listOf(
                SizeFilter("2XS", listOf("XXS", "2XS")), SizeFilter("XS", listOf("XS")), SizeFilter("M/L", listOf("ML", "M/L")),
                SizeFilter("L", listOf("L")), SizeFilter("2XL", listOf("XXL", "2XL")), SizeFilter("3XL", listOf("3XL")),
            ),
            filterSizes(listOf("3XL", "XXL", "ML", "XXS", "2XL", "L", "M/L", "2XS", "XS"), vi = false),
        )
        assertEquals(listOf("2XS", "S", "XL", "2XL", "3XL"), sortSizes(listOf("2XL", "3XL", "S", "2XS", "XL")))
    }

    @Test
    fun `cards and product pages write a size as the filter does`() {
        assertEquals(listOf("2XS", "M/L", "2XL", "3XL", "2XL", "M"), listOf("XXS", "ML", "XXL", "XXXL", "2XL", "M").map { sizeName(it, true) })
        assertEquals("Sizes XS to 2XL", sizeRange(listOf("XXL", "XS", "M"), false))
    }
}
