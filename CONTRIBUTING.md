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

Cả nhóm dùng chung 2.000 phút CI miễn phí mỗi tháng, đếm lại vào ngày 1. Mỗi lần đẩy code lên một PR đang mở tốn khoảng 13 phút. Hết phút thì không PR nào chạy được CI.

1. Chưa xong thì để PR ở dạng **nháp** (Draft). PR nháp không chạy CI, nên đẩy bao nhiêu lần cũng được.
2. Trước khi bấm **Ready for review**, chạy trên máy mình:
   - Có sửa `frontend`: `pnpm build` và `pnpm test`.
   - Có sửa `backend`: `uv run --locked ruff check .`, `uv run --locked ruff format --check .`, `uv run --locked mypy tori tests migrations`.
3. PR đang chờ duyệt mà cần sửa: gom hết góp ý, sửa xong rồi đẩy **một lần**.
4. CI đỏ: đọc lỗi trước, đừng bấm chạy lại ngay. Lỗi không liên quan đến phần mình thì ghi vào PR và nhắn trưởng nhóm.
5. PR chỉ sửa tệp `.md` không chạy CI, trưởng nhóm đọc rồi gộp.

## Cài lần đầu

Cần có Git, Node.js 24 trở lên, [uv](https://docs.astral.sh/uv/getting-started/installation/) và Docker Desktop (đang mở). Không cần cài Python, uv tự tải.

Trên Windows, gõ mọi lệnh trong **Git Bash** (có sẵn khi cài Git), không dùng PowerShell hay CMD. Trên macOS dùng Terminal.

1. Lấy code về, rồi cài pnpm: `npm install -g pnpm@12.30.1`
2. Ở thư mục `tori`, chạy cơ sở dữ liệu và máy chủ, để cửa sổ này mở:

   ```sh
   cp .env.example .env
   docker compose up -d --wait
   set -a; . ./.env; set +a
   cd backend
   uv run --locked alembic upgrade head
   uv run --locked python -m tori.demo
   uv run --locked uvicorn tori.main:app --reload --no-access-log
   ```

3. Mở cửa sổ thứ hai ở thư mục `tori`:

   ```sh
   cd frontend
   pnpm install --frozen-lockfile
   pnpm dev
   ```

4. Mở địa chỉ mà `pnpm dev` in ra, thấy danh sách xe là xong.

Đã lấy code về Windows trước ngày 22/12 thì xóa thư mục cũ và lấy lại (nhớ đẩy nhánh đang làm lên trước), để các tệp có đúng kiểu xuống dòng.

Trước khi mở PR, chạy `pnpm build` trong `frontend`; phần kiểm tra trên trình duyệt để GitHub chạy. Gặp lỗi thì chụp màn hình và ghi vào issue của mình.
