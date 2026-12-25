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
| Trình duyệt | Playwright, mỗi ca chạy ở khổ máy tính và điện thoại, có quét axe về khả năng tiếp cận | `frontend/playwright.config.ts:28`, `frontend/playwright.config.ts:29`, `frontend/e2e/accessibility.spec.ts:26` |
| So ảnh chụp | Bốn trang tĩnh, chỉ so trên CI vì phụ thuộc phông chữ | `frontend/e2e/visual.spec.ts:5` |
| Fuzz API | Schemathesis với ba vai trò, tìm lỗi 500, sai lược đồ, vượt quyền | `.github/workflows/ci.yml:261`, `.github/workflows/ci.yml:272`, `.github/workflows/ci.yml:282` |
| Trợ lý | 120 câu hỏi (100 công khai, 20 ẩn), chạy được với mô hình giả | `README.md:141` |
| Android | Kiểm thử đơn vị, so ảnh màn hình, lint, dựng APK | `.github/workflows/android.yml:52` |

Stripe, Mailtrap, Google và Facebook không bao giờ được gọi thật trong kiểm thử. Trình duyệt dùng bản thay thế Stripe chạy tại chỗ (`frontend/e2e/local-api.py:56`), thư dùng bộ gửi giả (`backend/tori/account_mail.py:278`).

## 5.2 Kết quả chạy thật

(Đang chạy, sẽ điền sau.)

## 5.3 CI

- CI chạy khi PR không còn ở dạng nháp (`.github/workflows/ci.yml:43`). Commit mới hủy lượt cũ (`.github/workflows/ci.yml:36`).
- Kiểm thử trình duyệt chia thành 6 phần chạy song song: 4 phần thường và 2 phần 3D (`.github/workflows/ci.yml:145`, `.github/workflows/ci.yml:149`).
- `main` chỉ đòi một kết quả là `ci-ok`, kết quả này đỏ nếu backend, frontend hoặc e2e không đạt (`.github/workflows/ci.yml:247`, `.github/workflows/ci.yml:248`).
- Fuzz không nằm trong `ci-ok`, nên lỗi mới hiện ra mà không chặn gộp (`.github/workflows/ci.yml:257`).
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
