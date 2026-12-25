# 5. Kiểm thử và phát hành

Số liệu trong mục 5.2 do chính các lệnh ghi bên dưới in ra, chạy ngày 25/12/2026 trên commit `a801ac4`, máy Linux 4 nhân, 15 GB RAM. Chạy lại ở máy khác thì thời gian sẽ khác.

## 5.1 Các lớp kiểm thử

| Lớp | Kiểm gì | Dẫn chứng |
| --- | --- | --- |
| Kiểm tĩnh | `ruff`, `mypy` chế độ nghiêm, `tsc` | `.github/workflows/ci.yml:76`, `.github/workflows/ci.yml:78`, `backend/pyproject.toml:46`, `frontend/package.json:11` |
| Migration | Nâng lên, so với model, lùi về rỗng, nâng lại | `.github/workflows/ci.yml:80`, `.github/workflows/ci.yml:81` |
| Backend với PostgreSQL thật | Quy tắc nghiệp vụ, tranh chấp đồng thời, quyền. Mỗi tiến trình có một bản sao cơ sở dữ liệu | `backend/tests/conftest.py:1` |
| Kiểm theo tính chất | Hypothesis cho tiền, email, giới hạn; fast-check cho định dạng giá | `backend/tests/test_properties_money.py:23`, `frontend/src/format-price.test.ts:1` |
| Cả lớp cùng mở trang | Mở 100 luồng tồn kho cùng lúc với đặt hàng, qua socket thật | `backend/tests/test_class_load.py:210` |
| Hợp đồng với Android | Lược đồ API mà ứng dụng đọc phải trùng bản đã lưu | `backend/tests/test_mobile_contract.py:1` |
| Trình duyệt | Playwright, mỗi ca chạy ở khổ máy tính và điện thoại, có quét axe về khả năng tiếp cận | `frontend/playwright.config.ts:30`, `frontend/playwright.config.ts:31`, `frontend/e2e/accessibility.spec.ts:32` |
| So ảnh chụp | Bốn trang tĩnh, chỉ so trên CI vì phụ thuộc phông chữ | `frontend/e2e/visual.spec.ts:5` |
| Fuzz API | Schemathesis với ba vai trò, tìm lỗi 500, sai lược đồ, vượt quyền | `.github/workflows/ci.yml:267`, `.github/workflows/ci.yml:278`, `.github/workflows/ci.yml:288` |
| Trợ lý | 120 câu hỏi (100 công khai, 20 ẩn), chạy được với mô hình giả | `README.md:255` |
| Android | Kiểm thử đơn vị, so ảnh màn hình, lint, dựng APK | `.github/workflows/android.yml:52?` |

Stripe, Mailtrap, Google và Facebook không bao giờ được gọi thật trong kiểm thử. Trình duyệt dùng bản thay thế Stripe chạy tại chỗ (`frontend/e2e/local-api.py:57`), thư dùng bộ gửi giả (`backend/tori/account_mail.py:471`).

## 5.2 Kết quả chạy thật

| Bộ | Lệnh | Kết quả | Thời gian |
| --- | --- | --- | --- |
| Kiểm tĩnh backend | `ruff check`, `ruff format --check`, `mypy tori tests migrations` | Không lỗi, 195 tệp | không đo riêng |
| Migration | `alembic upgrade head`, `check`, `downgrade base`, `upgrade head` | Đạt cả bốn bước | không đo riêng |
| Backend | `pytest -n 4 --dist worksteal --cov=tori` với PostgreSQL 18.7 | 1160 đạt, 0 trượt, 0 bỏ qua, trong 58 mô-đun | 6 phút 02 giây |
| Build web | `pnpm build` (Node 24) | Đạt | dưới 2 phút |
| Kiểm thử đơn vị web | `pnpm test` | 35 đạt, 8 tệp | 1,6 giây |
| Trình duyệt, phần thường | `TORI_E2E_GROUP=rest playwright test` | 667 đạt, 11 bỏ qua, 0 trượt, tổng 678 | 8,5 phút |
| Trình duyệt, phần 3D | `TORI_E2E_GROUP=3d playwright test` | 160 đạt, 5 bỏ qua, 1 trượt, tổng 166 | 4,9 phút, cộng 1,6 phút chạy lại |
| Fuzz, vai trò khách | như công việc `api-fuzz` trong CI | 15 966 ca, 0 lỗi mới | 4 phút (hết giờ quy định) |
| Fuzz, vai trò nhân viên | như trên | 15 476 ca, 0 lỗi mới | 4 phút |
| Fuzz, vai trò quản trị | như trên | 15 182 ca, 0 lỗi mới | 4 phút |

Độ phủ backend: 94,7% số dòng (11 821 trên 12 478) và 84,0% số nhánh (2 889 trên 3 438). Công cụ in gộp thành 92%. Thấp nhất là lệnh nạp dữ liệu mẫu `demo.py` 31% và lệnh tải ảnh `fetch_catalogue_photos.py` 41%.

Cách đọc các số này:

- Môi trường không có đúng bản Chromium mà Playwright 1.66 yêu cầu, nên dùng bản 1243 có sẵn. Lần đầu, 34 ca trong `bench.spec.ts` trượt vì tìm sai đường dẫn trình duyệt. Sau khi chỉ đúng đường dẫn thì 32 ca đạt, 2 ca bỏ qua. Bảng ghi kết quả sau khi chạy lại.
- Ca trượt còn lại là `frontend/e2e/shop.spec.ts:36` ở khổ máy tính: ảnh "Trek FX 2" chưa tải sau 5 giây. Nó trượt cả 5 lần thử ở đây, còn khổ điện thoại đạt. CI trên cùng commit thì đạt (lượt chạy 51689401919). Nguyên nhân: không rõ, có thể do khác bản trình duyệt.
- Trong 11 ca bỏ qua có 8 ca so ảnh, vốn chỉ chạy trên CI.
- Fuzz bị giới hạn 240 giây mỗi vai trò, và nhiều tuyến chỉ nhận mã không tồn tại, nên "0 lỗi mới" không có nghĩa là đã thử hết.
- Chưa chạy: kiểm thử Android, vì môi trường không tải được Android SDK. Mã có 38 hàm `@Test`. Bộ 120 câu hỏi với mô hình thật cũng chưa chạy vì tốn tiền; chế độ giả nằm trong bộ backend (`backend/tests/test_assistant_eval.py:59`).

## 5.3 CI

- CI chạy khi PR không còn ở dạng nháp (`.github/workflows/ci.yml:43`). Commit mới hủy lượt cũ (`.github/workflows/ci.yml:36`).
- Kiểm thử trình duyệt chia thành 6 phần chạy song song: 4 phần thường và 2 phần 3D (`.github/workflows/ci.yml:145`, `.github/workflows/ci.yml:149`).
- `main` chỉ đòi một kết quả là `ci-ok`, kết quả này đỏ nếu backend, frontend hoặc e2e không đạt (`.github/workflows/ci.yml:253`, `.github/workflows/ci.yml:254`).
- Fuzz không nằm trong `ci-ok`, nên lỗi mới hiện ra mà không chặn gộp (`.github/workflows/ci.yml:263`).
- Độ phủ dòng thay đổi hiện chỉ báo cáo. Mức bắt buộc 80% dự kiến từ 03/01/2027 (`.github/workflows/ci.yml:88`).
- Android chỉ chạy khi PR đụng tới `mobile/` (`.github/workflows/android.yml:8`).

## 5.4 Quy trình làm việc

```mermaid
flowchart LR
    issue["Issue có người làm,<br/>người duyệt, hạn"] --> branch["Nhánh riêng từ main"]
    branch --> draft["PR nháp,<br/>không chạy CI"]
    draft --> ready["Ready for review"]
    ready --> ci{"ci-ok"}
    ci -->|đỏ| fix["Sửa, gom lại<br/>rồi đẩy một lần"]
    fix --> ci
    ci -->|xanh| review["Trưởng nhóm duyệt"]
    review -->|cần sửa| fix
    review -->|duyệt| merge["Gộp vào main"]
    merge --> deploy["Workflow Deploy:<br/>CI lại, rồi triển khai"]
    deploy --> live["Live check"]
```

- Mỗi việc là một issue, không đẩy thẳng lên `main` (`CONTRIBUTING.md:3`, `CONTRIBUTING.md:4`).
- PR của thành viên cần CI xanh và trưởng nhóm duyệt; PR của trưởng nhóm chỉ cần CI xanh (`CONTRIBUTING.md:8`).
- PR có đổi cơ sở dữ liệu gộp lần lượt từng cái (`CONTRIBUTING.md:9`).
- Khóa tính năng ngày 04/01, sau đó chỉ sửa lỗi và tài liệu (`CONTRIBUTING.md:14`).
- Mẫu PR bắt trả lời phần này làm gì, dữ liệu đi đâu, lỗi thì sao (`.github/pull_request_template.md:8`).

GitHub có thật sự ép các quy tắc này bằng ruleset hay không: không rõ, cấu hình đó không nằm trong kho. Các bước triển khai, quay lại và sao lưu ở [phần 1](01-kien-truc-va-trien-khai.md).
