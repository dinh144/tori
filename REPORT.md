PARTIAL

# Member pull requests brought up to main (26/12/2026)

Main was `bf03a37`. Nothing was merged into main, deployed, closed or commented on.

| PR | Merge commit | Pushed to | Conflicts | Local checks | Verdict |
| --- | --- | --- | --- | --- | --- |
| #141 | `058f6e2` | member's branch | 2 files | page weight fails | **not ready**: page weight is 1 KB over |
| #156 | `04a1c96` | `claude/update-pr-156` | none, 1 migration moved | page weight fails | **not ready**: page weight and two small fixes |
| #154 | `03da091` | member's branch | 6 files, 1 migration moved | page weight fails | **not ready**: page weight, and three "Cần sửa" points of the last review are still open |
| #157 | `5db988e` | `claude/update-pr-157` | 5 files, 1 migration moved | page weight and pictures fail | **not ready**: page weight and two pictures |
| #165 | `be30f0c` | `claude/update-pr-165` | none | page weight fails | **not ready**: page weight, and the mail link fails on another device |

## What the owner needs to do

1. **#156, #157 and #165 come from the fork `NguyenMTue/tori`.** This session can only write to `dinh144/tori`, so I did not try to push to the fork. The merges are on `claude/update-pr-<number>`. The member takes one over on their own branch, as a fast-forward:

   ```sh
   git pull --ff-only https://github.com/dinh144/tori.git claude/update-pr-156
   git push
   ```

2. **Merge the three pull requests with a migration one at a time.** #156 (`f_brands_tags`), #154 (`f_customer_addresses`) and #157 (`f_product_videos`) each now follow main's head `f_role_reasons`. After one of them is in main, change `down_revision` of the next one to the new head, or `alembic upgrade head` finds two heads.
3. #141 and #157 both change `product-list.tsx`, #156 and #157 both change `catalogue.py`, and #154, #157 and #165 all change `account.tsx`. Expect small conflicts after each merge.

4. **Decide about the page weight.** Main has a newer test, `frontend/e2e/budget.spec.ts`, which main itself passes with almost no room left. Every one of the five goes over it once merged with main. The test asks to load the code later, or to raise the number in the same change and say why. I did not change any number.

   | PR | Page | Limit (KB) | Now (KB) |
   | --- | --- | --- | --- |
   | #141 | order | 339 | 340 |
   | #156 | `/admin/orders` | 420 | 427 |
   | #154 | `/checkout` | 361 | 364 |
   | #157 | `/`, Sirrus page, `/checkout`, order, `/admin/orders` | 340, 482, 361, 339, 420 | 341, 483, 363, 342, 421 |
   | #165 | order | 339 | 340 |

   The numbers add up as the pull requests go in, so measure again after each merge.
5. **Fix one test on main.** `test_handover_guards.py::test_a_service_is_recorded_only_with_its_own_finished_visit` leaves a booking at the Hanoi store. If `test_public_stock.py` runs after it in the same worker, `test_stores_tell_their_place_and_the_hours_of_a_week` fails. I reproduced this on plain main. It turned #165 red twice and can hit any pull request.

## How the checks were run

- Backend: Python 3.12 and PostgreSQL 18.7, as in CI: `ruff check`, `ruff format --check`, `mypy tori tests migrations`, `alembic upgrade head`, `check`, `downgrade base`, `upgrade head`, then pytest.
- Frontend: `pnpm build` (includes `tsc`) and `pnpm test`. **There is no `pnpm lint`**: `package.json` has no lint script, so nothing was linted beyond `tsc`. Node was 22 here; the project asks for 24, which CI uses.
- Browser: Playwright on desktop and phone with the Chromium already installed here, which is older than the one the project pins.
- The full backend suite ran only for #141. The first round of browser tests left out `budget.spec.ts`; CI showed the failure, and I then ran it on main and on all five. By then #141 and #154 were already pushed. The other four pull requests ran the backend suites their change touches plus shared ones (mobile contract, query counts, deploy, races, public stock).
- `visual.spec.ts` cannot be compared here: its pictures need CI's fonts.

---

## #141 Sort by price and empty result (tranhien1908)

**Merged:** main into `tranhien1908/sap-xep-san-pham`, pushed normally as `058f6e2`. The branch was 689 commits behind.

**Conflicts**
- `backend/tori/catalogue.py`: kept the member's price ordering and main's smaller `source` object.
- `frontend/src/product-list.tsx`: kept sorting, the "Đang lọc theo" line and the empty section. Also kept main's "Xem tất cả", "Hỏi trợ lý AI", FAQ link, sentence "Bỏ bớt bộ lọc…" and price drafts. This settles the "[Cần sửa]" of the last review: the old words are back, so main's tests did not have to change.
- Side effect: the empty list now has both "Xem tất cả" and "Xóa bộ lọc", which do the same thing. Both have tests waiting for them.

**Checks:** ruff, format, mypy, migrations passed. Full pytest: 2454 passed. `pnpm build` passed, `pnpm test` 118 passed. Browser (faq, states, gear, loading, and the sort, filter and photo tests of shop): 146 passed, 2 skipped.

**CI:** before, `e2e 2` and `e2e 4` were red. The tests that failed (`states.spec.ts`, and `loading.spec.ts` on `/bikes`) pass here now. After the merge: everything passes except `budget.spec.ts` (page weight), so `ci-ok` is red.

**Review findings** (none about money, stock or permissions)
- `frontend/src/product-list.tsx:177`: "Xóa bộ lọc" also clears the sort order, raised in both earlier reviews. Fix: drop `sort: ""` from `clear`, and count `filters` instead of `active` at lines 235, 244 and 253. The member's own test at the end of `shop.spec.ts` expects `sort=` to disappear, so change it too.
- `frontend/src/product-list.tsx:269`: the status is added together with its text, so some screen readers skip it. Fix: put the sentence in the `<p role="status">` at line 251.
- `frontend/src/product-list.tsx:214`, `frontend/src/shop.css:99-101`: own `select` and radii. Fix: `NativeSelect` and `var(--radius)`.
- Missing test: sorting a list that joins two spellings of one size.

**Review text**

> Cảm ơn bạn! Phần sắp xếp làm chắc: giá bằng nhau vẫn đúng thứ tự khi sang trang và có test đầy đủ.
>
> Mình đã gộp `main` mới nhất vào nhánh, bạn nhớ `git pull` trước khi sửa. Mình giữ lại câu "Bỏ bớt bộ lọc…" và nút "Xem tất cả" của `main`, nên các test từng đỏ đã qua khi chạy trên máy.
>
> Góp ý nhỏ, không chặn việc gộp:
> 1. "Xóa bộ lọc" đang xóa luôn cách sắp xếp khách vừa chọn (`product-list.tsx:177`). Nên giữ lại `sort` và sửa test đi kèm.
> 2. Khi danh sách trống có hai nút làm cùng một việc: "Xem tất cả" và "Xóa bộ lọc". Bạn chọn giữ một nút nhé.
> 3. Câu "Không có xe phù hợp" nên nằm trong dòng `role="status"` có sẵn (`product-list.tsx:251`) để trình đọc màn hình đọc được.
> 4. Dùng `NativeSelect` và `var(--radius)` cho đồng bộ.
>
> CI còn đỏ một chỗ, cần xử lý trước khi gộp: **[Cần sửa]** `budget.spec.ts` báo trang đơn hàng tải 340 KB, mức cho phép là 339 KB. Bạn nâng số đó trong PR và ghi lý do, hoặc bớt code tải lúc đầu.

---

## #156 Brands, tags, size rules, 3D hotspots, fit evidence (NguyenMTue)

**Merged:** main into the head commit, `04a1c96` on `claude/update-pr-156`. The branch was 167 commits behind.

**Conflicts:** none in the text. The migrations did branch: `f_brands_tags` and main's `f_role_reasons` both followed `f_deposit`. The member's now follows `f_role_reasons`.

**Checks:** ruff, format, mypy, migrations (one head, up, check, down, up) passed. pytest (admin, catalogue, fit, contract and shared suites): 145 passed. `pnpm build` passed, `pnpm test` 129 passed. Browser: 52 passed (the new screens, categories, audit, staff desk).

**CI:** green on the old head `129fb7c`. After the merge ([run](https://github.com/dinh144/tori/actions/runs/51870625860)): red on `budget.spec.ts`, and once on `walk-fixes.spec.ts:8` (size finder, desktop). The second one passed 10 of 10 times here, on this branch and on main, so its cause is not known. Watch it on the next run.

**Review findings** (every new admin route asks for an administrator, and every write checks the origin)
- `frontend/src/admin-fit-evidence.tsx:193`: only the first 50 records are shown, without a word that there are more. An older record cannot be withdrawn unless a search finds it. Fix: send `offset` and add a "Xem thêm" button.
- `frontend/src/admin-size-rules.tsx:38`: every new row starts with Giant's US address, "v1" and region "VN", also for a Trek or a Brompton. One click stores a wrong source. Fix: leave the source and version empty.
- `backend/tori/admin_catalogue_fit.py:633` and `:1050`: size rules and hotspots have no revision check, so the second of two people overwrites the first without a warning. Brands and tags do have one. Fix: send `revision` and answer 409.
- `backend/tori/fit.py:90`: the page `/fit` still answers from the built-in charts, while the product page uses the saved rules. The two can recommend different sizes. Fix: let `/fit` read the saved rules, or say this limit in the pull request.
- `backend/tori/catalogue.py:546`: a retired brand is hidden, but its name still goes out inside `provenance`. Fix: leave `brand` out of it when `brand_code` is set.
- `backend/tori/admin_catalogue_fit.py:769`: a new hotspot counts as reviewed unless someone unticks it. Fix: default `reviewed` to false.
- Missing tests: more than 50 evidence records, and two people saving one size chart.

**Review text**

> Cảm ơn bạn, ba điểm cần sửa lần trước đã xử lý gọn, phân quyền chắc và test kỹ.
>
> Mình đã gộp `main` mới nhất và cho migration của bạn đi sau `f_role_reasons`. Bản gộp nằm ở nhánh `claude/update-pr-156` của repo chính. Bạn lấy về bằng `git pull --ff-only https://github.com/dinh144/tori.git claude/update-pr-156` rồi `git push` nhé.
>
> Nhờ bạn sửa giúp:
> 1. **[Cần sửa]** Trang bằng chứng chỉ hiện 50 dòng đầu mà không báo còn nữa (`admin-fit-evidence.tsx:193`). Bạn thêm nút "Xem thêm".
> 2. **[Cần sửa]** Bảng cỡ điền sẵn nguồn là trang Giant Mỹ cho mọi hãng (`admin-size-rules.tsx:38`). Bạn để trống để người nhập tự điền.
> 3. [Góp ý] Hai người cùng sửa bảng cỡ hoặc điểm bấm thì người lưu sau ghi đè. Nên kiểm tra `revision` như phần thương hiệu.
> 4. [Góp ý] Trang `/fit` vẫn dùng bảng cỡ cũ, nên có thể gợi ý khác trang sản phẩm.
>
> 5. **[Cần sửa]** `budget.spec.ts` báo `/admin/orders` tải 427 KB, mức cho phép là 420 KB. Bạn tải bốn trang quản trị mới bằng `lazy` khi mở tới.
>
> Ba mục cần sửa xong và CI xanh là mình gộp.

---

## #154 Address book (NguyenMTue)

**Merged:** main into `NguyenMTue/address-book`, pushed normally as `03da091`. The branch was 613 commits behind.

**Conflicts**
- `account_deletion.py`, `account_export.py`, `account.css`, `account.tsx`: both sides kept.
- `checkout.tsx`: kept the address picker, main's trade-in texts and main's "still loading" state of the province list. Main now asks member-only addresses only when the visitor is signed in, so the address lookup sits behind the same check.
- `motion.spec.ts`: took main's stricter version, which allows no 401 at all. It passes because of the point above.
- `address-book.spec.ts`: one line added so that its pretend customer counts as signed in. Without it the picker never appears.
- `f_customer_addresses` followed `f_service_active`; it now follows `f_role_reasons`.

**Checks:** ruff, format, mypy, migrations passed. pytest (address book, account, export, deletion, checkout and shared suites): 241 passed. `pnpm build` passed, `pnpm test` 120 passed. Browser (address book, motion, checkout, account, security): 146 passed.

**CI:** green on the old head `b2ad642`. After the merge: everything passes except `budget.spec.ts` (page weight), so `ci-ok` is red.

**Review findings** (accounts are kept apart, and orders already placed do not change)
- `backend/tori/account_export.py:402`: the download leaves out recipient, phone, label and the default mark of a saved address. Incomplete personal data. Fix: a separate `address_book` list with every field, and a test.
- `frontend/src/privacy.tsx`: the list of kept data does not name the address book, in vi or en. Fix: one line in each language, then redraw the pictures of that page.
- `frontend/src/checkout.tsx:336`: if the province is no longer served, or the list has not loaded yet, the ward is dropped but the page still says that the address was filled in. `account-addresses.tsx:148` then shows a raw code such as `da-nang`. Fix: keep `chosen.ward`, take names from the full list, and switch the button off with a reason.
- `frontend/src/checkout.tsx:90` and `:108`: `savedAddresses` is not used.
- Missing tests: an address in an area that is no longer served, and `/account/addresses` in `accessibility.spec.ts`.

**Review text**

> Cảm ơn bạn, sổ địa chỉ làm gọn và tách đúng theo từng tài khoản.
>
> Mình đã gộp `main` mới nhất vào nhánh, bạn nhớ `git pull` trước khi sửa. Migration giờ đi sau `f_role_reasons`. `main` chỉ hỏi dữ liệu thành viên khi khách đã đăng nhập, nên mình đặt phần lấy địa chỉ theo đúng cách đó và thêm một dòng giả lập trong `address-book.spec.ts`.
>
> Ba điểm lần trước vẫn còn, nhờ bạn sửa nốt:
> 1. **[Cần sửa]** Bản tải dữ liệu còn thiếu người nhận, số điện thoại và tên gợi nhớ (`account_export.py:402`).
> 2. **[Cần sửa]** Trang Quyền riêng tư chưa nhắc tới sổ địa chỉ, cả tiếng Việt và tiếng Anh.
> 3. **[Cần sửa]** Địa chỉ ở nơi không còn giao thì mất phường mà trang vẫn báo đã điền (`checkout.tsx:336`).
>
> 4. **[Cần sửa]** `budget.spec.ts` báo trang thanh toán tải 364 KB, mức cho phép là 361 KB. Bạn tách phần dùng chung khỏi trang sổ địa chỉ, để trang thanh toán không tải cả trang đó.
>
> Sửa xong và CI xanh là mình gộp.

---

## #157 Similar models, recently viewed, print slip, official video (NguyenMTue)

**Merged:** main into the head commit, on `claude/update-pr-157`. The branch was 201 commits behind.

**Conflicts**
- `account-security.tsx`: main's trade-in check when asking for deletion, then the member's clearing of "Vừa xem".
- `customer-order.tsx`: both imports.
- `media.tsx`: the member's video together with main's separately loaded large photo and faster 3D.
- The two pictures of the privacy page changed on both sides. CI has redrawn them, but this session's network blocks GitHub's file storage, so I could not fetch them. The branch holds main's pictures, and `visual.spec.ts` fails on `/privacy` until they are replaced: `gh run download 51870623815 -p 'snapshots-*' -D <folder>`, then copy `privacy-desktop-linux.png` and `privacy-phone-linux.png` into `frontend/e2e/visual.spec.ts-snapshots/`
- `f_product_videos` followed `f_deposit`; it now follows `f_role_reasons`.

**Two breaks that git did not report**
- `catalogue.py`: `price_converted` now takes the source record instead of the product. The new list of similar models passed the product. Fixed.
- `media.tsx` imported `home.tsx`, which needs a browser, and this broke main's new `format-price.test.ts`. The setting for reduced motion is now read as main does it. Difference: a change of that setting while the page is open counts from the next redraw.

**Checks:** ruff, format, mypy, migrations passed. pytest (extras, catalogue, admin, Caddyfile, orders and shared suites): 102 passed. `pnpm build` passed, `pnpm test` 126 passed. Browser: 269 passed, 1 skipped (extras and print, orders, motion, photos, audit, loading, states, security, guest). Shop, photo and content policy: 83 passed, 1 skipped.

**CI:** green on the old head `87ddb18`. After the merge I only started a run that redraws the pictures ([run](https://github.com/dinh144/tori/actions/runs/51870623815)); it is always red by design. The full browser suite has not run on CI for this merge.

**Review findings** (video routes ask for an administrator, check the origin and accept only YouTube, Vimeo or own files)
- `frontend/src/staff-product-photos.tsx:311`: "Gỡ video" removes at once, without asking. Fix: the shared `ConfirmButton`.
- `frontend/src/media.tsx:220`: a blocked or deleted YouTube or Vimeo video does not reach the "không tải được" message, because an embedded frame reports no error. Fix: always show "Mở nguồn gốc" for these (it is there already) and do not promise the message in the pull request.
- `frontend/src/customer-order.tsx`: on paper the line amount is quantity times unit price without a label. Next to the total after discount it can look like the amount paid. Fix: print "đơn giá × số lượng, trước giảm giá".
- Missing test: printing an order with a discount.

**Review text**

> Cảm ơn bạn, mười điểm lần trước đã được xử lý và có test đi kèm.
>
> Mình đã gộp `main` mới nhất và sửa hai chỗ hỏng do `main` đổi (hàm `price_converted` và một import trong `media.tsx`). Migration giờ đi sau `f_role_reasons`. Bản gộp nằm ở nhánh `claude/update-pr-157` của repo chính. Bạn lấy về bằng `git pull --ff-only https://github.com/dinh144/tori.git claude/update-pr-157` rồi `git push` nhé.
>
> Góp ý nhỏ, không chặn việc gộp:
> 1. Nút "Gỡ video" nên hỏi lại trước khi xóa (`staff-product-photos.tsx:311`).
> 2. Trên phiếu in, số tiền từng dòng là giá trước giảm. Bạn ghi rõ để khách không nhầm với số đã trả.
> 3. Thêm một test in đơn có giảm giá.
>
> Hai việc cần xong trước khi gộp:
> - **[Cần sửa]** `budget.spec.ts` báo năm trang vượt mức từ 1 đến 3 KB. Bạn bớt code tải lúc đầu, hoặc nâng số trong PR và ghi lý do.
> - **[Cần sửa]** Hai ảnh chụp trang Quyền riêng tư cần thay bằng ảnh CI đã vẽ lại. Mình sẽ gửi bạn hai ảnh đó.

---

## #165 Test ride reminders and moving a ride (NguyenMTue)

**Merged:** main into the head commit, `be30f0c` on `claude/update-pr-165`. The branch was 167 commits behind.

**Conflicts:** none. No migration.

**Checks:** ruff, format, mypy, migrations passed. pytest (reminders, after-sale, mail, export, deletion, limits and shared suites): 278 passed. `pnpm build` passed, `pnpm test` 118 passed. Browser: 108 passed (test ride, after-sale, workshop, account).

**CI:** red on the old head `c49c3d7`, and red again after the merge, on `test_public_stock.py`. This is not the member's fault: see point 5 at the top. On the merged branch ([run](https://github.com/dinh144/tori/actions/runs/51870690336)) that test failed. `budget.spec.ts` fails here too, 340 KB against 339 KB. These are the only two failures of that run.

**Review findings** (stock is not touched, double booking is refused, and each customer sees only their own rides)
- `backend/tori/account_mail.py`, line 643, `test_ride_reminder_message`: the mail tells guests to open the link to view, move or cancel. A guest's booking opens only in the browser that made it, so on another device the page says that it was not found. Fix: say so in the mail for guests and give the store's contact, or send a one-time link as guest orders do.
- Moving a ride should have a sensible limit per booking, like booking one has. Details are best discussed privately.
- `frontend/src/account.tsx:268`: if the list cannot load, the section disappears as if there were no rides. Fix: show an error with a reload button.
- Rides booked before the release get no reminder, because the mail is only queued when booking or moving. Fix: mention it in the pull request, or queue them once.

**Review text**

> Cảm ơn bạn, phần nhắc lịch chặt chẽ: đổi hoặc hủy lịch thì thư cũ không gửi nữa, và test rất kỹ.
>
> Mình đã gộp `main` mới nhất, không có xung đột. Bản gộp nằm ở nhánh `claude/update-pr-165` của repo chính. Bạn lấy về bằng `git pull --ff-only https://github.com/dinh144/tori.git claude/update-pr-165` rồi `git push` nhé.
>
> Nhờ bạn sửa giúp:
> 1. **[Cần sửa]** `budget.spec.ts` báo trang đơn hàng tải 340 KB, mức cho phép là 339 KB. Bạn nâng số đó trong PR và ghi lý do, hoặc bớt code tải lúc đầu. Còn lỗi `test_public_stock.py` là do một test có sẵn trên `main`, mình sẽ sửa, bạn không cần làm gì.
> 2. **[Cần sửa]** Khách không có tài khoản mở liên kết trong thư trên máy khác sẽ không thấy lịch. Bạn ghi rõ trong thư hoặc gửi liên kết dùng một lần.
> 3. **[Cần sửa]** Nên có giới hạn số lần đổi lịch cho mỗi lịch hẹn. Mình sẽ nhắn riêng.
> 4. [Góp ý] Danh sách lịch thử xe tải lỗi thì nên báo lỗi, đừng ẩn đi (`account.tsx:268`).
> 5. [Góp ý] Lịch đặt trước khi có bản này sẽ không được nhắc, bạn ghi vào PR nhé.
>
> Sửa xong bạn nhắn mình xem lại.
