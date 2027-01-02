package vn.tori.shop.feature.assistant

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.isActive
import kotlinx.coroutines.withContext
import vn.tori.shop.data.api.AssistantCard
import vn.tori.shop.data.api.AssistantClient
import vn.tori.shop.data.api.AssistantEvent
import vn.tori.shop.data.api.AssistantProposal
import vn.tori.shop.data.api.AssistantStreamException
import vn.tori.shop.data.api.ChatAsk
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.ProposalConfirmation
import vn.tori.shop.data.api.Session
import vn.tori.shop.data.api.ToriApi
import vn.tori.shop.data.api.TurnRating
import vn.tori.shop.data.api.load
import java.util.UUID

enum class ProposalOutcome { PENDING, ADDED, FAILED }
enum class TurnState { ASKING, DONE, STOPPED, FAILED }
enum class RatingChoice { HELPFUL, UNHELPFUL, FAILED }

data class ChatTurn(
    val key: String = UUID.randomUUID().toString(),
    val question: String,
    val statusStage: String? = null,
    val statusTool: String? = null,
    val statusSources: List<String> = emptyList(),
    val text: String = "",
    val sources: List<String> = emptyList(),
    val cards: List<AssistantCard> = emptyList(),
    val comparison: Boolean = false,
    val proposal: AssistantProposal? = null,
    val proposalOutcome: ProposalOutcome = ProposalOutcome.PENDING,
    val handoverReason: String? = null,
    val noticeCode: String? = null,
    val turnId: String? = null,
    val cut: Boolean = false,
    val retryable: Boolean = false,
    val rating: RatingChoice? = null,
    val state: TurnState = TurnState.ASKING,
)

data class AssistantState(
    val turns: List<ChatTurn> = emptyList(),
    val draft: String = "",
    val recentProducts: List<String> = emptyList(),
    val busy: Boolean = false,
    val confirmingKey: String? = null,
    val historyClearing: Boolean = false,
    val historyClearFailed: Boolean = false,
) {
    val canSend: Boolean get() = !busy && !historyClearing && !historyClearFailed
}

class AssistantViewModel(
    private val api: ToriApi,
    private val assistant: AssistantClient,
    private val readClearPending: () -> Boolean = { false },
    private val writeClearPending: (Boolean) -> Unit = {},
    private val session: Session = Session(),
    private val onSessionExpired: () -> Unit = {},
) : ViewModel() {
    private val mutableState = MutableStateFlow(AssistantState(historyClearFailed = readClearPending()))
    val state: StateFlow<AssistantState> = mutableState.asStateFlow()

    private var streamJob: Job? = null
    private var activeTurnKey: String? = null
    private var resetJob: Job? = null

    init {
        if (readClearPending()) reset()
    }

    fun updateDraft(text: String) = mutableState.update { it.copy(draft = text.take(MAX_QUESTION_LENGTH)) }

    fun send(question: String, locale: String, viewing: String? = null) {
        val message = question.trim().take(MAX_QUESTION_LENGTH)
        if (message.isEmpty() || !state.value.canSend) return
        val key = UUID.randomUUID().toString()
        val productIds = (listOfNotNull(viewing) + state.value.recentProducts).distinct().take(MAX_RECENT_PRODUCTS)
        streamJob?.cancel()
        activeTurnKey = key
        mutableState.update { old ->
            val kept = old.turns.takeLast(MAX_KEPT_TURNS - 1)
            old.copy(turns = kept + ChatTurn(key = key, question = message), busy = true)
        }
        streamJob = session.launch(viewModelScope) {
            try {
                assistant.stream(ChatAsk(message, locale, productIds, viewing)) { event ->
                    withContext(Dispatchers.Main.immediate) {
                        Session.checkReply()
                        if (activeTurnKey != key) return@withContext
                        if (event is AssistantEvent.Notice && event.data.code == "session_required") {
                            throw AssistantStreamException(event.data.code)
                        }
                        applyEvent(key, event)
                    }
                }
            } catch (_: CancellationException) {
                updateTurn(key) { turn ->
                    if (turn.state != TurnState.ASKING) turn else turn.copy(
                        proposal = null,
                        text = turn.visibleText,
                        cut = turn.visibleText.isNotEmpty(),
                        state = TurnState.STOPPED,
                    )
                }
            } catch (error: AssistantStreamException) {
                Session.checkReply()
                if (error.code == "session_required" && activeTurnKey == key) {
                    onSessionExpired()
                    if (activeTurnKey == key) clearLocal()
                    return@launch
                }
                updateTurn(key) { turn ->
                    if (activeTurnKey != key || turn.state == TurnState.STOPPED) {
                        turn
                    } else {
                        turn.copy(
                            text = turn.visibleText,
                            cards = emptyList(),
                            comparison = false,
                            proposal = null,
                            noticeCode = error.code,
                            cut = turn.visibleText.isNotEmpty(),
                            retryable = error.code in TRANSPORT_ERRORS,
                            state = TurnState.FAILED,
                        )
                    }
                }
            } finally {
                val stillCurrent = state.value.turns.lastOrNull()?.key == key
                if (stillCurrent) {
                    activeTurnKey = null
                    streamJob = null
                }
                mutableState.update { old ->
                    val settled = old.turns.map { turn ->
                        if (turn.key == key && turn.state == TurnState.ASKING) turn.copy(state = TurnState.FAILED) else turn
                    }
                    old.copy(turns = settled, busy = if (stillCurrent) false else old.busy)
                }
            }
        }
    }

    fun stop() {
        activeTurnKey = null
        mutableState.update { old ->
            old.copy(
                turns = old.turns.map { turn ->
                    if (turn.state == TurnState.ASKING) {
                        turn.copy(
                            proposal = null,
                            text = turn.visibleText,
                            cut = turn.visibleText.isNotEmpty(),
                            state = TurnState.STOPPED,
                        )
                    } else {
                        turn
                    }
                },
            )
        }
        streamJob?.cancel()
    }

    fun clearLocal() {
        resetJob?.cancel()
        resetJob = null
        activeTurnKey = null
        streamJob?.cancel()
        streamJob = null
        writeClearPending(false)
        mutableState.value = AssistantState()
    }

    fun reset() {
        if (state.value.busy || state.value.historyClearing || state.value.confirmingKey != null) return
        writeClearPending(true)
        mutableState.value = AssistantState(historyClearing = true)
        resetJob = session.launch(viewModelScope) {
            val result = load { api.forgetChat() }
            if (!isActive) return@launch
            val ok = result is Load.Ready
            if (ok) writeClearPending(false)
            mutableState.update { it.copy(historyClearing = false, historyClearFailed = !ok) }
        }
    }

    fun dismissProposal(turnKey: String) {
        updateTurn(turnKey) { it.copy(proposal = null) }
    }

    fun confirmProposal(turnKey: String, proposalId: String, onCartUpdated: () -> Unit = {}) {
        if (state.value.confirmingKey != null) return
        val turn = state.value.turns.find { it.key == turnKey } ?: return
        if (turn.confirmableProposal?.id != proposalId) return
        mutableState.update { it.copy(confirmingKey = turnKey) }
        session.launch(viewModelScope) {
            val outcome = load { api.confirmProposal(proposalId, ProposalConfirmation(true)) }
            val ok = outcome is Load.Ready
            if (ok) onCartUpdated()
            mutableState.update { old ->
                old.copy(
                    confirmingKey = null,
                    turns = old.turns.map { turn ->
                        if (turn.key == turnKey) {
                            turn.copy(
                                proposal = null,
                                proposalOutcome = if (ok) ProposalOutcome.ADDED else ProposalOutcome.FAILED,
                            )
                        } else {
                            turn
                        }
                    },
                )
            }
        }
    }

    fun rate(turnKey: String, helpful: Boolean) {
        val turnId = state.value.turns.find { it.key == turnKey }?.turnId ?: return
        session.launch(viewModelScope) {
            val result = load { api.rateTurn(turnId, TurnRating(helpful)) }
            updateTurn(turnKey) { turn ->
                turn.copy(
                    rating = when {
                        result !is Load.Ready -> RatingChoice.FAILED
                        helpful -> RatingChoice.HELPFUL
                        else -> RatingChoice.UNHELPFUL
                    },
                )
            }
        }
    }

    private fun applyEvent(key: String, event: AssistantEvent) {
        when (event) {
            is AssistantEvent.Status -> updateTurn(key) { turn ->
                turn.copy(
                    statusStage = event.data.stage ?: turn.statusStage,
                    statusTool = event.data.tool ?: turn.statusTool,
                    statusSources = if (event.data.sources.isNotEmpty()) event.data.sources else turn.statusSources,
                )
            }
            is AssistantEvent.Text -> updateTurn(key) { turn ->
                turn.copy(text = appendSentence(turn.text, event.text))
            }
            is AssistantEvent.Cards -> updateTurn(key) { turn ->
                if (event.data.comparison) {
                    turn.copy(cards = event.data.items, comparison = true)
                } else {
                    turn.copy(cards = (turn.cards + event.data.items).distinctBy(AssistantCard::slug))
                }
            }
            is AssistantEvent.Proposal -> updateTurn(key) { turn ->
                turn.copy(proposal = event.data, proposalOutcome = ProposalOutcome.PENDING)
            }
            is AssistantEvent.Notice -> updateTurn(key) { turn ->
                if (event.data.code == "handover") {
                    turn.copy(handoverReason = event.data.reason ?: "other")
                } else {
                    turn.copy(
                        cards = emptyList(),
                        comparison = false,
                        proposal = null,
                        noticeCode = event.data.code,
                        cut = turn.text.isNotEmpty(),
                    )
                }
            }
            is AssistantEvent.Done -> mutableState.update { old ->
                val recent = (event.data.productIds + old.recentProducts).distinct().take(MAX_RECENT_PRODUCTS)
                old.copy(
                    recentProducts = recent,
                    turns = old.turns.map { turn ->
                        if (turn.key != key) {
                            turn
                        } else {
                            val fallback = event.data.mode == "fallback"
                            val matched = event.data.answerMatched && !turn.cut && turn.text.isNotBlank()
                            turn.copy(
                                text = if (fallback && !matched && !turn.cut) "" else turn.text,
                                sources = if (fallback && !matched && !turn.cut) emptyList() else event.data.sources.distinct(),
                                proposal = if (fallback) null else turn.proposal,
                                turnId = if (fallback) null else event.data.turnId,
                                state = if (fallback && !matched) TurnState.FAILED else TurnState.DONE,
                            )
                        }
                    },
                )
            }
        }
    }

    private fun updateTurn(key: String, transform: (ChatTurn) -> ChatTurn) {
        mutableState.update { old ->
            old.copy(turns = old.turns.map { if (it.key == key) transform(it) else it })
        }
    }

    private fun appendSentence(existing: String, piece: String): String = when {
        existing.isEmpty() -> piece
        existing.endsWith('\n') -> existing + piece
        else -> "$existing $piece"
    }

    private companion object {
        const val MAX_QUESTION_LENGTH = 640
        const val MAX_RECENT_PRODUCTS = 8
        const val MAX_KEPT_TURNS = 20
        val TRANSPORT_ERRORS = setOf("offline", "assistant_interrupted", "expected_event_stream", "assistant_error", "assistant_unavailable")
    }
}

internal val ChatTurn.visibleText: String
    get() = if (noticeCode == null || cut || state == TurnState.DONE) text else ""

internal val ChatTurn.confirmableProposal: AssistantProposal?
    get() = proposal?.takeIf { state == TurnState.DONE && !cut && noticeCode == null }
