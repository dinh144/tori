PARTIAL

# N15: photos in warranty requests, branch `claude/warranty-photos-0102`

Base: `origin/dinh144/journeys-0102` (13d74114). Last commit: 87f89b21. No pull request, no merge, no deployment.

The feature is complete. It is PARTIAL because `ci-ok` is red for two reasons, see "Open": a picture that must be
replaced by hand, and a test that also fails on the base branch.

This report is on `cloud-report-n15-warranty-photos`, because `cloud-report-n15` already holds the finished report on
counter sales.

## What changed

**Server.** There is no second upload. A warranty photo uses the upload, viewing address, decoder, table and clean-up of
return photos (`/api/orders/{id}/return-photos`, table `return_photos`).
- Migration `f_warranty_photos` (after `f_role_reasons`): one nullable column `return_photos.warranty_id`, its index and
  two wider checks. Going down refuses while a sent warranty photo exists.
- `POST /api/orders/{id}/warranty-requests` takes an optional `photo_ids` (3 at most). A photo serves one request, on its
  own order. Requests without the field work as before, and old idempotency keys still find their answer.
- Same limits as returns, counted together: JPEG or PNG, 8 MiB, 4096 px per side, 20 per person in 24 hours, 6 a minute.
- Who sees a photo: the customer who owns the order, a guest with access to it, staff of the store that handed the item
  over, and administrators. Staff see it only once the request is sent.
- Account deletion removes the photos. The data export links to them. Photos never sent go after 24 hours.
- `rollback.sh` refuses a release from before this one while a sent warranty photo exists. That release would delete the
  photo after a day. DEPLOY.md and README.md say so.

**Pages.**
- Customer form (vi, en): previews, removal, progress, and an error that names the file. A failed upload keeps the text
  and the photos that already arrived. After sending, the focus moves to a confirmation.
- Staff and customer see small photos beside the request; a press enlarges them, Escape closes and returns the focus.
- The privacy page and the terms name warranty photos.
- The form loads only for an order that can take a request, so no limit in `budget.spec.ts` was raised.

**Android app.** No upload added and no app code changed. The saved copy of the API (`openapi.json`) was written again.
It also picked up `bring_old_bike`, an older addition that was missing from it.

**One test outside the task.** `test_public_stock.py` removed today's workshop day, which fails when another test has a
booking on it. It failed twice in CI and in unchanged files here. It now uses the next three days, with the same checks.

## Checks

| Check | Result |
| --- | --- |
| Backend suite, CI, last commit | 2467 passed |
| Backend suite, here, before the test fix | 2464 passed, 3 failed; the 3 pass when run again (2 in `test_backup.py`, 1 Stripe inbox test in `test_checkout.py`) |
| New `test_warranty_photos.py` and the extended export and deletion tests | failed before the change, pass after |
| ruff, ruff format, mypy | clean |
| Migrations | up, `alembic check`, down one, up: clean; CI also down to base and up |
| `pnpm build` (with `tsc`), `pnpm test` | clean; 120 passed |
| `pnpm lint` | not run: the project has no such script |
| Browser tests of the pages, here (9 files) | 359 passed, 15 skipped |
| Browser tests, CI, last commit | all pass except the two under "Open" (each on desktop and phone) |
| API fuzz (customer, staff, admin) | passed |
| Android workflow (tests, screenshots, lint, build) | passed on 7abf2e98; no app file changed since. The first try stopped at a download limit of Maven (429) |

The new tests cover: another customer, a guest without access and with an expired link, staff of another store, account
deletion, too large, wrong type, too many, a photo used twice, the same press twice (server and browser), clean-up,
downgrade and rollback. In the browser: both languages, light and dark, phone and desktop, keyboard, axe.

The browser here was Chromium 1243; the project pins 1259, which CI used.

## Open

1. **Replace two pictures of the privacy page.** Its text changed on purpose, so `visual.spec.ts` is red on `/privacy`.
   CI has drawn the new pictures, but this session's network blocks the place they are stored, so nobody has looked at
   them yet. They are kept for 3 days (until about 29 December). In the checked out branch:
   ```sh
   gh run download 51869570129 -p 'snapshots-*' -D /tmp/snapshots
   find /tmp/snapshots -name 'privacy-*.png'
   ```
   In each folder only the pictures its own part drew are new: `snapshots-2` has the desktop one, `snapshots-1` or
   `snapshots-4` the phone one. Copy those that differ to `frontend/e2e/visual.spec.ts-snapshots/`, look at them, commit.
   After the 3 days: `gh workflow run ci.yml --ref claude/warranty-photos-0102 -f update_snapshots=true`.
2. **`chat.spec.ts:268` fails on the base branch too** ("the bird leaves the pay button of the cart free on a tablet"),
   with the same numbers on 13d74114. Not touched; the cause is not known.
3. Another branch with a migration after `f_role_reasons` gives two heads. The one merged second changes its
   `down_revision`.
4. After the first sent warranty photo there is no rollback to a release before this one, only a fix forward.
5. Not checked: a real phone camera and a real screen reader.

## PR text

**Tiêu đề:** Khách gửi ảnh kèm yêu cầu bảo hành

**Thay đổi**
- Khách đính kèm tối đa 3 ảnh JPEG hoặc PNG vào yêu cầu bảo hành, giống như khi trả hàng lỗi. Không có ảnh vẫn gửi được.
- Biểu mẫu cho xem trước, bỏ ảnh, báo tiến độ và nói rõ ảnh nào bị lỗi. Tải ảnh lỗi không làm mất nội dung đã viết.
- Nhân viên thấy ảnh ngay cạnh yêu cầu, bấm vào để phóng to.
- Chỉ chủ đơn (kể cả khách có liên kết đơn hàng), nhân viên cửa hàng phụ trách và quản trị viên xem được ảnh.
- Dùng lại phần tải ảnh của trả hàng: cùng giới hạn, cùng cách xóa dữ liệu vị trí, cùng cách dọn ảnh chưa gửi sau 24 giờ.
- Xóa tài khoản thì xóa ảnh; tệp dữ liệu của khách có liên kết tới ảnh.
- Trang quyền riêng tư và điều khoản có nhắc đến ảnh bảo hành.
- Ứng dụng Android vẫn chạy như cũ, chưa có phần gửi ảnh bảo hành.

**Cơ sở dữ liệu:** một migration `f_warranty_photos`, thêm cột `return_photos.warranty_id`. Khi đã có ảnh bảo hành được gửi,
`./rollback.sh` không quay lại bản cũ, vì bản cũ sẽ xóa các ảnh đó sau 24 giờ (xem DEPLOY.md, mục 7).

**Đã kiểm tra:** 2467 test backend, 120 unit test, test trình duyệt của các trang liên quan (vi/en, sáng/tối, điện thoại/máy
tính, bàn phím, axe), migration lên, xuống một bước rồi lên, bản dựng Android.

**Trước khi gộp**
- Thay hai ảnh so sánh của trang `/privacy`, vì nội dung trang đổi có chủ ý.
- Test `chat.spec.ts:268` đang đỏ sẵn trên nhánh gốc, không do PR này.
