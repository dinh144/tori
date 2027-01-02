package vn.tori.shop

import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.test.assertCountEquals
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.getUnclippedBoundsInRoot
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performImeAction
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextInput
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import vn.tori.shop.data.api.AssistantProposal
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.LoadError
import vn.tori.shop.feature.assistant.AssistantScreen
import vn.tori.shop.feature.assistant.AssistantState
import vn.tori.shop.feature.assistant.ChatTurn
import vn.tori.shop.feature.assistant.TurnState
import vn.tori.shop.ui.theme.ToriTheme

@RunWith(RobolectricTestRunner::class)
@Config(qualifiers = PHONE)
class AssistantScreenTest {
    @get:Rule
    val rule = screenRule()

    private val state = mutableStateOf(AssistantState())
    private val sent = mutableListOf<String>()
    private val confirmed = mutableListOf<String>()
    private var handoffs = 0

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
                onConfirmProposal = { _, id -> confirmed.add(id) },
                onDismissProposal = {},
                onOpenCart = {},
                onOpenStaff = { handoffs++ },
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

    @Test
    @Config(qualifiers = "+vi")
    fun unrelatedStoredTextNeverShowsAndTheHandoffAppearsOnce() {
        val turn = ChatTurn(
            question = "Mua rồi đổi trả thế nào?",
            text = "Trả góp tại cửa hàng.",
            noticeCode = "no_model",
            handoverReason = "other",
            state = TurnState.FAILED,
        )
        state.value = AssistantState(turns = listOf(turn))
        show()
        rule.onNodeWithText(turn.question).assertIsDisplayed()
        rule.onNodeWithText(turn.text).assertDoesNotExist()
        rule.onNodeWithText("Chưa có câu trả lời phù hợp").assertIsDisplayed()
        rule.onNodeWithText("Xem xe đạp").assertDoesNotExist()
        rule.onAllNodes(hasText("Hỏi nhân viên")).assertCountEquals(1)
        rule.onNodeWithText("Hỏi nhân viên").performClick()
        rule.runOnIdle { assertEquals(1, handoffs) }
    }

    @Test
    fun matchedAnswerFollowsItsStatusAndSource() {
        val turn = ChatTurn(
            question = "How do returns work?",
            noticeCode = "no_model",
            sources = listOf("Returns policy"),
            text = "Open your order to request a return.",
            state = TurnState.DONE,
        )
        state.value = AssistantState(turns = listOf(turn))
        show()
        val status = rule.onNodeWithText("The assistant is unavailable", substring = true).assertIsDisplayed()
        val source = rule.onNodeWithText("Looked at: Returns policy").assertIsDisplayed()
        val answer = rule.onNodeWithText(turn.text).assertIsDisplayed()
        assertTrue(status.getUnclippedBoundsInRoot().bottom <= source.getUnclippedBoundsInRoot().top)
        assertTrue(source.getUnclippedBoundsInRoot().bottom <= answer.getUnclippedBoundsInRoot().top)
    }

    @Test
    fun retrySendsTheFailedQuestionWithoutClearingTheDraft() {
        val turn = ChatTurn(question = "How do returns work?", noticeCode = "offline", retryable = true, state = TurnState.FAILED)
        state.value = AssistantState(turns = listOf(turn), draft = "Another question")
        show()
        rule.onNodeWithText("Message not sent").assertIsDisplayed()
        rule.onNodeWithText("Try again").performClick()
        rule.runOnIdle {
            assertEquals(listOf(turn.question), sent)
            assertEquals("Another question", state.value.draft)
        }
    }

    @Test
    fun marlinProposalShowsRecallBeforeConfirmation() {
        checkMarlinRecall(
            "Recall notice · 10 December 2026",
            "Check the serial number (WTU) at Trek · CPSC notice 27-126",
            "Confirm add to cart",
        )
    }

    @Test
    @Config(qualifiers = "vi-w1440dp-h900dp-night")
    fun marlinProposalShowsVietnameseRecallBeforeConfirmation() {
        checkMarlinRecall(
            "Thông báo thu hồi · 10/12/2026",
            "Kiểm tra số sê-ri (WTU) tại Trek · Thông báo CPSC 27-126",
            "Xác nhận thêm vào giỏ",
        )
    }

    private fun checkMarlinRecall(title: String, linkText: String, confirmText: String) {
        val turn = ChatTurn(
            question = "Trek Marlin 6",
            proposal = AssistantProposal(
                slug = "trek-marlin-6-gen-3",
                id = "marlin-offer",
                sku = "TORI-2",
                name = "Trek Marlin 6 Gen 3",
                unitVnd = 15000000,
                quantity = 1,
                expiresAt = "2027-01-01T10:30:00Z",
            ),
            state = TurnState.DONE,
        )
        state.value = AssistantState(turns = listOf(turn), confirmingKey = turn.key)
        show()
        rule.onNodeWithText(title).performScrollTo().assertIsDisplayed()
        val links = rule.onNodeWithText(linkText).performScrollTo().assertIsDisplayed()
        val confirm = rule.onNodeWithText(confirmText).performScrollTo().assertIsNotEnabled()
        assertTrue(links.getUnclippedBoundsInRoot().bottom <= confirm.getUnclippedBoundsInRoot().top)
        if (title.startsWith("Thông")) {
            val question = rule.onNodeWithText(turn.question).getUnclippedBoundsInRoot()
            assertTrue(question.right < confirm.getUnclippedBoundsInRoot().left)
        }
        rule.runOnIdle { assertEquals(emptyList<String>(), confirmed) }

        state.value = state.value.copy(confirmingKey = null)
        confirm.performClick()
        rule.runOnIdle { assertEquals(listOf("marlin-offer"), confirmed) }
    }
}
