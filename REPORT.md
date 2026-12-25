DONE

# N11: random requests and money steps (branch `claude/fuzz-fixes`)

`claude/train-1` was already in `main`, so the branch starts from `main`; `main` as of `bf292eba` is merged in.
No migration was added (one head, `f_deposit`; `alembic check` clean). Nothing of `claude/train-2` is in it.

## Result
- **One fault of the shop, fixed. No fault in money or points. No role could do more than it should.**
- The fuzz first looked clean for a poor reason: its ids did not exist, so orders and refunds mostly answered 404. It now uses ids that exist.

## Fixed
| Fault | Commit | Test (failed first) |
| --- | --- | --- |
| **A cancellation answered 500 after a typing mistake in the stock.** Staff could set a count to 2,147,483,647, the most the database holds. The next item that came back did not fit. The desk and the CSV import now stop at 2,000,000,000. Found by reading the number limits after the fuzz, not by a random request. | `0a0194e6` | `test_a_count_leaves_room_for_goods_that_come_back` |
| **The fuzz could call Stripe.** "Refund paid by hand" had no stand-in, and a proxy led around the block. One run here tried `api.stripe.com` with the fake test key; the network refused it. Now there is a stand-in and no proxy. | `8b5a9575` | none, test tool only |

## New tests
- `tests/test_money_steps.py`: one seed is one story of 40 steps: buy (card, cash, deposit, English, codes, points, trade-in, workshop visit),
  pay (late, twice), hand over, parcels, moves between stores, cancel, return, exchange, refund (sent, refused, waiting), days that pass, new prices and terms.
  After **every** step, for all orders:
  - items + visits + delivery = total; no refund above its payment; what went back = the price of what came back; a closed order keeps no money
  - points given back and taken back are exact; spending never leads below zero
  - stock and held stock are never negative and match every movement
- I broke the shop on purpose in three ways (refund without discount, too many points back, exchange that loses the discount). The test found all three within 40 stories. Its first version found none, so I rebuilt it.
- Fuzz: a run as guest, and two new checks: nobody gets what belongs to another customer; store staff change nothing of the other store.
- CI: `api-fuzz` has a fourth role (guest) and an exchange rate in its data. I ran its settings here for all four roles; the job itself has not run on GitHub.

## Seeds and runs
| Run | Seeds | Result |
| --- | --- | --- |
| Random ids, 4 roles, 15 min each | 1001 | 207,450 requests, clean |
| Real ids, 4 roles, 8 to 10 min each | 1001, 1003, 1004, 1005, 1006 | 368,308 requests, clean (see below) |
| Real ids, customer and administrator | 1002 | 26,890 requests, clean |
| As in CI, 4 roles | 42 | 62,160 requests, clean |
| Random CSV files, both imports | 1001 | 1,000 files, no 500 |
| Money stories | 1000 to 1499, then 1500 to 1699 on the joined code | 700 passed |
| Whole backend suite on the joined code, Postgres 18.7 | | 2,390 passed |
| `ruff`, `ruff format`, `mypy` | | clean |

Only seed 1006, the money stories 1500 to 1699 and the suite ran on the code joined with the newest `main`. The store check ran with 1004 and 1006.

False alarms, all from test data: orders without a quote (only a fixture writes them; seeds 1003 and 1004 were repeated with corrected data),
orders I had split between two people (seed 1001), and the planned 503 when no exchange rate is stored.

Repeat: `TORI_MONEY_SEEDS=1000-1499 uv run --locked pytest tests/test_money_steps.py -n 4`. The money seeds repeat their steps; a fuzz seed repeats
its choices, but ids differ in each new database. The rich fuzz data (`tori.demo --activity`, money stories, orders given to the two test customers) is not in the repository.

## Open
- **A points balance can be below zero, on purpose:** points earned, spent, and then taken back by a return are a debt. "Never negative" holds for spending only. Tell me if the debt should be dropped.
- CI tells 8 money stories, about 20 to 50 seconds. More stories find more; that is your choice of time.

## Not checked
- About 4 in 10 routes gave the administrator no success, 6 in 10 the customer; part of that is refusals that are right. Behind these the fuzz saw only refusals:
  photo uploads, Google and Facebook sign-in, links from mails, Stripe webhooks with a valid signature, most quotes with a full destination (the money stories do buy).
- Two people at the same moment. The stories are one step after the other.
- `claude/train-2` (bank transfer, counter sales). Its new money paths should get steps in the money test when it is joined.
- No browser tests: no page was changed.
