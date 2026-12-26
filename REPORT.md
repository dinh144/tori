PARTIAL

# Is the shop still fast when it is full?

Mostly not before, mostly yes now. Revenue is the exception: its report still takes 0.6 to 1.3 s, and the 6-month view did not get clearly faster.

- Branch: `claude/full-shop-0104`, from `main` at `dd418bcc`. No pull request, no merge, no deploy.
- Everything ran on a local stack: PostgreSQL 18.7 (the production version), API and built site. Nothing was sent to the live site.
- Data: 2,000 products (9,435 variants), 20,000 orders, 5,006 accounts, 50,000 change log rows, 10,000 reviews. The shop's own demo seeder made 400 orders; a script outside the repository multiplied them.
- 150 list, search and report requests were measured, plus the three large CSV exports. "Slow" means 300 ms or more, or one query per row above 150 ms.

## API, before and after

Median time in process, on a 4-core machine that also ran the database. Differences below about 30% are noise. The revenue report varies most (6 months: 0.9 to 1.8 s in both versions), so its rows come from 12 runs each, old and new in turn.

| Request | Time before | Time after | Queries before | Queries after |
| --- | ---: | ---: | ---: | ---: |
| Staff orders, first page (administrator) | 844 ms | 34 ms | 5 | 5 |
| Staff orders, first page (store staff) | 756 ms | 86 ms | 5 | 5 |
| Staff orders, search by phone | 974 ms | 26 ms | 5 | 5 |
| Staff orders, search by name | 1,031 ms | 47 ms | 5 | 5 |
| Staff orders, page 201 (store staff) | 1,842 ms | 197 ms | 5 | 5 |
| Accounts, search | 578 ms | 20 ms | 3 | 3 |
| Size rules | 1,597 ms | 37 ms | 1,192 | 5 |
| Trade-ins, quoted | 233 ms | 37 ms | 203 | 7 |
| Test ride bikes, no bike named | 2,055 ms (2.4 MB) | 115 ms (0.13 MB) | 2 | 2 |
| Staff products without a limit | 303 ms | 33 ms | 3 | 3 |
| Bike bench | 489 ms | 199 ms | 4 | 4 |
| Revenue report, 6 months | 1,102 ms | 1,286 ms (no clear change) | 6 | 6 |
| Revenue report, 12 weeks | 980 ms | 785 ms | 6 | 6 |
| Revenue report, 30 days | 1,004 ms | 603 ms | 6 | 6 |
| CSV export, orders (real server) | 7.5 s | 1.2 s | 3 | 3 |
| CSV export, stock (real server) | 6.9 s | 0.3 s | 3 | 3 |
| CSV export, products (real server) | 3.4 s | 0.2 s | 3 | 3 |

Not slow and not changed: product lists and search (about 45 to 300 ms), reviews (under 60 ms), change log (under 60 ms), returns, warranty, stock, calendars.

One request got slower: the "payment to check" order filter for administrators, 38 to 99 ms.

## What EXPLAIN ANALYZE showed

| Query | Before | After |
| --- | --- | --- |
| Order list | Read all 20,000 orders and unpacked each JSON snapshot to sort by date: 909 ms | Index scan that stops after the page |
| Order search | Sequential scan, 19,999 rows removed by the filter: 856 ms | Five bitmap scans of one trigram index: 1 ms |
| Revenue, sales part | Unpacked every snapshot up to three times: 687 ms | Once per order: 329 ms |

## Customer pages on a slow phone

Moto G4 profile, 1.6 Mbit/s, 150 ms delay, CPU slowed four times, full shop, median of three runs. "First product" is when the first real product shows in the list.

| Page | First product before | First product after | Main thread blocked before | Main thread blocked after | Largest paint before | Largest paint after | Layout shift after | Script |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Home | – | – | 1.7 s | 1.5 s | 6.2 s | 6.5 s | 0.006 | 402 KB |
| Bikes | 10.2 s | 4.9 s | 5.6 s | 2.8 s | 5.3 s | 5.4 s | 0.001 | 351 KB |
| Parts and tools | 7.9 s | 5.0 s | 4.2 s | 1.5 s | 3.6 s* | 5.1 s | 0 | 353 KB |
| Search "xe" | 16.8 s | 5.4 s | 9.1 s | 2.0 s | 3.6 s* | 5.9 s | 0.001 | 354 KB |
| Bike page | – | – | 3.8 s | 3.7 s | 5.3 s | 5.4 s | 0.009 | 567 KB |
| Accessory page | – | – | 0.8 s | 0.8 s | 4.5 s | 4.4 s | 0.008 | 355 KB |
| Cart | – | – | 0.6 s | 0.7 s | 3.3 s | 3.4 s | 0 | 351 KB |
| Test ride | 9.6 s** | 4.9 s** | 0.4 s | 0.8 s | 4.1 s | 4.8 s | 0 | 386 KB |
| Bench | – | – | 1.3 s | 1.3 s | 4.3 s | 4.4 s | **0.118** | 358 KB |
| Stores | – | – | 0.8 s | 0.6 s | 4.5 s | 4.3 s | 0 | 402 KB |

\* Largest paint did not improve, and on these two pages it reads worse. Before, it named only the heading: the products came many seconds later and were not counted.
\*\* Until the bike can be chosen, timed separately.

Script size is compressed and did not change.

## Changes

1. **Migration `f_full_shop_indexes`**, after `f_staff_invites`: an index for the order list by date (with a small function that reads the date) and one trigram index for order search. Account search by name uses it too. Upgrade, downgrade and `alembic check` are clean, with one head. The whole upgrade command took 6 s with 20,000 orders; the order table cannot be written while the indexes are built.
2. **One query per row** removed from size rules and trade-ins.
3. **Unlimited lists:** staff products send at most 100 when no limit is asked for. Test rides send at most 500 when no bike is named, and the page then links to all bikes. Today's shop is below both limits.
4. **Product pages:** the first 100 products show as soon as they arrive, the rest is loaded in pages of 500 instead of 100, and tiles are drawn 100 at a time with a "Show more" button. The public product lists therefore accept `limit` up to 500. With today's 84 products nothing looks different.
5. **Less work per row:** CSV exports send 1,000 rows at a time, the revenue report unpacks each order once, the bench no longer reads products it cannot place.

No new library and no cache. Old and new code gave the same answers to 153 requests on the same data, apart from clock times, sessions, the bounded staff product list and the order of equal rows in the test ride list.

## Checks

| Check | Result |
| --- | --- |
| Backend suite, local | 2,699 passed, 2 failed. The two failures came from how the run was started (the shell ignored two signals); both pass when run normally |
| Backend job on CI, final commit | passed |
| ruff, mypy, type check, unit tests | passed |
| Browser tests for the changed pages, local | 94 passed |
| CI run [51937063523](https://github.com/dinh144/tori/actions/runs/51937063523) | all required jobs passed (`ci-ok` green). One browser job failed at first and passed on a single re-run; see open point 2 |

New tests cover the query counts, the two limits, that the order list and search really use their indexes, that an export keeps every row, and the stepwise product list. No existing test was changed.

## Open points

1. **Revenue report** still takes 0.6 to 1.3 s and grows with the number of orders. Its sales step is twice as fast, but over 6 months the rest of the query hides that. A real fix stores the payment time and fees in columns.
2. **An existing browser test can fail at random:** "staff cannot see or access new admin catalogue and fit pages". It does not mock `/api/admin/payment-reviews`, and fails when that answer arrives in time. Waiting for the answer makes it fail every time with the `main` site build too. Not changed here.
3. **Largest paint is 3.4 to 6.5 s on every page**, also with a small shop. The cause is about 350 KB of script before anything shows, not the amount of data.
4. **Bench layout shift is 0.118**, just above the usual limit of 0.1: the summary box moves when the parts arrive. It was the same before.
5. **Test rides without a bike** list only the first 500 choices. A search on that page would be better for a large shop.
6. The workshop list still makes about two queries per row (105 for 50 rows, about 100 ms), below the limit used here.
7. A stock search for a single letter takes about 320 ms.
8. Home and cart still load the whole product list, now in 5 requests instead of 21.

## Nội dung PR (tiếng Việt)

**Tiêu đề:** Giữ cửa hàng nhanh khi có nhiều sản phẩm và đơn hàng

**Vì sao**

Đã thử trên máy với 2.000 sản phẩm, 20.000 đơn, 5.000 khách, 50.000 dòng nhật ký và 10.000 đánh giá. Danh sách đơn của nhân viên mất gần 1 giây, trang quy tắc chọn cỡ chạy 1.192 truy vấn, còn trên điện thoại chậm khách phải chờ 10 đến 17 giây mới thấy sản phẩm đầu tiên.

**Thay đổi**

- Thêm migration `f_full_shop_indexes`: chỉ mục cho danh sách đơn theo ngày và cho ô tìm đơn.
- Trang quy tắc chọn cỡ và thu cũ không còn chạy truy vấn cho từng dòng.
- Danh sách sản phẩm của nhân viên trả tối đa 100 dòng; danh sách xe để thử trả tối đa 500 dòng khi chưa chọn mẫu xe, kèm đường dẫn tới tất cả xe.
- Trang xe, phụ tùng và tìm kiếm hiện 100 sản phẩm đầu ngay khi có, phần còn lại mở bằng nút "Xem thêm".
- Xuất CSV, báo cáo doanh thu và trang lắp thử đồ làm ít việc hơn cho mỗi dòng. Riêng báo cáo doanh thu 6 tháng vẫn mất khoảng 1 giây.

**Kết quả**

| | Trước | Sau |
| --- | ---: | ---: |
| Danh sách đơn | 844 ms | 34 ms |
| Tìm đơn theo số điện thoại | 974 ms | 26 ms |
| Quy tắc chọn cỡ | 1.597 ms | 37 ms |
| Xuất CSV đơn hàng | 7,5 s | 1,2 s |
| Thấy xe đầu tiên trên điện thoại chậm | 10,2 s | 4,9 s |
| Thấy kết quả tìm kiếm đầu tiên trên điện thoại chậm | 16,8 s | 5,4 s |

**Lưu ý khi đưa lên**

- Có migration: sao lưu trước như mọi lần. Trong vài giây tạo chỉ mục, cửa hàng không ghi được đơn mới.
- Với 84 sản phẩm hiện nay, giao diện không đổi.

**Đã kiểm tra**

Test backend, ruff, mypy, kiểm tra kiểu, unit test và test trình duyệt của các trang có thay đổi. Migration nâng, hạ và `alembic check` đều sạch.
