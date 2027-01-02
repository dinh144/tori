package vn.tori.shop

import androidx.compose.runtime.LaunchedEffect
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import vn.tori.shop.feature.ar.ArRecoveryScreen
import vn.tori.shop.ui.theme.ToriTheme

@RunWith(RobolectricTestRunner::class)
@Config(qualifiers = PHONE)
class ArScreenTest {
    @get:Rule
    val rule = screenRule()

    @Test
    fun `a failed session explains what happened and retry starts another attempt`() {
        var attempts = 0
        rule.setContent {
            ToriTheme {
                ArRecoveryScreen({}) { onFailure, _ ->
                    LaunchedEffect(Unit) {
                        if (++attempts == 1) onFailure(R.string.ar_session_failed)
                    }
                }
            }
        }
        rule.onNodeWithText("Could not start or resume AR. Try again.").assertIsDisplayed()
        rule.onNodeWithText("Try again").performClick()
        rule.onNodeWithText("Could not start or resume AR. Try again.").assertDoesNotExist()
        assertEquals(2, attempts)
    }

    @Test
    @Config(qualifiers = "+vi-night")
    fun `camera permission loss offers recovery in Vietnamese`() {
        var requested = 0
        rule.setContent {
            ToriTheme {
                ArRecoveryScreen({}) { _, onPermission ->
                    LaunchedEffect(Unit) {
                        onPermission { requested++ }
                    }
                }
            }
        }
        rule.onNodeWithText("Cần quyền truy cập camera để xem AR.").assertIsDisplayed()
        rule.onNodeWithText("Thử lại").performClick()
        assertEquals(1, requested)
    }
}
