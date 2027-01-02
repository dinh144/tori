package vn.tori.shop

import kotlinx.serialization.ExperimentalSerializationApi
import kotlinx.serialization.descriptors.PrimitiveKind
import kotlinx.serialization.descriptors.SerialDescriptor
import kotlinx.serialization.descriptors.StructureKind
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.serializer
import okhttp3.RequestBody
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import retrofit2.http.Body
import retrofit2.http.DELETE
import retrofit2.http.GET
import retrofit2.http.HTTP
import retrofit2.http.Header
import retrofit2.http.POST
import retrofit2.http.PUT
import retrofit2.http.Query
import vn.tori.shop.data.api.ProductDelivery
import vn.tori.shop.data.api.ToriApi
import java.lang.reflect.ParameterizedType
import java.lang.reflect.WildcardType

/**
 * Compares the app's API classes with openapi.json, the copy that backend/tests/test_mobile_contract.py
 * keeps equal to the real API. A renamed field fails there first, then here.
 */
@OptIn(ExperimentalSerializationApi::class)
class ContractTest {
    // Sent by the next web release. Remove a name once openapi.json has it.
    private val coming = emptySet<String>()

    private val contract = Json.parseToJsonElement(
        checkNotNull(javaClass.getResource("/openapi.json")).readText(),
    ).jsonObject
    private val problems = mutableListOf<String>()

    @Test
    fun `every call and every field the app uses is in the API`() {
        // Kotlin adds a static helper for each call with default values.
        val calls = ToriApi::class.java.declaredMethods.filter { it.annotations.isNotEmpty() }
        assertTrue(calls.isNotEmpty())
        calls.forEach { call ->
            val path = call.annotations.firstNotNullOf(::name)
            val answer = contract["answers"]!!.jsonObject[path] ?: return@forEach problems.plusAssign("$path is not in openapi.json")

            val known = contract["parameters"]!!.jsonObject[path]!!.jsonObject
            val sent = call.parameterAnnotations.flatMap { it.toList() }.mapNotNull { (it as? Query)?.value ?: (it as? Header)?.value }
            sent.filter { it !in known && "$path?$it" !in coming }.forEach { problems += "$path has no parameter $it" }
            known.filter { (name, required) -> required.jsonPrimitive.content == "true" && name !in sent && "{$name}" !in path }
                .forEach { problems += "$path needs ${it.key}" }

            // The last parameter of a suspend function is Continuation<in Answer>.
            val continuation = call.genericParameterTypes.last() as ParameterizedType
            val type = (continuation.actualTypeArguments[0] as WildcardType).lowerBounds[0]
            if (answer is JsonNull) {
                if (type != Unit::class.java) problems += "$path has no answer to read"
            } else {
                val descriptor = if (path == "/api/delivery-estimate") {
                    // Retrofit returns an HTTP response around this nullable body.
                    serializer<ProductDelivery?>().descriptor
                } else serializer(type).descriptor
                compare(path, descriptor, answer.jsonObject)
            }

            // Raw bytes, such as a photo, stand in no schema.
            val body = call.parameterAnnotations.indexOfFirst { list -> list.any { it is Body } }
                .takeIf { it < 0 || call.genericParameterTypes[it] != RequestBody::class.java } ?: -1
            val wanted = contract["bodies"]!!.jsonObject[path]?.jsonObject
            if (wanted == null || body < 0) {
                if (wanted != null || body >= 0) problems += "$path: the app and the API disagree about a body"
                return@forEach
            }
            val sentBody = serializer(call.genericParameterTypes[body]).descriptor
            compare("$path body", sentBody, wanted, sent = true)
            val schema = contract["schemas"]!!.jsonObject[wanted["\$ref"]!!.jsonPrimitive.content.substringAfterLast('/')]!!.jsonObject
            val fields = (0 until sentBody.elementsCount).map(sentBody::getElementName)
            schema["required"]?.jsonArray.orEmpty().map { it.jsonPrimitive.content }.filter { it !in fields }
                .forEach { problems += "$path body needs $it" }
        }
        assertEquals("", problems.joinToString("\n"))
    }

    /** The name of a call in openapi.json: the path, after the method when that is not GET. */
    private fun name(annotation: Annotation) = when (annotation) {
        is GET -> "/${annotation.value}"
        is PUT -> "PUT /${annotation.value}"
        is POST -> "POST /${annotation.value}"
        is DELETE -> "DELETE /${annotation.value}"
        is HTTP -> "${annotation.method} /${annotation.path}"
        else -> null
    }

    /** [sent]: the app writes this, so it may promise more than the API asks for. */
    private fun compare(place: String, app: SerialDescriptor, api: JsonObject, sent: Boolean = false) {
        val choices = (api["anyOf"] as? JsonArray)?.map { it.jsonObject } ?: listOf(api)
        val (nulls, kinds) = choices.partition { it["type"]?.jsonPrimitive?.content == "null" }
        if (nulls.isNotEmpty() && !app.isNullable && !sent) problems += "$place can be null"
        // A number or a word: only an open value can hold both.
        if (kinds.size > 1) {
            if (app.serialName != "kotlinx.serialization.json.JsonPrimitive") problems += "$place has more than one type"
            return
        }
        val kind = kinds.single()

        val name = kind["\$ref"]?.jsonPrimitive?.content?.substringAfterLast('/')
        if (name != null) {
            if (app.kind != StructureKind.CLASS) problems += "$place is an object"
            else compareFields(name, app, contract["schemas"]!!.jsonObject[name]!!.jsonObject, sent)
            return
        }
        val fits = when (val type = kind["type"]!!.jsonPrimitive.content) {
            "string" -> app.kind == PrimitiveKind.STRING
            "integer" -> app.kind == PrimitiveKind.INT || app.kind == PrimitiveKind.LONG
            "boolean" -> app.kind == PrimitiveKind.BOOLEAN
            "array" -> app.kind == StructureKind.LIST
            "object" -> app.kind == StructureKind.MAP
            else -> error("$place: teach this test the type $type")
        }
        if (!fits) problems += "$place is ${kind["type"]}, the app reads ${app.kind}"
        else if (app.kind == StructureKind.LIST) compare("$place[]", app.getElementDescriptor(0), kind["items"]!!.jsonObject, sent)
    }

    private fun compareFields(name: String, app: SerialDescriptor, schema: JsonObject, sent: Boolean) {
        val required = schema["required"]?.jsonArray.orEmpty().map { it.jsonPrimitive.content }
        for (index in 0 until app.elementsCount) {
            val field = app.getElementName(index)
            val place = "$name.$field"
            val property = schema["properties"]!!.jsonObject[field]
            if (property == null) {
                if (place !in coming || !app.isElementOptional(index)) problems += "$place is not in the API"
                continue
            }
            if (field !in required && !app.isElementOptional(index) && !sent) problems += "$place may be left out"
            compare(place, app.getElementDescriptor(index), property.jsonObject, sent)
        }
    }
}
