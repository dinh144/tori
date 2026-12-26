# 6. Lý do chọn kỹ thuật và giới hạn

Phần này chỉ ghi lý do mà kho mã nói ra, trong chú thích, tài liệu hoặc cấu trúc. Chỗ kho mã không nói thì ghi "không rõ" để nhóm tự bổ sung.

## 6.1 Lý do có dẫn chứng

| Lựa chọn | Lý do kho mã ghi lại | Dẫn chứng |
| --- | --- | --- |
| Đóng băng báo giá rồi so lại lúc đặt | Khách trả đúng giá đã xem; giá, kho hay lịch đổi thì báo `quote_changed` thay vì thu khác đi | `backend/tori/orders.py:623` |
| Ghi việc gửi ra ngoài vào `outbox_jobs` cùng giao dịch với đơn | Mất tiến trình giữa chừng thì việc vẫn còn, có hạn thuê để người khác nhận lại | `backend/tori/orders.py:793`, `backend/tori/payments.py:156` |
| Webhook chỉ lưu, tiến trình nền đọc lại Stripe | Nội dung sự kiện không được dùng làm bằng chứng trả tiền | `backend/tori/payments.py:441` |
| Một dòng cho mỗi chiếc hàng | Tính được hoàn tiền, trả hàng, bảo hành theo chiếc | `backend/tori/models.py:983`, `backend/tori/models.py:1145` |
| Tiền là số nguyên theo đơn vị nhỏ nhất | Làm tròn một chỗ duy nhất, từ VND sang cent | `backend/tori/rates.py:95` |
| Từ chối bán bằng USD khi tỷ giá cũ quá 3 ngày | Không thu tiền theo tỷ giá cũ | `backend/tori/checkout.py:1111`, commit `617fcfa` |
| Lưu bằng chứng lắp vừa theo từng lô hàng | Chỉ nhận lắp khi có số đo thật cho đúng cặp hàng; thu hồi được | `backend/tori/hardware_fit.py:320`, `backend/tori/fit_withdrawal.py:171` |
| Ảnh trả hàng để trong PostgreSQL | Không lẫn vào thư mục ảnh công khai | `backend/tori/models.py:1232` |
| Giải mã từng ảnh một | Trần bộ nhớ của bộ giải mã gần bằng cả container | `backend/tori/product_photos.py:42`, `compose.prod.yaml:65` |
| Một lần đọc tồn kho dùng chung cho mọi kết nối | Số truy vấn không tăng theo số người xem | `backend/tori/public_stock.py:301` |
| Từng câu của trợ lý được so với bản ghi đã đọc trong lượt | Mô hình có thể bịa giá hoặc quy định. Sai ngay câu đầu thì viết lại một lần, sai về sau thì bỏ câu đó | `backend/tori/assistant_ai.py:309`, `README.md:156` |
| Đặt trước chi phí trợ lý trước khi gọi | Hai lượt hỏi cùng lúc không vượt trần chi | `backend/tori/assistant_budget.py:123` |
| Giới hạn đăng nhập theo cả địa chỉ và tài khoản | Cả lớp dùng chung một mạng vẫn đăng nhập được | `backend/tori/auth.py:106` |
| Tối đa 10 yêu cầu cùng giữ kết nối cơ sở dữ liệu | Trước đó, khi đông người, yêu cầu đã xong vẫn giữ kết nối và chờ luồng, còn mọi luồng chờ kết nối | `backend/tori/db.py:57` |
| Vị trí người giao tính từ đồng hồ, không ghi mỗi giây | Chỉ ghi khi tốc độ đổi, phần còn lại suy ra từ đồng hồ | `backend/tori/delivery_trips.py:132` |
| Bản đồ và đường đi đặt sẵn trên máy chủ | Mọi thứ bản đồ cần lấy từ chính máy chủ; chính sách CSP chỉ cho kết nối về cùng tên miền và Stripe | `frontend/src/trip-map.tsx:11`, `frontend/Caddyfile:45` |
| Đặt cọc 10% cho đơn trên 99.999.999 ₫ | Stripe ghi số tiền có tối đa tám chữ số | `backend/tori/discounts.py:137` |
| Khoản hoàn chỉ đóng bằng tay sau khi hỏi lại Stripe | Tranh chấp hoặc lệnh hoàn trên trang Stripe cũng có thể đã trả tiền | `backend/tori/held_refunds.py:194` |
| Triển khai qua AWS Systems Manager và OIDC | Không lưu khóa trên GitHub, máy không phải mở thêm cổng | `.github/workflows/deploy.yml:28`, `DEPLOY.md:242`, commit `1bb1279` |
| HSTS chỉ 1 ngày | Tên miền dưới `sslip.io` dùng chung hạn mức chứng chỉ với người khác, khó đảo lại | `frontend/Caddyfile:32` |
| Nén mô hình 3D bằng Draco, tự phục vụ bộ giải nén | Mô hình giảm từ 39,6 MB còn 8,3 MB; CSP chặn CDN mặc định | commit `0e80f79` |
| Chặn máy tìm kiếm | Trang của sinh viên có tên hãng thật | `frontend/Caddyfile:28` |
| Ghim phiên bản bằng mã băm | Đổi phiên bản phải đi cùng commit đổi mã ghim | `README.md:330` |
| Trang web dùng chung cookie với API, không CORS | Vite và Caddy đều chuyển `/api` về cùng tên miền | `frontend/vite.config.ts:134`, `frontend/Caddyfile:59` |

Cách khóa để không bán trùng: mọi đường đặt đơn, thu tiền, hết hạn đều khóa `checkouts` trước rồi tới `orders` (`backend/tori/orders.py:843`), và khóa tồn kho theo một thứ tự cố định (`backend/tori/orders.py:193`). Khung giờ có số chỗ kiểm lại dưới khóa (`backend/tori/workshop.py:50`).

## 6.2 Không rõ từ kho mã

- Vì sao chọn FastAPI, React, PostgreSQL, Kotlin, Caddy thay cho lựa chọn khác: không rõ. Kho mã không có bản ghi quyết định kỹ thuật.
- Vì sao có ứng dụng Android riêng, và kế hoạch đưa lên kho ứng dụng: không rõ. Tài liệu chỉ nói bản `beta` cho người thử (`mobile/README.md:10`).
- Số người dùng dự kiến và mục tiêu tốc độ: không rõ. Có kiểm thử cả lớp cùng mở trang (`backend/tests/test_class_load.py:210`), nhưng đó là phép thử, không phải mục tiêu.
- Chi phí vận hành thật, cấu hình thật của máy chủ, tính năng nào đang bật trên trang thật: không rõ. Các khóa nằm trong `.env.prod`, không có trong kho.
- Bản sao lưu thật đã được khôi phục thử lần nào chưa: không rõ.
- Vì sao chọn mức 20.000.000 ₫ để quản trị viên duyệt giá xe cũ, 10% tiền cọc và 7 ngày giữ hàng: không rõ, kho mã chỉ ghi các con số (`backend/tori/after_sale.py:627`).
- Phân công từng thành viên: cố ý không đưa vào tài liệu này.

## 6.3 Giới hạn đã biết

**Do nhóm chủ động chọn**

- Chỉ nhận khóa Stripe thử nghiệm, nên chưa thu tiền thật được (`backend/tori/stripe_request.py:23`, `backend/tori/stripe_adapter.py:50`).
- Thư đi vào hộp thử Mailtrap, không tới khách thật (`backend/tori/account_mail.py:457`, `DEPLOY.md:139`).
- Tiền mặt có đủ màn hình, nhưng tắt trong cấu hình mẫu của máy chủ (`.env.prod.example:10`).
- Chuyển khoản chỉ nhận tài khoản ảo của chế độ thử SePay (`@@backend/tori/bank_transfer.py:22`).
- Giao hàng là mô phỏng, không nối hãng vận chuyển (`backend/tori/delivery_trips.py:1`).
- Khoảng 80 đánh giá mẫu và 400 đơn mẫu có nhãn riêng khi nạp dữ liệu trình diễn (`DEPLOY.md:105`, `DEPLOY.md:103`).
- Tồn kho, giờ nhận hàng và lịch xưởng là dữ liệu giả lập (`README.md:101`).

**Do thiết kế hiện tại**

- Một máy chủ, một container API, sao lưu nằm cùng ổ đĩa với trang (`compose.prod.yaml:41`, `DEPLOY.md:150`). Có hai cửa hàng trong giả định của lệnh hủy, tối đa 2 kiện mỗi lần (`backend/tori/aftercare.py:69`).
- Muốn chạy nhiều bản API phải dùng chung ổ ảnh và chỉ bật tỷ giá ở một bản (`README.md:438`, `README.md:131`).
- Khách không tự hủy được đơn thẻ đang chờ trả tiền. API trả `order_not_accepted`, khách phải chờ hết hạn (`backend/tori/aftercare.py:429`).
- Trả khách bằng tay sau khi đóng một khoản hoàn bị giữ là việc ngoài hệ thống. Trang không nhắc lại nếu quên (`README.md:274`).
- Đơn bị treo vì Stripe trả bản ghi sai hoặc thiếu vẫn phải xử lý bằng lệnh, chưa có nút (`README.md:278`).
- Đơn thẻ hoặc chuyển khoản đang chờ tiền thì giữ hàng tối đa 30 phút, không gia hạn được (`backend/tori/orders.py:98`).
- Doanh thu tính theo tiền thu, không có giá nhập nên không tính được lãi. Ngày của tiền thẻ là ngày đặt đơn, vì không lưu giờ thu (`backend/tori/revenue.py:161`).
- Phần tiền mặt của đơn đặt cọc luôn được tính vào két, kể cả khi nhân viên ghi mã tham chiếu (`@@backend/tori/counter.py:130`).
- Bản đồ giao hàng chỉ có đường tới các phường của TP. Hồ Chí Minh và Hà Nội (`backend/tori/delivery_trips.py:221`).
- Bước kiểm câu trả lời của trợ lý chỉ nhận ra những cách nói đã biết. Trong phép thử ghi ở tài liệu, 41 trên 120 câu sai vẫn lọt (`README.md:172`).
- Chưa có nút khóa tài khoản trong trang quản trị (`DEPLOY.md:115`).
- Trò chuyện hỏi lại 2,5 giây một lần, không phải thời gian thực (`frontend/src/support.tsx:95`).
- Người đã nhận cuộc trò chuyện mà vắng thì không ai khác nhận thay được, trừ khi tài khoản đó bị khóa hoặc mất vai trò (`backend/tori/support.py:119`, `backend/tori/support.py:389`).
- `rollback.sh` không lùi cơ sở dữ liệu và chỉ quay về một bản (`DEPLOY.md:265`, `deploy.sh:43`).

**Nhóm đánh dấu `shortcut:` trong mã**

| Giới hạn | Nơi ghi |
| --- | --- |
| Danh sách xóa tài khoản tính lại điều kiện cho mọi yêu cầu ở mỗi trang | `backend/tori/account_deletion.py:336` |
| Ảnh đã gỡ vẫn chiếm chỗ và tính vào trần 100 ảnh | `backend/tori/product_photos.py:38` |
| Tìm ảnh trong đơn phải quét cả bảng | `backend/tori/product_photos.py:337` |
| Hàng chờ bảo hành chỉ hiện 100 yêu cầu cũ nhất | `backend/tori/warranty.py:368` |
| Bảo hành trả bằng thẻ tính từ lúc đặt đơn, vì không lưu giờ thu tiền | `backend/tori/warranty.py:180` |
| Bàn dựng xe lấy một biến thể có giá đại diện cho cả món | `backend/tori/bench.py:47` |
| Không so bề rộng vành khi xét độ vừa | `backend/tori/spec_fit.py:298` |
| Ca thu ngân cộng tiền bằng cách đọc lịch sử, chưa có chỉ mục theo giờ | `@@backend/tori/counter.py:139` |
| Đếm đơn mở theo số điện thoại phải đọc mọi đơn đang mở | `backend/tori/checkout.py:425` |
| Đọc lại tối đa 1.000 giao dịch chuyển khoản mỗi ngày | `@@backend/tori/sepay.py:255` |
| Lượt xem và gợi ý mua thêm đếm trong từng tiến trình API | `@@backend/tori/popularity.py:49`, `@@backend/tori/suggestions.py:53` |
| Tìm tồn kho đọc hết kết quả rồi mới chia trang | `backend/tori/public_stock.py:187` |
| Ứng dụng Android chỉ tải tối đa 100 xe | `mobile/app/src/main/kotlin/vn/tori/shop/data/api/ToriApi.kt:38` |

Các chú thích `shortcut:` còn lại nằm ở `backend/tori/assistant_grounding.py:6`, `backend/tori/assistant_shop.py:6`, `backend/tori/checkout.py:1129`, `@@frontend/src/use-scans.ts:3`, `mobile/app/src/main/kotlin/vn/tori/shop/MainActivity.kt:255` và `mobile/app/src/main/kotlin/vn/tori/shop/feature/visit/TestRideViewModel.kt:141`.

## 6.4 Điểm chưa nhất quán thấy khi đọc mã

Các điểm này chưa được sửa. Chúng được ghi lại để nhóm xem xét.

1. Hai tuyến gọi `expire_due` trước khi kiểm quyền: sửa khung giờ (`backend/tori/fulfilment.py:1189`) và đặt lịch nhận hàng (`backend/tori/fulfilment.py:818`). Người chưa đăng nhập vẫn kích được một lượt dọn đơn quá hạn, tối đa 100 đơn. Không sai dữ liệu, vì chỉ dọn đơn đã quá hạn, nhưng tốn tài nguyên. Hàng chờ nhận hàng đã làm đúng thứ tự (`backend/tori/staff_pickup_queue.py:55`).
2. Người chưa đăng nhập gọi tuyến quản trị thì có tuyến trả 401, có tuyến trả 403 (`backend/tori/auth.py:391`, `backend/tori/fulfilment.py:451`).
3. Kiểm quyền quản trị được viết ở nhiều nơi khác nhau (`backend/tori/admin.py:48`, `backend/tori/journal.py:24`, `backend/tori/fulfilment.py:444`, `backend/tori/assistant_budget.py:248`, `backend/tori/rewards.py:132`).
4. Chú thích trong cấu hình mẫu còn ghi "giữ 0 cho tới khi có màn hình tiền mặt" (`.env.prod.example:9`), nhưng các màn hình đó đã có (`frontend/src/staff-cash.tsx:54`).
5. `README.md` nói hàng được giữ 30 phút (`README.md:262`), nhưng đơn có dịch vụ xưởng bắt đầu sớm hơn thì hạn ngắn hơn (`backend/tori/orders.py:662`).
6. `bookings.state`, `refunds.status` và `outbox_jobs.status` không có `CHECK` liệt kê giá trị, khác với `orders.state` (`backend/tori/models.py:1368`, `backend/tori/models.py:1115`, `backend/tori/models.py:809`).
7. `add_slot` gọi `db.flush()` hai lần liền (`backend/tori/fulfilment.py:1045`). Thừa, không gây lỗi.
