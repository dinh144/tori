# 8. Kịch bản trình diễn 10 phút

Một câu chuyện: khách mua một bình nước trả tiền khi nhận, cửa hàng giao và thu tiền, khách đánh giá rồi trả lại, cửa hàng hoàn tiền. Xen giữa là một lần duyệt giá xe cũ, cuối cùng là các trang của quản trị viên.

Đã bấm thử đủ các bước ngày 26/12/2026 trên bản chạy ở máy cá nhân, bằng trình duyệt Chromium do chương trình điều khiển, khổ 1366 × 850, không có khóa dịch vụ nào. Cột thời gian là dự tính cho người nói và bấm, **chưa có người tập thử**. Bản 12 phút chia cho sáu người nằm ở [kịch bản cũ](../kich-ban-demo.md).

## Chuẩn bị (làm trước 30 phút)

1. Chạy cửa hàng theo [README](../../README.md), với `TORI_CASH_ENABLED=1`. Chạy `python -m tori.demo --activity` **trước khi** tự đặt đơn nào, để có đơn cũ và đánh giá mẫu. Máy phải có ImageMagick thì mới gửi được ảnh xe cũ.
2. Mở bốn cửa sổ trình duyệt tách nhau, vì mỗi trình duyệt chỉ giữ một tài khoản:

   | Cửa sổ | Vai trò | Tài khoản | Mở sẵn |
   | --- | --- | --- | --- |
   | A | Khách vãng lai | không đăng nhập | `/bikes` |
   | B | Khách hàng | `demo-customer@example.test` | `/gear/camelbak-podium-620` |
   | C | Nhân viên TP. Hồ Chí Minh | `demo-staff-hcmc@example.test` | `/admin/orders` |
   | D | Quản trị viên | `demo-admin@example.test` | `/admin/trade-ins` |

3. Giỏ hàng ở B phải trống. Bình **CamelBak Podium 620 ml** màu Mercury Blush phải còn hàng ở TP. Hồ Chí Minh.
4. Ở B, mở `/account/trade-in`. Để cửa hàng **Thành phố Hồ Chí Minh**, xe cũ `Trek Marlin 5, 2022`, tình trạng `Trầy nhẹ, phanh tốt`, bấm **Chọn ảnh** để thêm một ảnh, bấm **Gửi yêu cầu báo giá**. Thấy "Đã gửi yêu cầu." là được. Sau đó quay lại trang bình nước.
5. Không mở công cụ nào có mật khẩu trên màn hình chiếu. Tắt thông báo.

## Các bước

### 0:00–0:45 · Giới thiệu (A)

1. Chỉ vào trang xe. Nói: hàng và giá lấy từ trang của hãng; tồn kho, đơn cũ và giao hàng là giả lập; không có tiền thật.

### 0:45–2:30 · Khách đặt hàng trả tiền khi nhận (B)

1. Bấm **Thêm vào giỏ (không lắp đặt)**. Hiện "Đã thêm vào giỏ hàng".
2. Bấm **Giỏ hàng** ở đầu trang, **Xem giỏ hàng**, rồi **Tiếp tục thanh toán**.
3. Nhập họ tên `Khách Demo`, email `demo-customer@example.test`, điện thoại `0900000000`. Bấm **Tiếp tục**.
4. Cách nhận hàng chọn **Giao hàng**. Tỉnh gõ `Hồ Chí Minh` rồi Enter. Phường gõ `Sài Gòn` rồi Enter. Số nhà nhập `12 Lê Lợi`. Bấm **Kiểm tra đơn**.
5. Chỉ vào: phí giao 20.000 ₫, tổng 295.000 ₫, ngày nhận ghi là ước tính.
6. Chọn **Trả tiền mặt cho người giao khi nhận hàng**. Trang tính lại báo giá trong chốc lát. Bấm **Đặt hàng, trả tiền khi nhận**.
7. Thấy "Đơn hàng đã được xác nhận". Bấm **Xem chi tiết đơn hàng** và để nguyên trang này.

Nói: hàng đã trừ kho ngay, nên trả tiền mặt cần tài khoản đã xác minh email và chỉ cho phụ kiện dưới 1.000.000 ₫.

### 2:30–4:15 · Giao hàng mô phỏng và thu tiền (C, B)

1. B: bôi đen và chép **Mã đơn hàng**. C: dán vào ô tìm, bấm **Tìm**, bấm dòng **Khách Demo**. Đừng tìm bằng số điện thoại: các lần tập trước cũng hiện ra, và đơn mới không nhất thiết đứng đầu.
2. C: tốc độ để **Trình diễn, khoảng 2 phút**, bấm **Bắt đầu giao (mô phỏng)**.
3. B: tải lại trang (trang đơn mở từ trước không tự biết chuyến vừa bắt đầu). Bấm **Xem bản đồ**, cuộn tới bản đồ. Thấy người giao chạy từ cửa hàng tới giữa Phường Sài Gòn.
4. Chỉ vào dòng "Đây là mô phỏng cho bài học". Nói: điểm đến là giữa phường, không phải địa chỉ khách.
5. C: bấm **Sang bước tiếp theo** ba lần, tới khi hiện "Đã tới nơi". Trang của khách theo kịp chậm nhất sau 15 giây.
6. C: bấm **Đã thu 295.000 ₫**, đọc câu hỏi, bấm **Đã thu 295.000 ₫** trong hộp thoại. Thấy "Đã thu 295.000 ₫ tiền mặt." và kiện "Đã giao".

Nói: tới nơi chưa phải là đã giao, phải có người ghi đã thu tiền.

### 4:15–5:00 · Đánh giá (B)

1. B: mở lại `/gear/camelbak-podium-620`, cuộn xuống **Đánh giá**.
2. Chỉ vào các mục có nhãn "Đánh giá mẫu": chúng không tính vào điểm.
3. Chọn **5 / 5**, nhập `Giao đúng hẹn, bình gọn.`, bấm **Đăng đánh giá**. Thấy "Đã đăng đánh giá.", nhãn "Đã mua hàng", và điểm chỉ tính đánh giá của người mua.

### 5:00–6:15 · Duyệt giá xe cũ (C, D, B)

1. C: mở **Thu cũ đổi mới**. Ở yêu cầu của `demo-customer@example.test`, nhập `25000000`, bấm **Gửi báo giá**. Thấy "Đã gửi quản trị viên duyệt. Khách chưa thấy gì."
2. D: ở **Thu cũ đổi mới** bấm **Chờ duyệt**, bấm **Duyệt**.
3. B: mở `/account/trade-in`. Thấy "Đã báo giá · 25.000.000 ₫" và ngày hết hạn sau 30 ngày.

Nói: dưới 20.000.000 ₫ thì nhân viên báo giá được ngay. Khoản này chỉ dùng cho đơn nhận tại cửa hàng, và phải mang xe cũ tới.

### 6:15–7:45 · Trả hàng và hoàn tiền mặt (B, D)

1. B: mở lại trang đơn hàng (**Tài khoản**, bấm đơn trên cùng). Loại yêu cầu chọn **Đổi ý**, đánh dấu món hàng, lý do `Bình to hơn giá để bình`, bấm **Gửi yêu cầu trả hàng**.
2. D: mở **Trả và đổi hàng**, tìm **Khách Demo**, bấm **Mở đơn hàng …**.
3. D: lý do `Trong hạn 7 ngày`, bấm **Duyệt**.
4. D: tình trạng **Có thể bán**, vấn đề đã xác minh **Chưa sử dụng**, lý do `Hàng còn mới`, bấm **Tiếp nhận**.
5. D: lý do `Đạt kiểm tra`, bấm **Hoàn tất trả hàng**.
6. D: bấm **Đã trả lại 275.000 ₫**, xác nhận. Thấy "Đã trả lại khách 275.000 ₫ tiền mặt." Phí giao 20.000 ₫ không hoàn.

Nói: nhân viên chỉ thấy "Đang chờ quản trị viên xử lý", không có nút duyệt.

### 7:45–8:45 · Doanh thu và khoản hoàn bị giữ (D)

1. Mở **Doanh thu**. Chỉ vào nhãn "Có dữ liệu mẫu", doanh thu theo cửa hàng và theo loại hàng.
2. Tắt **Tính cả đơn mẫu**. Chỉ còn các đơn vừa đặt: đã thu 295.000 ₫, đã hoàn 275.000 ₫ (nhiều hơn nếu đã tập trước đó).
3. Mở **Khoản hoàn tiền bị giữ**. Trên máy không có Stripe, trang ghi "Không có khoản nào bị giữ." Nói: Stripe từ chối ba lần thì khoản hoàn hiện ở đây, và chỉ khi trang báo đã đóng mới được tự trả.

### 8:45–9:30 · Trợ lý và giới hạn (A, D)

1. A: mở `/assistant`, bấm **Mua rồi đổi trả thế nào?** Không có khóa thì trang ghi "Trợ lý AI đang tắt, cửa hàng trả lời bằng các câu có sẵn." và vẫn trả lời đúng quy định 7 ngày.
2. D: mở **Trợ lý AI**. Chỉ vào công tắc, mức chi mỗi ngày và mỗi tháng, và dòng "không lưu nội dung chat trong bảng này".

### 9:30–10:00 · Kết thúc (D)

1. Mở **Nhật ký thay đổi**. Các dòng trên cùng là những việc vừa làm: hoàn tiền mặt, hoàn tất trả hàng, duyệt giá xe cũ, thu tiền.
2. Câu kết: "Mọi thao tác về tiền đều có người chịu trách nhiệm và để lại dấu vết."

## Khi có sự cố

| Chuyện xảy ra | Làm gì |
| --- | --- |
| Không thấy lựa chọn tiền mặt | Máy chủ chưa đặt `TORI_CASH_ENABLED=1`, khách chưa đăng nhập, hoặc đang có 3 đơn chưa trả đủ. Trang ghi lý do. |
| Bản đồ không hiện | Trang tự giữ hình vẽ đường đi. Nói tiếp như thường, hoặc bấm **Xem đường vẽ**. |
| Tìm không ra đơn ở C | Gõ `0900000000`, rồi mở đơn có dòng "Đang chuẩn bị". |
| Không gửi được ảnh xe cũ | Thiếu ImageMagick. Bỏ phần 5:00–6:15, dùng thời gian cho câu hỏi. |
| Đã có 3 yêu cầu thu cũ đang chờ | Ở C, trả lời hoặc từ chối yêu cầu cũ rồi gửi lại. |
| Lần tập trước dừng giữa chừng | Ở B, mở đơn chưa giao và bấm **Hủy các kiện hàng đã chọn**. Đơn chưa trả còn mở được tính vào mức 2 chiếc cùng loại và 3 đơn. |
| Sắp hết giờ | Bỏ phần đánh giá và phần trợ lý trước. Đừng bỏ phần thu tiền, vì phần trả hàng cần nó. |

Trả hàng xong thì bình nước quay về kho, nên tập lại nhiều lần được. Mỗi lần tập để lại một đơn và một đánh giá.
