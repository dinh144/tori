package vn.tori.shop

import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import io.github.sceneview.ar.PlacementPhase
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import vn.tori.shop.feature.ar.ArSurfaceGuide
import vn.tori.shop.ui.theme.ToriTheme

@RunWith(RobolectricTestRunner::class)
@Config(qualifiers = PHONE)
class ArScreenTest {
    @get:Rule
    val rule = screenRule()

    @Test
    fun `surface guidance offers a retry after timeout and clears when the bike is placed`() {
        val phase = mutableStateOf(PlacementPhase.INITIALIZING)
        rule.setContent {
            ToriTheme { ArSurfaceGuide(phase.value, onRetry = { phase.value = PlacementPhase.SCANNING }) }
        }
        rule.onNodeWithText("Find a spot on the floor").assertDoesNotExist()

        phase.value = PlacementPhase.SCANNING
        rule.onNodeWithText("Find a spot on the floor").assertIsDisplayed()
        rule.onNodeWithText("Try again").assertDoesNotExist()

        phase.value = PlacementPhase.NO_SURFACE
        rule.onNodeWithText("No floor found yet").assertIsDisplayed()
        rule.onNodeWithText("Try again").performClick()
        rule.onNodeWithText("Find a spot on the floor").assertIsDisplayed()

        phase.value = PlacementPhase.PLACED
        rule.onNodeWithText("Find a spot on the floor").assertDoesNotExist()
        rule.onNodeWithText("Try again").assertDoesNotExist()
    }

    @Test
    @Config(qualifiers = "+vi")
    fun `surface retry guidance is available in Vietnamese`() {
        rule.setContent { ToriTheme { ArSurfaceGuide(PlacementPhase.NO_SURFACE, onRetry = {}) } }
        rule.onNodeWithText("Chưa tìm thấy sàn").assertIsDisplayed()
        rule.onNodeWithText("Thử lại").assertIsDisplayed()
    }
}
