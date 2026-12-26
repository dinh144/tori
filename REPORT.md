DONE

# Failed mails and workshop report, branch `claude/staff-reports-0104`

Started from `dinh144/filters-0104` (13cbebc1). Two commits, last one 0842e331. No migration, no new library. No pull request, merge or deploy.

## What was there already
Issue #58 asks for reports on revenue, money, stock and workshop, and for a view of failed mails and payments. Revenue, held refunds, payment reviews and the CSV exports exist. Failed mails and the workshop report did not, so only these two were built.

## What changed
**Failed mails** (`/admin/mails`, administrator only)
- Lists mails that finally failed or have waited more than 15 minutes: kind, time, number of tries, reason in plain words, masked address, and the order, visit or trade-in.
- "Try again" hands the mail back to the mail worker. Each failure can be retried once: a second press, a second person or an old page is refused.
- Refused with a reason: an expired or used link, a reminder for a visit that has passed or moved, order news that is older than 24 hours or no longer true.
- Three kinds have no button, because a second copy reads as a second event: missed delivery, password changed, account deletion requested.
- Each retry is in the change log.
- The mail worker now notes the reason and time of a failed try in the job's existing data field.

**Workshop report** (`/admin/workshop-report`, employee: own store; administrator: every store or one)
- For any period: visits by state, cancelled, missed, minutes booked against minutes open, most frequent services, accepted and refused quotes with totals. The first view is the last 30 days.
- All sums come from the database. A visit counts on its day, a quote on the day of the customer's answer, both in Vietnam time. An empty period says so.
- CSV download through the existing export, with its protection against formulas.

## How the figures count
- Unpaid holds and repair work replaced by a newer quote are not visits.
- Booked minutes include missed and corrected visits, because the time was kept, but not cancelled ones.
- When a customer accepts a newer version of a quote, only the newer one counts.
- Demo visits are included. The page has no switch for them, unlike the revenue page.

## Checks
- New: 22 backend tests and 8 browser tests, each browser test on desktop and phone. The two main browser tests run in Vietnamese and English, with an accessibility scan in both themes.
- Rights are tested for guest, customer, employee of another store and administrator.
- 27 rules were taken out of a copy one at a time; each time at least one test failed.
- Full backend suite on this machine: 2709 passed, 13 failed, 1 error. 11 failures and the error also happen without this change, because this machine has no Docker. The other two came from this change and were repaired: the list of staff routes lacked the new report, and a new test left a service behind. The affected files then passed (310 tests); CI ran the full suite on the final commit.
- ruff, ruff format, mypy, alembic check, type check, build and 178 unit tests: clean.
- Existing tests: only additions (one route, two pages in two lists, three states) and the menu count described below. None loosened.
- CI: started by hand on 0842e331, run 51936770866: all jobs passed (backend, frontend, browser tests, api-fuzz). The first run, on 680214fa, had one failing test on desktop and phone: the number of links in the staff menu, 14, is now 15 because of the new report. The test still asks for the exact number and now also checks that employees see the report and not the failed mails.

## Open
1. "Mask it as other staff pages do": no staff page masks an address today, they show it in full. This page shows the first letter and the domain.
2. Mails that failed before this change have no recorded reason; the page says so.
3. The worker cannot always tell whether a failed try arrived after all, so a retry can give the customer a second copy. That is why the three kinds above have no button.
4. Payment jobs are not on this page; they have the payment review.
5. A failed mail that can no longer be sent stays in the list; there is no button to dismiss it.
6. The visit and trade-in links open the list, because these have no page of their own for staff.

## Not checked
Real sending through Mailtrap, the Android app, a rollback to an older release.

## Nội dung PR (tiếng Việt)
**Tiêu đề:** Thêm trang mail lỗi và báo cáo xưởng

Một phần của #58

## Đã đổi gì
- **Mail lỗi** (chỉ quản trị viên): liệt kê mail không gửi được hoặc chờ quá 15 phút, gồm loại mail, thời gian, số lần thử, lý do, địa chỉ đã che và đơn hàng hoặc yêu cầu liên quan.
- Nút **Thử lại** không gửi hai lần khi bấm hai lần hoặc hai người cùng bấm. Mail đã quá lúc (lịch hẹn đã qua, liên kết hết hạn, tin cũ) bị từ chối kèm lý do. Mỗi lần gửi lại được ghi vào nhật ký thay đổi.
- Ba loại mail không có nút này vì khách sẽ tưởng việc đó xảy ra lần nữa: chưa giao được, đã đổi mật khẩu, yêu cầu xóa tài khoản.
- **Báo cáo xưởng** (nhân viên xem cửa hàng mình, quản trị viên xem mọi cửa hàng): lượt hẹn theo trạng thái, đã hủy, khách vắng, phút đã đặt so với phút mở cửa, dịch vụ nhiều nhất, báo giá được đồng ý và bị từ chối kèm tổng tiền. Chọn được khoảng ngày theo giờ Việt Nam, tải được CSV.
- Không có migration, không thêm thư viện.

## Đã thử thế nào
- 22 test backend và 8 test trình duyệt mới (máy tính và điện thoại); đã thử bỏ từng quy tắc, lần nào cũng có test báo lỗi.
- ruff, mypy, kiểm tra kiểu, unit test. CI trên nhánh: tất cả đều xanh.

## Trả lời thầy
- Phần này làm gì: giúp quản trị viên thấy và gửi lại mail lỗi, giúp nhân viên xem xưởng làm được gì trong một khoảng ngày.
- Dữ liệu đi từ đâu tới đâu: tiến trình gửi mail ghi lý do lỗi vào hàng đợi trong cơ sở dữ liệu, trang đọc từ đó; số liệu xưởng do cơ sở dữ liệu cộng rồi gửi tới trang và tệp CSV.
- Nếu lỗi thì sao: gửi lại không được thì mail trở lại danh sách; trang không tải được thì báo lỗi, không hiện số sai.
