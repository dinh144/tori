# L4 review: next service and sales forecast

Reviewed `6137aa5..d2ac474` on `claude/predictions-20261225`; fixed up to `cc9638b`.
Verdict: good to merge once its base is on main (see "Left"). There is no AGENTS.md in the repository;
README.md, DEPLOY.md and CONTRIBUTING.md were used.

## Is the forecast better than a baseline?

Mean absolute error in units per group, for four held-out weeks, each forecast made only from earlier weeks.

| Data | last 4 weeks | average of all weeks | rule (8-week average) | inside range |
| --- | --- | --- | --- | --- |
| Demo history, seed 2026, end 2026-12-25, as reviewed (82 periods) | 5.54 | **4.73** | 5.09 | 72 |
| Same, after the fixes (80 periods, 20.8 sold on average) | 5.53 | **4.60** | 5.08 | 70 |
| 41 seeds, end 2026-12-25 | 6.27 | 6.65 | **5.94** | 78 % |
| 40 seeds, end 2026-09-25 | 5.85 | **5.25** | 5.36 | 82 % |
| 40 seeds, end 2026-06-25 | 5.93 | 5.37 | **5.29** | 86 % |

- The rule beats "same as last month" at all three end days (closer in 102 of 121 histories). It was kept.
- It is itself an average. Against the average of all weeks it is a tie: worse on the default demo history,
  clearly better over 41 seeds with the same end day, slightly worse in September. README now says so.
- Seed rows come from the demo plan without a database; for seed 2026 this gives the database's numbers exactly.
- Periods overlap and orders are simulated: this says nothing about a real shop. On a history where the rule
  loses, the page says "no closer than last month's number" (seen with seed 2 loaded in PostgreSQL).

## Faults found and fixed (lines are those of d2ac474; each had a failing test first)

| # | Fault | Where | Test | Fix |
| --- | --- | --- | --- | --- |
| 1 | An exchange counted as a second sale | `demand_forecast.py:156` | `test_a_sale_is_counted_once_...` | 15b2b78 |
| 2 | Items cancelled out of an order that lives on counted as sold | `demand_forecast.py:160` | same test | 15b2b78 |
| 3 | A group sold for two weeks got a number: the weeks before its first sale were zeros. README promised none | `demand_forecast.py:170` | `test_a_new_group_in_an_old_shop_...` | 15b2b78 |
| 4 | After an exchange the customer "has several bikes" and repairs were not counted | `maintenance.py:169` | `test_a_swapped_bike_and_the_repair_after_it` | ef5807c |
| 5 | A bike with a replaced frame stayed overdue from the first handover | `maintenance.py:159` | `test_a_new_frame_starts_the_time_again` | ef5807c |
| 6 | One more query for each order of the customer, also without a bike | `maintenance.py:149` | `test_many_orders_do_not_mean_many_queries` | ef5807c |
| 7 | With the free yearly visit already booked, the card offered another booking | `next-service.tsx:38` | `test_a_booked_free_visit_...`, `predictions.spec.ts` | ef5807c, dd069da |
| 8 | Nothing said what the small range means; "only 1 weeks" in English | `staff-forecast.tsx:35` | `predictions.spec.ts` | dd069da |
| 9 | At 390 px English words were cut in two ("Helmet/s", "Clothin/g") | `tokens.css:445` | `predictions.spec.ts` | cc9638b |

Fix 1 also drops a list of all order ids sent as query parameters; `cancelled_orders` fails with 66,000 ids.

## Checked, no fault

- Another customer's bike: ownership comes from the session. No test covered it, so one was added; without the
  owner filter 8 tests fail.
- Store staff get 403 from `/api/admin/demand-forecast`; without `admin_only` a test fails.
- Vietnam dates: no test caught UTC dates, so one was added.
- New shop, thin data, one order: no number. A bike under return or given back: no estimate.
- Account deletion: the forecast still works on orders without contact data. Nothing new is stored, so there is
  nothing to add to the export.
- Time here (4 cores, 16 GB): forecast 2 queries, 0.09 s with 400 orders, 1.3 s with 20,400 orders, 148 MB for
  the process. Next service: at most 18 queries and 0.11 s over the 60 demo customers.

## Runs on the branch

- `pytest`: the two feature files 30 passed; with size exchange, after-sale, warranty, admin routes and mobile
  contract 107 passed (before the last date test and the CSS fix).
- `ruff check`, `ruff format --check`, `mypy`, `tsc`, `alembic check`: clean. `vitest`: 35 passed.
- Playwright: predictions, accessibility, workshop and handover 144 passed before the CSS fix; the 26 related
  tests passed again after it. Node 22 was used, the project asks for 24.

## Screens looked at

Real API with the demo history, `/admin/forecast` and `/me/bikes`, at 390 px and 1440 px: light theme in
Vietnamese, dark theme in English. No sideways scroll and no script errors.

## Left

- `6137aa5` is not on main (it is `dinh144/demo-history`, with the after-sale work). Merging this branch today
  conflicts in 9 files, all but part of them from that base. Merge the base first; its own diff then still
  meets small conflicts in `main.py`, `handover.tsx` and `accessibility.spec.ts`.
- A repair booking names no bike. For a one-bike customer, a repair of a bike bought elsewhere moves the date.
- An exchanged bike shows the first collection date in the card's head and the exchange date in the estimate.
- `service_days` are rules of thumb; someone from the workshop should confirm them.
- The rule knows no season or Tết, so it lags when sales rise or fall quickly.

## Not checked

A real 2 GB server, the full backend and browser suites, visual snapshots, Safari and Firefox, a screen reader,
the Android app, and paid workshop services linked only to accessories.
