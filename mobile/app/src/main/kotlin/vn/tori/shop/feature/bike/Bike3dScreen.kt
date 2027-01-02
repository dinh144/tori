package vn.tori.shop.feature.bike

import android.util.Log
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.wrapContentSize
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.LinkAnnotation
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextLinkStyles
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.withLink
import androidx.compose.ui.unit.dp
import com.google.ar.core.ArCoreApk
import io.github.sceneview.ModelLoadState
import io.github.sceneview.SceneView
import io.github.sceneview.SurfaceType
import io.github.sceneview.rememberEngine
import io.github.sceneview.rememberModelLoadState
import io.github.sceneview.rememberModelLoader
import vn.tori.shop.R
import vn.tori.shop.data.api.LoadError
import vn.tori.shop.ui.common.BackButton
import vn.tori.shop.ui.common.ErrorWithRetry
import vn.tori.shop.ui.common.Loading

/** [model] is an https address of a GLB file or an asset path. Orbit and zoom come from SceneView. */
@Composable
fun Bike3dScreen(model: String, name: String, onBack: () -> Unit, onOpenAr: () -> Unit) {
    var attempt by remember { mutableIntStateOf(0) }
    Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
        key(attempt) { Model(model, name, onRetry = { attempt++ }, onOpenAr) }
        BackButton(onBack, Modifier.wrapContentSize(Alignment.TopStart).statusBarsPadding().padding(4.dp))
    }
}

@Composable
private fun Model(model: String, name: String, onRetry: () -> Unit, onOpenAr: () -> Unit) = Column {
    val engine = rememberEngine()
    val loader = rememberModelLoader(engine)
    val load = rememberModelLoadState(loader, model)
    if (load is ModelLoadState.Failed) {
        LaunchedEffect(load) { logModelLoadFailure(model) }
        ErrorWithRetry(LoadError.OFFLINE, onRetry)
        return@Column
    }
    // See-through over the stage colour of the web, on which black tyres stay visible in the dark theme too.
    Box(Modifier.fillMaxWidth().weight(1f).background(MaterialTheme.colorScheme.surfaceVariant), Alignment.Center) {
        SceneView(
            Modifier.fillMaxSize(),
            surfaceType = SurfaceType.TextureSurface,
            engine = engine,
            modelLoader = loader,
            isOpaque = false,
        ) {
            if (load is ModelLoadState.Ready) ModelNode(load.instance, scaleToUnits = 1f)
        }
        if (load is ModelLoadState.Loading) Loading()
    }
    Column(
        // At most half the screen, so large text scrolls instead of pushing the bike away.
        Modifier.fillMaxWidth().heightIn(max = LocalConfiguration.current.screenHeightDp.dp / 2)
            .verticalScroll(rememberScrollState()).navigationBarsPadding().padding(24.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        // Written out, because TalkBack cannot read a name on the 3D surface itself.
        Text(name, Modifier.semantics { heading() }, style = MaterialTheme.typography.titleMedium)
        Text(stringResource(R.string.bike_3d_hint), style = MaterialTheme.typography.bodySmall, textAlign = TextAlign.Center)
        if (arIsPossible()) {
            Button(onOpenAr) { Text(stringResource(R.string.bike_view_ar)) }
            ArNotice()
        }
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

internal fun logModelLoadFailure(model: String) {
    // Loader exceptions can contain the original URL too.
    Log.w("Tori3d", "Could not load ${model.substringBefore('?').substringBefore('#')}")
}
