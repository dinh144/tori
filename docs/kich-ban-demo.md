# Kịch bản trình diễn Tori (12 phút, 6 người)

Mỗi người hai phút. Một câu chuyện chạy xuyên suốt: khách chọn xe, mua một chiếc mũ, cửa hàng giao mũ và thu tiền, khách trả lại, cửa hàng hoàn tiền, quản trị viên xem sổ.

Các bước dưới đây đã được bấm thử trên bản chạy ở máy cá nhân, không có khóa dịch vụ nào, ngày 26/12/2026. Phần ghi **chưa thử** thì phải tập trước trên trang sẽ trình diễn.

## Chuẩn bị (làm trước 30 phút)

1. Chạy cửa hàng theo [README](../README.md). Muốn có sẵn đơn cũ và biểu đồ doanh thu, chạy thêm hai lệnh sau trong `backend/`, **trước khi** tự đặt đơn nào. Lệnh đầu mất một đến ba phút. Lệnh thứ hai chỉ dùng ở máy cá nhân, không dùng cho trang công khai.

   ```sh
   uv run --locked python -m tori.demo --activity
   uv run --locked python -m tori.demo --desk-samples --local-only
   ```

2. Mở bốn cửa sổ trình duyệt **tách nhau** (bốn hồ sơ Chrome, hoặc bốn trình duyệt), vì mỗi trình duyệt chỉ giữ một tài khoản. Mật khẩu ở máy cá nhân là ba giá trị `TORI_DEMO_…_PASSWORD` trong tệp `.env`; mật khẩu của trang công khai do trưởng nhóm giữ. Không ghi vào tài liệu hay màn hình chiếu.

   | Cửa sổ | Vai trò | Tài khoản |
   | --- | --- | --- |
   | A | Khách vãng lai | không đăng nhập |
   | B | Khách hàng | `demo-customer@example.test` |
   | C | Nhân viên TP. Hồ Chí Minh | `demo-staff-hcmc@example.test` |
   | D | Quản trị viên | `demo-admin@example.test` |

3. Ở cửa sổ D, mở `/admin` → **Mã giảm giá**. Ở khung "Tạo mã giảm giá mới", nhập mã `DEMO10`, giá trị `10`, bấm **Tạo mã**. Thấy "Đã tạo mã DEMO10." là được. Mã đã có từ lần tập trước và ghi "Đang hoạt động" thì dùng lại.
4. Giỏ hàng ở cửa sổ B phải trống. Mũ **Giant Relay Mips**, màu Gloss Black, phải còn hàng ở TP. Hồ Chí Minh.
5. Ở cửa sổ A, mở sẵn trang Trek FX 2 Gen 4 một lần để mô hình 3D tải xong. Lần đầu có thể mất vài giây.
6. Phóng to trình duyệt 110–125% cho người ngồi xa. Tắt thông báo trên máy.

## Người 1: vào cửa hàng, xem xe (0:00–2:00, cửa sổ A)

| Bấm | Người xem thấy |
| --- | --- |
| Mở trang chủ, chờ phim chạy vài giây, bấm **Vào cửa hàng** | Trang "Khám phá xe đạp." với 25 xe đứng trên một bánh xe lớn |
| Bấm **Thành phố** trên vành bánh | Danh sách còn 3 xe |
| Bấm **Trek FX 2 Gen 4** | Giá 19.900.000 ₫, tồn kho từng cửa hàng |
| Chờ xe chuyển sang 3D, kéo chuột ngang qua xe | Xe xoay theo tay |
| Bấm màu **Lava** | Ảnh, tên màu và địa chỉ trang đổi theo |
| Bấm **So với xe khác**, ô "Xe 2" chọn **Giant Escape Disc 2**, bật **Chỉ hiện điểm khác** | Bảng chỉ còn các dòng khác nhau |

Dự phòng: 3D không tải được thì trang vẫn giữ ảnh. Bấm các ảnh nhỏ bên phải hoặc **Xoay 45°** rồi nói tiếp.

## Người 2: chọn cỡ và hỏi trợ lý (2:00–4:00, cửa sổ A)

| Bấm | Người xem thấy |
| --- | --- |
| Mở `/fit`, giữ mẫu Giant Defy Advanced 2, nhập chiều cao `170`, bấm **Tra cỡ xe** | Vòng tròn ghi "Cỡ của bạn" và chữ **S**, khoảng 166–174 cm, có liên kết tới bảng của hãng |
| Bấm con chim ở góc phải dưới | Khung "Trợ lý AI của Tori" |
| Bấm câu gợi ý **Mua rồi đổi trả thế nào?** | Câu trả lời: trả trong 7 ngày, và dòng "Đã xem: …" cho biết lấy từ đâu |

Có khóa trợ lý (**chưa thử** ở máy cá nhân): hỏi thêm **Xe đi làm dưới 20 triệu** để thấy trợ lý đọc giá và tồn kho thật. Nói rõ: mỗi câu được đối chiếu với dữ liệu cửa hàng trước khi hiện ra.

Dự phòng, khi trợ lý tắt hoặc hết hạn mức: khung chat tự ghi "Trợ lý AI đang tắt, cửa hàng trả lời bằng các câu có sẵn." Câu hỏi về đổi trả vẫn có câu trả lời. **Đừng** hỏi "Xe đi làm dưới 20 triệu" lúc này, vì sẽ hiện "Chưa có câu nào khớp với câu hỏi này". Giới thiệu bộ lọc xe thay vào đó.

## Người 3: khách mua hàng (4:00–6:00, cửa sổ B)

1. Bấm **Đồ đi xe** → **Giant Relay Mips** → **Thêm vào giỏ (không lắp đặt)**. Hiện "Đã thêm vào giỏ hàng."
2. Bấm **Giỏ hàng** ở đầu trang, bấm **Xem giỏ hàng** ở cuối ngăn vừa mở, rồi **Tiếp tục thanh toán**.
3. Nhập họ tên `Khách Demo`, email `demo-customer@example.test`, điện thoại `0900000000`. Phải tự gõ cả email, trang không điền sẵn. Bấm **Tiếp tục**.
4. Chọn cửa hàng **Thành phố Hồ Chí Minh**. Bấm **Có mã giảm giá?**, nhập `DEMO10`. Bấm **Kiểm tra đơn**, chọn giờ nhận hàng đầu tiên, bấm **Kiểm tra đơn** lần nữa.
5. Người xem thấy: giảm 119.000 ₫, tổng thanh toán 1.071.000 ₫.
6. Chọn **Trả tiền mặt tại quầy khi nhận hàng**, bấm **Đặt hàng, trả tiền khi nhận**.
7. Người xem thấy: "Đơn hàng đã được xác nhận", số tiền phải trả và hạn đến nhận. Để nguyên trang này cho Người 5.

Muốn trình diễn thẻ (Stripe chế độ thử, **chưa thử** ở máy cá nhân): ở bước 6 giữ "Trả bằng thẻ ngay bây giờ", dùng thẻ thử `4242 4242 4242 4242`, hạn bất kỳ trong tương lai, CVC ba số bất kỳ. Không bao giờ nhập thẻ thật. Đơn trả bằng thẻ thì Người 4 không thu tiền mặt, và tiền hoàn ở phần Người 5 trở về thẻ, nên các nút ở hai phần đó khác bảng dưới. Vì vậy câu chuyện chính dùng tiền mặt.

Dự phòng:

- Stripe tắt: trang ghi "Thanh toán bằng thẻ hiện chưa sẵn sàng." Chọn tiền mặt như bước 6.
- Không thấy lựa chọn tiền mặt: máy chủ chưa đặt `TORI_CASH_ENABLED=1` (mẫu của máy chủ thật đang để `0`), hoặc khách chưa đăng nhập. Phải kiểm tra việc này ở phần chuẩn bị. Không có cả thẻ lẫn tiền mặt thì không đặt được đơn.
- Thư xác nhận không tới: không sao, mọi thông tin đều nằm ở trang đơn hàng. Đừng trình diễn đăng ký tài khoản mới khi thư tắt, vì phải bấm liên kết trong thư.

## Người 4: nhân viên giao hàng và thu tiền (6:00–8:00, cửa sổ C)

1. Mở `/admin/orders`. Gõ `0900000000` vào ô tìm, bấm **Tìm**.
2. Bấm dòng có tên **Khách Demo** nằm **dưới** ô tìm. Các liên kết phía trên là yêu cầu bảo hành của đơn khác.
3. Bấm **Báo sẵn sàng**. Trạng thái đổi thành "Sẵn sàng để nhận".
4. Bấm **Thu 1.071.000 ₫ tiền mặt**, đọc to câu hỏi xác nhận, bấm **Đã thu 1.071.000 ₫** trong hộp thoại.
5. Người xem thấy: "Đã thu 1.071.000 ₫ tiền mặt." và món hàng "Đã nhận hàng".

Nói thêm: nhân viên chỉ thấy cửa hàng của mình, và không có menu Doanh thu hay Người dùng.

Dự phòng: tìm không ra thì sao chép mã đơn ở cửa sổ B và dán vào ô tìm. Trang **Hàng chờ nhận tại cửa hàng** chỉ hiện đơn hẹn hôm nay, nên trình diễn buổi chiều muộn có thể không thấy đơn vừa đặt.

## Người 5: trả hàng và hoàn tiền (8:00–10:00, cửa sổ B rồi D)

Cửa sổ B, khách gửi yêu cầu:

1. Bấm **Xem chi tiết đơn hàng**, rồi tải lại trang. Hiện mục "Yêu cầu trả hàng".
2. Chọn loại **Đổi ý**, đánh dấu ô **Giant Relay Mips**, nhập lý do `Không hợp cỡ đầu`, bấm **Gửi yêu cầu trả hàng**.

Cửa sổ D, quản trị viên xử lý (nhân viên không duyệt được, đó là chủ ý):

3. Mở **Trả và đổi hàng**, tìm khung **Khách Demo**, bấm **Mở đơn hàng …**.
4. Nhập lý do `Trong hạn 7 ngày`, bấm **Duyệt**.
5. Tình trạng chọn **Có thể bán**, vấn đề đã xác minh chọn **Chưa sử dụng**, nhập lý do `Hàng còn mới`, bấm **Tiếp nhận**.
6. Nhập lý do `Đạt kiểm tra`, bấm **Hoàn tất trả hàng**.
7. Bấm **Đã trả lại 1.071.000 ₫** và xác nhận.
8. Người xem thấy: "Đã hoàn tiền", mũ "Đã nhập lại kho". Tải lại cửa sổ B, khách cũng thấy "Đã hoàn tiền".

Dự phòng: sắp hết giờ thì dừng sau bước 4 và nói phần còn lại. Phần này cần đơn đã nhận ở phần Người 4; chưa có thì chuyển thẳng sang Người 6.

## Người 6: quản trị và kết thúc (10:00–12:00, cửa sổ D rồi A)

| Bấm | Người xem thấy |
| --- | --- |
| D: **Doanh thu**, chờ biểu đồ hiện, bấm **6 tháng** | Tiền đã thu, đã hoàn, theo cửa hàng và loại hàng. Nhãn "Có dữ liệu mẫu": nói rõ đây là số giả lập |
| D: **Nhật ký thay đổi** | Các việc vừa làm: báo sẵn sàng, thu tiền, duyệt, nhận lại hàng, hoàn tiền, kèm tài khoản và giờ |
| A: mở **Xe đạp**, bật nút sáng/tối trên đầu trang | Giao diện tối |
| A: đổi ngôn ngữ sang **English · USD** | "Shop bikes." và toàn bộ trang bằng tiếng Anh |

Dự phòng: giá ghi "USD pricing is unavailable." nghĩa là máy chủ chưa lấy được tỷ giá (cần Internet và `TORI_REFRESH_RATES=1`). Chỉ nói về ngôn ngữ, không nói về giá.

Câu kết gợi ý: "Đây là đồ án môn học: hàng và giá lấy từ trang của hãng, còn tồn kho, đơn cũ và giao hàng là mô phỏng, không có tiền thật."

## Còn thời gian hoặc bị hỏi thêm

- **Hỗ trợ** (B rồi C): khách mở `/support`, gõ câu hỏi, bấm **Gửi**. Nhân viên mở **Hỗ trợ**, chọn cuộc trò chuyện, bấm **Tiếp nhận**, trả lời. Khách thấy câu trả lời mà không cần tải lại.
- **Thử xe** (A, không cần tài khoản): ở trang xe bấm **Đặt lịch thử xe**, nhập số điện thoại, chọn giờ, bấm **Xác nhận giờ hẹn**.
- **Thu cũ đổi mới** (B rồi C): ở **Tài khoản**, nhập xe cũ, tình trạng, chọn ảnh, gửi. Nhân viên mở **Thu cũ đổi mới**, nhập số tiền, bấm **Gửi báo giá**.

## Khi có sự cố

1. Trang trắng hoặc báo lỗi: tải lại một lần. Vẫn lỗi thì người kế tiếp bắt đầu phần của mình, một người khác kiểm tra máy chủ.
2. Mất mạng ở phòng học: chuyển sang bản chạy ở máy cá nhân. Bản này không cần Internet cho câu chuyện chính.
3. Chuẩn bị sẵn một video quay lần tập cuối để chiếu nếu cả hai cách trên đều hỏng.

Đơn trong câu chuyện kết thúc bằng trả hàng, nên mũ quay lại kho và có thể tập nhiều lần.
