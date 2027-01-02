package vn.tori.shop.feature.account

import androidx.compose.foundation.focusable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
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
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.autofill.ContentType
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.contentType
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import vn.tori.shop.R
import vn.tori.shop.data.Visit
import vn.tori.shop.data.api.AccountOrder
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.LoadError
import vn.tori.shop.data.api.Profile
import vn.tori.shop.data.api.data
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
            is Load.Ready -> BoxWithConstraints(
                Modifier.fillMaxSize().padding(padding).imePadding().verticalScroll(rememberScrollState()).padding(16.dp),
                contentAlignment = Alignment.TopCenter,
            ) {
                val user = profile.data
                if (state.twoStep) {
                    Column(
                        Modifier.widthIn(max = 440.dp).fillMaxWidth(),
                        verticalArrangement = Arrangement.spacedBy(12.dp),
                    ) {
                        TwoStepSignIn(state, onTwoStep, onLeaveTwoStep)
                    }
                } else if (state.leavingTwoStep) {
                    Loading()
                } else if (user == null) {
                    GuestAccount(state, visits, onSignIn, onOpenWeb, onOpenVisit, wide = maxWidth >= 884.dp)
                } else {
                    SignedInAccount(
                        user, state, visits, onRefresh, onSignOut, onOpenOrder, onOpenVisit,
                        wide = maxWidth >= 840.dp,
                    )
                }
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun SignedInAccount(
    user: Profile,
    state: AccountState,
    visits: List<Visit>,
    onRefresh: () -> Unit,
    onSignOut: () -> Unit,
    onOpenOrder: (String) -> Unit,
    onOpenVisit: (Visit) -> Unit,
    wide: Boolean,
) {
    val customer = user.role == "customer"
    val split = wide && customer
    val canJump = customer && !state.orders.data.isNullOrEmpty() && visits.isNotEmpty()
    val ordersHeading = remember { FocusRequester() }
    val visitsHeading = remember { FocusRequester() }
    Column(
        Modifier.widthIn(max = if (customer) 1200.dp else 440.dp).fillMaxWidth(),
        verticalArrangement = Arrangement.spacedBy(16.dp),
    ) {
        Text(user.email, style = MaterialTheme.typography.titleLarge)
        state.recoveryCodesLeft?.let {
            Text(
                stringResource(R.string.two_step_recovery_left, it),
                Modifier.semantics { liveRegion = LiveRegionMode.Polite },
            )
        }
        if (!customer) Text(stringResource(R.string.staff_account))
        if (canJump && !split) {
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                TextButton({ ordersHeading.requestFocus() }) { Text(stringResource(R.string.jump_to_orders)) }
                TextButton({ visitsHeading.requestFocus() }) { Text(stringResource(R.string.jump_to_visits)) }
            }
        }
        FlowRow(
            Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(24.dp),
            verticalArrangement = Arrangement.spacedBy(24.dp),
        ) {
            if (customer) {
                Column(
                    if (split) Modifier.weight(2f) else Modifier.fillMaxWidth(),
                    verticalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    Orders(
                        state.orders, onRefresh, onOpenOrder,
                        if (canJump && !split) Modifier.focusRequester(ordersHeading).focusable() else Modifier,
                    )
                }
            }
            Column(
                if (split) Modifier.weight(1f) else Modifier.fillMaxWidth(),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                if (split) SignOut(state, onSignOut)
                VisitList(
                    visits, onOpenVisit, showEmpty = true,
                    headingModifier = if (canJump && !split) Modifier.focusRequester(visitsHeading).focusable() else Modifier,
                )
                if (!split) SignOut(state, onSignOut)
            }
        }
    }
}

@Composable
private fun SignOut(state: AccountState, onSignOut: () -> Unit) {
    state.error?.let { Problem(it) }
    Soft(stringResource(R.string.sign_out_note))
    OutlinedButton(onSignOut, enabled = !state.busy) { Text(stringResource(R.string.sign_out)) }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun GuestAccount(
    state: AccountState,
    visits: List<Visit>,
    onSignIn: (String, String) -> Unit,
    onOpenWeb: (String) -> Unit,
    onOpenVisit: (Visit) -> Unit,
    wide: Boolean,
) {
    val besideForm = wide && visits.isNotEmpty()
    FlowRow(
        Modifier.widthIn(max = if (besideForm) 884.dp else 440.dp).fillMaxWidth(),
        horizontalArrangement = Arrangement.spacedBy(24.dp),
        verticalArrangement = Arrangement.spacedBy(24.dp),
    ) {
        Column(
            if (besideForm) Modifier.width(440.dp) else Modifier.fillMaxWidth(),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            SignIn(state, onSignIn, onOpenWeb)
        }
        if (visits.isNotEmpty()) {
            Column(
                if (besideForm) Modifier.width(420.dp) else Modifier.fillMaxWidth(),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                VisitList(visits, onOpenVisit)
            }
        }
    }
}

@Composable
private fun TwoStepSignIn(state: AccountState, onVerify: (String) -> Unit, onBack: () -> Unit) {
    var code by remember { mutableStateOf("") }
    val field = remember { FocusRequester() }
    val ready = !state.busy && !state.expiredCode && code.isNotBlank()
    fun send() {
        if (ready) onVerify(code)
    }
    Text(stringResource(R.string.two_step_title), Modifier.semantics { heading() }, style = MaterialTheme.typography.titleLarge)
    if (state.expiredCode) {
        Problem(R.string.two_step_expired)
        Button(onBack, Modifier.fillMaxWidth()) { Text(stringResource(R.string.two_step_sign_in_again)) }
        return
    }
    LaunchedEffect(state.invalidCode, state.busy) {
        if (state.invalidCode && !state.busy) {
            code = ""
            field.requestFocus()
        }
    }
    OutlinedTextField(
        value = code,
        onValueChange = { code = it.take(64) },
        modifier = Modifier.fillMaxWidth().focusRequester(field),
        label = { Text(stringResource(R.string.two_step_code)) },
        keyboardOptions = KeyboardOptions(autoCorrectEnabled = false, imeAction = ImeAction.Done),
        keyboardActions = KeyboardActions(onDone = { send() }),
        singleLine = true,
        enabled = !state.busy,
        isError = state.invalidCode,
    )
    when {
        state.invalidCode -> Problem(R.string.two_step_invalid)
        state.error == LoadError.BUSY -> Problem(R.string.sign_in_busy)
        else -> state.error?.let { Problem(it) }
    }
    Button(::send, Modifier.fillMaxWidth(), enabled = ready) {
        Text(stringResource(if (state.busy) R.string.two_step_verifying else R.string.two_step_verify))
    }
    TextButton(onBack, enabled = !state.busy) { Text(stringResource(R.string.two_step_back)) }
}

/** Also for a visitor without an account: the phone is then the only way back to a booking. */
@Composable
private fun VisitList(
    visits: List<Visit>,
    onOpen: (Visit) -> Unit,
    showEmpty: Boolean = false,
    headingModifier: Modifier = Modifier,
) {
    if (!showEmpty && visits.isEmpty()) return
    val vi = isVietnamese()
    Text(stringResource(R.string.visits_on_phone), headingModifier.semantics { heading() }, style = MaterialTheme.typography.titleLarge)
    if (visits.isEmpty()) Soft(stringResource(R.string.visits_none))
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
private fun SignIn(state: AccountState, onSignIn: (String, String) -> Unit, onOpenWeb: (String) -> Unit) {
    var email by remember { mutableStateOf("") }
    var showSocial by remember { mutableStateOf(false) }
    // Not saveable: Android would write the password to disk with the rest of the page.
    val password = remember { TextFieldState() }
    val ready = !state.busy && email.isNotBlank() && password.text.isNotEmpty()
    val retry = state.error == LoadError.OFFLINE || state.error == LoadError.SERVER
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
        enabled = !state.busy,
    )
    OutlinedSecureTextField(
        state = password,
        modifier = Modifier.fillMaxWidth().semantics { contentType = ContentType.Password },
        label = { Text(stringResource(R.string.password)) },
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, imeAction = ImeAction.Done),
        onKeyboardAction = { send() },
        enabled = !state.busy,
    )
    TextButton({ onOpenWeb("account/forgot") }, LineUp) { Text(stringResource(R.string.forgot)) }
    when (state.error) {
        null -> Unit
        LoadError.SIGN_IN -> Problem(R.string.sign_in_wrong)
        LoadError.BUSY -> Problem(R.string.sign_in_busy)
        LoadError.OFFLINE, LoadError.SERVER -> Problem(R.string.sign_in_unanswered)
        else -> Problem(state.error)
    }
    Button(::send, Modifier.fillMaxWidth(), enabled = ready) {
        Text(stringResource(when {
            state.busy -> R.string.sign_in_pending
            retry -> R.string.retry
            else -> R.string.sign_in
        }))
    }
    TextButton({ onOpenWeb("account/signup") }, LineUp) { Text(stringResource(R.string.sign_up)) }
    val disclosure = stringResource(
        if (showSocial) R.string.sign_in_social_expanded else R.string.sign_in_social_collapsed,
    )
    TextButton({ showSocial = !showSocial }, LineUp.semantics { stateDescription = disclosure }) {
        Text(stringResource(R.string.sign_in_social_title))
    }
    if (showSocial) {
        Soft(stringResource(R.string.sign_in_social))
        TextButton({ onOpenWeb("account/security") }, LineUp) { Text(stringResource(R.string.open_security)) }
    }
}

@Composable
private fun Orders(
    orders: Load<List<AccountOrder>>,
    onRefresh: () -> Unit,
    onOpen: (String) -> Unit,
    headingModifier: Modifier,
) {
    val vi = isVietnamese()
    Text(stringResource(R.string.orders), headingModifier.semantics { heading() }, style = MaterialTheme.typography.titleLarge)
    when (orders) {
        Load.Loading -> Text(
            stringResource(R.string.orders_loading),
            Modifier.semantics { liveRegion = LiveRegionMode.Polite },
        )
        is Load.Failed -> {
            Problem(R.string.orders_failed)
            Button(onRefresh) { Text(stringResource(R.string.retry)) }
        }
        is Load.Ready -> {
            if (orders.data.isEmpty()) Soft(stringResource(R.string.orders_none))
            orders.data.forEach { order ->
                Card({ onOpen(order.id) }, Modifier.fillMaxWidth(), colors = CardDefaults.cardColors(MaterialTheme.colorScheme.surface)) {
                    Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        val name = (if (vi) order.nameVi else order.nameEn)?.takeIf { it.isNotBlank() }
                        val summary = listOfNotNull(
                            order.placedAt?.let { shopDay(it, vi) },
                            name ?: order.id,
                            if (order.itemCount > 0) pluralStringResource(R.plurals.items_count, order.itemCount, order.itemCount) else null,
                        ).joinToString(" · ")
                        Text(summary)
                        Text(orderState(order.state, order.cancelled), style = MaterialTheme.typography.titleMedium)
                        Text(formatMoney(order.totalMinor, order.currency, vi))
                        if (name != null) Soft(stringResource(R.string.order_id, order.id))
                        Text(
                            stringResource(R.string.view_order),
                            color = MaterialTheme.colorScheme.primary,
                            style = MaterialTheme.typography.labelLarge,
                        )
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
