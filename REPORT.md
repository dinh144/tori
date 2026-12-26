PARTIAL

All three features work and are on `claude/profile-0104` (from `dinh144/filters-0104`), commit `df789fa0`.
It is partial for one reason: a repair visit cannot be shown under one particular bike, because the shop never recorded which bike it was for. See "Decision for you".
No pull request, merge or deploy was made.

## What was already there

- Address book, data export, account deletion, the "My bikes" page with handover history, link previews for shared pages.
- Missing: a name and phone on the account, workshop visits on "My bikes", a share button.

## What changed

1. **Name and phone**: new page `/account/profile`, linked from the account page. Both fields are optional. The phone check is the one checkout uses. Orders keep their own copy, so past orders and order slips do not change. Export includes both fields, account deletion clears them, and the privacy page names them.
   - One migration, `f_customer_profile`: two empty columns on `users`. It could not be avoided, as the account had no place for a name or phone.
2. **Service history on "My bikes"**: each bike lists its finished visits, newest first, with date, store and service, or says that none are recorded. This covers workshop services booked with an order (also for parts recorded on the bike) and the free first-year service.
   - Repair visits stand in their own list, "Repair visits", with the total of the quote the customer accepted. The page says why they stand apart.
   - Nothing on the page says paid or unpaid, because this branch has no record of money for repairs.
3. **Share button** on bike and gear pages: the share sheet of the device, or "Copy link" where there is none. No library, no third-party script.

## Decision for you

Should a repair booking ask "which bike?"? Then new repairs could stand under their bike. Without it they stay in the separate list. I did not guess the bike from the parts used, since the guess could be wrong. Old repairs would stay in the separate list either way.

## Checks

| Check | Result |
| --- | --- |
| New backend tests (`tests/test_profile.py`, 8) | failed before, pass now |
| New browser tests (`e2e/profile.spec.ts`, 12 on desktop and 12 on phone; Vietnamese in light, English in dark; keyboard; accessibility scan on the profile and bikes pages) | failed before, pass now |
| ruff, mypy, type check and build, 178 unit tests | pass |
| Backend suite in CI | pass |
| Backend suite on my machine | 5 of 2709 failed while browser tests shared the CPU (4 timeouts, 1 interrupted-restore test); all 5 passed when run again |
| 19 existing browser specs of the touched pages, on my machine | 645 passed |
| Full CI, run 51933679593 | red: the two pictures below and one page-size test |

- The page-size test for `/bikes/specialized-sirrus-x-2-0` stopped with "response.body: Test ended", not with a size over the limit. The page measures 476 KB of 482. The size tests then ran 10 times each in CI (run 51937394189) and all 60 passed. That run is red only because its two 3D jobs had no test matching the filter.
- The first CI run found that the share button added a second status line, which broke a test in `shop.spec.ts`. I fixed the button, not the test.
- No existing test and no page size limit was changed.

## Pictures that change (not redrawn)

"/privacy looks as before", because of the new words about name and phone:

- `privacy-desktop-linux.png`
- `privacy-phone-linux.png`

`ci-ok` stays red until they are redrawn.

## Open

- Redraw the two pictures.
- If another branch also adds a migration after `f_staff_invites`, one of the two needs its `down_revision` changed when they meet.
- Checkout does not fill in the saved name and phone. That was not asked for.
- A repair booked as a guest does not appear after signing in, the same as on the booking page today.
- The Android app was not changed. A real phone's share sheet was not tried; the tests use a stand-in.

## PR text (Vietnamese)

**Hồ sơ khách, lịch sử bảo dưỡng và nút chia sẻ**

Làm ba mục khách hàng còn thiếu trong #58.

- Tài khoản: khách tự sửa tên hiển thị và số điện thoại ở `/account/profile`. Số điện thoại được kiểm tra như lúc thanh toán. Đơn hàng và hóa đơn đã có không đổi. Hai mục này có trong tệp tải dữ liệu và bị xóa cùng tài khoản.
- Xe của tôi: mỗi xe có lịch sử bảo dưỡng (ngày, cửa hàng, dịch vụ), mới nhất ở trên; chưa có thì ghi rõ. Các lần sửa xe nằm ở danh sách riêng kèm tổng báo giá khách đã đồng ý, vì lịch sửa xe chưa ghi là xe nào. Trang không ghi đã trả hay chưa trả.
- Trang sản phẩm: nút chia sẻ mở bảng chia sẻ của thiết bị, hoặc sao chép liên kết nếu thiết bị không có.

Cơ sở dữ liệu: thêm hai cột trống vào bảng `users` (`f_customer_profile`).

Đã thử: test backend, unit test và test trình duyệt trên máy tính và điện thoại, tiếng Việt và tiếng Anh, nền sáng và nền tối, dùng bàn phím.

Cần làm khi duyệt: vẽ lại hai ảnh `privacy-desktop-linux.png` và `privacy-phone-linux.png`, vì trang Quyền riêng tư có thêm chữ.
