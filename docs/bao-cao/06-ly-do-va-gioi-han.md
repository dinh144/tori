# 6. Lý do chọn kỹ thuật và giới hạn

Phần này chỉ ghi lý do mà kho mã nói ra, trong chú thích, tài liệu hoặc cấu trúc. Chỗ kho mã không nói thì ghi "không rõ" để nhóm tự bổ sung.

## 6.1 Lý do có dẫn chứng

| Lựa chọn | Lý do kho mã ghi lại | Dẫn chứng |
| --- | --- | --- |
| Đóng băng báo giá rồi so lại lúc đặt | Khách trả đúng giá đã xem; giá, kho hay lịch đổi thì báo `quote_changed` thay vì thu khác đi | `backend/tori/orders.py:590` |
| Ghi việc gửi ra ngoài vào `outbox_jobs` cùng giao dịch với đơn | Mất tiến trình giữa chừng thì việc vẫn còn, có hạn thuê để người khác nhận lại | `backend/tori/orders.py:761`, `backend/tori/payments.py:154` |
| Webhook chỉ lưu, tiến trình nền đọc lại Stripe | Nội dung sự kiện không được dùng làm bằng chứng trả tiền | `backend/tori/payments.py:439` |
| Một dòng cho mỗi chiếc hàng | Tính được hoàn tiền, trả hàng, bảo hành theo chiếc | `backend/tori/models.py:940`, `backend/tori/models.py:1101` |
| Tiền là số nguyên theo đơn vị nhỏ nhất | Làm tròn một chỗ duy nhất, từ VND sang cent | `backend/tori/rates.py:95` |
| Từ chối bán bằng USD khi tỷ giá cũ quá 3 ngày | Không thu tiền theo tỷ giá cũ | `backend/tori/checkout.py:962`, commit `617fcfa` |
| Lưu bằng chứng lắp vừa theo từng lô hàng | Chỉ nhận lắp khi có số đo thật cho đúng cặp hàng; thu hồi được | `backend/tori/hardware_fit.py:320`, `backend/tori/fit_withdrawal.py:171` |
| Ảnh trả hàng để trong PostgreSQL | Không lẫn vào thư mục ảnh công khai | `backend/tori/models.py:1183` |
| Giải mã từng ảnh một | Trần bộ nhớ của bộ giải mã gần bằng cả container | `backend/tori/product_photos.py:42`, `compose.prod.yaml:65` |
| Một lần đọc tồn kho dùng chung cho mọi kết nối | Số truy vấn không tăng theo số người xem | `backend/tori/public_stock.py:151` |
| Trợ lý chỉ được nói điều khớp với bản ghi đã đọc trong lượt | Câu nêu giá, tồn kho, cỡ không có bản ghi thì bị thay bằng ghi chú | `backend/tori/assistant_ai.py:208`, `README.md:117` |
| Đặt trước chi phí trợ lý trước khi gọi | Hai lượt hỏi cùng lúc không vượt trần chi | `backend/tori/assistant_budget.py:95` |
| Giới hạn đăng nhập theo cả địa chỉ và tài khoản | Cả lớp dùng chung một mạng vẫn đăng nhập được | `backend/tori/auth.py:69` |
| Triển khai qua AWS Systems Manager và OIDC | Không lưu khóa trên GitHub, máy không phải mở thêm cổng | `.github/workflows/deploy.yml:28`, `DEPLOY.md:185`, commit `1bb1279` |
| HSTS chỉ 1 ngày | Tên miền dưới `sslip.io` dùng chung hạn mức chứng chỉ với người khác, khó đảo lại | `frontend/Caddyfile:32` |
| Nén mô hình 3D bằng Draco, tự phục vụ bộ giải nén | Mô hình giảm từ 39,6 MB còn 8,3 MB; CSP chặn CDN mặc định | commit `0e80f79` |
| Chặn máy tìm kiếm | Trang của sinh viên có tên hãng thật | `frontend/Caddyfile:28` |
| Ghim phiên bản bằng mã băm | Đổi phiên bản phải đi cùng commit đổi mã ghim | `README.md:252` |
| Trang web dùng chung cookie với API, không CORS | Vite và Caddy đều chuyển `/api` về cùng tên miền | `frontend/vite.config.ts:65`, `frontend/Caddyfile:59` |

Cách khóa để không bán trùng: mọi đường đặt đơn, thu tiền, hết hạn đều khóa `checkouts` trước rồi tới `orders` (`backend/tori/orders.py:811`), và khóa tồn kho theo một thứ tự cố định (`backend/tori/orders.py:168`). Khung giờ có số chỗ kiểm lại dưới khóa (`backend/tori/workshop.py:50`).

## 6.2 Không rõ từ kho mã

- Vì sao chọn FastAPI, React, PostgreSQL, Kotlin, Caddy thay cho lựa chọn khác: không rõ. Kho mã không có bản ghi quyết định kỹ thuật.
- Vì sao có ứng dụng Android riêng, và kế hoạch đưa lên kho ứng dụng: không rõ. Tài liệu chỉ nói bản `beta` cho người thử (`mobile/README.md:10`).
- Số người dùng dự kiến và mục tiêu tốc độ: không rõ. Chỉ có kiểm thử với cả lớp cùng mở trang.
- Chi phí vận hành thật, cấu hình thật của máy chủ, tính năng nào đang bật trên trang thật: không rõ. Các khóa nằm trong `.env.prod`, không có trong kho.
- Bản sao lưu thật đã được khôi phục thử lần nào chưa: không rõ.
- Phân công từng thành viên: cố ý không đưa vào tài liệu này.

## 6.3 Giới hạn đã biết

**Do nhóm chủ động chọn**

- Chỉ nhận khóa Stripe thử nghiệm, nên chưa thu tiền thật được (`backend/tori/stripe_request.py:23`, `backend/tori/stripe_adapter.py:50`).
- Thư đi vào hộp thử Mailtrap, không tới khách thật (`backend/tori/account_mail.py:264`, `DEPLOY.md:129`).
- Tiền mặt mới có ở API, web chưa có màn hình (`.env.prod.example:9`).
- Tồn kho, giờ nhận hàng và lịch xưởng là dữ liệu giả lập (`README.md:52`).

**Do thiết kế hiện tại**

- Một máy chủ, một container API, sao lưu nằm cùng ổ đĩa với trang (`compose.prod.yaml:41`, `DEPLOY.md:140`). Có hai cửa hàng trong giả định của lệnh hủy, tối đa 2 kiện mỗi lần (`backend/tori/aftercare.py:68`).
- Muốn chạy nhiều bản API phải dùng chung ổ ảnh và chỉ bật tỷ giá ở một bản (`README.md:343`, `README.md:73`).
- Khách không tự hủy được đơn thẻ đang chờ trả tiền. API trả `order_not_accepted`, khách phải chờ hết hạn (`backend/tori/aftercare.py:233`).
- Khoản hoàn bị Stripe từ chối ba lần phải đóng bằng câu lệnh SQL, chưa có nút (`README.md:182`).
- Chưa có nút khóa tài khoản trong trang quản trị (`DEPLOY.md:111`).
- Trò chuyện hỏi lại 2,5 giây một lần, không phải thời gian thực (`frontend/src/support.tsx:95`).
- Người đã nhận cuộc trò chuyện mà vắng thì không ai khác nhận thay được, trừ khi tài khoản đó bị khóa hoặc mất vai trò (`backend/tori/support.py:110`, `backend/tori/support.py:331`).
- `rollback.sh` không lùi cơ sở dữ liệu và chỉ quay về một bản (`DEPLOY.md:208`, `deploy.sh:43`).

**Nhóm đánh dấu `shortcut:` trong mã**

| Giới hạn | Nơi ghi |
| --- | --- |
| Danh sách xóa tài khoản tính lại điều kiện cho mọi yêu cầu ở mỗi trang | `backend/tori/account_deletion.py:278` |
| Ảnh đã gỡ vẫn chiếm chỗ và tính vào trần 100 ảnh | `backend/tori/product_photos.py:38` |
| Tìm ảnh trong đơn phải quét cả bảng | `backend/tori/product_photos.py:337` |
| Hàng chờ bảo hành chỉ hiện 100 yêu cầu cũ nhất | `backend/tori/warranty.py:364` |
| Bảo hành trả bằng thẻ tính từ lúc đặt đơn, vì không lưu giờ thu tiền | `backend/tori/warranty.py:176` |
| Bàn dựng xe lấy một biến thể có giá đại diện cho cả món | `backend/tori/bench.py:50` |
| Không so bề rộng vành khi xét độ vừa | `backend/tori/spec_fit.py:298` |
| Danh sách bài viết tìm ảnh bìa từng bài một | `backend/tori/journal.py:346` |
| Ứng dụng Android chỉ tải tối đa 100 xe | `mobile/app/src/main/kotlin/vn/tori/shop/data/api/ToriApi.kt:28` |

Các chú thích `shortcut:` còn lại nằm ở `backend/tori/assistant_grounding.py:5`, `backend/tori/demo_activity.py:258` và `mobile/app/src/main/kotlin/vn/tori/shop/MainActivity.kt:103`.

## 6.4 Điểm chưa nhất quán thấy khi đọc mã

Các điểm này chưa được sửa. Chúng được ghi lại để nhóm xem xét.

1. Hai tuyến gọi `expire_due` trước khi kiểm quyền: sửa khung giờ (`backend/tori/fulfilment.py:1029`) và đặt lịch nhận hàng (`backend/tori/fulfilment.py:667`). Người chưa đăng nhập vẫn kích được một lượt dọn đơn quá hạn, tối đa 100 đơn. Không sai dữ liệu, vì chỉ dọn đơn đã quá hạn, nhưng tốn tài nguyên. Hàng chờ nhận hàng đã làm đúng thứ tự (`backend/tori/staff_pickup_queue.py:54`).
2. Người chưa đăng nhập gọi tuyến quản trị thì có tuyến trả 401, có tuyến trả 403 (`backend/tori/auth.py:344`, `backend/tori/fulfilment.py:330`).
3. Kiểm quyền quản trị được viết ở nhiều nơi khác nhau (`backend/tori/admin.py:44`, `backend/tori/journal.py:23`, `backend/tori/fulfilment.py:325`, `backend/tori/assistant_budget.py:196`, `backend/tori/rewards.py:132`).
4. `CONTRIBUTING.md` hướng dẫn chạy `uvicorn` thiếu `--no-access-log` (`CONTRIBUTING.md:68`), trong khi `README.md` yêu cầu tắt vì địa chỉ gọi lại chứa mã đăng nhập (`README.md:19`).
5. `README.md` nói hàng được giữ 30 phút (`README.md:176`), nhưng đơn có dịch vụ xưởng bắt đầu sớm hơn thì hạn ngắn hơn (`backend/tori/orders.py:630`).
6. `bookings.state`, `refunds.status` và `outbox_jobs.status` không có `CHECK` liệt kê giá trị, khác với `orders.state` (`backend/tori/models.py:1306`, `backend/tori/models.py:1071`, `backend/tori/models.py:803`).
7. `add_slot` gọi `db.flush()` hai lần liền (`backend/tori/fulfilment.py:885`). Thừa, không gây lỗi.
