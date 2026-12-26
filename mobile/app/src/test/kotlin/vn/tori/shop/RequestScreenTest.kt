package vn.tori.shop

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextInput
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import vn.tori.shop.data.api.Aftercare
import vn.tori.shop.data.api.Load
import vn.tori.shop.feature.request.Ask
import vn.tori.shop.feature.request.Outcome
import vn.tori.shop.feature.request.RequestScreen
import vn.tori.shop.feature.request.RequestState
import vn.tori.shop.feature.request.smallPhoto
import vn.tori.shop.ui.theme.ToriTheme

@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(qualifiers = PHONE)
class RequestScreenTest {
    @get:Rule
    val rule = screenRule()

    @get:Rule
    val folder = TemporaryFolder()

    private val done = mutableListOf<String>()
    private val state = mutableStateOf(request)

    private fun show(first: RequestState) {
        state.value = first
        rule.setContent {
            ToriTheme {
                RequestScreen(
                    state.value,
                    onBack = { done += "back" },
                    onRetry = { done += "retry" },
                    onAsk = { done += it.name },
                    onUnit = { done += it },
                    onPickPhotos = { done += "photos" },
                    onDropPhotos = { done += "drop" },
                    onSend = { done += "send $it" },
                )
            }
        }
    }

    @Test
    fun `a faulty item is described, shown and sent`() {
        show(request)
        rule.onNodeWithText("Return: faulty").performClick()
        state.value = request.copy(ask = Ask.FAULTY)
        rule.onNodeWithText("Sample Bottle · Clear · item 1").performScrollTo().performClick()
        rule.onNodeWithText("Describe the fault").performScrollTo().performTextInput("Cracked")
        rule.onNodeWithText("Send request").performScrollTo().assertIsNotEnabled()
        rule.onNodeWithText("Choose photos of the fault").performScrollTo().performClick()
        state.value = state.value.copy(unitId = "u1", photos = listOf("content://photo/1", "content://photo/2"))
        rule.onNodeWithContentDescription("Photo 2 of 2").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Send request").performScrollTo().performClick()
        assertEquals(listOf("FAULTY", "u1", "photos", "send Cracked"), done)
    }

    @Test
    fun `photos belong to a faulty item only`() {
        show(request.copy(ask = Ask.WARRANTY, unitId = "u1"))
        rule.onNodeWithText("Choose photos of the fault").assertDoesNotExist()
        state.value = request.copy(ask = Ask.CHANGE_OF_MIND, unitId = "u1")
        rule.onNodeWithText("You can change your mind before Fri 1/1, 00:00.").performScrollTo().assertIsDisplayed()
        rule.onNodeWithText("Choose photos of the fault").assertDoesNotExist()
    }

    @Test
    fun `the words stay after a lost answer and go after a sent request`() {
        show(request.copy(ask = Ask.FAULTY, unitId = "u1"))
        rule.onNodeWithText("Describe the fault").performScrollTo().performTextInput("Cracked")
        state.value = state.value.copy(outcome = Outcome.UNSURE)
        rule.onNodeWithText("Send the same request again", substring = false).performScrollTo().performClick()
        assertEquals(listOf("send Cracked"), done)
        state.value = request.copy(outcome = Outcome.SENT)
        rule.onNodeWithText("Request received. You find its state on the order page.").assertIsDisplayed()
        state.value = request.copy(ask = Ask.FAULTY, unitId = "u1")
        rule.onNodeWithText("Cracked").assertDoesNotExist()
    }

    @Test
    fun `an order with nothing to ask for says so`() {
        show(RequestState(Load.Ready(order.copy(aftercare = Aftercare()))))
        rule.onNodeWithText("There is nothing in this order to return or repair right now.").assertIsDisplayed()
    }

    @Test
    @Config(qualifiers = "+vi")
    fun `twice as large Vietnamese text still reaches the button`() {
        RuntimeEnvironment.setFontScale(2f)
        show(request.copy(ask = Ask.FAULTY, unitId = "u1"))
        rule.onNodeWithText("Mô tả lỗi").performScrollTo().performTextInput("Nứt")
        rule.onNodeWithText("Gửi yêu cầu").performScrollTo().assertIsDisplayed().performClick()
        assertEquals(listOf("send Nứt"), done)
    }

    @Test
    fun `a camera's photo becomes a JPEG the shop takes`() {
        val file = folder.newFile("photo.png")
        val large = Bitmap.createBitmap(5000, 2500, Bitmap.Config.RGB_565)
        file.outputStream().use { large.compress(Bitmap.CompressFormat.PNG, 100, it) }
        val sent = runBlocking { smallPhoto(RuntimeEnvironment.getApplication(), file.toURI().toString()) }!!
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeByteArray(sent, 0, sent.size, bounds)
        assertEquals(Triple("image/jpeg", 2048, 1024), Triple(bounds.outMimeType, bounds.outWidth, bounds.outHeight))
    }

    @Test
    fun `a file that is no picture is not sent`() {
        val file = folder.newFile("note.jpg").apply { writeText("no picture") }
        assertNull(runBlocking { smallPhoto(RuntimeEnvironment.getApplication(), file.toURI().toString()) })
    }
}
