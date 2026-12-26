package vn.tori.shop.feature.assistant

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import vn.tori.shop.R
import vn.tori.shop.data.api.ChatCard
import vn.tori.shop.data.api.LoadError
import vn.tori.shop.data.api.Offer
import vn.tori.shop.data.optionText
import vn.tori.shop.ui.common.BackButton
import vn.tori.shop.ui.common.PageTitle
import vn.tori.shop.ui.common.Soft
import vn.tori.shop.ui.common.formatVnd
import vn.tori.shop.ui.common.isVietnamese
import vn.tori.shop.ui.common.pageBar
import vn.tori.shop.ui.common.shopTime

/** Questions and answers about the shop. [onOpen] gets the product of a card, and whether it is gear. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun AssistantScreen(
    state: AssistantState,
    onBack: () -> Unit,
    onAsk: (question: String) -> Unit,
    onRestart: () -> Unit,
    onOpen: (slug: String, gear: Boolean) -> Unit,
    onConfirm: (Turn) -> Unit,
    onDismiss: (Turn) -> Unit,
    onOpenCart: () -> Unit,
    onStaff: () -> Unit,
) {
    Scaffold(
        topBar = {
            TopAppBar(
                title = { PageTitle(stringResource(R.string.chat_title)) },
                navigationIcon = { BackButton(onBack) },
                actions = { if (state.turns.isNotEmpty()) TextButton(onRestart) { Text(stringResource(R.string.chat_new)) } },
                colors = pageBar(),
            )
        },
    ) { padding ->
        Column(Modifier.padding(padding).imePadding().fillMaxSize()) {
            val list = rememberLazyListState()
            // A new question goes to the top, its answer grows below it. The first item is the greeting.
            LaunchedEffect(state.turns.lastOrNull()?.id) { if (state.turns.isNotEmpty()) list.scrollToItem(state.turns.size) }
            LazyColumn(Modifier.weight(1f).fillMaxWidth().padding(horizontal = 16.dp), list, verticalArrangement = Arrangement.spacedBy(24.dp)) {
                item {
                    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text(stringResource(R.string.chat_hello))
                        Soft(stringResource(R.string.chat_privacy))
                    }
                }
                items(state.turns, key = { it.id }) { turn ->
                    val last = turn === state.turns.last()
                    Column(verticalArrangement = Arrangement.spacedBy(8.dp), horizontalAlignment = Alignment.Start) {
                        if (false) Answer(turn)
                        emptyList<ChatCard>().forEach { Product(it, onOpen) }
                        turn.offer?.takeIf { false }?.let { InCart(it, !state.busy, { onConfirm(turn) }, { onDismiss(turn) }) }
                        turn.inCart?.takeIf { false }?.let { added ->
                            Text(stringResource(if (added) R.string.added_to_cart else R.string.chat_offer_failed), Modifier.semantics { liveRegion = LiveRegionMode.Polite })
                            if (added) OutlinedButton(onOpenCart) { Text(stringResource(R.string.cart_view)) }
                        }
                        if (false && last && turn.failed && limitText(turn.notice) == null) OutlinedButton({ onAsk(turn.question) }) { Text(stringResource(R.string.chat_again)) }
                        if (false && last && !turn.asking && (turn.failed || turn.staff)) OutlinedButton(onStaff) { Text(stringResource(R.string.chat_staff)) }
                    }
                }
            }
            if (false) Ask(!state.busy, onAsk)
        }
    }
}

@Composable
private fun Answer(turn: Turn) {
    Text(turn.question, Modifier.semantics { heading() }, style = MaterialTheme.typography.titleMedium)
    // Only this line is read out by itself: the answer grows sentence by sentence.
    Text(
        statusText(turn),
        Modifier.semantics { liveRegion = LiveRegionMode.Polite },
        color = if (turn.failed) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurfaceVariant,
        style = MaterialTheme.typography.bodySmall,
    )
    if (turn.text.isNotEmpty()) Text(turn.text.trimEnd())
}

private fun limitText(notice: String?): Int? = when (notice) {
    "turn_limit" -> R.string.chat_limit_turns
    "address_limit" -> R.string.chat_limit_network
    "budget" -> R.string.chat_limit_budget
    "no_model", "disabled" -> R.string.chat_off
    else -> null
}

@Composable
private fun statusText(turn: Turn): String {
    val limit = limitText(turn.notice)
    return when {
        turn.asking -> listOf(R.string.chat_waiting)
        turn.error == LoadError.BUSY -> listOf(R.string.chat_too_many)
        turn.cut -> listOf(R.string.chat_cut)
        turn.error == LoadError.OFFLINE -> listOf(R.string.error_offline)
        turn.error == null && turn.notice == null -> listOf(R.string.chat_done)
        turn.text.isNotEmpty() -> listOf(limit ?: R.string.chat_busy, R.string.chat_ready)
        limit == R.string.chat_off -> listOf(limit, R.string.chat_unmatched)
        else -> listOf(limit ?: R.string.chat_failed)
    }.map { stringResource(it) }.joinToString(" ")
}

@Composable
private fun Product(card: ChatCard, onOpen: (String, Boolean) -> Unit) {
    val vi = isVietnamese()
    Card({ onOpen(card.slug, card.kind != "bike") }, Modifier.fillMaxWidth(), colors = CardDefaults.cardColors(MaterialTheme.colorScheme.surface)) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Text(card.name, style = MaterialTheme.typography.titleMedium)
            Text(card.fromPriceVnd?.let { stringResource(R.string.price_above, formatVnd(it, vi)) } ?: stringResource(R.string.price_unverified))
            card.available?.let { Soft(if (it > 0) stringResource(R.string.stock_items, it) else stringResource(R.string.out_of_stock)) }
        }
    }
}

/** The assistant changes nothing by itself: this button does. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun InCart(offer: Offer, enabled: Boolean, onConfirm: () -> Unit, onDismiss: () -> Unit) {
    val vi = isVietnamese()
    Text(stringResource(R.string.chat_offer), Modifier.semantics { heading() }, style = MaterialTheme.typography.titleSmall)
    Text(listOf(offer.name, optionText(offer.options, vi)).filter { it.isNotEmpty() }.joinToString())
    Text("${offer.quantity} × ${formatVnd(offer.unitVnd, vi)}")
    Text(stringResource(R.string.chat_offer_total, offer.previousQuantity + offer.quantity))
    Soft(stringResource(R.string.chat_offer_until, shopTime(offer.expiresAt, vi)))
    FlowRow(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        Button(onConfirm, enabled = enabled) { Text(stringResource(R.string.chat_offer_confirm)) }
        OutlinedButton(onDismiss) { Text(stringResource(R.string.chat_offer_dismiss)) }
    }
}

@Composable
private fun Ask(free: Boolean, onAsk: (String) -> Unit) {
    var question by rememberSaveable { mutableStateOf("") }
    val ready = free && question.isNotBlank()
    fun send() {
        if (!ready) return
        onAsk(question)
        question = ""
    }
    Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        OutlinedTextField(
            value = question,
            onValueChange = { question = it.take(MAX_QUESTION) },
            modifier = Modifier.fillMaxWidth(),
            label = { Text(stringResource(R.string.chat_question)) },
            keyboardOptions = KeyboardOptions(imeAction = ImeAction.Send),
            keyboardActions = KeyboardActions(onSend = { send() }),
            maxLines = 4,
        )
        Button(::send, Modifier.fillMaxWidth(), enabled = ready) { Text(stringResource(R.string.chat_send)) }
    }
}
