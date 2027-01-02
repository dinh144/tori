package vn.tori.shop.data.api

import kotlinx.serialization.SerializationException
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import retrofit2.HttpException
import java.io.IOException

enum class LoadError { OFFLINE, BUSY, MISSING, SIGN_IN, COOKIE, SERVER }

sealed interface Load<out T> {
    data object Loading : Load<Nothing>
    data class Ready<T>(val data: T) : Load<T>

    /** [code] is the shop's own word for why it refused, such as `cart_changed`. */
    data class Failed(val error: LoadError, val code: String? = null, val status: Int? = null) : Load<Nothing> {
        /** The shop said no. After any other failure nobody knows whether a change arrived. */
        val refused get() = status != null && status < 500
    }
}

val <T> Load<T>.data: T? get() = (this as? Load.Ready)?.data

suspend fun <T> load(work: suspend () -> T): Load<T> {
    Session.checkReply()
    val answer = readLoad(work)
    Session.checkReply()
    return answer
}

private suspend fun <T> readLoad(work: suspend () -> T): Load<T> = try {
    Load.Ready(work())
} catch (_: ShopCookieRejected) {
    Load.Failed(LoadError.COOKIE)
} catch (_: IOException) {
    Load.Failed(LoadError.OFFLINE)
} catch (error: HttpException) {
    Load.Failed(
        when (error.code()) {
            401 -> LoadError.SIGN_IN
            404 -> LoadError.MISSING
            429 -> LoadError.BUSY
            else -> LoadError.SERVER
        },
        try {
            shopCode(error.response()?.errorBody()?.string().orEmpty())
        } catch (_: IOException) {
            null
        },
        error.code(),
    )
} catch (_: SerializationException) {
    Load.Failed(LoadError.SERVER)
}

internal fun shopCode(body: String): String? = try {
    val answer = Json.parseToJsonElement(body) as? JsonObject
    ((answer?.get("detail") as? JsonObject)?.get("code") as? JsonPrimitive)?.content
} catch (_: SerializationException) {
    // A proxy in between may answer with a page of its own.
    null
}
