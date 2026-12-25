RUNNING (final suites still running, see "What was run")
Verdict: merge **yes** for `claude/counter-fixes`, once the final suites below are green; **no** for `claude/counter-sales` as it was.

# N18: independent review of counter sales

Reviewed: `origin/claude/counter-sales` (9fb0bd64) against `main` (45e32550), diff read before the N15 report.
Repaired on `claude/counter-fixes`: counter-sales, `main` merged in without conflicts, then three commits.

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

Small, without a test of their own: an ended login was reported as "check what you entered" or "no connection";
README had the counter section in the middle of the stock section; DEPLOY.md said nothing about rolling back past this feature.

2 to 4 are one change (`use-scans.ts`): keys less than 50 ms apart, six or more, then Enter, are a scan wherever the
focus is. The field gets its old value back. A scan during the cash question closes it, because the sum is another one.
