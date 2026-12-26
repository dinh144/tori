# Đọc trước: 12 điều phải nhớ

In trang này ra một tờ A4. Từ khó và dòng code: xem [bộ câu hỏi](02-60-cau-hoi.md). Số trong ngoặc là số câu.

1. **Tori là gì.** Cửa hàng xe đạp hai chi nhánh, web hai ngôn ngữ, có app Android. Khách mua, nhân viên xử lý, trên cùng một hệ thống. (1)
2. **Dựng bằng gì.** Python FastAPI, PostgreSQL, React. Một máy chủ, một cơ sở dữ liệu, hai tiến trình nền. (1, 6)
3. **Đặt đơn là một giao dịch.** Đơn, kho, giờ nhận, điểm và khoản thanh toán: ghi xong hết, hoặc không ghi gì. (14, 15)
4. **Hai người, một chiếc xe.** Máy chủ khóa dòng tồn kho. Người sau chờ, đọc lại, thấy hết, nhận lỗi. Bỏ khóa đi thì test báo đỏ. (62, 64)
5. **Bấm hai lần, một đơn.** Mỗi lần đặt có một khóa chống trùng. Mất mạng rồi bấm lại vẫn chỉ có một đơn. (17)
6. **Tiền hoàn không vượt tiền thu.** Code khóa khoản thu, cộng các lần hoàn trước, rồi mới cho phần còn lại. Điểm yếu: luật này chưa có trong cơ sở dữ liệu. (63)
7. **Đơn cũ không đổi.** Đơn chép lại tên và giá lúc mua. Tiền lưu bằng số nguyên. (11, 12)
8. **Trợ lý chỉ viết, không quyết định.** Code tìm dữ liệu trước và kiểm tra từng câu sau. Nó vẫn sai: lọt 41 trong 120 câu sai. Nó không trả tiền hay hoàn tiền được. (51, 52, 53)
9. **Cái gì thật, cái gì giả.** Xe và giá lấy từ hãng. Tồn kho, đơn cũ, giao hàng là mô phỏng. Thẻ và chuyển khoản chỉ ở chế độ thử. (59, 32)
10. **Test.** 3.037 test máy chủ chạy với PostgreSQL thật, 191 test giao diện: ngày 26/12 đều đạt. Thêm 79 tệp test trình duyệt. (35, 36)
11. **Giới hạn lớn nhất.** Một máy chủ. Máy thử trả khoảng 100 yêu cầu mỗi giây. 10.000 người vào cùng lúc thì API nghẽn trước. Máy chủ thật chưa đo. (69)
12. **Nói thật về người và AI.** Git có 220 commit đứng tên Claude, một công cụ AI. Mỗi người chỉ nhận phần mình làm và giải thích được. (65, 66)

**Không biết thì nói:** "Em chưa chắc, để em mở code xem." Rồi mở đúng câu trong bộ câu hỏi. Đừng đoán con số.

**Ba câu đừng nói:** "an toàn tuyệt đối", "AI không bao giờ sai", "chịu được bao nhiêu người cũng được".

**Lúc demo:** xoay 3D trước, đổi màu sau. Rời trang xe rồi mới hỏi trợ lý. Mất mạng thì nối lại và bấm đúng nút đó lần nữa. Xem [lộ trình](01-lo-trinh-demo.md).
