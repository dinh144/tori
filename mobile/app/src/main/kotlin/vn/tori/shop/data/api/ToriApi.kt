package vn.tori.shop.data.api

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import okhttp3.Call
import okhttp3.CookieJar
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.RequestBody
import okhttp3.ResponseBody
import retrofit2.Converter
import retrofit2.Response
import retrofit2.Retrofit
import retrofit2.converter.kotlinx.serialization.asConverterFactory
import retrofit2.create
import retrofit2.http.Body
import retrofit2.http.DELETE
import retrofit2.http.GET
import retrofit2.http.HTTP
import retrofit2.http.Header
import retrofit2.http.POST
import retrofit2.http.PUT
import retrofit2.http.Path
import retrofit2.http.Query
import java.io.IOException
import java.lang.reflect.Type

// ContractTest compares this file with the backend. Fields the app does not show are left out.

interface ToriApi {
    @GET("api/bikes")
    suspend fun bikes(
        @Query("locale") locale: String,
        @Query("category") category: String? = null,
        @Query("size") size: String? = null,
        @Query("min_price_vnd") minPriceVnd: Long? = null,
        @Query("max_price_vnd") maxPriceVnd: Long? = null,
        @Query("in_stock") inStock: Boolean? = null,
        @Query("store") store: String? = null,
        // shortcut: 100 is the server's maximum, load by page once the shop has more bikes than that
        @Query("limit") limit: Int = 100,
    ): List<BikeCard>

    @GET("api/bikes/{slug}")
    suspend fun bike(@Path("slug") slug: String, @Query("locale") locale: String): BikeDetail

    /** Every kind of product, bikes too. [limit] is the server's maximum. */
    @GET("api/products")
    suspend fun products(
        @Query("locale") locale: String,
        @Query("kind") kind: String? = null,
        @Query("size") size: String? = null,
        @Query("min_price_vnd") minPriceVnd: Long? = null,
        @Query("max_price_vnd") maxPriceVnd: Long? = null,
        @Query("in_stock") inStock: Boolean? = null,
        @Query("store") store: String? = null,
        @Query("offset") offset: Int? = null,
        @Query("limit") limit: Int = 100,
    ): List<BikeCard>

    @GET("api/products/{slug}")
    suspend fun product(@Path("slug") slug: String, @Query("locale") locale: String): BikeDetail

    /** The workshop's paid services, by name. */
    @GET("api/services")
    suspend fun services(): Services

    @GET("api/stores")
    suspend fun stores(): List<Store>

    @GET("api/stock")
    suspend fun stock(@Query("store") store: String, @Query("sku") sku: String): StockSnapshot

    @GET("api/pickup-slots")
    suspend fun pickupSlots(@Query("store_id") storeId: Int): List<PickupSlot>

    @GET("api/zones")
    suspend fun zones(): List<DeliveryZone>

    @GET("api/delivery-estimate")
    suspend fun deliveryEstimate(@Query("sku") sku: String, @Query("locality") locality: String): Response<ProductDelivery?>

    @GET("api/cart")
    suspend fun cart(): Cart

    @PUT("api/cart/lines/{sku}")
    suspend fun setCartLine(@Path("sku") sku: String, @Body edit: CartEdit): Cart

    @DELETE("api/cart/lines/{sku}")
    suspend fun removeCartLine(
        @Path("sku") sku: String,
        @Query("checkout_id") checkoutId: String,
        @Query("revision") revision: Int,
    ): Cart

    @POST("api/cart/services")
    suspend fun addCartService(@Body edit: CartServiceEdit): Cart

    @HTTP(method = "DELETE", path = "api/cart/services/{service_id}", hasBody = true)
    suspend fun removeCartService(@Path("service_id") id: String, @Body version: CartVersion): Cart

    @POST("api/workshop/suggestion")
    suspend fun suggestService(@Body problem: FaultProblem): ServiceSuggestion

    @POST("api/bookings/assessments")
    suspend fun bookAssessment(@Header("Idempotency-Key") key: String, @Body ask: AssessmentAsk): Booking

    @DELETE("api/chat/history")
    suspend fun forgetChat()

    @POST("api/chat/proposals/{proposal_id}/confirm")
    suspend fun confirmProposal(@Path("proposal_id") id: String, @Body confirm: ProposalConfirmation): Map<String, Int>

    @POST("api/chat/turns/{turn_id}/rating")
    suspend fun rateTurn(@Path("turn_id") id: String, @Body rating: TurnRating)

    @POST("api/auth/login")
    suspend fun signIn(@Body credentials: Credentials): SignInResult

    @POST("api/auth/two-step")
    suspend fun verifyTwoStep(@Body code: SignInCode): TwoStepProfile

    @POST("api/logout")
    suspend fun signOut()

    @GET("api/me")
    suspend fun me(): Profile

    @GET("api/me/orders")
    suspend fun orders(): List<AccountOrder>

    @GET("api/orders/{order_id}")
    suspend fun order(@Path("order_id") id: String): OrderDetail

    @GET("api/orders/{order_id}/trips")
    suspend fun trips(@Path("order_id") id: String): Deliveries

    @GET("api/orders/{order_id}/warranty")
    suspend fun warranty(@Path("order_id") id: String): List<UnitWarranty>

    // A repeated [key] with the same body gets the first answer again, so a lost answer never makes a second request.
    @POST("api/orders/{order_id}/warranty-requests")
    suspend fun askWarranty(@Path("order_id") id: String, @Header("Idempotency-Key") key: String, @Body ask: WarrantyAsk): JsonObject

    @POST("api/orders/{order_id}/returns")
    suspend fun askReturn(@Path("order_id") id: String, @Header("Idempotency-Key") key: String, @Body ask: ReturnAsk): JsonObject

    /** [photo] is the picture itself, a JPEG or PNG. */
    @POST("api/orders/{order_id}/return-photos")
    suspend fun sendPhoto(@Path("order_id") id: String, @Body photo: RequestBody): PhotoId

    /** The bikes that stand in a store today. */
    @GET("api/test-rides/bikes")
    suspend fun testRideBikes(@Query("product") product: String): List<TestRideBike>

    @GET("api/workshop/availability")
    suspend fun freeTimes(@Query("store_id") storeId: Int, @Query("day") day: String, @Query("service") service: String): FreeTimes

    /** Gives a visitor without an account the cookie that a booking belongs to. */
    @POST("api/bookings/assessment-session")
    suspend fun startVisitor()

    @POST("api/bookings/test-rides")
    suspend fun bookTestRide(@Header("Idempotency-Key") key: String, @Body ride: TestRideAsk): Booking

    @GET("api/bookings/{booking_id}")
    suspend fun booking(@Path("booking_id") id: String): Booking
}

@Serializable
data class UsdRate(
    val source: String,
    @SerialName("effective_on") val effectiveOn: String,
    @SerialName("vnd_per_usd") val vndPerUsd: String? = null,
)

@Serializable
data class BikeCard(
    val slug: String,
    val name: String,
    val category: String,
    @SerialName("category_name") val categoryName: String,
    @SerialName("poster_path") val posterPath: String?,
    @SerialName("from_price_vnd") val fromPriceVnd: Long?,
    @SerialName("from_price_usd_minor") val fromPriceUsdMinor: Long?,
    @SerialName("usd_rate") val usdRate: UsdRate?,
    val available: Int,
    @SerialName("price_converted") val priceConverted: Boolean = false,
    /** Null from a server that does not list sizes yet; it does not know the store filter either. */
    val sizes: List<String>? = null,
    val kind: String = "bike",
    val brand: String? = null,
)

@Serializable
data class BikeDetail(
    val slug: String,
    val name: String,
    val category: String,
    @SerialName("category_name") val categoryName: String,
    val description: String,
    val demo: Boolean,
    val provenance: JsonObject,
    val photos: List<PublicPhoto>,
    val specs: JsonObject,
    @SerialName("usd_rate") val usdRate: UsdRate?,
    val variants: List<Variant>,
    /** Above this sum the shop takes a deposit and does not deliver. */
    @SerialName("card_limit_vnd") val cardLimitVnd: Long? = null,
)

/** A photo the shop's staff added; [alt] says what it shows. */
@Serializable
data class PublicPhoto(val url: String, val alt: String)

@Serializable
data class Variant(
    val sku: String,
    val options: Map<String, String>,
    val media: Media?,
    @SerialName("price_vnd") val priceVnd: Long?,
    @SerialName("price_usd_minor") val priceUsdMinor: Long?,
    val purchasable: Boolean,
    val available: Int,
    /** No recorded weight, so no delivery fee: the shop cannot send it. */
    @SerialName("pickup_only") val pickupOnly: Boolean = false,
)

@Serializable
data class Media(
    @SerialName("poster_path") val posterPath: String,
    @SerialName("angle_paths") val anglePaths: List<String>,
    @SerialName("glb_path") val glbPath: String? = null,
    @SerialName("reference_size") val referenceSize: String? = null,
)

@Serializable
data class Store(
    val id: Int,
    val code: String,
    @SerialName("name_vi") val nameVi: String,
    @SerialName("name_en") val nameEn: String,
) {
    fun name(vi: Boolean) = if (vi) nameVi.replace(Regex("^Thành phố "), "TP. ") else nameEn
}

@Serializable
data class StockSnapshot(val entries: List<StockEntry>)

@Serializable
data class StockEntry(val sku: String, val available: Int)

@Serializable
data class PickupSlot(@SerialName("starts_at") val startsAt: String, val available: Int)

@Serializable
data class DeliveryZone(
    val locality: String,
    @SerialName("name_vi") val nameVi: String?,
    @SerialName("name_en") val nameEn: String?,
)

@Serializable
data class ProductDelivery(
    val estimate: DeliveryEstimate? = null,
    val refusal: String? = null,
    @SerialName("fee_vnd") val feeVnd: Long? = null,
)

@Serializable
data class DeliveryEstimate(val earliest: String, val latest: String)

@Serializable
data class Cart(
    @SerialName("checkout_id") val checkoutId: String,
    /** Goes up with every change; an edit with an old one is refused. */
    val revision: Int,
    val lines: List<CartLine>,
    val services: List<CartService> = emptyList(),
    @SerialName("usd_rate") val usdRate: UsdRate? = null,
    /** Above this sum the shop takes a deposit and does not deliver. */
    @SerialName("card_limit_vnd") val cardLimitVnd: Long? = null,
) {
    val count get() = lines.sumOf { it.quantity } + services.size
}

@Serializable
data class CartLine(
    val sku: String,
    val options: Map<String, String>,
    val quantity: Int,
    @SerialName("unit_vnd") val unitVnd: Long?,
    val stock: List<LineStock>,
    @SerialName("unit_usd_minor") val unitUsdMinor: Long? = null,
    @SerialName("product_slug") val productSlug: String? = null,
    @SerialName("name_vi") val nameVi: String? = null,
    @SerialName("name_en") val nameEn: String? = null,
    @SerialName("weight_grams") val weightGrams: Long? = null,
    @SerialName("includes_bike") val includesBike: Boolean = true,
    /** Set for a part bought for one bike the customer owns; its quantity is fixed. */
    @SerialName("bike_unit_id") val bikeUnitId: String? = null,
) {
    val available get() = stock.sumOf { it.available }
    fun name(vi: Boolean) = (if (vi) nameVi else nameEn) ?: sku
}

@Serializable
data class LineStock(val available: Int)

@Serializable
data class Services(
    val services: List<Service>,
    val stores: List<WorkshopStore> = emptyList(),
    @SerialName("usd_rate") val usdRate: UsdRate? = null,
)

@Serializable
data class Service(
    val code: String,
    @SerialName("name_vi") val nameVi: String,
    @SerialName("name_en") val nameEn: String,
    val minutes: Int = 0,
    @SerialName("price_vnd") val priceVnd: Long = 0,
    val assessment: Boolean = false,
    val active: Boolean = true,
    val revision: Int = 1,
)

@Serializable
data class WorkshopStore(
    val id: Int,
    @SerialName("name_vi") val nameVi: String,
    @SerialName("name_en") val nameEn: String,
) {
    fun name(vi: Boolean) = if (vi) nameVi.replace(Regex("^Thành phố "), "TP. ") else nameEn
}

/** [service] is the shop's code, not a name to show. */
@Serializable
data class CartService(
    val id: String,
    val service: String,
    @SerialName("starts_at") val startsAt: String,
    @SerialName("store_id") val storeId: Int,
)

@Serializable
data class CartServiceEdit(
    @SerialName("checkout_id") val checkoutId: String,
    val revision: Int,
    val service: String,
    @SerialName("store_id") val storeId: Int,
    @SerialName("starts_at") val startsAt: String,
)

@Serializable
data class FaultProblem(val problem: String)

@Serializable
data class ServiceSuggestion(val service: String?, val answered: Boolean)

/** Not a data class: its toString would show the contact. */
@Serializable
class AssessmentAsk(
    val contact: String,
    @SerialName("store_id") val storeId: Int,
    @SerialName("starts_at") val startsAt: String,
    @SerialName("service_revision") val serviceRevision: Int,
)

@Serializable
data class ProposalConfirmation(val confirmed: Boolean)

@Serializable
data class TurnRating(val helpful: Boolean)

@Serializable
data class CartVersion(@SerialName("checkout_id") val checkoutId: String, val revision: Int)

@Serializable
data class CartEdit(@SerialName("checkout_id") val checkoutId: String, val revision: Int, val quantity: Int)

/** Not a data class: its toString would show the password. */
@Serializable
class Credentials(val email: String, val password: String)

@Serializable
class SignInCode(val code: String)

@Serializable
data class SignInResult(
    val email: String? = null,
    val role: String? = null,
    @SerialName("two_step_required") val twoStepRequired: Boolean? = null,
)

@Serializable
data class Profile(val email: String, val role: String)

@Serializable
data class TwoStepProfile(
    val email: String,
    val role: String,
    @SerialName("recovery_codes_left") val recoveryCodesLeft: Int? = null,
)

@Serializable
data class AccountOrder(
    @SerialName("order_id") val id: String,
    val state: String,
    val cancelled: Boolean,
    val currency: String,
    @SerialName("total_minor") val totalMinor: Long,
    @SerialName("placed_at") val placedAt: String? = null,
    /** The first item, and how many there are. */
    @SerialName("name_vi") val nameVi: String? = null,
    @SerialName("name_en") val nameEn: String? = null,
    @SerialName("item_count") val itemCount: Int = 0,
)

@Serializable
data class OrderDetail(
    val id: String,
    /** Goes up with every change; a request made on an old one is refused. */
    val revision: Int,
    val state: String,
    val cancelled: Boolean,
    @SerialName("placed_at") val placedAt: String?,
    val currency: String,
    @SerialName("total_minor") val totalMinor: Long,
    @SerialName("payment_status") val paymentStatus: String,
    @SerialName("fee_minor") val feeMinor: Long,
    val cash: Cash?,
    @SerialName("pickup_store_id") val pickupStoreId: Int?,
    val appointment: Pickup?,
    @SerialName("can_book") val canBook: Boolean,
    val lines: List<OrderLine>,
    val units: List<OrderUnit>,
    val shipments: List<Shipment>,
    val workshop: List<WorkshopVisit>,
    val refunds: List<Refund>,
    val aftercare: Aftercare,
    /** Until when the shop waits for the money. */
    val deadline: String? = null,
    @SerialName("discount_minor") val discountMinor: Long = 0,
    @SerialName("reward_minor") val rewardMinor: Long = 0,
    @SerialName("trade_in_minor") val tradeInMinor: Long = 0,
    /** Agreed at checkout; [cash] is empty until it is paid. */
    @SerialName("deposit_minor") val depositMinor: Long = 0,
    @SerialName("trade_in_refusal") val tradeInRefusal: TradeInRefusal? = null,
)

/** Why the store kept the new bike, in the words of its staff. */
@Serializable
data class TradeInRefusal(val reason: String, @SerialName("credit_kept") val creditKept: Boolean)

/** [amountMinor] is what is left to pay after the deposit. */
@Serializable
data class Cash(
    val method: String,
    val state: String,
    @SerialName("amount_minor") val amountMinor: Long,
    @SerialName("deposit_minor") val depositMinor: Long = 0,
)

@Serializable
data class Pickup(val state: String, @SerialName("starts_at") val startsAt: String?, val ready: Boolean)

@Serializable
data class OrderLine(val id: String, val name: String, val options: Map<String, String>, val quantity: Int)

@Serializable
data class OrderUnit(
    val id: String,
    @SerialName("line_id") val lineId: String,
    @SerialName("shipment_id") val shipmentId: String? = null,
    val disposition: String = "active",
)

@Serializable
data class Shipment(
    val id: String,
    val status: String,
    @SerialName("promised_on") val promisedOn: String,
    val tracking: String?,
    /** Visits at the door where nobody took the parcel, paid by card or in cash. */
    @SerialName("cash_delivery_attempts") val missed: Int,
    @SerialName("store_id") val storeId: Int? = null,
)

@Serializable
data class WorkshopVisit(
    val id: String,
    val name: String,
    @SerialName("starts_at") val startsAt: String,
    val state: String,
    @SerialName("name_vi") val nameVi: String = "",
    @SerialName("name_en") val nameEn: String = "",
) {
    fun name(vi: Boolean) = (if (vi) nameVi else nameEn).ifEmpty { name }
}

@Serializable
data class Refund(
    @SerialName("amount_minor") val amountMinor: Long,
    val status: String,
    @SerialName("includes_delivery_fee") val includesDeliveryFee: Boolean = false,
)

@Serializable
data class Aftercare(
    @SerialName("return_units") val returnable: List<ReturnUnit> = emptyList(),
    @SerialName("return_claims") val claims: List<ReturnClaim> = emptyList(),
)

/** An item the customer has and may ask to give back; for a change of mind only until [until]. */
@Serializable
data class ReturnUnit(
    @SerialName("unit_id") val unitId: String,
    @SerialName("cutoff_at") val until: String,
    @SerialName("change_of_mind") val changeOfMind: Boolean,
)

@Serializable
data class ReturnClaim(@SerialName("unit_id") val unitId: String, val status: String, @SerialName("requested_at") val requestedAt: String)

/** [issue] is one of the server's words, such as "faulty"; photos go with one faulty item only. */
@Serializable
data class ReturnAsk(
    val revision: Int,
    @SerialName("unit_ids") val unitIds: List<String>,
    val reason: String,
    val issue: String,
    @SerialName("photo_ids") val photoIds: List<String>? = null,
)

@Serializable
data class PhotoId(val id: String)

@Serializable
data class WarrantyAsk(@SerialName("unit_id") val unitId: String, val fault: String)

@Serializable
data class UnitWarranty(
    @SerialName("unit_id") val unitId: String,
    val name: String,
    val size: String?,
    @SerialName("received_at") val receivedAt: String?,
    /** False: the order kept no terms, these are today's. */
    @SerialName("saved_with_order") val savedWithOrder: Boolean,
    val terms: List<WarrantyTerm>,
    val requests: List<WarrantyRequest>,
    @SerialName("can_request") val canRequest: Boolean,
)

/** [term] is a number of months or the word "lifetime". */
@Serializable
data class WarrantyTerm(val part: Both, val term: JsonPrimitive, @SerialName("ends_on") val endsOn: String?)

@Serializable
data class Both(val vi: String, val en: String)

@Serializable
data class WarrantyRequest(val status: String, val fault: String, val note: String?, @SerialName("requested_at") val requestedAt: String)

/** The shop's simulated rides: no carrier is connected and the page has to say so. */
@Serializable
data class Deliveries(@SerialName("server_time") val serverTime: String, val deliveries: List<Delivery>)

@Serializable
data class Delivery(
    @SerialName("shipment_id") val shipmentId: String,
    val status: String,
    @SerialName("delivered_at") val deliveredAt: String?,
    val trip: Trip,
)

@Serializable
data class Trip(
    val attempt: Int,
    val state: String,
    val step: String,
    val steps: List<TripStep>,
    @SerialName("remaining_seconds") val remainingSeconds: Int,
    @SerialName("failed_at") val failedAt: String?,
    @SerialName("failed_reason") val failedReason: String?,
    /** "real" has a quarter of an hour of play, "demo" is a quick show. */
    val pace: String = "demo",
)

/** [at] is null for a step that has not begun. */
@Serializable
data class TripStep(val step: String, val at: String?)

@Serializable
data class TestRideBike(
    @SerialName("variant_id") val variantId: Int,
    val sku: String,
    @SerialName("name_en") val nameEn: String,
    @SerialName("name_vi") val nameVi: String,
    val size: String?,
    val finish: String?,
    @SerialName("store_id") val storeId: Int,
)

@Serializable
data class FreeTimes(@SerialName("service_revision") val serviceRevision: Int, @SerialName("starts_at") val startsAt: List<String>)

/** Not a data class: its toString would show the contact. */
@Serializable
class TestRideAsk(
    val contact: String,
    @SerialName("store_id") val storeId: Int,
    @SerialName("starts_at") val startsAt: String,
    @SerialName("service_revision") val serviceRevision: Int,
    @SerialName("variant_id") val variantId: Int,
)

@Serializable
data class Booking(
    val id: String,
    @SerialName("service_code") val serviceCode: String,
    @SerialName("name_en") val nameEn: String = "",
    @SerialName("name_vi") val nameVi: String = "",
    @SerialName("store_name_en") val storeEn: String = "",
    @SerialName("store_name_vi") val storeVi: String = "",
    @SerialName("starts_at") val startsAt: String,
    val state: String,
    /** What a free visit is for, such as the bike to try. */
    val visit: Map<String, String>? = null,
)

/** Pictures and 3D files: the server sends a path on its own origin or a full address on a maker's site. */
fun assetUrl(origin: String, path: String): String? = origin.toHttpUrl().resolve(path)?.toString()

private val json = Json { ignoreUnknownKeys = true }

private val locallyHandledUnauthorizedPaths = setOf(
    "/api/auth/login",
    "/api/me",
    "/api/bookings/assessment-session",
    "/api/bookings/assessments",
    "/api/bookings/test-rides",
)

/** Shared client so REST calls and SSE assistant calls share Origin, User-Agent and session cookies. */
fun toriClient(
    origin: String,
    cookies: CookieJar = CookieJar.NO_COOKIES,
    session: Session? = null,
    onUnauthorized: (version: Long, code: String?) -> Unit = { _, _ -> },
): OkHttpClient = OkHttpClient.Builder()
    .cookieJar(cookies)
    .addInterceptor { chain ->
        // The server refuses a change without its own origin, and names the device in the list of sign-ins.
        val original = chain.request()
        val base = if (session == null || session.hasStamp(original)) original else session.stamp(original)
        val request = base.newBuilder()
            .header("Origin", origin.trimEnd('/'))
            .header("User-Agent", "Tori Android")
            .build()
        val version = session?.requestVersion(request) ?: 0L
        val response = chain.proceed(request)
        if (cookies.rejectedShopCookie(response)) {
            response.close()
            throw ShopCookieRejected()
        }
        if (response.code == 401) {
            val code = try {
                shopCode(response.peekBody(4096).string())
            } catch (_: IOException) {
                null
            }
            val path = request.url.encodedPath
            // Other refusals, such as "customers only", leave a sign-in that still works.
            if (code == "session_required" || path == "/api/me") response.networkResponse?.request?.let(cookies::dropEndedSession)
            // Booking reports its own refusal after clearing the session.
            if (version == (session?.version ?: 0L) && path !in locallyHandledUnauthorizedPaths) onUnauthorized(version, code)
        }
        response
    }
    .addNetworkInterceptor { chain ->
        val request = chain.request()
        val version = session?.requestVersion(request)
        if (version != session?.version) throw IOException("Session changed")
        val response = chain.proceed(request)
        if (version == session?.version) response else response.newBuilder().removeHeader("Set-Cookie").build()
    }
    .build()

private object ProductDeliveryConverter : Converter.Factory() {
    override fun responseBodyConverter(type: Type, annotations: Array<Annotation>, retrofit: Retrofit): Converter<ResponseBody, *>? {
        if (type != ProductDelivery::class.java) return null
        // Retrofit's Java type loses nullability, but an unknown SKU returns JSON null.
        return Converter<ResponseBody, ProductDelivery?> { body -> json.decodeFromString<ProductDelivery?>(body.string()) }
    }
}

/** [cookies] keep the guest's cart and the sign-in; without them every call is a new visitor. */
fun toriApi(
    origin: String,
    cookies: CookieJar = CookieJar.NO_COOKIES,
    client: OkHttpClient = toriClient(origin, cookies),
    session: Session? = null,
): ToriApi = Retrofit.Builder()
    .baseUrl("${origin.trimEnd('/')}/")
    .callFactory(Call.Factory { request -> client.newCall(session?.stamp(request) ?: request) })
    .addConverterFactory(ProductDeliveryConverter)
    .addConverterFactory(json.asConverterFactory("application/json".toMediaType()))
    .build()
    .create()
