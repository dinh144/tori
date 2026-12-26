# Mỗi module một trang

Mỗi trang có: làm gì, bảng chính, đường dẫn chính, quy tắc đáng kể nhất, giới hạn. Mọi đường dẫn bắt đầu bằng `/api`. Số dòng đúng với commit `dd418bc`, ngày 26/12/2026.

Phần **Giới hạn** không nói về bảo mật. Hỏi về bảo mật thì hỏi nhóm.

| | Module | | Module |
| --- | --- | --- | --- |
| 1 | [Danh mục và tìm kiếm](#1-danh-mục-và-tìm-kiếm) | 13 | [Xe của tôi và bảo hành](#13-xe-của-tôi-và-bảo-hành) |
| 2 | [Chọn cỡ và lắp vừa](#2-chọn-cỡ-và-lắp-vừa) | 14 | [Tài khoản và dữ liệu cá nhân](#14-tài-khoản-và-dữ-liệu-cá-nhân) |
| 3 | [3D và AR](#3-3d-và-ar) | 15 | [Thư](#15-thư) |
| 4 | [Tồn kho](#4-tồn-kho) | 16 | [Trợ lý AI](#16-trợ-lý-ai) |
| 5 | [Giỏ hàng, báo giá, giảm giá](#5-giỏ-hàng-báo-giá-giảm-giá) | 17 | [Trò chuyện với nhân viên](#17-trò-chuyện-với-nhân-viên) |
| 6 | [Đặt hàng và giữ hàng](#6-đặt-hàng-và-giữ-hàng) | 18 | [Đánh giá](#18-đánh-giá) |
| 7 | [Thanh toán thẻ](#7-thanh-toán-thẻ) | 19 | [Nhật ký bài viết và bình chọn](#19-nhật-ký-bài-viết-và-bình-chọn) |
| 8 | [Tiền mặt và đặt cọc](#8-tiền-mặt-và-đặt-cọc) | 20 | [Điểm thưởng](#20-điểm-thưởng) |
| 9 | [Nhận hàng và giao hàng](#9-nhận-hàng-và-giao-hàng) | 21 | [Quản trị, nhật ký thay đổi, doanh thu](#21-quản-trị-nhật-ký-thay-đổi-doanh-thu) |
| 10 | [Trả, đổi, hoàn tiền](#10-trả-đổi-hoàn-tiền) | 22 | [Giao diện web](#22-giao-diện-web) |
| 11 | [Xưởng và sửa xe](#11-xưởng-và-sửa-xe) | 23 | [App Android](#23-app-android) |
| 12 | [Thử xe và thu cũ](#12-thử-xe-và-thu-cũ) | 24 | [Kiểm tra tự động và triển khai](#24-kiểm-tra-tự-động-và-triển-khai) |

---

## 1. Danh mục và tìm kiếm

**Làm gì.** Hiện xe, đồ đi xe, phụ tùng bằng hai ngôn ngữ. Lọc theo loại, giá, cỡ, hãng, màu, còn hàng, cửa hàng. Quản trị viên thêm sản phẩm, mã hàng, thương hiệu, nhãn và ảnh.

**Bảng chính.** `products`, `variants`, `product_translations`, `product_categories`, `brands`, `product_tags`, `product_photos`.

**Đường dẫn chính.** `GET /bikes`, `GET /products`, `GET /products/{slug}`, `GET /products/{slug}/similar`, `POST /admin/products`, `PATCH /admin/products/{slug}/skus/{variant_id}`.

**Quy tắc đáng kể nhất.** Tìm kiếm bỏ dấu và xếp hạng theo nơi khớp: tên trước, rồi hãng, mã hàng, loại hàng. Khách chọn sắp theo giá thì giá được ưu tiên hơn độ khớp.
Xem: [`backend/tori/catalogue.py:343`](../../backend/tori/catalogue.py#L343) · [`backend/tori/catalogue.py:498`](../../backend/tori/catalogue.py#L498)

**Quy tắc phụ.** Đổi giá hơn một nửa giá cũ thì máy chủ từ chối cho tới khi quản trị viên xác nhận, để tránh gõ nhầm số không.
Xem: [`backend/tori/admin_products.py:364`](../../backend/tori/admin_products.py#L364)

**Giới hạn.** Tìm kiếm gom chữ của mọi sản phẩm rồi mới so, hợp với cửa hàng nhỏ. Bước tiếp: thêm chỉ mục tìm kiếm khi có nhiều hàng hơn.

---

## 2. Chọn cỡ và lắp vừa

**Làm gì.** Tra cỡ xe theo chiều cao. Cho biết phụ kiện có lắp vừa xe không. Trang Ráp thử (`/bench`) đặt phụ kiện lên xe và lưu lại bộ đã chọn.

**Bảng chính.** `size_rules`, `hardware_fit_evidence`, `fit_notices`, `setups`, `setup_items`.

**Đường dẫn chính.** `GET /fit`, `GET /bikes/{slug}/size-rules`, `POST /fit/check`, `GET /bench/{slug}`, `POST /setups`, `POST /admin/fit-rules/{evidence_id}/withdraw`.

**Quy tắc đáng kể nhất.** Có bốn kết luận: vừa, vừa theo thông số, không vừa, **chưa biết**. Chỉ nói "vừa" khi có bằng chứng đo thực tế cho đúng hai mã hàng và đúng hai lô. Thiếu dữ liệu thì nói "chưa biết", không đoán.
Xem: [`backend/tori/hardware_fit.py:39`](../../backend/tori/hardware_fit.py#L39) · [`backend/tori/hardware_fit.py:271`](../../backend/tori/hardware_fit.py#L271) · [`backend/tori/spec_fit.py:3`](../../backend/tori/spec_fit.py#L3)

**Khi bằng chứng sai.** Quản trị viên thu hồi nó. Hệ thống tìm mọi đơn đã dùng và chặn giao hàng cho tới khi xử lý xong.
Xem: [`backend/tori/fit_withdrawal.py:69`](../../backend/tori/fit_withdrawal.py#L69) · [`backend/tori/fulfilment.py:501`](../../backend/tori/fulfilment.py#L501)

**Giới hạn.** Bảng cỡ có sẵn chỉ có bốn mẫu Giant. Mẫu khác cần quản trị viên nhập quy tắc, dữ liệu mẫu chưa nhập dòng nào. Bước tiếp: nhập bảng cỡ của các hãng còn lại.
Xem: [`backend/tori/fit.py:40`](../../backend/tori/fit.py#L40)

---

## 3. 3D và AR

**Làm gì.** Xoay sản phẩm 3D ở trang sản phẩm, trang chủ và trang Ráp thử. Xem AR ở nơi thiết bị hỗ trợ.

**Bảng chính.** Web đọc danh sách mô hình từ code, không từ cơ sở dữ liệu. Hai bảng `product_media` và `part_hotspots` đã có, dành cho mô hình và điểm bấm trên xe.

**Tệp chính.** 54 tệp trong `frontend/public/models`, [`frontend/src/live-model.ts:13`](../../frontend/src/live-model.ts#L13), [`frontend/src/model-scene.tsx:95`](../../frontend/src/model-scene.tsx#L95).

**Quy tắc đáng kể nhất.** Ảnh luôn có trước, 3D chỉ thay vào khi đã vẽ xong. 3D hỏng thì ảnh vẫn ở đó. Mỗi lúc chỉ một cảnh 3D được mở, cảnh cũ tự đóng để trả bộ nhớ.
Xem: [`frontend/src/live-model.ts:113`](../../frontend/src/live-model.ts#L113) · [`frontend/src/model-scene.tsx:36`](../../frontend/src/model-scene.tsx#L36)

**Quy tắc phụ.** Bốn món không có kích thước công bố được đánh dấu `unsized` và không có nút AR, vì AR sẽ hiện sai cỡ.
Xem: [`frontend/src/live-model.ts:11`](../../frontend/src/live-model.ts#L11)

**Giới hạn.** Nút AR trên web tự ghi "chưa thử trên máy thật". iPhone chưa có AR trên web. Mỗi xe chỉ có một màu 3D. Code hiện chưa có chỗ nào thêm dòng vào `product_media`, nên điểm bấm trên xe chưa dùng được với dữ liệu mẫu. Bước tiếp: ghi các mô hình của web vào bảng này, thử AR trên máy thật, thêm tệp USDZ.
Xem: [`frontend/src/media.tsx:268`](../../frontend/src/media.tsx#L268)

---

## 4. Tồn kho

**Làm gì.** Ghi số lượng theo cửa hàng, mã hàng và lô. Khách xem còn hàng ở đâu. Nhân viên nhập kho và điều chỉnh. Quản trị viên nhập, xuất tệp CSV.

**Bảng chính.** `inventory`, `stock_movements` (do đơn hàng), `desk_stock_movements` (do nhân viên), `repair_stock_movements` (do sửa xe).

**Đường dẫn chính.** `GET /stock`, `GET /stock/search`, `GET /admin/stock-balances/{store_id}`, `POST /admin/stock/{store_id}`, `POST /admin/csv/import/{kind}/preview` và `/apply`.

**Quy tắc đáng kể nhất.** Số bán được = có trong kho − đang giữ. Cơ sở dữ liệu cấm số đang giữ âm hoặc lớn hơn số trong kho. Mỗi lần đơn hàng đổi số tồn đều đi qua một hàm, hàm đó ghi luôn một dòng sổ.
Xem: [`backend/tori/availability.py:14`](../../backend/tori/availability.py#L14) · [`backend/tori/models.py:468`](../../backend/tori/models.py#L468) · [`backend/tori/orders.py:222`](../../backend/tori/orders.py#L222)

**Quy tắc phụ.** Nhập CSV phải xem trước. Lúc áp dụng, tệp phải giống hệt tệp đã xem, và một dòng lỗi thì không dòng nào được ghi.
Xem: [`backend/tori/admin_csv.py:586`](../../backend/tori/admin_csv.py#L586) · [`backend/tori/admin_csv.py:468`](../../backend/tori/admin_csv.py#L468)

**Giới hạn.** Tồn đầu kỳ của dữ liệu mẫu không có trong sổ. Web chưa dùng luồng tồn kho trực tiếp. Bước tiếp: câu 60 trong [bộ câu hỏi](02-60-cau-hoi.md).

---

## 5. Giỏ hàng, báo giá, giảm giá

**Làm gì.** Giữ giỏ cho khách vãng lai và khách có tài khoản. Tính giá, phí giao, giảm giá, điểm, khoản thu cũ và chốt thành báo giá.

**Bảng chính.** `checkouts`, `carts`, `cart_lines`, `cart_services`, `quotes`, `discount_codes`, `discount_policy`, `exchange_rates`.

**Đường dẫn chính.** `GET /cart`, `PUT /cart/lines/{sku}`, `POST /quotes/preview`, `POST /quotes`, `PUT /admin/discount-codes/{code}`.

**Quy tắc đáng kể nhất.** Báo giá có hạn 10 phút và là bản chụp đầy đủ. Lúc đặt đơn, máy chủ tính lại từ đầu rồi so với bản chụp. Lệch bất cứ điều gì ảnh hưởng đến khách thì từ chối và mời xem lại, không lặng lẽ đổi giá.
Xem: [`backend/tori/checkout.py:1052`](../../backend/tori/checkout.py#L1052) · [`backend/tori/orders.py:623`](../../backend/tori/orders.py#L623)

**Quy tắc phụ.** Khi có nhiều mã, giảm phần trăm trước rồi giảm số tiền. Mã giảm giá, điểm và khoản thu cũ không dùng chung.
Xem: [`backend/tori/discounts.py:82`](../../backend/tori/discounts.py#L82) · [`backend/tori/checkout.py:1439`](../../backend/tori/checkout.py#L1439)

**Giới hạn.** Giá USD dừng khi tỷ giá cũ quá 3 ngày. Mã giảm giá không có giới hạn số lần dùng cho mỗi khách. Bước tiếp: thêm giới hạn lượt dùng.
Xem: [`backend/tori/checkout.py:1111`](../../backend/tori/checkout.py#L1111) · [`backend/tori/models.py:1183`](../../backend/tori/models.py#L1183)

---

## 6. Đặt hàng và giữ hàng

**Làm gì.** Biến báo giá thành đơn, giữ hàng, giữ giờ nhận và lịch xưởng. Trả lại mọi thứ khi đơn hết hạn.

**Bảng chính.** `orders`, `order_lines`, `order_units`, `holds`, `hold_lines`, `stock_movements`, `appointments`, `order_history`.

**Đường dẫn chính.** `POST /orders`, `GET /orders/{order_id}`, `GET /me/orders`.

**Trạng thái đơn.** `pending` (chờ thẻ), `checking` (hết hạn, chờ Stripe trả lời cuối), `kept` (thành công), `closed` (đóng).
Xem: [`backend/tori/models.py:768`](../../backend/tori/models.py#L768)

**Quy tắc đáng kể nhất.** Tiền có thể đến sau khi đơn đã hết hạn. Lúc đó hệ thống không tự động nhận cũng không tự động từ chối. Nó kiểm tra lại từng thứ: còn đủ thì giữ đơn, thiếu thì hoàn hết. Quyết định cho mỗi khoản tiền chỉ ghi một lần.
Xem: [`backend/tori/orders.py:1208`](../../backend/tori/orders.py#L1208) · [`backend/tori/models.py:914`](../../backend/tori/models.py#L914)

**Vì sao có `order_units`.** Mỗi chiếc là một dòng riêng, có lô, giá sau giảm và tình trạng riêng. Nhờ vậy trả được một chiếc trong đơn nhiều chiếc.
Xem: [`backend/tori/models.py:1127`](../../backend/tori/models.py#L1127)

**Giới hạn.** `start_order` là một hàm dài, làm nhiều việc. Bước tiếp: tách phần kiểm tra và phần ghi, giữ nguyên một giao dịch.
Xem: [`backend/tori/orders.py:493`](../../backend/tori/orders.py#L493)

---

## 7. Thanh toán thẻ

**Làm gì.** Tạo phiên Stripe, nhận webhook, đối chiếu số tiền và gửi tiền hoàn. Chỉ chạy ở chế độ thử.

**Bảng chính.** `payments`, `event_inbox`, `outbox_jobs`, `capture_decisions`, `refunds`, `refund_attempts`.

**Đường dẫn chính.** `POST /webhooks/stripe`, `GET /orders/{order_id}/session`, `GET /admin/refunds`, `POST /admin/refunds/{refund_id}/paid-by-hand`. Tiến trình nền: `python -m tori.worker`.

**Quy tắc đáng kể nhất.** Webhook chỉ được ghi vào hộp thư đến rồi trả lời ngay. Tiến trình nền hỏi lại Stripe và so mã đơn, loại tiền, số tiền. Không khớp thì đánh dấu cần người xem, không tự đoán.
Xem: [`backend/tori/payments.py:95`](../../backend/tori/payments.py#L95) · [`backend/tori/payments.py:249`](../../backend/tori/payments.py#L249) · [`backend/tori/payments.py:148`](../../backend/tori/payments.py#L148)

**Quy tắc phụ.** Stripe từ chối tiền hoàn thì thử lại sau 10 phút, rồi sau 1 giờ. Lần thứ ba bị từ chối thì dừng và báo quản trị viên trả bằng cách khác.
Xem: [`backend/tori/refunds.py:17`](../../backend/tori/refunds.py#L17) · [`backend/tori/refunds.py:120`](../../backend/tori/refunds.py#L120)

**Giới hạn.** Chỉ có Stripe, chưa có cổng thanh toán Việt Nam. Bước tiếp: thêm một lớp nối mới theo cùng giao diện `PaymentAdapter`.
Xem: [`backend/tori/payments.py:63`](../../backend/tori/payments.py#L63)

---

## 8. Tiền mặt và đặt cọc

**Làm gì.** Khách trả tiền mặt tại quầy hoặc khi nhận hàng. Đơn quá lớn cho một lần trả thẻ thì đặt cọc trước.

**Bảng chính.** `payments`, `capture_decisions`, `order_actions`, `order_history`.

**Đường dẫn chính.** `GET /checkout/payment-methods`, `POST /admin/orders/{order_id}/cash/pickup`, `POST /admin/orders/{order_id}/shipments/{shipment_id}/cash`, `POST /admin/orders/{order_id}/cash/refunds/{refund_id}/pay`.

**Quy tắc đáng kể nhất.** Tiền và hàng đi cùng nhau: ghi thu tiền tại quầy thì ghi luôn khách đã nhận, trong một giao dịch. Số tiền phải khớp đúng từng đồng. Nút giao hàng bình thường bị chặn khi còn tiền phải thu.
Xem: [`backend/tori/cash.py:157`](../../backend/tori/cash.py#L157) · [`backend/tori/cash.py:130`](../../backend/tori/cash.py#L130) · [`backend/tori/fulfilment.py:1455`](../../backend/tori/fulfilment.py#L1455)

**Đặt cọc.** Đơn thẻ trên 99.999.999 ₫ và nhận tại cửa hàng có sẵn hàng, không kèm dịch vụ xưởng thì cọc 10%, làm tròn lên 1.000 ₫. Cửa hàng giữ hàng 7 ngày. Khách không đến thì hoàn cả cọc.
Xem: [`backend/tori/discounts.py:140`](../../backend/tori/discounts.py#L140) · [`backend/tori/checkout.py:101`](../../backend/tori/checkout.py#L101) · [`backend/tori/aftercare.py:146`](../../backend/tori/aftercare.py#L146)

**Giới hạn.** Giao tận nơi thu tiền mặt chỉ cho phụ kiện, đơn dưới 1.000.000 ₫, từ một cửa hàng. Chưa bán trực tiếp tại quầy cho khách không đặt trước. Bước tiếp: màn hình bán tại quầy, đang có issue.
Xem: [`backend/tori/checkout.py:1540`](../../backend/tori/checkout.py#L1540)

---

## 9. Nhận hàng và giao hàng

**Làm gì.** Khách chọn giờ nhận tại cửa hàng hoặc giao tận nơi. Nhân viên chuẩn bị, báo sẵn sàng, chuyển hàng giữa hai cửa hàng, gửi hàng. Có chuyến giao mô phỏng trên bản đồ.

**Bảng chính.** `pickup_slots`, `appointments`, `delivery_localities`, `delivery_coverage`, `shipping_weight_bands`, `shipments`, `transfers`, `delivery_trips`.

**Đường dẫn chính.** `GET /pickup-slots`, `GET /zones`, `POST /admin/orders/{order_id}/ready`, `POST /admin/orders/{order_id}/shipments/{shipment_id}/dispatch`, `POST …/trip`, `GET /orders/{order_id}/trips`.

**Quy tắc đáng kể nhất.** Phí giao tính theo tổng cân nặng và tỉnh. Món chưa có cân nặng chính thức thì chỉ nhận tại cửa hàng, hệ thống không đoán. Hàng nằm ở hai cửa hàng thì chia hai kiện, mỗi kiện một ngày hẹn.
Xem: [`backend/tori/checkout.py:1403`](../../backend/tori/checkout.py#L1403) · [`backend/tori/checkout.py:1137`](../../backend/tori/checkout.py#L1137)

**Chuyến giao mô phỏng.** Vị trí xe không được ghi liên tục. Nó được **tính** từ giờ bắt đầu, tốc độ và quãng đường có sẵn. Chỉ khi đổi tốc độ hay tạm dừng mới ghi một lần.
Xem: [`backend/tori/delivery_trips.py:123`](../../backend/tori/delivery_trips.py#L123) · [`backend/tori/delivery_trips.py:145`](../../backend/tori/delivery_trips.py#L145)

**Giới hạn.** Không nối với hãng vận chuyển nào, không có xe thật trên đường. Bước tiếp: nối một hãng vận chuyển để lấy trạng thái thật.
Xem: [`backend/tori/delivery_trips.py:1`](../../backend/tori/delivery_trips.py#L1)

---

## 10. Trả, đổi, hoàn tiền

**Làm gì.** Khách xin trả từng món, kèm ảnh nếu hàng lỗi, hoặc đổi cỡ, màu. Cửa hàng duyệt, nhận, kiểm tra, rồi hoàn tiền hoặc giao món mới.

**Bảng chính.** `return_claims`, `return_photos`, `refunds`, `refund_units`, `order_actions`.

**Đường dẫn chính.** `POST /orders/{order_id}/returns`, `POST /orders/{order_id}/returns/{claim_id}/withdraw`, `POST /admin/orders/{order_id}/returns/{claim_id}`, `POST /orders/{order_id}/return-photos`.

**Quy tắc đáng kể nhất.** Khách đổi ý có 7 ngày tròn sau ngày nhận, tính theo giờ Việt Nam. Hàng lỗi không bị giới hạn này. Nhân viên được nhận hàng, còn duyệt và hoàn tất chỉ dành cho quản trị viên.
Xem: [`backend/tori/rates.py:50`](../../backend/tori/rates.py#L50) · [`backend/tori/aftercare.py:749`](../../backend/tori/aftercare.py#L749)

**Sau khi kiểm tra.** Hàng bán lại được thì về kho. Hàng hỏng bị để riêng (`quarantined`), không bao giờ tự bán lại.
Xem: [`backend/tori/aftercare.py:735`](../../backend/tori/aftercare.py#L735) · [`backend/tori/orders.py:260`](../../backend/tori/orders.py#L260)

**Đổi cỡ hoặc màu.** Chỉ đổi được sang món cùng giá, nên không có tiền di chuyển. Món mới được giữ 7 ngày khi yêu cầu được duyệt.
Xem: [`backend/tori/size_exchange.py:1`](../../backend/tori/size_exchange.py#L1) · [`backend/tori/size_exchange.py:135`](../../backend/tori/size_exchange.py#L135)

**Giới hạn.** Phí giao hàng không hoàn khi khách trả hàng. Chưa đổi được sang món khác giá. Bước tiếp: cho phép bù chênh lệch.

---

## 11. Xưởng và sửa xe

**Làm gì.** Khách đặt lịch kiểm tra miễn phí hoặc mua dịch vụ lắp. Sau khi kiểm tra, xưởng gửi báo giá sửa, khách đồng ý thì xưởng mới giữ phụ tùng và giờ làm.

**Bảng chính.** `services`, `workshop_days`, `bookings`, `assessments`, `repair_quotes`, `repair_lines`, `repair_stock_movements`.

**Đường dẫn chính.** `GET /workshop/availability`, `POST /bookings/assessments`, `POST /admin/bookings/{booking_id}/quotes`, `POST /bookings/{booking_id}/consent`, `POST /admin/bookings/{booking_id}/repair-work`.

**Quy tắc đáng kể nhất.** Mỗi cửa hàng làm tối đa 240 phút mỗi ngày, lịch không được chồng nhau và bắt đầu theo mốc 15 phút. Lịch miễn phí chỉ được dùng nửa số đó, để việc trả tiền luôn còn chỗ. Hệ thống khóa dòng của ngày đó trước khi đếm.
Xem: [`backend/tori/workshop.py:176`](../../backend/tori/workshop.py#L176) · [`backend/tori/booking_api.py:181`](../../backend/tori/booking_api.py#L181) · [`backend/tori/workshop.py:133`](../../backend/tori/workshop.py#L133)

**Quy tắc phụ.** Khách đồng ý với đúng một phiên bản báo giá. Xưởng sửa báo giá thì khách phải xem lại.
Xem: [`backend/tori/repair.py:641`](../../backend/tori/repair.py#L641)

**Giới hạn.** 240 phút viết cứng trong code, coi như mỗi cửa hàng chỉ làm một xe một lúc. Bước tiếp: khai báo số thợ và sức chứa theo cửa hàng.

---

## 12. Thử xe và thu cũ

**Làm gì.** Đặt lịch thử một chiếc xe đang có ở cửa hàng, không cần tài khoản. Gửi ảnh xe cũ để nhận báo giá và trừ vào xe mới.

**Bảng chính.** `bookings`, `assessments`, `trade_ins`, `return_photos`.

**Đường dẫn chính.** `GET /test-rides/bikes`, `POST /bookings/test-rides`, `POST /trade-in-photos`, `POST /trade-ins`, `POST /admin/trade-ins/{trade_in_id}/{action}`.

**Quy tắc đáng kể nhất.** Một khoản thu cũ chỉ gắn với một đơn, và cơ sở dữ liệu cũng cấm gắn hai. Đơn không thành thì khoản đó tự trở về cho khách. Xe mới chỉ được giao sau khi nhân viên xác nhận đã xem xe cũ.
Xem: [`backend/tori/models.py:1403`](../../backend/tori/models.py#L1403) · [`backend/tori/trade_in_credit.py:103`](../../backend/tori/trade_in_credit.py#L103) · [`backend/tori/trade_in_credit.py:97`](../../backend/tori/trade_in_credit.py#L97)

**Quy tắc phụ.** Nhân viên báo giá từ 20.000.000 ₫ trở lên thì phải chờ quản trị viên duyệt. Báo giá có hạn 30 ngày.
Xem: [`backend/tori/after_sale.py:665`](../../backend/tori/after_sale.py#L665) · [`backend/tori/trade_in_credit.py:22`](../../backend/tori/trade_in_credit.py#L22)

**Giới hạn.** Chỉ dùng được cho đơn nhận tại cửa hàng. Xe cũ thu về chưa được bán lại trong hệ thống. Bước tiếp: tạo hàng đã qua sử dụng từ xe thu cũ.

---

## 13. Xe của tôi và bảo hành

**Làm gì.** Mỗi chiếc xe đã giao có hồ sơ riêng: số khung, lần kiểm tra khi giao, phụ kiện đã lắp, lần sửa. Khách gửi yêu cầu bảo hành cho từng món.

**Bảng chính.** `handover_events`, `frame_serials`, `warranty_requests`, `order_units`.

**Đường dẫn chính.** `GET /me/bikes`, `GET /me/bikes/{target}/parts`, `POST /admin/orders/{order_id}/handover`, `PUT /admin/orders/{order_id}/units/{unit_id}/serial`, `POST /orders/{order_id}/warranty-requests`.

**Quy tắc đáng kể nhất.** Lịch sử chiếc xe chỉ được ghi thêm. Trigger từ chối lệnh sửa và xóa. Với bảng `handover_events`, ngoại lệ duy nhất là thay chữ riêng tư khi khách xóa tài khoản.
Xem: [`backend/migrations/versions/f_deletion_notes.py:14`](../../backend/migrations/versions/f_deletion_notes.py#L14) · [`backend/tori/models.py:2029`](../../backend/tori/models.py#L2029)

**Quy tắc phụ.** Hai xe cùng hãng không thể cùng giữ một số khung. Xe trả về rồi bán lại thì số khung chuyển sang chủ mới.
Xem: [`backend/tori/models.py:1938`](../../backend/tori/models.py#L1938) · [`backend/tori/warranty.py:533`](../../backend/tori/warranty.py#L533)

**Giới hạn.** Thời hạn bảo hành phải có trong dữ liệu của hãng; không có thì trang ghi "chưa xác định ngày hết hạn". Bước tiếp: bổ sung thời hạn còn thiếu.

---

## 14. Tài khoản và dữ liệu cá nhân

**Làm gì.** Đăng ký qua email, đăng nhập bằng mật khẩu, Google hoặc Facebook. Quản lý thiết bị đang đăng nhập, sổ địa chỉ, tải và xóa dữ liệu. Khách không có tài khoản mở lại đơn bằng liên kết trong thư.

**Bảng chính.** `users`, `identities`, `sessions`, `guest_sessions`, `mail_proofs`, `customer_addresses`, `account_deletions`, `order_claims`.

**Đường dẫn chính.** `POST /auth/login`, `POST /auth/email/signup`, `GET /auth/{provider}/start`, `GET /me/sessions`, `POST /me/export`, `POST /me/deletion`, `POST /order-access`.

**Quy tắc đáng kể nhất.** Xóa tài khoản không phải xóa mọi dòng. Khi cửa hàng và khách còn nợ nhau việc gì (đơn dở, tiền hoàn, bảo hành, lịch xưởng), yêu cầu bị chặn và nói rõ lý do. Hết nợ mới xóa chữ riêng tư, giữ số liệu để sổ sách vẫn khớp.
Xem: [`backend/tori/account_deletion.py:184`](../../backend/tori/account_deletion.py#L184) · [`backend/tori/account_deletion.py:474`](../../backend/tori/account_deletion.py#L474)

**Quy tắc phụ.** Giỏ của khách vãng lai theo khách vào tài khoản khi đăng nhập.
Xem: [`backend/tori/checkout.py:560`](../../backend/tori/checkout.py#L560)

**Giới hạn.** Quản trị viên phải tự bấm xác nhận xóa, chưa có hạn tự động. Bước tiếp: nhắc quản trị viên khi yêu cầu chờ lâu. Hỏi về bảo mật tài khoản: hỏi nhóm.

---

## 15. Thư

**Làm gì.** Gửi thư xác minh, đặt lại mật khẩu, xác nhận đơn, báo sẵn sàng, đã gửi, đã giao, nhắc lịch thử xe.

**Bảng chính.** `outbox_jobs`, `mail_proofs`, `mail_proof_tokens`.

**Tiến trình.** `python -m tori.account_mail`, không có đường dẫn API riêng.

**Quy tắc đáng kể nhất.** Thư được xếp hàng trong **cùng giao dịch** với việc gây ra nó. Đơn không lưu được thì thư cũng không tồn tại. Trước khi gửi, tiến trình đọc lại đơn; điều định báo không còn đúng thì bỏ thư.
Xem: [`backend/tori/orders.py:331`](../../backend/tori/orders.py#L331) · [`backend/tori/account_mail.py:1083`](../../backend/tori/account_mail.py#L1083) · [`backend/tori/account_mail.py:948`](../../backend/tori/account_mail.py#L948)

**Khi gửi lỗi.** Thử lại tối đa 5 lần, khoảng chờ tăng dần tới 5 phút.
Xem: [`backend/tori/account_mail.py:51`](../../backend/tori/account_mail.py#L51) · [`backend/tori/account_mail.py:548`](../../backend/tori/account_mail.py#L548)

**Giới hạn.** Thư đang vào hộp thư thử Mailtrap, khách thật chưa nhận được. Thư có thể gửi hai lần nếu mất kết nối đúng lúc. Bước tiếp: nối dịch vụ gửi thư thật với tên miền riêng.
Xem: [`README.md:85`](../../README.md#L85)

---

## 16. Trợ lý AI

**Làm gì.** Trả lời về hàng, giá, tồn kho, cỡ, chính sách bằng tiếng Việt hoặc tiếng Anh. So sánh sản phẩm, đề nghị thêm vào giỏ, chuyển sang nhân viên.

**Bảng chính.** `knowledge_answers`, `knowledge_texts`, `assistant_exchanges`, `assistant_turns`, `assistant_settings`, `assistant_daily_spend`, `cart_proposals`.

**Đường dẫn chính.** `POST /chat/stream` (trả lời theo dòng chảy), `GET /chat/questions/{slug}`, `POST /chat/proposals/{proposal_id}/confirm`, `GET` và `PATCH /admin/assistant`.

**Quy tắc đáng kể nhất.** Mô hình chỉ được viết, không được quyết định. Code tìm dữ liệu trước và kiểm tra từng câu sau. Câu không có dữ liệu chứng minh thì khách không thấy.
Xem: [`backend/tori/assistant_ai.py:453`](../../backend/tori/assistant_ai.py#L453) · [`backend/tori/assistant_ai.py:746`](../../backend/tori/assistant_ai.py#L746) · [`backend/tori/assistant_ai.py:309`](../../backend/tori/assistant_ai.py#L309)

**Khi không có mô hình.** Tìm câu viết sẵn gần nhất bằng cách so chữ, nên gõ sai hoặc thiếu dấu vẫn tìm được.
Xem: [`backend/tori/knowledge.py:90`](../../backend/tori/knowledge.py#L90) · [`backend/tori/assistant_ai.py:572`](../../backend/tori/assistant_ai.py#L572)

**Giới hạn.** Bước kiểm tra bỏ lọt một số câu sai (câu 52 trong [bộ câu hỏi](02-60-cau-hoi.md)). Cả danh mục nằm trong lời nhắc, hợp với khoảng 150 sản phẩm. Bước tiếp: chỉ đưa vào những dòng liên quan khi hàng nhiều hơn.
Xem: [`backend/tori/assistant_shop.py:6`](../../backend/tori/assistant_shop.py#L6)

---

## 17. Trò chuyện với nhân viên

**Làm gì.** Khách nhắn cho cửa hàng. Nhân viên nhận cuộc trò chuyện, trả lời, đóng. Trang cho biết đang trong giờ làm hay không.

**Bảng chính.** `support_threads`, `support_messages`, `support_hours`.

**Đường dẫn chính.** `GET /support/threads`, `POST /support/threads`, `POST /support/threads/{thread_id}/messages`, `POST /support/threads/{thread_id}/claim`, `GET /support/hours`.

**Quy tắc đáng kể nhất.** Mỗi cuộc trò chuyện chỉ có một nhân viên phụ trách. Khi có người nhận thì trợ lý AI dừng trong cuộc đó, để khách không nghe hai giọng.
Xem: [`backend/tori/support.py:415`](../../backend/tori/support.py#L415) · [`backend/tori/support.py:158`](../../backend/tori/support.py#L158)

**Quy tắc phụ.** Mỗi tin có mã do trình duyệt tạo. Gửi lại vì mạng chập chờn không tạo tin thứ hai.
Xem: [`backend/tori/models.py:1699`](../../backend/tori/models.py#L1699)

**Giới hạn.** Trang hỏi lại máy chủ khoảng 2,5 giây một lần, không phải kết nối đẩy. Bước tiếp: chuyển sang SSE hoặc WebSocket khi có nhiều cuộc cùng lúc.
Xem: [`frontend/src/support.tsx:100`](../../frontend/src/support.tsx#L100)

---

## 18. Đánh giá

**Làm gì.** Khách đã nhận hàng chấm 1 đến 5 sao và viết nhận xét. Quản trị viên ẩn hoặc hiện lại kèm lý do.

**Bảng chính.** `reviews`, `review_changes`.

**Đường dẫn chính.** `GET /products/{slug}/reviews`, `POST /products/{slug}/reviews`, `PATCH /me/reviews/{review_id}`, `GET /admin/reviews`.

**Quy tắc đáng kể nhất.** Chỉ người **đã nhận** món đó mới viết được, và mỗi dòng đơn chỉ một lần. Đặt mua chưa đủ: câu truy vấn tìm kiện đã giao hoặc lần nhận tại cửa hàng.
Xem: [`backend/tori/reviews.py:94`](../../backend/tori/reviews.py#L94) · [`backend/tori/models.py:1868`](../../backend/tori/models.py#L1868)

**Quy tắc phụ.** Đánh giá mẫu của dữ liệu demo được đếm riêng và không bao giờ vào điểm trung bình.
Xem: [`backend/tori/reviews.py:168`](../../backend/tori/reviews.py#L168)

**Giới hạn.** Chưa có ảnh trong đánh giá, chưa có hỏi đáp công khai. Bước tiếp: phần hỏi đáp đang có issue.

---

## 19. Nhật ký bài viết và bình chọn

**Làm gì.** Bài hướng dẫn hai ngôn ngữ cho khách. Trang bình chọn món hàng cửa hàng nên nhập.

**Bảng chính.** `journal_posts`, `launch_items`, `launch_votes`.

**Đường dẫn chính.** `GET /journal`, `GET /journal/{slug}`, `POST /admin/journal/posts/{slug}/{action}`, `GET /launch/items`, `PUT /launch/items/{item_id}/vote`.

**Quy tắc đáng kể nhất.** Bài chỉ đăng được khi đủ cả tiếng Việt và tiếng Anh. Đăng xong, trợ lý AI cũng đọc được bài.
Xem: [`backend/tori/journal.py:352`](../../backend/tori/journal.py#L352) · [`backend/tori/journal.py:369`](../../backend/tori/journal.py#L369)

**Bình chọn.** Mỗi tài khoản đã xác minh email có một phiếu cho mỗi món. Khóa chính gồm món và người, nên bấm nhiều lần vẫn là một phiếu. Mở 7 ngày, mục tiêu 10 phiếu.
Xem: [`backend/tori/models.py:2018`](../../backend/tori/models.py#L2018) · [`backend/tori/launch.py:33`](../../backend/tori/launch.py#L33) · [`backend/tori/launch.py:32`](../../backend/tori/launch.py#L32)

**Giới hạn.** Đủ phiếu không tự nhập hàng, quản trị viên vẫn quyết định. Bước tiếp: báo cho người đã bình chọn khi hàng về.

---

## 20. Điểm thưởng

**Làm gì.** Khách có tài khoản tích điểm khi mua và dùng điểm để giảm giá. Quản trị viên đặt quy tắc.

**Bảng chính.** `reward_rules`, `reward_accounts`, `reward_entries`.

**Đường dẫn chính.** `GET /me/rewards`, `GET` và `POST /admin/reward-rules`.

**Quy tắc đáng kể nhất.** Không có cột "số dư". Số dư là tổng của sổ điểm, và sổ chỉ ghi thêm. Mỗi dòng có khóa dựng từ sự kiện, nên một sự kiện chạy lại không cộng hai lần.
Xem: [`backend/tori/rewards.py:276`](../../backend/tori/rewards.py#L276) · [`backend/tori/rewards.py:181`](../../backend/tori/rewards.py#L181) · [`backend/migrations/versions/f_rewards.py:81`](../../backend/migrations/versions/f_rewards.py#L81)

**Quy tắc phụ.** Điểm chỉ dùng được sau khi hết hạn trả hàng. Trả hàng thì điểm bị lấy lại. Đơn giữ phiên bản quy tắc lúc mua, đổi quy tắc không ảnh hưởng đơn cũ.
Xem: [`backend/tori/rewards.py:360`](../../backend/tori/rewards.py#L360) · [`backend/tori/rewards.py:156`](../../backend/tori/rewards.py#L156)

**Giới hạn.** Chưa có quy tắc nào thì tính năng tắt. Số dư tính lại từ sổ mỗi lần xem, sẽ chậm dần nếu một khách có rất nhiều dòng. Bước tiếp: chốt số dư định kỳ khi cần.

---

## 21. Quản trị, nhật ký thay đổi, doanh thu

**Làm gì.** Bàn làm việc của nhân viên và quản trị viên. Mời nhân viên, đổi vai trò, khóa tài khoản. Xem ai đã làm gì. Xem doanh thu.

**Bảng chính.** `admin_audit_events`, `desk_role_changes`, `staff_invites`, và các bảng tiền cho doanh thu.

**Đường dẫn chính.** `GET /admin/orders`, `GET /admin/audit`, `PUT /admin/users/{user_id}/role`, `PUT /admin/users/{user_id}/lock`, `GET /admin/revenue/report`.

**Quy tắc đáng kể nhất.** Dòng nhật ký được ghi trong cùng giao dịch với việc nó mô tả, có giá trị trước và sau. Trigger chặn sửa, xóa và xóa sạch bảng. Thử `UPDATE` bảng này trên máy thử ngày 26/12/2026 bị PostgreSQL từ chối.
Xem: [`backend/tori/admin_audit.py:297`](../../backend/tori/admin_audit.py#L297) · [`backend/migrations/versions/admin_audit.py:42`](../../backend/migrations/versions/admin_audit.py#L42)

**Quy tắc phụ.** Quản trị viên không tự đổi vai trò hay tự khóa mình, nên luôn còn ít nhất một quản trị viên hoạt động.
Xem: [`backend/tori/staff_operations.py:405`](../../backend/tori/staff_operations.py#L405) · [`backend/tori/staff_operations.py:475`](../../backend/tori/staff_operations.py#L475)

**Doanh thu.** Tiền đã thu trừ tiền đã hoàn. Tiền mặt tính vào ngày trao hàng, tiền hoàn vào ngày trả lại. Đơn mẫu có nhãn riêng và bỏ ra được.
Xem: [`backend/tori/revenue.py:127`](../../backend/tori/revenue.py#L127) · [`backend/tori/revenue.py:114`](../../backend/tori/revenue.py#L114)

**Giới hạn.** Tiền thẻ tính theo ngày đặt vì không lưu giờ thu. Doanh thu không phải lợi nhuận: không có giá vốn. Bước tiếp: lưu giờ thu tiền.

---

## 22. Giao diện web

**Làm gì.** Một ứng dụng React cho khách và cho bàn làm việc. Hai ngôn ngữ, sáng và tối, máy tính và điện thoại.

**Công nghệ.** React, React Router, TypeScript, Vite, Tailwind, thư viện thành phần Astryx.
Xem: [`frontend/package.json:38`](../../frontend/package.json#L38) · [`frontend/package.json:64`](../../frontend/package.json#L64)

**Tệp chính.** [`frontend/src/main.tsx:173`](../../frontend/src/main.tsx#L173) (đường dẫn các trang), [`frontend/src/api.ts:172`](../../frontend/src/api.ts#L172) (gọi API), [`frontend/src/cart.tsx:46`](../../frontend/src/cart.tsx#L46) (giỏ).

**Quy tắc đáng kể nhất.** Trang không tự tính tiền cuối cùng. Nó hiện con số máy chủ trả về. Khi máy chủ nói giỏ đã đổi, trang tải lại giỏ và giải thích, không gửi đè.
Xem: [`frontend/src/cart.tsx:74`](../../frontend/src/cart.tsx#L74) · [`frontend/src/checkout.tsx:382`](../../frontend/src/checkout.tsx#L382)

**Quy tắc phụ.** Trang quản trị, thanh toán, trợ lý chỉ tải khi mở. Sau khi cửa hàng lên bản mới, tệp cũ mất, trang hiện nút tải lại thay vì màn hình trắng.
Xem: [`frontend/src/lazy-page.tsx:9`](../../frontend/src/lazy-page.tsx#L9) · [`frontend/src/lazy-page.tsx:28`](../../frontend/src/lazy-page.tsx#L28)

**Giới hạn.** Trang dựng ở trình duyệt, nên cần JavaScript. Trang trên mạng cố ý không cho máy tìm kiếm lập chỉ mục. Chưa chạy khi mất mạng. Bước tiếp: chỉ cần dựng ở máy chủ nếu muốn được tìm thấy trên Google.
Xem: [`frontend/Caddyfile:29`](../../frontend/Caddyfile#L29)

---

## 23. App Android

**Làm gì.** Xem hàng, giỏ, đơn, trả hàng, bảo hành, đặt lịch thử xe, nhắc lịch, 3D và AR. Phần còn lại mở trang web trong app.

**Công nghệ.** Kotlin, Jetpack Compose, Retrofit, SceneView và ARCore. Android 8.0 (API 26) trở lên.
Xem: [`mobile/app/build.gradle.kts:23`](../../mobile/app/build.gradle.kts#L23) · [`mobile/app/build.gradle.kts:72`](../../mobile/app/build.gradle.kts#L72)

**Bảng và đường dẫn.** Không có bảng riêng, dùng chung API với web.
Xem: [`mobile/app/src/main/kotlin/vn/tori/shop/data/api/ToriApi.kt:29`](../../mobile/app/src/main/kotlin/vn/tori/shop/data/api/ToriApi.kt#L29)

**Quy tắc đáng kể nhất.** App và trang web bên trong app dùng chung một kho cookie. Khách bỏ hàng vào giỏ bằng app rồi trả tiền ở trang web mà không phải đăng nhập lại, và app không chạm vào số thẻ.
Xem: [`mobile/app/src/main/kotlin/vn/tori/shop/data/api/WebCookies.kt:22`](../../mobile/app/src/main/kotlin/vn/tori/shop/data/api/WebCookies.kt#L22)

**Quy tắc phụ.** Nhắc lịch do chính điện thoại đặt báo thức, một ngày và hai giờ trước, nên không cần dịch vụ đẩy và chạy cả khi mất mạng.
Xem: [`mobile/app/src/main/kotlin/vn/tori/shop/feature/visit/Reminder.kt:56`](../../mobile/app/src/main/kotlin/vn/tori/shop/feature/visit/Reminder.kt#L56) · [`mobile/app/src/main/kotlin/vn/tori/shop/data/Visits.kt:52`](../../mobile/app/src/main/kotlin/vn/tori/shop/data/Visits.kt#L52)

**AR.** Xe đặt đúng kích thước thật và không cho phóng to, vì phóng to sẽ gây hiểu nhầm.
Xem: [`mobile/app/src/main/kotlin/vn/tori/shop/feature/ar/ArScreen.kt:56`](../../mobile/app/src/main/kotlin/vn/tori/shop/feature/ar/ArScreen.kt#L56)

**Giới hạn.** Câu 57 và 58 trong [bộ câu hỏi](02-60-cau-hoi.md). Test Android chỉ chạy khi PR có sửa thư mục `mobile`.
Xem: [`.github/workflows/android.yml:8`](../../.github/workflows/android.yml#L8)

---

## 24. Kiểm tra tự động và triển khai

**Làm gì.** Kiểm tra mỗi PR, đưa `main` lên máy chủ, sao lưu, phục hồi, quay lui, và theo dõi trang thật.

**Tệp chính.** `.github/workflows/ci.yml`, `deploy.yml`, `live.yml`, `deploy.sh`, `rollback.sh`, `backup.sh`, `restore.sh`, `compose.prod.yaml`.

**Trên máy chủ.** Năm dịch vụ: `postgres`, `api`, `mail-worker`, `payment-worker`, `web`. Mỗi dịch vụ có giới hạn bộ nhớ và kiểm tra sức khỏe.
Xem: [`compose.prod.yaml:98`](../../compose.prod.yaml#L98) · [`compose.prod.yaml:45`](../../compose.prod.yaml#L45)

**Quy tắc đáng kể nhất.** Thứ tự cố định: build, sao lưu, chạy migration, đổi bản, chờ trang khỏe. Hỏng ở bước nào thì bản cũ chạy lại. Chỉ một lệnh triển khai chạy mỗi lúc.
Xem: [`deploy.sh:140`](../../deploy.sh#L140) · [`deploy.sh:144`](../../deploy.sh#L144) · [`deploy.sh:18`](../../deploy.sh#L18)

**Quy tắc phụ.** GitHub không giữ khóa AWS hay khóa SSH của máy chủ. Workflow xin một quyền ngắn hạn mỗi lần chạy.
Xem: [`.github/workflows/deploy.yml:31`](../../.github/workflows/deploy.yml#L31)

**Giới hạn.** Một máy chủ, một cơ sở dữ liệu. Lùi bản chạy không lùi dữ liệu. Bước tiếp: câu 43 và 44 trong [bộ câu hỏi](02-60-cau-hoi.md).
