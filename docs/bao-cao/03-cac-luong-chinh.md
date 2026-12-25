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
10. Webhook chỉ kiểm chữ ký và lưu, trùng thì bỏ qua (`backend/tori/payments.py:95`, `backend/tori/payments.py:116`).
11. Khi xử lý sự kiện, tiến trình đọc lại đối tượng ở Stripe chứ không tin nội dung webhook (`backend/tori/payments.py:441`). Số tiền, đơn vị tiền và mã phải khớp đơn (`backend/tori/payments.py:249`).
12. Quyết định giữ đơn hay trả tiền nằm trong một hàm (`backend/tori/orders.py:1240`). Trả tiền trễ vẫn giữ được đơn nếu mọi thứ còn đủ (`backend/tori/orders.py:1326`).
13. Mất webhook không làm kẹt đơn: mỗi vòng, tiến trình tự hỏi lại các đơn chưa ngã ngũ, cách nhau ít nhất 30 giây (`backend/tori/payments.py:548`, `backend/tori/payments.py:37`).

Trạng thái đơn:

```mermaid
stateDiagram-v2
    [*] --> pending: đặt hàng bằng thẻ hoặc chuyển khoản
    [*] --> kept: tiền mặt hoặc tổng bằng 0
    pending --> kept: có tiền, còn đủ hàng
    pending --> checking: đơn thẻ hết hạn giữ
    pending --> closed: đơn chuyển khoản hết hạn
    pending --> closed: chắc chắn không thu tiền
    pending --> closed: có tiền nhưng không giữ được
    checking --> kept: tiền đến trễ, vẫn đủ hàng
    checking --> closed: không có tiền, hoặc phải hoàn
    kept --> closed: đơn tiền mặt hoặc đặt cọc bị hủy, từ chối, quá hạn
```

Dẫn chứng: hết hạn (`backend/tori/orders.py:1129`), đóng khi không thu tiền (`backend/tori/orders.py:1216`), tiền mặt và đơn 0 đồng (`backend/tori/orders.py:788`), tiền mặt và đặt cọc quá hạn (`backend/tori/orders.py:1154`), chuyển khoản hết hạn (`backend/tori/orders.py:1138`). Đơn thẻ trả đủ mà khách hủy vẫn ở `kept`. Trạng thái "đã hủy" khi hiển thị được suy ra từ từng chiếc hàng (`backend/tori/fulfilment.py:747`).

Đơn trả tiền mặt không qua Stripe và vào thẳng `kept`, xem [3.6](#36-tiền-mặt). Đơn trên hạn mức thẻ thì đặt cọc, xem [3.7](#37-đặt-cọc-và-chuyển-khoản).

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

1. Khách chỉ hủy được đơn ở `kept`, và kiện chưa gửi (`backend/tori/aftercare.py:435`, `backend/tori/aftercare.py:266`). Phí giao chỉ hoàn khi hủy hết các kiện (`backend/tori/aftercare.py:354`).
2. Trả hàng vì đổi ý phải trong 7 ngày sau ngày nhận (`backend/tori/rates.py:50`). Hàng lỗi, giao sai thì không bị hạn đó chặn (`backend/tori/aftercare.py:653`).
3. Nhân viên cửa hàng chỉ được nhận hàng về và giao món đổi. Duyệt, từ chối và quyết toán cần quản trị viên (`backend/tori/aftercare.py:767`). Nhân viên cũng ghi yêu cầu thay cho khách mua tại quầy được (`backend/tori/aftercare.py:698`).
4. Mọi khoản hoàn đi qua `reserve_refund` (`backend/tori/aftercare.py:161`): tổng đã hẹn hoàn không được vượt số đã thu (`backend/tori/aftercare.py:209`). Đơn có hai lần thu thì trừ vào khoản thẻ trước, phần còn lại vào tiền mặt (`backend/tori/aftercare.py:135`).
5. Hàng còn bán được thì về kho, hàng hỏng thì cách ly (`backend/tori/aftercare.py:858`).
6. Chỉ một lượt gửi cho mỗi đơn tại một thời điểm (`backend/tori/refunds.py:188`). Trước mỗi lần gửi đều đọc lại Stripe (`backend/tori/refunds.py:392`).
7. Các lý do chặn: `backend/tori/refunds.py:275`, `backend/tori/refunds.py:293`, `backend/tori/refunds.py:340`.
8. Nhịp gửi lại (`backend/tori/refunds.py:17`). Sau lần thứ ba thì dừng (`backend/tori/refunds.py:120`).
9. Khoản đã báo thành công rồi lại hỏng được đánh dấu `refund_bounced` và không gửi lại (`backend/tori/refunds.py:225`).
10. Đơn tiền mặt: khoản hoàn ở `cash_due` cho tới khi quản trị viên xác nhận đã trả (`backend/tori/aftercare.py:220`, `backend/tori/cash.py:467`). Khoản thu bằng chuyển khoản thì vào thẳng `needs_review`, vì không có gì tự gửi tiền về ngân hàng (`backend/tori/aftercare.py:223`). Trang xử lý các khoản này: [3.9](#39-khoản-hoàn-bị-giữ).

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
    actor Q as Quản trị
    participant A as API
    participant D as PostgreSQL
    K->>A: POST /api/trade-in-photos, 1 đến 3 ảnh
    A->>D: Giải mã, nén lại, lưu ảnh
    K->>A: POST /api/trade-ins, Idempotency-Key
    A->>D: requested, gắn ảnh
    alt Báo giá dưới 20.000.000 ₫
        N->>A: quote
        A->>D: quoted, hạn 30 ngày
    else Từ 20.000.000 ₫
        N->>A: quote
        A->>D: Giá chờ duyệt, khách chưa thấy
        Q->>A: approve
        A->>D: quoted, hạn 30 ngày
    else Từ chối
        N->>A: decline, lý do
        A->>D: declined
    end
    K->>A: POST /api/quotes có trade_in_id, nhận tại cửa hàng
    A-->>K: Tiền trừ vào giá xe
    K->>A: POST /api/orders
    A->>D: Khóa khoản trừ, gắn với đơn
    alt Xe cũ đúng như báo giá
        N->>A: Xác nhận đã xem xe cũ, giao xe mới
    else Không mang xe cũ hoặc xe không đúng
        N->>A: trade-in-refusal, lý do
        A->>D: Hủy đơn, hẹn hoàn tiền
    end
    opt Đơn không thành, hoặc trả hết xe được trừ
        A->>D: sync_trade_in gỡ khỏi đơn
    end
```

1. Chỉ khách đã đăng nhập (`backend/tori/after_sale.py:364`). Ảnh chưa dùng bị xóa sau hạn lưu tạm (`backend/tori/return_photos.py:161`).
2. Tối đa 3 yêu cầu chờ trả lời (`backend/tori/after_sale.py:360`), 1 đến 3 ảnh (`backend/tori/after_sale.py:399`).
3. Nhân viên chỉ thấy yêu cầu của cửa hàng mình (`backend/tori/after_sale.py:594`).
4. Từ 20.000.000 ₫, giá của nhân viên nằm ở cột chờ duyệt, khách chưa thấy và chưa dùng được (`backend/tori/after_sale.py:627`, `backend/tori/after_sale.py:696`). Chỉ quản trị viên duyệt hoặc không duyệt (`backend/tori/after_sale.py:647`). Quản trị viên tự báo giá thì không cần duyệt thêm.
5. Báo giá có hạn 30 ngày (`backend/tori/trade_in_credit.py:22`). Hết hạn thì không đặt đơn được (`backend/tori/trade_in_credit.py:70`).
6. Tiền chỉ trừ vào xe, không quá giá xe, không đi cùng mã giảm giá hay điểm (`backend/tori/checkout.py:1482`, `backend/tori/checkout.py:1488`). Đơn phải nhận tại cửa hàng, vì chỉ ở đó mới xem được xe cũ (`backend/tori/trade_in_credit.py:51`).
7. Lúc đặt hàng khoản trừ bị khóa nên không dùng được cho hai đơn (`backend/tori/orders.py:601`).
8. Nhân viên phải đánh dấu đã xem xe cũ thì mới giao xe mới được (`backend/tori/trade_in_credit.py:91`). Nếu không khớp thì hủy đơn, hủy cả lịch xưởng chưa bắt đầu; khoản trừ chỉ còn khi khách vẫn giữ xe cũ và nhân viên ghi như vậy (`backend/tori/after_sale.py:735`, `backend/tori/after_sale.py:780`).
9. Đơn không thành thì khoản trừ được trả lại (`backend/tori/trade_in_credit.py:100`). Nếu cửa hàng đã nhận xe cũ, khoản trừ có thêm 30 ngày mới, và không ai được hạ giá hay từ chối nữa (`backend/tori/trade_in_credit.py:142`, `backend/tori/after_sale.py:685`, `backend/tori/after_sale.py:659`).
10. Mỗi lần trả lời đều ghi nhật ký với số cũ và số mới (`backend/tori/after_sale.py:717`).

Xe cũ sau khi nhận đi đâu (nhập kho, bán lại): không có trong hệ thống.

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

## 3.6 Tiền mặt

```mermaid
sequenceDiagram
    autonumber
    actor K as Khách đã xác minh email
    actor N as Nhân viên
    actor Q as Quản trị
    participant A as API
    participant D as PostgreSQL
    K->>A: POST /api/orders, cash_pickup hoặc cash_delivery
    A->>D: Đơn kept, trừ kho ngay, thanh toán cash_due
    alt Nhận tại cửa hàng
        N->>A: cash/pickup, đúng số tiền
        A->>D: cash_received, lịch hẹn collected
    else Giao tận nơi
        N->>A: Gửi kiện
        alt Thu được tiền
            N->>A: shipments/{id}/cash, collect
            A->>D: cash_received, kiện delivered
        else Không gặp khách lần đầu
            N->>A: absent, lý do
            A->>D: Đếm 1, còn giao lại được
        else Vắng lần hai hoặc khách từ chối
            N->>A: absent hoặc refuse
            A->>D: Kiện returning, thanh toán void
            N->>A: return, còn bán được hay hỏng
            A->>D: Nhập kho hoặc cách ly, đơn closed
        end
    end
    opt Trả hàng sau khi nhận
        A->>D: Khoản hoàn cash_due
        Q->>A: cash/refunds/{id}/pay, đúng số tiền
        A->>D: succeeded
    end
```

1. Bật bằng `TORI_CASH_ENABLED=1` (`backend/tori/checkout.py:115`). Máy chủ mẫu để `0` (`.env.prod.example:10`), nên trang thật có tiền mặt hay không thì phải xem cấu hình.
2. Cần tài khoản khách đã xác minh email (`backend/tori/checkout.py:334`). Không quá 3 đơn chưa trả đủ và 2 chiếc cùng một biến thể, tính theo tài khoản; số đơn còn tính theo số điện thoại (`backend/tori/checkout.py:90`, `backend/tori/checkout.py:91`, `backend/tori/checkout.py:447`).
3. Nhận tại cửa hàng: hàng phải có sẵn ở đó. Giao tận nơi: chỉ đơn toàn phụ kiện, dưới 1.000.000 ₫, từ một cửa hàng. Có dịch vụ xưởng thì không trả tiền mặt được (`backend/tori/checkout.py:1593`).
4. Trang thanh toán hỏi API xem đơn này trả tiền mặt được không và hiện lý do khi không được (`frontend/src/cash-choice.tsx:35`).
5. Hạn nhận: hết khung giờ hẹn cộng 24 giờ, hoặc hết ngày giao dự kiến, ít nhất 24 giờ (`backend/tori/orders.py:679`, `backend/tori/orders.py:680`). Quá hạn thì tiến trình API tự hủy và trả hàng về kho (`backend/tori/orders.py:1154`). Kiện đã gửi đi thì không tự hủy (`backend/tori/orders.py:1174`).
6. Nhân viên phải gửi đúng số tiền trên đơn, sai một đồng cũng bị từ chối (`backend/tori/cash.py:140`). Mỗi lần ghi có khóa chống lặp nên bấm hai lần không thu hai lần (`backend/tori/cash.py:187`).
7. Không gặp khách: mỗi lần đếm một, nhân viên gửi kèm số lần mà trang đang hiện, nên hai người cùng ghi một lần vắng thì chỉ tính một. Vắng hai lần hoặc từ chối thì kiện quay về (`backend/tori/cash.py:254`).
8. Hoàn tiền mặt chỉ quản trị viên ghi được (`backend/tori/cash.py:467`).
9. Kiện đã trả bằng thẻ mà không ai nhận cũng đi đường này. Tiền hàng chỉ hoàn khi kiện đã về, và không hoàn phí giao (`backend/tori/cash.py:320`, `backend/tori/cash.py:355`).

## 3.7 Đặt cọc và chuyển khoản

**Đặt cọc.** Đơn VND trên 99.999.999 ₫ vượt mức tối đa của một lần thu thẻ (`backend/tori/discounts.py:161`). Khách trả 10% bằng thẻ, làm tròn lên hàng nghìn (`backend/tori/discounts.py:164`), phần còn lại trả tiền mặt tại cửa hàng. Chỉ áp dụng khi nhận tại cửa hàng có đủ hàng và giỏ không có dịch vụ xưởng (`backend/tori/checkout.py:1538`). Cửa hàng giữ hàng 7 ngày từ lúc nhận cọc (`backend/tori/checkout.py:112`). Hủy, từ chối hoặc quá hạn thì hoàn toàn bộ tiền cọc (`backend/tori/aftercare.py:146`).

**Chuyển khoản VietQR.** Tắt khi thiếu cấu hình, và chỉ nhận tài khoản ảo của chế độ thử SePay (`backend/tori/bank_transfer.py:22`).

```mermaid
flowchart TB
    qr["Trang đơn hiện mã QR:<br/>đúng số tiền, nội dung TORI + 12 ký tự"] --> pay["Khách chuyển khoản"]
    pay --> hook["SePay gọi webhook có chữ ký"]
    hook --> dup{"Đã ghi giao dịch này?"}
    dup -->|rồi| skip["Bỏ qua"]
    dup -->|chưa| name{"Nội dung chỉ ra<br/>đúng một đơn?"}
    name -->|không| list["Danh sách chưa rõ của đơn nào,<br/>quản trị viên xử lý"]
    name -->|có| fit{"Đúng số tiền,<br/>còn trong hạn giữ,<br/>chưa có tiền?"}
    fit -->|có| kept["Đơn kept"]
    fit -->|không| back["Khoản hoàn bị giữ,<br/>quản trị viên trả bằng tay"]
```

Chữ ký HMAC-SHA256 và giờ gửi được kiểm trước khi đọc nội dung (`backend/tori/sepay.py:176`). Quy tắc ghi và so khớp nằm ở `backend/tori/sepay.py:88`, cách đọc mã đơn ở `backend/tori/bank_transfer.py:61`.

## 3.8 Giao hàng mô phỏng và bản đồ

Không có hãng vận chuyển nào được nối, và trang ghi rõ điều đó (`backend/tori/delivery_trips.py:1`).

```mermaid
stateDiagram-v2
    state "Đang đi" as moving
    state "Tạm dừng" as paused
    state "Đã tới nơi" as arrived
    state "Giao hụt" as failed
    state "Đã giao" as delivered
    state "Đang về cửa hàng" as returning
    [*] --> moving: nhân viên bắt đầu giao
    moving --> paused: tạm dừng
    paused --> moving: đi tiếp
    moving --> arrived: hết đường
    moving --> failed: ghi giao hụt lần 1
    arrived --> failed: ghi giao hụt lần 1
    failed --> moving: giao lại
    arrived --> delivered: người xác nhận, thu đủ tiền
    moving --> returning: giao hụt lần 2
    arrived --> returning: giao hụt lần 2 hoặc khách từ chối
    delivered --> [*]
    returning --> [*]
```

1. Bắt đầu chuyến là gửi kiện theo đúng quy tắc gửi thường, trong cùng giao dịch (`backend/tori/delivery_trips.py:523`). Kiện đã có mã vận đơn thì không mô phỏng được (`backend/tori/delivery_trips.py:522`). Kiện mô phỏng không có mã vận đơn giả.
2. Vị trí không được ghi mỗi giây. Hệ thống lưu giờ bắt đầu, tốc độ và quãng đã đi, rồi tính vị trí từ đồng hồ mỗi lần có người hỏi (`backend/tori/delivery_trips.py:123`).
3. Hai nhịp: trình diễn 2 phút, hoặc như thật từ 30 đến 60 phút, tính 4 mét mỗi giây (`backend/tori/delivery_trips.py:116`). Nhân viên tạm dừng, sang bước, hoặc tăng tốc tới 30 lần (`backend/tori/delivery_trips.py:389`).
4. Tới nơi không có nghĩa là đã giao. Vẫn phải có người xác nhận, và đơn tiền mặt phải thu tiền trước (`backend/tori/delivery_trips.py:4`).
5. Điểm đến là giữa phường, không phải địa chỉ của khách, và trang nói rõ như vậy. Tên phường lấy từ địa chỉ, chỉ khi có đường vẽ sẵn (`backend/tori/delivery_trips.py:220`). Có 95 phường ở TP. Hồ Chí Minh và 59 ở Hà Nội trong `backend/data/delivery-routes.json`. Phường khác thì chuyến vẫn chạy nhưng không có đường trên bản đồ.
6. Bản đồ dùng MapLibre với tệp bản đồ OpenStreetMap đặt trên chính máy chủ, không gọi dịch vụ bản đồ ngoài (`frontend/src/trip-map.tsx:11`).
7. Trang đơn hỏi lại mỗi 15 giây, còn giữa hai lần hỏi thì tự cho xe chạy tiếp theo tốc độ đã biết (`frontend/src/delivery-trip.tsx:69`). Vì vậy khách thấy thao tác của nhân viên chậm nhất sau 15 giây.
8. Giao hụt dùng chung quy tắc đếm với tiền mặt (`backend/tori/delivery_trips.py:494`).

## 3.9 Khoản hoàn bị giữ

Trang "Khoản hoàn tiền bị giữ" gồm các khoản ở `blocked` hoặc `needs_review`, và mọi khoản hoàn chuyển khoản chưa trả (`backend/tori/held_refunds.py:87`). Chỉ quản trị viên mở được.

```mermaid
flowchart TB
    held["Khoản bị giữ"] --> kind{"Vì sao?"}
    kind -->|"Stripe từ chối 3 lần,<br/>hoặc tiền bật lại"| staff["Quản trị viên quyết định"]
    kind -->|"Tiền chuyển khoản"| hand["Chỉ trả bằng tay được"]
    kind -->|"Tranh chấp, khoản lạ,<br/>lệch tiền, chưa rõ kết quả"| wait["Hệ thống tự kiểm lại<br/>mỗi 10 phút,<br/>không ai được tự trả"]
    staff --> retry["Gửi lại qua Stripe"]
    staff --> hand
    hand --> ask["Ghi lý do, hỏi lại Stripe<br/>nếu là khoản thẻ"]
    ask --> close["Đóng khoản,<br/>ghi lịch sử đơn và nhật ký"]
    close --> pay["Trả khách đúng số đó"]
```

1. Chỉ hai lý do cho phép người quyết định: `refund_refused` và `refund_bounced` (`backend/tori/refunds.py:115`). Nút không hiện cho các lý do khác, và API cũng chặn (`backend/tori/held_refunds.py:156`).
2. Trước khi đóng, API đọc lại khoản thu ở Stripe, vì tiền có thể đã được trả qua tranh chấp hoặc trang Stripe (`backend/tori/held_refunds.py:226`). Không hỏi được thì không đóng (`backend/tori/held_refunds.py:232`).
3. Mọi bên gửi tiền dùng chung khóa, nên không có lúc nào cả hệ thống và người cùng trả (`backend/tori/held_refunds.py:146`).
4. Số tiền phải khớp số trên trang (`backend/tori/held_refunds.py:159`). Đóng rồi thì trang không nhắc nữa: quên trả khách là lỗi của người, hệ thống không phát hiện được.

## 3.10 Trang doanh thu

Doanh thu là tiền đã thu của các đơn được giữ, trừ các khoản hoàn đã xong. Chỉ quản trị viên xem được (`backend/tori/revenue.py:505`).

- Ba kỳ: 30 ngày, 12 tuần, 6 tháng (26 tuần). Kỳ nào cũng so với kỳ liền trước dài bằng nhau (`backend/tori/revenue.py:61`).
- Tiền tính vào ngày Việt Nam: tiền mặt vào ngày trao hàng, thẻ vào ngày đặt đơn, tiền hoàn vào ngày trả lại (`backend/tori/revenue.py:130`, `backend/tori/revenue.py:161`). Vì vậy một kỳ có thể có tiền hoàn của đơn bán từ kỳ trước.
- Chia theo cửa hàng và theo loại hàng. Phí giao không thuộc cửa hàng nào. Nếu sổ không cộng khớp thì phần lệch hiện thành dòng riêng `unexplained`, không giấu vào cửa hàng nào (`backend/tori/revenue.py:280`).
- Đơn đặt cọc có hai khoản thu nhưng hàng không bị đếm hai lần (`backend/tori/revenue.py:250`).
- Công tắc "Tính cả đơn mẫu" bỏ đơn của lệnh dữ liệu mẫu (`backend/tori/revenue.py:114`). Khi còn tính thì trang có nhãn "Có dữ liệu mẫu" (`frontend/src/staff-revenue.tsx:115`).
- Đây là tiền, không phải lãi: hệ thống không lưu giá nhập.

## 3.11 Đánh giá

1. Chỉ khách có tài khoản và đã nhận đúng món đó mới viết được; API kiểm theo kiện đã giao hoặc lịch nhận đã xong (`backend/tori/reviews.py:94`). Mỗi dòng hàng một đánh giá (`backend/tori/models.py:1894`).
2. Đánh giá hiện ngay, không chờ duyệt. Quản trị viên ẩn hoặc hiện lại, bắt buộc ghi lý do, có lịch sử (`backend/tori/reviews.py:365`).
3. Khách sửa hoặc xóa được đánh giá của mình. Đang bị ẩn thì không sửa được, chỉ xóa được (`backend/tori/reviews.py:258`, `backend/tori/reviews.py:278`).
4. Tên hiển thị do khách tự gõ, không lấy từ tài khoản; email và số điện thoại bị từ chối (`backend/tori/reviews.py:39`).
5. Đánh giá mẫu có nhãn, đứng sau đánh giá thật và không tính vào điểm (`backend/tori/reviews.py:83`, `frontend/src/reviews.tsx:25`). Nội dung mẫu chỉ nói về việc mua hàng, không khen chê sản phẩm có thật (`backend/tori/demo_reviews.py:4`).

## 3.12 Giới hạn của trợ lý

```mermaid
flowchart TB
    q["Câu hỏi"] --> rate{"Quá 12 câu một phút<br/>từ một địa chỉ mạng?"}
    rate -->|có| no["Từ chối, mời thử lại"]
    rate -->|không| budget{"Trợ lý bật, còn lượt,<br/>còn tiền trong ngày và tháng?"}
    budget -->|không| ready["Câu trả lời viết sẵn gần nhất,<br/>không gọi mô hình"]
    budget -->|có| look["Mã tự tìm sản phẩm,<br/>giá, tồn kho, quy định"]
    look --> model["Mô hình viết câu trả lời,<br/>tối đa 4 lần gọi, 20 giây"]
    model --> check{"Từng câu có khớp<br/>với dữ liệu?"}
    check -->|có| show["Hiện cho khách"]
    check -->|"sai ngay câu đầu"| again["Viết lại một lần"]
    check -->|"sai ở câu sau"| drop["Bỏ câu đó"]
    again --> check
```

| Giới hạn | Mức | Nơi ghi |
| --- | --- | --- |
| Câu hỏi mỗi phút từ một địa chỉ mạng | 12, đổi được bằng cấu hình | `backend/tori/auth.py:192` |
| Lượt mỗi ngày của một tài khoản hoặc phiên khách | 30 | `backend/tori/assistant_budget.py:40` |
| Lượt mỗi ngày từ một địa chỉ mạng | 200, đổi được bằng cấu hình | `backend/tori/assistant_budget.py:149` |
| Phần ngân sách ngày mà một địa chỉ mạng dùng được | một phần tư | `backend/tori/assistant_budget.py:42` |
| Số lần gọi mô hình cho một câu hỏi | 4 | `backend/tori/assistant_ai.py:90` |
| Thời gian cho một câu hỏi | 20 giây | `backend/tori/assistant_ai.py:91` |
| Tiền đặt trước cho một câu hỏi | 0,036 US$ | `backend/tori/assistant_ai.py:96` |
| Trần tiền ngày và tháng | 2 US$ và 20 US$ lúc mới cài, quản trị viên đổi được, để trống là không giới hạn | `README.md:231` |

- Tiền được đặt trước dưới khóa rồi mới gọi mô hình, nên nhiều câu hỏi cùng lúc không vượt trần (`backend/tori/assistant_budget.py:123`). Xong thì trả lại phần thừa (`backend/tori/assistant_budget.py:178`).
- Số điện thoại, email, địa chỉ, mã đơn bị lọc trước khi gửi đi, theo mẫu. Tên riêng viết trơn thì có thể lọt (`README.md:215`).
- Trợ lý không trả tiền, hủy, hoàn hay giảm giá được. Nó chỉ đề nghị thêm vào giỏ, khách phải bấm xác nhận (`backend/tori/assistant.py:277`).
- Bước kiểm từng câu (`backend/tori/assistant_ai.py:309`) không phải là chứng minh. Tài liệu ghi một phép thử với 240 câu: lọt 41 trên 120 câu sai, và giữ lại nhầm 8 trên 120 câu đúng (`README.md:200`).

## 3.13 Bán tại quầy

Nhân viên mở ca với số tiền trong két, quét hoặc tìm hàng, thu tiền mặt, in biên lai. Đơn tại quầy là một đơn thường, được trả và nhận trong một bước, nên doanh thu, trả hàng và bảo hành dùng lại mã cũ (`backend/tori/counter.py:3`).

- Chưa mở ca thì không bán được (`backend/tori/counter.py:595`). Giá đổi so với màn hình thì hỏi lại, không thu khác đi (`backend/tori/counter.py:601`).
- Đóng ca: nhập số đếm được, hệ thống so với số dự kiến gồm tiền đầu ca, bán tại quầy, đơn web trả tại cửa hàng và khi giao, trừ tiền hoàn (`backend/tori/counter.py:159`). Nhân viên không thấy số dự kiến trước khi đếm (`backend/tori/counter.py:107`).
- Mất mạng thì không bán được; trang giữ giỏ và không ghi nhận tiền (`README.md:531`).
