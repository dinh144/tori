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
| Tiền: tiền mặt, đặt cọc, khoản hoàn bị giữ | Từng đường đi của tiền, hai người bấm cùng lúc | `backend/tests/test_cash.py:1`, `backend/tests/test_deposit.py:1`, `backend/tests/test_held_refunds.py:1`, `backend/tests/test_race_guards.py:1` |
| Dung lượng trang | Đếm số byte mã và kiểu của sáu trang, vượt mức thì đỏ | `frontend/e2e/budget.spec.ts:1` |
| Hai ngôn ngữ | Mở từng trang bằng tiếng Việt và tiếng Anh, tìm chữ sai ngôn ngữ hoặc lộ mã | `frontend/e2e/words.spec.ts:3` |
| Fuzz API | Schemathesis với ba vai trò, tìm lỗi 500, sai lược đồ, vượt quyền | `.github/workflows/ci.yml:273`, `.github/workflows/ci.yml:284`, `.github/workflows/ci.yml:294` |
| Trợ lý | 120 câu hỏi (100 công khai, 20 ẩn), chạy được với mô hình giả | `README.md:227` |
| Android | Kiểm thử đơn vị, so ảnh màn hình, lint, dựng APK | `.github/workflows/android.yml:53` |

Stripe, Mailtrap, Google và Facebook không bao giờ được gọi thật trong kiểm thử. Trình duyệt dùng bản thay thế Stripe chạy tại chỗ (`frontend/e2e/local-api.py:56`), thư dùng bộ gửi giả (`backend/tori/account_mail.py:471`).

## 5.2 Kết quả chạy thật

Các số dưới đây là của commit `bf03a37b` trên `main`, ngày 26/12/2026 (giờ Việt Nam).

**Lượt Deploy 51864455504**, chạy lại CI trên `main` rồi mới triển khai:

| Bộ | Kết quả | Thời gian |
| --- | --- | --- |
| Kiểm tĩnh backend | Không lỗi; `ruff format` xem 244 tệp, `mypy` xem 236 tệp | nằm trong công việc backend |
| Migration: lên, so model, về rỗng, lên lại | Đạt | nằm trong công việc backend |
| Backend, PostgreSQL 18.7 | 2 451 đạt, 0 bỏ qua, 0 trượt | 11 phút |
| Kiểm thử đơn vị web | 118 đạt, 18 tệp | dưới 30 giây cả công việc |
| Trình duyệt, 6 phần chạy song song, có 3D | 1 536 đạt, 28 bỏ qua, 0 trượt, 0 chập chờn | phần lâu nhất khoảng 8 phút |

**Fuzz API**, lượt CI 51863327906 của PR #171. Mã của PR giống hệt `bf03a37b`; lượt Deploy không chạy fuzz.

| Vai trò | Số ca | Lỗi mới | Thời gian cả công việc |
| --- | --- | --- | --- |
| Khách | 27 127 | 0 | 4 phút 35 giây |
| Nhân viên | 30 891 | 0 | 4 phút 32 giây |
| Quản trị | 30 617 | 0 | 4 phút 38 giây |

**Độ phủ backend**, chạy lại cùng mã ở máy Linux 4 nhân, 15 GB RAM, ngày 26/12/2026 (`pytest -n 3 --cov=tori --cov-branch`): 95,9% số dòng (15 721 trên 16 387) và 88,6% số nhánh (4 022 trên 4 540). Thấp nhất là `tori/demo_desk.py` 0% và `tori/demo.py` 29%.

Lần chạy lại này có 2 439 ca đạt. 11 ca của `test_backup.py` và 1 ca của `test_share.py` không chạy được vì máy đó không có Docker; cả 12 ca đều đạt trong lượt CI ở trên. Máy đó dùng PostgreSQL 16, không phải 18.7.

Cách đọc các số này:

- Fuzz bị giới hạn 240 giây mỗi vai trò (`.github/workflows/ci.yml:348`). Công cụ báo khoảng 100 tuyến chỉ trả 401 hoặc 403 cho khách và nhân viên, và khoảng 35 tuyến gần như chỉ nhận dữ liệu bị từ chối. "0 lỗi mới" vì vậy không có nghĩa là đã thử hết.
- CI cài ImageMagick 6 để kiểm phần giải mã ảnh (`.github/workflows/ci.yml:75`). Ảnh Docker cũng dùng bản 6, cùng mức bộ nhớ 640 MiB (`backend/Dockerfile:11`).
- Trong các ca trình duyệt bị bỏ qua có những ca chỉ dành cho một khổ màn hình. So ảnh chụp chỉ chạy trên CI.
- Android: lượt CI gần nhất của ứng dụng trên mã của `main` là 51848228499 (commit `38798bb9`), đạt. Từ đó tới nay thư mục `mobile/` trên `main` không đổi. Mã có 183 hàm `@Test`.
- Bộ 120 câu hỏi của trợ lý với mô hình thật không chạy vì tốn tiền; chế độ giả nằm trong bộ backend (`backend/tests/test_assistant_eval.py:59`).
- Thử tay trên trang thật với khóa Stripe, thư và đăng nhập Google: kho mã không ghi kết quả, cần bổ sung.
- Kết quả người dùng thử (bao nhiêu người, họ nói gì): không có trong kho mã, cần bổ sung.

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

GitHub có thật sự ép các quy tắc này bằng ruleset hay không: không rõ, cần bổ sung; cấu hình đó không nằm trong kho. Các bước triển khai, quay lại và sao lưu ở [phần 1](01-kien-truc-va-trien-khai.md).
