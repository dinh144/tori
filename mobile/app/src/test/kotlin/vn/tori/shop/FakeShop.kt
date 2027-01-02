package vn.tori.shop

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.test.setMain
import kotlinx.coroutines.withTimeout
import mockwebserver3.Dispatcher
import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import mockwebserver3.RecordedRequest
import okhttp3.CookieJar
import org.junit.rules.ExternalResource
import vn.tori.shop.data.api.AssistantClient
import vn.tori.shop.data.api.toriApi
import vn.tori.shop.data.api.toriClient
import java.util.concurrent.CopyOnWriteArrayList

@OptIn(ExperimentalCoroutinesApi::class)
private val main = lazy { Dispatchers.setMain(Dispatchers.Unconfined) }

/** Set once for all tests: a call that one test left behind may still use it when the next begins, and a change then fails. */
fun startMain() = main.value

/** A server on this computer that answers each call, such as "GET /api/cart", with what the test gave it. */
class FakeShop : ExternalResource() {
    private val server = MockWebServer()
    val answers = mutableMapOf<String, () -> MockResponse>()

    /** The calls in their order, with the body after them. */
    val asked = CopyOnWriteArrayList<String>()
    val requests = CopyOnWriteArrayList<RecordedRequest>()

    val origin get() = server.url("/").toString().trimEnd('/')
    fun api(cookies: CookieJar = CookieJar.NO_COOKIES) = toriApi(origin, cookies)
    fun assistant(cookies: CookieJar = CookieJar.NO_COOKIES) = AssistantClient(origin, toriClient(origin, cookies))

    fun reply(body: String = "", code: Int = 200, contentType: String = "application/json") =
        MockResponse.Builder().code(code).setHeader("Content-Type", contentType).body(body).build()

    fun refuse(code: String, status: Int = 409) = reply("""{"detail":{"code":"$code"}}""", status)

    override fun before() {
        startMain()
        server.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse {
                requests += request
                asked += "${request.method} ${request.target} ${request.body?.utf8().orEmpty()}".trim()
                return answers["${request.method} ${request.target.substringBefore('?')}"]?.invoke() ?: reply(code = 404)
            }
        }
        server.start()
    }

    override fun after() {
        close()
    }

    fun close() = server.close()
}

fun <T> StateFlow<T>.await(ready: (T) -> Boolean): T = runBlocking { withTimeout(5_000) { first(ready) } }
