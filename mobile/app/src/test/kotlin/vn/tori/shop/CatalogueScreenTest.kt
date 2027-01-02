package vn.tori.shop

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.width
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.text.TextLayoutResult
import androidx.compose.ui.test.assertCountEquals
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isSelectable
import androidx.compose.ui.test.onAllNodesWithContentDescription
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.test.performSemanticsAction
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.dp
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.LoadError
import vn.tori.shop.feature.catalogue.CatalogueScreen
import vn.tori.shop.feature.catalogue.CatalogueState
import vn.tori.shop.feature.catalogue.FilterSheet
import vn.tori.shop.feature.catalogue.Filters
import vn.tori.shop.ui.theme.ToriTheme
import vn.tori.shop.ui.common.Tab
import vn.tori.shop.ui.common.Tabs

@RunWith(RobolectricTestRunner::class)
@Config(qualifiers = PHONE)
class CatalogueScreenTest {
    @get:Rule
    val rule = screenRule()

    private val filtered = mutableListOf<Filters>()
    private var opened: String? = null
    private var retried = false
    private var closed = false

    @Test
    @Config(qualifiers = "+night")
    fun `Workshop fits one line at 390 dp and large text`() {
        var selected = Tab.GEAR
        rule.setContent {
            ToriTheme {
                CompositionLocalProvider(LocalDensity provides Density(LocalDensity.current.density, fontScale = 1.3f)) {
                    Box(Modifier.width(390.dp)) { Tabs(Tab.GEAR, 0) { selected = it } }
                }
            }
        }
        val layouts = mutableListOf<TextLayoutResult>()
        rule.onNodeWithText("Workshop", useUnmergedTree = true)
            .performSemanticsAction(SemanticsActions.GetTextLayoutResult) { it(layouts) }
        val label = layouts.single()
        assertEquals(1, label.lineCount)
        assertFalse(label.isLineEllipsized(0))
        assertFalse(label.didOverflowWidth)
        rule.onNodeWithText("Workshop").performClick()
        assertEquals(Tab.WORKSHOP, selected)
    }

    private fun show(state: CatalogueState) = rule.setContent {
        ToriTheme {
            CatalogueScreen(state, { filtered += it }, { retried = true }, {}, { opened = it.slug }, onOpen3dSample = null)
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
    fun `English bikes show the VND price when USD is missing and refuse an unknown price`() {
        val state = catalogue()
        val fallback = state.all[0].copy(fromPriceUsdMinor = null, usdRate = null, priceConverted = true)
        val unverified = state.all[1].copy(fromPriceVnd = null, fromPriceUsdMinor = null, usdRate = null)
        val bikes = listOf(fallback, unverified)
        show(state.copy(bikes = Load.Ready(bikes), all = bikes))
        rule.onNodeWithText("≈\u00a0₫12,900,000").assertIsDisplayed()
        rule.onNodeWithText("Price unverified").assertIsDisplayed()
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
    fun `typed words narrow the list and can be cleared, and clearing the filters keeps them`() {
        show(catalogue().copy(filters = Filters(inStock = true, query = "road")))
        rule.onNodeWithText("1 bike").assertIsDisplayed()
        rule.onNodeWithText("Sample City 3").assertDoesNotExist()
        rule.onNodeWithText("Search by name or maker").performTextInput("x")
        rule.onNodeWithContentDescription("Clear the search").performClick()
        rule.onNodeWithText("Clear filters").performClick()
        assertEquals(listOf("", "road"), filtered.drop(1).map { it.query })
        assertTrue("x" in filtered.first().query)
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
