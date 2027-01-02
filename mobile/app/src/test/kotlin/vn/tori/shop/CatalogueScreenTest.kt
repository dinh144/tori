package vn.tori.shop

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.width
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.text.TextLayoutResult
import androidx.compose.ui.test.assertCountEquals
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsFocused
import androidx.compose.ui.test.assertIsNotDisplayed
import androidx.compose.ui.test.assertIsNotSelected
import androidx.compose.ui.test.assertIsSelected
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasScrollToIndexAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isSelectable
import androidx.compose.ui.test.onAllNodesWithContentDescription
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performScrollToIndex
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.test.performSemanticsAction
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.dp
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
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
import vn.tori.shop.ui.theme.ToriTheme
import vn.tori.shop.ui.common.Tab
import vn.tori.shop.ui.common.TabRail
import vn.tori.shop.ui.common.Tabs

@RunWith(RobolectricTestRunner::class)
@Config(qualifiers = PHONE)
class CatalogueScreenTest {
    @get:Rule
    val rule = screenRule()

    private val filtered = mutableListOf<Filters>()
    private var opened: String? = null
    private var retried = false
    private var openedAssistant = false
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
        assertWholeTabLabels(listOf("Bikes", "Gear", "Workshop", "Cart", "Account"))
        rule.onNodeWithText("Workshop").performClick()
        assertEquals(Tab.WORKSHOP, selected)
    }

    @Test
    @Config(qualifiers = "+vi")
    fun `all Vietnamese tabs fit at 390 dp and large text`() {
        rule.setContent {
            ToriTheme {
                CompositionLocalProvider(LocalDensity provides Density(LocalDensity.current.density, fontScale = 1.3f)) {
                    Box(Modifier.width(390.dp)) { Tabs(Tab.GEAR, 0) {} }
                }
            }
        }
        assertWholeTabLabels(listOf("Xe đạp", "Phụ kiện", "Xưởng xe", "Giỏ hàng", "Tài khoản"))
    }

    private fun assertWholeTabLabels(labels: List<String>) {
        for (text in labels) {
            val layouts = mutableListOf<TextLayoutResult>()
            rule.onNodeWithText(text, useUnmergedTree = true)
                .performSemanticsAction(SemanticsActions.GetTextLayoutResult) { it(layouts) }
            val label = layouts.single()
            assertEquals(text, 1, label.lineCount)
            assertFalse(text, label.isLineEllipsized(0))
            assertFalse(text, label.didOverflowWidth)
        }
    }

    @Test
    fun `all destinations stay reachable in a short rail`() {
        var selected = Tab.GEAR
        rule.setContent {
            ToriTheme {
                Box(Modifier.height(200.dp)) { TabRail(Tab.GEAR, 0) { selected = it } }
            }
        }
        rule.onNodeWithText("Bikes").assertIsDisplayed()
        rule.onNodeWithText("Account").performScrollTo().assertIsDisplayed().performClick()
        assertEquals(Tab.ACCOUNT, selected)
    }

    private fun show(state: CatalogueState, fontScale: Float = 1f) = rule.setContent {
        ToriTheme {
            CompositionLocalProvider(LocalDensity provides Density(LocalDensity.current.density, fontScale)) {
                CatalogueScreen(
                    state, { filtered += it }, { retried = true }, {}, { opened = it.slug },
                    onOpen3dSample = null, onAssistant = { openedAssistant = true },
                )
            }
        }
    }

    @Test
    fun `shows every bike with its count and opens the tapped one`() {
        show(catalogue())
        rule.onNodeWithText("3 bikes").assertIsDisplayed()
        rule.onNodeWithText("Sizes S to L").assertIsDisplayed()
        rule.onNodeWithText("Out of stock").assertIsDisplayed()
        val tile = rule.onNode(hasText("Sample Road 2") and hasClickAction())
        assertEquals("View bike", tile.fetchSemanticsNode().config[SemanticsActions.OnClick].label)
        tile.performClick()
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
        rule.onAllNodesWithText("Prices shown in VND").assertCountEquals(1)
        rule.onNodeWithText("$0.00").assertDoesNotExist()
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
        rule.onNodeWithText("Search by name or brand").performTextInput("x")
        rule.onNodeWithContentDescription("Clear the search").performClick()
        rule.onNodeWithText("Clear filters").performClick()
        assertEquals(listOf("", "road"), filtered.drop(1).map { it.query })
        assertTrue("x" in filtered.first().query)
    }

    @Test
    fun `gear tiles open one product and show only meaningful sizes`() {
        val state = gearCatalogue()
        show(state.copy(filters = Filters(category = "accessory"), bikes = Load.Ready(state.all.take(2))))
        rule.onNodeWithText("Gear").assertIsDisplayed()
        rule.onNodeWithText("2 products").assertIsDisplayed()
        rule.onAllNodesWithText("Accessories", useUnmergedTree = true).assertCountEquals(1)
        rule.onNodeWithText("One size").assertDoesNotExist()
        rule.onNodeWithText("Size M").assertIsDisplayed()
        rule.onNodeWithText("62 in stock").assertIsDisplayed()
        val tile = rule.onNode(hasText("Handlebar bottle cage clamp") and hasClickAction())
        assertEquals("View product", tile.fetchSemanticsNode().config[SemanticsActions.OnClick].label)
        tile.performClick()
        assertEquals("sample-clamp", opened)
    }

    @Test
    @Config(qualifiers = "en-rUS-w390dp-h844dp-mdpi")
    fun `English gear shows supplied prices on one baseline and leaves an unknown price unverified`() {
        val state = gearCatalogue()
        show(state.copy(bikes = Load.Ready(listOf(state.all[0], state.all[2]))))
        val supplied = rule.onNodeWithText("₫125,000", useUnmergedTree = true).assertIsDisplayed()
        val unknown = rule.onNodeWithText("Price unverified", useUnmergedTree = true).assertIsDisplayed()
        assertEquals(supplied.fetchSemanticsNode().boundsInRoot.top, unknown.fetchSemanticsNode().boundsInRoot.top, 0f)
        rule.onAllNodesWithText("Prices shown in VND").assertCountEquals(1)
        rule.onNodeWithText("$0.00").assertDoesNotExist()
    }

    @Test
    @Config(qualifiers = "en-rUS-w768dp-h390dp-land-night-mdpi")
    fun `gear toolbar and filters scroll off short landscape windows together`() {
        show(gearCatalogue())
        rule.onNodeWithContentDescription("Open Tori AI assistant").assertIsDisplayed()
        rule.onNodeWithText("Search by name or brand").assertIsDisplayed()
        rule.onNodeWithText("Filters").assertIsDisplayed()
        rule.onNode(hasScrollToIndexAction()).performScrollToIndex(2)
        rule.onNodeWithText("Handlebar bottle cage clamp").assertIsDisplayed()
        rule.onNodeWithText("Search by name or brand").assertIsNotDisplayed()
        rule.onNodeWithText("Filters").assertIsNotDisplayed()
        rule.onNodeWithContentDescription("Open Tori AI assistant").assertIsNotDisplayed()
    }

    @Test
    fun `the gear grid uses one column at 390 dp and 1 point 3 font scale`() {
        val state = gearCatalogue()
        show(state.copy(bikes = Load.Ready(state.all.take(2))), fontScale = 1.3f)
        val grid = rule.onNode(hasScrollToIndexAction())
        grid.performScrollToIndex(2)
        val first = rule.onNode(hasText("Handlebar bottle cage clamp") and hasClickAction())
            .fetchSemanticsNode().boundsInRoot
        grid.performScrollToIndex(3)
        val second = rule.onNode(hasText("Double pannier") and hasClickAction())
            .fetchSemanticsNode().boundsInRoot
        assertEquals(first.left, second.left, 0f)
        assertEquals(first.width, second.width, 0f)
        assertTrue(first.width > 200f)
    }

    @Test
    fun `missing gear search results clear the query while keeping the category`() {
        show(gearCatalogue().copy(filters = Filters(category = "accessory", query = "missing gear")))
        rule.onNodeWithText("No gear found").assertIsDisplayed()
        rule.onNodeWithText("Clear the search").performClick()
        assertEquals(listOf(Filters(category = "accessory")), filtered)
    }

    @Test
    fun `a failed gear load keeps the category and query for retry`() {
        val filters = Filters(category = "accessory", query = "bottle")
        show(gearCatalogue().copy(filters = filters, bikes = Load.Failed(LoadError.SERVER)))
        rule.onNodeWithText("Couldn’t load gear").assertIsDisplayed()
        rule.onNodeWithText("bottle").assertIsDisplayed()
        rule.onNodeWithContentDescription("Remove filter: Accessories").assertIsDisplayed()
        rule.onNodeWithText("Try again").performClick()
        assertTrue(retried)
        assertTrue(filtered.isEmpty())
    }

    @Test
    fun `gear loading keeps search and categories above its status`() {
        show(gearCatalogue().copy(bikes = Load.Loading))
        val status = rule.onNodeWithText("Loading gear…").assertIsDisplayed()
        val categories = rule.onNode(hasText("Accessories") and isSelectable()).assertIsDisplayed()
        assertTrue(categories.fetchSemanticsNode().boundsInRoot.bottom < status.fetchSemanticsNode().boundsInRoot.top)
        rule.onNodeWithText("Search by name or brand").assertIsDisplayed()
    }

    @Test
    fun `assistant is available above search even while the catalogue loads`() {
        show(CatalogueState())
        val assistant = rule.onNodeWithContentDescription("Open Tori AI assistant")
        val search = rule.onNodeWithText("Search by name or brand")
        assertTrue(assistant.fetchSemanticsNode().boundsInRoot.bottom <= search.fetchSemanticsNode().boundsInRoot.top)
        assistant.performClick()
        assertTrue(openedAssistant)
        rule.onNodeWithText("Loading bikes…").assertIsDisplayed()
    }

    @Test
    fun `an unmatched query offers to clear search without dropping stock filters`() {
        show(catalogue().copy(filters = Filters(inStock = true, query = "missing model")))
        rule.onNodeWithText("No bikes found").assertIsDisplayed()
        rule.onNodeWithText("Clear the search").performClick()
        assertEquals(listOf(Filters(inStock = true)), filtered)
    }

    @Test
    fun `a list that did not load keeps the query and offers retry`() {
        show(CatalogueState(filters = Filters(query = "road"), bikes = Load.Failed(LoadError.OFFLINE)))
        rule.onNodeWithText("road").assertIsDisplayed()
        rule.onNodeWithText("No connection. Check your network and try again.").assertIsDisplayed()
        rule.onNodeWithText("Try again").performClick()
        assertTrue(retried)
    }

    @Test
    fun `the filter sheet opens from the list and every choice filters at once`() {
        show(catalogue())
        rule.onNodeWithText("Filters").performClick()
        rule.onNodeWithText("Show results (3)").assertIsDisplayed()
        rule.onNodeWithText("M").performClick()
        rule.onNodeWithText("In stock").performScrollTo().performClick()
        rule.onNodeWithText("Hanoi").performScrollTo().performClick()
        rule.onNodeWithText("Min").performScrollTo().performTextInput("1.000.000")
        assertEquals(
            listOf(Filters(sizes = listOf("M")), Filters(inStock = true), Filters(store = "hn"), Filters(minPrice = 1_000_000)),
            filtered,
        )
    }

    @Test
    @Config(qualifiers = "vi-w390dp-h560dp-mdpi")
    fun `the sheet separates measurements and applies only one size across groups`() {
        val fixture = filterCatalogue(vi = true)
        val state = mutableStateOf(fixture)
        rule.setContent {
            ToriTheme {
                FilterSheet(state.value, { state.value = fixture.copy(filters = it) }, {}, { closed = true })
            }
        }
        val letter = rule.onNodeWithText("S")
        val number = rule.onNodeWithText("52")
        val height = rule.onNodeWithText("Thấp")
        assertTrue(letter.fetchSemanticsNode().boundsInRoot.bottom <= number.fetchSemanticsNode().boundsInRoot.top)
        rule.onNodeWithText("Tay lái").assertIsDisplayed()
        number.performClick().assertIsSelected()
        height.performClick().assertIsSelected()
        number.assertIsNotSelected()
        assertEquals(listOf("Low", "Low handlebar"), state.value.filters.sizes)
        val clear = rule.onNodeWithText("Xóa bộ lọc").assertIsDisplayed()
        val results = rule.onNodeWithText("Xem kết quả (4)").assertIsDisplayed()
        val clearPosition = clear.fetchSemanticsNode().boundsInRoot.top
        val resultsPosition = results.fetchSemanticsNode().boundsInRoot.bottom
        rule.onNodeWithText("Hà Nội").performScrollTo().assertIsDisplayed()
        letter.assertIsNotDisplayed()
        assertEquals(clearPosition, clear.fetchSemanticsNode().boundsInRoot.top)
        assertEquals(resultsPosition, results.fetchSemanticsNode().boundsInRoot.bottom)
        results.performClick()
        assertTrue(closed)
    }

    @Test
    @Config(qualifiers = "en-rUS-w390dp-h844dp-mdpi")
    fun `price inputs share a row at normal scale`() {
        rule.setContent { ToriTheme { FilterSheet(catalogue(), {}, {}, {}) } }
        val min = rule.onNodeWithText("Min").fetchSemanticsNode().boundsInRoot
        val max = rule.onNodeWithText("Max").fetchSemanticsNode().boundsInRoot
        assertEquals(min.top, max.top)
        assertTrue(min.right < max.left)
    }

    @Test
    @Config(qualifiers = "en-rUS-w390dp-h844dp-mdpi")
    fun `reversed prices stack at large scale and the results action focuses the maximum without closing`() {
        // The sheet is a window of its own, which takes the scale of the phone.
        RuntimeEnvironment.setFontScale(2f)
        rule.setContent {
            ToriTheme {
                FilterSheet(
                    CatalogueState(filters = Filters(minPrice = 5_000_000, maxPrice = 1_000_000)),
                    { filtered += it }, {}, { closed = true },
                )
            }
        }
        val min = rule.onNodeWithText("Min").fetchSemanticsNode()
        val max = rule.onNodeWithText("Max")
        // Not boundsInRoot, which the scrolling sheet cuts off.
        assertTrue(min.positionInRoot.y + min.size.height <= max.fetchSemanticsNode().positionInRoot.y)
        rule.onAllNodesWithText("Maximum must equal or exceed minimum.").assertCountEquals(1)
        rule.onNodeWithText("Filtering…").assertDoesNotExist()
        rule.onNodeWithText("Show results").performClick()
        max.assertIsFocused()
        assertFalse(closed)
        assertTrue(filtered.isEmpty())
    }

    @Test
    fun `the gear sheet distinguishes loading failure and empty while clear keeps search`() {
        val fixture = gearCatalogue()
        val filters = Filters(inStock = true, query = "bottle")
        val state = mutableStateOf(fixture.copy(filters = filters, bikes = Load.Loading))
        rule.setContent {
            ToriTheme {
                FilterSheet(state.value, { filtered += it }, { retried = true }, {})
            }
        }
        rule.onNodeWithText("Handlebar").assertDoesNotExist()
        rule.onNodeWithText("Filtering…").assertIsDisplayed()
        rule.onNodeWithText("Show results (4)").assertDoesNotExist()
        rule.runOnIdle { state.value = state.value.copy(bikes = Load.Failed(LoadError.OFFLINE)) }
        rule.onNodeWithText("Couldn’t filter results").assertIsDisplayed()
        rule.onNodeWithText("Try again").performClick()
        assertTrue(retried)
        rule.runOnIdle { state.value = state.value.copy(bikes = Load.Ready(emptyList())) }
        rule.onNodeWithText("No matches").assertIsDisplayed()
        rule.onNodeWithText("Clear filters").performClick()
        assertEquals(listOf(Filters(query = "bottle")), filtered)
    }

    @Test
    @Config(qualifiers = "en-rUS-w1440dp-h900dp-land-night-mdpi")
    fun `the wide filter panel focuses the first matching card without opening it`() {
        show(catalogue().copy(filters = Filters(query = "road")))
        rule.onNodeWithText("1 bike").assertIsDisplayed()
        rule.onNodeWithText("Show results").assertIsDisplayed().performClick()
        rule.onNode(hasText("Sample Road 2") and hasClickAction()).assertIsFocused()
        assertNull(opened)
    }
}
