# 4. Vai trò và quyền

## 4.1 Các vai trò

| Vai trò | Nhận diện bằng | Phạm vi |
| --- | --- | --- |
| Khách vãng lai | Cookie `__Host-tori-guest` (`backend/tori/checkout.py:87`), hoặc quyền mở một đơn gửi qua thư, sống 2 giờ (`backend/tori/order_access.py:35`, `backend/tori/order_access.py:36`) | Giỏ, đơn và lịch của phiên đó |
| Khách (`customer`) | Cookie phiên `__Host-tori`, sống 7 ngày (`backend/tori/auth.py:61`, `backend/tori/auth.py:63`) | Dữ liệu của mình |
| Nhân viên (`staff`) | Như trên, luôn gắn một cửa hàng (`backend/tori/models.py:68`) | Đơn, kho, lịch của cửa hàng mình |
| Quản trị (`admin`) | Như trên, không gắn cửa hàng | Mọi cửa hàng và cấu hình |

Mã phiên chỉ lưu dưới dạng băm SHA-256 (`backend/tori/auth.py:231`). Phiên chỉ có hiệu lực khi vai trò ghi trong phiên còn trùng vai trò của tài khoản (`backend/tori/auth.py:371`).

## 4.2 Quyền được kiểm ở đâu

Không phải mọi tuyến đều khai báo quyền bằng `Depends`. Có hai cách, và bảng 4.4 lấy cả hai:

1. **Dependency của FastAPI.** `backend/tori/admin.py:39` cho nhân viên và quản trị, `backend/tori/admin.py:48` cho quản trị, `backend/tori/auth.py:357` cho mọi tài khoản, `backend/tori/support.py:100` cho trò chuyện. Nhật ký bài viết đặt dependency cho cả router (`backend/tori/journal.py:29`).
2. **Hàm gọi ở đầu thân tuyến, trong cùng giao dịch.** `backend/tori/fulfilment.py:475`, `backend/tori/fulfilment.py:425`, `backend/tori/order_access.py:61`, `backend/tori/checkout.py:493`. Các hàm này thường khóa luôn dòng tài khoản, nên quyền không đổi giữa chừng. Vài tuyến chỉ đọc thì không khóa, để khỏi phải chờ (`backend/tori/fulfilment.py:476`).

Phạm vi cửa hàng kiểm sau đó bằng `backend/tori/fulfilment.py:486` hoặc lọc trong truy vấn (`backend/tori/staff_desk.py:267`). Khi sai cửa hàng, API trả 404 chứ không trả 403, nên người ngoài không biết đơn có tồn tại hay không.

Lớp chặn khác:

- `require_origin` có trên mọi tuyến ghi, trừ hai webhook `POST /api/webhooks/stripe` và `POST /api/webhooks/sepay` (dùng chữ ký) và `POST /api/fit/check` (chỉ đọc) (`backend/tori/auth.py:131`, `backend/tori/payments.py:108`, `backend/tori/sepay.py:205`, `backend/tori/hardware_fit.py:324`).
- Việc không đảo được cần vừa nhập mật khẩu trong 15 phút. Đăng nhập Google hay Facebook không tính (`backend/tori/account_security.py:33`, `backend/tori/account_security.py:79`).
- Giao diện cũng ẩn trang quản trị theo vai trò, nhưng chỉ để tiện dùng (`frontend/src/admin.tsx:355`). Quyền thật do API quyết định.

## 4.3 Tóm tắt

| Việc | Nhân viên | Quản trị |
| --- | --- | --- |
| Xem và xử lý đơn, gửi hàng, giao, chuyển kho | Cửa hàng mình | Mọi cửa hàng |
| Nhập và điều chỉnh kho | Cửa hàng mình | Mọi cửa hàng |
| Bán tại quầy, mở và đóng ca, thu tiền mặt | Cửa hàng mình | Mọi cửa hàng |
| Chạy chuyến giao mô phỏng | Cửa hàng mình | Mọi cửa hàng |
| Nhận hàng trả, giao món đổi | Cửa hàng mình | Có |
| Duyệt, từ chối, quyết toán hàng trả | Không | Có |
| Ghi đã trả lại tiền mặt, xử lý khoản hoàn bị giữ | Không | Có |
| Duyệt báo giá thu xe cũ từ 20.000.000 ₫ | Không, chỉ đề nghị | Có |
| Báo giá sửa xe, thu xe cũ, bảo hành, số khung | Cửa hàng mình | Có |
| Trả lời trò chuyện | Mọi cuộc chờ, khi đã nhận | Như nhân viên |
| Sửa sản phẩm, ảnh, loại, bài viết, nhập CSV | Không | Có |
| Giờ xưởng, khung nhận hàng, khu vực và phí giao | Chỉ xem | Có |
| Ẩn hoặc hiện đánh giá, mở bình chọn | Không | Có |
| Giảm giá, gợi ý giá, điểm, doanh thu, dự báo, tài khoản, nhật ký, trợ lý | Không | Có |

Trong 120 tuyến `/api/admin/*`, nhân viên dùng được 56, quản trị dùng được cả 120.

## 4.4 Bảng đầy đủ

255 tuyến, lấy từ danh sách tuyến của ứng dụng đang chạy và đối chiếu với OpenAPI. "–" là bị từ chối. "Không có" ở cột kiểm quyền nghĩa là tuyến mở cho mọi người, có thể vẫn có giới hạn số lần hoặc cần mã trong thư.

Đã gọi thật mọi tuyến `GET` trừ luồng sự kiện tồn kho, 122 tuyến, với bốn vai trò trên dữ liệu mẫu ở máy cá nhân, ngày 26/12/2026. Mã trả về khớp bảng ở mức vai trò, với các lưu ý:

- Tuyến có mã đơn, mã lịch hay mã yêu cầu được gọi bằng mã không tồn tại. Phép thử vì vậy chỉ chứng minh vai trò sai bị chặn, không chứng minh người khác không xem được đơn của mình.
- Khách vãng lai chưa có cookie phiên thì nhận 401 ở các tuyến "đơn của mình"; có phiên hoặc có quyền mở đơn qua thư mới dùng được.
- Hai tuyến `/api/bookings/{booking_id}` và `.../quote` trả 404 cho mọi vai trò khi mã không tồn tại, nên không phân biệt được.
- `/api/orders/{order_id}/session` trả 503 vì máy thử không có khóa Stripe, `/api/launch/photos/{photo_id}` trả 503 vì không có thư mục ảnh.

Các tuyến ghi được đọc từ mã, và thử thêm bằng kiểm thử fuzz (xem [phần 5](05-kiem-thu-va-phat-hanh.md)).

### Tài khoản và đăng nhập

| Tuyến | Vãng lai | Khách | Nhân viên | Quản trị | Khai báo | Chỗ kiểm quyền | Điều kiện thêm |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `POST /api/auth/email/forgot` | có | có | có | có | `backend/tori/account.py:173` | không có |  |
| `POST /api/auth/email/reset` | có | có | có | có | `backend/tori/account.py:206` | không có |  |
| `POST /api/auth/email/signup` | có | có | có | có | `backend/tori/account.py:138` | không có |  |
| `POST /api/auth/email/verify` | có | có | có | có | `backend/tori/account.py:152` | không có |  |
| `POST /api/auth/login` | có | có | có | có | `backend/tori/auth.py:322` | `backend/tori/auth.py:324` | Giới hạn số lần thử |
| `GET /api/auth/providers` | có | có | có | có | `backend/tori/auth.py:486` | không có | Chỉ nêu nhà cung cấp đã có khóa |
| `POST /api/auth/social/confirm` | có | có | có | có | `backend/tori/account.py:110` | không có |  |
| `GET /api/auth/{provider}/callback` | có | có | có | có | `backend/tori/auth.py:519` | không có |  |
| `GET /api/auth/{provider}/start` | có | có | có | có | `backend/tori/auth.py:492` | không có |  |
| `POST /api/logout` | có | có | có | có | `backend/tori/auth.py:387` | không có |  |
| `GET /api/me` | – | có | có | có | `backend/tori/auth.py:382` | `backend/tori/auth.py:357` |  |
| `GET /api/me/deletion` | – | có | – | – | `backend/tori/account_deletion.py:110` | `backend/tori/account_deletion.py:113` |  |
| `POST /api/me/deletion` | – | có | – | – | `backend/tori/account_deletion.py:117` | `backend/tori/account_deletion.py:121` | Cần vừa nhập mật khẩu trong 15 phút |
| `DELETE /api/me/deletion` | – | có | – | – | `backend/tori/account_deletion.py:146` | `backend/tori/account_deletion.py:149` |  |
| `POST /api/me/export` | – | có | – | – | `backend/tori/account_export.py:560` | `backend/tori/account_export.py:563` | Cần vừa nhập mật khẩu trong 15 phút |
| `GET /api/me/orders` | – | có | – | – | `backend/tori/order_access.py:244` | `backend/tori/order_access.py:248` |  |
| `GET /api/me/password` | – | có | có | có | `backend/tori/account_security.py:95` | `backend/tori/auth.py:357` |  |
| `POST /api/me/password` | – | có | có | có | `backend/tori/account_security.py:100` | `backend/tori/auth.py:357` |  |
| `POST /api/me/password/link` | – | có | có | có | `backend/tori/account_security.py:122` | `backend/tori/auth.py:357` |  |
| `GET /api/me/rewards` | – | có | có | có | `backend/tori/rewards.py:285` | `backend/tori/auth.py:357` |  |
| `GET /api/me/sessions` | – | có | có | có | `backend/tori/account_security.py:135` | `backend/tori/account_security.py:138` |  |
| `DELETE /api/me/sessions` | – | có | có | có | `backend/tori/account_security.py:159` | `backend/tori/account_security.py:162` |  |
| `DELETE /api/me/sessions/{session_id}` | – | có | có | có | `backend/tori/account_security.py:167` | `backend/tori/account_security.py:170` |  |
| `POST /api/order-access` | có | có | có | có | `backend/tori/order_access.py:100` | không có |  |
| `DELETE /api/order-access` | có | có | có | có | `backend/tori/order_access.py:184` | không có |  |
| `POST /api/order-access/redeem` | có | có | có | có | `backend/tori/order_access.py:136` | không có |  |
| `POST /api/order-claims` | – | có | – | – | `backend/tori/order_access.py:213` | `backend/tori/order_access.py:217` |  |
| `POST /api/order-claims/request` | – | có | – | – | `backend/tori/order_access.py:193` | `backend/tori/order_access.py:202` |  |

### Danh mục, tồn kho, độ vừa (công khai)

| Tuyến | Vãng lai | Khách | Nhân viên | Quản trị | Khai báo | Chỗ kiểm quyền | Điều kiện thêm |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `GET /api/bench/{slug}` | có | có | có | có | `backend/tori/bench.py:28` | không có |  |
| `GET /api/bikes` | có | có | có | có | `backend/tori/catalogue.py:396` | không có |  |
| `GET /api/bikes/{slug}` | có | có | có | có | `backend/tori/catalogue.py:517` | không có |  |
| `GET /api/catalogue/brands` | có | có | có | có | `backend/tori/catalogue.py:148` | không có |  |
| `GET /api/catalogue/categories` | có | có | có | có | `backend/tori/catalogue.py:162` | không có |  |
| `GET /api/catalogue/photos/{photo_id}` | có | có | có | có | `backend/tori/product_photos.py:391` | `backend/tori/product_photos.py:359` | Ảnh đã gỡ: chỉ người có đơn chứa ảnh, nhân viên hoặc quản trị |
| `GET /api/catalogue/photos/{photo_id}/{width}.webp` | có | có | có | có | `backend/tori/product_photos.py:396` | `backend/tori/product_photos.py:359` | Ảnh đã gỡ: như trên |
| `GET /api/delivery-estimate` | có | có | có | có | `backend/tori/fulfilment.py:943` | không có |  |
| `GET /api/fit` | có | có | có | có | `backend/tori/fit.py:84` | không có |  |
| `POST /api/fit/check` | có | có | có | có | `backend/tori/hardware_fit.py:324` | không có |  |
| `GET /api/health` | có | có | có | có | `backend/tori/main.py:233` | không có |  |
| `GET /api/journal` | có | có | có | có | `backend/tori/journal.py:327` | không có |  |
| `GET /api/journal/{slug}` | có | có | có | có | `backend/tori/journal.py:359` | không có |  |
| `GET /api/launch/items` | có | có | có | có | `backend/tori/launch.py:125` | không có | Món còn nháp không hiện |
| `PUT /api/launch/items/{item_id}/vote` | – | có | – | – | `backend/tori/launch.py:156` | `backend/tori/launch.py:143` | Cần email đã xác minh |
| `DELETE /api/launch/items/{item_id}/vote` | – | có | – | – | `backend/tori/launch.py:168` | `backend/tori/launch.py:143` | Cần email đã xác minh |
| `GET /api/launch/photos/{photo_id}` | có | có | có | có | `backend/tori/launch.py:180` | `backend/tori/launch.py:186` | Ảnh món còn nháp: chỉ quản trị |
| `GET /api/me/launch-votes` | có | có | có | có | `backend/tori/launch.py:130` | `backend/tori/launch.py:132` | Người không phải khách nhận `null` |
| `GET /api/pickup-slots` | có | có | có | có | `backend/tori/fulfilment.py:1098` | không có |  |
| `GET /api/products` | có | có | có | có | `backend/tori/catalogue.py:256` | không có |  |
| `GET /api/products/{slug}` | có | có | có | có | `backend/tori/catalogue.py:512` | không có |  |
| `GET /api/products/{slug}/parts` | có | có | có | có | `backend/tori/handover.py:754` | không có |  |
| `GET /api/products/{slug}/reviews` | có | có | có | có | `backend/tori/reviews.py:155` | không có |  |
| `POST /api/products/{slug}/reviews` | – | có | – | – | `backend/tori/reviews.py:198` | `backend/tori/reviews.py:205` |  |
| `POST /api/products/{slug}/view` | có | có | có | có | `backend/tori/popularity.py:71` | không có | Đếm lượt xem, không cookie, một lần mỗi địa chỉ mạng, sản phẩm và ngày |
| `GET /api/products/{slug}/warranty` | có | có | có | có | `backend/tori/warranty.py:163` | không có |  |
| `GET /api/share/{section}/{slug}` | có | có | có | có | `backend/tori/catalogue.py:522` | không có | Thẻ xem trước khi chia sẻ liên kết |
| `GET /api/stock` | có | có | có | có | `backend/tori/public_stock.py:277` | không có |  |
| `GET /api/stock/events` | có | có | có | có | `backend/tori/public_stock.py:331` | không có |  |
| `GET /api/stock/search` | có | có | có | có | `backend/tori/public_stock.py:139` | không có |  |
| `GET /api/stock/stores` | có | có | có | có | `backend/tori/public_stock.py:104` | không có |  |
| `GET /api/stores` | có | có | có | có | `backend/tori/fulfilment.py:1090` | không có |  |
| `GET /api/test-rides/bikes` | có | có | có | có | `backend/tori/after_sale.py:113` | không có |  |
| `GET /api/zones` | có | có | có | có | `backend/tori/fulfilment.py:925` | không có |  |
| `GET /api/zones/{locality}/weight-bands` | có | có | có | có | `backend/tori/fulfilment.py:1200` | không có |  |

### Giỏ hàng, báo giá, cấu hình xe

| Tuyến | Vãng lai | Khách | Nhân viên | Quản trị | Khai báo | Chỗ kiểm quyền | Điều kiện thêm |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `GET /api/cart` | giỏ của mình | giỏ của mình | – | – | `backend/tori/checkout.py:735` | `backend/tori/checkout.py:739` |  |
| `GET /api/cart/addons` | giỏ của mình | giỏ của mình | – | – | `backend/tori/suggestions.py:409` | `backend/tori/suggestions.py:416` |  |
| `PUT /api/cart/lines/{sku}` | giỏ của mình | giỏ của mình | – | – | `backend/tori/checkout.py:811` | `backend/tori/checkout.py:611` |  |
| `DELETE /api/cart/lines/{sku}` | giỏ của mình | giỏ của mình | – | – | `backend/tori/checkout.py:818` | `backend/tori/checkout.py:611` |  |
| `POST /api/cart/services` | giỏ của mình | giỏ của mình | – | – | `backend/tori/checkout.py:896` | `backend/tori/checkout.py:611` |  |
| `PUT /api/cart/services/{service_id}` | giỏ của mình | giỏ của mình | – | – | `backend/tori/checkout.py:903` | `backend/tori/checkout.py:611` |  |
| `DELETE /api/cart/services/{service_id}` | giỏ của mình | giỏ của mình | – | – | `backend/tori/checkout.py:914` | `backend/tori/checkout.py:611` |  |
| `GET /api/checkout/payment-methods` | có | có | có | có | `backend/tori/checkout.py:119` | không có |  |
| `POST /api/quotes` | có | có | – | – | `backend/tori/checkout.py:1055` | `backend/tori/checkout.py:937` | Tiền mặt cần tài khoản khách đã xác minh email |
| `POST /api/quotes/preview` | có | có | – | – | `backend/tori/checkout.py:1017` | `backend/tori/checkout.py:937` | Tiền mặt cần tài khoản khách đã xác minh email |
| `POST /api/setups` | – | có | có | có | `backend/tori/setups.py:197` | `backend/tori/setups.py:207` |  |
| `GET /api/setups/{setup_id}` | – | có | có | có | `backend/tori/setups.py:280` | `backend/tori/auth.py:357` |  |

### Đơn của khách và sau bán hàng

| Tuyến | Vãng lai | Khách | Nhân viên | Quản trị | Khai báo | Chỗ kiểm quyền | Điều kiện thêm |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `GET /api/me/bikes` | – | có | – | – | `backend/tori/handover.py:571` | `backend/tori/handover.py:575` |  |
| `GET /api/me/bikes/next-service` | – | có | – | – | `backend/tori/maintenance.py:174` | `backend/tori/maintenance.py:180` |  |
| `POST /api/me/bikes/{target}/items` | – | có | – | – | `backend/tori/handover.py:796` | `backend/tori/handover.py:801` |  |
| `GET /api/me/bikes/{target}/parts` | – | có | – | – | `backend/tori/handover.py:771` | `backend/tori/handover.py:775` |  |
| `GET /api/me/home` | có | có | có | có | `backend/tori/suggestions.py:464` | `backend/tori/suggestions.py:472` | Người không phải khách, hoặc khách chưa bật gợi ý, nhận kết quả rỗng |
| `PUT /api/me/home` | – | có | có | có | `backend/tori/suggestions.py:517` | `backend/tori/suggestions.py:520` |  |
| `GET /api/me/offers` | – | có | có | có | `backend/tori/point_offers.py:350` | `backend/tori/auth.py:357` | Ưu đãi chỉ dành cho khách |
| `PUT /api/me/offers` | – | có | có | có | `backend/tori/point_offers.py:357` | `backend/tori/auth.py:357` |  |
| `GET /api/me/products/{slug}/review-lines` | có | có | có | có | `backend/tori/reviews.py:137` | `backend/tori/reviews.py:139` | Người chưa đăng nhập nhận `null`, nhân viên nhận danh sách rỗng |
| `GET /api/me/products/{slug}/reviews` | có | có | có | có | `backend/tori/reviews.py:230` | `backend/tori/reviews.py:232` | Chỉ trả đánh giá của chính người gọi, người khác nhận danh sách rỗng |
| `PATCH /api/me/reviews/{review_id}` | – | của mình | – | – | `backend/tori/reviews.py:257` | `backend/tori/reviews.py:262` | Đánh giá đang bị ẩn thì không sửa được |
| `DELETE /api/me/reviews/{review_id}` | – | của mình | – | – | `backend/tori/reviews.py:273` | `backend/tori/reviews.py:280` |  |
| `GET /api/me/trade-ins` | – | có | – | – | `backend/tori/after_sale.py:524` | `backend/tori/after_sale.py:530` |  |
| `POST /api/orders` | có | có | – | – | `backend/tori/orders.py:821` | `backend/tori/orders.py:838` | Tiền mặt cần tài khoản khách đã xác minh email |
| `GET /api/orders/{order_id}` | đơn của mình | đơn của mình | – | – | `backend/tori/fulfilment.py:767` | `backend/tori/fulfilment.py:775` |  |
| `POST /api/orders/{order_id}/appointments` | đơn của mình | đơn của mình | – | – | `backend/tori/fulfilment.py:881` | `backend/tori/fulfilment.py:892` |  |
| `POST /api/orders/{order_id}/cancel` | đơn của mình | đơn của mình | – | – | `backend/tori/aftercare.py:416` | `backend/tori/aftercare.py:426` |  |
| `GET /api/orders/{order_id}/first-service` | đơn của mình | đơn của mình | – | – | `backend/tori/after_sale.py:296` | `backend/tori/after_sale.py:302` |  |
| `POST /api/orders/{order_id}/first-service` | đơn của mình | đơn của mình | – | – | `backend/tori/after_sale.py:321` | `backend/tori/after_sale.py:302` |  |
| `GET /api/orders/{order_id}/handover` | – | có | – | – | `backend/tori/handover.py:561` | `backend/tori/handover.py:564` |  |
| `POST /api/orders/{order_id}/return-photos` | đơn của mình | đơn của mình | – | – | `backend/tori/return_photos.py:98` | `backend/tori/return_photos.py:41` |  |
| `GET /api/orders/{order_id}/return-photos/{photo_id}` | đơn của mình | đơn của mình | – | – | `backend/tori/return_photos.py:117` | `backend/tori/return_photos.py:124` | Đơn khách vãng lai cùng email: cần vừa nhập mật khẩu trong 15 phút |
| `POST /api/orders/{order_id}/returns` | đơn của mình | đơn của mình | – | – | `backend/tori/aftercare.py:681` | `backend/tori/aftercare.py:692` |  |
| `POST /api/orders/{order_id}/returns/{claim_id}/withdraw` | đơn của mình | đơn của mình | – | – | `backend/tori/aftercare.py:721` | `backend/tori/aftercare.py:732` |  |
| `GET /api/orders/{order_id}/session` | đơn của mình | đơn của mình | – | – | `backend/tori/payments.py:624` | `backend/tori/payments.py:630` |  |
| `POST /api/orders/{order_id}/shipments/{shipment_id}/cancel` | đơn của mình | đơn của mình | – | – | `backend/tori/aftercare.py:448` | `backend/tori/aftercare.py:426` |  |
| `GET /api/orders/{order_id}/trips` | đơn của mình | đơn của mình | – | – | `backend/tori/delivery_trips.py:331` | `backend/tori/delivery_trips.py:337` |  |
| `GET /api/orders/{order_id}/trips/{trip_id}/road` | đơn của mình | đơn của mình | – | – | `backend/tori/delivery_trips.py:341` | `backend/tori/delivery_trips.py:347` |  |
| `GET /api/orders/{order_id}/warranty` | đơn của mình | đơn của mình | – | – | `backend/tori/warranty.py:278` | `backend/tori/warranty.py:283` |  |
| `POST /api/orders/{order_id}/warranty-requests` | đơn của mình | đơn của mình | – | – | `backend/tori/warranty.py:333` | `backend/tori/warranty.py:344` |  |
| `POST /api/trade-in-photos` | – | có | – | – | `backend/tori/after_sale.py:386` | `backend/tori/after_sale.py:373` |  |
| `POST /api/trade-ins` | – | có | – | – | `backend/tori/after_sale.py:457` | `backend/tori/after_sale.py:462` |  |
| `GET /api/trade-ins/{trade_in_id}/photos/{photo_id}` | – | có | – | – | `backend/tori/after_sale.py:541` | `backend/tori/after_sale.py:546` |  |
| `POST /api/webhooks/sepay` | – | – | – | – | `backend/tori/sepay.py:198` | `backend/tori/sepay.py:205` | Chỉ SePay: kiểm chữ ký và giờ gửi, không dùng cookie |
| `POST /api/webhooks/stripe` | – | – | – | – | `backend/tori/payments.py:94` | `backend/tori/payments.py:108` | Chỉ Stripe: kiểm chữ ký webhook, không dùng cookie |

### Xưởng, phía khách

| Tuyến | Vãng lai | Khách | Nhân viên | Quản trị | Khai báo | Chỗ kiểm quyền | Điều kiện thêm |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `POST /api/bookings/assessment-session` | có | có | – | – | `backend/tori/booking_api.py:689` | `backend/tori/booking_api.py:696` |  |
| `POST /api/bookings/assessments` | lịch của mình | lịch của mình | – | – | `backend/tori/booking_api.py:546` | `backend/tori/booking_api.py:577` |  |
| `POST /api/bookings/test-rides` | lịch của mình | lịch của mình | – | – | `backend/tori/after_sale.py:155` | `backend/tori/booking_api.py:577` |  |
| `GET /api/bookings/{booking_id}` | lịch của mình | lịch của mình | – | – | `backend/tori/booking_api.py:737` | `backend/tori/booking_api.py:728` |  |
| `POST /api/bookings/{booking_id}/consent` | lịch của mình | lịch của mình | – | – | `backend/tori/repair.py:577` | `backend/tori/repair.py:587` |  |
| `GET /api/bookings/{booking_id}/quote` | lịch của mình | lịch của mình | – | – | `backend/tori/repair.py:476` | `backend/tori/booking_api.py:728` |  |
| `POST /api/bookings/{booking_id}/{action}` | lịch của mình | lịch của mình | – | – | `backend/tori/booking_api.py:1056` | `backend/tori/booking_api.py:774` | `accept-loose` không dùng được quyền mở đơn qua thư |
| `GET /api/services` | có | có | có | có | `backend/tori/booking_api.py:141` | không có |  |
| `GET /api/workshop/availability` | có | có | có | có | `backend/tori/booking_api.py:191` | không có |  |

### Trợ lý và hỗ trợ

| Tuyến | Vãng lai | Khách | Nhân viên | Quản trị | Khai báo | Chỗ kiểm quyền | Điều kiện thêm |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `GET /api/admin/assistant` | – | – | – | có | `backend/tori/assistant_budget.py:263` | `backend/tori/assistant_budget.py:265` |  |
| `PATCH /api/admin/assistant` | – | – | – | có | `backend/tori/assistant_budget.py:268` | `backend/tori/assistant_budget.py:272` |  |
| `GET /api/admin/assistant/turns` | – | – | – | có | `backend/tori/assistant_budget.py:281` | `backend/tori/assistant_budget.py:284` |  |
| `POST /api/chat` | có | có | – | – | `backend/tori/assistant.py:256` | `backend/tori/assistant.py:265` | Tư vấn: ai cũng gọi được. Tra đơn cần tài khoản khách. Đề nghị thêm giỏ cần giỏ của mình |
| `DELETE /api/chat/history` | phiên của mình | phiên của mình | phiên của mình | phiên của mình | `backend/tori/assistant_ai.py:948` | `backend/tori/assistant_ai.py:951` |  |
| `POST /api/chat/proposals/{proposal_id}/confirm` | giỏ của mình | giỏ của mình | – | – | `backend/tori/assistant.py:276` | `backend/tori/assistant.py:287` |  |
| `GET /api/chat/questions/{slug}` | có | có | có | có | `backend/tori/assistant_questions.py:95` | không có |  |
| `POST /api/chat/stream` | có | có | có | có | `backend/tori/assistant_ai.py:817` | `backend/tori/assistant_ai.py:280` | Giới hạn số lần theo địa chỉ mạng |
| `GET /api/chat/turns/{turn_id}` | phiên đã hỏi | phiên đã hỏi | phiên đã hỏi | phiên đã hỏi | `backend/tori/assistant_questions.py:103` | `backend/tori/assistant_ai.py:959` |  |
| `POST /api/chat/turns/{turn_id}/rating` | phiên đã hỏi | phiên đã hỏi | phiên đã hỏi | phiên đã hỏi | `backend/tori/assistant_ai.py:968` | `backend/tori/assistant_ai.py:959` |  |
| `POST /api/recommendations` | có | có | có | có | `backend/tori/assistant.py:108` | không có |  |
| `GET /api/support/hours` | – | – | – | có | `backend/tori/support.py:445` | `backend/tori/support.py:447` |  |
| `PUT /api/support/hours` | – | – | – | có | `backend/tori/support.py:452` | `backend/tori/support.py:454` |  |
| `GET /api/support/threads` | đơn được mở qua thư | của mình | hàng chờ chung | hàng chờ chung | `backend/tori/support.py:208` | `backend/tori/support.py:231` |  |
| `POST /api/support/threads` | đơn được mở qua thư | có | – | – | `backend/tori/support.py:318` | `backend/tori/support.py:321` |  |
| `POST /api/support/threads/{thread_id}/claim` | – | – | có | có | `backend/tori/support.py:384` | `backend/tori/support.py:386` | Không chia theo cửa hàng |
| `POST /api/support/threads/{thread_id}/close` | của mình | của mình | cuộc đã nhận | cuộc đã nhận | `backend/tori/support.py:373` | `backend/tori/support.py:375` |  |
| `GET /api/support/threads/{thread_id}/messages` | của mình | của mình | cuộc đã nhận | cuộc đã nhận | `backend/tori/support.py:348` | `backend/tori/support.py:355` |  |
| `POST /api/support/threads/{thread_id}/messages` | của mình | của mình | cuộc đã nhận | cuộc đã nhận | `backend/tori/support.py:368` | `backend/tori/support.py:370` |  |

### Quản trị: đơn, giao nhận, trả hàng

| Tuyến | Vãng lai | Khách | Nhân viên | Quản trị | Khai báo | Chỗ kiểm quyền | Điều kiện thêm |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `GET /api/admin/bank-transfers` | – | – | – | có | `backend/tori/sepay.py:302` | `backend/tori/admin.py:48` |  |
| `POST /api/admin/bank-transfers/{transfer_id}/close` | – | – | – | có | `backend/tori/sepay.py:319` | `backend/tori/sepay.py:326` |  |
| `GET /api/admin/orders` | – | – | cửa hàng mình | có | `backend/tori/staff_desk.py:342` | `backend/tori/staff_desk.py:355` |  |
| `GET /api/admin/orders/{order_id}` | – | – | cửa hàng mình | có | `backend/tori/staff_desk.py:404` | `backend/tori/staff_desk.py:410` |  |
| `POST /api/admin/orders/{order_id}/cash/pickup` | – | – | cửa hàng mình | có | `backend/tori/cash.py:169` | `backend/tori/cash.py:180` |  |
| `POST /api/admin/orders/{order_id}/cash/refunds/{refund_id}/pay` | – | – | – | có | `backend/tori/cash.py:466` | `backend/tori/cash.py:478` |  |
| `POST /api/admin/orders/{order_id}/collect` | – | – | cửa hàng mình | có | `backend/tori/fulfilment.py:1495` | `backend/tori/fulfilment.py:1505` |  |
| `POST /api/admin/orders/{order_id}/handover` | – | – | cửa hàng mình | có | `backend/tori/handover.py:259` | `backend/tori/handover.py:266` |  |
| `POST /api/admin/orders/{order_id}/ready` | – | – | cửa hàng mình | có | `backend/tori/fulfilment.py:1525` | `backend/tori/fulfilment.py:1531` |  |
| `GET /api/admin/orders/{order_id}/return-photos/{photo_id}` | – | – | cửa hàng mình | có | `backend/tori/return_photos.py:144` | `backend/tori/return_photos.py:149` |  |
| `POST /api/admin/orders/{order_id}/returns` | – | – | cửa hàng mình | có | `backend/tori/aftercare.py:697` | `backend/tori/aftercare.py:708` | Chỉ đơn bán tại quầy |
| `POST /api/admin/orders/{order_id}/returns/{claim_id}` | – | – | một phần, cửa hàng mình | có | `backend/tori/aftercare.py:752` | `backend/tori/aftercare.py:766` | Nhân viên chỉ `receive` và `exchange` |
| `POST /api/admin/orders/{order_id}/shipments/{shipment_id}/attempt` | – | – | cửa hàng mình | có | `backend/tori/cash.py:319` | `backend/tori/cash.py:332` |  |
| `POST /api/admin/orders/{order_id}/shipments/{shipment_id}/cash` | – | – | cửa hàng mình | có | `backend/tori/cash.py:394` | `backend/tori/cash.py:406` |  |
| `POST /api/admin/orders/{order_id}/shipments/{shipment_id}/deliver` | – | – | cửa hàng mình | có | `backend/tori/fulfilment.py:1398` | `backend/tori/fulfilment.py:1410` |  |
| `POST /api/admin/orders/{order_id}/shipments/{shipment_id}/dispatch` | – | – | cửa hàng mình | có | `backend/tori/fulfilment.py:1344` | `backend/tori/fulfilment.py:1357` |  |
| `POST /api/admin/orders/{order_id}/shipments/{shipment_id}/trip` | – | – | cửa hàng mình | có | `backend/tori/delivery_trips.py:440` | `backend/tori/delivery_trips.py:457` |  |
| `POST /api/admin/orders/{order_id}/trade-in-refusal` | – | – | cửa hàng mình | có | `backend/tori/after_sale.py:734` | `backend/tori/after_sale.py:746` |  |
| `POST /api/admin/orders/{order_id}/transfers/{transfer_id}/{action}` | – | – | cửa hàng mình | có | `backend/tori/fulfilment.py:1435` | `backend/tori/fulfilment.py:1448` |  |
| `GET /api/admin/orders/{order_id}/trips` | – | – | cửa hàng mình | có | `backend/tori/delivery_trips.py:351` | `backend/tori/delivery_trips.py:357` |  |
| `GET /api/admin/orders/{order_id}/trips/{trip_id}/road` | – | – | cửa hàng mình | có | `backend/tori/delivery_trips.py:361` | `backend/tori/delivery_trips.py:367` |  |
| `PUT /api/admin/orders/{order_id}/units/{unit_id}/serial` | – | – | cửa hàng mình | có | `backend/tori/warranty.py:496` | `backend/tori/warranty.py:507` |  |
| `GET /api/admin/orders/{order_id}/warranty` | – | – | cửa hàng mình | có | `backend/tori/warranty.py:466` | `backend/tori/warranty.py:472` |  |
| `POST /api/admin/orders/{order_id}/warranty-requests` | – | – | cửa hàng mình | có | `backend/tori/warranty.py:351` | `backend/tori/warranty.py:364` | Chỉ đơn bán tại quầy |
| `POST /api/admin/orders/{order_id}/warranty-requests/{request_id}` | – | – | cửa hàng mình | có | `backend/tori/warranty.py:413` | `backend/tori/warranty.py:426` |  |
| `GET /api/admin/pickup-calendar/{store_id}/{day}` | – | – | cửa hàng mình | có | `backend/tori/staff_desk.py:670` | `backend/tori/staff_desk.py:680` |  |
| `GET /api/admin/pickup-queue/{store_id}` | – | – | cửa hàng mình | có | `backend/tori/staff_pickup_queue.py:46` | `backend/tori/staff_pickup_queue.py:55` |  |
| `POST /api/admin/pickup-slots` | – | – | – | có | `backend/tori/fulfilment.py:1146` | `backend/tori/fulfilment.py:1153` |  |
| `PUT /api/admin/pickup-slots/{slot_id}` | – | – | – | có | `backend/tori/fulfilment.py:1297` | `backend/tori/fulfilment.py:1303` |  |
| `GET /api/admin/refunds` | – | – | – | có | `backend/tori/held_refunds.py:86` | `backend/tori/admin.py:48` |  |
| `POST /api/admin/refunds/{refund_id}/paid-by-hand` | – | – | – | có | `backend/tori/held_refunds.py:200` | `backend/tori/held_refunds.py:213` |  |
| `POST /api/admin/refunds/{refund_id}/retry` | – | – | – | có | `backend/tori/held_refunds.py:189` | `backend/tori/held_refunds.py:195` |  |
| `GET /api/admin/returns` | – | – | cửa hàng mình | có | `backend/tori/staff_desk.py:620` | `backend/tori/staff_desk.py:630` |  |
| `GET /api/admin/trade-ins` | – | – | cửa hàng mình | có | `backend/tori/after_sale.py:563` | `backend/tori/after_sale.py:573` |  |
| `GET /api/admin/trade-ins/{trade_in_id}/photos/{photo_id}` | – | – | cửa hàng mình | có | `backend/tori/after_sale.py:609` | `backend/tori/after_sale.py:598` |  |
| `POST /api/admin/trade-ins/{trade_in_id}/{action}` | – | – | cửa hàng mình | có | `backend/tori/after_sale.py:636` | `backend/tori/after_sale.py:598` |  |
| `GET /api/admin/units/{unit_id}/completed-visits` | – | – | cửa hàng mình | có | `backend/tori/handover.py:512` | `backend/tori/handover.py:523` |  |
| `GET /api/admin/warranty-requests` | – | – | cửa hàng mình | có | `backend/tori/warranty.py:378` | `backend/tori/warranty.py:384` |  |
| `GET /api/admin/zones` | – | – | có | có | `backend/tori/fulfilment.py:1005` | `backend/tori/fulfilment.py:1015` |  |
| `PUT /api/admin/zones/{locality}` | – | – | – | có | `backend/tori/fulfilment.py:1042` | `backend/tori/fulfilment.py:1049` |  |
| `PUT /api/admin/zones/{locality}/weight-bands/{max_weight_grams}` | – | – | – | có | `backend/tori/fulfilment.py:1210` | `backend/tori/fulfilment.py:1224` |  |
| `DELETE /api/admin/zones/{locality}/weight-bands/{max_weight_grams}` | – | – | – | có | `backend/tori/fulfilment.py:1270` | `backend/tori/fulfilment.py:1281` |  |
| `PUT /api/admin/zones/{locality}/{store_id}` | – | – | – | có | `backend/tori/fulfilment.py:1168` | `backend/tori/fulfilment.py:1179` |  |

### Quản trị: bán tại quầy

| Tuyến | Vãng lai | Khách | Nhân viên | Quản trị | Khai báo | Chỗ kiểm quyền | Điều kiện thêm |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `GET /api/admin/till/{store_id}` | – | – | cửa hàng mình | có | `backend/tori/counter.py:209` | `backend/tori/counter.py:215` | Nhân viên không thấy số dự kiến khi ca còn mở |
| `POST /api/admin/till/{store_id}` | – | – | cửa hàng mình | có | `backend/tori/counter.py:220` | `backend/tori/counter.py:230` |  |
| `POST /api/admin/till/{store_id}/{shift_id}/close` | – | – | cửa hàng mình | có | `backend/tori/counter.py:260` | `backend/tori/counter.py:271` |  |
| `GET /api/admin/counter/{store_id}/items` | – | – | cửa hàng mình | có | `backend/tori/counter.py:302` | `backend/tori/counter.py:312` |  |
| `GET /api/admin/counter/{store_id}/quote` | – | – | cửa hàng mình | có | `backend/tori/counter.py:527` | `backend/tori/counter.py:537` |  |
| `POST /api/admin/counter/{store_id}/sales` | – | – | cửa hàng mình | có | `backend/tori/counter.py:568` | `backend/tori/counter.py:584` | Cần ca đang mở |
| `GET /api/admin/counter/{store_id}/sales/{key}` | – | – | cửa hàng mình | có | `backend/tori/counter.py:695` | `backend/tori/counter.py:707` | Chỉ lần bán của chính nhân viên đó |
| `GET /api/admin/orders/{order_id}/receipt` | – | – | cửa hàng mình | có | `backend/tori/counter.py:734` | `backend/tori/counter.py:741` |  |

### Quản trị: xưởng

| Tuyến | Vãng lai | Khách | Nhân viên | Quản trị | Khai báo | Chỗ kiểm quyền | Điều kiện thêm |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `GET /api/admin/bookings/{booking_id}/quote` | – | – | cửa hàng mình | có | `backend/tori/repair.py:483` | `backend/tori/repair.py:468` |  |
| `POST /api/admin/bookings/{booking_id}/quotes` | – | – | cửa hàng mình | có | `backend/tori/repair.py:411` | `backend/tori/repair.py:423` |  |
| `POST /api/admin/bookings/{booking_id}/repair-work` | – | – | cửa hàng mình | có | `backend/tori/repair.py:693` | `backend/tori/repair.py:703` |  |
| `POST /api/admin/bookings/{booking_id}/{action}` | – | – | cửa hàng mình | có | `backend/tori/booking_api.py:1068` | `backend/tori/booking_api.py:765` | `correct` chỉ quản trị |
| `POST /api/admin/fit-rules/{evidence_id}/withdraw` | – | – | – | có | `backend/tori/fit_withdrawal.py:170` | `backend/tori/fit_withdrawal.py:179` |  |
| `GET /api/admin/repair-parts/{store_id}` | – | – | cửa hàng mình | có | `backend/tori/repair.py:501` | `backend/tori/repair.py:513` |  |
| `GET /api/admin/services` | – | – | – | có | `backend/tori/booking_api.py:318` | `backend/tori/booking_api.py:323` |  |
| `PUT /api/admin/services/{code}` | – | – | – | có | `backend/tori/booking_api.py:330` | `backend/tori/booking_api.py:351` |  |
| `GET /api/admin/workshop-calendar/{store_id}/{day}` | – | – | cửa hàng mình | có | `backend/tori/staff_desk.py:740` | `backend/tori/staff_desk.py:750` |  |
| `GET /api/admin/workshop/assessments` | – | – | cửa hàng mình | có | `backend/tori/repair.py:136` | `backend/tori/repair.py:146` |  |
| `PUT /api/admin/workshop/days/{store_id}/{day}` | – | – | – | có | `backend/tori/booking_api.py:250` | `backend/tori/booking_api.py:261` |  |

### Quản trị: danh mục, kho, nội dung

| Tuyến | Vãng lai | Khách | Nhân viên | Quản trị | Khai báo | Chỗ kiểm quyền | Điều kiện thêm |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `PUT /api/admin/barcodes` | – | – | – | có | `backend/tori/counter.py:363` | `backend/tori/counter.py:366` |  |
| `GET /api/admin/categories` | – | – | có | có | `backend/tori/admin.py:74` | `backend/tori/admin.py:39` |  |
| `POST /api/admin/categories` | – | – | – | có | `backend/tori/admin.py:86` | `backend/tori/admin.py:48` |  |
| `PATCH /api/admin/categories/{code}` | – | – | – | có | `backend/tori/admin.py:111` | `backend/tori/admin.py:48` |  |
| `POST /api/admin/categories/{code}/retire` | – | – | – | có | `backend/tori/admin.py:123` | `backend/tori/admin.py:48` |  |
| `GET /api/admin/csv/export/{kind}` | – | – | cửa hàng mình | có | `backend/tori/admin_csv.py:101` | `backend/tori/admin_csv.py:114` |  |
| `POST /api/admin/csv/import/{kind}/apply` | – | – | – | có | `backend/tori/admin_csv.py:560` | `backend/tori/admin_csv.py:571` |  |
| `POST /api/admin/csv/import/{kind}/preview` | – | – | – | có | `backend/tori/admin_csv.py:548` | `backend/tori/admin_csv.py:556` |  |
| `GET /api/admin/desk-stores` | – | – | cửa hàng mình | có | `backend/tori/staff_operations.py:54` | `backend/tori/staff_operations.py:58` |  |
| `GET /api/admin/journal` | – | – | – | có | `backend/tori/journal.py:227` | `backend/tori/journal.py:29` |  |
| `GET /api/admin/journal/photos` | – | – | – | có | `backend/tori/journal.py:242` | `backend/tori/journal.py:29` |  |
| `POST /api/admin/journal/posts` | – | – | – | có | `backend/tori/journal.py:252` | `backend/tori/journal.py:29` |  |
| `GET /api/admin/journal/posts/{slug}` | – | – | – | có | `backend/tori/journal.py:247` | `backend/tori/journal.py:29` |  |
| `PUT /api/admin/journal/posts/{slug}` | – | – | – | có | `backend/tori/journal.py:270` | `backend/tori/journal.py:29` |  |
| `POST /api/admin/journal/posts/{slug}/{action}` | – | – | – | có | `backend/tori/journal.py:293` | `backend/tori/journal.py:29` |  |
| `GET /api/admin/launch/items` | – | – | – | có | `backend/tori/launch.py:208` | `backend/tori/journal.py:24` |  |
| `POST /api/admin/launch/items` | – | – | – | có | `backend/tori/launch.py:213` | `backend/tori/journal.py:24` |  |
| `POST /api/admin/launch/items/{item_id}/close` | – | – | – | có | `backend/tori/launch.py:234` | `backend/tori/journal.py:24` |  |
| `POST /api/admin/launch/items/{item_id}/open` | – | – | – | có | `backend/tori/launch.py:222` | `backend/tori/journal.py:24` |  |
| `PUT /api/admin/launch/items/{item_id}/photo` | – | – | – | có | `backend/tori/launch.py:268` | `backend/tori/journal.py:24` |  |
| `GET /api/admin/products` | – | – | có | có | `backend/tori/admin.py:312` | `backend/tori/admin.py:39` |  |
| `GET /api/admin/products/{slug}` | – | – | có | có | `backend/tori/admin.py:393` | `backend/tori/admin.py:375` | Nhân viên chỉ thấy tồn kho cửa hàng mình |
| `PATCH /api/admin/products/{slug}` | – | – | – | có | `backend/tori/admin.py:401` | `backend/tori/admin.py:409` |  |
| `GET /api/admin/products/{slug}/photos` | – | – | có | có | `backend/tori/product_photos.py:221` | `backend/tori/admin.py:39` |  |
| `POST /api/admin/products/{slug}/photos` | – | – | – | có | `backend/tori/product_photos.py:237` | `backend/tori/admin.py:48` |  |
| `PUT /api/admin/products/{slug}/photos/order` | – | – | – | có | `backend/tori/product_photos.py:251` | `backend/tori/admin.py:48` |  |
| `PATCH /api/admin/products/{slug}/photos/{photo_id}` | – | – | – | có | `backend/tori/product_photos.py:278` | `backend/tori/admin.py:48` |  |
| `POST /api/admin/products/{slug}/photos/{photo_id}/retire` | – | – | – | có | `backend/tori/product_photos.py:292` | `backend/tori/admin.py:48` |  |
| `GET /api/admin/products/{slug}/reviews` | – | – | – | có | `backend/tori/reviews.py:348` | `backend/tori/reviews.py:350` |  |
| `GET /api/admin/reviews` | – | – | – | có | `backend/tori/reviews.py:329` | `backend/tori/reviews.py:338` |  |
| `PATCH /api/admin/reviews/{review_id}` | – | – | – | có | `backend/tori/reviews.py:360` | `backend/tori/reviews.py:369` |  |
| `GET /api/admin/stock-balances/{store_id}` | – | – | cửa hàng mình | có | `backend/tori/staff_operations.py:98` | `backend/tori/staff_operations.py:110` |  |
| `GET /api/admin/stock/{store_id}` | – | – | cửa hàng mình | có | `backend/tori/staff_operations.py:164` | `backend/tori/staff_operations.py:176` |  |
| `POST /api/admin/stock/{store_id}` | – | – | cửa hàng mình | có | `backend/tori/staff_operations.py:216` | `backend/tori/staff_operations.py:226` |  |

### Quản trị: hệ thống và khuyến mãi

| Tuyến | Vãng lai | Khách | Nhân viên | Quản trị | Khai báo | Chỗ kiểm quyền | Điều kiện thêm |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `GET /api/admin/account-deletions` | – | – | – | có | `backend/tori/account_deletion.py:327` | `backend/tori/account_deletion.py:336` |  |
| `POST /api/admin/account-deletions/{request_id}/confirm` | – | – | – | có | `backend/tori/account_deletion.py:358` | `backend/tori/account_deletion.py:365` | Cần vừa nhập mật khẩu trong 15 phút |
| `GET /api/admin/audit` | – | – | – | có | `backend/tori/admin.py:162` | `backend/tori/admin.py:177` |  |
| `GET /api/admin/demand-forecast` | – | – | – | có | `backend/tori/demand_forecast.py:137` | `backend/tori/demand_forecast.py:143` |  |
| `GET /api/admin/discount-codes` | – | – | – | có | `backend/tori/pricing_api.py:89` | `backend/tori/pricing_api.py:93` |  |
| `PUT /api/admin/discount-codes/{code}` | – | – | – | có | `backend/tori/pricing_api.py:98` | `backend/tori/pricing_api.py:108` |  |
| `GET /api/admin/discount-policy` | – | – | – | có | `backend/tori/pricing_api.py:58` | `backend/tori/pricing_api.py:62` |  |
| `PUT /api/admin/discount-policy` | – | – | – | có | `backend/tori/pricing_api.py:68` | `backend/tori/pricing_api.py:74` |  |
| `GET /api/admin/point-offers` | – | – | – | có | `backend/tori/point_offers.py:148` | `backend/tori/admin.py:48` |  |
| `POST /api/admin/point-offers` | – | – | – | có | `backend/tori/point_offers.py:157` | `backend/tori/admin.py:48` |  |
| `PUT /api/admin/point-offers/{offer_id}` | – | – | – | có | `backend/tori/point_offers.py:166` | `backend/tori/admin.py:48` |  |
| `PUT /api/admin/price-limits` | – | – | – | có | `backend/tori/price_suggestions.py:415` | `backend/tori/price_suggestions.py:425` |  |
| `GET /api/admin/price-suggestions` | – | – | – | có | `backend/tori/price_suggestions.py:405` | `backend/tori/price_suggestions.py:411` |  |
| `POST /api/admin/price-suggestions/{slug}` | – | – | – | có | `backend/tori/price_suggestions.py:447` | `backend/tori/price_suggestions.py:458` |  |
| `GET /api/admin/revenue` | – | – | – | có | `backend/tori/staff_operations.py:409` | `backend/tori/staff_operations.py:415` |  |
| `GET /api/admin/revenue/report` | – | – | – | có | `backend/tori/revenue.py:495` | `backend/tori/revenue.py:505` |  |
| `GET /api/admin/reward-rules` | – | – | – | có | `backend/tori/rewards.py:135` | `backend/tori/rewards.py:137` |  |
| `POST /api/admin/reward-rules` | – | – | – | có | `backend/tori/rewards.py:146` | `backend/tori/rewards.py:150` |  |
| `GET /api/admin/suggestions` | – | – | cửa hàng mình | có | `backend/tori/suggestions.py:529` | `backend/tori/suggestions.py:534` | Chỉ là số đơn dùng để học gợi ý |
| `GET /api/admin/users` | – | – | – | có | `backend/tori/staff_operations.py:294` | `backend/tori/staff_operations.py:303` |  |
| `PUT /api/admin/users/{user_id}/role` | – | – | – | có | `backend/tori/staff_operations.py:320` | `backend/tori/staff_operations.py:327` | Không đổi vai trò của mình. Cấp quyền cần vừa nhập mật khẩu trong 15 phút |
