DONE

# Chuẩn bị bảo vệ đồ án Tori

Ngày 26/12/2026, đọc từ `origin/main` tại commit `dd418bc`. Không sửa code, không mở PR, không deploy.

## Có gì

| Tệp | Nội dung |
| --- | --- |
| [docs/bao-ve/01-lo-trinh-demo.md](docs/bao-ve/01-lo-trinh-demo.md) | Lộ trình 10 phút với một điện thoại và một laptop: chuẩn bị, từng cú bấm, câu nói, cách xử lý khi hỏng |
| [docs/bao-ve/02-60-cau-hoi.md](docs/bao-ve/02-60-cau-hoi.md) | 60 câu hỏi, câu trả lời ngắn, tệp và số dòng, điểm yếu và bước tiếp |
| [docs/bao-ve/03-tung-module.md](docs/bao-ve/03-tung-module.md) | 24 module: làm gì, bảng, đường dẫn, quy tắc đáng kể nhất, giới hạn |

## Đã kiểm tra thế nào

- Chạy cửa hàng trên máy tạm với PostgreSQL 16 và dữ liệu mẫu. Câu chuyện mua, thu tiền, trả, hoàn tiền được bấm tự động từ đầu đến cuối bằng Chromium, một cửa sổ cỡ điện thoại và hai cửa sổ laptop: 8 trên 8 chặng đạt. Các bước xem xe, 3D, trợ lý, nhật ký, doanh thu được bấm riêng, cũng đạt.
- Chạy 157 test máy chủ được chọn (tranh chấp, tiền mặt, điểm, tính tiền) và 178 test đơn vị giao diện: đều đạt. **Không** chạy toàn bộ test máy chủ, test trình duyệt hay test Android.
- Script tra từng số dòng từ chữ có thật trong tệp, và so tên bảng, đường dẫn API với code. Máy chỉ kiểm tra được chỗ trích dẫn tồn tại; phần giải thích là đọc code rồi viết.

## Nhóm phải tự làm trước buổi bảo vệ

1. Tập trên **điện thoại thật**. Cách nối cáp với Chrome (`adb reverse`) chưa thử.
2. Quyết định chạy ở máy cá nhân hay trang trên mạng. Theo cấu hình trong repo, trang trên mạng không tự tạo tài khoản demo và mặc định tắt tiền mặt; tình trạng thật của nó chưa kiểm tra.
3. Thử một đơn bằng thẻ thử Stripe và một câu hỏi với trợ lý có khóa.
4. Bấm giờ khi nói thật. Giờ trong lộ trình là đề nghị.
5. Tự xác nhận các câu "vì sao chọn". Code không ghi lý do.
6. Câu hỏi về bảo mật còn thiếu gì, kết quả thử Android trên máy thật: hỏi nhóm.

## Điều phát hiện, nên biết trước khi bị hỏi

- Bảng `product_media` chưa có chỗ nào trong code thêm dòng. Vì vậy nút 3D ở trang xe trong app Android và điểm bấm trên xe chưa hiện với dữ liệu mẫu. 3D trên web không bị ảnh hưởng.
- Máy chủ có luồng tồn kho trực tiếp `/api/stock/events`, web và app chưa dùng.
- Tồn đầu kỳ của dữ liệu mẫu không có trong sổ kho.
- Màu Lava của Trek FX 2 chỉ có ảnh, nên trong demo phải xoay 3D trước khi đổi màu.
- `main` không có `AGENTS.md` hay `CLAUDE.md`; đã theo `README.md` và `CONTRIBUTING.md`.

Số dòng sẽ lệch khi code đổi. Trước buổi bảo vệ, mở lại các dòng định chiếu.
