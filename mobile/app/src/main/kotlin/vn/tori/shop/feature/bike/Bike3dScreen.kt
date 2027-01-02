package vn.tori.shop.feature.bike

import android.util.Log
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.movableContentOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.LinkAnnotation
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextLinkStyles
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.withLink
import androidx.compose.ui.unit.dp
import com.google.android.filament.gltfio.FilamentInstance
import com.google.ar.core.ArCoreApk
import io.github.sceneview.SceneView
import io.github.sceneview.SurfaceType
import io.github.sceneview.loaders.ModelLoader
import io.github.sceneview.rememberEngine
import io.github.sceneview.rememberModelLoader
import java.io.IOException
import java.nio.ByteBuffer
import java.util.concurrent.TimeUnit
import kotlin.coroutines.resumeWithException
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.suspendCancellableCoroutine
import okhttp3.Call
import okhttp3.Callback
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import vn.tori.shop.R
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.LoadError
import vn.tori.shop.data.api.data
import vn.tori.shop.ui.common.BackButton
import vn.tori.shop.ui.common.Centred
import vn.tori.shop.ui.common.Loading
import vn.tori.shop.ui.common.PageTitle
import vn.tori.shop.ui.common.isWide
import vn.tori.shop.ui.common.pageBar

/** [model] is the resolved address of a GLB file. Orbit and zoom come from SceneView. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun Bike3dScreen(model: String, name: String, onBack: () -> Unit, onOpenAr: () -> Unit) {
    var attempt by remember { mutableIntStateOf(0) }
    // The samples of the testers are no bike of the shop.
    val title = stringResource(if ("/pilot/" in model) R.string.bike_3d_title_sample else R.string.bike_3d_title, name)
    Scaffold(
        topBar = { TopAppBar(title = { PageTitle(title) }, navigationIcon = { BackButton(onBack) }, colors = pageBar()) },
    ) { padding ->
        Box(Modifier.padding(padding).fillMaxSize()) {
            key(model, attempt) { Model(model, onRetry = { attempt++ }, onOpenAr) }
        }
    }
}

@Composable
private fun Model(model: String, onRetry: () -> Unit, onOpenAr: () -> Unit) {
    val engine = rememberEngine()
    val loader = rememberModelLoader(engine)
    val load = rememberBikeModel(loader, model)
    if (load is Load.Failed) {
        Centred {
            Text(stringResource(R.string.bike_3d_failed), Modifier.semantics { liveRegion = LiveRegionMode.Polite }, textAlign = TextAlign.Center)
            Button(onRetry) { Text(stringResource(R.string.retry)) }
        }
        return
    }
    val now by rememberUpdatedState(load)
    // Turning the phone moves the scene to its new place; building it anew would release the model.
    val stage = remember(engine, loader) {
        movableContentOf { modifier: Modifier ->
            // See-through over the stage colour of the web, on which black tyres stay visible in the dark theme too.
            Box(modifier.background(MaterialTheme.colorScheme.surfaceVariant), Alignment.Center) {
                SceneView(
                    Modifier.fillMaxSize(),
                    surfaceType = SurfaceType.TextureSurface,
                    engine = engine,
                    modelLoader = loader,
                    isOpaque = false,
                ) {
                    now.data?.let { ModelNode(it, scaleToUnits = 1f) }
                }
                if (now == Load.Loading) Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Loading()
                    Text(stringResource(R.string.bike_3d_loading))
                }
            }
        }
    }
    BoxWithConstraints(Modifier.fillMaxSize()) {
        if (isWide(maxWidth)) Row {
            stage(Modifier.weight(1f).fillMaxHeight())
            Controls(onOpenAr, Modifier.width(320.dp).fillMaxHeight())
        } else Column {
            stage(Modifier.weight(1f).fillMaxWidth())
            // At most half the screen, so large text scrolls instead of pushing the bike away.
            Controls(onOpenAr, Modifier.fillMaxWidth().heightIn(max = this@BoxWithConstraints.maxHeight / 2))
        }
    }
}

@Composable
private fun Controls(onOpenAr: () -> Unit, modifier: Modifier) = Column(
    modifier.verticalScroll(rememberScrollState()).padding(24.dp),
    verticalArrangement = Arrangement.spacedBy(12.dp),
) {
    Text(stringResource(R.string.bike_3d_hint))
    if (arIsPossible()) {
        Button(onOpenAr, Modifier.fillMaxWidth()) { Text(stringResource(R.string.bike_view_ar)) }
        ArNotice()
    }
}

/** False once Google says this phone cannot run AR. When it does not know yet, the AR screen explains what is missing. */
@Composable
private fun arIsPossible(): Boolean {
    val context = LocalContext.current.applicationContext
    val possible by produceState(false) {
        ArCoreApk.getInstance().checkAvailabilityAsync(context) { value = !it.isUnsupported }
    }
    return possible
}

/** Google asks every app that uses ARCore to say so: developers.google.com/ar/develop/privacy-requirements */
@Composable
private fun ArNotice() {
    val before = stringResource(R.string.ar_notice)
    val link = stringResource(R.string.ar_notice_link)
    Text(
        buildAnnotatedString {
            append("$before ")
            withLink(LinkAnnotation.Url("https://policies.google.com/privacy", TextLinkStyles(SpanStyle(textDecoration = TextDecoration.Underline)))) { append(link) }
            append(".")
        },
        style = MaterialTheme.typography.bodySmall,
        color = MaterialTheme.colorScheme.onSurfaceVariant,
    )
}

@Composable
internal fun rememberBikeModel(loader: ModelLoader, model: String): Load<FilamentInstance> =
    produceState<Load<FilamentInstance>>(Load.Loading, loader, model) {
        // The model loader owns the instance and releases it when the scene leaves composition.
        val instance = loadBikeModel(model) { loader.createModelInstance(it) }
        value = if (instance == null) Load.Failed(LoadError.OFFLINE) else Load.Ready(instance)
    }.value

internal val modelHttp = OkHttpClient.Builder().callTimeout(2, TimeUnit.MINUTES).build()

/** The shop's own models are below 2 MB; a file this large would not fit in a phone's memory for an app. */
private const val MAX_MODEL_BYTES = 50L * 1024 * 1024

/** Leaving the page ends the download. */
private suspend fun download(model: String, limit: Long): ByteBuffer = suspendCancellableCoroutine { waiting ->
    val call = modelHttp.newCall(Request.Builder().url(model).build())
    waiting.invokeOnCancellation { call.cancel() }
    call.enqueue(object : Callback {
        override fun onFailure(call: Call, e: IOException) = waiting.resumeWithException(e)

        override fun onResponse(call: Call, response: Response) = waiting.resumeWith(
            runCatching {
                response.use {
                    if (!it.isSuccessful) throw IOException("Model request failed")
                    val source = it.body.source()
                    if (it.body.contentLength() > limit || source.request(limit + 1)) throw IOException("Model is too large")
                    ByteBuffer.wrap(source.readByteArray())
                }
            },
        )
    })
}

/** Read signed assets here so even SceneView's own failure logs only work with a buffer. */
internal suspend fun <T : Any> loadBikeModel(model: String, limit: Long = MAX_MODEL_BYTES, decode: (ByteBuffer) -> T): T? {
    try {
        return decode(download(model, limit))
    } catch (cancelled: CancellationException) {
        throw cancelled
    } catch (_: IOException) {
        Log.w("Tori3d", "Could not download bike model")
    } catch (_: Exception) {
        Log.w("Tori3d", "Could not load bike model")
    }
    return null
}
