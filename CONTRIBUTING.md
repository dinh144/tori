# Cách nhóm làm việc

1. Mỗi việc là một issue có người làm, người duyệt và hạn (milestone).
2. Tạo nhánh từ `main`: `<tài khoản>/<việc>`, ví dụ `ngoqhao/nhan-thanh-toan`. Không đẩy thẳng lên `main`.
3. Commit bằng tài khoản của chính mình. Hai người cùng làm một commit thì ghi `Co-authored-by`.
4. Mở PR sớm, để ở dạng nháp nếu chưa xong. PR nhỏ, dễ đọc.
5. Người duyệt đọc code, chạy thử một trường hợp, ghi lại đã thử gì rồi mới duyệt. Thành viên không tự duyệt PR của mình.
6. Trưởng nhóm duyệt mọi PR của thành viên. PR của trưởng nhóm không cần lượt duyệt, chỉ cần CI xanh.
7. PR của thành viên gộp khi CI xanh và trưởng nhóm đã duyệt, không cần lượt thứ hai. Người khác vẫn góp ý được. PR có đổi cơ sở dữ liệu thì gộp lần lượt từng cái.
8. Kẹt quá nửa ngày thì ghi vào issue và nhắn nhóm.

Mỗi tối mỗi người ghi một dòng vào issue đang làm: hôm nay xong gì, mai làm gì, đang kẹt gì.

Khóa tính năng ngày 04/01. Sau đó chỉ sửa lỗi, tài liệu và tập trình bày.

## Tiết kiệm lượt CI

Repo công khai nên phút chạy trên máy chủ tiêu chuẩn của GitHub là miễn phí, không giới hạn. Vẫn nên đẩy ít lần để đỡ phải chờ CI.

1. Chưa xong thì để PR ở dạng **nháp** (Draft). PR nháp không chạy CI, nên đẩy bao nhiêu lần cũng được.
2. Trước khi bấm **Ready for review**, chạy trên máy mình:
   - Có sửa `frontend`: `pnpm build` và `pnpm test`.
   - Có sửa `backend`: `uv run --locked ruff check .`, `uv run --locked ruff format --check .`, `uv run --locked mypy tori tests migrations`.
3. PR đang chờ duyệt mà cần sửa: gom hết góp ý, sửa xong rồi đẩy **một lần**.
4. CI đỏ: đọc lỗi trước, đừng bấm chạy lại ngay. Lỗi không liên quan đến phần mình thì ghi vào PR và nhắn trưởng nhóm.
5. PR chỉ sửa tệp `.md` vẫn chạy CI như mọi PR khác (`main` bắt buộc có kết quả `ci-ok`).

## Chạy test nhanh trên máy

Chỉ chạy phần test mà thay đổi của mình đụng tới. Bộ test đầy đủ, test trình duyệt (e2e) và bản build để CI chạy.

Chạy `git fetch origin` trước, vì các lệnh frontend so với `origin/main`.

| Ở đâu | Lệnh | Chạy những gì |
| --- | --- | --- |
| `backend/` | `uv run --locked pytest --testmon` | Test dùng code Python đã đổi từ lần chạy trước |
| `frontend/` | `pnpm test:changed` | Unit test có import tệp đã đổi so với `origin/main` |
| `frontend/` | `pnpm e2e:changed` | Spec trình duyệt đã đổi so với `origin/main`, hoặc có import tệp đã đổi |

- **Backend:** lần đầu chưa có dữ liệu nên chạy hết; hãy ghi tên một tệp test cho nhẹ. Trước lần đầu, mở cửa sổ mới **không nạp `.env`**, tạo database dùng một lần và đặt `TORI_TEST_DATABASE_URL` theo [README](README.md#checks-and-tests): test bị bỏ qua vì thiếu biến này sẽ bị loại luôn ở các lần sau. Muốn làm lại từ đầu thì xoá `backend/.testmondata*`. Đổi tệp không phải Python (SQL, JSON) thì không được phát hiện.
- **Unit test:** đổi `package.json` hoặc cấu hình Vite/Vitest thì chạy lại tất cả.
- **Test trình duyệt:** chỉ đổi code ứng dụng thì không chọn được spec nào; hãy ghi tên spec, ví dụ `pnpm exec playwright test e2e/cart.spec.ts`. Lệnh này phục vụ thư mục `dist/` có sẵn nên cần `pnpm build` mới, và nếu không có `TORI_E2E_DATABASE_URL` thì nó mở một container Postgres trong Docker. Máy yếu thì để CI chạy.

## Ảnh chụp so sánh giao diện

`frontend/e2e/visual.spec.ts` chỉ chạy trên CI, ảnh gốc nằm ở `frontend/e2e/visual.spec.ts-snapshots/`. Khi cố ý đổi giao diện các trang đó:

1. `gh workflow run ci.yml --ref <nhánh> -f update_snapshots=true`
2. `gh run download <id> -p 'snapshots-*' -D <thư mục tạm>`
3. Chép các tệp PNG vào thư mục ảnh gốc, xem từng ảnh rồi commit.

## Cài lần đầu

Cần có Git, Node.js 24 trở lên, [uv](https://docs.astral.sh/uv/getting-started/installation/) và Docker Desktop (đang mở). Không cần cài Python, uv tự tải.

Trên Windows, gõ mọi lệnh trong **Git Bash** (có sẵn khi cài Git), không dùng PowerShell hay CMD. Trên macOS dùng Terminal.

1. Lấy code về bằng `git clone https://github.com/dinh144/tori.git`, rồi cài pnpm: `npm install -g pnpm@12.30.1`
2. Ở thư mục `tori`, chạy `cp .env.example .env`, mở tệp `.env` vừa tạo và tự đặt ba mật khẩu `TORI_DEMO_…_PASSWORD`, mỗi mật khẩu ít nhất 12 chữ và số, không có dấu cách hay ký hiệu. Các khóa dịch vụ để trống cũng chạy được.
3. Chạy cơ sở dữ liệu và máy chủ, để cửa sổ này mở:

   ```sh
   docker compose up -d --wait
   set -a; . ./.env; set +a
   cd backend
   uv run --locked alembic upgrade head
   uv run --locked python -m tori.demo
   uv run --locked uvicorn tori.main:app --reload --reload-dir tori --no-access-log
   ```

4. Mở cửa sổ thứ hai ở thư mục `tori`:

   ```sh
   set -a; . ./.env; set +a
   cd frontend
   pnpm install --frozen-lockfile
   pnpm dev
   ```

5. Mở <http://localhost:5173> (đừng dùng `127.0.0.1`, sẽ không đăng nhập được), thấy danh sách xe ở mục **Xe đạp** là xong. Đăng nhập bằng các tài khoản trong [bảng của README](README.md#demo-data-and-accounts); trang nhân viên ở `/admin`.

Cổng 5432 đang bị một PostgreSQL khác chiếm thì tắt cái đó trước. Đã có `.env` từ trước ngày 26/12 thì chép thêm các dòng `TORI_…` mới từ `.env.example`, nạp lại rồi chạy lại hai cửa sổ.

Kéo code mới về (`git pull`) thì chạy lại bước 3. Lệnh `docker compose up` tự đổi ảnh cơ sở dữ liệu khi cần, dữ liệu trên máy giữ nguyên. Báo `extension "vector" is not available` là chưa chạy lệnh đó.

Trợ lý tìm câu trả lời theo chữ. Muốn tìm cả theo nghĩa thì tải mô hình nhỏ một lần (123 MB): `uv run --locked python -m tori.vectors` trong `backend`.

Đã lấy code về Windows trước ngày 22/12 thì xóa thư mục cũ và lấy lại (nhớ đẩy nhánh đang làm lên trước), để các tệp có đúng kiểu xuống dòng.

Trước khi mở PR, chạy `pnpm build` trong `frontend`; phần kiểm tra trên trình duyệt để GitHub chạy. Gặp lỗi thì chụp màn hình và ghi vào issue của mình.
