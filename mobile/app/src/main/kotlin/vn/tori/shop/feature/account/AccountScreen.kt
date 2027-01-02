package vn.tori.shop.feature.account

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.text.input.TextFieldState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedSecureTextField
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.autofill.ContentType
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.contentType
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import vn.tori.shop.R
import vn.tori.shop.data.Visit
import vn.tori.shop.data.api.AccountOrder
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.LoadError
import vn.tori.shop.ui.common.Centred
import vn.tori.shop.ui.common.ErrorWithRetry
import vn.tori.shop.ui.common.LineUp
import vn.tori.shop.ui.common.Loading
import vn.tori.shop.ui.common.PageTitle
import vn.tori.shop.ui.common.Problem
import vn.tori.shop.ui.common.Soft
import vn.tori.shop.ui.common.formatMoney
import vn.tori.shop.ui.common.isVietnamese
import vn.tori.shop.ui.common.pageBar
import vn.tori.shop.ui.common.shopDay
import vn.tori.shop.ui.common.shopTime

/** [onOpenWeb] opens a page of the website in the phone's browser; the mail with the link leads there too. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun AccountScreen(
    state: AccountState,
    onRefresh: () -> Unit,
    onSignIn: (email: String, password: String) -> Unit,
    onSignOut: () -> Unit,
    onOpenOrder: (id: String) -> Unit,
    onOpenWeb: (path: String) -> Unit,
    visits: List<Visit>,
    onOpenVisit: (Visit) -> Unit,
    onTwoStep: (String) -> Unit = {},
    onLeaveTwoStep: () -> Unit = {},
    identity: Load<*> = Load.Ready(Unit),
    onVerify: () -> Unit = {},
) {
    Scaffold(topBar = { TopAppBar(title = { PageTitle(stringResource(R.string.account)) }, colors = pageBar()) }) { padding ->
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
        when (val profile = state.profile) {
            Load.Loading -> Centred(Modifier.padding(padding)) { Loading() }
            is Load.Failed -> ErrorWithRetry(profile.error, onRefresh, Modifier.padding(padding))
            is Load.Ready -> Column(
                Modifier.padding(padding).imePadding().verticalScroll(rememberScrollState()).padding(16.dp),
                verticalArrangement = Arrangement.spacedBy(16.dp),
            ) {
                if (!state.hidesPrivateContent) VisitList(visits, onOpenVisit)
                val user = profile.data
                if (state.twoStep) {
                    TwoStepSignIn(state, onTwoStep, onLeaveTwoStep)
                } else if (user == null) {
                    SignIn(state, onSignIn, onOpenWeb)
                } else {
                    Text(user.email, style = MaterialTheme.typography.titleMedium)
                    state.recoveryCodesLeft?.let {
                        Text(
                            stringResource(R.string.two_step_recovery_left, it),
                            Modifier.semantics { liveRegion = LiveRegionMode.Polite },
                        )
                    }
                    if (user.role == "customer") Orders(state.orders, onRefresh, onOpenOrder) else Text(stringResource(R.string.staff_account))
                    state.error?.let { Problem(it) }
                    Soft(stringResource(R.string.sign_out_note))
                    OutlinedButton(onSignOut, enabled = !state.busy) { Text(stringResource(R.string.sign_out)) }
                }
            }
        }
    }
}

@Composable
private fun TwoStepSignIn(state: AccountState, onVerify: (String) -> Unit, onBack: () -> Unit) {
    var code by remember { mutableStateOf("") }
    val ready = !state.busy && code.isNotBlank()
    fun send() {
        if (ready) {
            onVerify(code)
            code = ""
        }
    }
    Text(stringResource(R.string.two_step_title), Modifier.semantics { heading() }, style = MaterialTheme.typography.titleLarge)
    when {
        state.expiredCode -> Problem(R.string.two_step_expired)
        state.invalidCode -> Problem(R.string.two_step_invalid)
        state.error == LoadError.BUSY -> Problem(R.string.sign_in_busy)
        else -> state.error?.let { Problem(it) }
    }
    if (!state.expiredCode) {
        OutlinedTextField(
            value = code,
            onValueChange = { code = it.take(64) },
            modifier = Modifier.fillMaxWidth(),
            label = { Text(stringResource(R.string.two_step_code)) },
            keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
            keyboardActions = KeyboardActions(onDone = { send() }),
            singleLine = true,
            enabled = !state.busy,
        )
        Button(::send, Modifier.fillMaxWidth(), enabled = ready) { Text(stringResource(R.string.two_step_verify)) }
    }
    TextButton(onBack, enabled = !state.busy) { Text(stringResource(R.string.two_step_back)) }
}

/** Also for a visitor without an account: the phone is then the only way back to a booking. */
@Composable
private fun VisitList(visits: List<Visit>, onOpen: (Visit) -> Unit) {
    if (visits.isEmpty()) return
    val vi = isVietnamese()
    Text(stringResource(R.string.visits), Modifier.semantics { heading() }, style = MaterialTheme.typography.titleLarge)
    visits.forEach { visit ->
        Card({ onOpen(visit) }, Modifier.fillMaxWidth(), colors = CardDefaults.cardColors(MaterialTheme.colorScheme.surface)) {
            Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text(if (visit.pickup) stringResource(R.string.pickup) else if (vi) visit.title.vi else visit.title.en, style = MaterialTheme.typography.titleMedium)
                Text(shopTime(visit.startsAt, vi))
                Soft(if (vi) visit.store.vi else visit.store.en)
            }
        }
    }
}

@Composable
private fun ColumnScope.SignIn(state: AccountState, onSignIn: (String, String) -> Unit, onOpenWeb: (String) -> Unit) {
    var email by remember { mutableStateOf("") }
    // Not saveable: Android would write the password to disk with the rest of the page.
    val password = remember { TextFieldState() }
    val ready = !state.busy && email.isNotBlank() && password.text.isNotEmpty()
    fun send() {
        if (ready) onSignIn(email.trim(), password.text.toString())
    }
    Text(stringResource(R.string.sign_in), Modifier.semantics { heading() }, style = MaterialTheme.typography.titleLarge)
    OutlinedTextField(
        value = email,
        onValueChange = { email = it.take(254) },
        modifier = Modifier.fillMaxWidth().semantics { contentType = ContentType.Username + ContentType.EmailAddress },
        label = { Text(stringResource(R.string.email)) },
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Email, imeAction = ImeAction.Next),
        singleLine = true,
    )
    OutlinedSecureTextField(
        state = password,
        modifier = Modifier.fillMaxWidth().semantics { contentType = ContentType.Password },
        label = { Text(stringResource(R.string.password)) },
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, imeAction = ImeAction.Done),
        onKeyboardAction = { send() },
    )
    when (state.error) {
        null -> Unit
        LoadError.SIGN_IN -> Problem(R.string.sign_in_wrong)
        LoadError.BUSY -> Problem(R.string.sign_in_busy)
        else -> Problem(state.error)
    }
    Button(::send, Modifier.fillMaxWidth(), enabled = ready) { Text(stringResource(R.string.sign_in)) }
    if (state.busy) Loading()
    TextButton({ onOpenWeb("account/forgot") }, LineUp) { Text(stringResource(R.string.forgot)) }
    TextButton({ onOpenWeb("account/signup") }, LineUp) { Text(stringResource(R.string.sign_up)) }
    Soft(stringResource(R.string.sign_in_social))
    TextButton({ onOpenWeb("account/security") }, LineUp) { Text(stringResource(R.string.open_security)) }
}

@Composable
private fun ColumnScope.Orders(orders: Load<List<AccountOrder>>, onRefresh: () -> Unit, onOpen: (String) -> Unit) {
    val vi = isVietnamese()
    Text(stringResource(R.string.orders), Modifier.semantics { heading() }, style = MaterialTheme.typography.titleLarge)
    when (orders) {
        Load.Loading -> Loading()
        is Load.Failed -> {
            Problem(orders.error)
            Button(onRefresh) { Text(stringResource(R.string.retry)) }
        }
        is Load.Ready -> {
            if (orders.data.isEmpty()) Text(stringResource(R.string.orders_none))
            orders.data.forEach { order ->
                Card({ onOpen(order.id) }, Modifier.fillMaxWidth(), colors = CardDefaults.cardColors(MaterialTheme.colorScheme.surface)) {
                    Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        val name = listOfNotNull(
                            order.placedAt?.let { shopDay(it, vi) },
                            if (vi) order.nameVi else order.nameEn,
                            if (order.itemCount > 0) pluralStringResource(R.plurals.items_count, order.itemCount, order.itemCount) else null,
                        ).joinToString(" · ")
                        if (name.isNotEmpty()) Text(name)
                        Text(orderState(order.state, order.cancelled), style = MaterialTheme.typography.titleMedium)
                        Text(formatMoney(order.totalMinor, order.currency, vi))
                        Soft(if (name.isEmpty()) order.id else stringResource(R.string.order_id, order.id))
                    }
                }
            }
        }
    }
}

@Composable
fun orderState(state: String, cancelled: Boolean): String = when {
    cancelled -> stringResource(R.string.state_cancelled)
    state == "pending" -> stringResource(R.string.order_state_pending)
    state == "checking" -> stringResource(R.string.order_state_checking)
    state == "kept" -> stringResource(R.string.order_state_kept)
    state == "closed" -> stringResource(R.string.order_state_closed)
    // A state this version of the app does not know yet.
    else -> state
}
