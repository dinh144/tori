# 3. Các luồng chính

Mỗi sơ đồ đi kèm danh sách bước có dẫn chứng. "API" là tiến trình FastAPI, "Tiến trình thanh toán" là `tori.worker`.

## 3.1 Đặt hàng và trả bằng thẻ

```mermaid
sequenceDiagram
    autonumber
    actor K as Khách
    participant W as Web
    participant A as API
    participant D as PostgreSQL
    participant P as Tiến trình thanh toán
    participant S as Stripe (thử)
    K->>W: Chọn nơi nhận, mã giảm, điểm
    W->>A: POST /api/quotes/preview
    A-->>W: Giá và giờ nhận sớm nhất
    W->>A: POST /api/quotes
    A->>D: Lưu báo giá đóng băng, hạn 10 phút
    A-->>W: Báo giá
    K->>W: Bấm đặt hàng
    W->>A: POST /api/orders, Idempotency-Key
    A->>D: Nhả đơn quá hạn đang giữ cùng hàng
    A->>D: Khóa giỏ, hàng, khung giờ, rồi tính lại
    alt Báo giá khác hiện tại
        A-->>W: 409 quote_changed
    else Còn khớp
        A->>D: Đơn pending, giữ hàng, việc create_session
        A-->>W: 201 pending, hạn 30 phút
    end
    P->>D: Thuê việc create_session
    P->>S: Tạo Checkout Session, khóa tori-session:{đơn}
    P->>D: Ghi mã phiên
    W->>A: GET /api/orders/{id}/session
    A->>S: Đọc phiên
    A-->>W: client_secret
    K->>S: Nhập thẻ trong form của Stripe
    S->>A: POST /api/webhooks/stripe
    A->>D: Kiểm chữ ký, ghi event_inbox
    A-->>S: 204
    P->>D: Thuê sự kiện
    P->>S: Đọc lại phiên
    P->>D: decide_capture
    alt Còn giữ được đơn
        P->>D: Đơn kept, trừ kho, xếp thư xác nhận
    else Hết hàng hoặc hết chỗ
        P->>D: Đơn closed, tạo khoản hoàn cả đơn
    end
```

1. Xem thử giá không tạo giỏ và không giữ hàng (`backend/tori/checkout.py:1018`). Trang chỉ gọi xem thử khi nhận tại cửa hàng (`frontend/src/checkout.tsx:467`).
2. Báo giá có hạn 10 phút (`backend/tori/checkout.py:1067`).
3. Đặt hàng: giới hạn số lần theo địa chỉ mạng, nhả đơn quá hạn đang chắn, thử tối đa hai lượt (`backend/tori/orders.py:829`, `backend/tori/orders.py:833`).
4. Cùng khóa chống lặp và cùng nội dung thì trả lại đơn cũ, khác nội dung thì báo lỗi (`backend/tori/orders.py:508`).
5. Trong một giao dịch: khóa hàng, khung giờ và ngày xưởng, tính lại giá, so với báo giá (`backend/tori/orders.py:580`, `backend/tori/orders.py:637`).
6. Hạn giữ là 30 phút, hoặc giờ bắt đầu dịch vụ xưởng nếu sớm hơn (`backend/tori/orders.py:101`, `backend/tori/orders.py:676`).
7. Giữ hàng chỉ tăng số giữ, chưa trừ kho (`backend/tori/orders.py:729`). Việc tạo phiên ghi cùng giao dịch với đơn (`backend/tori/orders.py:809`).
8. Tiến trình thanh toán thuê việc 1 phút, bỏ qua dòng người khác đang khóa (`backend/tori/payments.py:36`, `backend/tori/payments.py:172`). Lần gửi đầu được ghi giờ trước khi gọi Stripe (`backend/tori/payments.py:392`).
9. Trang hỏi phiên, API đọc lại từ Stripe rồi mới trả `client_secret` (`backend/tori/payments.py:625`, `frontend/src/payment-confirmation.tsx:48`).
10. Webhook chỉ kiểm chữ ký và lưu, trùng thì bỏ qua (`backend/tori/payments.py:95?`, `backend/tori/payments.py:116`).
11. Khi xử lý sự kiện, tiến trình đọc lại đối tượng ở Stripe chứ không tin nội dung webhook (`backend/tori/payments.py:441`). Số tiền, đơn vị tiền và mã phải khớp đơn (`backend/tori/payments.py:249`).
12. Quyết định giữ đơn hay trả tiền nằm trong một hàm (`backend/tori/orders.py:1240`). Trả tiền trễ vẫn giữ được đơn nếu mọi thứ còn đủ (`backend/tori/orders.py:1326`).
13. Mất webhook không làm kẹt đơn: mỗi vòng, tiến trình tự hỏi lại các đơn chưa ngã ngũ, cách nhau ít nhất 30 giây (`backend/tori/payments.py:548`, `backend/tori/payments.py:37`).

Trạng thái đơn:

```mermaid
stateDiagram-v2
    [*] --> pending: đặt hàng bằng thẻ
    [*] --> kept: tiền mặt hoặc tổng bằng 0
    pending --> kept: có tiền, còn đủ hàng
    pending --> checking: hết hạn giữ
    pending --> closed: chắc chắn không thu tiền
    pending --> closed: có tiền nhưng không giữ được
    checking --> kept: tiền đến trễ, vẫn đủ hàng
    checking --> closed: không có tiền, hoặc phải hoàn
    kept --> closed: đơn tiền mặt bị hủy, từ chối hoặc quá hạn
```

Dẫn chứng: hết hạn (`backend/tori/orders.py:1129`), đóng khi không thu tiền (`backend/tori/orders.py:1216`), tiền mặt và đơn 0 đồng (`backend/tori/orders.py:788`), tiền mặt quá hạn (`backend/tori/orders.py:1154`). Đơn thẻ bị khách hủy vẫn ở `kept`. Trạng thái "đã hủy" khi hiển thị được suy ra từ từng chiếc hàng (`backend/tori/fulfilment.py:532?`).

**Tiền mặt.** API có đủ luồng trả tiền khi nhận hàng, tắt theo mặc định (`backend/tori/checkout.py:115`, `.env.prod.example:10`). Trang web chưa có: trang thanh toán không gửi `payment_method` (`frontend/src/checkout.tsx:500`), và trang nhân viên tự ghi là không ghi nhận được tiền mặt (`frontend/src/staff-orders.tsx:179?`).

## 3.2 Hủy hoặc trả hàng, rồi hoàn tiền

```mermaid
sequenceDiagram
    autonumber
    actor K as Khách
    actor N as Nhân viên
    actor Q as Quản trị
    participant A as API
    participant D as PostgreSQL
    participant P as Tiến trình thanh toán
    participant S as Stripe (thử)
    alt Hủy trước khi giao
        K->>A: POST /api/orders/{id}/cancel
        A->>D: Trả hàng về kho, tạo khoản hoàn due
    else Trả sau khi nhận
        K->>A: POST /api/orders/{id}/returns
        A->>D: Yêu cầu requested
        Q->>A: approve
        N->>A: receive, tình trạng và lỗi
        Q->>A: settle
        A->>D: Nhập lại kho hoặc cách ly, tạo khoản hoàn due
    end
    loop Mỗi 5 giây
        P->>D: Lấy khoản hoàn tới giờ, thuê 2 phút
    end
    P->>S: Đọc khoản thu, các khoản hoàn, tranh chấp
    alt Có tranh chấp, khoản lạ hoặc lệch tiền
        P->>D: blocked, kèm lý do
    else Được gửi
        P->>D: Ghi lần gửi và khóa tori-refund
        P->>S: Tạo hoàn tiền
        S-->>P: Kết quả
        alt Thành công
            P->>D: succeeded
        else Bị từ chối
            P->>D: Gửi lại sau 10 phút, rồi 1 giờ
        else Từ chối lần thứ ba
            P->>D: needs_review, nhân viên trả cách khác
        end
    end
```

1. Khách chỉ hủy được đơn ở `kept`, và kiện chưa gửi (`backend/tori/aftercare.py:435`, `backend/tori/aftercare.py:266`). Phí giao chỉ hoàn khi hủy hết các kiện (`backend/tori/aftercare.py:261?`).
2. Trả hàng vì đổi ý phải trong hạn; hàng lỗi, giao sai thì không bị hạn đó chặn (`backend/tori/aftercare.py:541?`).
3. Nhân viên cửa hàng chỉ được nhận hàng về và giao món đổi. Duyệt, từ chối và quyết toán cần quản trị viên (`backend/tori/aftercare.py:767`).
4. Mọi khoản hoàn đi qua `reserve_refund`: tổng đã hẹn hoàn không được vượt số đã thu (`backend/tori/aftercare.py:159?`).
5. Hàng còn bán được thì về kho, hàng hỏng thì cách ly (`backend/tori/aftercare.py:858`).
6. Chỉ một lượt gửi cho mỗi đơn tại một thời điểm (`backend/tori/refunds.py:188`). Trước mỗi lần gửi đều đọc lại Stripe (`backend/tori/refunds.py:392`).
7. Các lý do chặn: `backend/tori/refunds.py:255?`, `backend/tori/refunds.py:293`, `backend/tori/refunds.py:340`.
8. Nhịp gửi lại (`backend/tori/refunds.py:17`). Sau lần thứ ba thì dừng (`backend/tori/refunds.py:120`).
9. Khoản đã báo thành công rồi lại hỏng được đánh dấu `refund_bounced` và không gửi lại (`backend/tori/refunds.py:225`).
10. Đơn tiền mặt: khoản hoàn ở `cash_due` cho tới khi quản trị viên xác nhận đã trả (`backend/tori/aftercare.py:168?`, `backend/tori/cash.py:467`).

Đổi cỡ hoặc màu dùng chung yêu cầu trả hàng nhưng không có tiền di chuyển (`backend/tori/size_exchange.py:3`).

## 3.3 Đặt lịch xưởng

```mermaid
sequenceDiagram
    autonumber
    actor K as Khách
    actor N as Nhân viên
    participant A as API
    participant D as PostgreSQL
    K->>A: GET /api/workshop/availability
    A-->>K: Các giờ còn trống, bước 15 phút
    alt Kiểm tra xe miễn phí
        K->>A: POST /api/bookings/assessment-session
        A-->>K: Cookie phiên khách, nếu chưa có
        K->>A: POST /api/bookings/assessments, Idempotency-Key
        A->>D: Khóa ngày của xưởng, kiểm chỗ
        A->>D: Lịch booked và assessments
    else Dịch vụ có phí
        K->>A: POST /api/cart/services
        K->>A: Báo giá và đặt hàng như mục 3.1
        A->>D: Lịch held theo đơn
        Note over A,D: Có tiền thì held thành booked
    end
    N->>A: check-in
    N->>A: complete
    opt Sau lịch kiểm tra
        N->>A: POST /api/admin/bookings/{id}/quotes
        K->>A: POST /api/bookings/{id}/consent
        A->>D: Giữ phụ tùng, tạo lịch sửa
        N->>A: POST /api/admin/bookings/{id}/repair-work
    end
```

1. Giờ trống tính theo lịch mở cửa của ngày, bước 15 phút, tối đa 240 phút việc mỗi ngày (`backend/tori/booking_api.py:231`, `backend/tori/workshop.py:212`).
2. Lịch miễn phí chỉ được chiếm một phần ngày, tối đa 120 phút (`backend/tori/booking_api.py:188`).
3. Khóa dòng ngày của xưởng rồi mới kiểm chồng giờ (`backend/tori/booking_api.py:629`, `backend/tori/workshop.py:214`).
4. Mỗi người có tối đa 2 lịch cùng loại đang mở (`backend/tori/booking_api.py:476`), mỗi địa chỉ mạng tối đa 6 lịch một ngày (`backend/tori/booking_api.py:533`).
5. Lịch có phí nằm trong đơn, được giữ lúc đặt (`backend/tori/orders.py:754`) và xác nhận khi có tiền (`backend/tori/orders.py:1358`).
6. Khách tự dời lịch tới trước 24 giờ, sau đó phải nhờ nhân viên (`backend/tori/booking_api.py:944`). Không đến thì mất 30% (`backend/tori/workshop.py:116`). Quá giờ 15 phút mới được ghi là không đến (`backend/tori/booking_api.py:991`).
7. Báo giá sửa có phiên bản. Khách chỉ đồng ý được với bản mới nhất (`backend/tori/repair.py:590`). Đồng ý thì giữ phụ tùng và tạo lịch sửa (`backend/tori/repair.py:607`). Tiền sửa trả tại cửa hàng (`backend/tori/repair.py:106`).

Chạy thử xe và bảo dưỡng năm đầu dùng lại đúng hàm tạo lịch này (`backend/tori/after_sale.py:181`, `backend/tori/after_sale.py:354`).

## 3.4 Thu xe cũ

```mermaid
sequenceDiagram
    autonumber
    actor K as Khách có tài khoản
    actor N as Nhân viên cửa hàng
    participant A as API
    participant D as PostgreSQL
    K->>A: POST /api/trade-in-photos, 1 đến 3 ảnh
    A->>A: Giải mã và nén lại ảnh
    A->>D: Lưu ảnh, chưa gắn yêu cầu
    K->>A: POST /api/trade-ins, Idempotency-Key
    A->>D: Yêu cầu requested, gắn ảnh
    N->>A: GET /api/admin/trade-ins
    alt Báo giá
        N->>A: quote, số tiền
        A->>D: quoted
    else Từ chối
        N->>A: decline, lý do
        A->>D: declined
    end
    K->>A: POST /api/quotes có trade_in_id
    A-->>K: Tiền trừ vào giá xe
    K->>A: POST /api/orders
    A->>D: Khóa khoản trừ, gắn với đơn
    opt Đơn không thành, hoặc trả hết xe được trừ
        A->>D: sync_trade_in gỡ khỏi đơn, dùng lại được
    end
```

1. Chỉ khách đã đăng nhập (`backend/tori/after_sale.py:364`). Ảnh chưa dùng bị xóa sau hạn lưu tạm (`backend/tori/return_photos.py:161`).
2. Tối đa 3 yêu cầu chờ trả lời (`backend/tori/after_sale.py:360`), 1 đến 3 ảnh (`backend/tori/after_sale.py:399`).
3. Nhân viên chỉ thấy yêu cầu của cửa hàng mình (`backend/tori/after_sale.py:594`). Mỗi lần trả lời đều ghi nhật ký với số cũ và số mới (`backend/tori/after_sale.py:571?`).
4. Tiền chỉ trừ vào xe, không quá giá xe, và không đi cùng mã giảm giá hay điểm (`backend/tori/checkout.py:1482`, `backend/tori/checkout.py:1488`).
5. Lúc đặt hàng khoản trừ bị khóa nên không dùng được cho hai đơn (`backend/tori/orders.py:601`).
6. Trả lại khoản trừ khi đơn không thành (`backend/tori/trade_in_credit.py:35?`).

Bước nhận xe cũ thật ở cửa hàng và đối chiếu tình trạng xe: không rõ, API không có thao tác nào ghi nhận việc đó. Trang đơn của nhân viên chỉ hiện xe cần hỏi khách (`backend/tori/staff_desk.py:166`).

## 3.5 Trò chuyện hỗ trợ

```mermaid
sequenceDiagram
    autonumber
    actor K as Khách
    participant T as Trợ lý
    participant A as API
    participant D as PostgreSQL
    actor N as Nhân viên
    opt Hỏi trợ lý trước
        K->>T: POST /api/chat/stream
        T-->>K: Trả lời, hoặc gợi ý gặp nhân viên
    end
    K->>A: POST /api/support/threads, client_id
    A->>D: Tạo cuộc trò chuyện và tin số 1
    loop Mỗi 2,5 giây, cả hai phía
        K->>A: GET threads và messages?after=
        N->>A: GET threads và messages?after=
    end
    N->>A: POST threads/{id}/claim
    A->>D: Khóa dòng, ghi người nhận
    Note over T,A: Trợ lý ngừng trả lời cuộc trò chuyện này
    N->>A: POST threads/{id}/messages
    K->>A: POST threads/{id}/messages
    N->>A: POST threads/{id}/close
```

1. Người gửi là tài khoản, hoặc khách vãng lai có quyền mở một đơn (`backend/tori/support.py:100`).
2. Không dùng WebSocket: trang hỏi lại sau 2,5 giây (`frontend/src/support.tsx:95`).
3. Mọi nhân viên thấy hàng chờ chung, không chia theo cửa hàng (`backend/tori/support.py:231`). Muốn đọc nội dung phải nhận cuộc trò chuyện (`backend/tori/support.py:145`).
4. Chỉ một người nhận được, quản trị viên cũng không giành lại được từ người đang hoạt động (`backend/tori/support.py:389`).
5. Khi nhân viên đã nhận, trợ lý bị chặn (`backend/tori/support.py:161`).
6. Tối đa 3 cuộc trò chuyện mở và 30 tin trong 10 phút (`backend/tori/support.py:32`, `backend/tori/support.py:34`).
7. Giờ hỗ trợ chỉ để hiển thị. Ngoài giờ khách vẫn gửi được tin, vì hàm gửi không kiểm giờ (`backend/tori/support.py:277`, `backend/tori/support.py:426`).
8. Trợ lý bị giới hạn 4 lượt gọi mô hình và 20 giây cho mỗi câu hỏi (`backend/tori/assistant_ai.py:90`, `backend/tori/assistant_ai.py:91`). Nó chỉ đề nghị thêm vào giỏ, khách phải xác nhận (`backend/tori/assistant.py:277`).
