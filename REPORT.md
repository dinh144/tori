PARTIAL

# Cart: change size or colour, save for later (issue #58, 26/12)

Branch **`claude/cart-0104`**, from `main` at dd418bcc. No pull request, not merged, not deployed. No migration, no new library.

## What was there
- The cart could change a quantity and remove a line. It could not change a version or put a line aside.
- There are no favourites, on `main` or on the branches looked at (back-in-stock, next, ideas, cart add-ons), so there was nothing to reuse. The saved list lives in the browser, as "Recently viewed" already does.

## Changes
| Part | Now |
| --- | --- |
| Change size or colour | On the cart page each line has "Đổi cỡ, màu". It lists every version with its price and stock; the cart changes only after the button "Đổi". Price, stock, pickup-only note, delivery line and subtotal come from the new version. |
| Version already in the cart | The two lines join. The page says so first. Above 10 of one version, or above the stock, the change is refused with the reason and nothing is lost. |
| API | New `PUT /api/cart/lines/{sku}/variant`: one step, so a full cart of 10 lines can still change a line. Same revision check as the other cart edits. |
| Fit warning | The shop judges fit by product, not by size, so the warning stays correct and stays visible after a change. No new rule was needed. |
| Save for later | "Để dành" moves a line to a list below the cart, "Chuyển vào giỏ" moves it back. It is in no total and no count and holds no stock. |
| Honest list | Price and stock are asked for again on each visit: changed price with the old one, sold out, version no longer sold, or "could not check". If only a part is in stock, that part moves and the rest stays saved. |
| End of the list | Cleared by sign-out, by "done on this computer" and by a request to delete the account. The privacy page says so in both languages. |
| Page size | The cart page now loads as its own file, so the other pages got about 1 KB lighter. No limit in `budget.spec.ts` was changed. |

## Checks
| Check | Result |
| --- | --- |
| New tests before the change | Backend: 3 of 3 failed. Browser file `cart-change.spec.ts` on the build of `main`: all 12 cases failed at desktop size. The unit tests failed because their module did not exist |
| New tests now | 3 backend, 5 unit, 24 browser (12 cases, two window sizes): pass |
| ruff, ruff format, mypy, type check with `pnpm build` | pass |
| `pnpm test` | 183 passed |
| Backend suite here | 2692 passed, 11 failed and 1 error, all of them in tests that start Docker, which is not available here. On CI the whole backend job is green |
| Browser specs here | 672 passed, 16 skipped (cart, accessibility, budget, keyboard, words, account walk and others); checkout, address book and account 176 passed |
| Full CI on c12d4979 | [run 51935081946](https://github.com/dinh144/tori/actions/runs/51935081946): backend, frontend, API fuzz and all other browser tests green. Only the two privacy page screenshots are red, see the first open point |

## Open points
- **Two reference screenshots must be redrawn before the merge**: `privacy-desktop-linux.png` and `privacy-phone-linux.png`, because the privacy page has one more line. CI has drawn them in [run 51932663690](https://github.com/dinh144/tori/actions/runs/51932663690), but the network of this job may not download CI files, and a drawing made here differs from CI. Run `gh run download 51932663690 -p 'snapshots-*' -D <folder>`, look at the two files, copy them to `frontend/e2e/visual.spec.ts-snapshots/` and commit. They are kept for 3 days. Until then these two comparisons are red.
- The saved list is per browser, not per account. Following an account to another device needs a table and a migration.
- The two new buttons are on the cart page, not in the small cart tray, which links to that page.
- An item bought for one bike the customer already owns keeps its version and cannot be saved for later; its quantity was fixed before too.
- The Android app is unchanged: its cart calls answer as before, and it does not have the two functions yet.
- No product in the data has versions with different prices, or some with and some without a weight. Those cases are tested with made-up answers in the browser and with real rows in the backend tests.
- Not checked: real phones, screen readers, Safari, Firefox.

## Vietnamese PR text
**Đổi cỡ, màu ngay trong giỏ hàng và để dành mua sau**

- Mỗi món trong trang Giỏ hàng có nút "Đổi cỡ, màu": xem giá và tồn kho của từng phiên bản rồi mới đổi. Giá, tồn kho, ghi chú chỉ nhận tại cửa hàng và tạm tính theo phiên bản mới.
- Đổi sang phiên bản đã có trong giỏ thì hai dòng gộp thành một. Quá 10 món hoặc quá tồn kho thì trang báo lý do và giữ nguyên giỏ.
- Nút "Để dành" chuyển món ra danh sách riêng dưới giỏ, "Chuyển vào giỏ" đưa món trở lại. Món để dành không giữ hàng, không tính vào tổng tiền.
- Danh sách để dành báo rõ khi giá đã đổi, hết hàng hoặc không còn bán. Danh sách chỉ lưu trên trình duyệt và bị xóa khi đăng xuất; trang Quyền riêng tư đã ghi điều này.

Có API mới `PUT /api/cart/lines/{sku}/variant`, không đổi cơ sở dữ liệu, không thêm thư viện, không nới test, không tăng giới hạn trong `budget.spec.ts`. Test mới: `backend/tests/test_cart_change.py`, `frontend/e2e/cart-change.spec.ts`, `frontend/src/saved-for-later.test.ts`. Ảnh gốc của trang Quyền riêng tư cần được vẽ lại vì trang có thêm một dòng.
