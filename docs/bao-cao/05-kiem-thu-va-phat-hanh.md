# 5. Kiểm thử và phát hành

Số liệu ở mục 5.2 lấy từ hai nơi: lượt CI trên GitHub và lần chạy lại ở một máy riêng. Mỗi dòng ghi rõ nguồn. Chạy lại ở máy khác thì thời gian sẽ khác.

## 5.1 Các lớp kiểm thử

| Lớp | Kiểm gì | Dẫn chứng |
| --- | --- | --- |
| Kiểm tĩnh | `ruff`, `mypy` chế độ nghiêm, `tsc` | `.github/workflows/ci.yml:82`, `.github/workflows/ci.yml:84`, `backend/pyproject.toml:46`, `frontend/package.json:11` |
| Migration | Nâng lên, so với model, lùi về rỗng, nâng lại | `.github/workflows/ci.yml:86`, `.github/workflows/ci.yml:87` |
| Backend với PostgreSQL thật | Quy tắc nghiệp vụ, tranh chấp đồng thời, quyền. Mỗi tiến trình có một bản sao cơ sở dữ liệu | `backend/tests/conftest.py:1` |
| Kiểm theo tính chất | Hypothesis cho tiền, email, giới hạn; fast-check cho định dạng giá | `backend/tests/test_properties_money.py:23`, `frontend/src/format-price.test.ts:1` |
| Cả lớp cùng mở trang | Mở 100 luồng tồn kho cùng lúc với đặt hàng, qua socket thật | `backend/tests/test_class_load.py:210` |
| Hợp đồng với Android | Lược đồ API mà ứng dụng đọc phải trùng bản đã lưu | `backend/tests/test_mobile_contract.py:1` |
| Trình duyệt | Playwright, mỗi ca chạy ở khổ máy tính và điện thoại, có quét axe về khả năng tiếp cận | `frontend/playwright.config.ts:28`, `frontend/playwright.config.ts:29`, `frontend/e2e/accessibility.spec.ts:32` |
| So ảnh chụp | Bốn trang tĩnh, chỉ so trên CI vì phụ thuộc phông chữ | `frontend/e2e/visual.spec.ts:5` |
| Chỗ các phần tiền gặp nhau | Đặt cọc, chuyển khoản, xe cũ, ưu đãi điểm, hủy và trả hàng trong cùng một đơn; hai người bấm cùng lúc | `@@backend/tests/test_money_meets.py:1`, `@@backend/tests/test_ideas_money.py:1` |
| Fuzz API | Schemathesis với ba vai trò, tìm lỗi 500, sai lược đồ, vượt quyền | `.github/workflows/ci.yml:273`, `.github/workflows/ci.yml:284`, `.github/workflows/ci.yml:294` |
| Trợ lý | 120 câu hỏi (100 công khai, 20 ẩn), chạy được với mô hình giả | `README.md:227` |
| Android | Kiểm thử đơn vị, so ảnh màn hình, lint, dựng APK | `.github/workflows/android.yml:53` |

Stripe, SePay, Mailtrap, Google và Facebook không bao giờ được gọi thật trong kiểm thử. Trình duyệt dùng bản thay thế Stripe chạy tại chỗ (`frontend/e2e/local-api.py:56`), thư dùng bộ gửi giả (`backend/tori/account_mail.py:471`).

## 5.2 Kết quả chạy thật

**Lượt CI 51853934506**, ngày 26/12/2026 (giờ Việt Nam), nhánh `dinh144/ideas-1231`, commit `175f72c5`. Mã trong nhánh báo cáo này giống hệt commit đó, chỉ thêm thư mục `docs/bao-cao`.

| Bộ | Kết quả | Thời gian |
| --- | --- | --- |
| Kiểm tĩnh và migration (lên, so model, về rỗng, lên lại) | Đạt | nằm trong công việc backend |
| Backend, PostgreSQL 18.7 | 2 715 đạt, 9 bỏ qua, 0 trượt | 13 phút 25 giây |
| Kiểm thử đơn vị web | 52 đạt, 16 tệp | dưới 30 giây cả công việc |
| Trình duyệt, 6 phần chạy song song, có 3D | 1 469 đạt, 13 bỏ qua, 0 trượt, 0 chập chờn | phần lâu nhất 12 phút 32 giây |
| Fuzz, vai trò khách | 27 178 ca, 0 lỗi mới | 4 phút 39 giây |
| Fuzz, vai trò nhân viên | 26 294 ca, 0 lỗi mới | 4 phút 44 giây |
| Fuzz, vai trò quản trị | 33 243 ca, 0 lỗi mới | 4 phút 38 giây |

**Chạy lại ở máy riêng**, Linux 4 nhân, 15 GB RAM, cùng mã, ngày 26/12/2026:

| Bộ | Lệnh | Kết quả |
| --- | --- | --- |
| Kiểm tĩnh backend | `ruff check`, `ruff format --check`, `mypy tori tests migrations` | Không lỗi, 267 tệp |
| Migration | lên, `alembic check`, lùi một bước, lên lại, lùi về rỗng, lên lại | Đạt cả sáu bước |
| Backend, có đo độ phủ | `pytest -n 4 --dist worksteal --cov=tori` | 2 724 đạt, 0 trượt, 0 bỏ qua, 11 phút 42 giây (máy còn chạy việc khác) |
| Kiểm thử đơn vị web | `pnpm test` | 52 đạt, 16 tệp |

Độ phủ backend: 96,3% số dòng (17 572 trên 18 248) và 89,2% số nhánh (4 417 trên 4 950). Thấp nhất là `tori/demo_desk.py` 0% và `tori/demo.py` 28%.

Cách đọc các số này:

- Fuzz bị giới hạn 240 giây mỗi vai trò. Công cụ báo hơn 100 tuyến chỉ trả 401 hoặc 403 cho khách và nhân viên, và khoảng 40 tuyến gần như chỉ nhận dữ liệu bị từ chối. "0 lỗi mới" vì vậy không có nghĩa là đã thử hết.
- CI bỏ qua 9 ca backend về giải mã ảnh, vì máy CI không cài ImageMagick. Máy riêng có cài nên chạy đủ. Tức là CI không bảo vệ phần tải ảnh thật.
- Trong các ca trình duyệt bị bỏ qua có những ca chỉ dành cho một khổ màn hình. So ảnh chụp chỉ chạy trên CI.
- Android: lượt CI gần nhất của ứng dụng (commit `38798bb9`) đạt. Từ đó tới nay phần ứng dụng chỉ đổi bản sao lược đồ API dùng để kiểm thử. Mã có 183 hàm `@Test`. Môi trường này không có Android SDK nên không chạy lại được.
- Bộ 120 câu hỏi của trợ lý với mô hình thật không chạy vì tốn tiền; chế độ giả nằm trong bộ backend (`backend/tests/test_assistant_eval.py:59`).
- Chưa đo trên máy chủ thật, chưa gọi Stripe, SePay hay gửi thư thật.

## 5.3 CI

- CI chạy khi PR không còn ở dạng nháp (`.github/workflows/ci.yml:43`). Commit mới hủy lượt cũ (`.github/workflows/ci.yml:36`).
- Kiểm thử trình duyệt chia thành 6 phần chạy song song: 4 phần thường và 2 phần 3D (`.github/workflows/ci.yml:151`, `.github/workflows/ci.yml:155`).
- `main` chỉ đòi một kết quả là `ci-ok`, kết quả này đỏ nếu backend, frontend hoặc e2e không đạt (`.github/workflows/ci.yml:259`, `.github/workflows/ci.yml:260`).
- Fuzz không nằm trong `ci-ok`, nên lỗi mới hiện ra mà không chặn gộp (`.github/workflows/ci.yml:269`).
- Độ phủ dòng thay đổi hiện chỉ báo cáo. Mức bắt buộc 80% dự kiến từ 03/01/2027 (`.github/workflows/ci.yml:94`).
- Android chỉ tự chạy khi PR đụng tới `mobile/` (`.github/workflows/android.yml:8`).

## 5.4 Quy trình làm việc

```mermaid
flowchart TB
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
