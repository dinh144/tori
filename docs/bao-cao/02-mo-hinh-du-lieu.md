# 2. Mô hình dữ liệu

Toàn bộ bảng khai báo trong một tệp, `backend/tori/models.py`, bằng SQLAlchemy 2 kiểu `Mapped`. Có 96 bảng, chia thành 9 nhóm dưới đây. Phần nằm giữa hai dấu `er` là do script sinh ra, đừng sửa tay.

Kiểm tra sơ đồ còn khớp với model, hoặc vẽ lại, trong `backend/`:

```sh
uv run --locked python ../docs/bao-cao/er.py
uv run --locked python ../docs/bao-cao/er.py --write
```

Script báo lỗi khi thêm, bớt bảng hay cột, đổi kiểu, khóa, tính bắt buộc, hoặc khi dòng khai báo dời chỗ. Nó chỉ đọc model. Việc model khớp với cơ sở dữ liệu thật do `alembic check` trong CI lo (`.github/workflows/ci.yml:86`).

Cách đọc sơ đồ:

- Trong phần "Các cột": `PK` khóa chính, `FK` khóa ngoại, `UK` duy nhất. Khóa chính nhiều cột thì mỗi cột đều ghi `PK`.
- Nhãn trên đường nối là cột khóa ngoại ở bảng con. `||` là bắt buộc có cha, `|o` là có thể không có. Nhiều khóa ngoại tới cùng một bảng thì vẽ chung một đường, tên cột cách nhau bằng dấu `/`.
- Hình chỉ vẽ tên bảng và đường nối. Các cột nằm ngay dưới hình, bấm "Các cột" để mở. Bảng không có trong danh sách của nhóm là bảng của nhóm khác.
- Ràng buộc `CHECK` và chỉ mục duy nhất có điều kiện không vẽ được, các ràng buộc đáng chú ý ghi bằng lời dưới mỗi nhóm.

## 2.1 Tài khoản và quyền truy cập

<!-- er:tai-khoan -->
| Bảng | Nội dung | Số cột | Nơi khai báo |
| --- | --- | --- | --- |
| `stores` | Cửa hàng | 4 | `backend/tori/models.py:54` |
| `users` | Tài khoản: khách, nhân viên, quản trị | 8 | `backend/tori/models.py:63` |
| `identities` | Danh tính Google, Facebook gắn với tài khoản | 3 | `backend/tori/models.py:111` |
| `sessions` | Phiên đăng nhập, chỉ lưu hàm băm của mã | 10 | `backend/tori/models.py:121` |
| `guest_sessions` | Phiên của khách chưa đăng nhập | 4 | `backend/tori/models.py:421` |
| `login_limits` | Bộ đếm giới hạn số lần gọi theo khóa và khung giờ | 3 | `backend/tori/models.py:413` |
| `mail_proofs` | Bằng chứng gửi qua thư (xác minh, đặt lại mật khẩu, mở đơn...) | 7 | `backend/tori/models.py:823` |
| `mail_proof_tokens` | Hàm băm của mã trong từng thư | 2 | `backend/tori/models.py:837` |
| `social_signup_proofs` | Đăng ký qua mạng xã hội còn chờ xác nhận email | 4 | `backend/tori/models.py:846` |
| `order_access_grants` | Quyền mở một đơn của khách vãng lai qua thư | 3 | `backend/tori/models.py:860` |
| `order_claims` | Đơn của khách vãng lai đã được nhận về một tài khoản | 3 | `backend/tori/models.py:868` |
| `account_deletions` | Yêu cầu xóa tài khoản và kết quả | 6 | `backend/tori/models.py:85` |
| `desk_role_changes` | Lịch sử đổi vai trò, kèm lý do | 9 | `backend/tori/models.py:759` |
| `admin_audit_events` | Nhật ký thao tác quản trị | 7 | `backend/tori/models.py:35` |

```mermaid
erDiagram
    direction LR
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
    users |o--o{ account_deletions : "confirmed_by / user_id"
    users ||--o{ desk_role_changes : "actor_id / user_id"
    stores |o--o{ desk_role_changes : "previous_store_id / store_id"
```

Không vẽ vì không nối với bảng nào: `guest_sessions`, `login_limits`, `admin_audit_events`.

<details><summary>Các cột</summary>

- **stores**: `id` int (PK); `code` text (UK); `name_vi` text; `name_en` text
- **users**: `id` uuid (PK); `email` text; `password_hash` text (có thể trống); `email_verified_at` timestamptz (có thể trống); `role` text; `active` boolean; `store_id` int (FK, có thể trống); `created_at` timestamptz
- **identities**: `provider` text (PK); `subject` text (PK); `user_id` uuid (FK)
- **sessions**: `token_hash` bytea (PK); `user_id` uuid (FK); `role` text; `expires_at` timestamptz; `id` uuid (UK); `browser` text (có thể trống); `system` text (có thể trống); `created_at` timestamptz; `last_used_at` timestamptz; `proved_at` timestamptz (có thể trống)
- **guest_sessions**: `id` uuid (PK); `token_hash` bytea (UK); `expires_at` timestamptz; `conversation` uuid
- **login_limits**: `client` text (PK); `window_start` timestamptz; `attempts` int
- **mail_proofs**: `id` uuid (PK); `purpose` text; `email` text; `user_id` uuid (FK, có thể trống); `order_id` uuid (FK, có thể trống); `expires_at` timestamptz; `used_at` timestamptz (có thể trống)
- **mail_proof_tokens**: `token_hash` bytea (PK); `proof_id` uuid (FK)
- **social_signup_proofs**: `proof_id` uuid (PK, FK); `provider` text; `subject` text; `browser_token_hash` bytea
- **order_access_grants**: `token_hash` bytea (PK); `order_id` uuid (FK); `expires_at` timestamptz
- **order_claims**: `order_id` uuid (PK, FK); `user_id` uuid (FK); `claimed_at` timestamptz
- **account_deletions**: `id` uuid (PK); `user_id` uuid (FK); `requested_at` timestamptz; `withdrawn_at` timestamptz (có thể trống); `confirmed_at` timestamptz (có thể trống); `confirmed_by` uuid (FK, có thể trống)
- **desk_role_changes**: `id` bigint (PK); `user_id` uuid (FK); `actor_id` uuid (FK); `previous_role` text; `previous_store_id` int (FK, có thể trống); `role` text; `store_id` int (FK, có thể trống); `reason` text; `recorded_at` timestamptz
- **admin_audit_events**: `id` bigint (PK); `occurred_at` timestamptz; `actor_id` uuid; `action` text; `subject_id` text (có thể trống); `store_id` int (có thể trống); `details` jsonb (có thể trống)

</details>
<!-- /er -->

- Vai trò chỉ là `customer`, `staff`, `admin`. Nhân viên bắt buộc thuộc một cửa hàng, hai vai trò kia bắt buộc không (`backend/tori/models.py:66`, `backend/tori/models.py:68`).
- Email là duy nhất không phân biệt hoa thường (`backend/tori/models.py:70`).
- Mỗi tài khoản có nhiều nhất một yêu cầu xóa đang mở (`backend/tori/models.py:94`).
- Nhật ký quản trị chỉ ghi thêm: trigger trong cơ sở dữ liệu chặn sửa và xóa (`backend/migrations/versions/admin_audit.py:42`). Cột `actor_id` không phải khóa ngoại (`backend/tori/models.py:47`).
- Đổi vai trò hoặc khóa tài khoản thì trigger thu hồi phiên đăng nhập (`backend/migrations/versions/0002_limit_sign_in_attempts_and_revoke_stale_.py:36`).

## 2.2 Danh mục

<!-- er:danh-muc -->
| Bảng | Nội dung | Số cột | Nơi khai báo |
| --- | --- | --- | --- |
| `product_categories` | Loại sản phẩm | 4 | `backend/tori/models.py:160` |
| `products` | Sản phẩm: xe, phụ kiện, phụ tùng... | 10 | `backend/tori/models.py:169` |
| `bikes` | Phần riêng của sản phẩm là xe | 7 | `backend/tori/models.py:147` |
| `product_translations` | Tên và mô tả theo ngôn ngữ | 4 | `backend/tori/models.py:242` |
| `product_finishes` | Màu của sản phẩm | 3 | `backend/tori/models.py:269` |
| `variants` | Biến thể bán được (SKU), giá và khối lượng | 13 | `backend/tori/models.py:284` |
| `size_rules` | Bảng cỡ theo hãng, có nguồn | 8 | `backend/tori/models.py:254` |
| `product_media` | Ảnh đại diện và mô hình 3D | 12 | `backend/tori/models.py:331` |
| `product_photos` | Ảnh do quản trị viên tải lên | 6 | `backend/tori/models.py:364` |
| `part_hotspots` | Điểm gắn phụ tùng trên ảnh hoặc mô hình | 6 | `backend/tori/models.py:1894` |
| `hardware_fit_evidence` | Bằng chứng hai biến thể lắp vừa nhau | 10 | `backend/tori/models.py:1308` |
| `journal_posts` | Bài nhật ký song ngữ | 12 | `backend/tori/models.py:210` |
| `launch_items` | Món cửa hàng cân nhắc nhập, để khách bỏ phiếu | 12 | `backend/tori/models.py:1839` |
| `launch_votes` | Phiếu của khách, mỗi người một phiếu cho mỗi món | 3 | `backend/tori/models.py:1869` |

```mermaid
erDiagram
    direction LR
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
    variants ||--o{ hardware_fit_evidence : "attachment_variant_id / host_variant_id"
    products |o--o{ journal_posts : "cover_product_id"
    launch_items ||--o{ launch_votes : "item_id"
    users ||--o{ launch_votes : "user_id"
```

<details><summary>Các cột</summary>

- **product_categories**: `code` text (PK); `name_vi` text; `name_en` text; `retired` boolean
- **products**: `id` int (PK); `slug` text (UK); `kind` text; `category` text (FK); `bike_id` int (FK, UK, có thể trống); `bike_key` bigint; `specs` jsonb; `provenance` jsonb; `lifecycle` text; `revision` int
- **bikes**: `id` int (PK); `slug` text (UK); `category` text; `specs` jsonb; `published` boolean; `demo` boolean; `revision` int
- **product_translations**: `product_id` int (PK, FK); `locale` text (PK); `name` text; `description` text
- **product_finishes**: `product_id` int (PK, FK); `name` text (PK); `paint_hex` text (có thể trống)
- **variants**: `id` int (PK); `product_id` int (FK); `bike_id` int (FK, có thể trống); `bike_key` bigint (FK); `sku` text (UK); `size` text (có thể trống); `finish` text (có thể trống); `options` jsonb; `finish_name` text (FK, có thể trống); `price_vnd` bigint (có thể trống); `weight_grams` bigint (có thể trống); `archived` boolean; `revision` int
- **size_rules**: `product_id` int (PK, FK); `size` text (PK); `source_url` text; `chart_version` text; `region` text; `model_year` int; `verified_on` date; `bounds` jsonb
- **product_media**: `id` int (PK); `product_id` int (FK); `finish_name` text (FK, có thể trống); `glb_path` text (có thể trống); `poster_path` text; `angle_paths` jsonb; `usdz_path` text (có thể trống); `reference_size` text (có thể trống); `version` text; `rights_record` text; `photo_reviewed_at` timestamptz (có thể trống); `reviewed_at` timestamptz (có thể trống)
- **product_photos**: `id` uuid (PK); `product_id` int (FK); `position` int; `alt_vi` text; `alt_en` text; `retired` boolean
- **part_hotspots**: `id` int (PK); `variant_id` int (FK); `revision` int; `media_id` int (FK); `reviewed_at` timestamptz (có thể trống); `details` jsonb
- **hardware_fit_evidence**: `id` int (PK); `host_variant_id` int (FK); `attachment_variant_id` int (FK); `host_revision` int; `attachment_revision` int; `host_lot` text (có thể trống); `attachment_lot` text (có thể trống); `interface` text; `evidence` jsonb; `withdrawn_at` timestamptz (có thể trống)
- **journal_posts**: `slug` text (PK); `state` text; `revision` int; `title_vi` text; `description_vi` text; `body_vi` text; `title_en` text; `description_en` text; `body_en` text; `cover_product_id` int (FK, có thể trống); `cover_url` text (có thể trống); `published_at` timestamptz (có thể trống)
- **launch_items**: `id` uuid (PK); `name_vi` text; `name_en` text; `intro_vi` text; `intro_en` text; `photo_id` uuid (UK, có thể trống); `opened_at` timestamptz (có thể trống); `closes_at` timestamptz (có thể trống); `outcome` text (có thể trống); `reason_vi` text (có thể trống); `reason_en` text (có thể trống); `created_at` timestamptz
- **launch_votes**: `item_id` uuid (PK, FK); `user_id` uuid (PK, FK); `created_at` timestamptz

</details>
<!-- /er -->

- Sản phẩm là xe khi và chỉ khi có `bike_id` (`backend/tori/models.py:178`). Cột tính sẵn `bike_key` không bao giờ trống, nhờ đó khóa ngoại kép kiểm được mọi biến thể (`backend/tori/models.py:196`).
- Biến thể của xe bắt buộc có cỡ và màu khớp với `options` (`backend/tori/models.py:299`).
- Mô hình 3D chỉ được đánh dấu đã duyệt khi có tệp và ảnh cũng đã duyệt (`backend/tori/models.py:342`).
- Bài nhật ký chỉ được đăng khi đủ hai ngôn ngữ (`backend/tori/models.py:219`).
- Món chờ bỏ phiếu mà bị từ chối thì bắt buộc có lý do bằng hai ngôn ngữ (`backend/tori/models.py:1839`).

## 2.3 Kho

<!-- er:kho -->
| Bảng | Nội dung | Số cột | Nơi khai báo |
| --- | --- | --- | --- |
| `inventory` | Tồn kho theo cửa hàng, biến thể và lô | 6 | `backend/tori/models.py:381` |
| `holds` | Giữ hàng của một đơn tại một cửa hàng | 3 | `backend/tori/models.py:686` |
| `hold_lines` | Số lượng giữ theo biến thể và lô | 5 | `backend/tori/models.py:696` |
| `stock_movements` | Sổ kho do đơn hàng gây ra | 7 | `backend/tori/models.py:717` |
| `desk_stock_movements` | Sổ kho do nhân viên nhập hoặc điều chỉnh | 9 | `backend/tori/models.py:737` |
| `stock_pair_revisions` | Số phiên bản để báo tồn kho công khai thay đổi | 3 | `backend/tori/models.py:401` |

```mermaid
erDiagram
    direction LR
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

<details><summary>Các cột</summary>

- **inventory**: `store_id` int (PK, FK); `variant_id` int (PK, FK); `lot` text (PK); `on_hand` int; `held` int; `revision` int
- **holds**: `order_id` uuid (PK, FK); `store_id` int (PK, FK); `state` text
- **hold_lines**: `order_id` uuid (PK, FK); `store_id` int (PK, FK); `variant_id` int (PK, FK); `lot` text (PK, FK); `quantity` int
- **stock_movements**: `order_id` uuid (PK, FK); `operation` text (PK); `store_id` int (PK, FK); `variant_id` int (PK, FK); `lot` text (PK, FK); `physical_delta` int; `held_delta` int
- **desk_stock_movements**: `store_id` int (PK, FK); `variant_id` int (PK, FK); `lot` text (PK, FK); `revision` int (PK); `actor_id` uuid (FK); `action` text; `delta` int; `reason` text; `recorded_at` timestamptz
- **stock_pair_revisions**: `store_id` int (PK, FK); `variant_id` int (PK, FK); `revision` bigint

</details>
<!-- /er -->

- Số giữ không âm và không vượt số đang có, do cơ sở dữ liệu ép (`backend/tori/models.py:384`). Đây là chốt cuối chống bán quá số hàng.
- Tồn kho tính theo ba khóa: cửa hàng, biến thể, lô (`backend/tori/models.py:381`). Lô chưa rõ mang tên `unverified` (`backend/tori/models.py:378`).
- Mọi thay đổi do đơn hàng đi qua một hàm vừa đổi số vừa ghi sổ (`backend/tori/orders.py:222`).
- `stock_pair_revisions` do trigger tăng số, không phải do Python (`backend/migrations/versions/0023_public_stock.py:28`).

## 2.4 Giỏ hàng, báo giá, giảm giá và điểm

<!-- er:gio-hang -->
| Bảng | Nội dung | Số cột | Nơi khai báo |
| --- | --- | --- | --- |
| `checkouts` | Một lần mua của khách hoặc khách vãng lai | 4 | `backend/tori/models.py:433` |
| `carts` | Giỏ hàng của lần mua | 2 | `backend/tori/models.py:459` |
| `cart_lines` | Dòng hàng trong giỏ | 4 | `backend/tori/models.py:493` |
| `cart_services` | Dịch vụ xưởng trong giỏ | 7 | `backend/tori/models.py:1354` |
| `cart_proposals` | Đề nghị thêm hàng của trợ lý, chờ khách xác nhận | 14 | `backend/tori/models.py:1508` |
| `quotes` | Báo giá đóng băng, có hạn | 6 | `backend/tori/models.py:524` |
| `exchange_rates` | Tỷ giá USD theo ngày | 5 | `backend/tori/models.py:505` |
| `setups` | Cấu hình xe khách đã lưu | 6 | `backend/tori/models.py:469` |
| `setup_items` | Món trong cấu hình đã lưu | 3 | `backend/tori/models.py:483` |
| `discount_policy` | Trần giảm giá chung (một dòng) | 3 | `backend/tori/models.py:1027` |
| `discount_codes` | Mã giảm giá | 8 | `backend/tori/models.py:1039` |
| `reward_rules` | Các phiên bản luật điểm thưởng | 9 | `backend/tori/models.py:535` |
| `reward_accounts` | Ví điểm | 1 | `backend/tori/models.py:563` |
| `reward_entries` | Sổ điểm chỉ ghi thêm | 9 | `backend/tori/models.py:568` |

```mermaid
erDiagram
    direction LR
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
```

Không vẽ vì không nối với bảng nào: `discount_policy`, `discount_codes`.

<details><summary>Các cột</summary>

- **checkouts**: `id` uuid (PK); `user_id` uuid (FK, có thể trống); `guest_id` uuid (FK, có thể trống); `is_current` boolean
- **carts**: `checkout_id` uuid (PK, FK); `revision` int
- **cart_lines**: `bike_unit_id` uuid (FK, có thể trống); `checkout_id` uuid (PK, FK); `variant_id` int (PK, FK); `quantity` int
- **cart_services**: `id` uuid (PK); `checkout_id` uuid (FK); `service_code` text (FK); `store_id` int (FK); `starts_at` timestamptz; `goods_skus` jsonb; `fit_pin` text (có thể trống)
- **cart_proposals**: `id` uuid (PK); `checkout_id` uuid (FK); `principal` uuid; `session_hash` bytea; `cart_revision` int; `variant_id` int; `sku` text; `options` jsonb; `variant_revision` int; `unit_vnd` bigint; `quantity` int; `previous_quantity` int; `expires_at` timestamptz; `consumed` boolean
- **quotes**: `id` uuid (PK); `checkout_id` uuid (FK); `rate_id` int (FK, có thể trống); `cart_revision` int; `expires_at` timestamptz; `snapshot` jsonb
- **exchange_rates**: `id` int (PK); `source` text; `effective_on` date; `vnd_per_usd` numeric; `fetched_at` timestamptz
- **setups**: `id` uuid (PK); `user_id` uuid (FK); `request_key` uuid; `request_digest` text; `revision` int; `created_at` timestamptz
- **setup_items**: `setup_id` uuid (PK, FK); `position` int (PK); `selection` jsonb
- **discount_policy**: `id` int (PK); `cap_bps` int; `revision` int
- **discount_codes**: `code` text (PK); `kind` text; `value` bigint; `stackable` boolean; `active` boolean; `starts_at` timestamptz; `ends_at` timestamptz (có thể trống); `revision` int
- **reward_rules**: `version` int (PK); `earn_vnd` bigint (có thể trống); `redeem_vnd` bigint (có thể trống); `min_points` int (có thể trống); `max_percent` int (có thể trống); `max_vnd` bigint (có thể trống); `expires_days` int (có thể trống); `actor_id` uuid (FK); `created_at` timestamptz
- **reward_accounts**: `user_id` uuid (PK, FK)
- **reward_entries**: `key` text (PK); `user_id` uuid (FK); `order_id` uuid (FK, có thể trống); `source` text (FK, có thể trống); `kind` text; `points` bigint; `usable_at` timestamptz (có thể trống); `expires_at` timestamptz (có thể trống); `created_at` timestamptz

</details>
<!-- /er -->

- Một lần mua thuộc về đúng một người: tài khoản hoặc khách vãng lai (`backend/tori/models.py:437`). Mỗi người có nhiều nhất một lần mua hiện hành (`backend/tori/models.py:440`, `backend/tori/models.py:446`).
- Báo giá giữ nguyên yêu cầu, giỏ và kết quả tính trong cột `snapshot` dạng JSONB (`backend/tori/checkout.py:1060`).
- Sổ điểm chỉ ghi thêm nhờ trigger (`backend/migrations/versions/f_rewards.py:89`). Giá trị đổi điểm không quá 10% giá trị tích (`backend/tori/models.py:546`).

## 2.5 Đơn hàng và giao nhận

<!-- er:don-hang -->
| Bảng | Nội dung | Số cột | Nơi khai báo |
| --- | --- | --- | --- |
| `orders` | Đơn hàng và ảnh chụp điều khoản lúc đặt | 13 | `backend/tori/models.py:641` |
| `order_lines` | Dòng hàng của đơn | 12 | `backend/tori/models.py:961` |
| `order_units` | Từng chiếc hàng, có giá thực trả riêng | 12 | `backend/tori/models.py:983` |
| `order_history` | Lịch sử thao tác trên đơn | 6 | `backend/tori/models.py:1016` |
| `order_actions` | Kết quả đã trả cho một khóa chống lặp | 4 | `backend/tori/models.py:1284` |
| `shipments` | Kiện giao từ một cửa hàng | 11 | `backend/tori/models.py:878` |
| `transfers` | Chuyển hàng giữa hai cửa hàng để nhận | 8 | `backend/tori/models.py:939` |
| `delivery_trips` | Chuyến giao mô phỏng của một kiện, mỗi lần giao một dòng | 17 | `backend/tori/models.py:902` |
| `pickup_slots` | Khung giờ nhận hàng | 7 | `backend/tori/models.py:627` |
| `appointments` | Lịch nhận hàng của đơn | 3 | `backend/tori/models.py:775` |
| `delivery_localities` | Khu vực giao hàng | 5 | `backend/tori/models.py:598` |
| `delivery_coverage` | Cửa hàng nào giao khu vực nào, mấy ngày | 7 | `backend/tori/models.py:607` |
| `shipping_weight_bands` | Phí giao theo khối lượng | 5 | `backend/tori/models.py:1292` |

```mermaid
erDiagram
    direction LR
    checkouts ||--o{ orders : "checkout_id"
    quotes ||--o{ orders : "quote_id"
    product_media |o--o{ order_lines : "media_id"
    orders ||--o{ order_lines : "order_id"
    variants ||--o{ order_lines : "variant_id"
    order_lines ||--o{ order_units : "line_id"
    stores |o--o{ order_units : "pickup_store_id / source_store_id"
    shipments |o--o{ order_units : "shipment_id"
    transfers |o--o{ order_units : "transfer_id"
    orders ||--o{ order_history : "order_id"
    orders ||--o{ order_actions : "order_id"
    orders ||--o{ shipments : "order_id"
    stores ||--o{ shipments : "store_id"
    stores ||--o{ transfers : "destination_store_id / source_store_id"
    orders ||--o{ transfers : "order_id"
    users |o--o{ transfers : "received_by"
    shipments ||--o{ delivery_trips : "shipment_id"
    stores ||--o{ pickup_slots : "store_id"
    orders ||--o| appointments : "order_id"
    pickup_slots ||--o{ appointments : "slot_id"
    delivery_localities ||--o{ delivery_coverage : "locality"
    stores ||--o{ delivery_coverage : "store_id"
    delivery_localities ||--o{ shipping_weight_bands : "locality"
```

<details><summary>Các cột</summary>

- **orders**: `id` uuid (PK); `checkout_id` uuid (FK); `quote_id` uuid (FK); `principal` uuid; `request_key` text; `request_digest` text; `state` text; `abandoned` boolean; `revision` int; `deadline` timestamptz; `currency` text; `total_minor` bigint; `snapshot` jsonb
- **order_lines**: `id` uuid (PK); `order_id` uuid (FK); `variant_id` int (FK); `sku` text; `name` text; `size` text (có thể trống); `finish` text (có thể trống); `options` jsonb; `media_id` int (FK, có thể trống); `photos` jsonb; `quantity` int; `unit_minor` bigint
- **order_units**: `id` uuid (PK); `line_id` uuid (FK); `ordinal` int; `source_store_id` int (FK); `lot` text; `shipment_id` uuid (FK, có thể trống); `pickup_store_id` int (FK, có thể trống); `transfer_id` uuid (FK, có thể trống); `gross_minor` bigint; `discount_minor` bigint; `net_minor` bigint; `disposition` text
- **order_history**: `id` bigint (PK); `order_id` uuid (FK); `operation` text; `actor_id` uuid; `recorded_at` timestamptz; `details` jsonb (có thể trống)
- **order_actions**: `order_id` uuid (PK, FK); `key` text (PK); `digest` text; `response` jsonb
- **shipments**: `id` uuid (PK); `order_id` uuid (FK); `store_id` int (FK); `status` text; `cash_delivery_attempts` int; `promised_on` date; `coverage_revision` int; `fee_vnd` bigint; `tracking` text (có thể trống); `shipped_at` timestamptz (có thể trống); `delivered_at` timestamptz (có thể trống)
- **transfers**: `id` uuid (PK); `order_id` uuid (FK); `source_store_id` int (FK); `destination_store_id` int (FK); `status` text; `sent_at` timestamptz (có thể trống); `received_at` timestamptz (có thể trống); `received_by` uuid (FK, có thể trống)
- **delivery_trips**: `id` uuid (PK); `shipment_id` uuid (FK); `attempt` int; `place` text (có thể trống); `pace` text; `duration_seconds` int; `started_at` timestamptz; `base_seconds` float8; `moved_at` timestamptz; `speed` int; `paused` boolean; `on_way_at` timestamptz (có thể trống); `near_at` timestamptz (có thể trống); `arrived_at` timestamptz (có thể trống); `failed_at` timestamptz (có thể trống); `failed_reason` text (có thể trống); `revision` int
- **pickup_slots**: `id` int (PK); `store_id` int (FK); `starts_at` timestamptz; `ends_at` timestamptz; `capacity` int; `revision` int; `closed` boolean
- **appointments**: `order_id` uuid (PK, FK); `slot_id` int (FK); `state` text
- **delivery_localities**: `code` text (PK); `name_vi` text (có thể trống); `name_en` text (có thể trống); `active` boolean; `revision` int
- **delivery_coverage**: `locality` text (PK, FK); `store_id` int (PK, FK); `fee_vnd` bigint; `lead_days` int; `revision` int; `service_days` jsonb; `active` boolean
- **shipping_weight_bands**: `locality` text (PK, FK); `max_weight_grams` bigint (PK); `fee_vnd` bigint; `revision` int; `active` boolean

</details>
<!-- /er -->

- Trạng thái đơn: `pending`, `checking`, `kept`, `closed` (`backend/tori/models.py:647`).
- Mỗi lần mua có nhiều nhất một đơn chưa ngã ngũ và một đơn được giữ (`backend/tori/models.py:653`, `backend/tori/models.py:659`).
- Mỗi chiếc hàng là một dòng `order_units`, đi theo đúng một đường: giao tận nơi hoặc nhận tại cửa hàng (`backend/tori/models.py:993`). Vì vậy trả hàng, bảo hành và hoàn tiền tính được từng chiếc.
- Mỗi lần giao mô phỏng là một dòng `delivery_trips`, đánh số theo kiện (`backend/tori/models.py:907`). Bảng chỉ giữ tên phường, không giữ địa chỉ.
- `principal` là mã của tài khoản hoặc của phiên khách, nên không phải khóa ngoại (`backend/tori/models.py:674`).

## 2.6 Thanh toán và hoàn tiền

<!-- er:thanh-toan -->
| Bảng | Nội dung | Số cột | Nơi khai báo |
| --- | --- | --- | --- |
| `payments` | Thanh toán của đơn | 12 | `backend/tori/models.py:1069` |
| `capture_decisions` | Quyết định khi có tiền: giữ đơn hay trả lại | 5 | `backend/tori/models.py:793` |
| `refunds` | Khoản hoàn tiền | 10 | `backend/tori/models.py:1115` |
| `refund_units` | Chiếc hàng nào thuộc khoản hoàn nào | 3 | `backend/tori/models.py:1145` |
| `refund_attempts` | Từng lần gửi lệnh hoàn tới Stripe | 6 | `backend/tori/models.py:1158` |
| `event_inbox` | Sự kiện Stripe đã nhận, chờ xử lý | 8 | `backend/tori/models.py:1098` |
| `outbox_jobs` | Việc gửi ra ngoài: phiên Stripe, thư | 8 | `backend/tori/models.py:809` |

```mermaid
erDiagram
    direction LR
    orders ||--o| payments : "order_id"
    orders ||--o{ capture_decisions : "order_id"
    bookings |o--o{ refunds : "booking_id"
    orders ||--o{ refunds : "order_id"
    capture_decisions ||--o{ refunds : "settlement_key"
    refunds ||--o{ refund_units : "refund_id"
    order_units ||--o{ refund_units : "unit_id"
    refunds ||--o{ refund_attempts : "refund_id"
    orders |o--o{ outbox_jobs : "order_id"
```

Không vẽ vì không nối với bảng nào: `event_inbox`.

<details><summary>Các cột</summary>

- **payments**: `order_id` uuid (PK, FK); `currency` text; `expected_minor` bigint; `state` text; `method` text; `provider_session_id` text (UK, có thể trống); `provider_intent_id` text (UK, có thể trống); `first_sent_at` timestamptz (có thể trống); `last_checked_at` timestamptz (có thể trống); `refund_generation` int; `refund_lease_until` timestamptz (có thể trống); `review_reason` text (có thể trống)
- **capture_decisions**: `settlement_key` text (PK); `source` text; `order_id` uuid (FK); `outcome` text; `amount_minor` bigint
- **refunds**: `id` uuid (PK); `order_id` uuid (FK); `booking_id` uuid (FK, có thể trống); `settlement_key` text (FK); `operation` text (UK); `amount_minor` bigint; `includes_delivery_fee` boolean; `status` text; `review_reason` text (có thể trống); `next_attempt_at` timestamptz
- **refund_units**: `unit_id` uuid (PK, FK); `refund_id` uuid (PK, FK); `amount_minor` bigint (có thể trống)
- **refund_attempts**: `key` text (PK); `refund_id` uuid (FK); `generation` int; `first_sent_at` timestamptz; `provider_refund_id` text (UK, có thể trống); `status` text
- **event_inbox**: `event_id` text (PK); `object_id` text; `kind` text; `status` text; `lease_generation` int; `lease_until` timestamptz (có thể trống); `next_run_at` timestamptz; `received_at` timestamptz
- **outbox_jobs**: `operation_key` text (PK); `kind` text; `order_id` uuid (FK, có thể trống); `payload` jsonb; `status` text; `lease_generation` int; `lease_until` timestamptz (có thể trống); `next_run_at` timestamptz

</details>
<!-- /er -->

- Cách trả: `card`, `no_charge`, `cash_pickup`, `cash_delivery`. Tiền mặt chỉ có VND và không được dính mã Stripe (`backend/tori/models.py:1059`). Đơn đặt cọc vẫn là `card`, nhưng `expected_minor` là tiền cọc, và chỉ có VND (`backend/tori/orders.py:728`).
- Mỗi khoản tiền nhận được có đúng một quyết định: `sale` hoặc `reversal` (`backend/tori/models.py:797`). Đơn đặt cọc có hai khoản `sale`: cọc bằng thẻ và phần còn lại bằng tiền mặt (`backend/tori/cash.py:134`).
- Phí giao hàng chỉ được hoàn một lần cho mỗi lần thu (`backend/tori/models.py:1120`). Một chiếc hàng của đơn đặt cọc có thể nằm trong hai khoản hoàn (một phần về thẻ, một phần tiền mặt), nên khóa chính là cặp chiếc hàng và khoản hoàn (`backend/tori/models.py:1150`). Hai lần trả cho cùng một chiếc bị chặn ở mã: chiếc hàng không còn `active` thì không quyết toán lại được (`backend/tori/aftercare.py:818`).
- `outbox_jobs` và `event_inbox` là hai hàng đợi, đều có hạn thuê và số lần thuê (`backend/tori/models.py:816`, `backend/tori/models.py:1105`).

## 2.7 Sau bán hàng

<!-- er:sau-ban -->
| Bảng | Nội dung | Số cột | Nơi khai báo |
| --- | --- | --- | --- |
| `return_claims` | Yêu cầu trả hoặc đổi một chiếc hàng | 14 | `backend/tori/models.py:1169` |
| `return_photos` | Ảnh của yêu cầu trả hàng và thu xe cũ | 7 | `backend/tori/models.py:1206` |
| `trade_ins` | Yêu cầu thu xe cũ và số tiền trừ | 17 | `backend/tori/models.py:1236` |
| `warranty_requests` | Yêu cầu bảo hành | 8 | `backend/tori/models.py:1811` |
| `frame_serials` | Số khung đã ghi khi giao xe | 9 | `backend/tori/models.py:1776` |
| `handover_events` | Nhật ký lắp và giao xe | 7 | `backend/tori/models.py:1880` |
| `reviews` | Đánh giá của người đã nhận hàng, và đánh giá mẫu có dấu riêng | 10 | `backend/tori/models.py:1716` |
| `review_changes` | Lịch sử ẩn, hiện đánh giá | 6 | `backend/tori/models.py:1764` |

```mermaid
erDiagram
    direction LR
    variants |o--o{ return_claims : "exchange_variant_id"
    orders ||--o{ return_claims : "order_id"
    order_units ||--o{ return_claims : "unit_id"
    return_claims |o--o{ return_photos : "claim_id"
    orders |o--o{ return_photos : "order_id"
    trade_ins |o--o{ return_photos : "trade_in_id"
    orders |o--o| trade_ins : "order_id"
    users |o--o{ trade_ins : "proposed_by / user_id"
    stores ||--o{ trade_ins : "store_id"
    orders ||--o{ warranty_requests : "order_id"
    order_units ||--o{ warranty_requests : "unit_id"
    users ||--o{ frame_serials : "actor_id"
    stores ||--o{ frame_serials : "store_id"
    order_units ||--o{ frame_serials : "unit_id"
    users ||--o{ handover_events : "actor_id"
    order_units ||--o{ handover_events : "bike_unit_id / unit_id"
    stores ||--o{ handover_events : "store_id"
    users ||--o{ reviews : "author_id"
    order_lines ||--o{ reviews : "line_id"
    users ||--o{ review_changes : "actor_id"
    reviews ||--o{ review_changes : "review_id"
```

<details><summary>Các cột</summary>

- **return_claims**: `id` uuid (PK); `unit_id` uuid (FK); `order_id` uuid (FK); `status` text; `reason` text; `issue` text (có thể trống); `requested_at` timestamptz; `cutoff_at` timestamptz; `condition` text (có thể trống); `verified_issue` text (có thể trống); `inspection_reason` text (có thể trống); `exchange_variant_id` int (FK, có thể trống); `exchange_lot` text (có thể trống); `exchange_expires_at` timestamptz (có thể trống)
- **return_photos**: `id` uuid (PK); `order_id` uuid (FK, có thể trống); `claim_id` uuid (FK, có thể trống); `trade_in_id` uuid (FK, có thể trống); `owner_id` uuid; `created_at` timestamptz; `content` bytea (có thể trống)
- **trade_ins**: `id` uuid (PK); `user_id` uuid (FK); `store_id` int (FK); `request_key` text; `bike` text; `condition` text; `status` text; `credit_vnd` bigint (có thể trống); `note` text (có thể trống); `order_id` uuid (FK, UK, có thể trống); `expires_at` timestamptz (có thể trống); `proposed_vnd` bigint (có thể trống); `proposed_note` text (có thể trống); `proposed_by` uuid (FK, có thể trống); `requested_at` timestamptz; `updated_at` timestamptz; `revision` int
- **warranty_requests**: `id` uuid (PK); `order_id` uuid (FK); `unit_id` uuid (FK); `status` text; `fault` text; `note` text (có thể trống); `requested_at` timestamptz; `updated_at` timestamptz
- **frame_serials**: `id` int (PK); `unit_id` uuid (FK); `brand` text; `serial` text; `reason` text (có thể trống); `actor_id` uuid (FK); `store_id` int (FK); `recorded_at` timestamptz; `holds` boolean
- **handover_events**: `id` int (PK); `bike_unit_id` uuid (FK); `unit_id` uuid (FK); `actor_id` uuid (FK); `store_id` int (FK); `recorded_at` timestamptz; `facts` jsonb
- **reviews**: `line_id` uuid (FK); `author_id` uuid (FK); `id` uuid (PK); `hidden` boolean; `sample_shown` boolean (có thể trống); `display_name` text (có thể trống); `deleted_at` timestamptz (có thể trống); `rating` int; `body` text; `created_at` timestamptz
- **review_changes**: `id` bigint (PK); `review_id` uuid (FK); `actor_id` uuid (FK); `hidden` boolean; `reason` text; `recorded_at` timestamptz

</details>
<!-- /er -->

- Mỗi chiếc hàng có nhiều nhất một yêu cầu trả đang sống (`backend/tori/models.py:1173`) và một yêu cầu bảo hành đang mở (`backend/tori/models.py:1821`).
- Tiền trừ xe cũ chỉ có khi đã báo giá, và mỗi đơn dùng nhiều nhất một khoản (`backend/tori/models.py:1242`, `backend/tori/models.py:1254`). Giá đang chờ quản trị viên duyệt nằm ở cột riêng, luôn kèm người đề nghị (`backend/tori/models.py:1249`).
- Đánh giá mẫu luôn ở trạng thái ẩn đối với bản cũ, và có cột riêng để hiện kèm nhãn. Nhờ vậy bản không biết nhãn cũng không hiện nhầm (`backend/tori/models.py:1725`, `backend/tori/models.py:1732`).
- Ảnh trả hàng và ảnh xe cũ lưu ngay trong bảng `return_photos` (`backend/tori/models.py:1233`).
- Nhật ký giao xe không sửa, không xóa được (`backend/migrations/versions/f_handover.py:60`). Số khung giữ lịch sử, chỉ cột `holds` đổi (`backend/migrations/versions/f_frame_serials.py:61`).

## 2.8 Xưởng

<!-- er:xuong -->
| Bảng | Nội dung | Số cột | Nơi khai báo |
| --- | --- | --- | --- |
| `services` | Dịch vụ của xưởng | 8 | `backend/tori/models.py:1332` |
| `workshop_days` | Giờ mở cửa của xưởng theo ngày | 4 | `backend/tori/models.py:1345` |
| `bookings` | Lịch hẹn xưởng | 20 | `backend/tori/models.py:1368` |
| `booking_units` | Chiếc hàng cần lắp trong lịch hẹn | 3 | `backend/tori/models.py:1480` |
| `assessments` | Lịch miễn phí: kiểm tra, chạy thử, bảo dưỡng năm đầu | 6 | `backend/tori/models.py:1404` |
| `repair_quotes` | Các phiên bản báo giá sửa chữa | 10 | `backend/tori/models.py:1420` |
| `repair_lines` | Dòng công việc trong báo giá | 4 | `backend/tori/models.py:1439` |
| `repair_stock_movements` | Sổ kho do sửa chữa gây ra | 10 | `backend/tori/models.py:1454` |
| `fit_notices` | Thông báo thu hồi xác nhận lắp vừa | 7 | `backend/tori/models.py:1492` |

```mermaid
erDiagram
    direction TB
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

<details><summary>Các cột</summary>

- **services**: `code` text (PK); `name_en` text; `name_vi` text; `minutes` int; `price_vnd` bigint; `assessment` boolean; `active` boolean; `revision` int
- **workshop_days**: `store_id` int (PK, FK); `day` date (PK); `intervals` jsonb; `revision` int
- **bookings**: `id` uuid (PK); `order_id` uuid (FK, có thể trống); `cart_service_id` uuid (có thể trống); `service_code` text (FK); `service_revision` int; `name` text; `store_id` int (FK); `day` date (FK); `starts_at` timestamptz; `ends_at` timestamptz; `state` text; `revision` int; `gross_minor` bigint; `discount_minor` bigint; `net_minor` bigint; `fit_pin` text (có thể trống); `policy` jsonb; `checked_in_at` timestamptz (có thể trống); `completed_at` timestamptz (có thể trống); `reason` text (có thể trống)
- **booking_units**: `booking_id` uuid (PK, FK); `unit_id` uuid (PK, FK); `fitted` boolean
- **assessments**: `booking_id` uuid (PK, FK); `principal` uuid; `request_key` text; `request_data` jsonb; `response_data` jsonb; `events` jsonb
- **repair_quotes**: `assessment_id` uuid (PK, FK); `version` int (PK); `author_id` uuid (FK); `issued_at` timestamptz; `reason` text; `starts_at` timestamptz (có thể trống); `decision` text (có thể trống); `decided_at` timestamptz (có thể trống); `decided_by` uuid (có thể trống); `work_booking_id` uuid (FK, UK, có thể trống)
- **repair_lines**: `assessment_id` uuid (PK, FK); `version` int (PK, FK); `ordinal` int (PK); `scope` jsonb
- **repair_stock_movements**: `assessment_id` uuid (PK, FK); `version` int (PK, FK); `operation` text (PK); `store_id` int (PK, FK); `variant_id` int (PK, FK); `lot` text (PK, FK); `physical_delta` int; `held_delta` int; `actor_id` uuid; `recorded_at` timestamptz
- **fit_notices**: `booking_id` uuid (PK, FK); `evidence_id` int (FK); `withdrawn_at` timestamptz; `withdrawn_by` uuid (có thể trống); `reason` text; `resolution` jsonb (có thể trống); `staff_attestation` jsonb (có thể trống)

</details>
<!-- /er -->

- Cột `bookings.state` là chữ tự do, không có `CHECK` liệt kê trạng thái như `orders.state` (`backend/tori/models.py:1368`, `backend/tori/models.py:1392`). Các trạng thái chiếm chỗ do Python liệt kê (`backend/tori/workshop.py:164`).
- Không có ràng buộc nào ở cơ sở dữ liệu cấm hai lịch chồng giờ. Việc đó do hàm `fits` kiểm tra sau khi khóa dòng ngày của xưởng (`backend/tori/workshop.py:176`, `backend/tori/workshop.py:133`).
- `fit_pin` là chữ, chứa mã của `hardware_fit_evidence` nhưng không phải khóa ngoại. Nơi dùng phải đổi kiểu để so (`backend/tori/orders.py:276`).

## 2.9 Hỗ trợ và trợ lý

<!-- er:ho-tro -->
| Bảng | Nội dung | Số cột | Nơi khai báo |
| --- | --- | --- | --- |
| `support_threads` | Cuộc trò chuyện với nhân viên | 7 | `backend/tori/models.py:1529` |
| `support_messages` | Tin nhắn | 7 | `backend/tori/models.py:1548` |
| `support_hours` | Giờ hỗ trợ (một dòng) | 3 | `backend/tori/models.py:1708` |
| `assistant_settings` | Công tắc và trần chi của trợ lý (một dòng) | 4 | `backend/tori/models.py:1565` |
| `assistant_daily_spend` | Chi phí trợ lý theo ngày | 2 | `backend/tori/models.py:1585` |
| `assistant_daily_turns` | Số lượt hỏi theo người và ngày | 4 | `backend/tori/models.py:1602` |
| `assistant_turns` | Kết quả từng lượt hỏi, không có nội dung | 11 | `backend/tori/models.py:1614` |
| `assistant_exchanges` | Các lượt gần nhất của một phiên, để hỏi tiếp | 6 | `backend/tori/models.py:1641` |
| `assistant_address_keys` | Khóa của ngày để băm địa chỉ mạng | 2 | `backend/tori/models.py:1593` |
| `knowledge_answers` | Câu trả lời nhân viên viết sẵn, hai ngôn ngữ | 7 | `backend/tori/models.py:1661` |
| `knowledge_texts` | Các đoạn chữ để tìm câu trả lời gần đúng | 4 | `backend/tori/models.py:1687` |

```mermaid
erDiagram
    direction LR
    users |o--o{ support_threads : "claimant_id / customer_id"
    orders |o--o{ support_threads : "order_id"
    support_threads ||--o{ support_messages : "thread_id"
    guest_sessions |o--o{ assistant_exchanges : "guest_id"
    sessions |o--o{ assistant_exchanges : "session_hash"
```

Không vẽ vì không nối với bảng nào: `support_hours`, `assistant_settings`, `assistant_daily_spend`, `assistant_daily_turns`, `assistant_turns`, `assistant_address_keys`, `knowledge_answers`, `knowledge_texts`.

<details><summary>Các cột</summary>

- **support_threads**: `id` uuid (PK); `customer_id` uuid (FK, có thể trống); `order_id` uuid (FK, có thể trống); `first_id` uuid; `claimant_id` uuid (FK, có thể trống); `closed` boolean; `created_at` timestamptz
- **support_messages**: `thread_id` uuid (PK, FK); `seq` int (PK); `sender_id` uuid; `staff` boolean; `client_id` uuid; `body` text; `sent_at` timestamptz
- **support_hours**: `id` int (PK); `revision` int; `schedule` jsonb
- **assistant_settings**: `id` int (PK); `enabled` boolean; `daily_nanodollars` bigint (có thể trống); `monthly_nanodollars` bigint (có thể trống)
- **assistant_daily_spend**: `day` date (PK); `nanodollars` bigint
- **assistant_daily_turns**: `day` date (PK); `principal` uuid (PK); `turns` int; `nanodollars` bigint
- **assistant_turns**: `id` uuid (PK); `at` timestamptz; `mode` text; `reason` text (có thể trống); `tools` jsonb; `stops` jsonb; `milliseconds` int; `nanodollars` bigint; `helpful` boolean (có thể trống); `corrections` jsonb; `owner_proof` bytea (có thể trống)
- **assistant_exchanges**: `id` bigint (PK); `session_hash` bytea (FK, có thể trống); `guest_id` uuid (FK, có thể trống); `question` text; `answer` text; `product_ids` jsonb
- **assistant_address_keys**: `day` date (PK); `key` bytea
- **knowledge_answers**: `key` text (PK); `title_vi` text; `body_vi` text; `title_en` text; `body_en` text; `published` boolean; `revision` int
- **knowledge_texts**: `id` bigint (PK); `source` text; `text` text; `question` boolean

</details>
<!-- /er -->

- Cuộc trò chuyện thuộc về một tài khoản hoặc một đơn của khách vãng lai, không cả hai (`backend/tori/models.py:1532`).
- Số thứ tự tin nhắn là một phần khóa chính. Mã do trình duyệt sinh chống gửi trùng (`backend/tori/models.py:1550`).
- `assistant_turns` không giữ nội dung và không giữ tên người hỏi (`backend/tori/models.py:1615`). Câu hỏi đã lọc và câu trả lời nằm ở `assistant_exchanges`, xóa theo phiên (`backend/tori/models.py:1651`).
- Số lượt theo địa chỉ mạng được đếm bằng mã băm, khóa băm đổi mỗi ngày và bị xóa khi hết ngày (`backend/tori/assistant_budget.py:77`, `backend/tori/assistant_budget.py:70`).

## 2.10 Migration

Có 62 tệp trong `backend/migrations/versions/`, nối thành một chuỗi, đầu chuỗi là `f_role_reasons`. Các tệp đầu đánh số `0001` đến `0024`, các tệp sau mang tên tính năng. CI chạy đủ vòng: nâng lên, so với model, lùi về rỗng, nâng lại (`.github/workflows/ci.yml:85`, `.github/workflows/ci.yml:87`).
