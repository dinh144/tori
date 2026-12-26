# 7. 25 câu thầy cô có thể hỏi

Mỗi câu trả lời đủ ngắn để nói trong nửa phút. Cột cuối là chỗ mở mã ra cho thầy cô xem. Người trả lời nên đọc đoạn mã đó trước, đừng chỉ học thuộc câu chữ.

Hỏi về lý do chọn công nghệ hoặc ai làm phần nào thì kho mã không ghi (xem [6.2](06-ly-do-va-gioi-han.md#62-không-rõ-từ-kho-mã)); nhóm phải tự trả lời.

| # | Câu hỏi | Trả lời | Mở ở đâu |
| --- | --- | --- | --- |
| 1 | Hai người cùng mua chiếc cuối cùng thì sao? | Chỉ một người mua được. Lúc đặt, API khóa dòng tồn kho theo thứ tự cố định rồi mới kiểm số còn lại; người sau thấy hết hàng. Cơ sở dữ liệu còn có ràng buộc "số giữ không vượt số đang có" làm chốt cuối. | `backend/tori/orders.py:185`, `backend/tori/models.py:384` |
| 2 | Bỏ hàng vào giỏ có giữ hàng không? | Không. Hàng chỉ được giữ khi đặt đơn. Đơn thẻ giữ tối đa 30 phút. Đơn tiền mặt trừ kho ngay. | `backend/tori/orders.py:98`, `backend/tori/orders.py:772` |
| 3 | Khách đang thanh toán mà cửa hàng đổi giá thì trả giá nào? | Báo giá được đóng băng 10 phút. Lúc đặt, API tính lại và so với báo giá; khác thì trả `quote_changed` để khách xem lại, không thu khác đi. | `backend/tori/checkout.py:1052`, `backend/tori/orders.py:623` |
| 4 | Bấm "Đặt hàng" hai lần có ra hai đơn không? | Không. Mỗi lần đặt có một khóa chống lặp. Cùng khóa, cùng nội dung thì trả lại đơn cũ; khác nội dung thì báo lỗi. | `backend/tori/orders.py:505` |
| 5 | Mất webhook của Stripe thì đơn có kẹt không? | Không. Tiến trình thanh toán tự hỏi lại Stripe về các đơn chưa ngã ngũ, mỗi đơn cách nhau ít nhất 30 giây. | `backend/tori/payments.py:528`, `backend/tori/payments.py:37` |
| 6 | Ai đó giả webhook báo đã trả tiền thì sao? | API kiểm chữ ký trước khi lưu. Sau đó tiến trình nền đọc lại Stripe, và số tiền, đơn vị tiền, mã đơn phải khớp thì mới nhận. | `backend/tori/payments.py:108`, `backend/tori/payments.py:249` |
| 7 | Có thu tiền thật không? | Không. Mã chỉ nhận khóa thử của Stripe. Tiền mặt chỉ là ghi nhận trên trang. | `backend/tori/stripe_request.py:23` |
| 8 | Có lưu số thẻ của khách không? | Không. Form thẻ là của Stripe, chạy trong khung của Stripe. Hệ thống chỉ lưu mã phiên và mã thanh toán. | `backend/tori/models.py:1089`, `frontend/Caddyfile:45` |
| 9 | Vì sao đơn tiền mặt lại bị giới hạn? | Vì hàng bị trừ kho trước khi có tiền. Khách phải xác minh email, tối đa 3 đơn chưa trả đủ và 2 chiếc cùng loại; giao tận nơi thì chỉ phụ kiện dưới 1.000.000 ₫. | `backend/tori/checkout.py:352`, `backend/tori/checkout.py:1540` |
| 10 | Khách không nhận hàng trả tiền mặt thì sao? | Vắng một lần thì giao lại được. Vắng hai lần hoặc từ chối thì kiện quay về, nhân viên nhận lại, chọn nhập kho hay cách ly, và đơn đóng. | `backend/tori/cash.py:239`, `backend/tori/cash.py:284` |
| 11 | Trả hàng của đơn đặt cọc thì hoàn về đâu? | Trừ vào khoản thẻ trước, phần còn lại trả tiền mặt. Tổng hoàn không vượt tổng đã thu. | `backend/tori/aftercare.py:159` |
| 12 | Stripe từ chối hoàn tiền thì sao? | Hệ thống gửi tối đa ba lần, rồi giữ khoản đó lại. Quản trị viên gửi lại hoặc đóng khoản để trả bằng cách khác, sau khi API hỏi lại Stripe. | `backend/tori/refunds.py:17`, `backend/tori/held_refunds.py:173` |
| 13 | Có thể hoàn hai lần cho một khoản không? | Mã được viết để tránh việc đó: mọi bên gửi tiền dùng chung khóa, mỗi lần gửi có khóa riêng, và khoản đã đóng thì không gửi nữa. Bước người trả bằng tay nằm ngoài hệ thống, nên người trả nhầm hai lần thì mã không chặn được. | `backend/tori/held_refunds.py:118`, `backend/tori/refunds.py:371` |
| 14 | Nhân viên có tự cho giá thu xe cũ cao được không? | Dưới 20.000.000 ₫ thì được, và nhật ký ghi số cũ, số mới, người làm. Từ mức đó thì quản trị viên phải duyệt, khách chưa thấy giá. | `backend/tori/after_sale.py:696`, `backend/tori/after_sale.py:717` |
| 15 | Khách không mang xe cũ tới thì sao? | Nhân viên không giao được xe mới khi chưa đánh dấu đã xem xe cũ. Họ hủy đơn tại chỗ, tiền đã trả được hẹn hoàn. | `backend/tori/trade_in_credit.py:91`, `backend/tori/after_sale.py:735` |
| 16 | Bản đồ giao hàng có phải vị trí thật không? | Không. Đó là mô phỏng, trang ghi rõ. Vị trí tính từ giờ bắt đầu và tốc độ trên đường vẽ sẵn, điểm đến là giữa phường. | `backend/tori/delivery_trips.py:123`, `frontend/src/delivery-trip.tsx:22` |
| 17 | Doanh thu tính thế nào, có phải lãi không? | Tiền đã thu của đơn được giữ, trừ khoản hoàn đã xong. Không phải lãi, vì không lưu giá nhập. Tiền hoàn tính vào ngày trả lại, không phải ngày bán. | `backend/tori/revenue.py:127`, `backend/tori/revenue.py:379` |
| 18 | Số liệu trên trang doanh thu có thật không? | Trong bản trình diễn phần lớn là đơn mẫu, trang có nhãn. Tắt "Tính cả đơn mẫu" thì chỉ còn đơn do người đặt. | `backend/tori/revenue.py:114`, `frontend/src/staff-revenue.tsx:115` |
| 19 | Ai viết đánh giá được, có đánh giá giả không? | Chỉ khách đã nhận đúng món đó. Có đánh giá mẫu để trình diễn, mang nhãn "Đánh giá mẫu" và không tính vào điểm. | `backend/tori/reviews.py:94`, `backend/tori/reviews.py:83` |
| 20 | Trợ lý có bịa giá được không? | Khó hơn, nhưng vẫn có thể sai. Mã đưa sẵn giá và tồn kho, rồi so từng câu trước khi hiện. Phép thử ghi trong tài liệu cho thấy 41 trên 120 câu sai vẫn lọt. | `backend/tori/assistant_ai.py:309`, `README.md:172` |
| 21 | Trợ lý tốn bao nhiêu, ai đó hỏi liên tục thì sao? | Trần lúc mới cài là 2 US$ một ngày và 20 US$ một tháng. Mỗi tài khoản 30 lượt một ngày, mỗi địa chỉ mạng 12 câu một phút, 200 lượt một ngày và một phần tư ngân sách ngày. | `backend/tori/assistant_budget.py:120`, `README.md:203` |
| 22 | Nhân viên cửa hàng này có xem được đơn của cửa hàng kia không? | Không. API kiểm cửa hàng ở máy chủ và trả 404, như thể đơn không tồn tại. Ẩn nút trên trang chỉ để tiện dùng. | `backend/tori/fulfilment.py:455`, `backend/tori/staff_desk.py:230` |
| 23 | Mật khẩu và phiên đăng nhập lưu thế nào? | Mật khẩu băm bằng Argon2. Phiên chỉ lưu mã băm SHA-256, sống 7 ngày. Khóa tài khoản hoặc đổi vai trò thì cơ sở dữ liệu tự thu hồi phiên. | `backend/tori/auth.py:79`, `backend/tori/auth.py:251`, `backend/migrations/versions/0002_limit_sign_in_attempts_and_revoke_stale_.py:36` |
| 24 | Đưa bản mới lên mà lỗi thì sao? | Bản mới không khỏe trong 90 giây thì máy chạy lại bản cũ. Trước migration có sao lưu. Cơ sở dữ liệu không lùi, nên migration phải dùng được với bản trước. | `deploy.sh:64`, `deploy.sh:140`, `README.md:314` |
| 25 | Điểm yếu lớn nhất của hệ thống là gì? | Mọi thứ nằm trên một máy, bản sao lưu cũng cùng ổ đĩa. Máy hỏng thì trang dừng, và mất dữ liệu nếu chưa ai chép bản sao lưu ra ngoài. | `DEPLOY.md:150`, `compose.prod.yaml:41` |
