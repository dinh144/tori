DONE

# Kiểm tra tài liệu bảo vệ

Ngày 26/12/2026. Đọc `docs/bao-ve/` trên nhánh `cloud-report-1226-defence`, so với code mới nhất: `dinh144/repair-pay-0103`, commit `23db2cf`. Bản đã sửa nằm trên nhánh **`claude/defence-docs-0104`**, chỉ có tệp trong `docs/bao-ve/`. Không sửa code, không mở PR, không gộp, không triển khai, không chạm trang thật.

## Kết quả: 60 câu trả lời

| Kết quả | Số câu | Câu nào |
| --- | --- | --- |
| Sai với code mới | 6 | 7, 13, 24, 36, 47, 51 |
| Dòng code nêu ra không chứng minh điều được nói | 1 | 50 |
| Không trả lời, chỉ ghi "hỏi nhóm" | 1 | 34 |
| Đúng nhưng thiếu, hoặc chưa nói rõ điểm yếu | 13 | 5, 6, 10, 11, 17, 20, 26, 32, 33, 39, 45, 55, 57 |
| Ý chính đúng, chỉ sửa câu chữ và số dòng | 39 | còn lại |

Sáu câu sai:

- **7:** ghi 102 bảng. Đúng là 111.
- **13:** ghi 67 migration. Đúng là 76.
- **36:** số test đã cũ. Đúng là 107 tệp test máy chủ, 28 tệp và 191 test giao diện, 79 tệp test trình duyệt.
- **24:** ghi đơn thẻ giữ hàng "tối đa 30 phút". Đơn bị đánh dấu cần người xem giữ lâu hơn.
- **47:** ghi mọi mô hình 3D theo mét. Bốn mô hình không theo cỡ thật.
- **51:** ghi trợ lý có ba bước. Nay có bốn, thêm bước nhân viên dạy lại.

Câu 7, 13, 36, 51 đúng với `main` nhưng cũ so với code mới. Câu 24 và 47 sai với cả hai.

Điểm yếu đáng chú ý nhất từng bị thiếu (câu 20): luật "tiền hoàn không vượt tiền thu" chỉ nằm trong code. Cơ sở dữ liệu chưa có ràng buộc.

Trang 24 module: sửa một giới hạn sai (ghi chưa có bán tại quầy, nay đã có), một giới hạn thanh toán đã cũ và một câu triển khai chưa chính xác. Thêm dòng "Mới" cho 9 module.

## Lộ trình demo

Chạy cả lộ trình trên bản ở máy cá nhân, có dữ liệu mẫu, không khóa dịch vụ. Lần chạy trọn cuối cùng: mọi bước đạt, máy bấm hết 25 giây.

- **Một bước hỏng:** hỏi trợ lý ngay ở trang xe. Ở đó không có câu gợi ý "Mua rồi đổi trả thế nào?". Đã dời sang trang Đồ đi xe.
- **Dễ bấm nhầm:** trang trả hàng có nhiều khung "Khách demo …". Đã ghi cách tìm đúng khung.
- **Dễ mất thời gian:** cuộn qua 25 xe. Đã thêm bước lọc **Thành phố**.
- Lệnh nạp dữ liệu mất 2 phút 46 giây, không phải 80 giây.
- Mỗi phần có cách làm khi mất mạng. Đã thử ngắt mạng lúc bấm **Đặt hàng** rồi bấm lại: chỉ có một đơn.

## Đã chạy

- Toàn bộ test máy chủ: 3.037 đạt. Test đơn vị giao diện: 191 đạt.
- Cố ý làm hỏng code trên một bản sao: bỏ khóa tồn kho thì test hai người mua báo đỏ. Bỏ giới hạn hoàn tiền thì hai test báo đỏ. Kết quả ở câu 64.
- Đo tải trên máy thử 4 nhân: khoảng 100 yêu cầu mỗi giây. Đây không phải số của máy chủ thật. Kết quả ở câu 69.

## Chưa kiểm tra

- Điện thoại thật, cáp USB (`adb reverse`) với Chrome, trang trên mạng.
- Stripe, SePay, trợ lý có khóa, thư, đăng nhập Google và Facebook.
- Test trình duyệt và test Android trong repo. App Android chưa được mở.
- Thời gian với người thật. Cột "Tay" trong lộ trình là ước tính.
- Trang 24 module: đã xem code ở các chỗ được dẫn, chưa thử từng tính năng.
- Kết quả 240 câu của trợ lý lấy từ README, chưa đo lại.

## Nhóm phải làm

1. Chốt bản sẽ trình diễn. Nhiều phần trong tài liệu chỉ có ở nhánh `dinh144/repair-pay-0103`, chưa có ở `main`.
2. Mỗi người điền phần mình trong `CONTRIBUTORS.md`. Năm người còn trống. Câu 65 chỉ ghi điều Git cho thấy.
3. Xác nhận NguyenMTue và NguyenMinhTue có phải một người, và hi144 là ai.
4. Chuẩn bị câu 66 về việc dùng AI. Git có 220 commit đứng tên Claude.
5. Tập trên điện thoại thật, bấm giờ hai lần, quay video dự phòng.
