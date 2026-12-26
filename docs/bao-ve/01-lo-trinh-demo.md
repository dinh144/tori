# Lộ trình demo 10 phút: một điện thoại, một laptop

Bản ngắn này dành cho lúc chỉ có 10 phút. Kịch bản 12 phút cho 6 người vẫn ở [kich-ban-demo.md](../kich-ban-demo.md).

Câu chuyện: khách cầm **điện thoại** xem xe và mua một chiếc mũ. Cửa hàng ngồi ở **laptop** thu tiền, nhận lại hàng, hoàn tiền. Cuối cùng xem nhật ký.

## Đã thử đến đâu

- Ngày 26/12/2026, tại commit `dd418bc`, mọi bước trong bảng đã được bấm tự động trên bản chạy ở máy cá nhân, bằng trình duyệt Chromium: một cửa sổ cỡ điện thoại (390 × 844, có cảm ứng) và cửa sổ cỡ laptop (1366 × 768). Không có khóa Stripe, khóa trợ lý hay khóa thư.
- **Chưa thử:** điện thoại thật, trang trên mạng, thẻ Stripe, trợ lý có khóa. Nhóm phải tập những phần này trước.
- Giờ trong bảng là giờ đề nghị để nói cho kịp, chưa đo với người thật. Tập ít nhất hai lần và sửa lại.

## Chuẩn bị

### 1. Chọn nơi chạy

| | Máy cá nhân (nên chọn) | Trang trên mạng |
| --- | --- | --- |
| Tài khoản demo | Lệnh `tori.demo` tạo sẵn 4 tài khoản [`backend/tori/demo.py:59`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/demo.py#L59) | Tệp Docker của máy chủ không truyền mật khẩu demo, nên lệnh nạp **không** tạo các tài khoản này. Hỏi nhóm dùng tài khoản nào |
| Tiền mặt | Bật sẵn trong `.env.example` [`.env.example:11`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/.env.example#L11) | Mặc định tắt [`compose.prod.yaml:72`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/compose.prod.yaml#L72). Hỏi nhóm đã bật chưa |
| Điện thoại | Điện thoại Android nối cáp USB | Điện thoại nào cũng mở được |
| Mạng | Không cần Internet cho câu chuyện này | Cần |

### 2. Nạp dữ liệu (máy cá nhân)

Chạy cửa hàng theo [README](../../README.md). Sau đó, trong `backend/`, **trước khi** tự đặt đơn nào:

```sh
uv run --locked python -m tori.demo --activity
```

Lệnh thêm 400 đơn mẫu, để trang Doanh thu có biểu đồ. Trên máy thử mất khoảng 80 giây. Chỉ dùng cho máy cá nhân hoặc trang trình diễn.

### 3. Nối điện thoại với laptop

Trang chỉ nhận thay đổi từ đúng một địa chỉ [`backend/tori/auth.py:152`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/auth.py#L152). Vì vậy **đừng** mở bằng địa chỉ Wi-Fi của laptop như `192.168…`: xem được cũng không đăng nhập được. Với điện thoại Android:

1. Bật gỡ lỗi USB, cắm cáp, chạy `adb reverse tcp:5173 tcp:5173` trên laptop.
2. Mở Chrome trên điện thoại, vào `http://localhost:5173`.

Lệnh `adb reverse` là cách [README của app Android](../../mobile/README.md) dùng. Mở bằng Chrome theo cách này **chưa thử**, hãy tập trước. iPhone thì dùng trang trên mạng.

### 4. Mở sẵn các cửa sổ

| Thiết bị | Vai trò | Mở sẵn |
| --- | --- | --- |
| Điện thoại | Khách `demo-customer@example.test` | Trang chủ, đã đăng nhập, giỏ trống |
| Laptop, cửa sổ 1 | Nhân viên `demo-staff-hcmc@example.test` | `/admin/orders` |
| Laptop, cửa sổ 2 (hồ sơ Chrome khác) | Quản trị `demo-admin@example.test` | `/admin/orders` |

Mỗi trình duyệt chỉ giữ một tài khoản, nên hai cửa sổ laptop phải là **hai hồ sơ Chrome khác nhau**. Mật khẩu do trưởng nhóm giữ, không chiếu lên màn hình.

### 5. Kiểm tra lần cuối

- Tạo mã `DEMO10`: cửa sổ quản trị, **Mã giảm giá**, nhập mã `DEMO10`, giá trị `10`, bấm **Tạo mã**, thấy "Đã tạo mã DEMO10.". Đã có từ lần tập trước thì dùng lại.
- Mũ **Giant Relay Mips**, màu Gloss Black, còn hàng ở TP. Hồ Chí Minh. Dữ liệu mẫu đặt 2 chiếc cho mỗi cửa hàng [`backend/tori/real_catalogue.py:287`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/real_catalogue.py#L287).
- Điện thoại: tắt chế độ tiết kiệm dữ liệu và "giảm chuyển động". Khi bật, trang giữ ảnh và không tự mở 3D [`frontend/src/media.tsx:109`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/frontend/src/media.tsx#L109).
- Mở trang Trek FX 2 Gen 4 một lần trên điện thoại để tải sẵn 3D.
- Đang có 3 đơn tiền mặt chưa nhận thì không đặt được đơn thứ tư [`backend/tori/checkout.py:90`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/checkout.py#L90). Hoàn tất các đơn tập trước.
- Quay sẵn một video của lần tập cuối.

## Mười phút

### Phút 0:00 – 0:45 · Mở đầu (laptop)

| Bấm | Nói |
| --- | --- |
| Chiếu trang chủ, bấm **Vào cửa hàng** | "Tori là cửa hàng xe đạp có hai chi nhánh. Khách mua trên web, nhân viên xử lý trên cùng hệ thống. Hàng và giá lấy từ trang của hãng và cửa hàng khác. Tồn kho và đơn cũ là mô phỏng." |

**Nếu hỏng:** trang chủ không chạy hiệu ứng thì mở thẳng `/bikes`.

### Phút 0:45 – 2:15 · Xem xe (điện thoại)

| Bấm | Người xem thấy | Nói |
| --- | --- | --- |
| Nút ba gạch → **Xe đạp** | "Khám phá xe đạp.", 25 xe | "Danh sách lọc theo loại, giá, cỡ, hãng, màu." |
| **Trek FX 2 Gen 4** | Giá 19.900.000 ₫, còn hàng ở từng cửa hàng | "Tồn kho đọc từ cơ sở dữ liệu, không viết cứng." |
| Chờ ảnh đổi thành 3D, kéo ngang | Xe xoay | "Ảnh hiện trước, 3D thay vào sau. Máy yếu vẫn có ảnh." |
| Bấm màu **Lava** | Ảnh và địa chỉ trang đổi | "Màu nằm trong địa chỉ trang, nên gửi link là đúng màu." |

Làm 3D **trước** rồi mới đổi màu: màu Lava chỉ có ảnh, không có mô hình 3D.

**Nếu hỏng:** 3D không hiện thì vuốt ảnh và nói: "Trang giữ ảnh khi máy không chạy được 3D." 3D hiện mà kéo khó thì bấm **Xoay 45°**.

### Phút 2:15 – 3:00 · Hỏi trợ lý (điện thoại)

| Bấm | Người xem thấy | Nói |
| --- | --- | --- |
| Con chim ở góc dưới → **Mua rồi đổi trả thế nào?** | Câu trả lời "trả được trong 7 ngày", dòng "Đã xem: …" | "Câu trả lời lấy từ nội dung cửa hàng đã viết và có ghi nguồn." |

Có khóa trợ lý thì hỏi thêm **Xe đi làm dưới 20 triệu**.

**Nếu hỏng:** thấy "Trợ lý AI đang tắt, cửa hàng trả lời bằng các câu có sẵn." là đúng thiết kế, không phải lỗi. Lúc này **chỉ** hỏi câu đổi trả. Đóng khung chat rồi đi tiếp.

### Phút 3:00 – 5:00 · Mua mũ (điện thoại)

1. Nút ba gạch → **Đồ đi xe** → **Giant Relay Mips** → **Thêm vào giỏ (không lắp đặt)**. Thấy "Đã thêm vào giỏ hàng.".
2. **Xem giỏ hàng** → **Tiếp tục thanh toán**.
3. Gõ họ tên `Khách Demo`, email `demo-customer@example.test`, điện thoại `0900000000`. Bấm **Tiếp tục**.
4. Cửa hàng **Thành phố Hồ Chí Minh** → **Có mã giảm giá?** → gõ `DEMO10` → **Kiểm tra đơn** → chọn giờ nhận đầu tiên → **Kiểm tra đơn**.
5. Thấy: giảm 119.000 ₫, tổng 1.071.000 ₫.
6. Chọn **Trả tiền mặt tại quầy khi nhận hàng** → **Đặt hàng, trả tiền khi nhận**.
7. Thấy "Đơn hàng đã được xác nhận". Để nguyên trang này.

**Nói ở bước 1:** "Thêm vào giỏ chưa giữ hàng." **Nói ở bước 5:** "Giá này được chốt trong 10 phút." **Nói ở bước 6:** "Lúc này máy chủ khóa dòng tồn kho, kiểm tra lại, rồi trừ kho trong cùng một giao dịch. Hai người mua món cuối thì chỉ một người được."

**Nếu hỏng:**

| Thấy | Làm |
| --- | --- |
| Không có lựa chọn tiền mặt | Khách chưa đăng nhập, hoặc máy chủ tắt tiền mặt. Đăng nhập lại. Không được thì chiếu video |
| "Giỏ hàng hoặc báo giá đã thay đổi." | Bấm **Kiểm tra đơn** lại từ bước 4 |
| Mũ hết hàng ở TP. Hồ Chí Minh | Chọn màu Gloss White, cùng giá |
| Mã không nhận | Bỏ mã. Tổng là 1.190.000 ₫, và các nút thu tiền ở phần sau cũng ghi số này |
| Điện thoại mất kết nối | Mở hồ sơ Chrome thứ ba trên laptop, thu hẹp cửa sổ, đăng nhập khách và làm tiếp |

### Phút 5:00 – 6:15 · Giao hàng, thu tiền (laptop, nhân viên)

1. Ô tìm: gõ `0900000000`, bấm **Tìm**, mở dòng **Khách Demo** nằm dưới ô tìm.
2. **Báo sẵn sàng**. Thấy "Sẵn sàng để nhận".
3. **Thu 1.071.000 ₫ tiền mặt** → đọc câu hỏi xác nhận → **Đã thu 1.071.000 ₫**.
4. Điện thoại: **Xem chi tiết đơn hàng**. Thấy "Đã trả".

**Nói:** "Nhân viên chỉ thao tác được với cửa hàng của mình. Gửi lại cùng một lần thu tiền thì máy chủ không ghi hai lần."

**Nếu hỏng:** tìm không ra thì dán mã đơn đầy đủ từ điện thoại vào ô tìm. Điện thoại vẫn ghi cũ thì bấm **Cập nhật trạng thái**.

### Phút 6:15 – 8:15 · Trả hàng, hoàn tiền

Điện thoại, trong trang đơn hàng:

1. Mục "Yêu cầu trả hàng": chọn **Đổi ý**, đánh dấu **Giant Relay Mips**, gõ lý do `Không hợp cỡ đầu`, bấm **Gửi yêu cầu trả hàng**.

Laptop, cửa sổ **quản trị**:

2. **Trả và đổi hàng** → khung **Khách Demo** → **Mở đơn hàng …**.
3. Lý do `Trong hạn 7 ngày` → **Duyệt**.
4. Tình trạng **Có thể bán**, vấn đề đã xác minh **Chưa sử dụng**, lý do `Hàng còn mới` → **Tiếp nhận**.
5. Lý do `Đạt kiểm tra` → **Hoàn tất trả hàng**.
6. **Đã trả lại 1.071.000 ₫** → xác nhận trong hộp thoại.
7. Điện thoại: **Cập nhật trạng thái**. Thấy "Đã trả hàng và hoàn tiền".

**Nói:** "Nhân viên nhận được hàng trả, nhưng chỉ quản trị viên duyệt và hoàn tất. Mũ đã nhập lại kho và tiền hoàn không thể vượt số đã thu."

**Nếu hỏng:** sắp hết giờ thì dừng sau bước 3 và kể phần còn lại. Không thấy mục "Yêu cầu trả hàng" nghĩa là đơn chưa ghi "Đã nhận hàng": quay lại phần thu tiền.

### Phút 8:15 – 9:15 · Nhật ký và doanh thu (laptop, quản trị)

| Bấm | Nói |
| --- | --- |
| **Nhật ký thay đổi** | "Mỗi việc vừa làm đều có người, giờ, giá trị trước và sau. Cơ sở dữ liệu chặn sửa và xóa bảng này." |
| **Doanh thu** → **6 tháng** | "Nhãn 'Có dữ liệu mẫu': phần lớn số ở đây là giả lập." |

Danh sách bộ lọc hành động của nhật ký rất dài. Các dòng mới nằm ngay dưới nút **Lọc**.

**Nếu hỏng:** biểu đồ trống nghĩa là chưa chạy `--activity`. Chỉ chiếu nhật ký.

### Phút 9:15 – 10:00 · Kết

Nói: "Phần khó nhất là giữ cho tồn kho, tiền và lịch hẹn luôn khớp nhau khi nhiều người thao tác cùng lúc. Giới hạn hiện nay: một máy chủ, thanh toán chỉ ở chế độ thử, giao hàng là mô phỏng. Mời thầy cô đặt câu hỏi."

## Khi cả buổi gặp sự cố

1. Trang trắng: tải lại **một** lần. Máy chủ mất thì trong khi một người khởi động lại, người khác nói bằng [trang từng module](03-tung-module.md).
2. Mất mạng khi dùng trang trên mạng: chuyển sang bản máy cá nhân.
3. Cả hai hỏng: chiếu video.

Đơn trong câu chuyện kết thúc bằng trả hàng, nên mũ về lại kho và có thể tập nhiều lần.

## Nếu thầy cô muốn xem thêm

| Muốn xem | Bấm |
| --- | --- |
| Phân quyền | Cửa sổ nhân viên, mở `/admin/revenue`: "Bạn không có quyền truy cập" |
| Tra cỡ | `/fit`, giữ Giant Defy Advanced 2, chiều cao `170`, **Tra cỡ xe**: cỡ S, 166–174 cm |
| Tồn kho theo lô | Cửa sổ nhân viên → **Kho hàng** |
| Ráp thử phụ kiện | `/bench` |
| Hai người giành món cuối | Mở test [`backend/tests/test_class_load.py:85`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tests/test_class_load.py#L85) |
