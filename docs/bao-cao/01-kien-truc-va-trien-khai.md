# 1. Kiến trúc và triển khai

## 1.1 Các phần của hệ thống

| Phần | Công nghệ | Việc làm | Dẫn chứng |
| --- | --- | --- | --- |
| Web cửa hàng và quản trị | React 19, React Router 8, Vite 8, TypeScript | Một ứng dụng một trang. Phần `/admin/*` là một nhánh giao diện riêng trong cùng ứng dụng | `frontend/package.json:39`, `frontend/package.json:43`, `frontend/src/main.tsx:308` |
| API | FastAPI, SQLAlchemy 2.1, psycopg 3, Python 3.12 | Mọi quy tắc nghiệp vụ và quyền truy cập | `backend/pyproject.toml:8`, `backend/pyproject.toml:14`, `backend/tori/main.py:118` |
| Tiến trình thanh toán | Cùng ảnh Docker với API, chạy `tori.worker` | Tạo và đóng phiên Stripe, xử lý sự kiện, gửi lệnh hoàn tiền, 5 giây một vòng | `compose.prod.yaml:116`, `backend/tori/worker.py:38`, `backend/tori/worker.py:42` |
| Tiến trình gửi thư | Cùng ảnh Docker với API, chạy `tori.account_mail` | Lấy thư trong `outbox_jobs` và gửi qua Mailtrap | `compose.prod.yaml:106`, `backend/tori/account_mail.py:621` |
| Cơ sở dữ liệu | PostgreSQL 18.7 | Nơi lưu duy nhất của dữ liệu nghiệp vụ, cũng làm hàng đợi | `compose.prod.yaml:9`, `backend/tori/models.py:916`, `backend/tori/models.py:1273` |
| Máy chủ web | Caddy 2.11 | HTTPS, tệp tĩnh, chuyển `/api` tới API | `frontend/Dockerfile:16`, `frontend/Caddyfile:59` |
| Ứng dụng Android | Kotlin, Jetpack Compose, Retrofit, ARCore | Xem danh mục, tồn kho, xem xe bằng AR, giỏ hàng, đăng nhập bằng email, đơn của mình, thử xe, trả hàng, bảo hành, theo dõi chuyến giao mô phỏng. Trang thanh toán và một số việc khác mở trang web ngay trong ứng dụng | `mobile/app/src/main/kotlin/vn/tori/shop/data/api/ToriApi.kt:28`, `mobile/app/build.gradle.kts:72`, `mobile/README.md:12` |

API đăng ký 51 router con trong một tiến trình duy nhất (`backend/tori/main.py:119`, `backend/tori/main.py:167`), tổng cộng 255 tuyến kể cả `/api/health`. Danh sách đầy đủ nằm ở [phần 4](04-vai-tro-va-quyen.md). Mã nghiệp vụ là các mô-đun phẳng trong `backend/tori/`, không chia thành dịch vụ riêng.

## 1.2 Sơ đồ lúc chạy thật

```mermaid
flowchart TB
    browser["Trình duyệt"]
    phone["Ứng dụng Android"]
    subgraph server["Máy chủ Ubuntu, Docker Compose"]
        web["web: Caddy<br/>cổng 80, 443"]
        api["api: FastAPI<br/>cổng 8000, chỉ trong mạng Docker"]
        pay["payment-worker"]
        mail["mail-worker"]
        subgraph dbnet["mạng database, không ra Internet"]
            pg[("PostgreSQL 18")]
        end
        photos[("ổ product_photos")]
    end
    stripe["Stripe, chế độ thử"]
    mailtrap["Mailtrap Sandbox"]
    login["Google, Facebook"]
    claude["Anthropic API"]
    rate["ExchangeRate-API"]
    sepay["SePay, chế độ thử"]
    browser -->|HTTPS| web
    phone -->|HTTPS| web
    web -->|/api| api
    api --> pg
    api --> photos
    pay --> pg
    mail --> pg
    browser -->|form thẻ| stripe
    stripe -->|webhook qua web| web
    api -->|đọc phiên thanh toán| stripe
    pay -->|tạo phiên, đối chiếu, hoàn tiền| stripe
    mail --> mailtrap
    api --> login
    api --> claude
    api --> rate
    sepay -->|webhook qua web| web
    api -->|đọc lại giao dịch một ngày qua| sepay
```

Dẫn chứng cho từng nét:

- Chỉ `web` mở cổng ra ngoài: 80, 443/TCP và 443/UDP (`compose.prod.yaml:135`, `compose.prod.yaml:137`). `api` nghe cổng 8000 nhưng không có mục `ports` (`compose.prod.yaml:61`).
- Mạng `database` là mạng nội bộ (`compose.prod.yaml:162`). PostgreSQL chỉ nằm trong mạng đó (`compose.prod.yaml:52`).
- API đọc lại phiên Stripe khi khách mở trang thanh toán (`backend/tori/payments.py:641`). Việc tạo phiên nằm ở tiến trình thanh toán (`backend/tori/payments.py:419`).
- Form thẻ của Stripe chạy trong trình duyệt. Chính sách CSP chỉ mở thêm tên miền của Stripe và Link (`frontend/Caddyfile:45`).
- Đăng nhập xã hội (`backend/tori/auth.py:103`), trợ lý (`backend/tori/assistant_ai.py:88`), tỷ giá (`backend/tori/exchange.py:10`), thư (`backend/tori/account_mail.py:457`).
- Chuyển khoản: SePay gọi webhook có chữ ký (`backend/tori/sepay.py:198`); có thêm khóa API thì mỗi 30 giây API tự đọc lại giao dịch của một ngày qua (`backend/tori/sepay.py:248`). Phần này tắt khi thiếu cấu hình (`backend/tori/bank_transfer.py:37`).
- Ảnh tải lên nằm ở ổ `product_photos` (`compose.prod.yaml:92`). Ảnh trả hàng và ảnh xe cũ nằm trong PostgreSQL, không ở ổ này (`backend/tori/models.py:1407`).
- Bản đồ giao hàng không gọi ra ngoài: hai tệp bản đồ `.pmtiles` nằm sẵn trong `frontend/public/map/` (`frontend/src/trip-map.tsx:11`).

Nhà cung cấp máy chủ: tài liệu nhắc Ubuntu của Lightsail và vùng `ap-southeast-1` (`DEPLOY.md:255`, `.github/workflows/deploy.yml:39`). Cấu hình thật của máy: không rõ, kho mã chỉ ghi mức tối thiểu 2 vCPU, 4 GB RAM, 80 GB đĩa (`DEPLOY.md:8`).

## 1.3 Việc chạy nền

| Việc | Chạy ở đâu | Nhịp | Dẫn chứng |
| --- | --- | --- | --- |
| Hủy đơn tiền mặt, đơn đặt cọc và đơn chuyển khoản quá hạn, nhả hàng giữ để đổi, xóa ảnh không dùng, xóa số đếm của trợ lý theo ngày, đọc lại giao dịch SePay | Trong tiến trình API | 30 giây | `backend/tori/main.py:84`, `backend/tori/main.py:86`, `backend/tori/orders.py:1056` |
| Cập nhật tỷ giá USD | Trong tiến trình API khi `TORI_REFRESH_RATES=1` | Lúc khởi động và 01:00 UTC; hỏng thì thử lại sau 5 phút | `backend/tori/main.py:103`, `backend/tori/rates.py:103`, `backend/tori/rates.py:118` |
| Hết hạn đơn chờ trả tiền | Tiến trình thanh toán, và ngay trước mỗi lần đặt đơn | 5 giây | `backend/tori/payments.py:535`, `backend/tori/orders.py:832` |
| Gửi thư | Tiến trình thư | Liên tục, nghỉ 1 giây khi hết việc | `backend/tori/account_mail.py:631` |
| Báo tồn kho cho trang cửa hàng | API, qua Server-Sent Events | Các kết nối dùng chung một lần đọc | `backend/tori/public_stock.py:300`, `backend/tori/public_stock.py:310` |

Nếu chưa điền khóa Stripe thì tiến trình thanh toán nằm chờ (`compose.prod.yaml:19`). Khi đó việc hết hạn đơn thẻ không chạy theo nhịp 5 giây, nhưng lúc ấy API cũng từ chối mọi đơn cần trả bằng thẻ (`backend/tori/orders.py:675`).

## 1.4 Đường đi của một yêu cầu

```mermaid
sequenceDiagram
    autonumber
    participant B as Trình duyệt
    participant C as Caddy
    participant A as FastAPI
    participant D as PostgreSQL
    B->>C: PUT /api/cart/lines/{sku}, cookie, Origin
    C->>C: Chặn thân lớn hơn 1 MB
    C->>A: Chuyển tới api:8000
    A->>A: require_origin so Origin với APP_ORIGIN
    A->>D: BEGIN, khóa tài khoản hoặc phiên khách
    A->>D: Khóa giỏ, so revision
    A->>D: Ghi, COMMIT
    A-->>B: Giỏ mới hoặc lỗi 409 kèm mã
```

- Giới hạn thân: 1 MB, riêng tải ảnh 9 MB (`frontend/Caddyfile:62`, `frontend/Caddyfile:55`).
- So `Origin` (`backend/tori/auth.py:131`). Khóa tài khoản (`backend/tori/checkout.py:309`). So `revision` (`backend/tori/checkout.py:603`).
- Lỗi xung đột trả mã máy đọc được, ví dụ `cart_changed` (`backend/tori/checkout.py:305`).
- Mỗi yêu cầu dùng một kết nối cơ sở dữ liệu (`backend/tori/db.py:42`). Cùng lúc chỉ 10 yêu cầu được giữ kết nối, số còn lại chờ (trừ tải ảnh và xuất dữ liệu), để tiến trình không tự khóa chính nó khi đông người (`backend/tori/db.py:38`).
- Với các đường dẫn riêng tư, API đặt `Cache-Control: no-store` và `Referrer-Policy: no-referrer` (`backend/tori/main.py:173`).

## 1.5 Đóng gói

- Ảnh API: Python 3.12, cài đúng `uv.lock`, có ImageMagick để giải mã ảnh, chạy bằng người dùng 10001 (`backend/Dockerfile:2`, `backend/Dockerfile:14`, `backend/Dockerfile:23`).
- Ảnh web: build bằng Node 24, rồi chép `dist` sang ảnh Caddy, nén sẵn Brotli (`frontend/Dockerfile:1`, `frontend/Dockerfile:14`, `frontend/Dockerfile:18`).
- Các ảnh gốc được ghim bằng mã băm (`README.md:420`).
- Giới hạn bộ nhớ: PostgreSQL 1 GB, API 1 GB, web 256 MB, mỗi tiến trình nền 256 MB (`compose.prod.yaml:45`, `compose.prod.yaml:66`, `compose.prod.yaml:131`, `compose.prod.yaml:33`).
- Tiến trình nền dừng 5 lần thì nằm yên và báo `unhealthy`, trang vẫn chạy (`compose.prod.yaml:22`, `compose.prod.yaml:27`).

## 1.6 Đưa bản mới lên

```mermaid
flowchart LR
    push["main thay đổi"] --> ci["CI chạy lại<br/>backend, frontend, e2e"]
    ci -->|đạt hết| oidc["Nhận vai trò AWS<br/>ngắn hạn qua OIDC"]
    ci -->|có lỗi| stop["Dừng"]
    oidc --> ssm["Systems Manager<br/>tài liệu ToriDeploy + mã commit"]
    ssm --> entry["deploy-entry.sh<br/>kiểm tra là đỉnh main"]
    entry --> build["deploy.sh:<br/>build ảnh"]
    build --> backup["backup.sh"]
    backup --> migrate["alembic upgrade head"]
    migrate --> start["Khởi động api, web<br/>chờ healthy 90 giây"]
    start -->|được| active["Ghi bản đang chạy,<br/>khởi động tiến trình nền"]
    start -->|không| old["Chạy lại bản cũ"]
    active --> check["GET /api/health<br/>trên trang thật"]
```

- Workflow gọi lại toàn bộ CI rồi mới triển khai (`.github/workflows/deploy.yml:15`, `.github/workflows/deploy.yml:23`). Kiểm thử fuzz API không nằm trong lần chạy này (`.github/workflows/ci.yml:268`).
- Không lưu khóa AWS hay khóa SSH trên GitHub (`.github/workflows/deploy.yml:28`).
- Máy chủ chỉ nhận đúng 40 ký tự hex và chỉ khi đó là đỉnh hiện tại của `main` (`deploy-ssm-document.yaml:11`, `deploy-entry.sh:18`).
- Sao lưu và migration chỉ chạy khi mã commit khác bản đang chạy (`deploy.sh:146`, `deploy.sh:148`, `deploy.sh:149`). Triển khai lại đúng bản đang chạy chỉ áp dụng cấu hình mới.
- Không khởi động được thì bản cũ chạy lại (`deploy.sh:64`). Cơ sở dữ liệu không lùi, nên migration phải dùng được với cả bản trước (`README.md:404`).
- `rollback.sh` từ chối quay về bản không hiểu dữ liệu đang có: đổi cỡ, thông báo tài khoản hoặc tài khoản đã xóa, thu xe cũ, đơn đặt cọc còn mở, ưu đãi điểm, chuyển khoản chưa xong (`deploy.sh:106`, `deploy.sh:132`).
- Sau khi triển khai, và 2 giờ một lần, workflow `Live check` đọc thử trang thật và tự mở hoặc đóng issue (`.github/workflows/live.yml:6`, `.github/workflows/live.yml:98`, `.github/workflows/live.yml:89`).

## 1.7 Sao lưu và khôi phục

- Một tệp `.tar` gồm bản `pg_dump` và ảnh sản phẩm (`backup.sh:20`, `backup.sh:23`). Giữ 7 bản mới nhất và bản cuối của mỗi ngày trong 7 ngày gần nhất có sao lưu (`backup.sh:28`). Bản sao lưu không chứa địa chỉ mạng dùng để đếm số lần gọi (`backup.sh:17`).
- `restore.sh` có hai chế độ: tập dượt vào cơ sở dữ liệu mới, hoặc thay dữ liệu thật rồi giữ lại dữ liệu cũ dưới tên khác (`restore.sh:6`, `restore.sh:80`).
- Lịch sao lưu hằng đêm do người quản trị tự đặt bằng cron theo hướng dẫn (`DEPLOY.md:147`). Máy thật đã đặt hay chưa: không rõ.
