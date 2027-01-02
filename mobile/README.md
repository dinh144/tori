# Tori for Android

Kotlin and Jetpack Compose. Needs the Android SDK (platform 37.2) and JDK 17 or newer; Gradle fetches JDK 21 for compiling.
Gradle looks for the SDK in `ANDROID_HOME`, or in the line `sdk.dir=<path of the SDK>` of `mobile/local.properties`, which
Android Studio writes when it opens this folder. Run the commands in this folder; the first run downloads a lot.

    ./gradlew testDebugUnitTest lintDebug assembleDebug

The APK is `app/build/outputs/apk/debug/app-debug.apk`.

A debug build talks to `http://localhost:5173` until a local certificate is generated. Use HTTPS for sign-in, cart and checkout:
start the backend with `APP_ORIGIN=https://localhost:5173` and the frontend with `pnpm dev --host 127.0.0.1 --port 5174 --strictPort`, then run these
commands from `mobile/` in separate terminals as needed:

```sh
node scripts/debug-https.mjs 5174
adb reverse tcp:5173 tcp:5173
./gradlew assembleDebug
```

The proxy generates a local certificate under `.debug-https/`. The debug build uses `https://localhost:5173` and trusts that
certificate for localhost. Rebuild the APK if you replace the certificate. For another address add `-Ptori.origin=https://...`.
A release build needs its own address.

Bản debug dùng `http://localhost:5173` cho đến khi tạo chứng chỉ cục bộ. Để kiểm thử đăng nhập, giỏ hàng và thanh toán,
hãy chạy backend với `APP_ORIGIN=https://localhost:5173`, chạy frontend với `pnpm dev --host 127.0.0.1 --port 5174 --strictPort`, rồi chạy các lệnh trên
trong thư mục `mobile/`. Bản debug tin cậy chứng chỉ trong `.debug-https/` cho `localhost`. Nếu thay chứng chỉ, hãy tạo lại APK.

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

## Maestro smoke flows / Kiểm thử nhanh với Maestro

Use a disposable local database and the debug APK with HTTPS configured as above. Seed an in-stock bike with a free
test-ride slot today, plus a verified local customer with a password. Use a bike name that is identical in both
languages and unique in the catalogue. For the bike flow, give it a frame specification and at least one additional
specification beyond the main parts. Enable delivery to Hanoi City for the stocked store and configure a weight
band for the bike. Run on a dedicated test device because the flows clear the app's data.
The checkout flow stops inside the web checkout before placing an order. Reset the booking fixture between runs.

Dùng cơ sở dữ liệu cục bộ dành riêng cho kiểm thử và APK debug với HTTPS như trên. Chuẩn bị một xe còn hàng có
lịch thử xe trống hôm nay và một tài khoản khách hàng cục bộ đã xác minh, có mật khẩu. Chọn tên xe duy nhất trong
danh mục và giống nhau trong cả hai ngôn ngữ. Với luồng xem xe, nhập thông số khung và ít nhất một thông số ngoài
các bộ phận chính. Bật giao hàng đến Thành phố Hà Nội từ cửa hàng còn xe và cấu hình mức phí theo khối lượng của xe.
Chạy trên thiết bị kiểm thử riêng vì các luồng sẽ xóa dữ liệu ứng dụng.
Luồng thanh toán dừng ở trang thanh toán web trước khi đặt hàng. Đặt lại dữ liệu lịch hẹn giữa các lần chạy.

```sh
adb reverse tcp:5173 tcp:5173
adb install -r app/build/outputs/apk/debug/app-debug.apk
maestro test -e BIKE_NAME="$BIKE_NAME" -e CUSTOMER_EMAIL="$CUSTOMER_EMAIL" \
  -e CUSTOMER_PASSWORD="$CUSTOMER_PASSWORD" maestro
```
