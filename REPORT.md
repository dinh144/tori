DONE

# The change log in words

Branch `claude/change-log-0102` at 20e0b78b, from `dinh144/staff2-0102` (61c6de09). No pull request, not merged, not deployed.
This report is on `cloud-report-n14-change-log`, because `cloud-report-n14` already holds the finished report of another job (25/12).

**CI on the branch is not green** ([run 51871577908](https://github.com/dinh144/tori/actions/runs/51871577908)). Two tests fail; both also fail on 61c6de09 without this work, and neither was touched:

- `e2e/checkout.spec.ts:95` looks for the full order ID on the confirmation page. It fails every time on the base commit too (desktop and phone).
- `tests/test_public_stock.py::test_stores_tell_their_place_and_the_hours_of_a_week` passes alone and fails in the full suite: it deletes a workshop day of today that still has bookings of other tests.

## What changed

- **Storage.** One migration, `f_change_log`, adds four empty columns: `target` (name at that time, vi and en), `changes` (field: [before, after], or [value]), `order_id`, and `reason_ref` (where the reason stands). Older rows stay as they are.
- **Privacy.** The log never copies a reason, an address, an email or a frame number. Reasons are looked up in their own tables, which an account deletion clears, so the log then says that the reason was removed. Fields are a fixed list in `AuditField`. Long texts are cut to 120 characters around the first difference.
- **Page.** Each entry is a sentence, for example "an@… đã điều chỉnh tồn kho của Xe A (A-1): số lượng từ 17 thành 15; lô L1. Lý do: Đếm lại". Older entries get a sentence without values, and a line that says so.
- **New kinds.** A kind or a field without words in both languages fails `change-log-words.test.mjs`. A write without values fails `test_every_write_keeps_the_values`.
- **Filters and paging.** Kind, person and day were there and paging was right; a new test now guards that every entry shows once, also when new ones arrive in between.
- **Access.** Unchanged: administrators only. Staff and customers get 403, and the page asks for nothing.
- The page now loads its code when it is opened, so other staff pages carry less.

## Table of kinds

Before, every kind stored who, when and its code; most also a subject ID, some a store. Only trade-ins, missed parcels and the ride speed stored a value (`details`). **Name** is the stored target. **Reason** is looked up, not stored, except where noted.

| Kind | Written in | Name | Values now | Reason |
| --- | --- | --- | --- | --- |
| account.delete | account_deletion | none, on purpose | none | |
| product.edit | admin, admin_csv | product (and SKU for weights) | names, descriptions, category, status, weight | |
| stock.receive, stock.adjust | staff_operations, admin_csv | product and SKU | quantity, lot | yes |
| csv.import | admin_csv | | kind of file, rows | |
| role.change | staff_operations | account, looked up by today's address | role, store | yes |
| delivery.coverage | fulfilment | area | names, status, lead time, days | |
| delivery.fee, delivery.fee_remove | fulfilment | area | fee, weight limit | |
| pickup.slot | fulfilment | | times, places, open or closed, store | |
| discount.policy | pricing_api | | limit | |
| discount.code | pricing_api | code | percentage or amount, combines, status, start, end | |
| reward.rule | rewards | | all terms | |
| category.create, .rename, .retire | admin | category | names, status | |
| photo.upload, .alt, .reorder, .retire | product_photos | product | photo texts, order | |
| journal.create, .update, .publish, .unpublish, .archive | journal | title | texts, cover, status | |
| launch.create, .photo, .open, .close | launch | item | texts, closing time, outcome | stored: public text |
| assistant.setting | assistant_budget | | on or off, daily and monthly limit | |
| service.edit | booking_api | service | names, duration, price, status | |
| workshop.day | booking_api | | day, hours | |
| booking.action | booking_api, aftercare, after_sale | service | status, start | yes |
| repair.quote, repair.work | repair | | version, total; minutes, finished | quote only |
| fit.withdraw | fit_withdrawal | part | bike or part it was fitted on | stored: sent to every customer concerned |
| order.ready, .collect | fulfilment | order code | status | |
| order.handover | handover | item | step | |
| order.serial | warranty | item | first record or corrected, without the number | yes |
| cash.pickup, .delivery, .refund | cash | order code | status, amount, which missed visit | yes, not for refunds |
| refund.retry, .paid_by_hand | held_refunds | order code | status (amount was shown already) | by hand (shown already) |
| return.approved, .rejected, .received, .exchanged, .completed | aftercare | item | status | refused, received |
| return.update | nobody today, older rows only | | none | |
| shipment.dispatch, .deliver, .miss | fulfilment, cash | order code | status, which visit | missed only |
| transfer.update | fulfilment | receiving store | status | |
| trip.start, .pause, .resume, .next, .speed | delivery_trips | order code | running or paused, step, speed | |
| trade_in.quote, .decline | after_sale | none: the customer wrote it | amounts (as before) | yes |
| warranty.update | warranty | item | status | yes |
| review.moderate | reviews | product | shown or hidden | yes |
| support.claim, .reply | support | none | none | |
| support.close, .hours | support | none | open or closed; hours of each day | |

## Checks

| Check | Result |
| --- | --- |
| New tests on the old code | 9 of 10 backend tests failed, the word tests could not run; all pass now. The tenth is the access rule, which was right before. The paging test fails there only because the new column is missing |
| Migration | up, down one, up on PostgreSQL 18.7, also with older rows; `alembic check` clean; CI also ran down to the base |
| ruff, ruff format, mypy | pass |
| `pnpm build` with type check, `pnpm test` | pass, 62 tests |
| Backend suite in CI | 2452 passed, 9 skipped, 1 failed (see above) |
| Browser tests in CI | all pass but the checkout one (see above), `budget.spec` with its limits unchanged |
| API fuzz in CI | pass for all three roles |
| Every kind | the full backend suite wrote each one except `return.update`; I read the stored rows of each |

The project has no separate lint command for the frontend; the type check in `pnpm build` ran instead.

## For you to know

- **One old assertion changed.** `test_audit_filters_paging_and_atomic_append` demanded that no product text is in the log. The task allows product texts, so it now expects the name, and still that an unchanged description is absent.
- **Some reasons disappear later.** A booking and a trade-in keep only their latest reason. After the next step, the older entry shows none.
- **Reasons for stock, role and review changes** had no page before; administrators now read them here.
- **Person filter** still needs the exact email or ID. After an account is deleted, its entries are found by ID only.
- **An entry being saved while someone turns pages** can appear just above the page they are on; it shows when they go back.
- **Downgrading** the migration drops the new names and values; the entries stay.

## Pull request text

> ## Đã đổi gì
> Nhật ký thay đổi giờ kể từng mục bằng câu có tên: ai đổi gì, từ giá trị nào thành giá trị nào, khi nào và vì sao, bằng tiếng Việt và tiếng Anh. Trước đây trang chỉ hiện mã.
> - Mỗi lần thay đổi lưu thêm tên lúc đó, giá trị trước và sau, và đơn hàng liên quan (một migration, có lên và xuống).
> - Mục cũ vẫn đọc được và ghi rõ là khi đó chưa lưu giá trị.
> - Nhật ký không chép lý do, email, địa chỉ hay số khung. Lý do được tra ở bảng gốc, nên khi xóa tài khoản thì lý do cũng mất khỏi nhật ký.
> - Loại thay đổi mới mà chưa có câu thì test báo lỗi.
> - Vẫn chỉ quản trị viên xem được.
>
> ## Đã thử thế nào
> - Test mới lỗi trên code cũ và đạt trên code mới. Migration lên, xuống một bước, rồi lên lại.
> - ruff, mypy, `pnpm build`, `pnpm test` và test trình duyệt của trang đều đạt; không nâng giới hạn nào trong `budget.spec`.
> - CI còn hai test lỗi có sẵn trên nhánh gốc: `checkout.spec.ts:95` và `test_stores_tell_their_place_and_the_hours_of_a_week`.
>
> ## Trả lời thầy
> - Phần này làm gì: cho người quản trị đọc lại mọi thay đổi của nhân viên mà không cần tra mã.
> - Dữ liệu đi từ đâu tới đâu: mỗi thao tác ghi một dòng nhật ký trong cùng giao dịch với thay đổi; trang đọc qua `/api/admin/audit` rồi ghép thành câu.
> - Nếu lỗi thì sao: thay đổi và dòng nhật ký cùng được lưu hoặc cùng bị hủy; dòng đã ghi thì cơ sở dữ liệu không cho sửa hay xóa.
