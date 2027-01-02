package vn.tori.shop

import android.content.Context
import android.content.Intent
import android.content.res.Configuration
import android.net.Uri
import android.os.Bundle
import android.webkit.CookieManager
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.appcompat.app.AppCompatDelegate
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.navigationBars
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.core.net.toUri
import androidx.core.os.LocaleListCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import androidx.lifecycle.compose.LifecycleStartEffect
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.createSavedStateHandle
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.viewmodel.compose.viewModel
import androidx.navigation3.runtime.NavKey
import androidx.navigation3.runtime.entryProvider
import androidx.navigation3.runtime.rememberNavBackStack
import androidx.navigation3.ui.NavDisplay
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import kotlinx.serialization.Serializable
import vn.tori.shop.data.Visit
import vn.tori.shop.data.api.BikeCard
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.LoadError
import vn.tori.shop.data.api.assetUrl
import vn.tori.shop.data.api.data
import vn.tori.shop.data.api.replacedSignIn
import vn.tori.shop.data.api.signedIn
import vn.tori.shop.data.api.signedOut
import vn.tori.shop.data.pickupOf
import vn.tori.shop.data.visitOf
import vn.tori.shop.feature.account.AccountScreen
import vn.tori.shop.feature.account.AccountState
import vn.tori.shop.feature.account.AccountViewModel
import vn.tori.shop.feature.account.OrderScreen
import vn.tori.shop.feature.account.OrderViewModel
import vn.tori.shop.feature.account.hasLeft
import vn.tori.shop.feature.ar.ArScreen
import vn.tori.shop.feature.assistant.AssistantScreen
import vn.tori.shop.feature.assistant.AssistantViewModel
import vn.tori.shop.feature.bike.Bike3dScreen
import vn.tori.shop.feature.bike.BikeScreen
import vn.tori.shop.feature.bike.BikeViewModel
import vn.tori.shop.feature.cart.CartScreen
import vn.tori.shop.feature.cart.CartState
import vn.tori.shop.feature.cart.CartViewModel
import vn.tori.shop.feature.cart.notice
import vn.tori.shop.feature.catalogue.CatalogueScreen
import vn.tori.shop.feature.catalogue.CatalogueViewModel
import vn.tori.shop.feature.request.MAX_PHOTOS
import vn.tori.shop.feature.request.Outcome
import vn.tori.shop.feature.request.RequestScreen
import vn.tori.shop.feature.request.RequestViewModel
import vn.tori.shop.feature.request.smallPhoto
import vn.tori.shop.feature.visit.EXTRA_VISIT
import vn.tori.shop.feature.visit.ReminderSwitch
import vn.tori.shop.feature.visit.TestRideScreen
import vn.tori.shop.feature.visit.TestRideViewModel
import vn.tori.shop.feature.visit.VisitScreen
import vn.tori.shop.feature.visit.VisitViewModel
import vn.tori.shop.feature.web.WebScreen
import vn.tori.shop.feature.web.openInBrowser
import vn.tori.shop.feature.workshop.WorkshopScreen
import vn.tori.shop.feature.workshop.WorkshopViewModel
import vn.tori.shop.ui.common.Tab
import vn.tori.shop.ui.common.Tabs
import vn.tori.shop.ui.common.TabRail
import vn.tori.shop.ui.theme.ToriTheme
import java.util.UUID

// AppCompatActivity, because setApplicationLocales needs it before Android 13.
class MainActivity : AppCompatActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        if (savedInstanceState == null) opened = intent.getStringExtra(EXTRA_VISIT)
        setContent { ToriTheme { ToriNav(opened, onOpened = { opened = null }) } }
    }

    /** The dark theme comes without a new start, see the manifest; the icons in the phone's own bars have to follow it. */
    override fun onConfigurationChanged(newConfig: Configuration) {
        super.onConfigurationChanged(newConfig)
        enableEdgeToEdge()
    }

    /** The visit of a tapped reminder, until its page is open. */
    private var opened by mutableStateOf<String?>(null)

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        intent.getStringExtra(EXTRA_VISIT)?.let { opened = it }
    }
}

/** One of the five main pages. Bikes is always the lowest, so "back" from the others leads there. */
@Serializable
private data class Main(val tab: Tab) : NavKey

@Serializable
private data class Product(val slug: String, val gear: Boolean) : NavKey

@Serializable
private data class Bike3d(val model: String, val name: String) : NavKey

@Serializable
private data class BikeAr(val model: String) : NavKey

@Serializable
private data class Order(val id: String) : NavKey

/** A return or a repair under warranty. */
@Serializable
private data class Request(val orderId: String) : NavKey

/** [sku]: the size and colour chosen on the bike's page. */
@Serializable
private data class TestRide(val slug: String, val sku: String?) : NavKey

@Serializable
private data class Appointment(val id: String) : NavKey

/** A page of the website inside the app, with the app's cart and sign-in. */
@Serializable
private data class Web(val path: String, val title: Int) : NavKey

@Serializable
private data class Assistant(val viewing: String? = null) : NavKey

internal fun onWebClosed(before: String?, after: String?, account: AccountViewModel) {
    when {
        signedOut(before, after) -> account.ended()
        signedIn(before, after) || replacedSignIn(before, after) -> account.started()
    }
}

@Composable
private fun ToriNav(opened: String?, onOpened: () -> Unit) {
    val context = LocalContext.current
    val app = context.applicationContext as App
    val cart = app.cart
    val assistant = app.assistant
    val account = app.account
    val accountState by account.state.collectAsStateWithLifecycle()
    val cartState by cart.state.collectAsStateWithLifecycle()

    val backStack = rememberNavBackStack(Main(Tab.BIKES))
    fun back() {
        backStack.removeLastOrNull()
    }
    fun select(tab: Tab) {
        while (backStack.size > 1) backStack.removeLastOrNull()
        if (tab != Tab.BIKES) backStack.add(Main(tab))
    }
    fun open3d(model: String, name: String) {
        assetUrl(BuildConfig.ORIGIN, model)?.let { backStack.add(Bike3d(it, name)) }
    }

    fun openOrder(id: String) { backStack.add(Order(id)) }
    fun openVisit(visit: Visit) = backStack.add(if (visit.pickup) Order(visit.id) else Appointment(visit.id))

    LaunchedEffect(Unit) { cart.refresh() }
    LaunchedEffect(opened, accountState.hidesPrivateContent) {
        if (accountState.hidesPrivateContent) return@LaunchedEffect
        // Cancelled or signed out since: then the app just opens.
        app.visits.all.value.find { it.id == opened }?.let(::openVisit)
        onOpened()
    }
    if (accountState.hidesPrivateContent) {
        AccountRoute(account, accountState, ::openOrder, context::openShopPage, ::openVisit)
        return
    }
    val current = backStack.lastOrNull()
    val tab = (current as? Main)?.tab
    LaunchedEffect(tab) { if (tab != Tab.ACCOUNT) account.clearDraft() }
    BoxWithConstraints(Modifier.fillMaxSize()) {
        val inCart = cartState.cart?.count ?: 0
        val rail = tab != null && (maxWidth >= 840.dp || (maxWidth >= 600.dp && maxHeight < 480.dp))
        val bottomTabs = tab != null && !rail
        Row(Modifier.fillMaxSize()) {
            if (rail && tab != null) TabRail(tab, inCart, ::select)
            Column(Modifier.weight(1f)) {
                // The bottom bar already leaves space for the phone's system navigation.
                val insets = if (bottomTabs) Modifier.consumeWindowInsets(WindowInsets.navigationBars) else Modifier
                Box(Modifier.weight(1f).then(insets)) {
                    NavDisplay(
                        backStack,
                        entryProvider = entryProvider {
                            entry<Main> { key ->
                                when (key.tab) {
                                    Tab.BIKES, Tab.GEAR -> {
                                        val gear = key.tab == Tab.GEAR
                                        CatalogueRoute(
                                            gear,
                                            onOpen = { backStack.add(Product(it.slug, gear)) },
                                            onOpen3dSample = ::open3d,
                                            onAssistant = { backStack.add(Assistant()) },
                                        )
                                    }
                                    Tab.WORKSHOP -> WorkshopRoute(
                                        cart = cart,
                                        onBooked = { backStack.add(Appointment(it)) },
                                        onOpenCart = { select(Tab.CART) },
                                    )
                                    Tab.CART -> CartRoute(
                                        cart,
                                        onOpen = { slug, gear -> backStack.add(Product(slug, gear)) },
                                        onSelect = ::select,
                                        onCheckout = { backStack.add(Web("/checkout", R.string.checkout_title)) },
                                        onAssistant = { backStack.add(Assistant()) },
                                    )
                                    Tab.ACCOUNT -> AccountRoute(account, accountState, ::openOrder, context::openShopPage, ::openVisit)
                                }
                            }
                            entry<Product> { key ->
                                ProductRoute(
                                    key.slug, key.gear, cart, ::back, ::open3d,
                                    onOpenCart = { select(Tab.CART) },
                                    onTestRide = { backStack.add(TestRide(key.slug, it)) },
                                    onAssistant = { backStack.add(Assistant(key.slug)) },
                                )
                            }
                            entry<Assistant> { key ->
                                AssistantRoute(
                                    model = assistant,
                                    account = account,
                                    viewingSlug = key.viewing,
                                    cart = cart,
                                    onBack = ::back,
                                    onOpenProduct = { slug, gear -> backStack.add(Product(slug, gear)) },
                                    onOpenCart = { select(Tab.CART) },
                                    onOpenStaff = { backStack.add(Web("/support", R.string.assistant_staff)) },
                                )
                            }
                            entry<Bike3d> { key -> Bike3dScreen(key.model, key.name, ::back, onOpenAr = { backStack.add(BikeAr(key.model)) }) }
                            entry<BikeAr> { key -> ArScreen(key.model, ::back) }
                            entry<Order> { key ->
                                OrderRoute(
                                    key.id, ::back,
                                    onOpenPage = { path, title -> backStack.add(Web(path, title)) },
                                    onSignIn = { select(Tab.ACCOUNT) },
                                    onRequest = { backStack.add(Request(key.id)) },
                                    onOpenVisit = { backStack.add(Appointment(it)) },
                                )
                            }
                            entry<Request> { key -> RequestRoute(key.orderId, ::back) }
                            entry<TestRide> { key ->
                                TestRideRoute(key.slug, key.sku, ::back, onBooked = { back(); backStack.add(Appointment(it)) })
                            }
                            entry<Appointment> { key ->
                                VisitRoute(key.id, ::back, onOpenPage = { backStack.add(Web("/workshop/bookings/${Uri.encode(key.id)}", R.string.visit)) })
                            }
                            entry<Web> { key ->
                                DisposableEffect(Unit) {
                                    fun cookies() = CookieManager.getInstance().getCookie(BuildConfig.ORIGIN)
                                    val before = cookies()
                                    onDispose { onWebClosed(before, cookies(), account) }
                                }
                                WebScreen(
                                    BuildConfig.ORIGIN, key.path, stringResource(R.string.api_locale), stringResource(key.title), ::back,
                                    onCart = { select(Tab.CART) },
                                )
                            }
                        },
                    )
                }
                if (bottomTabs && tab != null) Tabs(tab, inCart, ::select)
            }
        }
    }
}

@Composable
private fun CatalogueRoute(
    gear: Boolean,
    onOpen: (BikeCard) -> Unit,
    onOpen3dSample: (model: String, name: String) -> Unit,
    onAssistant: () -> Unit,
) {
    val api = (LocalContext.current.applicationContext as App).api
    val catalogue = viewModel(key = "catalogue-$gear") { CatalogueViewModel(api, gear) }
    val state by catalogue.state.collectAsStateWithLifecycle()
    val locale = stringResource(R.string.api_locale)
    LaunchedEffect(locale) { catalogue.show(locale) }
    CatalogueScreen(
        state = state,
        onFilter = catalogue::filter,
        onRetry = { catalogue.reload() },
        onSwitchLanguage = {
            val other = if (locale == "vi") "en" else "vi"
            AppCompatDelegate.setApplicationLocales(LocaleListCompat.forLanguageTags(other))
        },
        onOpen = onOpen,
        // Until the shop's data has 3D models, testers need another way to reach 3D and AR.
        onOpen3dSample = onOpen3dSample.takeIf { BuildConfig.BUILD_TYPE != "release" && !gear },
        onAssistant = onAssistant,
    )
}

@Composable
private fun ProductRoute(
    slug: String,
    gear: Boolean,
    cart: CartViewModel,
    onBack: () -> Unit,
    onOpen3d: (model: String, name: String) -> Unit,
    onOpenCart: () -> Unit,
    onTestRide: (sku: String?) -> Unit,
    onAssistant: () -> Unit,
) {
    val api = (LocalContext.current.applicationContext as App).api
    // shortcut: kept per product until the app closes; add lifecycle-viewmodel-navigation3 when a page holds more than text
    val model = viewModel(key = slug) { BikeViewModel(api, slug, gear) }
    val state by model.state.collectAsStateWithLifecycle()
    val cartState by cart.state.collectAsStateWithLifecycle()
    val locale = stringResource(R.string.api_locale)
    LaunchedEffect(locale) { model.show(locale) }
    BikeScreen(
        state = state,
        onBack = onBack,
        onRetry = { model.show(locale) },
        onChoose = model::choose,
        onRetryNearby = model::loadNearby,
        onDeliveryArea = model::chooseDeliveryArea,
        onOpen3d = { path -> onOpen3d(path, state.bike.data?.name.orEmpty()) },
        cart = cartState,
        onAdd = cart::add,
        onOpenCart = onOpenCart,
        onTestRide = { onTestRide(state.variant?.sku) },
        onAssistant = onAssistant,
    )
}

@Composable
internal fun CartRoute(
    cart: CartViewModel,
    onOpen: (slug: String, gear: Boolean) -> Unit,
    onSelect: (Tab) -> Unit,
    onCheckout: () -> Unit,
    onAssistant: () -> Unit,
) {
    val state by cart.state.collectAsStateWithLifecycle()
    val locale = stringResource(R.string.api_locale)
    // Also after checkout, which leaves an empty cart.
    val (identity, verify) = verifiedIdentity((LocalContext.current.applicationContext as App).account, onVerified = cart::refresh)
    LaunchedEffect(locale) { cart.loadCards(locale) }
    CartScreen(
        state = when (identity) {
            Load.Loading -> CartState()
            is Load.Failed -> CartState(notice = notice(identity))
            is Load.Ready -> state
        },
        onRefresh = if (identity is Load.Failed) verify else cart::refresh,
        onQuantity = cart::setQuantity,
        onRemoveService = cart::removeService,
        onOpen = { line -> line.productSlug?.let { onOpen(it, !line.includesBike) } },
        onShop = { onSelect(Tab.BIKES) },
        onSignIn = { onSelect(Tab.ACCOUNT) },
        onCheckout = onCheckout,
        onAssistant = onAssistant,
    )
}

@Composable
private fun AccountRoute(
    account: AccountViewModel,
    state: AccountState,
    onOpenOrder: (String) -> Unit,
    onOpenWeb: (String) -> Unit,
    onOpenVisit: (Visit) -> Unit,
) {
    val app = LocalContext.current.applicationContext as App
    val visits by app.visits.all.collectAsStateWithLifecycle()
    fun leaveTwoStep() = account.leaveTwoStep(::clearSignInCookies)
    BackHandler(enabled = state.hidesPrivateContent) { leaveTwoStep() }
    val (identity, verify) = if (state.hidesPrivateContent) {
        Load.Ready(Unit) to {}
    } else {
        LaunchedEffect(Unit) { app.visits.refresh(app.api) }
        verifiedIdentity(account, onVerified = account::refresh)
    }
    SessionContent {
        AccountScreen(
            state, account::refresh, account::signIn, account::signOut, onOpenOrder, onOpenWeb, visits, onOpenVisit,
            onTwoStep = account::verifyTwoStep,
            onLeaveTwoStep = ::leaveTwoStep,
            identity = identity,
            onVerify = verify,
            draft = account.draft,
        )
    }
}

/** Drop the shop's access cookies locally if the server could not finish signing out. */
private fun clearSignInCookies() {
    val cookies = CookieManager.getInstance()
    val accessCookies = listOf(
        "__Host-tori", "__Host-tori-two-step", "__Host-tori-two-step-browser", "__Host-tori-guest", "__Host-tori-order",
    )
    for (name in accessCookies) {
        cookies.setCookie(BuildConfig.ORIGIN, "$name=; Max-Age=0; Path=/; Secure; HttpOnly; SameSite=Lax")
    }
    cookies.flush()
}

@Composable
internal fun OrderRoute(
    id: String,
    onBack: () -> Unit,
    onOpenPage: (path: String, title: Int) -> Unit,
    onSignIn: () -> Unit,
    onRequest: () -> Unit,
    onOpenVisit: (String) -> Unit,
) {
    val app = LocalContext.current.applicationContext as App
    val model = viewModel(key = id) { OrderViewModel(app.api, id, app.visits.session) }
    val current by model.state.collectAsStateWithLifecycle()
    // Also after the web page, which may have changed or paid it.
    val (identity, verify) = verifiedIdentity(app.account, onVerified = model::refresh)
    val state = current.copy(order = identity.reveal(current.order))
    val left = state.order.data?.shipments.orEmpty().count { it.hasLeft }
    // Only while the page is in view.
    LifecycleStartEffect(left) {
        val following = if (left > 0) lifecycleScope.launch { model.follow() } else null
        onStopOrDispose { following?.cancel() }
    }
    val pickup = state.order.data?.let { pickupOf(it, state.pickupStore) }
    OrderScreen(
        state = state,
        onBack = onBack,
        onRefresh = if (identity is Load.Failed) verify else model::refresh,
        onOpenPage = { onOpenPage("/orders/${Uri.encode(id)}", R.string.order_web) },
        onPay = { onOpenPage("/checkout?payment=${Uri.encode(id)}", R.string.checkout_title) },
        onSignIn = onSignIn,
        onRequest = onRequest,
        onOpenVisit = onOpenVisit,
        reminder = { pickup?.let { ReminderSwitch(app.visits, it) } },
    )
}

@Composable
internal fun RequestRoute(orderId: String, onBack: () -> Unit) {
    val app = LocalContext.current.applicationContext as App
    val model = viewModel(key = "request-$orderId") { RequestViewModel(app.api, orderId, createSavedStateHandle(), app.visits.session) { smallPhoto(app, it) } }
    val state by model.state.collectAsStateWithLifecycle()
    LaunchedEffect(Unit) {
        // Opened again: the order may be another one now. A request without an answer stays, to be sent again with its key.
        val now = model.state.value
        if (now.order !is Load.Loading && !now.busy && now.outcome != Outcome.UNSURE) model.refresh()
    }
    val (identity, verify) = verifiedIdentity(app.account) {
        if (model.state.value.order is Load.Failed) model.refresh()
    }
    // The phone's own photo page: the app sees only what is chosen there and needs no permission.
    SessionContent { version ->
        val photos = rememberLauncherForActivityResult(ActivityResultContracts.PickMultipleVisualMedia(MAX_PHOTOS)) { chosen ->
            app.visits.session.accept(version) {
                if (chosen.isNotEmpty()) model.setPhotos(chosen.map(Uri::toString))
            }
        }
        RequestScreen(
            state = state.copy(order = identity.reveal(state.order)),
            onBack = onBack,
            onRetry = if (identity is Load.Failed) verify else model::refresh,
            onAsk = model::choose,
            onUnit = model::chooseUnit,
            onPickPhotos = { photos.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly)) },
            onDropPhotos = { model.setPhotos(emptyList()) },
            onSend = model::send,
            onText = model::updateText,
        )
    }
}

@Composable
private fun TestRideRoute(slug: String, sku: String?, onBack: () -> Unit, onBooked: (id: String) -> Unit) {
    val app = LocalContext.current.applicationContext as App
    // A new page each time, so that a second ride does not begin with the first one's answer.
    val page = rememberSaveable { UUID.randomUUID().toString() }
    val model = viewModel(key = page) { TestRideViewModel(app.api, app.visits, slug, sku) }
    LifecycleEventEffect(Lifecycle.Event.ON_RESUME) { model.resume() }
    val state by model.state.collectAsStateWithLifecycle()
    LaunchedEffect(state.booked) { state.booked?.let { onBooked(it.id) } }
    val (identity, verify) = verifiedIdentity(app.account)
    SessionContent {
        TestRideScreen(
            state = state,
            onBack = onBack,
            onRetry = model::refresh,
            onStore = model::chooseStore,
            onBike = model::chooseBike,
            onDay = model::chooseDay,
            onTime = model::chooseTime,
            onRetryTimes = model::loadTimes,
            onBook = model::book,
            onContact = model::updateContact,
            identity = identity,
            onVerify = verify,
        )
    }
}

@Composable
internal fun VisitRoute(id: String, onBack: () -> Unit, onOpenPage: () -> Unit) {
    val app = LocalContext.current.applicationContext as App
    val model = viewModel(key = "visit-$id") { VisitViewModel(app.api, app.visits, id) }
    val current by model.state.collectAsStateWithLifecycle()
    // Also after the shop's page, which may have moved or cancelled it.
    val (identity, verify) = verifiedIdentity(app.account, onVerified = model::refresh)
    val state = identity.reveal(current)
    VisitScreen(state, onBack, if (identity is Load.Failed) verify else model::refresh, onOpenPage, reminder = { state.data?.let { ReminderSwitch(app.visits, visitOf(it)) } })
}

@Composable
private fun WorkshopRoute(cart: CartViewModel, onBooked: (id: String) -> Unit, onOpenCart: () -> Unit) {
    val app = LocalContext.current.applicationContext as App
    val model = viewModel { WorkshopViewModel(app.api, app.visits) }
    LifecycleEventEffect(Lifecycle.Event.ON_RESUME) { model.resume() }
    val state by model.state.collectAsStateWithLifecycle()
    val cartState by cart.state.collectAsStateWithLifecycle()
    val (identity, verify) = verifiedIdentity(app.account)
    LaunchedEffect(state.booked) {
        state.booked?.let {
            onBooked(it.id)
            model.clearBooked()
        }
    }
    WorkshopScreen(
        state = state,
        cart = cartState,
        onRetry = model::refresh,
        onFaultWords = model::updateFaultWords,
        onSuggest = model::suggestService,
        onChooseService = model::chooseService,
        onChooseSuggested = model::chooseServiceByCode,
        onChooseStore = model::chooseStore,
        onChooseDay = model::chooseDay,
        onChooseTime = model::chooseTime,
        onRetryTimes = model::loadTimes,
        onBookAssessment = model::bookAssessment,
        onContact = model::updateContact,
        onAddPaidService = { model.addPaidService(cart) },
        onOpenCart = onOpenCart,
        identity = identity,
        onVerify = verify,
    )
}

@Composable
private fun AssistantRoute(
    model: AssistantViewModel,
    account: AccountViewModel,
    viewingSlug: String?,
    cart: CartViewModel,
    onBack: () -> Unit,
    onOpenProduct: (slug: String, gear: Boolean) -> Unit,
    onOpenCart: () -> Unit,
    onOpenStaff: () -> Unit,
) {
    val state by model.state.collectAsStateWithLifecycle()
    val locale = stringResource(R.string.api_locale)
    val (identity, verify) = verifiedIdentity(account) {
        if (model.state.value.historyClearFailed) model.reset()
    }
    AssistantScreen(
        state = state,
        viewingSlug = viewingSlug,
        onBack = onBack,
        onSend = { model.send(it, locale, viewingSlug) },
        onDraft = model::updateDraft,
        identity = identity,
        onVerify = verify,
        onStop = model::stop,
        onReset = model::reset,
        onOpenProduct = onOpenProduct,
        onConfirmProposal = { key, id -> model.confirmProposal(key, id, cart::refresh) },
        onDismissProposal = model::dismissProposal,
        onOpenCart = onOpenCart,
        onOpenStaff = onOpenStaff,
        onRate = model::rate,
    )
}

@Composable
private fun verifiedIdentity(
    account: AccountViewModel,
    onVerified: () -> Unit = {},
): Pair<Load<*>, () -> Unit> {
    val version by account.session.changes.collectAsStateWithLifecycle()
    var retry by remember { mutableStateOf(0) }
    var identity by remember(account, retry, version) { mutableStateOf<Load<*>>(Load.Loading) }
    LifecycleStartEffect(account, retry, version) {
        val checking = lifecycleScope.launch {
            account.state.first { !it.busy }
            if (version != account.session.version) return@launch
            val answer = account.verifyIdentity()
            account.session.accept(version) {
                identity = if (answer is Load.Failed && answer.error != LoadError.SIGN_IN) answer else Load.Ready(Unit)
                if (identity is Load.Ready) onVerified()
            }
        }
        onStopOrDispose {
            checking.cancel()
            identity = Load.Loading
        }
    }
    return identity to { retry++ }
}

/** [answer] once the session is verified, until then how the check stands. */
private fun <T> Load<*>.reveal(answer: Load<T>): Load<T> = when (this) {
    Load.Loading -> Load.Loading
    is Load.Failed -> this
    is Load.Ready -> answer
}

@Composable
private fun SessionContent(content: @Composable (Long) -> Unit) {
    val app = LocalContext.current.applicationContext as App
    val version by app.visits.session.changes.collectAsStateWithLifecycle()
    key(version) { content(version) }
}

/** In the phone's browser, where the links of the shop's mails open too. */
private fun Context.openShopPage(path: String) = openInBrowser(BuildConfig.ORIGIN.toUri().buildUpon().appendEncodedPath(path).build())
