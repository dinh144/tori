# 60 câu thầy cô có thể hỏi

Mỗi câu có câu trả lời ngắn và chỗ xem trong code. Số dòng đúng với commit `dd418bc` của `main`, ngày 26/12/2026. Code đổi thì số dòng có thể lệch.

Cách dùng: đọc câu trả lời, mở đúng dòng, rồi **tự nói lại bằng lời của mình**. Câu nào không tự giải thích được thì chưa thuộc.

- **Điểm yếu** là điều nên nhận thẳng. Ngay sau đó nói **Bước tiếp**.
- Code cho biết hệ thống làm gì, không cho biết vì sao nhóm chọn như vậy. Câu "vì sao" ở đây nêu lợi ích nhìn thấy được trong code. Nhóm phải tự xác nhận đó là lý do của mình.
- Tài liệu này không nói ai làm phần nào.

## Kiến trúc

**1. Kiến trúc tổng thể là gì?**
Một máy chủ API viết bằng FastAPI, chia thành nhiều module, dùng chung một cơ sở dữ liệu PostgreSQL. Giao diện là ứng dụng React. Hai tiến trình nền lo thư và thanh toán. Caddy đứng trước, trả tệp web và chuyển `/api` vào máy chủ.
Xem: [`backend/tori/main.py:126`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/main.py#L126) · [`compose.prod.yaml:115`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/compose.prod.yaml#L115) · [`frontend/Caddyfile:60`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/frontend/Caddyfile#L60)

**2. Sao không tách thành microservices?**
Một lần đặt đơn chạm tới giỏ, kho, giờ nhận, lịch xưởng, điểm thưởng và thanh toán. Ở chung một cơ sở dữ liệu thì tất cả nằm trong một giao dịch: xong hết hoặc không có gì.
Điểm yếu: mọi phần chạy và dừng cùng nhau. Bước tiếp: chỉ tách khi đo được một phần cần nhiều máy hơn phần còn lại.
Xem: [`backend/tori/orders.py:496`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/orders.py#L496)

**3. Bấm "Đặt hàng" thì dữ liệu đi đâu?**
Trang thanh toán gửi `POST /orders` kèm một khóa chống gửi trùng. Máy chủ mở giao dịch, khóa giỏ và kho, tính lại giá, ghi đơn, rồi trả mã đơn. Trang chuyển sang trang kết quả.
Xem: [`frontend/src/checkout.tsx:542`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/frontend/src/checkout.tsx#L542) · [`backend/tori/orders.py:822`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/orders.py#L822)

**4. Giao diện quản lý trạng thái thế nào?**
Không dùng Redux. Dữ liệu tải bằng một hook nhỏ có ba trạng thái: đang tải, lỗi, xong. Giỏ hàng nằm trong một React context. Màu và cỡ đang chọn nằm trong địa chỉ trang, nên tải lại không mất.
Xem: [`frontend/src/use-resource.ts:5`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/frontend/src/use-resource.ts#L5) · [`frontend/src/cart.tsx:114`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/frontend/src/cart.tsx#L114) · [`frontend/src/main.tsx:143`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/frontend/src/main.tsx#L143)

**5. Dịch vụ bên ngoài được tách ra sao?**
Thanh toán, thư, tỷ giá đều đi qua một giao diện (Protocol) trong Python. Bản thật gọi dịch vụ, bản giả dùng khi test. Vì vậy test chạy được không cần khóa hay Internet.
Xem: [`backend/tori/payments.py:63`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/payments.py#L63) · [`backend/tori/account_mail.py:525`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/account_mail.py#L525) · [`backend/tori/account_mail.py:673`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/account_mail.py#L673) · [`backend/tori/rates.py:40`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/rates.py#L40)

**6. Việc nền chạy ở đâu?**
Tiến trình thanh toán lặp mỗi 5 giây. Tiến trình thư gửi các thư đang chờ. Bên trong API có một vòng dọn dẹp mỗi 30 giây: đơn tiền mặt quá hạn, món đổi quá hạn, ảnh bỏ dở.
Điểm yếu: vòng dọn dẹp nằm trong API, nên chạy nhiều bản API thì bản nào cũng dọn. Kết quả vẫn đúng nhờ khóa, nhưng tốn việc thừa. Bước tiếp: chuyển nó sang tiến trình nền khi cần nhiều bản API.
Xem: [`backend/tori/worker.py:42`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/worker.py#L42) · [`backend/tori/main.py:89`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/main.py#L89)

## Cơ sở dữ liệu

**7. Có bao nhiêu bảng? Nhóm chính là gì?**
`models.py` khai báo 102 bảng. Các nhóm: sản phẩm và biến thể, kho, giỏ và báo giá, đơn hàng, thanh toán và hoàn tiền, giao nhận, xưởng, tài khoản, trợ lý, nội dung.
Xem: [`backend/tori/models.py:218`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/models.py#L218) · [`backend/tori/models.py:484`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/models.py#L484) · [`backend/tori/models.py:868`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/models.py#L868)

**8. Vì sao là PostgreSQL?**
Code dùng nhiều khả năng của nó: khóa dòng có `SKIP LOCKED`, chỉ mục duy nhất có điều kiện, cột JSONB, trigger, và `pg_trgm` để tìm gần đúng. Đổi sang hệ khác phải viết lại các phần này.
Xem: [`backend/tori/payments.py:172`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/payments.py#L172) · [`backend/tori/models.py:886`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/models.py#L886) · [`backend/migrations/versions/f_knowledge.py:13`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/migrations/versions/f_knowledge.py#L13)

**9. Sản phẩm, màu, cỡ và tồn kho nối nhau thế nào?**
Một `products` có nhiều `variants` (mỗi cỡ và màu là một mã SKU). `inventory` ghi số lượng theo ba khóa: cửa hàng, biến thể và lô. Tên hai ngôn ngữ nằm ở `product_translations`.
Xem: [`backend/tori/models.py:351`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/models.py#L351) · [`backend/tori/models.py:484`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/models.py#L484) · [`backend/tori/models.py:294`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/models.py#L294)

**10. Code sai thì cơ sở dữ liệu có chặn không?**
Có. Số đang giữ không được âm hay vượt số trong kho. Một giỏ chỉ có một đơn thành công. Mỗi món phải thỏa: giá gốc = giảm giá + giá còn lại. Vi phạm thì PostgreSQL từ chối ghi.
Xem: [`backend/tori/models.py:487`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/models.py#L487) · [`backend/tori/models.py:886`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/models.py#L886) · [`backend/tori/models.py:1240`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/models.py#L1240)

**11. Sau này sản phẩm đổi giá hoặc đổi tên, đơn cũ có đổi theo không?**
Không. Lúc đặt, đơn chép lại tên, cỡ, màu, ảnh, giá từng món và cả báo giá. Trang đơn đọc bản chép này.
Xem: [`backend/tori/orders.py:380`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/orders.py#L380) · [`backend/tori/models.py:1212`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/models.py#L1212)

**12. Tiền lưu kiểu gì?**
Số nguyên, theo đơn vị nhỏ nhất: đồng với VND, xu với USD. Không dùng số thực nên không có sai số cộng dồn. Tỷ giá dùng kiểu Numeric và làm tròn nửa lên.
Xem: [`backend/tori/models.py:909`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/models.py#L909) · [`backend/tori/rates.py:103`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/rates.py#L103)

**13. Thay đổi cấu trúc bảng bằng cách nào?**
Bằng 67 tệp migration của Alembic. CI chạy lên mới nhất, so với `models.py`, lùi về đầu, rồi chạy lên lại.
Điểm yếu: lệnh quay lui bản chạy không lùi cơ sở dữ liệu. Bước tiếp: giữ mỗi migration dùng được với bản ngay trước, như README yêu cầu.
Xem: [`.github/workflows/ci.yml:87`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/.github/workflows/ci.yml#L87) · [`README.md:419`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/README.md#L419)

## Giao dịch

**14. Một lần đặt đơn ghi những gì trong cùng một giao dịch?**
Đơn, phần giữ hàng, số tồn kho và sổ kho, khoản thanh toán, giờ nhận, từng món, lịch xưởng, điểm đã dùng, khoản thu cũ và việc cần làm tiếp cho tiến trình nền.
Xem: [`backend/tori/orders.py:835`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/orders.py#L835) · [`backend/tori/orders.py:496`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/orders.py#L496)

**15. Lỗi ở giữa thì sao?**
Mọi thứ đã ghi trong giao dịch bị hủy. Ví dụ: đơn đã thêm, kho đã giữ, nhưng món cho lịch xưởng không còn ở đúng cửa hàng. Hàm báo lỗi và không còn dấu vết nào.
Xem: [`backend/tori/orders.py:783`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/orders.py#L783)

**16. Gọi Stripe lúc nào? Có gọi trong giao dịch không?**
Không gọi lúc đang giữ khóa. Giao dịch đặt đơn chỉ ghi một việc "tạo phiên thanh toán" vào bảng `outbox_jobs`. Tiến trình nền đọc việc đó, gọi Stripe, rồi mở giao dịch khác để ghi kết quả. Mẫu này gọi là transactional outbox.
Xem: [`backend/tori/orders.py:810`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/orders.py#L810) · [`backend/tori/payments.py:400`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/payments.py#L400)

**17. Khách bấm "Đặt hàng" hai lần thì sao?**
Trang gửi cùng một khóa `Idempotency-Key`. Máy chủ thấy khóa đã có thì trả lại đơn cũ. Cùng khóa mà nội dung khác thì báo lỗi. Cơ sở dữ liệu cũng cấm trùng khóa.
Xem: [`backend/tori/orders.py:508`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/orders.py#L508) · [`backend/tori/models.py:872`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/models.py#L872)

**18. Webhook của Stripe đến hai lần hoặc sai thứ tự?**
Mỗi sự kiện chỉ lưu một lần theo mã. Tori chỉ lưu mã và loại, không tin nội dung cũ. Tiến trình nền hỏi lại Stripe trạng thái hiện tại rồi mới xử lý, nên thứ tự đến không quan trọng.
Xem: [`backend/tori/payments.py:95`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/payments.py#L95) · [`backend/tori/stripe_adapter.py:227`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/stripe_adapter.py#L227)

**19. Khách trả tiền sau khi hết 30 phút giữ hàng?**
Tori xem lại: hàng, giờ nhận, tuyến giao, lịch xưởng còn không. Còn đủ thì giữ đơn. Thiếu một thứ thì đóng đơn và lên lịch hoàn toàn bộ.
Xem: [`backend/tori/orders.py:101`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/orders.py#L101) · [`backend/tori/orders.py:1240`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/orders.py#L1240)

**20. Có thể hoàn quá số tiền đã thu không?**
Không. Hàm hoàn tiền khóa khoản đã thu, cộng mọi khoản hoàn trước đó, và chỉ lấy phần còn lại. Không đủ thì báo lỗi.
Xem: [`backend/tori/aftercare.py:163`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/aftercare.py#L163) · [`backend/tori/aftercare.py:211`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/aftercare.py#L211)

## Đồng thời

**21. Hai người cùng mua món cuối?**
Cả hai yêu cầu phải khóa cùng một dòng `inventory`. Người đến sau chờ, đọc lại số tồn, thấy hết và nhận lỗi 409. Có test gửi hai yêu cầu HTTP cùng lúc: một 201, một 409, đúng một đơn.
Xem: [`backend/tori/orders.py:188`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/orders.py#L188) · [`backend/tests/test_class_load.py:85`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tests/test_class_load.py#L85)

**22. Khóa nhiều dòng có bị deadlock không?**
Code khóa theo một thứ tự cố định: giỏ trước đơn, tồn kho theo cửa hàng rồi biến thể rồi lô, lịch xưởng theo cửa hàng rồi ngày. Ai cũng xếp hàng cùng chiều nên tránh được chờ vòng tròn.
Điểm yếu: thứ tự này là quy ước, máy không tự kiểm tra. Bước tiếp: viết thứ tự khóa thành một trang và soát khi duyệt PR.
Xem: [`backend/tori/orders.py:859`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/orders.py#L859) · [`backend/tori/orders.py:196`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/orders.py#L196) · [`backend/tori/workshop.py:136`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/workshop.py#L136)

**23. Cột `revision` dùng làm gì?**
Để phát hiện hai người sửa cùng một thứ. Màn hình gửi lại số revision đã thấy. Nếu trong lúc đó có người sửa, số không khớp và máy chủ từ chối thay vì ghi đè.
Xem: [`backend/tori/staff_operations.py:260`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/staff_operations.py#L260) · [`backend/tori/checkout.py:605`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/checkout.py#L605)

**24. Thêm vào giỏ có giữ hàng không?**
Không, và trang giỏ ghi rõ điều này. Hàng chỉ được giữ khi đặt đơn: đơn thẻ giữ tối đa 30 phút, đơn tiền mặt trừ kho ngay.
Xem: [`frontend/src/cart.tsx:34`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/frontend/src/cart.tsx#L34) · [`backend/tori/orders.py:788`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/orders.py#L788)

**25. Hai tiến trình nền có lấy trùng việc không?**
Không. Khi lấy việc, tiến trình bỏ qua dòng đang bị khóa. Việc được "thuê" có hạn và có số thế hệ. Tiến trình chậm quá hạn thì số thế hệ đã đổi và kết quả của nó bị bỏ.
Xem: [`backend/tori/payments.py:156`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/payments.py#L156) · [`backend/tori/payments.py:215`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/payments.py#L215)

**26. Ai trả lại hàng của đơn quá hạn?**
Ba nơi: vòng 30 giây trong API cho đơn tiền mặt, tiến trình thanh toán, và ngay trước khi có người đặt đơn mới cần đúng món đó. Mỗi đơn hết hạn trong giao dịch riêng, một đơn lỗi không chặn đơn khác.
Xem: [`backend/tori/orders.py:1023`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/orders.py#L1023) · [`backend/tori/main.py:84`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/main.py#L84)

**27. Bao nhiêu người dùng cùng lúc được?**
Có test 200 yêu cầu đọc cùng lúc và 100 luồng xem tồn kho trong khi vẫn đặt được đơn. Mỗi lúc tối đa 10 yêu cầu dùng cơ sở dữ liệu. Ai chờ quá 10 giây nhận lỗi 503 và được mời thử lại.
Điểm yếu: đây là test trên máy phát triển, repo chưa ghi con số đo trên máy chủ thật. Bước tiếp: đo thời gian trả lời trên máy chủ và ghi lại kết quả.
Xem: [`backend/tests/test_class_load.py:222`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tests/test_class_load.py#L222) · [`backend/tests/test_class_load.py:149`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tests/test_class_load.py#L149) · [`backend/tori/db.py:38`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/db.py#L38)

## Bảo mật nói chung

**28. Mật khẩu lưu thế nào?**
Chỉ lưu chuỗi băm Argon2, không lưu mật khẩu. Đăng nhập sai với tài khoản có thật hay không có thật đều nhận cùng một câu trả lời.
Xem: [`backend/tori/auth.py:80`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/auth.py#L80) · [`backend/tori/auth.py:441`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/auth.py#L441)

**29. Phiên đăng nhập hoạt động ra sao?**
Máy chủ tạo một chuỗi ngẫu nhiên, đặt vào cookie `Secure`, `HttpOnly`, `SameSite=Lax`. Cơ sở dữ liệu chỉ lưu bản băm. Phiên dài 7 ngày. Đổi vai trò hoặc khóa tài khoản thì trigger xóa mọi phiên của người đó.
Xem: [`backend/tori/auth.py:336`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/auth.py#L336) · [`backend/migrations/versions/0002_limit_sign_in_attempts_and_revoke_stale_.py:28`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/migrations/versions/0002_limit_sign_in_attempts_and_revoke_stale_.py#L28)

**30. Phân quyền kiểm tra ở đâu?**
Ở máy chủ, trong từng đường dẫn. Có ba vai trò: khách, nhân viên, quản trị. Nhân viên gắn với một cửa hàng. Ẩn nút trên trang chỉ để dễ dùng, không phải lớp bảo vệ.
Xem: [`backend/tori/fulfilment.py:530`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/fulfilment.py#L530) · [`backend/tori/fulfilment.py:541`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/fulfilment.py#L541) · [`backend/tori/models.py:75`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/models.py#L75)

**31. Chống các lỗi web phổ biến thế nào?**
Yêu cầu thay đổi dữ liệu phải đến từ đúng địa chỉ của trang. Truy vấn dùng tham số của SQLAlchemy. React tự thoát chữ. Caddy gửi chính sách nội dung (CSP), trình duyệt chỉ chạy script từ Tori và Stripe.
Xem: [`backend/tori/auth.py:152`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/auth.py#L152) · [`frontend/Caddyfile:45`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/frontend/Caddyfile#L45)

**32. Tori có thấy số thẻ không?**
Không. Ô nhập thẻ là của Stripe, chạy trong khung riêng. Máy chủ chỉ nhận mã phiên và trạng thái. Tori chỉ chấp nhận khóa thử nghiệm, nên không thu tiền thật được.
Xem: [`frontend/src/card-confirmation.tsx:84`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/frontend/src/card-confirmation.tsx#L84) · [`backend/tori/stripe_request.py:24`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/stripe_request.py#L24)

**33. Khách muốn lấy hoặc xóa dữ liệu của mình?**
Khách tải được một tệp dữ liệu. Khách gửi yêu cầu xóa, quản trị viên xác nhận. Còn đơn, hoàn tiền hay bảo hành dang dở thì chưa xóa được. Khi xóa, chữ riêng tư bị thay, còn số liệu đơn hàng ở lại cho sổ sách.
Xem: [`backend/tori/account_export.py:618`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/account_export.py#L618) · [`backend/tori/account_deletion.py:235`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/account_deletion.py#L235) · [`backend/tori/account_deletion.py:404`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/account_deletion.py#L404)

**34. Hệ thống còn điểm yếu bảo mật nào?**
Hỏi nhóm. Repo công khai nên tài liệu này không ghi chi tiết. Khi trả lời, chỉ nói điều nhóm đã kiểm tra, và đừng nói "an toàn tuyệt đối".

## Kiểm thử

**35. Có những loại test nào?**
Test máy chủ với PostgreSQL thật, test đơn vị giao diện, test trình duyệt cho cỡ máy tính và điện thoại, so ảnh giao diện, kiểm tra khả năng tiếp cận, dò lỗi API tự động, và test app Android.
Xem: [`.github/workflows/ci.yml:90`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/.github/workflows/ci.yml#L90) · [`frontend/playwright.config.ts:31`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/frontend/playwright.config.ts#L31) · [`frontend/e2e/visual.spec.ts:17`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/frontend/e2e/visual.spec.ts#L17) · [`.github/workflows/ci.yml:273`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/.github/workflows/ci.yml#L273)

**36. Có bao nhiêu test?**
Đếm ngày 26/12/2026: 92 tệp test máy chủ, 26 tệp test đơn vị giao diện (178 test, chạy đều đạt), 68 tệp test trình duyệt, 21 tệp test Android. Số tệp không nói lên chất lượng, hãy mở một test và giải thích nó.
Đếm lại: `ls backend/tests/test_*.py | wc -l`, `cd frontend && pnpm test`.
Xem: [`frontend/package.json:12`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/frontend/package.json#L12)

**37. Test tính tiền thế nào cho chắc?**
Dùng test theo tính chất: máy tự sinh nhiều đầu vào và kiểm tra luật luôn đúng. Ví dụ: phần giảm giá chia cho từng món phải cộng lại đúng bằng tổng giảm và không vượt giá món nào.
Xem: [`backend/tests/test_properties_money.py:55`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tests/test_properties_money.py#L55) · [`backend/tori/discounts.py:139`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/discounts.py#L139)

**38. Test tranh chấp có thật sự chạy cùng lúc không?**
Có. Test mở hai luồng, dùng một rào chắn (Barrier) để cả hai cùng gửi, trên PostgreSQL thật. Mỗi tiến trình test có bản sao cơ sở dữ liệu riêng.
Xem: [`backend/tests/test_checkout.py:1134`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tests/test_checkout.py#L1134) · [`backend/tests/conftest.py:38`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tests/conftest.py#L38)

**39. Test có gọi Stripe hay AI thật không?**
Không. Test trình duyệt thay mọi lệnh gọi Stripe bằng bản giả, trợ lý cũng có bản giả.
Điểm yếu: bản giả có thể khác dịch vụ thật. Bước tiếp: trước buổi bảo vệ, chạy tay một đơn bằng thẻ thử và một câu hỏi thật, ghi lại kết quả.
Xem: [`frontend/e2e/start-api.sh:39`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/frontend/e2e/start-api.sh#L39) · [`README.md:275`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/README.md#L275)

**40. Độ bao phủ test là bao nhiêu?**
CI có đo và báo cáo, nhưng chưa bắt buộc mức tối thiểu. Ghi chú trong CI hẹn bật mức 80% cho dòng mới từ 03/01/2027. Con số hiện tại: xem báo cáo của lần CI gần nhất, đừng đoán.
Điểm yếu: độ bao phủ giảm mà CI vẫn xanh. Bước tiếp: bật mức tối thiểu như đã hẹn.
Xem: [`.github/workflows/ci.yml:94`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/.github/workflows/ci.yml#L94)

## Triển khai

**41. Gộp code vào `main` thì chuyện gì xảy ra?**
GitHub Actions chạy lại kiểm tra trên đúng commit đó. Đạt hết thì gửi mã commit tới máy chủ qua AWS Systems Manager. Máy chủ chỉ nhận commit đang đứng đầu `main`, rồi build, sao lưu, chạy migration và đổi bản.
Xem: [`.github/workflows/deploy.yml:20`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/.github/workflows/deploy.yml#L20) · [`deploy-entry.sh:19`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/deploy-entry.sh#L19) · [`deploy.sh:151`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/deploy.sh#L151)

**42. Bản mới hỏng thì sao?**
API và trang phải báo khỏe trong 90 giây. Không thì lệnh tự chạy lại bản cũ. Muốn lùi bằng tay có `./rollback.sh`. Lệnh này từ chối khi cơ sở dữ liệu có loại dữ liệu mà bản cũ sẽ hiểu sai.
Xem: [`deploy.sh:34`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/deploy.sh#L34) · [`deploy.sh:64`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/deploy.sh#L64) · [`deploy.sh:107`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/deploy.sh#L107)

**43. Cập nhật có làm ngừng trang không?**
Có, khoảng 10 giây theo tài liệu triển khai.
Điểm yếu: chỉ có một máy chủ, máy hỏng là trang ngừng. Bước tiếp: chạy hai bản API sau bộ cân bằng tải và tách cơ sở dữ liệu ra máy riêng.
Xem: [`DEPLOY.md:207`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/DEPLOY.md#L207)

**44. Sao lưu thế nào?**
Trước mỗi lần lên bản mới, và mỗi đêm nếu đã đặt lịch theo hướng dẫn, máy tạo một tệp gồm cơ sở dữ liệu và ảnh. Giữ 7 bản mới nhất và bản cuối của 7 ngày gần nhất. Có lệnh phục hồi thử vào cơ sở dữ liệu khác mà không chạm bản đang chạy.
Điểm yếu: tệp nằm cùng ổ đĩa với trang, và không ai được báo khi sao lưu đêm bị lỗi. Máy chủ thật đã đặt lịch chưa: hỏi nhóm. Bước tiếp: tự chép ra máy khác và gửi báo động.
Xem: [`backup.sh:20`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backup.sh#L20) · [`restore.sh:6`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/restore.sh#L6) · [`DEPLOY.md:151`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/DEPLOY.md#L151)

**45. Trang hỏng thì ai biết?**
Mỗi 2 giờ, một workflow mở trang thật, đọc danh sách hàng, giá, một mô hình 3D và hạn chứng chỉ. Lỗi thì tự mở issue, hết lỗi thì tự đóng.
Điểm yếu: chỉ đọc, không thử đặt đơn, và có thể biết chậm 2 giờ. Bước tiếp: kiểm tra dày hơn và thử đặt đơn trên một bản thử.
Xem: [`.github/workflows/live.yml:6`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/.github/workflows/live.yml#L6) · [`.github/workflows/live.yml:83`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/.github/workflows/live.yml#L83)

**46. Vì sao dùng Docker và Caddy?**
Docker giữ môi trường giống nhau, ảnh nền được ghim theo mã băm. Caddy tự lấy chứng chỉ HTTPS, nén tệp và gửi các tiêu đề bảo vệ. Cơ sở dữ liệu nằm trong mạng nội bộ, không mở ra ngoài.
Xem: [`backend/Dockerfile:2`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/Dockerfile#L2) · [`frontend/Caddyfile:15`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/frontend/Caddyfile#L15) · [`compose.prod.yaml:163`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/compose.prod.yaml#L163)

## 3D

**47. 3D làm bằng gì?**
three.js qua React Three Fiber. Có 54 tệp GLB, nén hình bằng Draco, đo theo mét. Khách kéo chuột, vuốt hoặc dùng phím mũi tên để xoay.
Xem: [`frontend/src/model-scene.tsx:17`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/frontend/src/model-scene.tsx#L17) · [`frontend/src/live-model.ts:13`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/frontend/src/live-model.ts#L13) · [`frontend/src/model-scene.tsx:166`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/frontend/src/model-scene.tsx#L166)

**48. 3D có làm trang chậm không?**
Ảnh hiện trước. Code 3D chỉ tải khi hình ở gần màn hình. Mỗi lúc chỉ một cảnh 3D. Chỉ vẽ lại khi có chuyển động. Khách bật tiết kiệm dữ liệu hoặc giảm chuyển động thì trang giữ ảnh.
Điểm yếu: repo chưa ghi số đo tốc độ trên điện thoại yếu. Bước tiếp: đo trên một máy thật và ghi lại.
Xem: [`frontend/src/live-model.ts:102`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/frontend/src/live-model.ts#L102) · [`frontend/src/live-model.ts:113`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/frontend/src/live-model.ts#L113) · [`frontend/src/model-scene.tsx:234`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/frontend/src/model-scene.tsx#L234) · [`frontend/src/media.tsx:109`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/frontend/src/media.tsx#L109)

**49. Mô hình có đúng với xe thật không?**
Nhóm dựng theo ảnh của hãng. Mặt nào không có ảnh thì để trơn hoặc ước lượng. Ba món bắt đầu từ công cụ chuyển ảnh thành 3D rồi sửa lại.
Điểm yếu: mỗi xe chỉ có mô hình một màu, và 1 trong 25 xe (Canyon Strive:ON CFR) chưa có. Không dùng mô hình để đo kích thước. Bước tiếp: thêm màu và món còn thiếu.
Xem: [`THIRD_PARTY.md:108`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/THIRD_PARTY.md#L108) · [`THIRD_PARTY.md:129`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/THIRD_PARTY.md#L129)

**50. Xem xe trong phòng thật (AR) được không?**
Trên web, nút AR chỉ hiện khi trình duyệt hỗ trợ WebXR và mô hình có kích thước thật. App Android dùng ARCore.
Điểm yếu: nút AR trên web tự ghi "chưa thử trên máy thật". iPhone chưa có AR trên web: kho chưa có tệp USDZ nào. Bước tiếp: thử trên một máy Android thật, rồi xuất một mẫu USDZ cho iPhone.
Xem: [`frontend/src/live-model.ts:105`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/frontend/src/live-model.ts#L105) · [`mobile/app/src/main/kotlin/vn/tori/shop/feature/ar/ArScreen.kt:33`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/mobile/app/src/main/kotlin/vn/tori/shop/feature/ar/ArScreen.kt#L33)

## Trợ lý AI

**51. Trợ lý hoạt động thế nào?**
Ba bước. Code tìm sản phẩm và câu trả lời liên quan. Mô hình Claude Haiku viết câu trả lời. Code đối chiếu từng câu với dữ liệu trước khi cho khách thấy.
Xem: [`backend/tori/assistant_ai.py:463`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/assistant_ai.py#L463) · [`backend/tori/assistant_ai.py:627`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/assistant_ai.py#L627) · [`backend/tori/assistant_ai.py:319`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/assistant_ai.py#L319)

**52. Nó có bịa giá không?**
Giá, tồn kho, cỡ được so với dữ liệu. Câu mở đầu sai thì mô hình viết lại một lần, câu sai ở sau bị bỏ.
Điểm yếu: bước kiểm tra không bắt được hết. README ghi kết quả đo trên 240 câu: lọt 41 trong 120 câu sai, và giữ nhầm 8 trong 120 câu đúng. Bước tiếp: thêm mẫu câu sai vào bộ đo và đo lại.
Xem: [`README.md:202`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/README.md#L202) · [`backend/tori/assistant_grounding.py:713`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/assistant_grounding.py#L713)

**53. Trợ lý có tự mua hàng hay hoàn tiền không?**
Không. Nó có bảy công cụ, và không công cụ nào trả tiền, hủy hay hoàn tiền. Nó chỉ đề nghị thêm món vào giỏ, khách phải bấm xác nhận. Lúc bấm, máy chủ kiểm tra lại giá và hàng.
Xem: [`backend/tori/assistant_tools.py:81`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/assistant_tools.py#L81) · [`backend/tori/assistant.py:277`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/assistant.py#L277)

**54. Tốn bao nhiêu tiền? Hết tiền thì sao?**
Mặc định tối đa 2 USD mỗi ngày và 20 USD mỗi tháng, quản trị viên đổi được. Trước mỗi câu, hệ thống giữ trước mức tốn cao nhất, xong mới tính lại số thật. Hết hạn mức hoặc không có khóa thì khung chat trả lời bằng câu cửa hàng đã viết sẵn.
Xem: [`backend/tori/models.py:1925`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/models.py#L1925) · [`backend/tori/assistant_budget.py:130`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/assistant_budget.py#L130) · [`backend/tori/assistant_ai.py:582`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/assistant_ai.py#L582)

**55. Dữ liệu nào của khách được gửi cho AI?**
Câu hỏi và tối đa sáu lượt hỏi trước, sau khi đã lọc bỏ số điện thoại, email, địa chỉ và số thẻ theo mẫu. Khách đăng nhập hỏi đơn của mình thì gửi thêm trạng thái đơn. Trang nhắc khách đừng nhập thông tin riêng.
Lọc theo mẫu không phải là bảo đảm tuyệt đối. Chi tiết giới hạn: hỏi nhóm.
Xem: [`backend/tori/assistant_privacy.py:212`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/assistant_privacy.py#L212) · [`backend/tori/assistant_tools.py:338`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/assistant_tools.py#L338)

## Android

**56. App Android làm gì?**
Viết bằng Kotlin và Jetpack Compose. Có danh sách hàng, trang xe, giỏ, đơn hàng, trả hàng kèm ảnh, bảo hành, đặt lịch thử xe, nhắc lịch, 3D và AR. Trả tiền, đổi lịch, hủy đơn mở trang web ngay trong app.
Xem: [`mobile/app/src/main/kotlin/vn/tori/shop/MainActivity.kt:139`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/mobile/app/src/main/kotlin/vn/tori/shop/MainActivity.kt#L139) · [`mobile/README.md:17`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/mobile/README.md#L17)

**57. App và web có chung giỏ hàng không?**
Có, khi trang thanh toán mở trong app. App dùng cùng API và cùng kho cookie với phần web bên trong app, nên giỏ và đăng nhập đi theo. App không bao giờ thấy số thẻ.
Điểm yếu: chưa đăng nhập Google hay Facebook trong app được. Bước tiếp: dùng cách đăng nhập qua trình duyệt của máy rồi quay về app.
Xem: [`mobile/app/src/main/kotlin/vn/tori/shop/data/api/WebCookies.kt:22`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/mobile/app/src/main/kotlin/vn/tori/shop/data/api/WebCookies.kt#L22) · [`mobile/app/src/main/kotlin/vn/tori/shop/feature/web/WebScreen.kt:56`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/mobile/app/src/main/kotlin/vn/tori/shop/feature/web/WebScreen.kt#L56)

**58. API đổi thì app có hỏng không? App đã hoàn thiện chưa?**
Có bản chép cấu trúc API trong repo. Test máy chủ báo khi API lệch bản chép, test app báo khi app lệch.
Điểm yếu: app là bản 0.1.0. Nút 3D ở trang xe cần đường dẫn mô hình từ API, mà dữ liệu mẫu chưa có dòng nào, nên hiện chỉ mở 3D qua danh sách mẫu của bản thử. Bước tiếp: ghi các mô hình của web vào bảng `product_media`. Kết quả thử trên điện thoại thật: hỏi nhóm.
Xem: [`mobile/app/src/test/kotlin/vn/tori/shop/ContractTest.kt:36`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/mobile/app/src/test/kotlin/vn/tori/shop/ContractTest.kt#L36) · [`mobile/app/src/main/kotlin/vn/tori/shop/feature/bike/BikeScreen.kt:122`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/mobile/app/src/main/kotlin/vn/tori/shop/feature/bike/BikeScreen.kt#L122) · [`mobile/app/build.gradle.kts:26`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/mobile/app/build.gradle.kts#L26)

## Lựa chọn và giới hạn

**59. Dữ liệu trong cửa hàng có thật không?**
Tên, thông số, ảnh và giá của 84 sản phẩm (25 xe) lấy từ trang của hãng và cửa hàng, có ghi nguồn. 19 giá đổi từ tiền nước ngoài và có dấu "≈". Tồn kho, đơn mẫu, giao hàng là mô phỏng. Đánh giá mẫu mang nhãn riêng và không tính vào điểm sao.
Xem: [`backend/data/catalogue-real.json:52`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/data/catalogue-real.json#L52) · [`backend/tori/catalogue.py:333`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/catalogue.py#L333) · [`backend/tori/reviews.py:83`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/reviews.py#L83)

**60. Nếu có thêm thời gian, nhóm sửa gì trước?**
Bốn điều nhìn thấy trong code:
- Tồn kho ban đầu của dữ liệu mẫu ghi thẳng vào `inventory`, không có dòng trong sổ kho, nên chỉ cộng sổ thì không ra số tồn. Bước tiếp: ghi nhập kho đầu kỳ.
- Máy chủ có luồng đẩy tồn kho trực tiếp, nhưng trang web chưa dùng; trang Cửa hàng hỏi lại mỗi 10 giây. Bước tiếp: dùng luồng này hoặc bỏ nó.
- Không lưu giờ thẻ bị trừ tiền, nên doanh thu thẻ tính theo ngày đặt. Bước tiếp: thêm cột giờ thu tiền.
- Vài chỗ đọc hết rồi mới lọc, chỉ hợp với cửa hàng nhỏ. Code ghi chú bằng chữ `shortcut:`. Bước tiếp: chuyển vào SQL khi dữ liệu lớn.

Xem: [`backend/tori/real_catalogue.py:287`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/real_catalogue.py#L287) · [`backend/tori/public_stock.py:331`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/public_stock.py#L331) · [`frontend/src/stores.tsx:118`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/frontend/src/stores.tsx#L118) · [`backend/tori/revenue.py:151`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/revenue.py#L151) · [`backend/tori/public_stock.py:187`](https://github.com/dinh144/tori/blob/23db2cfb8dc59385d2bca2fa8b1ee9978b136e72/backend/tori/public_stock.py#L187)
