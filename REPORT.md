DONE

# N6: load on the small server, branch `claude/load`
`claude/train-1` is wholly in main (0 commits ahead), so this starts from main 65270aaa. Merges without conflict into `claude/fast-pages` and `claude/train-2`.

**First thing that breaks: the API locks itself up at 50 visitors, long before CPU or memory run out.** Repaired. After it, one Python process is the limit: good at 50 visitors, slow at 100, very slow at 200, but no errors.

## How it was measured
- `compose.prod.yaml` with an override: all containers together in one box of 2 CPUs and 1.7 GB (2 GB less a share for the system, no swap). The brief gives no CPU number; DEPLOY.md asks for 2.
- Demo catalogue and `--activity`: 400 orders. Fresh copy of the database before every run.
- A script of about 80 lines outside the box, on the two other cores. It replays what Chromium asked for on each page (home, list, bike, gear, stores, checkout, 7 staff pages) over HTTPS, 6 connections and a cache per visitor, each with an address of its own. It is not in the branch.
- All visitors arrive within 5 seconds, as a class does, then wait 4 to 12 seconds between pages. Two administrators walk through the staff pages all the time. The first visit to the home page is therefore the worst number.
- Differences from the live server: the image has no ImageMagick (the package host is closed here); the two workers load their code but do not work (no keys); no assistant key; HTTP/1.1, not HTTP/2; no network delay.

## The lock-up
FastAPI runs handlers in 40 threads, the pool has 15 connections. A finished request keeps its connection until a thread has checked its answer. In a rush all 40 threads wait for a connection and the 15 owners wait for a thread: nobody moves for 30 seconds, then come 500s. Seen in the stacks (40 of 40 threads in `QueuePool._do_get`) and in Postgres (15 times "idle in transaction"), CPU at 8 %.

## Before and after (ms, median / 95th percentile, whole page with its files)
| Load | main | `claude/load` |
| --- | --- | --- |
| 50 browse: home | 270 of about 330 API calls failed | 2408 / 4002 |
| 50 browse: list, bike | never reached | 116 / 365, 316 / 862 |
| 50 browse: staff orders | not reached | 274 / 1265 |
| 100 browse: home | 590 API calls failed | 10801 / 12112 |
| 100 browse: list, bike | never reached | 634 / 4301, 5546 / 8332 |
| 100 browse: staff orders | not reached | 4291 / 4459 |
| 200 browse: home | 1202 API calls failed | 23940 / 25271 |
| 200 browse: list, bike | never reached | 3627 / 5515, 12436 / 13136 |
| 200 browse: staff orders | not reached | 11507 / 11507 (2 samples) |
| Failed requests, 50 / 100 / 200 | 270 / 590 / 1202 | 0 / 0 / 0 |
| 30 at checkout at once, twice | 0 of 60 orders | 60 of 60 orders |
| checkout page | 60385 / 60407 | 2016 / 2433 |
| place the order | never reached | 1826 / 2155 |
| 20 visitors loading 3D files | 5 / 33, no errors | 6 / 32 with 30 who browse |

"Failed" is a 500 or no answer in 60 seconds. Checkout is cash with pickup, signed in one after another; no card, because there is no key.

## Memory, highest use in MB (own and shared memory, no file cache)
| | web | API | Postgres | workers | all |
| --- | --- | --- | --- | --- | --- |
| 50 | 58 | 207 | 123 | 59 + 72 | 464 |
| 100 | 108 | 208 | 126 | 60 + 72 | 527 |
| 200 | 200 | 221 | 126 | 59 + 72 | 655 |
| 30 at checkout | 78 | 270 | 131 | 59 + 72 | 542 |

Browsing leaves room in 2 GB. The web server reached 220 of its 256 MB in a 3D run right after the run with 200 visitors: the first limit to watch with more visitors. The limits in the compose file add up to 2.75 GB, more than the server has.

## Slowest queries (100 visitors, after the repair)
| Query | Calls | Mean | Plan |
| --- | --- | --- | --- |
| product list | 469 | 9.8 ms | 3 ms alone; all tables read whole (84 products, 396 variants, 792 stock rows), all from memory, 0.6 MB sort |
| session with its user | 68 | 12.4 ms | not a slow plan as far as seen: the two administrators share one account; plan not taken |
| bike list | 201 | 7.1 ms | same query as the product list |
| pickup times | 310 | 2.9 ms | one query now; plan not taken |

No index was added: the slow list needs every row, and everything is in memory.

## Fixed (a test failed first, except where it says otherwise)
- 5b066351: a request waits for its database turn (10 at once) before it takes a thread, and gives it back before the answer goes out. Uploads, the Stripe webhook and CSV exports keep a session without a turn, so slow lines cannot use the turns up; a second test holds that and was seen to fail without it.
- 757a1ad2 (taken from `claude/fast-pages`): pickup times of a store in 1 query instead of 1 per time. With the lock-up already repaired, a bike page at 50 visitors went from 4878 / 6609 to 236 / 1125.
- cf90d7ae (taken from `claude/fast-pages`): only the stock of the opened product. No own test, no own measurement here.
- 19139054: the product list no longer reads the whole source record and specs. 10.2 to 6.3 ms of Python per call, same answer. No clear gain at 100 visitors in the whole run.

## Tests
- Backend suite, 4 workers: 2373 passed, 2 failed. ruff, format, mypy and `alembic check` are clean; no migration, one head.
- `test_demo_activity_rerun_finishes_an_order_a_crash_left_half_done` fails on main too, at this hour (after 17:00 UTC); `claude/train-2` has a commit about that hour (438b54b5).
- `test_login_keeps_member_payment_live_with_populated_guest_cart[checking-False]` met open orders that my earlier runs had left in the test database. On a clean database it passes 3 of 3 times, and so do `test_checkout.py` and `test_class_load.py` whole (132 passed).
- Frontend: nothing changed, so its tests and Playwright were not run.

## Open, to be decided
- Merge `claude/fast-pages`: the home page makes 13 API calls here, 7 of them for one bike each, and that is what makes the first visit slow. Not measured together.
- A second API process (`--workers 2`), tried, not pushed. 100 visitors: home 5746 / 6895, bike 569 / 3297; 200: home 14137 / 16221. Costs about 150 MB. Before that, the 30-second sweep and the exchange-rate refresh must run in one process only.
- 30 buyers behind one address: 10 orders pass, 20 get "Too many orders" (`TORI_ORDERS_PER_HALF_HOUR` is 10). Raise it for a class demonstration.
- One finding is left out here, as the rules ask. It is in the last message of the job.

## Not checked
Photo uploads and their memory, the assistant, card payment, mail, HTTP/2, the live server itself, more than about a minute of load.
