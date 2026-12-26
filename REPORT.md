DONE

Twelve sources of unsteady tests were found, proven and fixed on `claude/steady-tests-0104` (`1e114759`, eight commits on top of `dinh144/filters-0104`). One was a real fault in the shop's page. The full CI run on that commit is green: https://github.com/dinh144/tori/actions/runs/51960692845. There is no pull request, and nothing was merged or deployed.

The repository has no AGENTS.md or CLAUDE.md, so I followed CONTRIBUTING.md.

## One shop fault, fixed

**The title of a page could jump when the web font arrived** (`frontend/src/theme.ts:64`). The first text stands in a font of the device. Where that font is wide, "Khám phá xe đạp." took two lines, then went back to one, and everything below moved up 76 px. `loading.spec.ts` failed on CI in 7 of 300 repeats because of it.

- Fix: titles now fall back to Arial, which is as wide as Manrope (856 against 853; the wide font measured 1016).
- The test now holds the web fonts back for 200 ms on every visit, so it checks this each time. With a wide device font the old code fails 3 of 5 runs on `/bikes`; the new code passed 80 of 80 here and 840 of 840 on CI.
- The test also prints when and where something moved.

## Unsteady tests

For each row but one, I made the original test fail on purpose, and the changed test passes in the same conditions. The exception is the two review tests in `test_payment_recovery.py`: they failed in the reversed run, and the database it left shows why, but I did not repeat that failure on its own.

| Test | Cause | Change |
| --- | --- | --- |
| `cash.spec.ts`, "with cards off a guest is asked to sign in first" | Ends while its payment route still runs. The error lands on whichever test comes next. | `unrouteAll({ behavior: "wait" })` at the end |
| `words.spec.ts`, `/admin/orders` and `/admin/audit` | Reads Vietnamese names left by `admin-products` and `journal` on the same worker | A name that the API gives in only one language counts as a name; the rest of the sentence must still be English |
| `test_checkout.py`, signed payment inbox | The payment worker takes the 100 oldest jobs; earlier tests left more than that | `checkout_data` moves what is left over out of the way |
| `test_checkout.py`, sign-in keeps a pending payment | Counts expired orders of the whole shop, also those of earlier tests | The same change |
| `test_test_ride_reminders.py`, ride within 24 hours | Earlier visits had used up today's free workshop minutes | Clears the visits of that day first |
| `test_payment_recovery.py`, two review tests (three cases) | Look at the first page of orders, but `test_staff_orders.py` leaves 30 orders dated up to half an hour ahead | Ask for the order by its number |
| `test_held_refunds.py`, two tests | The list shows 50 refunds in random order | Read every page |
| `test_after_sale.py`, test ride at the desk | The list shows 50 visits, and one suite leaves 48 | Read every page |
| `test_admin_catalogue_fit.py`, brands | More than 100 products left over | Read every page |
| `test_admin_services.py`, clean-up | Picks a random day of 2031 that another test may use | Takes a day after all planned ones |
| `test_backup.py`, interrupted restore | A suite started in the background ignores Ctrl+C, and so did its scripts | The scripts get normal signals |

Two more were changed as a precaution: the dollar price test in `test_checkout.py` had the same "first 100 products" pattern, and one refund test used fixed provider numbers.

No assertion was loosened to hide a failure, and no retry or longer limit was added. The one to look at is `words.spec.ts`: it now accepts a Vietnamese name on those two English pages when the shop has no English one.

## What was run

| Run | Original code | Final code |
| --- | --- | --- |
| Backend, normal order, one database | 3 failed | 2701 passed |
| Backend, files reversed | 6 failed | 2701 passed |
| Backend, files shuffled | 3 failed | 2701 passed |
| Backend, 31 December 23:30 Vietnam time | 2701 passed | – |
| Backend, 1 January 00:05 | 2701 passed | – |
| Backend, Sunday 27 December | 2701 passed | – |
| Backend, across midnight on 31 December | – | 2701 passed |
| Browser, first run (with only the cash fix) | 2 failed, 1770 passed | – |
| Browser, second run | – | 1772 passed |
| Browser, API answers 1.5 s late | the cash leak | 521 passed, no leak |
| Browser, Sunday 31 January 2027, desktop, without the 3D specs | – | 782 passed |

- The four backend runs in the right column came just before the last backend change (`test_admin_services.py`). The shuffled one, with another seed than the first, passed all tests but showed that clean-up error. The whole suite ran once more after it, shuffled, on four workers: 2701 passed.
- The two browser runs, the late-answer run and the 2027 run came before the title fix. CI ran every browser spec after it.
- The project has no way to move the clock. I moved it for PostgreSQL and the tests from outside, and nothing of that is in the repository.
- Ruff, mypy, the type check and the 178 unit tests are clean.
- The browser here was slightly older than the one the project pins; CI used the pinned one.

## Open

1. **An order keeps its product names in one language.** `backend/tori/staff_desk.py:402` gives the same name for both, so an English staff page shows the Vietnamese name of an order placed in Vietnamese. It follows from how order lines are stored, so I left it.
2. **One database serves one run.** A second whole suite on the same database fails 22 tests, mostly in `test_assistant_ai.py`. CONTRIBUTING.md already says to use a database once.
3. **Three red or partial CI runs on the branch are explained.** `51956939478` is where the title jump showed up. `51959596917` and `51960694869` are repeat runs, which the workflow always marks red.
