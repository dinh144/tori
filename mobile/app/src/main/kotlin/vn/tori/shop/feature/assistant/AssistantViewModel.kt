package vn.tori.shop.feature.assistant

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import vn.tori.shop.data.api.ChatCard
import vn.tori.shop.data.api.ChatEvent
import vn.tori.shop.data.api.ChatQuestion
import vn.tori.shop.data.api.Confirmation
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.LoadError
import vn.tori.shop.data.api.Offer
import vn.tori.shop.data.api.ToriApi
import vn.tori.shop.data.api.load
import vn.tori.shop.data.api.readChat

/** The limits of frontend/src/chat.tsx and the server: letters in a question, questions shown, products sent along. */
const val MAX_QUESTION = 640
private const val MAX_TURNS = 20
private const val MAX_PRODUCTS = 8

/** One question and what came back. */
data class Turn(
    val id: Int,
    val question: String,
    val text: String = "",
    val cards: List<ChatCard> = emptyList(),
    /** Something to put in the cart, waiting for the visitor's yes. */
    val offer: Offer? = null,
    /** How the yes went. */
    val inCart: Boolean? = null,
    /** Why the assistant itself did not answer, in the server's word. */
    val notice: String? = null,
    /** It stopped in the middle, so the words are not a whole answer. */
    val cut: Boolean = false,
    /** A person has to help. */
    val staff: Boolean = false,
    val error: LoadError? = null,
    val asking: Boolean = true,
) {
    val failed get() = error != null || cut || notice != null && text.isEmpty()
}

data class AssistantState(val turns: List<Turn> = emptyList()) {
    val busy get() = turns.lastOrNull()?.asking == true
}

/** The rules of frontend/src/chat.tsx. The chat is kept only while the app is open. [onCart] runs when the cart has changed. */
class AssistantViewModel(private val api: ToriApi, private val onCart: () -> Unit) : ViewModel() {
    private val mutableState = MutableStateFlow(AssistantState())
    val state: StateFlow<AssistantState> = mutableState.asStateFlow()

    private var job: Job? = null
    private var asked = 0

    /** The products of the last answers, so that "the cheaper one" means something. */
    private var recent = emptyList<String>()

    /** [viewing] is the product whose page the visitor came from. */
    fun ask(text: String, locale: String, viewing: String? = null) {
        val question = text.trim().take(MAX_QUESTION)
        if (question.isEmpty() || state.value.busy) return
        val id = ++asked
        mutableState.update { old ->
            // The same question again takes the place of its failure.
            val before = if (old.turns.lastOrNull()?.let { it.failed && it.question == question } == true) old.turns.dropLast(1) else old.turns
            AssistantState((before + Turn(id, question)).takeLast(MAX_TURNS))
        }
        job = viewModelScope.launch {
            val products = (listOfNotNull(viewing) + recent).distinct().take(MAX_PRODUCTS)
            val answer = load { api.askAssistant(ChatQuestion(question, locale, products, viewing)).readChat { show(id, it) } }
            // A new chat may have begun meanwhile.
            ensureActive()
            change(id) { turn ->
                if (answer is Load.Failed) turn.copy(asking = false, error = answer.error, cut = turn.text.isNotEmpty(), cards = emptyList(), offer = null)
                else turn.copy(asking = false)
            }
        }
    }

    private fun show(id: Int, event: ChatEvent) = when (event) {
        is ChatEvent.Said -> change(id) {
            val gap = if (it.text.isEmpty() || it.text.endsWith("\n")) "" else " "
            it.copy(text = it.text + gap + event.sentence)
        }
        is ChatEvent.Goods -> change(id) { turn -> turn.copy(cards = (turn.cards + event.cards).distinctBy { it.slug }) }
        is ChatEvent.Offered -> change(id) { it.copy(offer = event.offer) }
        is ChatEvent.Noticed -> change(id) {
            if (event.code == "handover") it.copy(staff = true)
            else it.copy(notice = event.code, cut = it.text.isNotEmpty(), cards = emptyList(), offer = null)
        }
        is ChatEvent.Done -> recent = (event.productIds + recent).distinct().take(MAX_PRODUCTS)
    }

    private fun change(id: Int, news: (Turn) -> Turn) =
        mutableState.update { old -> AssistantState(old.turns.map { if (it.id == id) news(it) else it }) }

    fun confirm(turn: Turn) {
        val offer = turn.offer ?: return
        // At once, so that a second tap finds nothing to confirm.
        dismiss(turn)
        viewModelScope.launch {
            val answer = load { api.confirmOffer(offer.id, Confirmation(true)) }
            if (answer is Load.Ready) onCart()
            change(turn.id) { it.copy(inCart = answer is Load.Ready) }
        }
    }

    fun dismiss(turn: Turn) = change(turn.id) { it.copy(offer = null) }

    /** A new chat, here and in the memory of the shop. */
    fun restart() {
        clear()
        viewModelScope.launch { load { api.forgetChat() } }
    }

    /** Somebody signed in or out: the chat belongs to somebody else. */
    fun clear() {
        job?.cancel()
        recent = emptyList()
        mutableState.value = AssistantState()
    }
}
