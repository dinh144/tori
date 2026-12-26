DONE

# Small gaps of search and filters

Branch `claude/small-gaps-0104`, seven commits on `origin/main` (`dd418bcc`). No pull request, no merge, no deploy, no force push.

All seven gaps were still open on main, so nothing was skipped.

## Changes

| # | Commit | What changed |
|---|---|---|
| 1 | `266fb405` | With a colour filter, a card shows the cut-out photo of that colour. Without such a photo the usual one stays. The list API has a new field `finishes`, filled only with a colour filter. |
| 2 | `fdd2d7d9` | A new search from the search page or a product list keeps the sort order and filters. The filter chips and "Xóa bộ lọc" still remove them. |
| 3 | `dbf0fb90` | The product edit form names the brand that was retired while the form was open. The form stays usable. |
| 4 | `e37c3f99` | `/riding-gear` reserves three filter rows while it loads. It reserved two. |
| 5 | `197a59f7` | The data export gives the brand's name for a bike's frame number, not the brand code. |
| 6 | `3a0ea7d6` | "Verified on" is empty for a bike without size rules. The form cannot be saved until a day is entered. |
| 7 | `c14c79f6` | Trade-in mails carry a request number, the first 8 characters of the request's id. The customer's list and the staff desk show the same number. Mails hold no text typed by the customer. |

## Checks

Each gap has a new or extended test that failed before the change and passes after it.

- CI run 51934842350, started by hand on `c14c79f6`: every job passed. Backend 2703 passed; browser 1787 passed, 0 failed, 0 flaky, 33 skipped. https://github.com/dinh144/tori/actions/runs/51934842350
- Local: ruff, mypy, type check and 178 unit tests passed.
- Local backend suite: 2700 passed, 3 failed. The three are backup tests that need PostgreSQL 18; the cloud machine has 16. They passed here on PostgreSQL 18.7.
- Local browser specs (filters, search, admin-products, admin-catalogue-fit, after-sale, loading, budget, walk-fixes, shop): 310 passed, 1 failed. The failure, "load photos from our own server only" on desktop, also happens here on unchanged main. It passed in CI.
- The limits in `budget.spec` are unchanged.

Existing tests that were edited:

- The trade-in mail tests expect the new line with the number.
- The size rule test now enters the day itself, and checks that it is saved.
- A trade-in browser test uses a full-length id so that the number can be checked.

## Open points

- Search: the bike type is dropped, because the search page has no such filter. A size is kept only together with a product group, as the search page itself offers sizes. Please confirm this is what you want.
- Photos uploaded by staff have no colour recorded, so an uploaded photo still comes first, as on the product page.
- `/riding-gear` still grows by one row at 1200 px (and at 1280 px in Vietnamese), and by two rows at 800 and 1024 px. `/bikes`, `/parts-tools` and `/search` also grow at 800 and 1024 px. This was measured before the change; only the reserved height of `/riding-gear` changed.
- If a tag or category is retired while the edit form is open, the form still shows the general message. Only the brand was in the task.
- The saved API copy for the Android app was already behind main and was left alone. Its test passes.

## PR text (Vietnamese)

**Tiêu đề:** Sửa các điểm nhỏ của tìm kiếm, bộ lọc và trang quản lý

## Đã đổi gì

- Khi lọc theo màu, thẻ sản phẩm hiện ảnh đúng màu đó nếu có. Không có thì giữ ảnh thường dùng.
- Tìm từ khóa mới vẫn giữ cách sắp xếp và bộ lọc đã chọn. Vẫn bỏ được từng bộ lọc hoặc xóa tất cả.
- Trang sửa sản phẩm nêu tên thương hiệu vừa ngừng dùng thay vì báo lỗi chung.
- Trang Đồ đi xe chừa đủ ba hàng bộ lọc khi đang tải ở màn hình rộng, nên trang không còn bị nhảy.
- Tệp dữ liệu cá nhân ghi tên thương hiệu thay vì mã.
- Biểu mẫu quy tắc chọn cỡ không tự điền ngày hôm nay vào "Ngày xác minh".
- Thư trả lời thu cũ đổi mới có số yêu cầu. Trang tài khoản và trang nhân viên hiện cùng số đó. Thư không chứa nội dung khách tự nhập.

## Đã thử thế nào

CI đạt toàn bộ: 2703 kiểm thử backend, 1787 kiểm thử trình duyệt. Mỗi điểm sửa có kiểm thử không đạt trước khi sửa và đạt sau khi sửa.

Cần xem khi duyệt: khi tìm kiếm từ trang danh sách, loại xe không được giữ lại; cỡ chỉ được giữ khi đã chọn nhóm sản phẩm.

## Trả lời thầy

- Phần này làm gì: sửa bảy điểm nhỏ ở tìm kiếm, bộ lọc, trang quản lý, tệp dữ liệu cá nhân và thư thu cũ đổi mới.
- Dữ liệu đi từ đâu tới đâu: khi lọc màu, máy chủ gửi kèm tên màu của hãng để trang chọn ảnh. Bộ lọc nằm trong địa chỉ trang và đi theo sang trang tìm kiếm. Số yêu cầu lấy từ mã yêu cầu thu cũ.
- Nếu lỗi thì sao: không có ảnh đúng màu thì hiện ảnh thường dùng. Thương hiệu vừa ngừng dùng thì trang nêu tên và cho chọn lại. Yêu cầu thu cũ không còn thì thư vẫn gửi, không có số.

(Mục "Closes #" và "Trước khi xin duyệt" trong mẫu do người mở PR tự điền.)
