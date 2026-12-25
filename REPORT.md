# Review L1: popular sort (`claude/popular-sort`)

Reviewed: `git diff 6137aa5 796d2a8`. Head after the fixes: `2d503de`.
Line numbers below are those of `796d2a8`, before the fixes.

## Verdict

The feature is sound after four fixes. **Do not merge it into `main` yet**: see "Before the merge".

## Faults found, proven and fixed

| # | Fault | Place | Proof (failed before the fix) | Commit |
|---|---|---|---|---|
| 1 | One address could stop the view count for everyone. A name with NUL (`/api/products/x%00/view`) makes the database refuse the statement (422), but the visit stayed in memory. 100,000 such requests fill the list. | `backend/tori/popularity.py:63-91` | With the limit set to 3, three such requests left 3 visits and a real visitor was not counted. Test `test_a_view_that_fails_takes_no_room_among_the_visits` | `0817256` |
| 2 | One visitor could push a product up. An address counted once per half hour, so a page left on reload gave 48 points a day, as many as 48 paid orders. Now once per shop day. | `popularity.py:47,70` | 48 half hours from one address stored 48 views. Test `test_views_count_once_per_visitor_and_day` | `02f367b` |
| 3 | A buyer could push a product up for free: pay by card, cancel, get everything back, repeat. Each round kept its point. | `popularity.py:98-109` | Score stayed 1 after a full cancel. Test `test_a_cancelled_order_gives_no_point_and_a_returned_one_keeps_it` | `82f7b38` |
| 4 | The privacy page was no longer true. It said the network address is used "only to stop too many tries", and it did not name the view count. Corrected in Vietnamese and English. | `frontend/src/privacy.tsx:14,48` | Two browser tests, `the privacy page names the view count in vi / en`, on desktop and phone | `2d503de` |

Fault 3 changes a documented rule a little. README said an order counts "also if it is refunded later".
Goods that were handed over and returned still count; items cancelled before the hand-over do not.
README is updated for faults 2 and 3.

## Checked, no fault found

- **Stored data:** `product_views` holds day, product, count and a demo mark. No address, account or cookie. The browser sends no cookie. The address is only in memory, as a digest under a random key. So account deletion and export have nothing to cover.
- **Sold counts:** no answer and no screen holds views, sales or a score. By adding views from many addresses, someone could work out a product's total score, but not its views and orders apart.
- **Robots:** a missing `Origin` gives 403. Empty and known robot names do not count. A robot can fake both, and then gets one point per address and day.
- **Write load:** 1,800 views from 1,800 addresses, 30 at a time on one product: all counted, 159 a second. A product request took 128 ms (median) during this, 12 ms alone. The page sends the view after it is drawn and ignores the answer. This was a 4-core machine, not the 2 GB server.
- **Query time, 84 products:** 253 orders: 42 ms (default sort 32 ms). 10,373 copied orders: 170 ms (default 33 ms).
- **Ties, paging, no data:** equal scores follow the slug, which is unique. Products without data come last in the default order. Pages join without gaps while scores stand still.
- **Deploy:** old API with new pages: 25 bikes load in the default order although the control says "Most popular"; the view call gets 404, which the page ignores. Old pages with the new API send no new parameter (read, not run).
- **Migration:** up, down, up and `alembic check` are clean. The earlier release (`6137aa5`) runs on the migrated database, so `rollback.sh` needs no new guard. A downgrade deletes the counts.
- **Tests:** I broke the code in 7 ways (orders ignored, no 30-day limit, no slug order, sort ignored, no origin check, archived products counted, page does not join lists by rank). Each time at least one test failed.

## Before the merge

1. The branch stands on `dinh144/demo-history` (`6137aa5`), which is not on `main`. That base conflicts with `main` in 8 files (such as `account_export.py`, `booking_api.py`, `workshop.tsx`). None of them is changed by this feature.
2. `main` ends at migration `f_service_active`; this branch has `f_after_sale` -> `f_product_views`. Both lines start at `f_email_stops`, so joining them gives two heads and `alembic upgrade head` stops. The base branch must put `f_after_sale` after `f_service_active`.
3. The new privacy text changes the pictures `privacy-desktop-linux.png` and `privacy-phone-linux.png`. The CI check `/privacy looks as before` will fail until they are redrawn: run the CI workflow with `update_snapshots`. They can't be redrawn here: with these fonts and this browser, all 8 pictures already differ without my change.

## Left as it is

- Someone with many addresses (a botnet, or an IPv6 block larger than /64) still gets one point per address and product each day.
- A restart or deploy empties the memory, so an address can count again that day. The limit is per API process; production runs one.
- After 100,000 address and product pairs in a day, new views wait until the next day.
- The digests go with the first view of the next day. Without visitors they stay in memory longer than the "about a day" on the privacy page.
- Visits by staff count like those of customers.
- Above 100 products, a score that changes between two page requests can put one product in the wrong place until the next load.

## Checks run on `2d503de`

- Whole backend suite: 1180 passed (the branch as it came: 1178 passed).
- `ruff check`, `ruff format --check`, `mypy`, `tsc`, `alembic check`: clean. Frontend unit tests: 35 passed.
- `popular-sort.spec.ts`: 12 passed (desktop and phone).

## Screens looked at

390 x 844 and 1440 x 900, light theme in Vietnamese and dark theme in English: bike list, gear list
and privacy page with the new text; on the phone also the filter sheet with the sort control.
No sideways scroll, no page errors, clear focus ring. Light in English and dark in Vietnamese: not looked at.

## Not checked

- Postgres 18 and Docker: neither runs here, so everything ran on Postgres 16. `deploy.sh`, `rollback.sh` and Caddy were read, not run.
- The rest of the browser tests, and the Android app.
- The branch joined with `main` (see point 1). `AGENTS.md` does not exist in the repository.
