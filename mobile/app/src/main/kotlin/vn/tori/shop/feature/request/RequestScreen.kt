package vn.tori.shop.feature.request

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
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
import androidx.compose.ui.Modifier
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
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
import vn.tori.shop.ui.common.Problem
import vn.tori.shop.ui.common.Soft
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
) {
    Scaffold(
        topBar = {
            TopAppBar(title = { PageTitle(stringResource(R.string.request)) }, navigationIcon = { BackButton(onBack) }, colors = pageBar())
        },
    ) { padding ->
        when (val order = state.order) {
            Load.Loading -> Centred(Modifier.padding(padding)) { Loading() }
            is Load.Failed -> ErrorWithRetry(order.error, onRetry, Modifier.padding(padding), R.string.order_missing)
            is Load.Ready -> Column(
                Modifier.padding(top = padding.calculateTopPadding()).imePadding().verticalScroll(rememberScrollState())
                    .padding(24.dp).navigationBarsPadding(),
                verticalArrangement = Arrangement.spacedBy(16.dp),
            ) {
                when (state.outcome) {
                    Outcome.SENT -> Text(stringResource(R.string.request_sent), Modifier.semantics { liveRegion = LiveRegionMode.Polite })
                    Outcome.REFUSED -> Problem(R.string.request_refused)
                    else -> Unit
                }
                if (state.asks.isEmpty()) Text(stringResource(R.string.request_none))
                else Form(state, order.data, onAsk, onUnit, onPickPhotos, onDropPhotos, onSend)
            }
        }
    }
}

@Composable
private fun ColumnScope.Form(
    state: RequestState,
    order: OrderDetail,
    onAsk: (Ask) -> Unit,
    onUnit: (String) -> Unit,
    onPickPhotos: () -> Unit,
    onDropPhotos: () -> Unit,
    onSend: (String) -> Unit,
) {
    val vi = isVietnamese()
    var text by rememberSaveable { mutableStateOf("") }
    LaunchedEffect(state.outcome) { if (state.outcome == Outcome.SENT) text = "" }
    Group(R.string.request_kind) { state.asks.forEach { Choice(stringResource(it.label), it == state.ask, { onAsk(it) }, enabled = !state.busy) } }
    val ask = state.ask ?: return
    Soft(stringResource(if (ask == Ask.WARRANTY) R.string.request_warranty_note else R.string.request_return_note))
    Group(R.string.request_item) {
        state.units(ask).forEach { id -> Choice(unitName(order, id, vi), id == state.unitId, { onUnit(id) }, enabled = !state.busy) }
    }
    if (ask == Ask.CHANGE_OF_MIND) {
        order.aftercare.returnable.find { it.unitId == state.unitId }?.let { Soft(stringResource(R.string.request_until, shopTime(it.until, vi))) }
    }
    OutlinedTextField(
        value = text,
        onValueChange = { text = it.take(1000) },
        modifier = Modifier.fillMaxWidth(),
        enabled = !state.busy,
        label = { Text(stringResource(if (ask == Ask.WARRANTY || ask == Ask.FAULTY) R.string.request_fault else R.string.request_reason)) },
        minLines = 3,
    )
    if (ask == Ask.FAULTY) Photos(state, onPickPhotos, onDropPhotos)
    when (state.outcome) {
        Outcome.UNSURE -> Problem(R.string.request_unsure)
        Outcome.PHOTO_BAD -> Problem(R.string.photo_bad)
        Outcome.PHOTO_LIMIT -> Problem(R.string.photo_limit)
        Outcome.PHOTO_FAILED -> Problem(R.string.photo_not_sent)
        else -> Unit
    }
    Button({ onSend(text) }, Modifier.fillMaxWidth(), enabled = !state.busy && state.unitId != null && text.isNotBlank()) {
        Text(stringResource(if (state.outcome == Outcome.UNSURE) R.string.request_again else R.string.request_send))
    }
    if (state.busy) Loading()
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
private fun Group(title: Int, options: @Composable () -> Unit) = Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
    Text(stringResource(title), Modifier.semantics { heading() }, style = MaterialTheme.typography.titleSmall)
    FlowRow(Modifier.selectableGroup(), horizontalArrangement = Arrangement.spacedBy(8.dp)) { options() }
}
