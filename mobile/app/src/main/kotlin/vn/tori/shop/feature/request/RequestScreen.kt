package vn.tori.shop.feature.request

import androidx.compose.foundation.focusable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import coil3.compose.AsyncImage
import vn.tori.shop.R
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.OrderDetail
import vn.tori.shop.data.unitName
import vn.tori.shop.ui.common.BackButton
import vn.tori.shop.ui.common.Centred
import vn.tori.shop.ui.common.Choice
import vn.tori.shop.ui.common.ErrorWithRetry
import vn.tori.shop.ui.common.Loading
import vn.tori.shop.ui.common.PageTitle
import vn.tori.shop.ui.common.Panel
import vn.tori.shop.ui.common.Soft
import vn.tori.shop.ui.common.TwoPanes
import vn.tori.shop.ui.common.isVietnamese
import vn.tori.shop.ui.common.pageBar
import vn.tori.shop.ui.common.shopTime

private val Ask.label get() = when (this) {
    Ask.WARRANTY -> R.string.ask_warranty
    Ask.FAULTY -> R.string.ask_faulty
    Ask.WRONG -> R.string.ask_wrong
    Ask.WRONG_FIT -> R.string.ask_wrong_fit
    Ask.CHANGE_OF_MIND -> R.string.ask_change_of_mind
}

/** A repair under warranty or a return, for one item. An exchange and a cancellation are on the shop's own page. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun RequestScreen(
    state: RequestState,
    onBack: () -> Unit,
    onRetry: () -> Unit,
    onAsk: (Ask) -> Unit,
    onUnit: (String) -> Unit,
    onPickPhotos: () -> Unit,
    onDropPhotos: () -> Unit,
    onSend: (text: String) -> Unit,
    onText: (String) -> Unit = {},
) {
    Scaffold(
        topBar = {
            TopAppBar(title = { PageTitle(stringResource(R.string.request)) }, navigationIcon = { BackButton(onBack) }, colors = pageBar())
        },
    ) { padding ->
        when (val order = state.order) {
            Load.Loading -> Centred(Modifier.padding(padding)) { Loading() }
            is Load.Failed -> ErrorWithRetry(order.error, onRetry, Modifier.padding(padding), R.string.order_missing)
            is Load.Ready -> if (state.asks.isEmpty()) {
                Centred(Modifier.padding(padding)) {
                    Result(state)
                    if (state.outcome != Outcome.SENT) Text(stringResource(R.string.request_none), textAlign = TextAlign.Center)
                    Button(onBack) { Text(stringResource(R.string.request_back)) }
                }
            } else {
                TwoPanes(
                    Modifier.padding(padding).consumeWindowInsets(padding).imePadding(),
                    lead = { Choices(state, order.data, onAsk, onUnit) },
                    detail = {
                        if (state.ask != null) Details(state, state.ask, order.data, onPickPhotos, onDropPhotos, onSend, onText)
                        else {
                            Result(state)
                            if (state.outcome == Outcome.SENT) Button(onBack, Modifier.fillMaxWidth()) { Text(stringResource(R.string.request_back)) }
                        }
                    },
                )
            }
        }
    }
}

/** The reason decides which items can be chosen. */
@Composable
private fun Choices(state: RequestState, order: OrderDetail, onAsk: (Ask) -> Unit, onUnit: (String) -> Unit) {
    val vi = isVietnamese()
    Panel(R.string.request_kind) {
        val (repair, returns) = state.asks.partition { it == Ask.WARRANTY }
        listOf(R.string.request_repair to repair, R.string.request_returns to returns).forEach { (name, asks) ->
            if (asks.isNotEmpty()) {
                Soft(stringResource(name))
                Options { asks.forEach { Choice(stringResource(it.label), it == state.ask, { onAsk(it) }, enabled = !state.busy) } }
            }
        }
    }
    state.ask?.let { ask ->
        Panel(R.string.request_item) {
            Options { state.units(ask).forEach { id -> Choice(unitName(order, id, vi), id == state.unitId, { onUnit(id) }, enabled = !state.busy) } }
        }
    }
}

@Composable
private fun Details(
    state: RequestState,
    ask: Ask,
    order: OrderDetail,
    onPickPhotos: () -> Unit,
    onDropPhotos: () -> Unit,
    onSend: (String) -> Unit,
    onText: (String) -> Unit,
) = Panel {
    val vi = isVietnamese()
    Soft(stringResource(if (ask == Ask.WARRANTY) R.string.request_warranty_note else R.string.request_return_note))
    if (ask == Ask.CHANGE_OF_MIND) {
        order.aftercare.returnable.find { it.unitId == state.unitId }?.let { Text(stringResource(R.string.request_until, shopTime(it.until, vi))) }
    }
    OutlinedTextField(
        value = state.text,
        onValueChange = onText,
        modifier = Modifier.fillMaxWidth(),
        enabled = !state.busy,
        label = { Text(stringResource(if (ask == Ask.WARRANTY || ask == Ask.FAULTY) R.string.request_fault else R.string.request_reason)) },
        minLines = 3,
    )
    if (ask == Ask.FAULTY) Photos(state, onPickPhotos, onDropPhotos)
    state.unitId?.let { Soft(stringResource(R.string.request_recap, stringResource(ask.label), unitName(order, it, vi))) }
    Result(state)
    Button({ onSend(state.text) }, Modifier.fillMaxWidth(), enabled = !state.busy && state.unitId != null && state.text.isNotBlank()) {
        Text(stringResource(if (state.outcome == Outcome.UNSURE) R.string.request_again else R.string.request_send))
    }
}

/** How the request stands. It takes the focus, so that the answer is never out of view. */
@Composable
private fun Result(state: RequestState) {
    val (text, error) = when {
        state.busy -> R.string.request_sending to false
        else -> when (state.outcome) {
            Outcome.SENT -> R.string.request_sent to false
            Outcome.REFUSED -> R.string.request_refused to true
            Outcome.UNSURE -> R.string.request_unsure to true
            Outcome.PHOTO_BAD -> R.string.photo_bad to true
            Outcome.PHOTO_LIMIT -> R.string.photo_limit to true
            Outcome.PHOTO_FAILED -> R.string.photo_not_sent to true
            null -> return
        }
    }
    val focus = remember { FocusRequester() }
    LaunchedEffect(text) { focus.requestFocus() }
    Column(
        Modifier.fillMaxWidth().focusRequester(focus).focusable().semantics { liveRegion = LiveRegionMode.Polite },
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Text(stringResource(text), color = if (error) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurface)
        if (state.busy) LinearProgressIndicator(Modifier.fillMaxWidth())
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Photos(state: RequestState, onPick: () -> Unit, onDrop: () -> Unit) = Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
    OutlinedButton(onPick, enabled = !state.busy) { Text(stringResource(R.string.photos_choose)) }
    Soft(stringResource(R.string.photos_note, MAX_PHOTOS))
    if (state.photos.isNotEmpty()) {
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            state.photos.forEachIndexed { index, photo ->
                AsyncImage(
                    photo, stringResource(R.string.photo_chosen, index + 1, state.photos.size), Modifier.size(96.dp), contentScale = ContentScale.Crop,
                )
            }
        }
        TextButton(onDrop, enabled = !state.busy) { Text(stringResource(R.string.photos_drop)) }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Options(options: @Composable () -> Unit) =
    FlowRow(Modifier.selectableGroup(), horizontalArrangement = Arrangement.spacedBy(8.dp)) { options() }
