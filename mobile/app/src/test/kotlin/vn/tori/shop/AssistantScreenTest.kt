package vn.tori.shop

import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.assert
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsEnabled
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.hasScrollToNodeAction
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollToNode
import androidx.compose.ui.test.performTextInput
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import vn.tori.shop.data.api.LoadError
import vn.tori.shop.feature.assistant.AssistantScreen
import vn.tori.shop.feature.assistant.AssistantState
import vn.tori.shop.feature.assistant.Turn
import vn.tori.shop.ui.theme.ToriTheme

@RunWith(RobolectricTestRunner::class)
@Config(qualifiers = PHONE)
class AssistantScreenTest {
    @get:Rule
    val rule = screenRule()

    private val done = mutableListOf<String>()

    private fun show(vararg turns: Turn) = rule.setContent {
        ToriTheme {
            AssistantScreen(
                AssistantState(turns.toList()),
                onBack = { done += "back" },
                onAsk = { done += "ask $it" },
                onRestart = { done += "new" },
                onOpen = { slug, gear -> done += "$slug $gear" },
                onConfirm = { done += "confirm ${it.id}" },
                onDismiss = { done += "dismiss ${it.id}" },
                onOpenCart = { done += "cart" },
                onStaff = { done += "staff" },
            )
        }
    }

    private fun find(text: String) = rule.onNode(hasScrollToNodeAction()).performScrollToNode(hasText(text)).let { rule.onNodeWithText(text) }

    @Test
    fun `an empty chat says what it can do and what not to write, and sends what is typed`() {
        show()
        rule.onNodeWithText("AI can be wrong.", substring = true).assertIsDisplayed()
        rule.onNodeWithText("Send").assertIsNotEnabled()
        rule.onNodeWithText("Question for AI").performTextInput("Which size?")
        rule.onNodeWithText("Send").performClick()
        rule.onNodeWithText("Send").assertIsNotEnabled()
        assertEquals(listOf("ask Which size?"), done)
    }

    @Test
    fun `an answer links to its products, bikes and gear alike`() {
        show(answered)
        find("Sample City 3").performClick()
        find("Sample Bottle").performClick()
        find("New chat").performClick()
        assertEquals(listOf("sample-city false", "sample-bottle true", "new"), done)
    }

    @Test
    fun `with very large text the question can still be typed and sent and the answer read`() {
        RuntimeEnvironment.setFontScale(2f)
        show(answered)
        find("Sample Bottle").assertIsDisplayed()
        rule.onNodeWithText("Question for AI").performTextInput("Which size?")
        rule.onNodeWithText("Send").assertIsDisplayed().performClick()
        assertEquals(listOf("ask Which size?"), done)
    }

    @Test
    fun `waiting is announced, and the next question has to wait too`() {
        show(Turn(1, "Which size?"))
        rule.onNodeWithText("Reading the shop's data…")
            .assert(SemanticsMatcher.expectValue(SemanticsProperties.LiveRegion, LiveRegionMode.Polite))
        rule.onNodeWithText("Question for AI").performTextInput("And the price?")
        rule.onNodeWithText("Send").assertIsNotEnabled()
    }

    @Test
    fun `an assistant that is off says so plainly above the stored answer`() {
        show(Turn(1, "Returns?", "Within 7 days.", notice = "no_model", asking = false))
        find("The AI assistant is off, so the shop shows its stored answers. This is the closest answer that the shop has ready.").assertIsDisplayed()
        find("Within 7 days.").assertIsDisplayed()
        rule.onNodeWithText("Ask again").assertDoesNotExist()
    }

    @Test
    fun `without a stored answer the way to the staff is offered`() {
        show(Turn(1, "Returns?", notice = "disabled", asking = false))
        find("The AI assistant is off, so the shop shows its stored answers. None matches this question yet, so try the bike filter or ask staff.").assertIsDisplayed()
        find("Talk to staff").performClick()
        assertEquals(listOf("staff"), done)
    }

    @Test
    fun `a used-up day is told, a lost connection can be asked again`() {
        show(
            Turn(1, "One?", notice = "turn_limit", asking = false),
            Turn(2, "Two?", error = LoadError.OFFLINE, asking = false),
        )
        find("You have used all your AI questions for today.", substring = true)
        find("Ask again").performClick()
        assertEquals(listOf("ask Two?"), done)
    }

    private fun find(text: String, substring: Boolean) =
        rule.onNode(hasScrollToNodeAction()).performScrollToNode(hasText(text, substring)).let { rule.onNodeWithText(text, substring) }.assertIsDisplayed()

    @Test
    fun `an offer for the cart is confirmed or left`() {
        show(answered.copy(cards = emptyList(), offer = offer))
        find("Sample City 3, Size M").assertIsDisplayed()
        find("Quantity in cart after confirmation: 2").assertIsDisplayed()
        find("Confirm add to cart").assertIsEnabled().performClick()
        find("Dismiss").performClick()
        assertEquals(listOf("confirm 1", "dismiss 1"), done)
    }

    @Test
    fun `what was added leads to the cart`() {
        show(answered.copy(cards = emptyList(), inCart = true))
        find("View cart").performClick()
        assertEquals(listOf("cart"), done)
    }
}
