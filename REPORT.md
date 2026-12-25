DONE

# N12: coursework documents against the final code (branch `claude/bao-cao-final`)

**All claims were checked again and moved to the joined code. Two parts are new: 25 questions and a 10-minute demonstration.**
Documents only: against `175f72c5` nothing outside `docs/bao-cao` differs.

## Which code
The brief names `claude/train-2`. I took `dinh144/ideas-1231` (175f72c5) instead: it contains train-2 and its later repairs, N9 advised
against landing train-2 alone, and its CI is green. All line numbers belong to that commit. **`main` does not have the counter, bank
transfer, point offers, price suggestions, shopping suggestions or view counts yet.** If the class gets a `main` without them, remove
those sections. The two pull requests that are newer on `main` (169, 170) are not in: they conflict with ideas-1231 in 4 frontend files.

## What was wrong or old, now corrected
| Document | Correction |
| --- | --- |
| 1 | The Android app was called "read only, no sign-in"; it now has a cart, orders, returns, test rides. 190 routes are 255. Backups, rollback questions and background jobs were old. |
| 2 | 90 tables are 103, 51 migrations are 68. "One item belongs to one refund" is no longer true (deposit orders split it). |
| 3 | "The website has no cash" was old. "Nothing records that the old bike came in" was old. |
| 4 | 65 routes added, by section, with the line that checks the right. |
| 5 | New results. |
| 6 | "A refused refund must be closed with SQL" was old. Two points of the list of inconsistencies: one repaired in the meantime, one new. |
| `er.py` | One ER diagram would not have been drawn: Mermaid cannot read the type `double precision`. Found by rendering. |

## New
Cash, deposit and bank transfer, trade-in rules, simulated delivery with its map, held refunds, revenue, reviews, limits of the assistant,
counter sales (3.4, 3.6 to 3.13); `07-cau-hoi.md`; `08-kich-ban-10-phut.md`.

## What was run
| Check | Result |
| --- | --- |
| 1,147 `file:line` references | Every line exists. Moved by script; I read the claim and its line side by side in all parts except the route table, where a script compared the 255 declarations with the app |
| `er.py` | 103 tables, 9 diagrams agree with the models |
| 24 Mermaid diagrams | Rendered with Mermaid 11.17.2 and looked at one by one; 3 redrawn because they were too wide or labels overlapped |
| Rights | All 122 GET routes except the stock stream called as guest, customer, staff, administrator: agrees with the table (one row corrected) |
| Demonstration script | Clicked through completely by a program in Chromium, local shop with 400 demo orders, no keys: every step passes |
| Backend suite, 4 workers, Postgres 18.7 | 2,724 passed, 0 skipped; 96.3% of lines, 89.2% of branches |
| ruff, mypy, `pnpm test`, migrations (up, check, one down, up, to empty, up) | Clean; 52 passed; one head `f_bank_transfer` |
| CI run 51853934506 on 175f72c5 (yours, read) | Backend 2,715 passed, 9 skipped; browser 1,469 passed, 13 skipped; fuzz clean |

## Found on the way, not changed
1. **CI never decodes a real photo.** Its 9 skipped backend tests all need ImageMagick, which the runner does not have. They pass here.
2. The staff order list does not put the newest order first when you search by phone. The script therefore searches by order number.
3. `.env.prod.example:9` still says "Keep 0 until the cash screens are ready"; the screens exist.
4. An order page that was open before the ride started does not notice it; the customer has to reload. Afterwards it asks every 15 seconds.

## Open
- The times in the 10-minute script are a plan. **Nobody has rehearsed it aloud.**
- "Held refunds" is empty without Stripe, so the script only shows the page and explains it.
- Why FastAPI, React and so on, and who did what: not in the repository. The team has to answer that itself.
- `docs/kich-ban-demo.md` (12 minutes, 6 people) was not checked again.

## Not checked
The live site, Stripe, SePay, mail and the assistant with a real model; the Android app (no SDK here); write routes by role in a running
shop (read in the code, and covered by the fuzz only as far as its section says); how GitHub itself draws the diagrams.
