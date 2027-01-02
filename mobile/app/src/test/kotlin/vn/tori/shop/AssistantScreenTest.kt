package vn.tori.shop

import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performImeAction
import androidx.compose.ui.test.performTextInput
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.LoadError
import vn.tori.shop.feature.assistant.AssistantScreen
import vn.tori.shop.feature.assistant.AssistantState
import vn.tori.shop.feature.assistant.ChatTurn
import vn.tori.shop.ui.theme.ToriTheme

@RunWith(RobolectricTestRunner::class)
@Config(qualifiers = PHONE)
class AssistantScreenTest {
    @get:Rule
    val rule = screenRule()

    private val state = mutableStateOf(AssistantState())
    private val sent = mutableListOf<String>()

    private fun show(identity: Load<*> = Load.Ready(Unit)) = rule.setContent {
        ToriTheme {
            AssistantScreen(
                state = state.value,
                viewingSlug = null,
                onBack = {},
                onSend = { sent.add(it) },
                onDraft = { state.value = state.value.copy(draft = it) },
                identity = identity,
                onStop = {},
                onReset = {},
                onOpenProduct = { _, _ -> },
                onConfirmProposal = { _, _ -> },
                onDismissProposal = {},
                onOpenCart = {},
                onOpenBikes = {},
                onOpenStaff = {},
                onRate = { _, _ -> },
            )
        }
    }

    @Test
    fun keyboardSendSubmitsAndClearsTheDraft() {
        show()
        val field = rule.onNode(hasSetTextAction())
        field.performClick().performTextInput("  My order  ")
        field.performImeAction()
        rule.runOnIdle {
            assertEquals(listOf("My order"), sent)
            assertEquals("", state.value.draft)
        }
    }

    @Test
    @Config(qualifiers = "en-rUS-w1440dp-h900dp-night")
    fun keyboardSendKeepsTheDraftWhileAnAnswerIsPending() {
        state.value = AssistantState(busy = true, draft = "Follow-up")
        show()
        rule.onNode(hasSetTextAction()).performClick().performImeAction()
        rule.runOnIdle {
            assertEquals(emptyList<String>(), sent)
            assertEquals("Follow-up", state.value.draft)
        }
    }

    @Test
    fun anUnverifiedSessionHidesPrivateTurnsAndDraft() {
        state.value = AssistantState(turns = listOf(ChatTurn(question = "Private question")), draft = "Private draft")
        show(Load.Failed(LoadError.OFFLINE))
        rule.onNodeWithText("Private question").assertDoesNotExist()
        rule.onNodeWithText("Private draft").assertDoesNotExist()
        rule.onNode(hasSetTextAction()).assertDoesNotExist()
    }
}
