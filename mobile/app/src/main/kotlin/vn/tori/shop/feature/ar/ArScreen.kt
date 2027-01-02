package vn.tori.shop.feature.ar

import android.content.pm.PackageManager
import android.util.Log
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.google.ar.core.exceptions.CameraNotAvailableException
import com.google.ar.core.exceptions.SessionUnsupportedException
import com.google.ar.core.exceptions.UnavailableApkTooOldException
import com.google.ar.core.exceptions.UnavailableArcoreNotInstalledException
import com.google.ar.core.exceptions.UnavailableDeviceNotCompatibleException
import com.google.ar.core.exceptions.UnavailableSdkTooOldException
import com.google.ar.core.exceptions.UnavailableUserDeclinedInstallationException
import com.google.ar.core.exceptions.UnsupportedConfigurationException
import io.github.sceneview.ar.ARCameraPermissionRecovery
import io.github.sceneview.ar.ARCameraPermissionState
import io.github.sceneview.ar.AutoPlacementModel
import io.github.sceneview.ar.AutoPlacementScene
import io.github.sceneview.ar.AutoPlacementState
import io.github.sceneview.ar.PlacementSize
import io.github.sceneview.rememberEngine
import io.github.sceneview.rememberModelLoader
import vn.tori.shop.R
import vn.tori.shop.data.api.Load
import vn.tori.shop.data.api.data
import vn.tori.shop.feature.bike.rememberBikeModel
import vn.tori.shop.ui.common.BackButton
import vn.tori.shop.ui.common.Centred

/** Puts the bike on the floor at its real size. */
@Composable
fun ArScreen(model: String, onBack: () -> Unit) {
    key(model) {
        ArScreen(onBack) { onProblem, onSessionFailed, onPermission, onAvailabilityIssue ->
            Placement(model, onProblem, onSessionFailed, onPermission, onAvailabilityIssue)
        }
    }
}

@Composable
internal fun ArScreen(
    onBack: () -> Unit,
    scene: @Composable (
        onProblem: (Int) -> Unit,
        onSessionFailed: (Exception) -> Unit,
        onPermission: (ARCameraPermissionState?) -> Unit,
        onAvailabilityIssue: (Boolean) -> Unit,
    ) -> Unit,
) {
    var attempt by remember { mutableIntStateOf(0) }
    Box(Modifier.fillMaxSize()) {
        key(attempt) {
            var reason by remember { mutableStateOf<Int?>(null) }
            var availabilityIssue by remember { mutableStateOf(false) }
            // The words of the button and what it does.
            var cameraRetry by remember { mutableStateOf<Pair<Int, () -> Unit>?>(null) }
            if (reason == null) scene(
                { reason = it },
                { reason = arFailureMessage(it) },
                { permission ->
                    cameraRetry = permission?.let {
                        when (it.recovery) {
                            ARCameraPermissionRecovery.Settings, ARCameraPermissionRecovery.SettingsWithRequest -> R.string.ar_open_settings to it.openSettings
                            ARCameraPermissionRecovery.Request, ARCameraPermissionRecovery.RequestWithSettings -> R.string.ar_allow_camera to it.request
                        }
                    }
                },
                { availabilityIssue = it },
            )
            val message = if (cameraRetry != null) R.string.ar_camera_permission else reason
            if (message != null) {
                Surface(Modifier.fillMaxSize()) {
                    Centred(Modifier.statusBarsPadding()) {
                        Text(
                            stringResource(message),
                            Modifier.widthIn(max = 420.dp).semantics { liveRegion = LiveRegionMode.Polite },
                            textAlign = TextAlign.Center,
                        )
                        val recoverable = message != R.string.ar_no_camera && message != R.string.sceneview_arcore_unsupported_body
                        val (words, retry) = cameraRetry ?: (R.string.retry to { attempt++; Unit })
                        // After a second failure the way back is the better advice.
                        val backFirst = !recoverable || (cameraRetry == null && attempt > 0)
                        val width = Modifier.widthIn(max = 420.dp).fillMaxWidth()
                        if (backFirst) Button(onBack, width) { Text(stringResource(R.string.ar_back_to_3d)) }
                        else Button(retry, width) { Text(stringResource(words)) }
                        if (!backFirst) OutlinedButton(onBack, width) { Text(stringResource(R.string.ar_back_to_3d)) }
                        else if (recoverable) OutlinedButton(retry, width) { Text(stringResource(words)) }
                    }
                }
            } else if (availabilityIssue) {
                Button(onBack, Modifier.align(Alignment.BottomCenter).navigationBarsPadding().padding(16.dp)) {
                    Text(stringResource(R.string.ar_back_to_3d))
                }
            }
        }
        // On a panel of its own: the camera picture behind it can have any colour.
        Surface(Modifier.statusBarsPadding().padding(8.dp), CircleShape, MaterialTheme.colorScheme.surface) { BackButton(onBack) }
    }
}

private fun arFailureMessage(error: Exception): Int = when (error) {
    is CameraNotAvailableException -> R.string.ar_camera_unavailable
    is UnavailableArcoreNotInstalledException, is UnavailableUserDeclinedInstallationException -> R.string.sceneview_arcore_not_installed_body
    is UnavailableApkTooOldException -> R.string.sceneview_arcore_needs_update_body
    is UnavailableSdkTooOldException -> R.string.ar_app_needs_update
    is UnavailableDeviceNotCompatibleException, is SessionUnsupportedException,
    is UnsupportedConfigurationException -> R.string.sceneview_arcore_unsupported_body
    else -> R.string.ar_session_failed
}

@Composable
private fun Placement(
    model: String,
    onProblem: (Int) -> Unit,
    onSessionFailed: (Exception) -> Unit,
    onPermission: (ARCameraPermissionState?) -> Unit,
    onAvailabilityIssue: (Boolean) -> Unit,
) {
    if (!LocalContext.current.packageManager.hasSystemFeature(PackageManager.FEATURE_CAMERA_ANY)) {
        LaunchedEffect(Unit) { onProblem(R.string.ar_no_camera) }
        return
    }
    val engine = rememberEngine()
    val loader = rememberModelLoader(engine)
    val load = rememberBikeModel(loader, model)
    if (load is Load.Failed) {
        LaunchedEffect(load) { onProblem(R.string.bike_3d_failed) }
        return
    }
    val bike = load.data
    // The file is modelled in metres, so pinching it to another size would only mislead.
    // No guessed distance either: a bike at a guessed distance looks the wrong size.
    val state = remember {
        AutoPlacementState().apply {
            allowsScaling = false
            estimatedFallbackMillis = null
        }
    }

    AutoPlacementScene(
        assetReady = bike != null,
        modifier = Modifier.fillMaxSize(),
        state = state,
        engine = engine,
        modelLoader = loader,
        onPlaced = { Log.i(TAG, "placed on plane=${it.planeOrNull?.type} at y=${it.pose.ty()}") },
        onSessionFailed = onSessionFailed,
        onCameraPermissionStateChanged = onPermission,
        onARCoreAvailability = { onAvailabilityIssue(true) },
        onSessionResumed = { onAvailabilityIssue(false) },
    ) { placed ->
        bike?.let { AutoPlacementModel(placed, state, it, size = PlacementSize.RealWorld) }
    }
}

private const val TAG = "ToriAr"
