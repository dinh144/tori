package vn.tori.shop.feature.request

import android.content.Context
import android.graphics.Bitmap
import coil3.SingletonImageLoader
import coil3.request.CachePolicy
import coil3.request.ImageRequest
import coil3.request.SuccessResult
import coil3.request.allowHardware
import coil3.toBitmap
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.ByteArrayOutputStream

/** The shop takes 4096 px and 8 MiB; this shows every scratch and is quick to send. */
private const val LONGEST_SIDE = 2048

/**
 * A photo from the phone as an upright JPEG the shop can read. A camera's own file is often too large or a HEIC,
 * and says where it was taken; the new one does not.
 */
suspend fun smallPhoto(context: Context, photo: String): ByteArray? = withContext(Dispatchers.IO) {
    val asked = ImageRequest.Builder(context).data(photo).size(LONGEST_SIDE).allowHardware(false).memoryCachePolicy(CachePolicy.DISABLED).build()
    val bitmap = (SingletonImageLoader.get(context).execute(asked) as? SuccessResult)?.image?.toBitmap() ?: return@withContext null
    ByteArrayOutputStream().also { bitmap.compress(Bitmap.CompressFormat.JPEG, 85, it) }.toByteArray()
}
