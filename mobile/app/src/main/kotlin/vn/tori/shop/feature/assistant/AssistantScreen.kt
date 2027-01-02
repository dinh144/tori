package vn.tori.shop.feature.assistant

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import vn.tori.shop.R
import vn.tori.shop.data.api.AssistantCard
import vn.tori.shop.data.api.AssistantProposal
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.optionText
import vn.tori.shop.feature.bike.RecallNotice
import vn.tori.shop.ui.common.BackButton
import vn.tori.shop.ui.common.Centred
import vn.tori.shop.ui.common.ErrorWithRetry
import vn.tori.shop.ui.common.Loading
import vn.tori.shop.ui.common.PageTitle
import vn.tori.shop.ui.common.ShopImage
import vn.tori.shop.ui.common.Soft
import vn.tori.shop.ui.common.formatVnd
import vn.tori.shop.ui.common.isVietnamese
import vn.tori.shop.ui.common.pageBar

@Composable
private fun toolLabel(tool: String?): String = stringResource(
    when (tool) {
        "search_products" -> R.string.assistant_tool_search
        "get_products" -> R.string.assistant_tool_products
        "read_answers" -> R.string.assistant_tool_answers
        "get_my_orders" -> R.string.assistant_tool_orders
        "check_part_fit" -> R.string.assistant_tool_fit
        "propose_cart_item" -> R.string.assistant_tool_cart
        else -> R.string.assistant_waiting
    },
)

@Composable
private fun noticeMessage(code: String?, cut: Boolean): String = stringResource(
    when (code) {
        "bot_paused" -> R.string.assistant_paused
        "too_many" -> R.string.assistant_too_many
        "turn_limit" -> R.string.assistant_limit_turn
        "address_limit" -> R.string.assistant_limit_address
        "budget" -> R.string.assistant_limit_budget
        "no_model", "disabled" -> R.string.assistant_disabled
        "offline" -> R.string.error_offline
        else -> if (cut) R.string.assistant_cut else R.string.assistant_fallback
    },
)

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun AssistantScreen(
    state: AssistantState,
    viewingSlug: String?,
    onBack: () -> Unit,
    onSend: (String) -> Unit,
    onDraft: (String) -> Unit,
    identity: Load<*> = Load.Ready(Unit),
    onVerify: () -> Unit = {},
    onStop: () -> Unit,
    onReset: () -> Unit,
    onOpenProduct: (slug: String, gear: Boolean) -> Unit,
    onConfirmProposal: (turnKey: String, proposalId: String) -> Unit,
    onDismissProposal: (turnKey: String) -> Unit,
    onOpenCart: () -> Unit,
    onOpenBikes: () -> Unit,
    onOpenStaff: () -> Unit,
    onRate: (turnKey: String, helpful: Boolean) -> Unit,
) {
    val vi = isVietnamese()
    val draft = state.draft
    val canSend = identity is Load.Ready && state.canSend
    val send = {
        val text = draft.trim()
        if (canSend && text.isNotEmpty()) {
            onDraft("")
            onSend(text)
        }
    }
    val listState = rememberLazyListState()
    LaunchedEffect(identity, state.turns.size, state.turns.lastOrNull()?.text) {
        if (identity is Load.Ready && state.turns.isNotEmpty()) listState.animateScrollToItem(state.turns.lastIndex)
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { PageTitle(stringResource(R.string.assistant_title)) },
                navigationIcon = { BackButton(onBack) },
                actions = {
                    if (identity is Load.Ready && state.turns.isNotEmpty()) {
                        TextButton(onReset, enabled = !state.busy) { Text(stringResource(R.string.assistant_new_chat)) }
                    }
                },
                colors = pageBar(),
            )
        },
    ) { padding ->
        when (identity) {
            Load.Loading -> {
                Centred(Modifier.padding(padding)) { Loading() }
                return@Scaffold
            }
            is Load.Failed -> {
                ErrorWithRetry(identity.error, onVerify, Modifier.padding(padding))
                return@Scaffold
            }
            is Load.Ready -> Unit
        }
        Column(Modifier.fillMaxSize().padding(top = padding.calculateTopPadding())) {
            LazyColumn(
                state = listState,
                modifier = Modifier.weight(1f).fillMaxWidth(),
                contentPadding = PaddingValues(16.dp),
                verticalArrangement = Arrangement.spacedBy(16.dp),
            ) {
                if (state.historyClearFailed) {
                    item {
                        Soft(stringResource(R.string.assistant_history_clear_failed))
                        TextButton(onReset) { Text(stringResource(R.string.retry)) }
                    }
                } else if (state.historyClearing) {
                    item { Soft(stringResource(R.string.assistant_history_clearing)) }
                } else if (state.turns.isEmpty()) {
                    item {
                        StarterPanel(
                            viewingSlug = viewingSlug,
                            onPickIdea = onSend,
                        )
                    }
                }
                items(state.turns, key = { it.key }) { turn ->
                    TurnBlock(
                        turn = turn,
                        vi = vi,
                        confirming = state.confirmingKey == turn.key,
                        onOpenProduct = onOpenProduct,
                        onConfirmProposal = { id -> onConfirmProposal(turn.key, id) },
                        onDismissProposal = { onDismissProposal(turn.key) },
                        onOpenCart = onOpenCart,
                        onOpenBikes = onOpenBikes,
                        onOpenStaff = onOpenStaff,
                        onRate = { helpful -> onRate(turn.key, helpful) },
                    )
                }
            }
            HorizontalDivider()
            Surface(color = MaterialTheme.colorScheme.surface) {
                Row(
                    Modifier
                        .fillMaxWidth()
                        .imePadding()
                        .navigationBarsPadding()
                        .padding(horizontal = 16.dp, vertical = 10.dp),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    OutlinedTextField(
                        value = draft,
                        onValueChange = onDraft,
                        modifier = Modifier.weight(1f),
                        label = { Text(stringResource(R.string.assistant_input_hint)) },
                        keyboardOptions = KeyboardOptions(imeAction = ImeAction.Send),
                        keyboardActions = KeyboardActions(onSend = { send() }),
                        maxLines = 4,
                    )
                    if (state.busy) {
                        OutlinedButton(onStop) { Text(stringResource(R.string.assistant_stop)) }
                    } else {
                        Button(
                            onClick = send,
                            enabled = canSend && draft.isNotBlank(),
                        ) {
                            Text(stringResource(R.string.assistant_send))
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun StarterPanel(viewingSlug: String?, onPickIdea: (String) -> Unit) {
    val ideas = if (viewingSlug != null) {
        listOf(
            stringResource(R.string.assistant_starter_product_1),
            stringResource(R.string.assistant_starter_product_2),
            stringResource(R.string.assistant_starter_product_3),
        )
    } else {
        listOf(
            stringResource(R.string.assistant_starter_home_1),
            stringResource(R.string.assistant_starter_home_2),
            stringResource(R.string.assistant_starter_home_3),
        )
    }
    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Card(colors = CardDefaults.cardColors(MaterialTheme.colorScheme.surface)) {
            Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(stringResource(R.string.assistant_ai_label), style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary)
                Text(stringResource(if (viewingSlug != null) R.string.assistant_about_product else R.string.assistant_hello))
                Soft(stringResource(R.string.assistant_privacy))
            }
        }
        ideas.forEach { idea ->
            OutlinedButton({ onPickIdea(idea) }, Modifier.fillMaxWidth()) {
                Text(idea, Modifier.fillMaxWidth())
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun TurnBlock(
    turn: ChatTurn,
    vi: Boolean,
    confirming: Boolean,
    onOpenProduct: (slug: String, gear: Boolean) -> Unit,
    onConfirmProposal: (id: String) -> Unit,
    onDismissProposal: () -> Unit,
    onOpenCart: () -> Unit,
    onOpenBikes: () -> Unit,
    onOpenStaff: () -> Unit,
    onRate: (Boolean) -> Unit,
) {
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Box(Modifier.fillMaxWidth(), Alignment.CenterEnd) {
            Surface(
                color = MaterialTheme.colorScheme.secondaryContainer,
                shape = MaterialTheme.shapes.large,
                modifier = Modifier.widthIn(max = 300.dp),
            ) {
                Text(
                    turn.question,
                    Modifier.padding(horizontal = 14.dp, vertical = 10.dp),
                    color = MaterialTheme.colorScheme.onSecondaryContainer,
                )
            }
        }
        Card(
            colors = CardDefaults.cardColors(MaterialTheme.colorScheme.surface),
            border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant),
            modifier = Modifier.fillMaxWidth(),
        ) {
            Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text(stringResource(R.string.assistant_ai_label), style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.primary)
                if (turn.state == TurnState.ASKING) {
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                        Loading(Modifier.size(18.dp))
                        val statusText = if (turn.statusSources.isNotEmpty() && turn.statusTool == null) {
                            stringResource(R.string.assistant_reading, turn.statusSources.joinToString(", "))
                        } else {
                            toolLabel(turn.statusTool)
                        }
                        Soft(statusText)
                    }
                }
                if (turn.text.isNotEmpty()) {
                    Text(turn.text, Modifier.semantics { liveRegion = LiveRegionMode.Polite })
                }
                if (turn.state == TurnState.STOPPED) {
                    Soft(stringResource(R.string.assistant_stopped))
                }
                if (turn.noticeCode != null) {
                    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        Soft(noticeMessage(turn.noticeCode, turn.cut))
                        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            OutlinedButton(onOpenStaff) { Text(stringResource(R.string.assistant_staff)) }
                            TextButton(onOpenBikes) { Text(stringResource(R.string.assistant_filter)) }
                        }
                    }
                }
                if (turn.sources.isNotEmpty()) {
                    Soft(stringResource(R.string.assistant_read, turn.sources.joinToString(", ")))
                }
                if (turn.cards.isNotEmpty()) {
                    LazyRow(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                        items(turn.cards, key = { it.slug }) { card ->
                            AssistantProductCard(card, vi) { onOpenProduct(card.slug, card.kind != "bike") }
                        }
                    }
                }
                turn.proposal?.let { proposal ->
                    ProposalCard(
                        proposal = proposal,
                        vi = vi,
                        busy = confirming,
                        onConfirm = { onConfirmProposal(proposal.id) },
                        onDismiss = onDismissProposal,
                    )
                }
                if (turn.proposalOutcome == ProposalOutcome.ADDED) {
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                        Text(stringResource(R.string.added_to_cart), style = MaterialTheme.typography.labelLarge)
                        TextButton(onOpenCart) { Text(stringResource(R.string.cart_view)) }
                    }
                } else if (turn.proposalOutcome == ProposalOutcome.FAILED) {
                    Text(stringResource(R.string.assistant_proposal_failed), color = MaterialTheme.colorScheme.error)
                }
                if (turn.handoverReason != null) {
                    OutlinedButton(onOpenStaff, Modifier.fillMaxWidth()) {
                        Text(stringResource(R.string.assistant_staff))
                    }
                }
                if (turn.turnId != null && turn.state == TurnState.DONE && !turn.cut && turn.text.isNotEmpty()) {
                    when (turn.rating) {
                        null -> FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            OutlinedButton({ onRate(true) }) { Text(stringResource(R.string.assistant_helpful)) }
                            OutlinedButton({ onRate(false) }) { Text(stringResource(R.string.assistant_unhelpful)) }
                        }
                        RatingChoice.HELPFUL, RatingChoice.UNHELPFUL -> Soft(stringResource(R.string.assistant_rated))
                        RatingChoice.FAILED -> Text(stringResource(R.string.assistant_rate_failed), color = MaterialTheme.colorScheme.error)
                    }
                }
            }
        }
    }
}

@Composable
private fun AssistantProductCard(card: AssistantCard, vi: Boolean, onClick: () -> Unit) {
    Card(
        onClick = onClick,
        modifier = Modifier.widthIn(min = 180.dp, max = 220.dp),
        colors = CardDefaults.cardColors(MaterialTheme.colorScheme.surfaceVariant),
    ) {
        Column(Modifier.padding(10.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            card.posterPath?.let { path ->
                ShopImage(path, description = null, modifier = Modifier.fillMaxWidth().height(96.dp))
            }
            Text(card.name, style = MaterialTheme.typography.titleSmall, maxLines = 2)
            card.fromPriceVnd?.let { price ->
                Text(formatVnd(price, vi), style = MaterialTheme.typography.labelMedium)
            }
            card.available?.let { stock ->
                Soft(if (stock > 0) stringResource(R.string.stock_items, stock) else stringResource(R.string.out_of_stock))
            }
        }
    }
}

@Composable
private fun ProposalCard(
    proposal: AssistantProposal,
    vi: Boolean,
    busy: Boolean,
    onConfirm: () -> Unit,
    onDismiss: () -> Unit,
) {
    Card(
        colors = CardDefaults.cardColors(MaterialTheme.colorScheme.surfaceVariant),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(stringResource(R.string.assistant_proposal_title), style = MaterialTheme.typography.labelLarge)
            if (proposal.name.isNotEmpty()) Text(proposal.name, style = MaterialTheme.typography.titleSmall)
            val options = optionText(proposal.options, vi)
            if (options.isNotEmpty()) Soft(options)
            Soft("${proposal.sku} · ×${proposal.quantity} · ${formatVnd(proposal.unitVnd, vi)}")
            RecallNotice(proposal.slug)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(onConfirm, enabled = !busy) { Text(stringResource(R.string.assistant_proposal_confirm)) }
                TextButton(onDismiss, enabled = !busy) { Text(stringResource(R.string.assistant_proposal_dismiss)) }
            }
        }
    }
}
