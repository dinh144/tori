package vn.tori.shop

import androidx.compose.runtime.LaunchedEffect
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import com.google.ar.core.exceptions.CameraNotAvailableException
import io.github.sceneview.ar.ARCameraPermissionRecovery
import io.github.sceneview.ar.ARCameraPermissionState
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import vn.tori.shop.feature.ar.ArScreen
import vn.tori.shop.ui.theme.ToriTheme

@RunWith(RobolectricTestRunner::class)
@Config(qualifiers = PHONE)
class ArScreenTest {
    @get:Rule
    val rule = screenRule()

    @Test
    fun `a failed session explains what happened and retry starts another attempt`() {
        var attempts = 0
        var backs = 0
        rule.setContent {
            ToriTheme {
                ArScreen({ backs++ }) { _, onSessionFailed, _ ->
                    LaunchedEffect(Unit) {
                        if (++attempts == 1) onSessionFailed(CameraNotAvailableException())
                    }
                }
            }
        }
        rule.onNodeWithText("The camera is unavailable", substring = true).assertIsDisplayed()
        rule.onNodeWithText("Try again").performClick()
        rule.onNodeWithText("The camera is unavailable", substring = true).assertDoesNotExist()
        assertEquals(2, attempts)
        rule.onNodeWithContentDescription("Back").performClick()
        assertEquals(1, backs)
    }

    @Test
    @Config(qualifiers = "+vi-night")
    fun `camera permission loss offers recovery in Vietnamese`() {
        var requested = 0
        var settings = 0
        var backs = 0
        rule.setContent {
            ToriTheme {
                ArScreen({ backs++ }) { _, _, onPermission ->
                    LaunchedEffect(Unit) {
                        onPermission(ARCameraPermissionState(ARCameraPermissionRecovery.Settings, { requested++ }, { settings++ }))
                    }
                }
            }
        }
        rule.onNodeWithText("Cần quyền truy cập camera để xem AR.").assertIsDisplayed()
        rule.onNodeWithText("Thử lại").performClick()
        assertEquals(0, requested)
        assertEquals(1, settings)
        rule.onNodeWithContentDescription("Quay lại").performClick()
        assertEquals(1, backs)
    }
}
