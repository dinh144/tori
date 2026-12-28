package vn.tori.shop.feature.ar

import android.os.SystemClock
import android.util.Log
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import io.github.sceneview.ModelLoadState
import io.github.sceneview.ar.AutoPlacementModel
import io.github.sceneview.ar.AutoPlacementScene
import io.github.sceneview.ar.AutoPlacementState
import io.github.sceneview.ar.PlacementPhase
import io.github.sceneview.ar.PlacementSize
import io.github.sceneview.rememberEngine
import io.github.sceneview.rememberModelLoadState
import io.github.sceneview.rememberModelLoader
import vn.tori.shop.R
import vn.tori.shop.data.api.LoadError
import vn.tori.shop.ui.common.BackButton
import vn.tori.shop.ui.common.ErrorWithRetry

/** Puts the bike on the floor at its real size. Permission and "ARCore missing" cards come from SceneView. */
@Composable
fun ArScreen(model: String, onBack: () -> Unit) {
    var attempt by remember { mutableIntStateOf(0) }
    Box(Modifier.fillMaxSize()) {
        key(attempt) { Placement(model, onRetry = { attempt++ }) }
        // On a panel of its own: the camera picture behind it can have any colour.
        Surface(Modifier.statusBarsPadding().padding(8.dp), CircleShape, MaterialTheme.colorScheme.surface) { BackButton(onBack) }
    }
}

@Composable
private fun Placement(model: String, onRetry: () -> Unit) {
    val engine = rememberEngine()
    val loader = rememberModelLoader(engine)
    val load = rememberModelLoadState(loader, model)
    if (load is ModelLoadState.Failed) {
        Surface(Modifier.fillMaxSize()) { ErrorWithRetry(LoadError.OFFLINE, onRetry) }
        return
    }
    val bike = (load as? ModelLoadState.Ready)?.instance
    // The file is modelled in metres, so pinching it to another size would only mislead.
    // No guessed distance either: a bike at a guessed distance looks the wrong size.
    val state = remember {
        AutoPlacementState().apply {
            allowsScaling = false
            estimatedFallbackMillis = null
        }
    }

    val phase = state.phase
    val searching = phase == PlacementPhase.SCANNING || phase == PlacementPhase.NO_SURFACE
    var cameraPermissionGranted by remember { mutableStateOf(false) }
    var arSessionAvailable by remember { mutableStateOf(false) }
    Box(Modifier.fillMaxSize()) {
        AutoPlacementScene(
            assetReady = bike != null,
            modifier = Modifier.fillMaxSize(),
            state = state,
            engine = engine,
            modelLoader = loader,
            coaching = !searching,
            onPlaced = { Log.i(TAG, "placed on plane=${it.planeOrNull?.type} at y=${it.pose.ty()}") },
            onSessionResumed = {
                cameraPermissionGranted = true
                arSessionAvailable = true
            },
            onSessionPaused = { arSessionAvailable = false },
            onCameraPermissionStateChanged = { cameraPermissionGranted = it == null },
            onARCoreAvailability = { arSessionAvailable = it == null },
            onSessionFailed = { Log.w(TAG, "AR session failed", it) },
        ) { placed ->
            bike?.let { AutoPlacementModel(placed, state, it, size = PlacementSize.RealWorld) }
        }
        ArSurfaceGuide(
            phase,
            cameraPermissionGranted = cameraPermissionGranted,
            arSessionAvailable = arSessionAvailable,
            onRetry = { state.keepScanning(SystemClock.uptimeMillis()) },
            modifier = Modifier.align(Alignment.BottomCenter).navigationBarsPadding().padding(16.dp),
        )
    }
}

@Composable
internal fun ArSurfaceGuide(
    phase: PlacementPhase,
    cameraPermissionGranted: Boolean,
    arSessionAvailable: Boolean,
    onRetry: () -> Unit,
    modifier: Modifier = Modifier,
) {
    if (!cameraPermissionGranted || !arSessionAvailable) return
    if (phase != PlacementPhase.SCANNING && phase != PlacementPhase.NO_SURFACE) return
    val timedOut = phase == PlacementPhase.NO_SURFACE
    Surface(
        modifier.fillMaxWidth(),
        shape = MaterialTheme.shapes.large,
        color = MaterialTheme.colorScheme.surface,
    ) {
        Column(
            Modifier.heightIn(max = (LocalConfiguration.current.screenHeightDp / 2).dp)
                .verticalScroll(rememberScrollState()).padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Text(
                stringResource(if (timedOut) R.string.ar_floor_not_found else R.string.ar_find_floor),
                Modifier.semantics { heading(); liveRegion = LiveRegionMode.Polite },
                style = MaterialTheme.typography.titleMedium,
            )
            Text(
                stringResource(if (timedOut) R.string.ar_floor_retry_hint else R.string.ar_floor_hint),
                style = MaterialTheme.typography.bodyMedium,
            )
            if (timedOut) Button(onRetry) { Text(stringResource(R.string.retry)) }
        }
    }
}

private const val TAG = "ToriAr"
