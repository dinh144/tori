package vn.tori.shop.data.api

import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import okhttp3.Request
import kotlin.coroutines.AbstractCoroutineContextElement
import kotlin.coroutines.CoroutineContext

/** The lifetime of private state and of replies that can update it. */
class Session {
    private val mutableVersion = MutableStateFlow(0L)
    val changes = mutableVersion.asStateFlow()
    val version get() = changes.value
    @Volatile
    internal var bookingVersion = 0L
        private set
    private val resets = mutableMapOf<Job, () -> Unit>()

    fun onChange(scope: CoroutineScope, reset: () -> Unit) {
        val job = checkNotNull(scope.coroutineContext[Job])
        synchronized(resets) { resets[job] = reset }
        job.invokeOnCompletion { synchronized(resets) { resets.remove(job) } }
    }

    fun advance(keepBookings: Boolean = false) {
        val callbacks = synchronized(resets) {
            if (!keepBookings) bookingVersion++
            mutableVersion.value += 1
            resets.values.toList()
        }
        callbacks.forEach { it() }
    }

    fun accept(version: Long, reply: () -> Unit) {
        if (version == this.version) reply()
    }

    fun launch(scope: CoroutineScope, work: suspend CoroutineScope.() -> Unit): Job =
        scope.launch(Reply(this, version), block = work)

    suspend fun <T> run(work: suspend () -> T): T = withContext(Reply(this, version)) { work() }

    internal fun stamp(request: Request) =
        request.newBuilder().tag(RequestVersion::class.java, RequestVersion(version)).build()

    internal fun hasStamp(request: Request) = request.tag(RequestVersion::class.java) != null

    internal fun requestVersion(request: Request) = request.tag(RequestVersion::class.java)?.value ?: version

    private class RequestVersion(val value: Long)

    private class Reply(val session: Session, val version: Long) : AbstractCoroutineContextElement(Key) {
        companion object Key : CoroutineContext.Key<Reply>
    }

    companion object {
        internal suspend fun checkReply() {
            val context = currentCoroutineContext()
            context.ensureActive()
            val reply = context[Reply] ?: return
            if (reply.version != reply.session.version) throw CancellationException("Session changed")
        }
    }
}
