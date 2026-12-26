package vn.tori.shop

import androidx.compose.ui.test.assertCountEquals
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isSelectable
import androidx.compose.ui.test.isSelected
import androidx.compose.ui.test.onAllNodesWithContentDescription
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextInput
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.LoadError
import vn.tori.shop.feature.catalogue.CatalogueScreen
import vn.tori.shop.feature.catalogue.CatalogueState
import vn.tori.shop.feature.catalogue.FilterSheet
import vn.tori.shop.feature.catalogue.Filters
import vn.tori.shop.feature.catalogue.Sort
import vn.tori.shop.ui.theme.ToriTheme

@RunWith(RobolectricTestRunner::class)
@Config(qualifiers = PHONE)
class CatalogueScreenTest {
    @get:Rule
    val rule = screenRule()

    private val filtered = mutableListOf<Filters>()
    private var opened: String? = null
    private var retried = false
    private var closed = false
    private var asked = false
    private var searchedOther = false

    private fun show(state: CatalogueState) = rule.setContent {
        ToriTheme {
            CatalogueScreen(state, { filtered += it }, { retried = true }, {}, { opened = it.slug }, onAsk = { asked = true }, onSearchOther = { searchedOther = true }, onOpen3dSample = null)
        }
    }

    @Test
    fun `shows every bike with its count and opens the tapped one`() {
        show(catalogue())
        rule.onNodeWithText("3 bikes").assertIsDisplayed()
        rule.onNodeWithText("Sizes S to L").assertIsDisplayed()
        rule.onNodeWithText("Out of stock").assertIsDisplayed()
        rule.onNodeWithText("Sample Road 2").performClick()
        assertEquals("sample-road", opened)
    }

    @Test
    fun `a bike without a photo gets a quiet stand-in`() {
        show(catalogue())
        rule.onAllNodesWithContentDescription("No photo yet", useUnmergedTree = true).assertCountEquals(3)
    }

    @Test
    fun `a type filters by that type and drops the chosen size`() {
        show(catalogue().copy(filters = Filters(sizes = listOf("S"))))
        // The tiles name their type too; the chip is the one that can be chosen.
        rule.onNode(hasText("Road") and isSelectable()).performClick()
        assertEquals(listOf(Filters(category = "road")), filtered)
    }

    @Test
    fun `filters in use are removed one at a time or all at once`() {
        show(catalogue().copy(filters = Filters(category = "city", inStock = true)))
        rule.onNodeWithText("Filters (2)").assertIsDisplayed()
        rule.onNodeWithContentDescription("Remove filter: In stock").performClick()
        rule.onNodeWithText("Clear filters").performClick()
        assertEquals(listOf(Filters(category = "city"), Filters()), filtered)
    }

    @Test
    fun `typed words filter and can be cleared, and clearing the filters keeps them and the order`() {
        show(catalogue().copy(filters = Filters(inStock = true, query = "road", sort = Sort.PRICE_UP)))
        rule.onNodeWithText("Search by name, brand or SKU").performTextInput("x")
        rule.onNodeWithContentDescription("Clear the search").performClick()
        rule.onNodeWithText("Clear filters").performClick()
        assertTrue("x" in filtered.first().query)
        assertEquals(Filters(query = "road", sort = Sort.PRICE_UP), filtered.last())
        assertEquals("", filtered[1].query)
    }

    @Test
    fun `the order is chosen from a menu that marks the present one`() {
        show(catalogue().copy(filters = Filters(sort = Sort.PRICE_UP)))
        rule.onNodeWithContentDescription("Sort by: Price: low to high").performClick()
        rule.onNode(hasText("Price: low to high") and isSelected()).assertIsDisplayed()
        rule.onNodeWithText("Price: high to low").performClick()
        rule.onNodeWithContentDescription("Sort by: Price: low to high").performClick()
        rule.onNodeWithText("Default").performClick()
        assertEquals(listOf(Filters(sort = Sort.PRICE_DOWN), Filters()), filtered)
    }

    @Test
    fun `brand and colour are chosen in the sheet`() {
        val coloured = cards().map { it.copy(brand = "Sample", colours = listOf("black", "red")) }
        show(catalogue().copy(all = coloured))
        rule.onNodeWithText("Filters").performClick()
        rule.onNodeWithText("Sample").performScrollTo().performClick()
        rule.onNodeWithText("Red").performScrollTo().performClick()
        assertEquals(listOf(Filters(brand = "Sample"), Filters(colour = "red")), filtered)
    }

    @Test
    fun `a brand and a colour in use are removed one at a time`() {
        show(catalogue().copy(filters = Filters(brand = "Sample", colour = "red")))
        rule.onNodeWithText("Filters (2)").assertIsDisplayed()
        rule.onNodeWithContentDescription("Remove filter: Brand Sample").performClick()
        rule.onNodeWithContentDescription("Remove filter: Colour Red").performClick()
        assertEquals(listOf(Filters(colour = "red"), Filters(brand = "Sample")), filtered)
    }

    @Test
    fun `words that find no bike can be looked for in the gear`() {
        show(catalogue().copy(filters = Filters(query = "helmet"), bikes = Load.Ready(emptyList())))
        rule.onNodeWithText("Search in Gear").performClick()
        assertTrue(searchedOther)
    }

    @Test
    fun `with very large text the filters, the order and the assistant are still in view`() {
        RuntimeEnvironment.setFontScale(2f)
        show(catalogue())
        listOf("Filters", "Sort", "Ask AI").forEach { rule.onNodeWithText(it).assertIsDisplayed() }
    }

    @Test
    fun `the assistant is one tap away`() {
        show(catalogue())
        rule.onNodeWithText("Ask AI").performClick()
        assertTrue(asked)
    }

    @Test
    fun `gear is counted as products`() {
        show(catalogue().copy(gear = true))
        rule.onNodeWithText("Gear").assertIsDisplayed()
        rule.onNodeWithText("3 products").assertIsDisplayed()
    }

    @Test
    fun `a list that did not load says why and tries again`() {
        show(CatalogueState(bikes = Load.Failed(LoadError.OFFLINE)))
        rule.onNodeWithText("No connection. Check your network and try again.").assertIsDisplayed()
        rule.onNodeWithText("Try again").performClick()
        assertTrue(retried)
    }

    @Test
    fun `the filter sheet opens from the list and every choice filters at once`() {
        show(catalogue())
        rule.onNodeWithText("Filters").performClick()
        rule.onNodeWithText("Show bikes (3)").assertIsDisplayed()
        rule.onNodeWithText("M").performClick()
        rule.onNodeWithText("In stock").performClick()
        rule.onNodeWithText("Hanoi").performClick()
        rule.onNodeWithText("Minimum price (VND)").performTextInput("1.000.000")
        assertEquals(
            listOf(Filters(sizes = listOf("M")), Filters(inStock = true), Filters(store = "hn"), Filters(minPrice = 1_000_000)),
            filtered,
        )
    }

    @Test
    fun `the filter sheet marks a minimum above the maximum and closes with its button`() {
        rule.setContent {
            ToriTheme {
                FilterSheet(catalogue().copy(filters = Filters(minPrice = 5_000_000, maxPrice = 1_000_000)), { filtered += it }, { closed = true })
            }
        }
        rule.onAllNodesWithText("The minimum price is above the maximum.").assertCountEquals(2)
        rule.onNodeWithText("Show bikes (3)").performClick()
        assertTrue(closed)
    }
}
