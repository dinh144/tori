# Tori for Android

Kotlin and Jetpack Compose. Needs the Android SDK (platform 37.2) and JDK 17 or newer; Gradle fetches JDK 21 for compiling.
Gradle looks for the SDK in `ANDROID_HOME`, or in the line `sdk.dir=<path of the SDK>` of `mobile/local.properties`, which
Android Studio writes when it opens this folder. Run the commands in this folder; the first run downloads a lot.

    ./gradlew testDebugUnitTest lintDebug assembleDebug

The APK is `app/build/outputs/apk/debug/app-debug.apk`.

A debug build talks to `http://localhost:5173`. Start the backend and `pnpm dev` on the computer, connect the phone or
emulator, and run `adb reverse tcp:5173 tcp:5173`. For another address add `-Ptori.origin=https://...`; a release build needs it.

`./gradlew assembleBeta` makes the APK for testers' phones. It talks to the live shop, `https://18-142-200-120.sslip.io`.

The cart, the sign-in by email and the customer's orders use the same API and session cookies as the website. The cookies live
in Android's web engine (`WebCookies`), so the checkout page that the app opens (`WebScreen`) shows the same cart and account.
Cards are typed only there. Google and Facebook refuse to sign anyone in inside an app, so those two stay on the website.

Test rides, workshop bookings, the AI assistant, returns with photos, warranty requests and the simulated delivery are the app's own pages; moving or cancelling a
visit, staff support, an exchange and a cancellation open the shop's page. `Visits` keeps the ids and times of booked visits on the phone,
because the shop has no list of a visitor's test rides, and sets the phone's own alarm for a reminder. No push service is used.

After an API change run `uv run --locked python -m tests.test_mobile_contract` in `backend/`, then the tests here.

## AR on an emulator

AR needs a real ARCore phone or exactly this set-up (checked on 22 December 2026):

- an **API 33** Google APIs x86_64 image: on API 36 the camera has ID 10, and ARCore 1.58 only opens camera 0;
- **emulator 36.5.1** (build 14763179): 37.1.11 and 37.3.10 send camera frames with wrong timestamps, so ARCore never starts tracking;
- `hw.camera.back=virtualscene`, `-gpu host`, 4 GB of memory, and the "Google Play Services for AR" emulator APK.

Move the camera slowly once; a replayed movement jumps and restarts tracking.
