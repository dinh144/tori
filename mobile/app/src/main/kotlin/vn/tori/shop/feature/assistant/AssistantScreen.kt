package vn.tori.shop.feature.assistant

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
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
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalDensity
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
private fun noticeMessage(code: String?, answered: Boolean): String = stringResource(
    when (code) {
        "bot_paused" -> R.string.assistant_paused
        "too_many" -> R.string.assistant_too_many
        "turn_limit" -> R.string.assistant_limit_turn
        "address_limit" -> R.string.assistant_limit_address
        "budget" -> R.string.assistant_limit_budget
        "no_model", "disabled" -> if (answered) R.string.assistant_disabled else R.string.assistant_fallback
        else -> R.string.assistant_fallback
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
    onOpenStaff: () -> Unit,
    onRate: (turnKey: String, helpful: Boolean) -> Unit,
) {
    val vi = isVietnamese()
    val draft = state.draft
    val canSend = identity is Load.Ready && state.canSend
    val canReset = !state.busy && state.confirmingKey == null
    val showReset = identity is Load.Ready && state.turns.isNotEmpty()
    val resetBelowBar = LocalDensity.current.fontScale >= 1.8f &&
        LocalConfiguration.current.screenWidthDp < 600
    val send = {
        val text = draft.trim()
        if (canSend && text.isNotEmpty()) {
            onDraft("")
            onSend(text)
        }
    }
    val listState = rememberLazyListState()
    LaunchedEffect(identity, state.turns.lastOrNull()?.key) {
        if (identity is Load.Ready && state.turns.isNotEmpty()) listState.scrollToItem(state.turns.lastIndex)
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { PageTitle(stringResource(R.string.assistant_title)) },
                navigationIcon = { BackButton(onBack) },
                actions = {
                    if (showReset && !resetBelowBar) {
                        TextButton(onReset, enabled = canReset) { Text(stringResource(R.string.assistant_new_chat)) }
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
        BoxWithConstraints(
            Modifier.fillMaxSize().padding(padding).consumeWindowInsets(padding).imePadding(),
            contentAlignment = Alignment.TopCenter,
        ) {
            val wide = maxWidth >= 1140.dp &&
                state.turns.any { it.cards.isNotEmpty() || it.confirmableProposal != null }
            Column(Modifier.widthIn(max = if (wide) 1136.dp else 752.dp).fillMaxSize()) {
                if (showReset && resetBelowBar) {
                    TextButton(onReset, Modifier.align(Alignment.End).padding(end = 16.dp), enabled = canReset) {
                        Text(stringResource(R.string.assistant_new_chat))
                    }
                }
                LazyColumn(
                    state = listState,
                    modifier = Modifier.weight(1f).fillMaxWidth(),
                    contentPadding = PaddingValues(16.dp),
                    verticalArrangement = Arrangement.spacedBy(24.dp),
                ) {
                    when {
                        state.historyClearFailed -> item(key = "history-failed", contentType = "history") {
                            Soft(stringResource(R.string.assistant_history_clear_failed))
                            TextButton(onReset) { Text(stringResource(R.string.retry)) }
                        }
                        state.historyClearing -> item(key = "history-clearing", contentType = "history") {
                            Soft(stringResource(R.string.assistant_history_clearing))
                        }
                        state.turns.isEmpty() -> item(key = "starters", contentType = "starters") {
                            StarterPanel(viewingSlug = viewingSlug, onPickIdea = onSend)
                        }
                    }
                    items(state.turns, key = { it.key }, contentType = { "turn" }) { turn ->
                        TurnBlock(
                            turn = turn,
                            wide = wide,
                            vi = vi,
                            proposalBusy = state.confirmingKey != null,
                            onOpenProduct = onOpenProduct,
                            onConfirmProposal = { id -> onConfirmProposal(turn.key, id) },
                            onDismissProposal = { onDismissProposal(turn.key) },
                            onOpenCart = onOpenCart,
                            onOpenStaff = onOpenStaff,
                            onRetry = { onSend(turn.question) },
                            canRetry = canSend,
                            onRate = { helpful -> onRate(turn.key, helpful) },
                        )
                    }
                }
                Column(Modifier.padding(horizontal = 16.dp).widthIn(max = 720.dp).fillMaxWidth()) {
                    HorizontalDivider()
                    Row(
                        Modifier.fillMaxWidth().padding(vertical = 10.dp),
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
                            maxLines = 3,
                        )
                        if (state.busy) {
                            OutlinedButton(onStop, Modifier.heightIn(min = 48.dp)) {
                                Text(stringResource(R.string.assistant_stop))
                            }
                        } else {
                            Button(send, Modifier.heightIn(min = 48.dp), enabled = canSend && draft.isNotBlank()) {
                                Text(stringResource(R.string.assistant_send))
                            }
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
        Text(stringResource(R.string.assistant_hello), style = MaterialTheme.typography.headlineSmall)
        Soft(stringResource(R.string.assistant_privacy))
        ideas.forEach { idea ->
            OutlinedButton({ onPickIdea(idea) }, Modifier.fillMaxWidth().heightIn(min = 48.dp)) {
                Text(idea, Modifier.fillMaxWidth())
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun TurnBlock(
    turn: ChatTurn,
    wide: Boolean,
    vi: Boolean,
    proposalBusy: Boolean,
    onOpenProduct: (slug: String, gear: Boolean) -> Unit,
    onConfirmProposal: (id: String) -> Unit,
    onDismissProposal: () -> Unit,
    onOpenCart: () -> Unit,
    onOpenStaff: () -> Unit,
    onRetry: () -> Unit,
    canRetry: Boolean,
    onRate: (Boolean) -> Unit,
) {
    val proposal = turn.confirmableProposal
    val hasExtras = turn.cards.isNotEmpty() || proposal != null
    val extras: @Composable () -> Unit = {
        Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
            if (turn.cards.isNotEmpty()) {
                Text(stringResource(R.string.assistant_products), style = MaterialTheme.typography.titleSmall)
                if (wide) {
                    turn.cards.forEach { card ->
                        AssistantProductCard(card, vi, Modifier.fillMaxWidth()) {
                            onOpenProduct(card.slug, card.kind != "bike")
                        }
                    }
                } else {
                    LazyRow(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                        items(turn.cards, key = { it.slug }, contentType = { "product" }) { card ->
                            AssistantProductCard(card, vi, Modifier.widthIn(min = 180.dp, max = 220.dp)) {
                                onOpenProduct(card.slug, card.kind != "bike")
                            }
                        }
                    }
                }
            }
            if (proposal != null) {
                ProposalCard(proposal, vi, proposalBusy, { onConfirmProposal(proposal.id) }, onDismissProposal)
            }
        }
    }

    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Surface(
            color = MaterialTheme.colorScheme.secondaryContainer,
            shape = MaterialTheme.shapes.large,
            modifier = Modifier.widthIn(max = 720.dp).fillMaxWidth(),
        ) {
            Text(
                turn.question,
                Modifier.padding(horizontal = 16.dp, vertical = 12.dp),
                style = MaterialTheme.typography.titleMedium,
                color = MaterialTheme.colorScheme.onSecondaryContainer,
            )
        }
        Row(horizontalArrangement = Arrangement.spacedBy(24.dp)) {
            Column(
                Modifier.widthIn(max = 720.dp).fillMaxWidth(),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                TurnAnswer(turn, onRetry, canRetry, onOpenStaff)
                if (!wide && hasExtras) extras()
            }
            if (wide && hasExtras) Box(Modifier.widthIn(max = 360.dp).fillMaxWidth()) { extras() }
        }
        Column(Modifier.widthIn(max = 720.dp).fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            when (turn.proposalOutcome) {
                ProposalOutcome.ADDED -> FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(stringResource(R.string.added_to_cart), style = MaterialTheme.typography.labelLarge)
                    TextButton(onOpenCart) { Text(stringResource(R.string.cart_view)) }
                }
                ProposalOutcome.FAILED ->
                    Text(stringResource(R.string.assistant_proposal_failed), color = MaterialTheme.colorScheme.error)
                ProposalOutcome.PENDING -> Unit
            }
            if (turn.turnId != null && turn.state == TurnState.DONE && !turn.cut && turn.visibleText.isNotEmpty()) {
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

@Composable
private fun TurnAnswer(turn: ChatTurn, onRetry: () -> Unit, canRetry: Boolean, onOpenStaff: () -> Unit) {
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Column(
            Modifier.semantics { liveRegion = LiveRegionMode.Polite },
            verticalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            if (turn.state == TurnState.ASKING && turn.noticeCode == null) {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                    Loading(Modifier.size(18.dp))
                    Soft(
                        if (turn.statusSources.isNotEmpty() && turn.statusTool == null) {
                            stringResource(R.string.assistant_reading, turn.statusSources.joinToString(", "))
                        } else {
                            toolLabel(turn.statusTool)
                        },
                    )
                }
            }
            when {
                turn.cut -> Soft(stringResource(R.string.assistant_cut))
                turn.retryable -> Soft(stringResource(R.string.assistant_not_sent))
                turn.state == TurnState.STOPPED -> Soft(stringResource(R.string.assistant_stopped))
                turn.noticeCode != null || turn.state == TurnState.FAILED ->
                    Soft(noticeMessage(turn.noticeCode, answered = turn.state == TurnState.DONE))
            }
            if (turn.sources.isNotEmpty()) {
                Soft(stringResource(R.string.assistant_read, turn.sources.joinToString(", ")))
            }
        }
        if (turn.visibleText.isNotEmpty()) {
            Text(
                turn.visibleText,
                Modifier.semantics { liveRegion = LiveRegionMode.Polite },
                style = MaterialTheme.typography.bodyLarge,
            )
        }
        if (turn.retryable) {
            OutlinedButton(onRetry, Modifier.heightIn(min = 48.dp), enabled = canRetry) {
                Text(stringResource(R.string.retry))
            }
        }
        if ((turn.state == TurnState.FAILED && !turn.retryable) || turn.handoverReason != null) {
            Button(onOpenStaff, Modifier.heightIn(min = 48.dp)) { Text(stringResource(R.string.assistant_staff)) }
        }
    }
}

@Composable
private fun AssistantProductCard(card: AssistantCard, vi: Boolean, modifier: Modifier, onClick: () -> Unit) {
    Card(
        onClick = onClick,
        modifier = modifier,
        colors = CardDefaults.cardColors(MaterialTheme.colorScheme.surfaceVariant),
    ) {
        Column(Modifier.padding(10.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            card.posterPath?.let { path ->
                ShopImage(path, description = null, modifier = Modifier.fillMaxWidth().height(96.dp))
            }
            Text(card.name, style = MaterialTheme.typography.titleSmall)
            card.fromPriceVnd?.let { price ->
                Text(formatVnd(price, vi), style = MaterialTheme.typography.labelMedium)
            }
            card.available?.let { stock ->
                Soft(if (stock > 0) stringResource(R.string.stock_items, stock) else stringResource(R.string.out_of_stock))
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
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
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(onConfirm, Modifier.heightIn(min = 48.dp), enabled = !busy) { Text(stringResource(R.string.assistant_proposal_confirm)) }
                TextButton(onDismiss, enabled = !busy) { Text(stringResource(R.string.assistant_proposal_dismiss)) }
            }
        }
    }
}
