DONE

# Would the tests notice a broken rule? Branch `claude/stronger-tests-0104`

Started from `main` (dd418bcc). One commit, d75310b4: tests only, no shop code changed. No migration, no new library. No pull request, merge or deploy.

## Result
288 small wrong changes were made one at a time in a throwaway copy. The existing tests noticed 217. They missed 71. New tests now notice 66 of those 71. The other 5 change nothing a person could see, because a second check covers the same case.

| Module | Wrong changes | Noticed before | Missed before | Noticed by a new test | No visible effect |
| --- | --- | --- | --- | --- | --- |
| Checkout | 42 | 29 | 13 | 12 | 1 |
| Stock | 28 | 21 | 7 | 7 | 0 |
| Deposit | 24 | 17 | 7 | 7 | 0 |
| Points | 28 | 23 | 5 | 5 | 0 |
| Trade-in | 29 | 28 | 1 | 1 | 0 |
| Returns | 32 | 24 | 8 | 8 | 0 |
| Warranty and free service | 28 | 20 | 8 | 7 | 1 |
| Workshop and pickup times | 38 | 19 | 19 | 19 | 0 |
| Staff permissions | 39 | 36 | 3 | 0 | 3 |
| **Total** | **288** | **217** | **71** | **66** | **5** |

Trade-in and staff permissions were already covered best. Workshop times had the most gaps: half of the changes there went unnoticed.

## Tests added
44 tests (46 cases). Each one failed with at least one wrong change and passes with the right code.

- `test_rule_edges.py` (29 tests)
  - Checkout: how long a quote and an unpaid order last, which visits the cart takes, cash at the door only for one parcel, smallest charge, pickup time or fit changed after the quote.
  - Stock: a count from before a sale, the highest count, goods put back at the right store, orders under payment review, a returned part whose fit is no longer trusted.
  - Points: incomplete terms, two administrators at once, the last moment of points, points after an exchange, points while a workshop visit is open.
  - Trade-in, returns and warranty: credit without a bike, a late fault report, a refused return, a fitted part, a reserved exchange, photo limit, allowed warranty steps, one warranty request at a time, frame number length, a missed free service.
- `test_workshop_edges.py` (11 tests): lead time, quarter hours, full, closed or early pickup times, four hours a day, two hours for free visits, opening hours, open visits, moving a visit.
- `test_deposit.py` (4 more tests): no deposit with a transfer or a visit, orders whose payment is being checked, the hold until the deadline, a refund from two payments.

## How it was measured
- For each change, the tests that reach the changed line were run, found by recording which test runs which line. For 20 changes to fixed numbers and lists no line is recorded, so only the test files of that module were run. Another file may already notice some of those.
- Left out, because they are slow or need Docker: the tests of demo data, backup, deployment, the shared page preview and the assistant evaluation.
- Every existing test that noticed a change was repeated alone on a fresh database, with the change and without it. Failures that only came from the order of the tests were not counted.
- The copy used cheaper password hashing to save time.

## Checks
- Full backend suite here: 2735 passed, 11 failed, 1 error. The same 11 failures (backup) and 1 error (page preview) happen without this change, because this machine has no Docker and no Caddy.
- ruff, ruff format and mypy: clean.
- The two new files and `test_deposit.py` also pass in three shuffled orders (92 tests each time).
- CI: started by hand on d75310b4, run 51943126632: all jobs passed (backend, frontend, browser tests, api-fuzz).

## Open
1. No rule was found to be wrong.
2. The 5 changes without visible effect: the first free pickup time skips times without places twice; a completed return is already excluded because the item is no longer active; three staff checks are each repeated by a second one. They need no test.
3. The 288 changes are a sample, not every possible one. Other rules in these files can still have gaps.
4. Tests for exact limits must be edited when a limit is changed on purpose, for example 10 minutes for a quote or 20 photos a day.

## Not checked
Frontend and Android rules.

## Nội dung PR (tiếng Việt)
**Tiêu đề:** Thêm test cho giới hạn chính xác của các quy tắc cửa hàng

Closes #

## Đã đổi gì
- Chỉ thêm test backend, không sửa code cửa hàng, không có migration, không thêm thư viện.
- Đã thử 288 thay đổi sai nhỏ, mỗi lần một thay đổi, trong một bản sao tạm. Test cũ phát hiện 217, bỏ sót 71.
- 44 test mới phát hiện thêm 66. Còn 5 thay đổi không gây khác biệt nào nhìn thấy được, vì đã có bước kiểm tra thứ hai.
- Phần được bổ sung nhiều nhất là giờ xưởng và giờ nhận hàng, sau đó là thanh toán, trả hàng, đặt cọc, tồn kho và bảo hành.

## Đã thử thế nào
- Mỗi test mới đều báo lỗi khi quy tắc bị sửa sai và chạy qua với code đúng.
- Toàn bộ test backend trên máy: 2735 qua; 11 test sao lưu và 1 test xem trước trang không chạy được vì máy thiếu Docker và Caddy, trên `main` cũng vậy.
- ruff, mypy: sạch. CI trên nhánh (chạy tay): tất cả đều xanh.

## Trả lời thầy
- Phần này làm gì: giữ cho các giới hạn như thời gian giữ hàng, tiền cọc, điểm thưởng, hạn trả hàng và giờ xưởng không bị đổi nhầm mà không ai biết.
- Dữ liệu đi từ đâu tới đâu: test gửi yêu cầu như khách và nhân viên tới máy chủ, máy chủ ghi vào cơ sở dữ liệu thử, test đọc lại kết quả.
- Nếu lỗi thì sao: khi ai đó sửa sai một quy tắc đã có test, CI đỏ và tên test nói quy tắc nào bị sai.

## Trước khi xin duyệt
- [ ] Đã chạy kiểm tra trên máy mình trước khi chuyển PR khỏi dạng nháp
- [ ] CI xanh
- [ ] Đã xem ở tiếng Việt và tiếng Anh, trên máy tính và điện thoại (không có giao diện)
- [ ] Không có khóa, mật khẩu hay file môi trường
- [ ] Tôi giải thích được mọi dòng trong PR này
