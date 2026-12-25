# 2. Mô hình dữ liệu

Toàn bộ bảng khai báo trong một tệp, `backend/tori/models.py`, bằng SQLAlchemy 2 kiểu `Mapped`. Có 103 bảng, chia thành 9 nhóm dưới đây. Phần nằm giữa hai dấu `er` là do script sinh ra, đừng sửa tay.

Kiểm tra sơ đồ còn khớp với model, hoặc vẽ lại, trong `backend/`:

```sh
uv run --locked python ../docs/bao-cao/er.py
uv run --locked python ../docs/bao-cao/er.py --write
```

Script báo lỗi khi thêm, bớt bảng hay cột, đổi kiểu, khóa, tính bắt buộc, hoặc khi dòng khai báo dời chỗ. Nó chỉ đọc model. Việc model khớp với cơ sở dữ liệu thật do `alembic check` trong CI lo (`.github/workflows/ci.yml:80`).

Cách đọc sơ đồ:

- `PK` khóa chính, `FK` khóa ngoại, `UK` duy nhất. Khóa chính nhiều cột thì mỗi cột đều ghi `PK`.
- Nhãn trên đường nối là cột khóa ngoại ở bảng con. `||` là bắt buộc có cha, `|o` là có thể không có.
- Hộp không có cột là bảng của nhóm khác.
- Ràng buộc `CHECK` và chỉ mục duy nhất có điều kiện không vẽ được, các ràng buộc đáng chú ý ghi bằng lời dưới mỗi nhóm.

## 2.1 Tài khoản và quyền truy cập

<!-- er:tai-khoan -->
| Bảng | Nội dung | Số cột | Nơi khai báo |
| --- | --- | --- | --- |
| `stores` | Cửa hàng | 4 | `backend/tori/models.py:54` |
| `users` | Tài khoản: khách, nhân viên, quản trị | 9 | `backend/tori/models.py:63` |
| `identities` | Danh tính Google, Facebook gắn với tài khoản | 3 | `backend/tori/models.py:113` |
| `sessions` | Phiên đăng nhập, chỉ lưu hàm băm của mã | 10 | `backend/tori/models.py:123` |
| `guest_sessions` | Phiên của khách chưa đăng nhập | 4 | `backend/tori/models.py:440` |
| `login_limits` | Bộ đếm giới hạn số lần gọi theo khóa và khung giờ | 3 | `backend/tori/models.py:432` |
| `mail_proofs` | Bằng chứng gửi qua thư (xác minh, đặt lại mật khẩu, mở đơn...) | 7 | `backend/tori/models.py:930` |
| `mail_proof_tokens` | Hàm băm của mã trong từng thư | 2 | `backend/tori/models.py:944` |
| `social_signup_proofs` | Đăng ký qua mạng xã hội còn chờ xác nhận email | 4 | `backend/tori/models.py:953` |
| `order_access_grants` | Quyền mở một đơn của khách vãng lai qua thư | 3 | `backend/tori/models.py:967` |
| `order_claims` | Đơn của khách vãng lai đã được nhận về một tài khoản | 3 | `backend/tori/models.py:975` |
| `account_deletions` | Yêu cầu xóa tài khoản và kết quả | 6 | `backend/tori/models.py:87` |
| `desk_role_changes` | Lịch sử đổi vai trò, kèm lý do | 9 | `backend/tori/models.py:865` |
| `admin_audit_events` | Nhật ký thao tác quản trị | 7 | `backend/tori/models.py:35` |

```mermaid
erDiagram
    stores {
        int id PK
        text code UK
        text name_vi
        text name_en
    }
    users {
        uuid id PK
        text email
        text password_hash "có thể trống"
        timestamptz email_verified_at "có thể trống"
        text role
        boolean active
        int store_id FK "có thể trống"
        timestamptz created_at
        boolean personal_home
    }
    identities {
        text provider PK
        text subject PK
        uuid user_id FK
    }
    sessions {
        bytea token_hash PK
        uuid user_id FK
        text role
        timestamptz expires_at
        uuid id UK
        text browser "có thể trống"
        text system "có thể trống"
        timestamptz created_at
        timestamptz last_used_at
        timestamptz proved_at "có thể trống"
    }
    guest_sessions {
        uuid id PK
        bytea token_hash UK
        timestamptz expires_at
        uuid conversation
    }
    login_limits {
        text client PK
        timestamptz window_start
        int attempts
    }
    mail_proofs {
        uuid id PK
        text purpose
        text email
        uuid user_id FK "có thể trống"
        uuid order_id FK "có thể trống"
        timestamptz expires_at
        timestamptz used_at "có thể trống"
    }
    mail_proof_tokens {
        bytea token_hash PK
        uuid proof_id FK
    }
    social_signup_proofs {
        uuid proof_id PK,FK
        text provider
        text subject
        bytea browser_token_hash
    }
    order_access_grants {
        bytea token_hash PK
        uuid order_id FK
        timestamptz expires_at
    }
    order_claims {
        uuid order_id PK,FK
        uuid user_id FK
        timestamptz claimed_at
    }
    account_deletions {
        uuid id PK
        uuid user_id FK
        timestamptz requested_at
        timestamptz withdrawn_at "có thể trống"
        timestamptz confirmed_at "có thể trống"
        uuid confirmed_by FK "có thể trống"
    }
    desk_role_changes {
        bigint id PK
        uuid user_id FK
        uuid actor_id FK
        text previous_role
        int previous_store_id FK "có thể trống"
        text role
        int store_id FK "có thể trống"
        text reason
        timestamptz recorded_at
    }
    admin_audit_events {
        bigint id PK
        timestamptz occurred_at
        uuid actor_id
        text action
        text subject_id "có thể trống"
        int store_id "có thể trống"
        jsonb details "có thể trống"
    }
    stores |o--o{ users : "store_id"
    users ||--o{ identities : "user_id"
    users ||--o{ sessions : "user_id"
    orders |o--o{ mail_proofs : "order_id"
    users |o--o{ mail_proofs : "user_id"
    mail_proofs ||--o{ mail_proof_tokens : "proof_id"
    mail_proofs ||--o| social_signup_proofs : "proof_id"
    orders ||--o{ order_access_grants : "order_id"
    orders ||--o| order_claims : "order_id"
    users ||--o{ order_claims : "user_id"
    users |o--o{ account_deletions : "confirmed_by"
    users ||--o{ account_deletions : "user_id"
    users ||--o{ desk_role_changes : "actor_id"
    stores |o--o{ desk_role_changes : "previous_store_id"
    stores |o--o{ desk_role_changes : "store_id"
    users ||--o{ desk_role_changes : "user_id"
```
<!-- /er -->

- Vai trò chỉ là `customer`, `staff`, `admin`. Nhân viên bắt buộc thuộc một cửa hàng, hai vai trò kia bắt buộc không (`backend/tori/models.py:66`, `backend/tori/models.py:68`).
- Email là duy nhất không phân biệt hoa thường (`backend/tori/models.py:70`).
- Mỗi tài khoản có nhiều nhất một yêu cầu xóa đang mở (`backend/tori/models.py:96`).
- Nhật ký quản trị chỉ ghi thêm: trigger trong cơ sở dữ liệu chặn sửa và xóa (`backend/migrations/versions/admin_audit.py:42`). Cột `actor_id` không phải khóa ngoại (`backend/tori/models.py:47`).
- Đổi vai trò hoặc khóa tài khoản thì trigger thu hồi phiên đăng nhập (`backend/migrations/versions/0002_limit_sign_in_attempts_and_revoke_stale_.py:36`).

## 2.2 Danh mục

<!-- er:danh-muc -->
| Bảng | Nội dung | Số cột | Nơi khai báo |
| --- | --- | --- | --- |
| `product_categories` | Loại sản phẩm | 4 | `backend/tori/models.py:162` |
| `products` | Sản phẩm: xe, phụ kiện, phụ tùng... | 10 | `backend/tori/models.py:171` |
| `bikes` | Phần riêng của sản phẩm là xe | 7 | `backend/tori/models.py:149` |
| `product_translations` | Tên và mô tả theo ngôn ngữ | 4 | `backend/tori/models.py:244` |
| `product_finishes` | Màu của sản phẩm | 3 | `backend/tori/models.py:286` |
| `variants` | Biến thể bán được (SKU), giá và khối lượng | 14 | `backend/tori/models.py:301` |
| `size_rules` | Bảng cỡ theo hãng, có nguồn | 8 | `backend/tori/models.py:271` |
| `product_media` | Ảnh đại diện và mô hình 3D | 12 | `backend/tori/models.py:350` |
| `product_photos` | Ảnh do quản trị viên tải lên | 6 | `backend/tori/models.py:383` |
| `part_hotspots` | Điểm gắn phụ tùng trên ảnh hoặc mô hình | 6 | `backend/tori/models.py:2069` |
| `hardware_fit_evidence` | Bằng chứng hai biến thể lắp vừa nhau | 10 | `backend/tori/models.py:1483` |
| `journal_posts` | Bài nhật ký song ngữ | 12 | `backend/tori/models.py:212` |
| `product_views` | Số lượt xem trang sản phẩm theo ngày, có dấu dữ liệu mẫu | 4 | `backend/tori/models.py:256` |
| `launch_items` | Món cửa hàng cân nhắc nhập, để khách bỏ phiếu | 12 | `backend/tori/models.py:2014` |
| `launch_votes` | Phiếu của khách, mỗi người một phiếu cho mỗi món | 3 | `backend/tori/models.py:2044` |

```mermaid
erDiagram
    product_categories {
        text code PK
        text name_vi
        text name_en
        boolean retired
    }
    products {
        int id PK
        text slug UK
        text kind
        text category FK
        int bike_id FK,UK "có thể trống"
        bigint bike_key
        jsonb specs
        jsonb provenance
        text lifecycle
        int revision
    }
    bikes {
        int id PK
        text slug UK
        text category
        jsonb specs
        boolean published
        boolean demo
        int revision
    }
    product_translations {
        int product_id PK,FK
        text locale PK
        text name
        text description
    }
    product_finishes {
        int product_id PK,FK
        text name PK
        text paint_hex "có thể trống"
    }
    variants {
        int id PK
        int product_id FK
        int bike_id FK "có thể trống"
        bigint bike_key FK
        text sku UK
        text barcode UK "có thể trống"
        text size "có thể trống"
        text finish "có thể trống"
        jsonb options
        text finish_name FK "có thể trống"
        bigint price_vnd "có thể trống"
        bigint weight_grams "có thể trống"
        boolean archived
        int revision
    }
    size_rules {
        int product_id PK,FK
        text size PK
        text source_url
        text chart_version
        text region
        int model_year
        date verified_on
        jsonb bounds
    }
    product_media {
        int id PK
        int product_id FK
        text finish_name FK "có thể trống"
        text glb_path "có thể trống"
        text poster_path
        jsonb angle_paths
        text usdz_path "có thể trống"
        text reference_size "có thể trống"
        text version
        text rights_record
        timestamptz photo_reviewed_at "có thể trống"
        timestamptz reviewed_at "có thể trống"
    }
    product_photos {
        uuid id PK
        int product_id FK
        int position
        text alt_vi
        text alt_en
        boolean retired
    }
    part_hotspots {
        int id PK
        int variant_id FK
        int revision
        int media_id FK
        timestamptz reviewed_at "có thể trống"
        jsonb details
    }
    hardware_fit_evidence {
        int id PK
        int host_variant_id FK
        int attachment_variant_id FK
        int host_revision
        int attachment_revision
        text host_lot "có thể trống"
        text attachment_lot "có thể trống"
        text interface
        jsonb evidence
        timestamptz withdrawn_at "có thể trống"
    }
    journal_posts {
        text slug PK
        text state
        int revision
        text title_vi
        text description_vi
        text body_vi
        text title_en
        text description_en
        text body_en
        int cover_product_id FK "có thể trống"
        text cover_url "có thể trống"
        timestamptz published_at "có thể trống"
    }
    product_views {
        date day PK
        int product_id PK,FK
        boolean demo PK
        int views
    }
    launch_items {
        uuid id PK
        text name_vi
        text name_en
        text intro_vi
        text intro_en
        uuid photo_id UK "có thể trống"
        timestamptz opened_at "có thể trống"
        timestamptz closes_at "có thể trống"
        text outcome "có thể trống"
        text reason_vi "có thể trống"
        text reason_en "có thể trống"
        timestamptz created_at
    }
    launch_votes {
        uuid item_id PK,FK
        uuid user_id PK,FK
        timestamptz created_at
    }
    bikes |o--o| products : "bike_id"
    product_categories ||--o{ products : "category"
    products ||--o{ product_translations : "product_id"
    products ||--o{ product_finishes : "product_id"
    bikes |o--o{ variants : "bike_id"
    products ||--o{ variants : "product_id, bike_key"
    product_finishes |o--o{ variants : "product_id, finish_name"
    products ||--o{ size_rules : "product_id"
    products ||--o{ product_media : "product_id"
    product_finishes |o--o{ product_media : "product_id, finish_name"
    products ||--o{ product_photos : "product_id"
    product_media ||--o{ part_hotspots : "media_id"
    variants ||--o{ part_hotspots : "variant_id"
    variants ||--o{ hardware_fit_evidence : "attachment_variant_id"
    variants ||--o{ hardware_fit_evidence : "host_variant_id"
    products |o--o{ journal_posts : "cover_product_id"
    products ||--o{ product_views : "product_id"
    launch_items ||--o{ launch_votes : "item_id"
    users ||--o{ launch_votes : "user_id"
```
<!-- /er -->

- Sản phẩm là xe khi và chỉ khi có `bike_id` (`backend/tori/models.py:180`). Cột tính sẵn `bike_key` không bao giờ trống, nhờ đó khóa ngoại kép kiểm được mọi biến thể (`backend/tori/models.py:198`).
- Biến thể của xe bắt buộc có cỡ và màu khớp với `options` (`backend/tori/models.py:316`).
- Mô hình 3D chỉ được đánh dấu đã duyệt khi có tệp và ảnh cũng đã duyệt (`backend/tori/models.py:361`).
- Bài nhật ký chỉ được đăng khi đủ hai ngôn ngữ (`backend/tori/models.py:221`).
- Lượt xem trang chỉ đếm theo ngày và sản phẩm, không ghi ai xem; lượt xem của dữ liệu mẫu có dấu `demo` riêng (`backend/tori/models.py:256`).
- Món chờ bỏ phiếu mà bị từ chối thì bắt buộc có lý do bằng hai ngôn ngữ (`backend/tori/models.py:2014`).

## 2.3 Kho

<!-- er:kho -->
| Bảng | Nội dung | Số cột | Nơi khai báo |
| --- | --- | --- | --- |
| `inventory` | Tồn kho theo cửa hàng, biến thể và lô | 6 | `backend/tori/models.py:400` |
| `holds` | Giữ hàng của một đơn tại một cửa hàng | 3 | `backend/tori/models.py:792` |
| `hold_lines` | Số lượng giữ theo biến thể và lô | 5 | `backend/tori/models.py:802` |
| `stock_movements` | Sổ kho do đơn hàng gây ra | 7 | `backend/tori/models.py:823` |
| `desk_stock_movements` | Sổ kho do nhân viên nhập hoặc điều chỉnh | 9 | `backend/tori/models.py:843` |
| `stock_pair_revisions` | Số phiên bản để báo tồn kho công khai thay đổi | 3 | `backend/tori/models.py:420` |

```mermaid
erDiagram
    inventory {
        int store_id PK,FK
        int variant_id PK,FK
        text lot PK
        int on_hand
        int held
        int revision
    }
    holds {
        uuid order_id PK,FK
        int store_id PK,FK
        text state
    }
    hold_lines {
        uuid order_id PK,FK
        int store_id PK,FK
        int variant_id PK,FK
        text lot PK,FK
        int quantity
    }
    stock_movements {
        uuid order_id PK,FK
        text operation PK
        int store_id PK,FK
        int variant_id PK,FK
        text lot PK,FK
        int physical_delta
        int held_delta
    }
    desk_stock_movements {
        int store_id PK,FK
        int variant_id PK,FK
        text lot PK,FK
        int revision PK
        uuid actor_id FK
        text action
        int delta
        text reason
        timestamptz recorded_at
    }
    stock_pair_revisions {
        int store_id PK,FK
        int variant_id PK,FK
        bigint revision
    }
    stores ||--o{ inventory : "store_id"
    variants ||--o{ inventory : "variant_id"
    orders ||--o{ holds : "order_id"
    stores ||--o{ holds : "store_id"
    holds ||--o{ hold_lines : "order_id, store_id"
    inventory ||--o{ hold_lines : "store_id, variant_id, lot"
    orders ||--o{ stock_movements : "order_id"
    inventory ||--o{ stock_movements : "store_id, variant_id, lot"
    users ||--o{ desk_stock_movements : "actor_id"
    inventory ||--o{ desk_stock_movements : "store_id, variant_id, lot"
    stores ||--o{ stock_pair_revisions : "store_id"
    variants ||--o{ stock_pair_revisions : "variant_id"
```
<!-- /er -->

- Số giữ không âm và không vượt số đang có, do cơ sở dữ liệu ép (`backend/tori/models.py:403`). Đây là chốt cuối chống bán quá số hàng.
- Tồn kho tính theo ba khóa: cửa hàng, biến thể, lô (`backend/tori/models.py:400`). Lô chưa rõ mang tên `unverified` (`backend/tori/models.py:397`).
- Mọi thay đổi do đơn hàng đi qua một hàm vừa đổi số vừa ghi sổ (`backend/tori/orders.py:225`).
- `stock_pair_revisions` do trigger tăng số, không phải do Python (`backend/migrations/versions/0023_public_stock.py:28`).

## 2.4 Giỏ hàng, báo giá, giảm giá và điểm

<!-- er:gio-hang -->
| Bảng | Nội dung | Số cột | Nơi khai báo |
| --- | --- | --- | --- |
| `checkouts` | Một lần mua của khách hoặc khách vãng lai | 4 | `backend/tori/models.py:452` |
| `carts` | Giỏ hàng của lần mua | 2 | `backend/tori/models.py:478` |
| `cart_lines` | Dòng hàng trong giỏ | 4 | `backend/tori/models.py:512` |
| `cart_services` | Dịch vụ xưởng trong giỏ | 7 | `backend/tori/models.py:1529` |
| `cart_proposals` | Đề nghị thêm hàng của trợ lý, chờ khách xác nhận | 14 | `backend/tori/models.py:1683` |
| `quotes` | Báo giá đóng băng, có hạn | 6 | `backend/tori/models.py:543` |
| `exchange_rates` | Tỷ giá USD theo ngày | 5 | `backend/tori/models.py:524` |
| `setups` | Cấu hình xe khách đã lưu | 6 | `backend/tori/models.py:488` |
| `setup_items` | Món trong cấu hình đã lưu | 3 | `backend/tori/models.py:502` |
| `discount_policy` | Trần giảm giá chung (một dòng) | 3 | `backend/tori/models.py:1134` |
| `discount_codes` | Mã giảm giá | 8 | `backend/tori/models.py:1180` |
| `reward_rules` | Các phiên bản luật điểm thưởng | 9 | `backend/tori/models.py:554` |
| `reward_accounts` | Ví điểm | 2 | `backend/tori/models.py:582` |
| `reward_entries` | Sổ điểm chỉ ghi thêm | 9 | `backend/tori/models.py:635` |
| `point_offers` | Ưu đãi điểm cá nhân, có ngân sách điểm | 12 | `backend/tori/models.py:589` |
| `point_claims` | Điểm của một ưu đãi đã dành cho một đơn | 4 | `backend/tori/models.py:620` |
| `price_limits` | Giới hạn cho gợi ý giảm giá (một dòng) | 5 | `backend/tori/models.py:1146` |
| `price_decisions` | Gợi ý giảm giá đã nhận hoặc bỏ qua | 5 | `backend/tori/models.py:1165` |

```mermaid
erDiagram
    checkouts {
        uuid id PK
        uuid user_id FK "có thể trống"
        uuid guest_id FK "có thể trống"
        boolean is_current
    }
    carts {
        uuid checkout_id PK,FK
        int revision
    }
    cart_lines {
        uuid bike_unit_id FK "có thể trống"
        uuid checkout_id PK,FK
        int variant_id PK,FK
        int quantity
    }
    cart_services {
        uuid id PK
        uuid checkout_id FK
        text service_code FK
        int store_id FK
        timestamptz starts_at
        jsonb goods_skus
        text fit_pin "có thể trống"
    }
    cart_proposals {
        uuid id PK
        uuid checkout_id FK
        uuid principal
        bytea session_hash
        int cart_revision
        int variant_id
        text sku
        jsonb options
        int variant_revision
        bigint unit_vnd
        int quantity
        int previous_quantity
        timestamptz expires_at
        boolean consumed
    }
    quotes {
        uuid id PK
        uuid checkout_id FK
        int rate_id FK "có thể trống"
        int cart_revision
        timestamptz expires_at
        jsonb snapshot
    }
    exchange_rates {
        int id PK
        text source
        date effective_on
        numeric vnd_per_usd
        timestamptz fetched_at
    }
    setups {
        uuid id PK
        uuid user_id FK
        uuid request_key
        text request_digest
        int revision
        timestamptz created_at
    }
    setup_items {
        uuid setup_id PK,FK
        int position PK
        jsonb selection
    }
    discount_policy {
        int id PK
        int cap_bps
        int revision
    }
    discount_codes {
        text code PK
        text kind
        bigint value
        boolean stackable
        boolean active
        timestamptz starts_at
        timestamptz ends_at "có thể trống"
        int revision
    }
    reward_rules {
        int version PK
        bigint earn_vnd "có thể trống"
        bigint redeem_vnd "có thể trống"
        int min_points "có thể trống"
        int max_percent "có thể trống"
        bigint max_vnd "có thể trống"
        int expires_days "có thể trống"
        uuid actor_id FK
        timestamptz created_at
    }
    reward_accounts {
        uuid user_id PK,FK
        boolean offers
    }
    reward_entries {
        text key PK
        uuid user_id FK
        uuid order_id FK "có thể trống"
        text source FK "có thể trống"
        text kind
        bigint points
        timestamptz usable_at "có thể trống"
        timestamptz expires_at "có thể trống"
        timestamptz created_at
    }
    point_offers {
        int id PK
        text rule
        text service_code FK "có thể trống"
        int after_days
        bigint min_vnd "có thể trống"
        int points
        int budget_points
        int used_points
        timestamptz starts_at
        timestamptz ends_at
        boolean active
        int revision
    }
    point_claims {
        int offer_id PK,FK
        uuid user_id PK,FK
        uuid order_id FK,UK
        int points
    }
    price_limits {
        int id PK
        int max_percent
        bigint lowest_vnd
        jsonb left_out
        int revision
    }
    price_decisions {
        bigint id PK
        int product_id FK
        text action
        jsonb prices
        timestamptz decided_at
    }
    guest_sessions |o--o{ checkouts : "guest_id"
    users |o--o{ checkouts : "user_id"
    checkouts ||--o| carts : "checkout_id"
    order_units |o--o{ cart_lines : "bike_unit_id"
    carts ||--o{ cart_lines : "checkout_id"
    variants ||--o{ cart_lines : "variant_id"
    carts ||--o{ cart_services : "checkout_id"
    services ||--o{ cart_services : "service_code"
    stores ||--o{ cart_services : "store_id"
    carts ||--o{ cart_proposals : "checkout_id"
    checkouts ||--o{ quotes : "checkout_id"
    exchange_rates |o--o{ quotes : "rate_id"
    users ||--o{ setups : "user_id"
    setups ||--o{ setup_items : "setup_id"
    users ||--o{ reward_rules : "actor_id"
    users ||--o| reward_accounts : "user_id"
    orders |o--o{ reward_entries : "order_id"
    reward_entries |o--o{ reward_entries : "source"
    reward_accounts ||--o{ reward_entries : "user_id"
    services |o--o{ point_offers : "service_code"
    point_offers ||--o{ point_claims : "offer_id"
    orders ||--o| point_claims : "order_id"
    reward_accounts ||--o{ point_claims : "user_id"
    products ||--o{ price_decisions : "product_id"
```
<!-- /er -->

- Một lần mua thuộc về đúng một người: tài khoản hoặc khách vãng lai (`backend/tori/models.py:456`). Mỗi người có nhiều nhất một lần mua hiện hành (`backend/tori/models.py:459`, `backend/tori/models.py:465`).
- Báo giá giữ nguyên yêu cầu, giỏ và kết quả tính trong cột `snapshot` dạng JSONB (`backend/tori/checkout.py:1105`).
- Ưu đãi điểm không vượt được ngân sách, do cơ sở dữ liệu ép (`backend/tori/models.py:602`). Mỗi khách nhận một ưu đãi nhiều nhất một lần, mỗi đơn nhiều nhất một ưu đãi (`backend/tori/models.py:620`).
- Sổ điểm chỉ ghi thêm nhờ trigger (`backend/migrations/versions/f_rewards.py:89`). Giá trị đổi điểm không quá 10% giá trị tích (`backend/tori/models.py:565`).

## 2.5 Đơn hàng và giao nhận

<!-- er:don-hang -->
| Bảng | Nội dung | Số cột | Nơi khai báo |
| --- | --- | --- | --- |
| `orders` | Đơn hàng và ảnh chụp điều khoản lúc đặt | 13 | `backend/tori/models.py:747` |
| `order_lines` | Dòng hàng của đơn | 12 | `backend/tori/models.py:1068` |
| `order_units` | Từng chiếc hàng, có giá thực trả riêng | 12 | `backend/tori/models.py:1090` |
| `order_history` | Lịch sử thao tác trên đơn | 6 | `backend/tori/models.py:1123` |
| `order_actions` | Kết quả đã trả cho một khóa chống lặp | 4 | `backend/tori/models.py:1459` |
| `shipments` | Kiện giao từ một cửa hàng | 11 | `backend/tori/models.py:985` |
| `transfers` | Chuyển hàng giữa hai cửa hàng để nhận | 8 | `backend/tori/models.py:1046` |
| `delivery_trips` | Chuyến giao mô phỏng của một kiện, mỗi lần giao một dòng | 17 | `backend/tori/models.py:1009` |
| `pickup_slots` | Khung giờ nhận hàng | 7 | `backend/tori/models.py:699` |
| `appointments` | Lịch nhận hàng của đơn | 3 | `backend/tori/models.py:881` |
| `delivery_localities` | Khu vực giao hàng | 5 | `backend/tori/models.py:670` |
| `delivery_coverage` | Cửa hàng nào giao khu vực nào, mấy ngày | 7 | `backend/tori/models.py:679` |
| `shipping_weight_bands` | Phí giao theo khối lượng | 5 | `backend/tori/models.py:1467` |

```mermaid
erDiagram
    orders {
        uuid id PK
        uuid checkout_id FK
        uuid quote_id FK
        uuid principal
        text request_key
        text request_digest
        text state
        boolean abandoned
        int revision
        timestamptz deadline
        text currency
        bigint total_minor
        jsonb snapshot
    }
    order_lines {
        uuid id PK
        uuid order_id FK
        int variant_id FK
        text sku
        text name
        text size "có thể trống"
        text finish "có thể trống"
        jsonb options
        int media_id FK "có thể trống"
        jsonb photos
        int quantity
        bigint unit_minor
    }
    order_units {
        uuid id PK
        uuid line_id FK
        int ordinal
        int source_store_id FK
        text lot
        uuid shipment_id FK "có thể trống"
        int pickup_store_id FK "có thể trống"
        uuid transfer_id FK "có thể trống"
        bigint gross_minor
        bigint discount_minor
        bigint net_minor
        text disposition
    }
    order_history {
        bigint id PK
        uuid order_id FK
        text operation
        uuid actor_id
        timestamptz recorded_at
        jsonb details "có thể trống"
    }
    order_actions {
        uuid order_id PK,FK
        text key PK
        text digest
        jsonb response
    }
    shipments {
        uuid id PK
        uuid order_id FK
        int store_id FK
        text status
        int cash_delivery_attempts
        date promised_on
        int coverage_revision
        bigint fee_vnd
        text tracking "có thể trống"
        timestamptz shipped_at "có thể trống"
        timestamptz delivered_at "có thể trống"
    }
    transfers {
        uuid id PK
        uuid order_id FK
        int source_store_id FK
        int destination_store_id FK
        text status
        timestamptz sent_at "có thể trống"
        timestamptz received_at "có thể trống"
        uuid received_by FK "có thể trống"
    }
    delivery_trips {
        uuid id PK
        uuid shipment_id FK
        int attempt
        text place "có thể trống"
        text pace
        int duration_seconds
        timestamptz started_at
        double precision base_seconds
        timestamptz moved_at
        int speed
        boolean paused
        timestamptz on_way_at "có thể trống"
        timestamptz near_at "có thể trống"
        timestamptz arrived_at "có thể trống"
        timestamptz failed_at "có thể trống"
        text failed_reason "có thể trống"
        int revision
    }
    pickup_slots {
        int id PK
        int store_id FK
        timestamptz starts_at
        timestamptz ends_at
        int capacity
        int revision
        boolean closed
    }
    appointments {
        uuid order_id PK,FK
        int slot_id FK
        text state
    }
    delivery_localities {
        text code PK
        text name_vi "có thể trống"
        text name_en "có thể trống"
        boolean active
        int revision
    }
    delivery_coverage {
        text locality PK,FK
        int store_id PK,FK
        bigint fee_vnd
        int lead_days
        int revision
        jsonb service_days
        boolean active
    }
    shipping_weight_bands {
        text locality PK,FK
        bigint max_weight_grams PK
        bigint fee_vnd
        int revision
        boolean active
    }
    checkouts ||--o{ orders : "checkout_id"
    quotes ||--o{ orders : "quote_id"
    product_media |o--o{ order_lines : "media_id"
    orders ||--o{ order_lines : "order_id"
    variants ||--o{ order_lines : "variant_id"
    order_lines ||--o{ order_units : "line_id"
    stores |o--o{ order_units : "pickup_store_id"
    shipments |o--o{ order_units : "shipment_id"
    stores ||--o{ order_units : "source_store_id"
    transfers |o--o{ order_units : "transfer_id"
    orders ||--o{ order_history : "order_id"
    orders ||--o{ order_actions : "order_id"
    orders ||--o{ shipments : "order_id"
    stores ||--o{ shipments : "store_id"
    stores ||--o{ transfers : "destination_store_id"
    orders ||--o{ transfers : "order_id"
    users |o--o{ transfers : "received_by"
    stores ||--o{ transfers : "source_store_id"
    shipments ||--o{ delivery_trips : "shipment_id"
    stores ||--o{ pickup_slots : "store_id"
    orders ||--o| appointments : "order_id"
    pickup_slots ||--o{ appointments : "slot_id"
    delivery_localities ||--o{ delivery_coverage : "locality"
    stores ||--o{ delivery_coverage : "store_id"
    delivery_localities ||--o{ shipping_weight_bands : "locality"
```
<!-- /er -->

- Trạng thái đơn: `pending`, `checking`, `kept`, `closed` (`backend/tori/models.py:753`).
- Mỗi lần mua có nhiều nhất một đơn chưa ngã ngũ và một đơn được giữ (`backend/tori/models.py:759`, `backend/tori/models.py:765`).
- Mỗi chiếc hàng là một dòng `order_units`, đi theo đúng một đường: giao tận nơi hoặc nhận tại cửa hàng (`backend/tori/models.py:1100`). Vì vậy trả hàng, bảo hành và hoàn tiền tính được từng chiếc.
- Mỗi lần giao mô phỏng là một dòng `delivery_trips`, đánh số theo kiện (`backend/tori/models.py:1014`). Bảng chỉ giữ tên phường, không giữ địa chỉ.
- `principal` là mã của tài khoản hoặc của phiên khách, nên không phải khóa ngoại (`backend/tori/models.py:780`).

## 2.6 Thanh toán và hoàn tiền

<!-- er:thanh-toan -->
| Bảng | Nội dung | Số cột | Nơi khai báo |
| --- | --- | --- | --- |
| `payments` | Thanh toán của đơn | 12 | `backend/tori/models.py:1213` |
| `capture_decisions` | Quyết định khi có tiền: giữ đơn hay trả lại | 5 | `backend/tori/models.py:900` |
| `refunds` | Khoản hoàn tiền | 10 | `backend/tori/models.py:1290` |
| `refund_units` | Chiếc hàng nào thuộc khoản hoàn nào | 3 | `backend/tori/models.py:1320` |
| `refund_attempts` | Từng lần gửi lệnh hoàn tới Stripe | 6 | `backend/tori/models.py:1333` |
| `event_inbox` | Sự kiện Stripe đã nhận, chờ xử lý | 8 | `backend/tori/models.py:1273` |
| `outbox_jobs` | Việc gửi ra ngoài: phiên Stripe, thư | 8 | `backend/tori/models.py:916` |
| `bank_transfers` | Tiền chuyển khoản SePay đã báo, không xóa | 8 | `backend/tori/models.py:1242` |
| `till_shifts` | Ca thu ngân tại quầy, có số đếm và chênh lệch | 11 | `backend/tori/models.py:713` |

```mermaid
erDiagram
    payments {
        uuid order_id PK,FK
        text currency
        bigint expected_minor
        text state
        text method
        text provider_session_id UK "có thể trống"
        text provider_intent_id UK "có thể trống"
        timestamptz first_sent_at "có thể trống"
        timestamptz last_checked_at "có thể trống"
        int refund_generation
        timestamptz refund_lease_until "có thể trống"
        text review_reason "có thể trống"
    }
    capture_decisions {
        text settlement_key PK
        text source
        uuid order_id FK
        text outcome
        bigint amount_minor
    }
    refunds {
        uuid id PK
        uuid order_id FK
        uuid booking_id FK "có thể trống"
        text settlement_key FK
        text operation UK
        bigint amount_minor
        boolean includes_delivery_fee
        text status
        text review_reason "có thể trống"
        timestamptz next_attempt_at
    }
    refund_units {
        uuid unit_id PK,FK
        uuid refund_id PK,FK
        bigint amount_minor "có thể trống"
    }
    refund_attempts {
        text key PK
        uuid refund_id FK
        int generation
        timestamptz first_sent_at
        text provider_refund_id UK "có thể trống"
        text status
    }
    event_inbox {
        text event_id PK
        text object_id
        text kind
        text status
        int lease_generation
        timestamptz lease_until "có thể trống"
        timestamptz next_run_at
        timestamptz received_at
    }
    outbox_jobs {
        text operation_key PK
        text kind
        uuid order_id FK "có thể trống"
        jsonb payload
        text status
        int lease_generation
        timestamptz lease_until "có thể trống"
        timestamptz next_run_at
    }
    bank_transfers {
        text id PK
        text reference
        bigint amount_minor
        timestamptz transferred_at
        timestamptz received_at
        uuid order_id FK "có thể trống"
        text content "có thể trống"
        text outcome
    }
    till_shifts {
        uuid id PK
        int store_id FK
        int slot_id FK,UK
        uuid opened_by FK
        timestamptz opened_at
        bigint opening_vnd
        uuid closed_by FK "có thể trống"
        timestamptz closed_at "có thể trống"
        bigint expected_vnd "có thể trống"
        bigint counted_vnd "có thể trống"
        text note "có thể trống"
    }
    orders ||--o| payments : "order_id"
    orders ||--o{ capture_decisions : "order_id"
    bookings |o--o{ refunds : "booking_id"
    orders ||--o{ refunds : "order_id"
    capture_decisions ||--o{ refunds : "settlement_key"
    refunds ||--o{ refund_units : "refund_id"
    order_units ||--o{ refund_units : "unit_id"
    refunds ||--o{ refund_attempts : "refund_id"
    orders |o--o{ outbox_jobs : "order_id"
    orders |o--o{ bank_transfers : "order_id"
    users |o--o{ till_shifts : "closed_by"
    users ||--o{ till_shifts : "opened_by"
    pickup_slots ||--o| till_shifts : "slot_id"
    stores ||--o{ till_shifts : "store_id"
```
<!-- /er -->

- Cách trả: `card`, `no_charge`, `cash_pickup`, `cash_delivery`, `bank_transfer`. Tiền mặt và chuyển khoản chỉ có VND và không được dính mã Stripe (`backend/tori/models.py:1200`). Đơn đặt cọc vẫn là `card`, nhưng `expected_minor` là tiền cọc, và chỉ có VND (`backend/tori/orders.py:744`).
- Mỗi khoản tiền nhận được có đúng một quyết định: `sale` hoặc `reversal` (`backend/tori/models.py:904`). Đơn đặt cọc có hai khoản `sale`: cọc bằng thẻ và phần còn lại bằng tiền mặt (`backend/tori/cash.py:147`).
- Phí giao hàng chỉ được hoàn một lần cho mỗi lần thu (`backend/tori/models.py:1295`). Một chiếc hàng của đơn đặt cọc có thể nằm trong hai khoản hoàn (một phần về thẻ, một phần tiền mặt), nên khóa chính là cặp chiếc hàng và khoản hoàn (`backend/tori/models.py:1325`). Hai lần trả cho cùng một chiếc bị chặn ở mã: chiếc hàng không còn `active` thì không quyết toán lại được (`backend/tori/aftercare.py:854`).
- Tiền chuyển khoản đã báo thì không xóa; nội dung chuyển khoản chỉ giữ khi chưa rõ của đơn nào (`backend/tori/models.py:1242`).
- Mỗi cửa hàng có nhiều nhất một ca thu ngân đang mở (`backend/tori/models.py:724`). Đóng ca thì phải có đủ người đóng, giờ đóng, số dự kiến và số đếm (`backend/tori/models.py:720`).
- `outbox_jobs` và `event_inbox` là hai hàng đợi, đều có hạn thuê và số lần thuê (`backend/tori/models.py:923`, `backend/tori/models.py:1280`).

## 2.7 Sau bán hàng

<!-- er:sau-ban -->
| Bảng | Nội dung | Số cột | Nơi khai báo |
| --- | --- | --- | --- |
| `return_claims` | Yêu cầu trả hoặc đổi một chiếc hàng | 14 | `backend/tori/models.py:1344` |
| `return_photos` | Ảnh của yêu cầu trả hàng và thu xe cũ | 7 | `backend/tori/models.py:1381` |
| `trade_ins` | Yêu cầu thu xe cũ và số tiền trừ | 17 | `backend/tori/models.py:1411` |
| `warranty_requests` | Yêu cầu bảo hành | 8 | `backend/tori/models.py:1986` |
| `frame_serials` | Số khung đã ghi khi giao xe | 9 | `backend/tori/models.py:1951` |
| `handover_events` | Nhật ký lắp và giao xe | 7 | `backend/tori/models.py:2055` |
| `reviews` | Đánh giá của người đã nhận hàng, và đánh giá mẫu có dấu riêng | 10 | `backend/tori/models.py:1891` |
| `review_changes` | Lịch sử ẩn, hiện đánh giá | 6 | `backend/tori/models.py:1939` |

```mermaid
erDiagram
    return_claims {
        uuid id PK
        uuid unit_id FK
        uuid order_id FK
        text status
        text reason
        text issue "có thể trống"
        timestamptz requested_at
        timestamptz cutoff_at
        text condition "có thể trống"
        text verified_issue "có thể trống"
        text inspection_reason "có thể trống"
        int exchange_variant_id FK "có thể trống"
        text exchange_lot "có thể trống"
        timestamptz exchange_expires_at "có thể trống"
    }
    return_photos {
        uuid id PK
        uuid order_id FK "có thể trống"
        uuid claim_id FK "có thể trống"
        uuid trade_in_id FK "có thể trống"
        uuid owner_id
        timestamptz created_at
        bytea content "có thể trống"
    }
    trade_ins {
        uuid id PK
        uuid user_id FK
        int store_id FK
        text request_key
        text bike
        text condition
        text status
        bigint credit_vnd "có thể trống"
        text note "có thể trống"
        uuid order_id FK,UK "có thể trống"
        timestamptz expires_at "có thể trống"
        bigint proposed_vnd "có thể trống"
        text proposed_note "có thể trống"
        uuid proposed_by FK "có thể trống"
        timestamptz requested_at
        timestamptz updated_at
        int revision
    }
    warranty_requests {
        uuid id PK
        uuid order_id FK
        uuid unit_id FK
        text status
        text fault
        text note "có thể trống"
        timestamptz requested_at
        timestamptz updated_at
    }
    frame_serials {
        int id PK
        uuid unit_id FK
        text brand
        text serial
        text reason "có thể trống"
        uuid actor_id FK
        int store_id FK
        timestamptz recorded_at
        boolean holds
    }
    handover_events {
        int id PK
        uuid bike_unit_id FK
        uuid unit_id FK
        uuid actor_id FK
        int store_id FK
        timestamptz recorded_at
        jsonb facts
    }
    reviews {
        uuid line_id FK
        uuid author_id FK
        uuid id PK
        boolean hidden
        boolean sample_shown "có thể trống"
        text display_name "có thể trống"
        timestamptz deleted_at "có thể trống"
        int rating
        text body
        timestamptz created_at
    }
    review_changes {
        bigint id PK
        uuid review_id FK
        uuid actor_id FK
        boolean hidden
        text reason
        timestamptz recorded_at
    }
    variants |o--o{ return_claims : "exchange_variant_id"
    orders ||--o{ return_claims : "order_id"
    order_units ||--o{ return_claims : "unit_id"
    return_claims |o--o{ return_photos : "claim_id"
    orders |o--o{ return_photos : "order_id"
    trade_ins |o--o{ return_photos : "trade_in_id"
    orders |o--o| trade_ins : "order_id"
    users |o--o{ trade_ins : "proposed_by"
    stores ||--o{ trade_ins : "store_id"
    users ||--o{ trade_ins : "user_id"
    orders ||--o{ warranty_requests : "order_id"
    order_units ||--o{ warranty_requests : "unit_id"
    users ||--o{ frame_serials : "actor_id"
    stores ||--o{ frame_serials : "store_id"
    order_units ||--o{ frame_serials : "unit_id"
    users ||--o{ handover_events : "actor_id"
    order_units ||--o{ handover_events : "bike_unit_id"
    stores ||--o{ handover_events : "store_id"
    order_units ||--o{ handover_events : "unit_id"
    users ||--o{ reviews : "author_id"
    order_lines ||--o{ reviews : "line_id"
    users ||--o{ review_changes : "actor_id"
    reviews ||--o{ review_changes : "review_id"
```
<!-- /er -->

- Mỗi chiếc hàng có nhiều nhất một yêu cầu trả đang sống (`backend/tori/models.py:1348`) và một yêu cầu bảo hành đang mở (`backend/tori/models.py:1996`).
- Tiền trừ xe cũ chỉ có khi đã báo giá, và mỗi đơn dùng nhiều nhất một khoản (`backend/tori/models.py:1417`, `backend/tori/models.py:1429`). Giá đang chờ quản trị viên duyệt nằm ở cột riêng, luôn kèm người đề nghị (`backend/tori/models.py:1424`).
- Đánh giá mẫu luôn ở trạng thái ẩn đối với bản cũ, và có cột riêng để hiện kèm nhãn. Nhờ vậy bản không biết nhãn cũng không hiện nhầm (`backend/tori/models.py:1900`, `backend/tori/models.py:1907`).
- Ảnh trả hàng và ảnh xe cũ lưu ngay trong bảng `return_photos` (`backend/tori/models.py:1408`).
- Nhật ký giao xe không sửa, không xóa được (`backend/migrations/versions/f_handover.py:60`). Số khung giữ lịch sử, chỉ cột `holds` đổi (`backend/migrations/versions/f_frame_serials.py:61`).

## 2.8 Xưởng

<!-- er:xuong -->
| Bảng | Nội dung | Số cột | Nơi khai báo |
| --- | --- | --- | --- |
| `services` | Dịch vụ của xưởng | 8 | `backend/tori/models.py:1507` |
| `workshop_days` | Giờ mở cửa của xưởng theo ngày | 4 | `backend/tori/models.py:1520` |
| `bookings` | Lịch hẹn xưởng | 20 | `backend/tori/models.py:1543` |
| `booking_units` | Chiếc hàng cần lắp trong lịch hẹn | 3 | `backend/tori/models.py:1655` |
| `assessments` | Lịch miễn phí: kiểm tra, chạy thử, bảo dưỡng năm đầu | 6 | `backend/tori/models.py:1579` |
| `repair_quotes` | Các phiên bản báo giá sửa chữa | 10 | `backend/tori/models.py:1595` |
| `repair_lines` | Dòng công việc trong báo giá | 4 | `backend/tori/models.py:1614` |
| `repair_stock_movements` | Sổ kho do sửa chữa gây ra | 10 | `backend/tori/models.py:1629` |
| `fit_notices` | Thông báo thu hồi xác nhận lắp vừa | 7 | `backend/tori/models.py:1667` |

```mermaid
erDiagram
    services {
        text code PK
        text name_en
        text name_vi
        int minutes
        bigint price_vnd
        boolean assessment
        boolean active
        int revision
    }
    workshop_days {
        int store_id PK,FK
        date day PK
        jsonb intervals
        int revision
    }
    bookings {
        uuid id PK
        uuid order_id FK "có thể trống"
        uuid cart_service_id "có thể trống"
        text service_code FK
        int service_revision
        text name
        int store_id FK
        date day FK
        timestamptz starts_at
        timestamptz ends_at
        text state
        int revision
        bigint gross_minor
        bigint discount_minor
        bigint net_minor
        text fit_pin "có thể trống"
        jsonb policy
        timestamptz checked_in_at "có thể trống"
        timestamptz completed_at "có thể trống"
        text reason "có thể trống"
    }
    booking_units {
        uuid booking_id PK,FK
        uuid unit_id PK,FK
        boolean fitted
    }
    assessments {
        uuid booking_id PK,FK
        uuid principal
        text request_key
        jsonb request_data
        jsonb response_data
        jsonb events
    }
    repair_quotes {
        uuid assessment_id PK,FK
        int version PK
        uuid author_id FK
        timestamptz issued_at
        text reason
        timestamptz starts_at "có thể trống"
        text decision "có thể trống"
        timestamptz decided_at "có thể trống"
        uuid decided_by "có thể trống"
        uuid work_booking_id FK,UK "có thể trống"
    }
    repair_lines {
        uuid assessment_id PK,FK
        int version PK,FK
        int ordinal PK
        jsonb scope
    }
    repair_stock_movements {
        uuid assessment_id PK,FK
        int version PK,FK
        text operation PK
        int store_id PK,FK
        int variant_id PK,FK
        text lot PK,FK
        int physical_delta
        int held_delta
        uuid actor_id
        timestamptz recorded_at
    }
    fit_notices {
        uuid booking_id PK,FK
        int evidence_id FK
        timestamptz withdrawn_at
        uuid withdrawn_by "có thể trống"
        text reason
        jsonb resolution "có thể trống"
        jsonb staff_attestation "có thể trống"
    }
    stores ||--o{ workshop_days : "store_id"
    orders |o--o{ bookings : "order_id"
    services ||--o{ bookings : "service_code"
    workshop_days ||--o{ bookings : "store_id, day"
    bookings ||--o{ booking_units : "booking_id"
    order_units ||--o{ booking_units : "unit_id"
    bookings ||--o| assessments : "booking_id"
    assessments ||--o{ repair_quotes : "assessment_id"
    users ||--o{ repair_quotes : "author_id"
    bookings |o--o| repair_quotes : "work_booking_id"
    repair_quotes ||--o{ repair_lines : "assessment_id, version"
    repair_quotes ||--o{ repair_stock_movements : "assessment_id, version"
    inventory ||--o{ repair_stock_movements : "store_id, variant_id, lot"
    bookings ||--o| fit_notices : "booking_id"
    hardware_fit_evidence ||--o{ fit_notices : "evidence_id"
```
<!-- /er -->

- Cột `bookings.state` là chữ tự do, không có `CHECK` liệt kê trạng thái như `orders.state` (`backend/tori/models.py:1543`, `backend/tori/models.py:1567`). Các trạng thái chiếm chỗ do Python liệt kê (`backend/tori/workshop.py:164`).
- Không có ràng buộc nào ở cơ sở dữ liệu cấm hai lịch chồng giờ. Việc đó do hàm `fits` kiểm tra sau khi khóa dòng ngày của xưởng (`backend/tori/workshop.py:176`, `backend/tori/workshop.py:133`).
- `fit_pin` là chữ, chứa mã của `hardware_fit_evidence` nhưng không phải khóa ngoại. Nơi dùng phải đổi kiểu để so (`backend/tori/orders.py:279`).

## 2.9 Hỗ trợ và trợ lý

<!-- er:ho-tro -->
| Bảng | Nội dung | Số cột | Nơi khai báo |
| --- | --- | --- | --- |
| `support_threads` | Cuộc trò chuyện với nhân viên | 7 | `backend/tori/models.py:1704` |
| `support_messages` | Tin nhắn | 7 | `backend/tori/models.py:1723` |
| `support_hours` | Giờ hỗ trợ (một dòng) | 3 | `backend/tori/models.py:1883` |
| `assistant_settings` | Công tắc và trần chi của trợ lý (một dòng) | 4 | `backend/tori/models.py:1740` |
| `assistant_daily_spend` | Chi phí trợ lý theo ngày | 2 | `backend/tori/models.py:1760` |
| `assistant_daily_turns` | Số lượt hỏi theo người và ngày | 4 | `backend/tori/models.py:1777` |
| `assistant_turns` | Kết quả từng lượt hỏi, không có nội dung | 11 | `backend/tori/models.py:1789` |
| `assistant_exchanges` | Các lượt gần nhất của một phiên, để hỏi tiếp | 6 | `backend/tori/models.py:1816` |
| `assistant_address_keys` | Khóa của ngày để băm địa chỉ mạng | 2 | `backend/tori/models.py:1768` |
| `knowledge_answers` | Câu trả lời nhân viên viết sẵn, hai ngôn ngữ | 7 | `backend/tori/models.py:1836` |
| `knowledge_texts` | Các đoạn chữ để tìm câu trả lời gần đúng | 4 | `backend/tori/models.py:1862` |

```mermaid
erDiagram
    support_threads {
        uuid id PK
        uuid customer_id FK "có thể trống"
        uuid order_id FK "có thể trống"
        uuid first_id
        uuid claimant_id FK "có thể trống"
        boolean closed
        timestamptz created_at
    }
    support_messages {
        uuid thread_id PK,FK
        int seq PK
        uuid sender_id
        boolean staff
        uuid client_id
        text body
        timestamptz sent_at
    }
    support_hours {
        int id PK
        int revision
        jsonb schedule
    }
    assistant_settings {
        int id PK
        boolean enabled
        bigint daily_nanodollars "có thể trống"
        bigint monthly_nanodollars "có thể trống"
    }
    assistant_daily_spend {
        date day PK
        bigint nanodollars
    }
    assistant_daily_turns {
        date day PK
        uuid principal PK
        int turns
        bigint nanodollars
    }
    assistant_turns {
        uuid id PK
        timestamptz at
        text mode
        text reason "có thể trống"
        jsonb tools
        jsonb stops
        int milliseconds
        bigint nanodollars
        boolean helpful "có thể trống"
        jsonb corrections
        bytea owner_proof "có thể trống"
    }
    assistant_exchanges {
        bigint id PK
        bytea session_hash FK "có thể trống"
        uuid guest_id FK "có thể trống"
        text question
        text answer
        jsonb product_ids
    }
    assistant_address_keys {
        date day PK
        bytea key
    }
    knowledge_answers {
        text key PK
        text title_vi
        text body_vi
        text title_en
        text body_en
        boolean published
        int revision
    }
    knowledge_texts {
        bigint id PK
        text source
        text text
        boolean question
    }
    users |o--o{ support_threads : "claimant_id"
    users |o--o{ support_threads : "customer_id"
    orders |o--o{ support_threads : "order_id"
    support_threads ||--o{ support_messages : "thread_id"
    guest_sessions |o--o{ assistant_exchanges : "guest_id"
    sessions |o--o{ assistant_exchanges : "session_hash"
```
<!-- /er -->

- Cuộc trò chuyện thuộc về một tài khoản hoặc một đơn của khách vãng lai, không cả hai (`backend/tori/models.py:1707`).
- Số thứ tự tin nhắn là một phần khóa chính. Mã do trình duyệt sinh chống gửi trùng (`backend/tori/models.py:1725`).
- `assistant_turns` không giữ nội dung và không giữ tên người hỏi (`backend/tori/models.py:1790`). Câu hỏi đã lọc và câu trả lời nằm ở `assistant_exchanges`, xóa theo phiên (`backend/tori/models.py:1826`).
- Số lượt theo địa chỉ mạng được đếm bằng mã băm, khóa băm đổi mỗi ngày và bị xóa khi hết ngày (`backend/tori/assistant_budget.py:77`, `backend/tori/assistant_budget.py:70`).

## 2.10 Migration

Có 68 tệp trong `backend/migrations/versions/`, nối thành một chuỗi, đầu chuỗi là `f_bank_transfer`. Các tệp đầu đánh số `0001` đến `0024`, các tệp sau mang tên tính năng. CI chạy đủ vòng: nâng lên, so với model, lùi về rỗng, nâng lại (`.github/workflows/ci.yml:79`, `.github/workflows/ci.yml:81`).
