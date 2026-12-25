DONE
Verdict: merge **yes** for `claude/counter-fixes` (tip 613c1b07); **no** for `claude/counter-sales` as it was.

# N18: independent review of counter sales

Reviewed: `origin/claude/counter-sales` (9fb0bd64) against `main` (45e32550), diff read before the N15 report.
Repaired on `claude/counter-fixes`: counter-sales, `main` merged in without conflicts, then four commits.

## Faults found and repaired, each with a test seen red first
| # | Fault | Commit |
| --- | --- | --- |
| 1 | **Lost sale.** Two tabs of one login shared the key of one cart. The second customer paid, the page said "Sale recorded", and nothing was recorded: stock and cash wrong. The tabs now follow one cart. | c59f94ca |
| 2 | **Wrong quantity.** A scan while the quantity box had the focus changed the quantity (3 became 9) and did not add the item. | c59f94ca |
| 3 | **Bar code as cash.** A scan in "Cash received" wrote the code there (EAN-8: 96.385.074 ₫), and in "Cash at the start" it opened the shift with 1 ₫. | c59f94ca, 91e1b01d |
| 4 | **Lost scan.** Right after a sale the focus is on its heading, so the next customer's first scan went nowhere. | c59f94ca |
| 5 | **"Added" when it was not.** The 11th piece, or the 11th different item, was announced as added but left out, so it would leave unpaid. Now a warning names it. | c59f94ca |
| 6 | **Receipt after an exchange** listed the old and the new item, so its lines added up to twice the total. It now prints what was paid for. | 8404d4c7 |
| 7 | After a price change the cart lines kept the old price beside the new total. | c59f94ca |
| 8 | An ended login was reported as "check what you entered" or "no connection". | 613c1b07 |

Texts only: README had the counter section in the middle of the stock section; DEPLOY.md said nothing about rolling back past this feature.

2 to 4 are one change (`use-scans.ts`): keys less than 50 ms apart, six or more, then Enter, are a scan wherever the
focus is. The field gets its old value back. A scan during the cash question closes it, because the sum is another one.

## Attacked on Postgres 18.7 and held
- Last item: two clerks; and a web cash order against the desk, six rounds, each side won three. Always one sale.
- Storm: 4 clerks selling 25 pieces while the shift was closed and opened about 26 times. 25 sales, each in exactly
  one count, and the sum of all counts is right. Two people opening a till at once: one shift.
- Same key twice, one after the other and together: one order. Also after the order was claimed. After the account
  was deleted the same key is refused, not sold again.
- Price changed while the sale waited: refused with the new total. Discount code ended: refused; one code twice: 422.
- Return in the same shift, in the next shift, with no shift open, and piece by piece. Exchange, then return of the new
  item. Stock and expected cash were right each time.
- A clerk moved to another store is signed out; staff of another store get 404 on every desk route.
- Claimed by email: the customer sees the order, export holds it, deletion leaves no trace of name or email in any
  text column of the database.
- Revenue per day and store: read and covered by the branch's own test.
- Release before this one (`main` 45e32550) on the new schema with counter orders and an exchange: orders, warranty,
  revenue, audit log, queue, calendar, CSV and stock pages all answer. It needs no stop in `rollback.sh`.
  Migration down is refused while counts or bar codes exist.

## What was run
| Check | Result |
| --- | --- |
| Backend suite, 4 workers, on 91e1b01d (613c1b07 changes only the page and its test) | 2221 passed |
| ruff, format, mypy; `pnpm build`; unit tests | clean; clean; 41 passed |
| Alembic | one head; upgrade, check, down one step, up again |
| Browser suite without the 3D group, 1440 and 390 px, on 613c1b07 | 929 passed, 13 skipped |
| Desk walk by script: keyboard only, and scans with 5 to 15 ms between keys; vi at 1440, en at 390 | clean after the repairs |

## Open: for the owner
1. **Migration order.** `f_bank_transfer` (vietqr), `f_deposit` and `f_category_names` (ideas-main, train-main-2,
   release-1226) also follow `f_review_samples`. Whoever joins later must move its migration behind the others.
2. `dinh144/release-1226` conflicts with this branch in `account_export.py`, `staff_desk.py` and `staff-orders.tsx`.
3. `claude/desktop-app` holds the unrepaired counter page; it should take these commits.
4. Cash paid or taken while no shift is open is in no count (N15 says so too). The next opening count covers it.
5. A scan while a payment is being recorded is not added; the page names the code and asks for it again.
6. A scanner slower than 50 ms a key still types into the focused field. Codes under 6 characters need the search field.

## Not checked
- A real scanner, a receipt printer, a Vietnamese input method that is switched on while scanning.
- The 3D browser group (no 3D code was touched), CI, and the live site. `deploy.sh` and `rollback.sh` were read, not run.
- The browser was Chromium 1243, not the version that the project pins.
