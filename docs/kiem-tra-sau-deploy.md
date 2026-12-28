# Kịch bản kiểm tra sau khi deploy (Smoke Test)

Áp dụng sau mỗi lần deploy bản mới từ `main` lên môi trường chạy thật.
Chạy đủ trên **2 thiết bị**: máy tính (Windows / trình duyệt desktop) và điện thoại (mobile), sau đó dán kết quả vào Issue theo mẫu ở cuối tệp.

## Thông tin phiên kiểm tra
- Địa chỉ kiểm tra: `https://18-142-200-120.sslip.io` (hoặc tên miền hiện tại)
- Bản hiện tại đã bật thanh toán thử bằng thẻ Stripe (chỉ dùng thẻ thử `4242 4242 4242 4242`, ngày hết hạn bất kỳ trong tương lai, CVC bất kỳ — không dùng thẻ thật). Các tính năng có thể chưa bật ở từng đợt deploy (trả tiền mặt, gửi mail, đăng nhập Google/Facebook, trợ lý AI) cần đối chiếu theo ghi chú deploy hiện tại hoặc hỏi người phụ trách deploy. Ghi rõ từng cách thanh toán bật hay tắt trong báo cáo. Chỉ ghi **Chưa áp dụng (N/A)** nếu tính năng đó được chủ động tắt. Nếu một cách phải bật mà không thấy hoặc không dùng được, ghi **Lỗi**.

---

## Phần A — Kiểm tra luồng khách hàng (bắt buộc mọi lần deploy)

### 1. Trang chủ, HTTPS, ngôn ngữ và giao diện
- [ ] Mở địa chỉ bằng `http://...` → tự động chuyển sang `https://...`, trình duyệt báo chứng chỉ hợp lệ.
- [ ] Trang hiển thị rõ thông báo đây là **đồ án** và **thanh toán ở chế độ thử**.
- [ ] Chuyển ngôn ngữ **VI / EN** → chữ trên thanh điều hướng, nội dung chính và nhãn nút đổi đồng bộ, không vỡ bố cục.
- [ ] Chuyển giao diện **Sáng / Tối** → chữ, nền, viền và biểu tượng đủ độ tương phản, không bị tàng hình hoặc chói.

### 2. Danh sách xe, bộ lọc và trang chi tiết
- [ ] Mở danh sách xe → tải đủ sản phẩm, ảnh hiển thị đúng (không lỗi ảnh vỡ).
- [ ] Thử ít nhất 2 tiêu chí lọc (loại xe, mức giá, trạng thái...) → kết quả cập nhật đúng, xóa lọc quay lại danh sách đầy đủ.
- [ ] Mở trang chi tiết 1 mẫu xe → xem thông số, ảnh, giá.
- [ ] Chọn **cỡ xe (size)** → trạng thái chọn hiển thị rõ, tồn kho/nút thêm vào giỏ cập nhật theo cỡ đã chọn.

### 3. Giỏ hàng và bước thanh toán
- [ ] Nhấn **Thêm vào giỏ** → số lượng giỏ hàng tăng, mở giỏ thấy đúng xe, cỡ và đơn giá.
- [ ] Tăng/giảm số lượng hoặc xóa sản phẩm trong giỏ → tổng tiền tính lại chính xác.
- [ ] Đi tới bước **Thanh toán**:
  - Nếu không có cách thanh toán nào cần bật, trang phải báo rõ lý do không thể thanh toán, không tải mãi, không báo lỗi khó hiểu và không trắng trang.
  - Nếu phải bật trả thẻ, đặt đơn thử và trả toàn bộ bằng [thẻ thử Stripe trong kịch bản demo](kich-ban-demo.md#người-3-khách-mua-hàng-400600-cửa-sổ-b). Không dùng thẻ thật. Trả tiền mặt, đặt cọc hoặc chỉ thấy mã đơn đều không tính là đạt mục trả thẻ. Trang kết quả phải hiện cả **Đơn hàng đã được xác nhận** và **Đã trả**. Nếu đơn đang chờ xác nhận hoặc hệ thống đang kiểm tra thanh toán, ghi riêng là **Chờ xác nhận**, không ghi **Đạt** và không thanh toán lại cho đơn đó.
  - Nếu phải bật trả tiền mặt, đăng nhập tài khoản khách đã xác nhận email, chỉ mua phụ kiện và chọn nhận tại cửa hàng (xem thêm ghi chú dự phòng trong [kịch bản demo](kich-ban-demo.md#người-3-khách-mua-hàng-400600-cửa-sổ-b)). Khách vãng lai chưa đăng nhập sẽ chỉ thấy câu *"Hãy đăng nhập nếu bạn muốn trả tiền khi nhận hàng."* nên đừng ghi **Lỗi** khi thử không đăng nhập. Khi đã đủ điều kiện, đặt một đơn thử riêng rồi kiểm tra đơn đã được xác nhận và số tiền còn phải trả khi nhận hàng.

### 4. Các công cụ hỗ trợ mua xe
- [ ] **Tìm cỡ (Size finder):** nhập chiều cao/thông số → trả về cỡ gợi ý hợp lý, có thể chuyển tiếp sang xem xe.
- [ ] **So sánh hai xe:** chọn 2 mẫu xe → bảng so sánh hiển thị đủ thông số, dễ đọc trên cả màn hình điện thoại (không bị tràn/cắt mất cột).
- [ ] **Ráp thử (Configurator / 3D):** tải được giao diện ráp thử, đổi được ít nhất 2 tùy chọn (màu/phụ kiện/cấu hình), khung xem cập nhật ổn định và ghi chú tốc độ tải trên điện thoại.

---

## Phần B — Tài khoản và quản trị (chạy theo tính năng đã bật)

### 5. Đăng nhập / Đăng xuất
- [ ] Đăng nhập bằng tài khoản thường (email/mật khẩu) → vào được trang tài khoản, giữ phiên khi tải lại trang (`F5`), đăng xuất sạch phiên.
- [ ] *(Khi đã bật)* Đăng nhập bằng Google / Facebook.

### 6. Khu vực quản trị (`/admin`)
Tài khoản và mật khẩu thử (khách, nhân viên, quản trị) trên trang công khai do trưởng nhóm giữ và cấp riêng khi kiểm tra — tuyệt đối không ghi vào tệp này hay vào Issue.
- [ ] Tài khoản khách thường truy cập `/admin` → bị chặn đúng quyền.
- [ ] Đăng nhập tài khoản quản trị/nhân viên → mở được màn hình quản trị, xem được danh sách đơn hàng/dịch vụ, không báo lỗi console hay trắng trang.

---

## Phần C — Ghi nhận lỗi, độ chậm và trải nghiệm
Chỉ dùng thông tin khách hàng và liên hệ giả cho đơn thử. Với mỗi lỗi, ghi thiết bị, trình duyệt và cách lặp lại. Trước khi đăng ảnh lên Issue công khai, cắt bỏ hoặc che dữ liệu cá nhân (họ tên, địa chỉ, số điện thoại, email), liên kết riêng tư, mã đơn và thông tin thanh toán. Nếu không thể chia sẻ ảnh an toàn, chỉ mô tả cách lặp lại bằng chữ và bỏ các thông tin nhạy cảm đó.
- **Lỗi chức năng:** bấm không phản hồi, lỗi 4xx/5xx, trắng trang, sai số liệu.
- **Độ chậm:** màn hình hoặc mô hình 3D tải lâu bất thường, giật/lag trên điện thoại.
- **Khó hiểu / giao diện:** chữ bị cắt, nút khó bấm trên màn hình nhỏ, thông báo lỗi chưa rõ ý, dịch sót VI/EN.

---

## Mẫu báo cáo dán vào Issue mỗi lần deploy

```markdown
### Kết quả kiểm tra sau deploy — commit `<mã-commit>` (`YYYY-MM-DD HH:mm`)
- **Địa chỉ:** `https://...`
- **Cách thanh toán dự kiến cho bản này:** thẻ (bật / tắt), tiền mặt (bật / tắt), cách khác (ghi tên và trạng thái).
- **Thiết bị đã thử:**
  - Desktop: Windows (trình duyệt ...)
  - Mobile: iOS / Android (trình duyệt ...)

| Hạng mục | Windows (Desktop) | Điện thoại (Mobile) | Ghi chú |
| --- | --- | --- | --- |
| 1. Trang chủ, HTTPS, VI/EN, Sáng/Tối | Đạt / Lỗi | Đạt / Lỗi | |
| 2. Danh sách xe, lọc, chi tiết, chọn cỡ | Đạt / Lỗi | Đạt / Lỗi | |
| 3. Giỏ hàng & bước thanh toán | Đạt / Lỗi | Đạt / Lỗi | |
| 3a. Trả toàn bộ bằng thẻ thử | Đạt / Lỗi / Chờ xác nhận / N/A | Đạt / Lỗi / Chờ xác nhận / N/A | Chỉ ghi trạng thái đơn và thanh toán, không ghi mã đơn |
| 3b. Đặt đơn trả tiền mặt | Đạt / Lỗi / N/A | Đạt / Lỗi / N/A | |
| 4. Tìm cỡ, so sánh 2 xe, ráp thử | Đạt / Lỗi | Đạt / Lỗi | |
| 5. Đăng nhập & tài khoản | Đạt / Lỗi / N/A | Đạt / Lỗi / N/A | |
| 6. Khu vực quản trị (`/admin`) | Đạt / Lỗi / N/A | Đạt / Lỗi / N/A | |

#### Chỗ lỗi, chậm hoặc khó hiểu
1. **[Thiết bị - Mục số]** Mô tả ngắn vấn đề + cách lặp lại.
   *(Không bắt buộc: chỉ đính kèm ảnh đã cắt hoặc che thông tin nếu có thể chia sẻ an toàn.)*
```
