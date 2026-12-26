# 9. Đang chờ quyết định

> **Phần này không có trên `main`.** Mọi thứ dưới đây chỉ có trên nhánh `dinh144/ideas-1231` (commit `175f72c5`), và nhánh đó có thể không bao giờ được gộp. Đừng nói là "hệ thống có" cho tới khi nhóm quyết định.
>
> - **Không gộp nhánh đó:** xóa đúng một tệp này. Các phần khác không liên kết tới nó và không cần sửa.
> - **Có gộp:** giữ tệp này, bỏ khung cảnh báo, rồi làm theo mục [9.7](#97-nếu-gộp-thì-phải-sửa-gì-ở-các-phần-khác).
>
> Số dòng ở phần này là của commit `175f72c5`, xem bằng `git show 175f72c5:<tệp>`. Các phần khác dùng số dòng của `main`.

Ngày 26/12/2026 có thêm nhánh `claude/ideas-0102`: nhánh trên đã gộp `main`, kèm vài bản sửa. Hai khác biệt so với mô tả dưới đây: trang gợi ý giá có thêm nút lấy lại giá cũ, và đơn mẫu chỉ được tính vào "Phổ biến nhất" khi đặt `TORI_DEMO_SHOP=1`. Nếu nhóm gộp nhánh đó thì phải đối chiếu lại phần này một lần nữa.

## 9.1 Có gì

| Tính năng | Làm gì | Bật thế nào | Dẫn chứng |
| --- | --- | --- | --- |
| Bán tại quầy | Nhân viên bán trực tiếp, có ca thu ngân và biên lai | Luôn bật | `backend/tori/counter.py:568` |
| Chuyển khoản VietQR | Khách quét mã QR, SePay (chế độ thử) báo tiền đã tới | Tắt, cho tới khi điền đủ 5 biến cấu hình | `backend/tori/bank_transfer.py:37` |
| Ưu đãi điểm cá nhân | Tặng thêm điểm cho khách tới hạn bảo dưỡng hoặc lâu chưa mua | Quản trị viên tạo ưu đãi, khách tự bật | `backend/tori/point_offers.py:1` |
| Gợi ý giảm giá | Đề nghị giảm giá hàng bán chậm, quản trị viên bấm nhận hoặc bỏ qua | Quản trị viên lưu giới hạn | `backend/tori/price_suggestions.py:1` |
| Dự báo bán hàng | Ước tính số bán 4 tuần tới theo nhóm hàng | Luôn bật, chỉ quản trị viên xem | `backend/tori/demand_forecast.py:1` |
| Gợi ý mua thêm, mục "cho bạn" ở trang chủ | Tối đa 3 món hợp với giỏ hoặc với xe của khách | Giỏ hàng: luôn bật. Trang chủ: khách tự bật | `backend/tori/suggestions.py:1` |
| Sắp xếp "Phổ biến nhất" | Xếp theo lượt xem và đơn đã trả trong 30 ngày | Luôn bật | `backend/tori/popularity.py:1` |
| Khoảng ngày giao | Ước tính ngày giao từ các lần giao trước | Luôn bật | `backend/tori/delivery_estimate.py:1` |
| Lần bảo dưỡng tới | Ngày nên bảo dưỡng, tính từ ngày nhận xe hoặc lần vào xưởng gần nhất | Luôn bật | `backend/tori/maintenance.py:1` |

Không tính năng nào ở bảng trên gọi mô hình AI. Tất cả là phép tính trên dữ liệu của cửa hàng.

## 9.2 Bán tại quầy

Nhân viên mở ca với số tiền trong két, quét hoặc tìm hàng, thu tiền mặt, in biên lai. Đơn tại quầy là một đơn thường, được trả và nhận trong một bước, nên doanh thu, trả hàng và bảo hành dùng lại mã cũ (`backend/tori/counter.py:3`).

- Chưa mở ca thì không bán được (`backend/tori/counter.py:595`). Giá đổi so với màn hình thì hỏi lại, không thu khác đi (`backend/tori/counter.py:601`).
- Đóng ca: nhập số đếm được, hệ thống so với số dự kiến gồm tiền đầu ca, bán tại quầy, đơn web trả tại cửa hàng và khi giao, trừ tiền hoàn (`backend/tori/counter.py:159`). Nhân viên không thấy số dự kiến trước khi đếm (`backend/tori/counter.py:107`).
- Khách mua tại quầy muốn trả hàng hay bảo hành thì nhân viên ghi yêu cầu thay (`backend/tori/aftercare.py:698`, `backend/tori/warranty.py:351`).
- Mất mạng thì không bán được; trang giữ giỏ và không ghi nhận tiền (`README.md:531`).

## 9.3 Chuyển khoản VietQR

Chỉ nhận tài khoản ảo của chế độ thử SePay (`backend/tori/bank_transfer.py:22`). Đơn chờ tiền ở `pending` tối đa 30 phút, hết hạn thì tiến trình API tự đóng (`backend/tori/orders.py:1138`).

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

- Chữ ký HMAC-SHA256 và giờ gửi được kiểm trước khi đọc nội dung (`backend/tori/sepay.py:176`). Quy tắc ghi và so khớp nằm ở `backend/tori/sepay.py:88`, cách đọc mã đơn ở `backend/tori/bank_transfer.py:61`.
- Có thêm khóa API thì mỗi 30 giây API tự đọc lại giao dịch của một ngày qua, phòng khi mất webhook (`backend/tori/sepay.py:248`).
- Khoản hoàn của tiền chuyển khoản vào thẳng `needs_review`, vì không có gì tự gửi tiền về ngân hàng (`backend/tori/aftercare.py:223`). Quản trị viên trả bằng tay ở trang "Khoản hoàn tiền bị giữ" (`backend/tori/held_refunds.py:87`).

## 9.4 Bảng dữ liệu thêm vào

Bảy bảng mới và ba cột mới: `users.personal_home`, `variants.barcode`, `reward_accounts.offers`. Sáu migration mới, đầu chuỗi là `f_bank_transfer`.

| Bảng | Nội dung | Số cột | Nơi khai báo |
| --- | --- | --- | --- |
| `product_views` | Số lượt xem trang sản phẩm theo ngày, có dấu dữ liệu mẫu | 4 | `backend/tori/models.py:256` |
| `point_offers` | Ưu đãi điểm cá nhân, có ngân sách điểm | 12 | `backend/tori/models.py:589` |
| `point_claims` | Điểm của một ưu đãi đã dành cho một đơn | 4 | `backend/tori/models.py:620` |
| `price_limits` | Giới hạn cho gợi ý giảm giá (một dòng) | 5 | `backend/tori/models.py:1146` |
| `price_decisions` | Gợi ý giảm giá đã nhận hoặc bỏ qua | 5 | `backend/tori/models.py:1165` |
| `bank_transfers` | Tiền chuyển khoản SePay đã báo, không xóa | 8 | `backend/tori/models.py:1242` |
| `till_shifts` | Ca thu ngân tại quầy, có số đếm và chênh lệch | 11 | `backend/tori/models.py:713` |

```mermaid
erDiagram
    product_views {
        date day PK
        int product_id PK,FK
        boolean demo PK
        int views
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
    products ||--o{ product_views : "product_id"
    services |o--o{ point_offers : "service_code"
    point_offers ||--o{ point_claims : "offer_id"
    orders ||--o| point_claims : "order_id"
    reward_accounts ||--o{ point_claims : "user_id"
    products ||--o{ price_decisions : "product_id"
    orders |o--o{ bank_transfers : "order_id"
    users |o--o{ till_shifts : "closed_by"
    users ||--o{ till_shifts : "opened_by"
    pickup_slots ||--o| till_shifts : "slot_id"
    stores ||--o{ till_shifts : "store_id"
```

- Lượt xem trang chỉ đếm theo ngày và sản phẩm, không ghi ai xem; lượt xem của dữ liệu mẫu có dấu `demo` riêng (`backend/tori/models.py:256`).
- Ưu đãi điểm không vượt được ngân sách, do cơ sở dữ liệu ép (`backend/tori/models.py:602`). Mỗi khách nhận một ưu đãi nhiều nhất một lần, mỗi đơn nhiều nhất một ưu đãi (`backend/tori/models.py:620`).
- Tiền chuyển khoản đã báo thì không xóa; nội dung chuyển khoản chỉ giữ khi chưa rõ của đơn nào (`backend/tori/models.py:1242`).
- Mỗi cửa hàng có nhiều nhất một ca thu ngân đang mở (`backend/tori/models.py:724`). Đóng ca thì phải có đủ người đóng, giờ đóng, số dự kiến và số đếm (`backend/tori/models.py:720`).

## 9.5 Tuyến thêm vào

30 tuyến: 21 tuyến dưới `/api/admin/` (nhân viên dùng được 11) và 9 tuyến khác.

| Tuyến | Vãng lai | Khách | Nhân viên | Quản trị | Khai báo | Chỗ kiểm quyền | Điều kiện thêm |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `GET /api/delivery-estimate` | có | có | có | có | `backend/tori/fulfilment.py:943` | không có |  |
| `POST /api/products/{slug}/view` | có | có | có | có | `backend/tori/popularity.py:71` | không có | Đếm lượt xem, không cookie, một lần mỗi địa chỉ mạng, sản phẩm và ngày |
| `GET /api/cart/addons` | giỏ của mình | giỏ của mình | – | – | `backend/tori/suggestions.py:409` | `backend/tori/suggestions.py:416` |  |
| `GET /api/me/bikes/next-service` | – | có | – | – | `backend/tori/maintenance.py:174` | `backend/tori/maintenance.py:180` |  |
| `GET /api/me/home` | có | có | có | có | `backend/tori/suggestions.py:464` | `backend/tori/suggestions.py:472` | Người không phải khách, hoặc khách chưa bật gợi ý, nhận kết quả rỗng |
| `PUT /api/me/home` | – | có | có | có | `backend/tori/suggestions.py:517` | `backend/tori/suggestions.py:520` |  |
| `GET /api/me/offers` | – | có | có | có | `backend/tori/point_offers.py:350` | `backend/tori/auth.py:357` | Ưu đãi chỉ dành cho khách |
| `PUT /api/me/offers` | – | có | có | có | `backend/tori/point_offers.py:357` | `backend/tori/auth.py:357` |  |
| `POST /api/webhooks/sepay` | – | – | – | – | `backend/tori/sepay.py:198` | `backend/tori/sepay.py:205` | Chỉ SePay: kiểm chữ ký và giờ gửi, không dùng cookie |
| `GET /api/admin/bank-transfers` | – | – | – | có | `backend/tori/sepay.py:302` | `backend/tori/admin.py:48` |  |
| `POST /api/admin/bank-transfers/{transfer_id}/close` | – | – | – | có | `backend/tori/sepay.py:319` | `backend/tori/sepay.py:326` |  |
| `POST /api/admin/orders/{order_id}/returns` | – | – | cửa hàng mình | có | `backend/tori/aftercare.py:697` | `backend/tori/aftercare.py:708` | Chỉ đơn bán tại quầy |
| `POST /api/admin/orders/{order_id}/warranty-requests` | – | – | cửa hàng mình | có | `backend/tori/warranty.py:351` | `backend/tori/warranty.py:364` | Chỉ đơn bán tại quầy |
| `GET /api/admin/till/{store_id}` | – | – | cửa hàng mình | có | `backend/tori/counter.py:209` | `backend/tori/counter.py:215` | Nhân viên không thấy số dự kiến khi ca còn mở |
| `POST /api/admin/till/{store_id}` | – | – | cửa hàng mình | có | `backend/tori/counter.py:220` | `backend/tori/counter.py:230` |  |
| `POST /api/admin/till/{store_id}/{shift_id}/close` | – | – | cửa hàng mình | có | `backend/tori/counter.py:260` | `backend/tori/counter.py:271` |  |
| `GET /api/admin/counter/{store_id}/items` | – | – | cửa hàng mình | có | `backend/tori/counter.py:302` | `backend/tori/counter.py:312` |  |
| `GET /api/admin/counter/{store_id}/quote` | – | – | cửa hàng mình | có | `backend/tori/counter.py:527` | `backend/tori/counter.py:537` |  |
| `POST /api/admin/counter/{store_id}/sales` | – | – | cửa hàng mình | có | `backend/tori/counter.py:568` | `backend/tori/counter.py:584` | Cần ca đang mở |
| `GET /api/admin/counter/{store_id}/sales/{key}` | – | – | cửa hàng mình | có | `backend/tori/counter.py:695` | `backend/tori/counter.py:707` | Chỉ lần bán của chính nhân viên đó |
| `GET /api/admin/orders/{order_id}/receipt` | – | – | cửa hàng mình | có | `backend/tori/counter.py:734` | `backend/tori/counter.py:741` |  |
| `PUT /api/admin/barcodes` | – | – | – | có | `backend/tori/counter.py:363` | `backend/tori/counter.py:366` |  |
| `GET /api/admin/demand-forecast` | – | – | – | có | `backend/tori/demand_forecast.py:137` | `backend/tori/demand_forecast.py:143` |  |
| `GET /api/admin/point-offers` | – | – | – | có | `backend/tori/point_offers.py:148` | `backend/tori/admin.py:48` |  |
| `POST /api/admin/point-offers` | – | – | – | có | `backend/tori/point_offers.py:157` | `backend/tori/admin.py:48` |  |
| `PUT /api/admin/point-offers/{offer_id}` | – | – | – | có | `backend/tori/point_offers.py:166` | `backend/tori/admin.py:48` |  |
| `PUT /api/admin/price-limits` | – | – | – | có | `backend/tori/price_suggestions.py:415` | `backend/tori/price_suggestions.py:425` |  |
| `GET /api/admin/price-suggestions` | – | – | – | có | `backend/tori/price_suggestions.py:405` | `backend/tori/price_suggestions.py:411` |  |
| `POST /api/admin/price-suggestions/{slug}` | – | – | – | có | `backend/tori/price_suggestions.py:447` | `backend/tori/price_suggestions.py:458` |  |
| `GET /api/admin/suggestions` | – | – | cửa hàng mình | có | `backend/tori/suggestions.py:529` | `backend/tori/suggestions.py:534` | Chỉ là số đơn dùng để học gợi ý |

## 9.6 Giới hạn

- Phần tiền mặt của đơn đặt cọc luôn được tính vào két, kể cả khi nhân viên ghi mã tham chiếu (`backend/tori/counter.py:130`).
- Ca thu ngân cộng tiền bằng cách đọc lịch sử, chưa có chỉ mục theo giờ (`backend/tori/counter.py:139`).
- Đọc lại tối đa 1.000 giao dịch chuyển khoản mỗi ngày (`backend/tori/sepay.py:255`).
- Lượt xem và gợi ý mua thêm đếm trong từng tiến trình API (`backend/tori/popularity.py:49`, `backend/tori/suggestions.py:53`).
- Dự báo và gợi ý mua thêm mới chỉ thử trên đơn mẫu, nên không nói được gì về khách thật (`README.md:310`, `README.md:518`).
- Sau khi có ưu đãi điểm, hoặc khi còn tiền chuyển khoản chưa xong, `rollback.sh` từ chối quay về bản trước (`deploy.sh:115`, `deploy.sh:117`).
- Chưa thử với máy quét mã, máy in biên lai và SePay thật: cần bổ sung.

## 9.7 Nếu gộp thì phải sửa gì ở các phần khác

1. Phần 1: số router con từ 43 thành 51, số tuyến từ 225 thành 255; thêm SePay vào sơ đồ 1.2.
2. Phần 2: từ 96 thành 103 bảng, từ 62 thành 68 migration. Thêm bảy bảng ở 9.4 vào `er.py`, rồi chạy `er.py --write`.
3. Phần 3: đơn chuyển khoản cũng đi từ `pending` tới `kept` hoặc `closed`.
4. Phần 4: chép các dòng ở 9.5; tuyến quản trị từ 99 thành 120, nhân viên từ 45 thành 56.
5. Phần 5: thay bằng kết quả CI của bản đã gộp.
6. Phần 7, câu 2 và câu 7: thêm chuyển khoản.
7. Đối chiếu lại số dòng ở mọi phần, vì mã đã dời chỗ.
