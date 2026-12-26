# Lộ trình demo 10 phút: một điện thoại, một laptop

Khách cầm **điện thoại**: xem xe, mua một chiếc mũ. Cửa hàng ngồi ở **laptop**: thu tiền, nhận lại hàng, hoàn tiền. Cuối cùng xem nhật ký.

Kịch bản 12 phút cho 6 người vẫn ở [kich-ban-demo.md](../kich-ban-demo.md). Từ khó được giải thích ở đầu [bộ câu hỏi](02-60-cau-hoi.md#từ-cần-biết).

## Đã thử đến đâu

Ngày 26/12/2026, tại commit `23db2cf` của nhánh `dinh144/repair-pay-0103`, máy bấm tự động toàn bộ lộ trình trên bản chạy ở máy cá nhân. Trình duyệt Chromium, một cửa sổ cỡ điện thoại (390 × 844) và hai cửa sổ laptop (1366 × 768). Không có khóa Stripe, khóa trợ lý hay khóa thư. Máy thử không ra được Internet.

- Mọi bước trong bảng dưới chạy được. Máy bấm liền một mạch, từ trang chủ tới doanh thu, hết 25 giây. Vậy trang không phải là chỗ chậm. Chỗ chậm là gõ chữ và chuyền máy.
- Cột "Tay" là **ước tính**: 2,5 giây mỗi lần bấm, 0,4 giây mỗi chữ trên điện thoại, 0,25 giây trên laptop, cộng thời gian cuộn và chờ. Chưa đo với người thật.
- **Chưa thử:** điện thoại thật, cáp USB, trang trên mạng, thẻ Stripe, trợ lý có khóa.

| Phần | Giờ | Tay | Nói |
| --- | --- | --- | --- |
| 1. Mở đầu | 0:00 – 0:40 | 5 giây | 15 giây |
| 2. Xem xe | 0:40 – 2:00 | 30 giây | 20 giây |
| 3. Hỏi trợ lý | 2:00 – 2:40 | 20 giây | 10 giây |
| 4. Mua mũ | 2:40 – 5:00 | 65 giây | 20 giây |
| 5. Thu tiền | 5:00 – 6:10 | 20 giây | 15 giây |
| 6. Trả hàng, hoàn tiền | 6:10 – 8:10 | 65 giây | 15 giây |
| 7. Nhật ký, doanh thu | 8:10 – 9:15 | 10 giây | 20 giây |
| 8. Kết | 9:15 – 10:00 | 0 | 20 giây |

Tổng cộng khoảng 6 phút. Bốn phút còn lại dành cho chuyền máy, chờ, và người xem đọc màn hình. Tập ít nhất hai lần có bấm giờ.

## Chuẩn bị

### 1. Chọn nơi chạy: máy cá nhân

| | Máy cá nhân (nên chọn) | Trang trên mạng |
| --- | --- | --- |
| Tài khoản demo | Lệnh `tori.demo` tạo sẵn 4 tài khoản ([`backend/tori/demo.py:59`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/demo.py#L59)) | Tệp cấu hình của máy chủ không truyền mật khẩu demo, nên không tự có các tài khoản này. Hỏi trưởng nhóm |
| Tiền mặt | Bật sẵn trong `.env.example` ([`.env.example:11`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/.env.example#L11)) | Mặc định tắt ([`compose.prod.yaml:72`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/compose.prod.yaml#L72)). Hỏi trưởng nhóm |
| Số lần đặt đơn | Không giới hạn | Mặc định 10 lần mỗi nửa giờ cho một địa chỉ mạng. Tập nhiều lần thì bị chặn |
| Internet | Không cần | Cần |

### 2. Nạp dữ liệu

Chạy cửa hàng theo [README](../../README.md). Sau đó, trong `backend/`, **trước khi** tự đặt đơn nào:

```sh
uv run --locked python -m tori.demo --activity
```

Lệnh thêm 400 đơn mẫu, để trang Doanh thu có biểu đồ. Mất từ 1 đến 3 phút (máy thử: 2 phút 46 giây). Màn hình có thể in nhiều dòng "Order confirmation dropped", đó là bình thường. Đừng chạy lệnh này trong giờ bảo vệ.

### 3. Nối điện thoại với laptop

Trang chỉ nhận thay đổi từ đúng một địa chỉ ([`backend/tori/auth.py:152`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/auth.py#L152)). Vì vậy **đừng** mở bằng địa chỉ Wi-Fi của laptop như `192.168…`. Mở như vậy thì không đăng nhập được. Với điện thoại Android:

1. Bật gỡ lỗi USB, cắm cáp. Chạy `adb reverse tcp:5173 tcp:5173` trên laptop.
2. Mở Chrome trên điện thoại, vào `http://localhost:5173`.

Đây là cách [README của app Android](../../mobile/README.md) dùng cho app. Với Chrome thì **chưa thử**, hãy tập trước. iPhone không dùng được cách này.

**Không nối được điện thoại?** Dùng hồ sơ Chrome thứ ba trên laptop. Bấm F12, rồi bấm nút hình điện thoại để có màn hình nhỏ. Lộ trình không đổi.

### 4. Mở sẵn các cửa sổ

| Thiết bị | Vai trò | Mở sẵn |
| --- | --- | --- |
| Điện thoại | Khách `demo-customer@example.test` | Trang chủ, đã đăng nhập, giỏ trống |
| Laptop, cửa sổ 1 | Nhân viên `demo-staff-hcmc@example.test` | Trang chủ ở một thẻ, `/admin/orders` ở thẻ thứ hai |
| Laptop, cửa sổ 2 (hồ sơ Chrome khác) | Quản trị `demo-admin@example.test` | `/admin/orders` |
| Laptop, cửa sổ 3 (dự phòng) | Khách, cùng tài khoản với điện thoại | Trang chủ |

Mỗi hồ sơ trình duyệt chỉ giữ một tài khoản. Mật khẩu do trưởng nhóm giữ, không chiếu lên màn hình.

### 5. Kiểm tra lần cuối

- Tạo mã `DEMO10`: cửa sổ quản trị, **Mã giảm giá**, nhập mã `DEMO10`, giá trị `10`, bấm **Tạo mã**. Thấy "Đã tạo mã DEMO10.". Đã có từ lần tập trước thì dùng lại.
- Mũ **Giant Relay Mips**, màu Gloss Black, còn hàng ở TP. Hồ Chí Minh. Dữ liệu mẫu đặt 2 chiếc cho mỗi cửa hàng.
- Điện thoại: tắt tiết kiệm dữ liệu và "giảm chuyển động". Khi bật, trang giữ ảnh và không tự mở 3D.
- Mở trang Trek FX 2 Gen 4 một lần trên điện thoại để tải sẵn 3D.
- Hoàn tất các đơn tập trước. Đang có 3 đơn tiền mặt chưa nhận thì không đặt được đơn thứ tư ([`backend/tori/checkout.py:90`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/checkout.py#L90)).
- Gõ email trên điện thoại rất chậm. Tạo phím tắt bàn phím, ví dụ gõ `dc` ra `demo-customer@example.test`.
- **Bộ dự phòng:** quay video lần tập cuối. Chụp một ảnh màn hình ở cuối mỗi phần, đặt tên `1.png` đến `8.png`. Để cả hai trên màn hình nền laptop, không để trên mạng.

## Mất mạng thì trang làm gì

Đã thử bằng cách ngắt mạng của trình duyệt:

| Đang làm | Trang hiện | Việc cần làm |
| --- | --- | --- |
| Mở trang mới | "Không tải được trang này." | Nối lại, bấm **Tải lại trang** |
| Bấm **Đặt hàng** | "Không thể hoàn tất yêu cầu. Hãy thử lại." | Nối lại, bấm đúng nút đó lần nữa. Máy thử chỉ ghi **một** đơn |
| Bấm **Cập nhật trạng thái** | "Không thể mở đơn hàng…" | Câu này dễ gây hiểu lầm: đơn vẫn còn. Nối lại rồi tải lại trang |

Điện thoại mất nối quá 20 giây: chuyển sang cửa sổ 3 trên laptop. Giỏ hàng đi theo tài khoản, nên làm tiếp được.

## Mười phút

### 1. Mở đầu · 0:00 – 0:40 · laptop, cửa sổ 1

**Bấm:** ở trang chủ, bấm **Vào cửa hàng**.

**Nói:** "Tori là cửa hàng xe đạp có hai chi nhánh. Khách mua trên web, nhân viên xử lý trên cùng hệ thống. Hàng và giá lấy từ trang của hãng và cửa hàng khác. Tồn kho và đơn cũ là mô phỏng."

**Hỏng:** trang chủ không chạy hiệu ứng thì mở thẳng `/bikes`.\
**Mất mạng:** chiếu `1.png`, nói như trên.

### 2. Xem xe · 0:40 – 2:00 · điện thoại

| Bấm | Người xem thấy | Nói |
| --- | --- | --- |
| Nút ba gạch → **Xe đạp** | "Khám phá xe đạp.", 25 xe | "Có 25 xe thật của các hãng." |
| **Thành phố** trên vành bánh | Còn 3 xe | "Lọc theo loại. Ngoài ra còn giá, cỡ, hãng, màu." |
| **Trek FX 2 Gen 4** | Giá 19.900.000 ₫, còn 4 xe cỡ S | "Tồn kho đọc từ cơ sở dữ liệu." |
| Chờ xe chuyển sang 3D, kéo ngang **trên thân xe** | Xe xoay | "Ảnh hiện trước, 3D thay vào sau." |
| Màu **Lava** | Xe đỏ, địa chỉ trang đổi | "Gửi liên kết này là đúng màu này." |

Xoay 3D **trước**, đổi màu **sau**. Màu Lava chỉ có ảnh. Bấm **Thành phố** để khỏi cuộn qua 25 xe.

**Hỏng:** 3D không hiện sau 5 giây thì đổi màu luôn và nói: "Máy không chạy được 3D thì trang giữ ảnh." Kéo khó thì bấm **Xoay 45°**.\
**Mất mạng:** trang đang mở vẫn xoay được. Không mở được trang mới thì chiếu `2.png`.

### 3. Hỏi trợ lý · 2:00 – 2:40 · điện thoại

| Bấm | Người xem thấy | Nói |
| --- | --- | --- |
| Nút ba gạch → **Đồ đi xe** | Danh sách đồ đi xe | |
| Con chim ở góc dưới → **Mua rồi đổi trả thế nào?** | "Bạn trả được trong 7 ngày…", dòng "Đã xem: …" | "Câu trả lời lấy từ nội dung cửa hàng đã viết, có ghi nguồn." |
| Dấu **×** | Về danh sách | |

**Phải rời trang xe trước khi hỏi.** Ở trang xe, con chim gợi ý ba câu về chiếc xe, không có câu đổi trả. Nếu trong khung còn câu hỏi cũ, bấm nút hình cây bút để bắt đầu lại.

Không có khóa thì khung ghi "Trợ lý AI đang tắt, cửa hàng trả lời bằng các câu có sẵn." Đó là đúng thiết kế. Lúc này **đừng** hỏi "Xe đi làm dưới 20 triệu": trang hiện khung đỏ "Chưa có câu nào khớp với câu hỏi này". Có khóa mới hỏi câu đó.

**Hỏng:** không thấy câu gợi ý thì tự gõ `Mua rồi đổi trả thế nào?`.\
**Mất mạng:** bỏ phần này, chiếu `3.png`. Phần sau không cần nó.

### 4. Mua mũ · 2:40 – 5:00 · điện thoại

1. **Giant Relay Mips** → **Thêm vào giỏ (không lắp đặt)**. Thấy "Đã thêm vào giỏ hàng.".
2. **Xem giỏ hàng** → **Tiếp tục thanh toán**.
3. Gõ họ tên `Khách Demo`, email `demo-customer@example.test`, điện thoại `0900000000`. Bấm **Tiếp tục**.
4. Ô **Cửa hàng**: chọn **Thành phố Hồ Chí Minh**. Bấm **Có mã giảm giá?**, gõ `DEMO10`, bấm **Kiểm tra đơn**.
5. Ô **Giờ nhận hàng** hiện ra. Chọn giờ đầu tiên, bấm **Kiểm tra đơn** lần nữa.
6. Thấy: giảm 119.000 ₫, tổng 1.071.000 ₫.
7. Chọn **Trả tiền mặt tại quầy khi nhận hàng** → **Đặt hàng, trả tiền khi nhận**.
8. Thấy "Đơn hàng đã được xác nhận". **Để nguyên trang này.**

**Nói ở bước 1:** "Thêm vào giỏ chưa giữ hàng." **Ở bước 6:** "Giá này được chốt trong 10 phút." **Ở bước 7:** "Lúc này máy chủ kiểm tra lại kho rồi mới trừ. Hai người mua món cuối thì chỉ một người được."

Ở bước 6 có khung đỏ "Cửa hàng hiện chưa nhận thẻ". Đó là do máy không có khóa Stripe. Cứ chọn tiền mặt.

| Hỏng | Làm |
| --- | --- |
| Không có lựa chọn tiền mặt | Khách chưa đăng nhập, hoặc máy chủ tắt tiền mặt. Đăng nhập lại |
| "Giỏ hàng hoặc báo giá đã thay đổi." | Làm lại từ bước 4 |
| Mũ hết hàng | Chọn màu Gloss White, cùng giá |
| Mã không nhận | Bỏ mã. Tổng là 1.190.000 ₫, các nút ở phần sau cũng ghi số này |

**Mất mạng:** nối lại, bấm lại đúng nút vừa bấm. Không nối được thì làm tiếp ở cửa sổ 3. Vẫn không được thì chiếu `4.png`, rồi quản trị viên mở **Trả và đổi hàng** để nói trên một yêu cầu có sẵn.

### 5. Thu tiền · 5:00 – 6:10 · laptop, nhân viên

1. Ô tìm: gõ `0900000000`, bấm **Tìm**. Mở dòng **Khách Demo trên cùng**. Các dòng dưới là đơn của lần tập trước.
2. Bấm **Báo sẵn sàng**. Thấy "Sẵn sàng để nhận".
3. Bấm **Thu 1.071.000 ₫ tiền mặt**. Đọc câu hỏi. Bấm **Đã thu 1.071.000 ₫**.
4. Điện thoại: bấm **Xem chi tiết đơn hàng**. Thấy "Đã trả".

**Nói:** "Nhân viên chỉ thao tác được với cửa hàng của mình. Thu tiền và giao hàng được ghi cùng một lúc, không thể ghi một nửa."

**Hỏng:** tìm không ra thì dán mã đơn đầy đủ từ điện thoại vào ô tìm.\
**Mất mạng:** laptop chạy cả máy chủ nên bước 1 đến 3 không bị ảnh hưởng. Bước 4 thì xem ở cửa sổ 3. Dùng trang trên mạng thì chiếu `5.png`.

### 6. Trả hàng, hoàn tiền · 6:10 – 8:10

Điện thoại, trong trang đơn hàng, cuộn xuống mục "Yêu cầu trả hàng":

1. Loại yêu cầu: chọn **Đổi ý**. Đánh dấu **Giant Relay Mips**. Gõ lý do `Không hợp cỡ đầu`. Bấm **Gửi yêu cầu trả hàng**.

Laptop, cửa sổ **quản trị**:

2. **Trả và đổi hàng** → tìm khung có tên hàng **Giant Relay Mips** → **Mở đơn hàng …**. Coi chừng: dữ liệu mẫu có các khung "Khách demo 15", "Khách demo 57". Khung của mình nằm **cuối danh sách**.
3. Lý do `Trong hạn 7 ngày` → **Duyệt**.
4. Tình trạng **Có thể bán**, vấn đề đã xác minh **Chưa sử dụng**, lý do `Hàng còn mới` → **Tiếp nhận**.
5. Lý do `Đạt kiểm tra` → **Hoàn tất trả hàng**.
6. **Đã trả lại 1.071.000 ₫** → bấm nút cùng tên trong hộp thoại. Thấy "Đã hoàn tiền".
7. Điện thoại: **Cập nhật trạng thái**. Thấy "Đã trả hàng và hoàn tiền".

**Nói:** "Nhân viên nhận được hàng trả, nhưng chỉ quản trị viên duyệt và hoàn tất. Mũ đã về lại kho. Tiền hoàn không thể vượt số đã thu."

**Hỏng:** sắp hết giờ thì dừng sau bước 3 và kể phần còn lại. Không thấy mục "Yêu cầu trả hàng" nghĩa là chưa thu tiền: quay lại phần 5.\
**Mất mạng:** bước 1 làm ở cửa sổ 3. Bước 7 bỏ qua, vì màn hình quản trị đã ghi "Đã hoàn tiền". Dùng trang trên mạng thì chiếu `6.png`.

### 7. Nhật ký và doanh thu · 8:10 – 9:15 · laptop, quản trị

| Bấm | Nói |
| --- | --- |
| **Nhật ký thay đổi** (cuộn thanh bên trái xuống nhóm Quản lý) | "Dòng đầu là lần hoàn tiền vừa rồi, có người làm và giờ. Cơ sở dữ liệu chặn sửa và xóa bảng này." |
| **Doanh thu** → **6 tháng** | "Nhãn 'Có dữ liệu mẫu': phần lớn số ở đây là giả lập." |

**Hỏng:** biểu đồ trống nghĩa là chưa chạy `--activity`. Chỉ chiếu nhật ký.\
**Mất mạng:** máy cá nhân không bị ảnh hưởng. Dùng trang trên mạng thì chiếu `7.png`.

### 8. Kết · 9:15 – 10:00

**Nói:** "Phần khó nhất là giữ cho tồn kho, tiền và lịch hẹn luôn khớp nhau khi nhiều người thao tác cùng lúc. Giới hạn hiện nay: một máy chủ, thanh toán chỉ ở chế độ thử, giao hàng là mô phỏng. Mời thầy cô đặt câu hỏi."

**Mất mạng:** phần này không cần màn hình.

## Khi cả buổi gặp sự cố

1. Trang trắng: tải lại **một** lần.
2. Máy chủ dừng: một người chạy lại theo README, mất khoảng nửa phút. Người khác nói bằng [trang 12 điều cần nhớ](00-doc-truoc.md).
3. Đang dùng trang trên mạng mà mất mạng: chuyển sang máy cá nhân.
4. Tất cả hỏng: chiếu video.

Đơn kết thúc bằng trả hàng, nên mũ về lại kho. Có thể tập nhiều lần. Đã chạy lại ba lần, số tồn vẫn là 2.

## Nếu thầy cô muốn xem thêm

Các màn hình này đã mở được trên máy thử:

| Muốn xem | Bấm |
| --- | --- |
| Phân quyền | Cửa sổ nhân viên, mở `/admin/revenue`: "Bạn không có quyền truy cập" |
| Tra cỡ | `/fit`, giữ Giant Defy Advanced 2, chiều cao `170`, **Tra cỡ xe**: cỡ S, 166–174 cm |
| Tồn kho theo lô | Cửa sổ nhân viên → **Kho hàng** |
| Bán tại quầy | Cửa sổ nhân viên → **Bán tại quầy**. Phải **Mở ca** trước |
| Dự báo bán hàng | Cửa sổ quản trị → **Dự báo bán hàng**. Nói rõ đây là trung bình 8 tuần, không phải AI |
| Ráp thử phụ kiện | `/bench` |
| Hai người giành món cuối | Mở test [`backend/tests/test_class_load.py:85`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tests/test_class_load.py#L85) |
