DONE

**`claude/ideas-0102` holds the ideas branch (`175f72c5`) with today's `main` (`bf03a37b`) merged in, head `714f7df5`.** No pull request, no merge into `main`, no deployment. `cloud-report-n16` already held the finished VietQR report of 25 December, so this report has a branch of its own. There is no AGENTS.md or CLAUDE.md; I followed CONTRIBUTING.md and README.md.

## Decide before landing
1. **`TORI_DEMO_SHOP` is new and off by default.** The shop had no demo flag, so I added this one. While it is off, "Most popular" ignores orders **and page views** of the demo activity. You named only orders; I left out the views too, because the seed makes them from the same demo orders. Set it to `1` in `.env.prod` if the live site should show a filled "Most popular" at the presentation.
2. **Whether it lands before the feature freeze of 4 January** (risks below).

## Conflicts and answers
Eleven files, all in the frontend. The backend merged without a conflict.

| File | Answer |
| --- | --- |
| `accessibility.spec.ts` | Page list of the ideas branch: it is main's list plus forecast and price suggestions |
| `keyboard.spec.ts` | main's added test on the staff menu's focus, kept |
| `admin.tsx` | main's late loading and its account line that keeps its place; the new desk pages load late in the same way |
| `cart.tsx` | main's link to the cart after adding; the product name in the button's label from the ideas branch, only for suggested goods |
| `cash-choice.tsx` | Both: main leaves out the card when cards are off, the ideas branch adds bank transfer. The reason under it names the ways that are really open |
| `checkout.tsx` | Both, as above; main's "Order ID" |
| `customer-order.tsx` | Delivery range and offer points, with main's "Order ID" and tracking text |
| `main.tsx` | main: assistant and size finder load late. The ideas branch had moved the size finder back; main wins on loading speed |
| `privacy.tsx` | main's "order ID", plus the SePay sentence |
| `product-list.tsx` | main's single read of the list and typed prices, plus the popular sort |
| `staff-orders.tsx` | main's waiting for warranty requests and shared state names, plus the demo label and note |

## Merged cleanly but wrong, now fixed
- **Script sizes:** all six pages of `budget.spec` were over their limits, `/checkout` by 4 KB. The QR code, suggestions, next service, "My bikes" and the held refunds now load where they are shown. The checkout no longer carries the trade-in page. **No limit was changed.**
- **Cards off with bank transfer on:** guests were told to sign in and pay cash, although they could pay by transfer.
- **Price fields:** the counter's three cash fields, the lowest price and the offer's minimum order now use main's helper (`500k`, `1,5tr`). Before, the counter would have read `1,5` as 15 and `500k` as 500.
- **Two names for one thing:** the receipt said "Order number" (now "Order ID"); the delivery estimate said "demonstration delivery data" (now "demo data"). Shift dates are written like main's.
- **Two languages on one screen:** none found. Counter, price suggestions and forecast are now in `words.spec`, which checks both languages.

Main's older staff forms (services, delivery fees, rewards) still have plain number fields. They are like that on `main`, so I left them.

## The three open points
Each has a test that failed before the change and passes after it.

| Point | Change | Limit to know |
| --- | --- | --- |
| Demo orders in "Most popular" | Counted only with `TORI_DEMO_SHOP=1` | "Often bought with" in the cart still learns from demo orders and says so, as before |
| Undo of a price cut | "Applied prices" on `/admin/price-suggestions` gives back the exact old price; the change log records it | Only the last cut, and only while nobody set another price since. The goods then rest for 30 days, as after "Dismiss" |
| Scanner that pauses after its first or second key | The code stays whole | One or two letters typed by hand less than half a second before a scan are now read as part of the code. The page then says that the item was not found |

## Checks
| Check | Result |
| --- | --- |
| CI on `714f7df5`, [run 51869152182](https://github.com/dinh144/tori/actions/runs/51869152182), started by hand | All jobs passed |
| Backend suite, Postgres 18.7 | 2732 passed in CI |
| Browser tests, desktop and phone | 1674 passed, 28 skipped in CI; 101 and 547 on the changed pages here |
| Script limits (`budget.spec`) | Passed, limits unchanged |
| `pnpm build` (with the type check), `pnpm test` | Passed; 126 unit tests |
| Lint | ruff, ruff format and mypy clean. The frontend has no lint command |
| Migrations | Up, down one, up; from main's head up, back and up; `alembic check` clean |

The first CI run, on `e342f1ac`, failed only on the six script sizes named above. A full backend run here had one failure, `test_every_admin_write_records_a_change`: that test reads the source files, and I was editing them during the run. It passes on the finished code.

Migrations: one head, `f_bank_transfer`. The six new ones come after `f_role_reasons`, and no migration of `main` was changed.

## Risks of landing before the presentation
- **Size:** about 16,000 added lines and six migrations, with only days for fixes before the freeze on 4 January.
- **Going back is limited.** `deploy.sh --rollback` refuses once a point offer exists, or while bank transfer money is open. After counter sales, the older release cannot sell at the desk or close a shift.
- **Always visible after a deployment:** see "always on" below. These have no switch.
- **"Most popular" starts nearly empty** on the live shop without `TORI_DEMO_SHOP=1`.
- **CI gets slower:** the backend job of the ideas branch took about 15 minutes, against 10 on `main`. Its limit is 20.
- Not tried: a real scanner, a receipt printer, SePay itself, the live server and the Android tests.

**My advice:** land it only if there is a full day to try the counter and the checkout on the live site before 4 January. Otherwise land it after the presentation.

## Settings
| Feature | How it is switched on |
| --- | --- |
| Bank transfer | **Off by default.** On only when `TORI_BANK_BIN`, `TORI_BANK_NAME`, `TORI_BANK_ACCOUNT`, `TORI_BANK_HOLDER` and `SEPAY_WEBHOOK_SECRET` (16 characters or more) are all set, and the account is a SePay test account (`SBSEPAY` and 12 characters). `SEPAY_API_TOKEN` is optional |
| Demo orders and views in "Most popular" | `TORI_DEMO_SHOP=1` |
| Price suggestions | An administrator saves the limits at `/admin/price-suggestions` |
| Point offers | Rewards are on, an administrator adds an offer at `/admin/rewards`, and the customer turns offers on in the account |
| "For you" on the home page, next service date, own bikes in the cart | The customer turns suggestions on in the account; off at first |
| Counter sales | Always on for staff at `/admin/counter`; a shift must be opened. `TORI_CASH_ENABLED` affects web orders only |
| Cart suggestions, popular sort, view counts, delivery range, sales forecast | Always on |

## Vietnamese PR text

```markdown
Closes #

## Đã đổi gì
- Nhân viên bán hàng tại quầy: mở ca, quét mã vạch, thu tiền mặt, in phiếu, đếm tiền cuối ca.
- Khách trả bằng chuyển khoản với mã VietQR (SePay chế độ thử). Mặc định tắt.
- Ưu đãi điểm và gợi ý riêng cho từng khách, chỉ khi khách tự bật trong tài khoản.
- Giỏ hàng gợi ý đồ mua thêm; danh sách có cách sắp xếp "Phổ biến nhất" theo lượt xem và đơn đã trả tiền.
- Trang sản phẩm và đơn hàng hiện khoảng ngày giao dự kiến.
- Quản trị viên xem dự báo bán hàng và gợi ý giảm giá hàng bán chậm. Giá đã áp dụng hoàn tác được.
- Đơn và lượt xem demo chỉ tính vào "Phổ biến nhất" khi đặt `TORI_DEMO_SHOP=1`.
- Sáu migration mới, chạy sau `f_role_reasons`.

## Đã thử thế nào
- CI xanh trên nhánh `claude/ideas-0102` (chạy tay, run 51869152182).
- Backend: 2732 test đạt. Trình duyệt, máy tính và điện thoại: 1674 test đạt, 28 test bỏ qua. Unit test frontend: 126 test đạt.
- `ruff`, `mypy` và `pnpm build` sạch. Migration chạy lên, xuống một bước, rồi lên lại.
- Chưa thử với máy quét thật, máy in phiếu thật và SePay.

## Trả lời thầy
- Phần này làm gì: thêm bán tại quầy, chuyển khoản, ưu đãi điểm và các gợi ý cho khách và quản trị viên.
- Dữ liệu đi từ đâu tới đâu: trang web gọi API FastAPI, API ghi vào Postgres. Đơn tại quầy dùng chung bảng đơn hàng với đơn trên web. SePay báo tiền về qua webhook có chữ ký.
- Nếu lỗi thì sao: mất mạng thì quầy giữ giỏ hàng và không thu tiền. Tiền chuyển khoản sai số tiền, sai nội dung hoặc trễ không trả cho đơn nào, mà chờ nhân viên trả lại.

## Trước khi xin duyệt
- [ ] Đã chạy kiểm tra trên máy mình trước khi chuyển PR khỏi dạng nháp
- [ ] CI xanh
- [ ] Đã xem ở tiếng Việt và tiếng Anh, trên máy tính và điện thoại (nếu có giao diện)
- [ ] Không có khóa, mật khẩu hay file môi trường
- [ ] Tôi giải thích được mọi dòng trong PR này
```
