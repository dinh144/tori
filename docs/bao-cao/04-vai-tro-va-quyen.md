# 4. Vai trò và quyền

## 4.1 Các vai trò

| Vai trò | Nhận diện bằng | Phạm vi |
| --- | --- | --- |
| Khách vãng lai | Cookie `__Host-tori-guest` (`backend/tori/checkout.py:77`), hoặc quyền mở một đơn gửi qua thư, sống 2 giờ (`backend/tori/order_access.py:30`, `backend/tori/order_access.py:31`) | Giỏ, đơn và lịch của phiên đó |
| Khách (`customer`) | Cookie phiên `__Host-tori`, sống 7 ngày (`backend/tori/auth.py:44`, `backend/tori/auth.py:46`) | Dữ liệu của mình |
| Nhân viên (`staff`) | Như trên, luôn gắn một cửa hàng (`backend/tori/models.py:62`) | Đơn, kho, lịch của cửa hàng mình |
| Quản trị (`admin`) | Như trên, không gắn cửa hàng | Mọi cửa hàng và cấu hình |

Mã phiên chỉ lưu dưới dạng băm SHA-256 (`backend/tori/auth.py:214`). Phiên chỉ có hiệu lực khi vai trò ghi trong phiên còn trùng vai trò của tài khoản (`backend/tori/auth.py:354`).

## 4.2 Quyền được kiểm ở đâu

Không phải mọi tuyến đều khai báo quyền bằng `Depends`. Có hai cách, và bảng 4.4 lấy cả hai:

1. **Dependency của FastAPI.** `backend/tori/admin.py:35` cho nhân viên và quản trị, `backend/tori/admin.py:44` cho quản trị, `backend/tori/auth.py:340` cho mọi tài khoản, `backend/tori/support.py:91` cho trò chuyện. Nhật ký bài viết đặt dependency cho cả router (`backend/tori/journal.py:28`).
2. **Hàm gọi ở đầu thân tuyến, trong cùng giao dịch.** `backend/tori/fulfilment.py:325`, `backend/tori/fulfilment.py:298`, `backend/tori/order_access.py:50`, `backend/tori/checkout.py:346`. Các hàm này khóa luôn dòng tài khoản, nên quyền không đổi giữa chừng.

Phạm vi cửa hàng kiểm sau đó bằng `backend/tori/fulfilment.py:334` hoặc lọc trong truy vấn (`backend/tori/staff_desk.py:192`). Khi sai cửa hàng, API trả 404 chứ không trả 403, nên người ngoài không biết đơn có tồn tại hay không.

Lớp chặn khác:

- `require_origin` có trên mọi tuyến ghi, trừ `POST /api/webhooks/stripe` (dùng chữ ký) và `POST /api/fit/check` (chỉ đọc) (`backend/tori/auth.py:114`, `backend/tori/payments.py:106`, `backend/tori/hardware_fit.py:324`).
- Việc không đảo được cần vừa nhập mật khẩu trong 15 phút. Đăng nhập Google hay Facebook không tính (`backend/tori/account_security.py:33`, `backend/tori/account_security.py:79`).
- Giao diện cũng ẩn trang quản trị theo vai trò, nhưng chỉ để tiện dùng (`frontend/src/admin.tsx:340`). Quyền thật do API quyết định.

## 4.3 Tóm tắt

| Việc | Nhân viên | Quản trị |
| --- | --- | --- |
| Xem và xử lý đơn, gửi hàng, giao, chuyển kho | Cửa hàng mình | Mọi cửa hàng |
| Nhập và điều chỉnh kho | Cửa hàng mình | Mọi cửa hàng |
| Nhận hàng trả, giao món đổi | Cửa hàng mình | Có |
| Duyệt, từ chối, quyết toán hàng trả | Không | Có |
| Báo giá sửa xe, thu xe cũ, bảo hành, số khung | Cửa hàng mình | Có |
| Trả lời trò chuyện | Mọi cuộc chờ, khi đã nhận | Như nhân viên |
| Sửa sản phẩm, ảnh, loại, bài viết, nhập CSV | Không | Có |
| Giờ xưởng, khung nhận hàng, khu vực và phí giao | Chỉ xem | Có |
| Giảm giá, điểm, doanh thu, tài khoản, nhật ký, trợ lý | Không | Có |

Trong 79 tuyến `/api/admin/*`, nhân viên dùng được 37, quản trị dùng được cả 79.

## 4.4 Bảng đầy đủ

190 tuyến, lấy từ danh sách tuyến của ứng dụng đang chạy và đối chiếu với OpenAPI. "–" là bị từ chối. "Không có" ở cột kiểm quyền nghĩa là tuyến mở cho mọi người, có thể vẫn có giới hạn số lần hoặc cần mã trong thư.

Đã thử thật mọi tuyến `GET` trừ luồng sự kiện tồn kho, 87 tuyến, với bốn vai trò trên dữ liệu mẫu. Mã trả về khớp bảng ở mức vai trò. Riêng hai tuyến `/api/bookings/{booking_id}` và `.../quote` trả 404 cho mọi vai trò khi mã không tồn tại, nên phép thử không phân biệt được. Với tuyến có mã đơn hay mã lịch, phép thử dùng mã không tồn tại, nên chỉ chứng minh được vai trò sai bị chặn. Các tuyến ghi được đọc từ mã, và thử thêm bằng kiểm thử fuzz (xem [phần 5](05-kiem-thu-va-phat-hanh.md)).

### Tài khoản và đăng nhập

| Tuyến | Vãng lai | Khách | Nhân viên | Quản trị | Khai báo | Chỗ kiểm quyền | Điều kiện thêm |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `POST /api/auth/email/forgot` | có | có | có | có | `backend/tori/account.py:173` | không có |  |
| `POST /api/auth/email/reset` | có | có | có | có | `backend/tori/account.py:206` | không có |  |
| `POST /api/auth/email/signup` | có | có | có | có | `backend/tori/account.py:138` | không có |  |
| `POST /api/auth/email/verify` | có | có | có | có | `backend/tori/account.py:152` | không có |  |
| `POST /api/auth/login` | có | có | có | có | `backend/tori/auth.py:305` | `backend/tori/auth.py:307` | Giới hạn số lần thử |
| `POST /api/auth/social/confirm` | có | có | có | có | `backend/tori/account.py:110` | không có |  |
| `GET /api/auth/{provider}/callback` | có | có | có | có | `backend/tori/auth.py:496` | không có |  |
| `GET /api/auth/{provider}/start` | có | có | có | có | `backend/tori/auth.py:469` | không có |  |
| `POST /api/logout` | có | có | có | có | `backend/tori/auth.py:370` | không có |  |
| `GET /api/me` | – | có | có | có | `backend/tori/auth.py:365` | `backend/tori/auth.py:340` |  |
| `DELETE /api/me/deletion` | – | có | – | – | `backend/tori/account_deletion.py:116` | `backend/tori/account_deletion.py:119` |  |
| `GET /api/me/deletion` | – | có | – | – | `backend/tori/account_deletion.py:93` | `backend/tori/account_deletion.py:96` |  |
| `POST /api/me/deletion` | – | có | – | – | `backend/tori/account_deletion.py:100` | `backend/tori/account_deletion.py:102` | Cần vừa nhập mật khẩu trong 15 phút |
| `POST /api/me/export` | – | có | – | – | `backend/tori/account_export.py:471` | `backend/tori/account_export.py:474` | Cần vừa nhập mật khẩu trong 15 phút |
| `GET /api/me/orders` | – | có | – | – | `backend/tori/order_access.py:224` | `backend/tori/order_access.py:228` |  |
| `GET /api/me/password` | – | có | có | có | `backend/tori/account_security.py:95` | `backend/tori/auth.py:340` |  |
| `POST /api/me/password` | – | có | có | có | `backend/tori/account_security.py:100` | `backend/tori/auth.py:340` |  |
| `POST /api/me/password/link` | – | có | có | có | `backend/tori/account_security.py:122` | `backend/tori/auth.py:340` |  |
| `GET /api/me/rewards` | – | có | có | có | `backend/tori/rewards.py:280` | `backend/tori/auth.py:340` |  |
| `DELETE /api/me/sessions` | – | có | có | có | `backend/tori/account_security.py:159` | `backend/tori/account_security.py:162` |  |
| `GET /api/me/sessions` | – | có | có | có | `backend/tori/account_security.py:135` | `backend/tori/account_security.py:138` |  |
| `DELETE /api/me/sessions/{session_id}` | – | có | có | có | `backend/tori/account_security.py:167` | `backend/tori/account_security.py:170` |  |
| `DELETE /api/order-access` | có | có | có | có | `backend/tori/order_access.py:164` | không có |  |
| `POST /api/order-access` | có | có | có | có | `backend/tori/order_access.py:76` | không có |  |
| `POST /api/order-access/redeem` | có | có | có | có | `backend/tori/order_access.py:116` | không có |  |
| `POST /api/order-claims` | – | có | – | – | `backend/tori/order_access.py:193` | `backend/tori/order_access.py:197` |  |
| `POST /api/order-claims/request` | – | có | – | – | `backend/tori/order_access.py:173` | `backend/tori/order_access.py:182` |  |

### Danh mục, tồn kho, độ vừa (công khai)

| Tuyến | Vãng lai | Khách | Nhân viên | Quản trị | Khai báo | Chỗ kiểm quyền | Điều kiện thêm |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `GET /api/bench/{slug}` | có | có | có | có | `backend/tori/bench.py:28` | không có |  |
| `GET /api/bikes` | có | có | có | có | `backend/tori/catalogue.py:350` | không có |  |
| `GET /api/bikes/{slug}` | có | có | có | có | `backend/tori/catalogue.py:466` | không có |  |
| `GET /api/catalogue/brands` | có | có | có | có | `backend/tori/catalogue.py:140` | không có |  |
| `GET /api/catalogue/categories` | có | có | có | có | `backend/tori/catalogue.py:154` | không có |  |
| `GET /api/catalogue/photos/{photo_id}` | có | có | có | có | `backend/tori/product_photos.py:391` | `backend/tori/product_photos.py:359` | Ảnh đã gỡ: chỉ người có đơn chứa ảnh, nhân viên hoặc quản trị |
| `GET /api/catalogue/photos/{photo_id}/{width}.webp` | có | có | có | có | `backend/tori/product_photos.py:396` | `backend/tori/product_photos.py:359` | Ảnh đã gỡ: như trên |
| `GET /api/fit` | có | có | có | có | `backend/tori/fit.py:84` | không có |  |
| `POST /api/fit/check` | có | có | có | có | `backend/tori/hardware_fit.py:324` | không có |  |
| `GET /api/health` | có | có | có | có | `backend/tori/main.py:197` | không có |  |
| `GET /api/journal` | có | có | có | có | `backend/tori/journal.py:325` | không có |  |
| `GET /api/journal/{slug}` | có | có | có | có | `backend/tori/journal.py:353` | không có |  |
| `GET /api/pickup-slots` | có | có | có | có | `backend/tori/fulfilment.py:835` | không có |  |
| `GET /api/products` | có | có | có | có | `backend/tori/catalogue.py:238` | không có |  |
| `GET /api/products/{slug}` | có | có | có | có | `backend/tori/catalogue.py:461` | không có |  |
| `GET /api/products/{slug}/parts` | có | có | có | có | `backend/tori/handover.py:649` | không có |  |
| `GET /api/products/{slug}/reviews` | có | có | có | có | `backend/tori/reviews.py:108` | không có |  |
| `POST /api/products/{slug}/reviews` | – | có | – | – | `backend/tori/reviews.py:125` | `backend/tori/reviews.py:130` |  |
| `GET /api/products/{slug}/warranty` | có | có | có | có | `backend/tori/warranty.py:161` | không có |  |
| `GET /api/stock` | có | có | có | có | `backend/tori/public_stock.py:129` | không có |  |
| `GET /api/stock/events` | có | có | có | có | `backend/tori/public_stock.py:181` | không có |  |
| `GET /api/stock/stores` | có | có | có | có | `backend/tori/public_stock.py:54` | không có |  |
| `GET /api/stores` | có | có | có | có | `backend/tori/fulfilment.py:827` | không có |  |
| `GET /api/test-rides/bikes` | có | có | có | có | `backend/tori/after_sale.py:84` | không có |  |
| `GET /api/zones` | có | có | có | có | `backend/tori/fulfilment.py:702` | không có |  |
| `GET /api/zones/{locality}/weight-bands` | có | có | có | có | `backend/tori/fulfilment.py:928` | không có |  |

### Giỏ hàng, báo giá, cấu hình xe

| Tuyến | Vãng lai | Khách | Nhân viên | Quản trị | Khai báo | Chỗ kiểm quyền | Điều kiện thêm |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `GET /api/cart` | giỏ của mình | giỏ của mình | – | – | `backend/tori/checkout.py:588` | `backend/tori/checkout.py:592` |  |
| `DELETE /api/cart/lines/{sku}` | giỏ của mình | giỏ của mình | – | – | `backend/tori/checkout.py:671` | `backend/tori/checkout.py:464` |  |
| `PUT /api/cart/lines/{sku}` | giỏ của mình | giỏ của mình | – | – | `backend/tori/checkout.py:664` | `backend/tori/checkout.py:464` |  |
| `POST /api/cart/services` | giỏ của mình | giỏ của mình | – | – | `backend/tori/checkout.py:748` | `backend/tori/checkout.py:464` |  |
| `DELETE /api/cart/services/{service_id}` | giỏ của mình | giỏ của mình | – | – | `backend/tori/checkout.py:766` | `backend/tori/checkout.py:464` |  |
| `PUT /api/cart/services/{service_id}` | giỏ của mình | giỏ của mình | – | – | `backend/tori/checkout.py:755` | `backend/tori/checkout.py:464` |  |
| `GET /api/checkout/payment-methods` | có | có | có | có | `backend/tori/checkout.py:94` | không có |  |
| `POST /api/quotes` | có | có | – | – | `backend/tori/checkout.py:890` | `backend/tori/checkout.py:787` | Tiền mặt cần tài khoản khách đã xác minh email |
| `POST /api/quotes/preview` | có | có | – | – | `backend/tori/checkout.py:853` | `backend/tori/checkout.py:787` | Tiền mặt cần tài khoản khách đã xác minh email |
| `POST /api/setups` | – | có | có | có | `backend/tori/setups.py:197` | `backend/tori/setups.py:207` |  |
| `GET /api/setups/{setup_id}` | – | có | có | có | `backend/tori/setups.py:280` | `backend/tori/auth.py:340` |  |

### Đơn của khách và sau bán hàng

| Tuyến | Vãng lai | Khách | Nhân viên | Quản trị | Khai báo | Chỗ kiểm quyền | Điều kiện thêm |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `GET /api/me/bikes` | – | có | – | – | `backend/tori/handover.py:470` | `backend/tori/handover.py:474` |  |
| `POST /api/me/bikes/{target}/items` | – | có | – | – | `backend/tori/handover.py:691` | `backend/tori/handover.py:696` |  |
| `GET /api/me/bikes/{target}/parts` | – | có | – | – | `backend/tori/handover.py:666` | `backend/tori/handover.py:670` |  |
| `GET /api/me/products/{slug}/review-lines` | có | có | có | có | `backend/tori/reviews.py:90` | `backend/tori/reviews.py:92` | Người chưa đăng nhập nhận `null`, nhân viên nhận danh sách rỗng |
| `GET /api/me/trade-ins` | – | có | – | – | `backend/tori/after_sale.py:432` | `backend/tori/after_sale.py:438` |  |
| `POST /api/orders` | có | có | – | – | `backend/tori/orders.py:773` | `backend/tori/orders.py:788` | Tiền mặt cần tài khoản khách đã xác minh email |
| `GET /api/orders/{order_id}` | đơn của mình | đơn của mình | – | – | `backend/tori/fulfilment.py:562` | `backend/tori/fulfilment.py:570` |  |
| `POST /api/orders/{order_id}/appointments` | đơn của mình | đơn của mình | – | – | `backend/tori/fulfilment.py:658` | `backend/tori/fulfilment.py:669` |  |
| `POST /api/orders/{order_id}/cancel` | đơn của mình | đơn của mình | – | – | `backend/tori/aftercare.py:214` | `backend/tori/aftercare.py:224` |  |
| `GET /api/orders/{order_id}/first-service` | đơn của mình | đơn của mình | – | – | `backend/tori/after_sale.py:219` | `backend/tori/after_sale.py:225` |  |
| `POST /api/orders/{order_id}/first-service` | đơn của mình | đơn của mình | – | – | `backend/tori/after_sale.py:237` | `backend/tori/after_sale.py:248` |  |
| `GET /api/orders/{order_id}/handover` | – | có | – | – | `backend/tori/handover.py:460` | `backend/tori/handover.py:463` |  |
| `POST /api/orders/{order_id}/return-photos` | đơn của mình | đơn của mình | – | – | `backend/tori/return_photos.py:98` | `backend/tori/return_photos.py:41` |  |
| `GET /api/orders/{order_id}/return-photos/{photo_id}` | đơn của mình | đơn của mình | – | – | `backend/tori/return_photos.py:117` | `backend/tori/return_photos.py:124` | Đơn khách vãng lai cùng email: cần vừa nhập mật khẩu trong 15 phút |
| `POST /api/orders/{order_id}/returns` | đơn của mình | đơn của mình | – | – | `backend/tori/aftercare.py:473` | `backend/tori/aftercare.py:484` |  |
| `POST /api/orders/{order_id}/returns/{claim_id}/withdraw` | đơn của mình | đơn của mình | – | – | `backend/tori/aftercare.py:569` | `backend/tori/aftercare.py:580` |  |
| `GET /api/orders/{order_id}/session` | đơn của mình | đơn của mình | – | – | `backend/tori/payments.py:622` | `backend/tori/payments.py:628` |  |
| `POST /api/orders/{order_id}/shipments/{shipment_id}/cancel` | đơn của mình | đơn của mình | – | – | `backend/tori/aftercare.py:326` | `backend/tori/aftercare.py:224` |  |
| `GET /api/orders/{order_id}/warranty` | đơn của mình | đơn của mình | – | – | `backend/tori/warranty.py:273` | `backend/tori/warranty.py:278` |  |
| `POST /api/orders/{order_id}/warranty-requests` | đơn của mình | đơn của mình | – | – | `backend/tori/warranty.py:291` | `backend/tori/warranty.py:302` |  |
| `POST /api/trade-in-photos` | – | có | – | – | `backend/tori/after_sale.py:302` | `backend/tori/after_sale.py:289` |  |
| `POST /api/trade-ins` | – | có | – | – | `backend/tori/after_sale.py:365` | `backend/tori/after_sale.py:370` |  |
| `GET /api/trade-ins/{trade_in_id}/photos/{photo_id}` | – | có | – | – | `backend/tori/after_sale.py:449` | `backend/tori/after_sale.py:454` |  |
| `POST /api/webhooks/stripe` | – | – | – | – | `backend/tori/payments.py:94` | `backend/tori/payments.py:106` | Chỉ Stripe: kiểm chữ ký webhook, không dùng cookie |

### Xưởng, phía khách

| Tuyến | Vãng lai | Khách | Nhân viên | Quản trị | Khai báo | Chỗ kiểm quyền | Điều kiện thêm |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `POST /api/bookings/assessment-session` | có | có | – | – | `backend/tori/booking_api.py:554` | `backend/tori/booking_api.py:561` |  |
| `POST /api/bookings/assessments` | lịch của mình | lịch của mình | – | – | `backend/tori/booking_api.py:423` | `backend/tori/booking_api.py:452` |  |
| `POST /api/bookings/test-rides` | lịch của mình | lịch của mình | – | – | `backend/tori/after_sale.py:117` | `backend/tori/booking_api.py:452` |  |
| `GET /api/bookings/{booking_id}` | lịch của mình | lịch của mình | – | – | `backend/tori/booking_api.py:592` | `backend/tori/booking_api.py:583` |  |
| `POST /api/bookings/{booking_id}/consent` | lịch của mình | lịch của mình | – | – | `backend/tori/repair.py:479` | `backend/tori/repair.py:489` |  |
| `GET /api/bookings/{booking_id}/quote` | lịch của mình | lịch của mình | – | – | `backend/tori/repair.py:465` | `backend/tori/booking_api.py:583` |  |
| `POST /api/bookings/{booking_id}/{action}` | lịch của mình | lịch của mình | – | – | `backend/tori/booking_api.py:898` | `backend/tori/booking_api.py:629` | `accept-loose` không dùng được quyền mở đơn qua thư |
| `GET /api/services` | có | có | có | có | `backend/tori/booking_api.py:133` | không có |  |
| `GET /api/workshop/availability` | có | có | có | có | `backend/tori/booking_api.py:181` | không có |  |

### Trợ lý và hỗ trợ

| Tuyến | Vãng lai | Khách | Nhân viên | Quản trị | Khai báo | Chỗ kiểm quyền | Điều kiện thêm |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `GET /api/admin/assistant` | – | – | – | có | `backend/tori/assistant_budget.py:211` | `backend/tori/assistant_budget.py:213` |  |
| `PATCH /api/admin/assistant` | – | – | – | có | `backend/tori/assistant_budget.py:216` | `backend/tori/assistant_budget.py:220` |  |
| `GET /api/admin/assistant/turns` | – | – | – | có | `backend/tori/assistant_budget.py:229` | `backend/tori/assistant_budget.py:232` |  |
| `POST /api/chat` | có | có | – | – | `backend/tori/assistant.py:237` | `backend/tori/assistant.py:246` | Tư vấn: ai cũng gọi được. Tra đơn cần tài khoản khách. Đề nghị thêm giỏ cần giỏ của mình |
| `POST /api/chat/proposals/{proposal_id}/confirm` | giỏ của mình | giỏ của mình | – | – | `backend/tori/assistant.py:257` | `backend/tori/assistant.py:268` |  |
| `GET /api/chat/questions/{slug}` | có | có | có | có | `backend/tori/assistant_questions.py:93` | không có |  |
| `POST /api/chat/stream` | có | có | có | có | `backend/tori/assistant_ai.py:508` | `backend/tori/assistant_ai.py:179` | Giới hạn số lần theo địa chỉ mạng |
| `POST /api/chat/turns/{turn_id}/rating` | phiên đã hỏi | phiên đã hỏi | phiên đã hỏi | phiên đã hỏi | `backend/tori/assistant_ai.py:611` | `backend/tori/assistant_ai.py:622` |  |
| `POST /api/recommendations` | có | có | có | có | `backend/tori/assistant.py:104` | không có |  |
| `GET /api/support/hours` | – | – | – | có | `backend/tori/support.py:387` | `backend/tori/support.py:389` |  |
| `PUT /api/support/hours` | – | – | – | có | `backend/tori/support.py:394` | `backend/tori/support.py:396` |  |
| `GET /api/support/threads` | đơn được mở qua thư | của mình | hàng chờ chung | hàng chờ chung | `backend/tori/support.py:155` | `backend/tori/support.py:178` |  |
| `POST /api/support/threads` | đơn được mở qua thư | có | – | – | `backend/tori/support.py:260` | `backend/tori/support.py:263` |  |
| `POST /api/support/threads/{thread_id}/claim` | – | – | có | có | `backend/tori/support.py:326` | `backend/tori/support.py:328` | Không chia theo cửa hàng |
| `POST /api/support/threads/{thread_id}/close` | của mình | của mình | cuộc đã nhận | cuộc đã nhận | `backend/tori/support.py:315` | `backend/tori/support.py:317` |  |
| `GET /api/support/threads/{thread_id}/messages` | của mình | của mình | cuộc đã nhận | cuộc đã nhận | `backend/tori/support.py:290` | `backend/tori/support.py:297` |  |
| `POST /api/support/threads/{thread_id}/messages` | của mình | của mình | cuộc đã nhận | cuộc đã nhận | `backend/tori/support.py:310` | `backend/tori/support.py:312` |  |

### Quản trị: đơn, giao nhận, trả hàng

| Tuyến | Vãng lai | Khách | Nhân viên | Quản trị | Khai báo | Chỗ kiểm quyền | Điều kiện thêm |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `GET /api/admin/orders` | – | – | cửa hàng mình | có | `backend/tori/staff_desk.py:267` | `backend/tori/staff_desk.py:280` |  |
| `GET /api/admin/orders/{order_id}` | – | – | cửa hàng mình | có | `backend/tori/staff_desk.py:318` | `backend/tori/staff_desk.py:324` |  |
| `POST /api/admin/orders/{order_id}/cash/pickup` | – | – | cửa hàng mình | có | `backend/tori/cash.py:128` | `backend/tori/cash.py:139` |  |
| `POST /api/admin/orders/{order_id}/cash/refunds/{refund_id}/pay` | – | – | – | có | `backend/tori/cash.py:290` | `backend/tori/cash.py:302` |  |
| `POST /api/admin/orders/{order_id}/collect` | – | – | cửa hàng mình | có | `backend/tori/fulfilment.py:1210` | `backend/tori/fulfilment.py:1216` |  |
| `POST /api/admin/orders/{order_id}/handover` | – | – | cửa hàng mình | có | `backend/tori/handover.py:243` | `backend/tori/handover.py:250` |  |
| `POST /api/admin/orders/{order_id}/ready` | – | – | cửa hàng mình | có | `backend/tori/fulfilment.py:1235` | `backend/tori/fulfilment.py:1241` |  |
| `GET /api/admin/orders/{order_id}/return-photos/{photo_id}` | – | – | cửa hàng mình | có | `backend/tori/return_photos.py:144` | `backend/tori/return_photos.py:149` |  |
| `POST /api/admin/orders/{order_id}/returns/{claim_id}` | – | – | một phần, cửa hàng mình | có | `backend/tori/aftercare.py:600` | `backend/tori/aftercare.py:612` | Nhân viên chỉ `receive` và `exchange` |
| `POST /api/admin/orders/{order_id}/shipments/{shipment_id}/cash` | – | – | cửa hàng mình | có | `backend/tori/cash.py:199` | `backend/tori/cash.py:211` |  |
| `POST /api/admin/orders/{order_id}/shipments/{shipment_id}/deliver` | – | – | cửa hàng mình | có | `backend/tori/fulfilment.py:1118` | `backend/tori/fulfilment.py:1130` |  |
| `POST /api/admin/orders/{order_id}/shipments/{shipment_id}/dispatch` | – | – | cửa hàng mình | có | `backend/tori/fulfilment.py:1072` | `backend/tori/fulfilment.py:1085` |  |
| `POST /api/admin/orders/{order_id}/transfers/{transfer_id}/{action}` | – | – | cửa hàng mình | có | `backend/tori/fulfilment.py:1155` | `backend/tori/fulfilment.py:1168` |  |
| `PUT /api/admin/orders/{order_id}/units/{unit_id}/serial` | – | – | cửa hàng mình | có | `backend/tori/warranty.py:456` | `backend/tori/warranty.py:467` |  |
| `GET /api/admin/orders/{order_id}/warranty` | – | – | cửa hàng mình | có | `backend/tori/warranty.py:426` | `backend/tori/warranty.py:432` |  |
| `POST /api/admin/orders/{order_id}/warranty-requests/{request_id}` | – | – | cửa hàng mình | có | `backend/tori/warranty.py:373` | `backend/tori/warranty.py:386` |  |
| `GET /api/admin/pickup-calendar/{store_id}/{day}` | – | – | cửa hàng mình | có | `backend/tori/staff_desk.py:483` | `backend/tori/staff_desk.py:493` |  |
| `GET /api/admin/pickup-queue/{store_id}` | – | – | cửa hàng mình | có | `backend/tori/staff_pickup_queue.py:45` | `backend/tori/staff_pickup_queue.py:54` |  |
| `POST /api/admin/pickup-slots` | – | – | – | có | `backend/tori/fulfilment.py:874` | `backend/tori/fulfilment.py:881` |  |
| `PUT /api/admin/pickup-slots/{slot_id}` | – | – | – | có | `backend/tori/fulfilment.py:1025` | `backend/tori/fulfilment.py:1031` |  |
| `GET /api/admin/trade-ins` | – | – | cửa hàng mình | có | `backend/tori/after_sale.py:471` | `backend/tori/after_sale.py:481` |  |
| `GET /api/admin/trade-ins/{trade_in_id}/photos/{photo_id}` | – | – | cửa hàng mình | có | `backend/tori/after_sale.py:512` | `backend/tori/after_sale.py:504` |  |
| `POST /api/admin/trade-ins/{trade_in_id}/{action}` | – | – | cửa hàng mình | có | `backend/tori/after_sale.py:533` | `backend/tori/after_sale.py:504` |  |
| `GET /api/admin/warranty-requests` | – | – | cửa hàng mình | có | `backend/tori/warranty.py:338` | `backend/tori/warranty.py:344` |  |
| `GET /api/admin/zones` | – | – | có | có | `backend/tori/fulfilment.py:742` | `backend/tori/fulfilment.py:752` |  |
| `PUT /api/admin/zones/{locality}` | – | – | – | có | `backend/tori/fulfilment.py:779` | `backend/tori/fulfilment.py:786` |  |
| `DELETE /api/admin/zones/{locality}/weight-bands/{max_weight_grams}` | – | – | – | có | `backend/tori/fulfilment.py:998` | `backend/tori/fulfilment.py:1009` |  |
| `PUT /api/admin/zones/{locality}/weight-bands/{max_weight_grams}` | – | – | – | có | `backend/tori/fulfilment.py:938` | `backend/tori/fulfilment.py:952` |  |
| `PUT /api/admin/zones/{locality}/{store_id}` | – | – | – | có | `backend/tori/fulfilment.py:896` | `backend/tori/fulfilment.py:907` |  |

### Quản trị: xưởng

| Tuyến | Vãng lai | Khách | Nhân viên | Quản trị | Khai báo | Chỗ kiểm quyền | Điều kiện thêm |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `GET /api/admin/bookings/{booking_id}/quote` | – | – | cửa hàng mình | có | `backend/tori/repair.py:472` | `backend/tori/repair.py:457` |  |
| `POST /api/admin/bookings/{booking_id}/quotes` | – | – | cửa hàng mình | có | `backend/tori/repair.py:402` | `backend/tori/repair.py:414` |  |
| `POST /api/admin/bookings/{booking_id}/repair-work` | – | – | cửa hàng mình | có | `backend/tori/repair.py:595` | `backend/tori/repair.py:605` |  |
| `POST /api/admin/bookings/{booking_id}/{action}` | – | – | cửa hàng mình | có | `backend/tori/booking_api.py:910` | `backend/tori/booking_api.py:620` | `correct` chỉ quản trị |
| `POST /api/admin/fit-rules/{evidence_id}/withdraw` | – | – | – | có | `backend/tori/fit_withdrawal.py:170` | `backend/tori/fit_withdrawal.py:179` |  |
| `GET /api/admin/workshop-calendar/{store_id}/{day}` | – | – | cửa hàng mình | có | `backend/tori/staff_desk.py:547` | `backend/tori/staff_desk.py:557` |  |
| `GET /api/admin/workshop/assessments` | – | – | cửa hàng mình | có | `backend/tori/repair.py:129` | `backend/tori/repair.py:139` |  |
| `PUT /api/admin/workshop/days/{store_id}/{day}` | – | – | – | có | `backend/tori/booking_api.py:226` | `backend/tori/booking_api.py:237` |  |

### Quản trị: danh mục, kho, nội dung

| Tuyến | Vãng lai | Khách | Nhân viên | Quản trị | Khai báo | Chỗ kiểm quyền | Điều kiện thêm |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `GET /api/admin/categories` | – | – | có | có | `backend/tori/admin.py:70` | `backend/tori/admin.py:35` |  |
| `POST /api/admin/categories` | – | – | – | có | `backend/tori/admin.py:82` | `backend/tori/admin.py:44` |  |
| `PATCH /api/admin/categories/{code}` | – | – | – | có | `backend/tori/admin.py:107` | `backend/tori/admin.py:44` |  |
| `POST /api/admin/categories/{code}/retire` | – | – | – | có | `backend/tori/admin.py:119` | `backend/tori/admin.py:44` |  |
| `GET /api/admin/csv/export/{kind}` | – | – | cửa hàng mình | có | `backend/tori/admin_csv.py:99` | `backend/tori/admin_csv.py:112` |  |
| `POST /api/admin/csv/import/{kind}/apply` | – | – | – | có | `backend/tori/admin_csv.py:557` | `backend/tori/admin_csv.py:568` |  |
| `POST /api/admin/csv/import/{kind}/preview` | – | – | – | có | `backend/tori/admin_csv.py:545` | `backend/tori/admin_csv.py:553` |  |
| `GET /api/admin/desk-stores` | – | – | cửa hàng mình | có | `backend/tori/staff_operations.py:46` | `backend/tori/staff_operations.py:50` |  |
| `GET /api/admin/journal` | – | – | – | có | `backend/tori/journal.py:226` | `backend/tori/journal.py:28` |  |
| `GET /api/admin/journal/photos` | – | – | – | có | `backend/tori/journal.py:241` | `backend/tori/journal.py:28` |  |
| `POST /api/admin/journal/posts` | – | – | – | có | `backend/tori/journal.py:251` | `backend/tori/journal.py:28` |  |
| `GET /api/admin/journal/posts/{slug}` | – | – | – | có | `backend/tori/journal.py:246` | `backend/tori/journal.py:28` |  |
| `PUT /api/admin/journal/posts/{slug}` | – | – | – | có | `backend/tori/journal.py:269` | `backend/tori/journal.py:28` |  |
| `POST /api/admin/journal/posts/{slug}/{action}` | – | – | – | có | `backend/tori/journal.py:292` | `backend/tori/journal.py:28` |  |
| `GET /api/admin/products` | – | – | có | có | `backend/tori/admin.py:267` | `backend/tori/admin.py:35` |  |
| `GET /api/admin/products/{slug}` | – | – | có | có | `backend/tori/admin.py:348` | `backend/tori/admin.py:330` | Nhân viên chỉ thấy tồn kho cửa hàng mình |
| `PATCH /api/admin/products/{slug}` | – | – | – | có | `backend/tori/admin.py:356` | `backend/tori/admin.py:364` |  |
| `GET /api/admin/products/{slug}/photos` | – | – | có | có | `backend/tori/product_photos.py:221` | `backend/tori/admin.py:35` |  |
| `POST /api/admin/products/{slug}/photos` | – | – | – | có | `backend/tori/product_photos.py:237` | `backend/tori/admin.py:44` |  |
| `PUT /api/admin/products/{slug}/photos/order` | – | – | – | có | `backend/tori/product_photos.py:251` | `backend/tori/admin.py:44` |  |
| `PATCH /api/admin/products/{slug}/photos/{photo_id}` | – | – | – | có | `backend/tori/product_photos.py:278` | `backend/tori/admin.py:44` |  |
| `POST /api/admin/products/{slug}/photos/{photo_id}/retire` | – | – | – | có | `backend/tori/product_photos.py:292` | `backend/tori/admin.py:44` |  |
| `GET /api/admin/products/{slug}/reviews` | – | – | – | có | `backend/tori/reviews.py:160` | `backend/tori/reviews.py:162` |  |
| `PATCH /api/admin/reviews/{review_id}` | – | – | – | có | `backend/tori/reviews.py:174` | `backend/tori/reviews.py:183` |  |
| `GET /api/admin/stock-balances/{store_id}` | – | – | cửa hàng mình | có | `backend/tori/staff_operations.py:82` | `backend/tori/staff_operations.py:93` |  |
| `GET /api/admin/stock/{store_id}` | – | – | cửa hàng mình | có | `backend/tori/staff_operations.py:136` | `backend/tori/staff_operations.py:147` |  |
| `POST /api/admin/stock/{store_id}` | – | – | cửa hàng mình | có | `backend/tori/staff_operations.py:180` | `backend/tori/staff_operations.py:190` |  |

### Quản trị: hệ thống và khuyến mãi

| Tuyến | Vãng lai | Khách | Nhân viên | Quản trị | Khai báo | Chỗ kiểm quyền | Điều kiện thêm |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `GET /api/admin/account-deletions` | – | – | – | có | `backend/tori/account_deletion.py:268` | `backend/tori/account_deletion.py:277` |  |
| `POST /api/admin/account-deletions/{request_id}/confirm` | – | – | – | có | `backend/tori/account_deletion.py:299` | `backend/tori/account_deletion.py:306` | Cần vừa nhập mật khẩu trong 15 phút |
| `GET /api/admin/audit` | – | – | – | có | `backend/tori/admin.py:150` | `backend/tori/admin.py:162` |  |
| `GET /api/admin/discount-codes` | – | – | – | có | `backend/tori/pricing_api.py:89` | `backend/tori/pricing_api.py:93` |  |
| `PUT /api/admin/discount-codes/{code}` | – | – | – | có | `backend/tori/pricing_api.py:98` | `backend/tori/pricing_api.py:108` |  |
| `GET /api/admin/discount-policy` | – | – | – | có | `backend/tori/pricing_api.py:58` | `backend/tori/pricing_api.py:62` |  |
| `PUT /api/admin/discount-policy` | – | – | – | có | `backend/tori/pricing_api.py:68` | `backend/tori/pricing_api.py:74` |  |
| `GET /api/admin/revenue` | – | – | – | có | `backend/tori/staff_operations.py:339` | `backend/tori/staff_operations.py:343` |  |
| `GET /api/admin/reward-rules` | – | – | – | có | `backend/tori/rewards.py:130` | `backend/tori/rewards.py:132` |  |
| `POST /api/admin/reward-rules` | – | – | – | có | `backend/tori/rewards.py:141` | `backend/tori/rewards.py:145` |  |
| `GET /api/admin/users` | – | – | – | có | `backend/tori/staff_operations.py:258` | `backend/tori/staff_operations.py:267` |  |
| `PUT /api/admin/users/{user_id}/role` | – | – | – | có | `backend/tori/staff_operations.py:284` | `backend/tori/staff_operations.py:291` | Không đổi vai trò của mình. Cấp quyền cần vừa nhập mật khẩu trong 15 phút |

