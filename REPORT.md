# N3: money and rights review of the joined release

Reviewed: `claude/train-1` at `3589f63e` (all 12 branches). Fixes: **`claude/train-1-fixes`**.
While I worked, `main` took the joined release (PR 155). So **the faults below are in `main` now**.
I merged `main` (`45e32550`) into the fixes branch without conflicts: its difference to `main` is only these fixes. It has no migration.

## Faults that were proven and fixed, each with a test that failed first

| # | Parts | Fault | Fix |
| --- | --- | --- | --- |
| 1 | returns, first-year visit, deletion | A bike came back and was refunded, but its free visit stayed booked. The order page no longer showed the bike or its visit, the time in the workshop stayed taken, and the visit blocked the deletion of the account. A free visit could also be booked while the bike was already back at the store. | `24964ae7`: refunding or keeping the bike cancels the visit; no booking while a return is open. A size exchange keeps the visit. |
| 2 | trade-in credit, returns | The store takes the old bike at pickup. If the new bike came back later than 30 days after the quote (a fault, for example), the customer got back a credit that had already ended, and had no old bike left for a new quote. | `20a0b3e4`: after a handover the returned credit is valid for 30 new days. Before a handover nothing changes. My first version could deadlock with a request of the customer (seen by the probe); `b49bb799` ends that, with a test. **Please confirm this rule.** |
| 3 | deletion, desk | After a confirmed deletion staff could still write words about the person that nothing would remove: trade-in note, reason at a workshop visit, repair quote, reason for hiding a review. | `2d9d0444`, `a53d3867`: trade-in and repair quote are refused; the other two keep the step without the words. |
| 4 | export, trade-in | The export left out the credit of an order and why the handover was refused, though the order page shows both. | `b0d548af`: `trade_in_minor` and `trade_in_refusal`. |

`24964ae7` and `20a0b3e4` lack one import that `2d9d0444` adds, so staff decisions on trade-ins fail in those two commits.
Also fixed: a test read a change log entry that another test had left (`bccf0991`).
Land the branch as a whole, do not pick them alone.

## Probes

The probes are not in the repository. After every round they compared stock with its movements, units, the holder of the credit,
captures with refunds and kept goods, points, and visits.

| Probe | Size | Result |
| --- | --- | --- |
| Card and cash pickup with credit, points or neither: 5 random actions at once (cancel, collect, refuse, expire, order again, new quote, return, exchange, settle, visit) | 174 orders to start with, 12 rounds each | one deadlock, from my own fix 2, now fixed; the 32 orders after that had none. Otherwise every sum right. Three early runs stopped on a mistake in the probe itself |
| Cash delivery with points and a simulated ride: start, fail, refuse, collect, return, cancel, expire | 120 orders, 6 rounds each | all right |
| Confirming a deletion against an order, a visit and an export | 12 times | one winner each time, nothing left behind |
| Revenue report over two of the probe databases | 89 paid orders | equals the captures, nothing "unexplained". No refund had been paid out there |
| Staff of the other store, a customer and a stranger on 20 routes | once | all refused; the trips list answers 200 but empty |

Few cases reached the end of an exchange (1 to 3 in each run), so exchanges rest more on the existing tests.

## Open, for a decision

1. **One credit on two bikes.** If one bike comes back, the customer gets the money paid for it, but its share of the credit is lost
   until the second one comes back too. A test fixes this as the wanted rule (`test_the_credit_stays_while_a_bike_bought_with_it_is_kept`).
2. A credit that came back after a handover is used again: the desk must tick "the old bike is here", though the store has had it since the first order.
3. Read, not tried: a parcel paid by card that nobody accepts stays "shipped". There is no way back to the store and no refund, unlike with cash.
4. **Deposits** were in the job but are not in the joined release (`dinh144/deposit` is not merged), so they were not reviewed.
5. Cancelling the free visit in fault 1 sends no mail; the visit's own page shows it.

## Runs

- On the last commit, `bccf0991` (with `main` merged in): full backend suite, 2210 passed, none failed.
- On `b0d548af`, before `main` was merged in: 2144 passed, 1 failed (`test_spending_is_capped_unless_an_admin_chooses_otherwise`).
  The same test fails on `claude/train-1` itself. `main` already holds the fix (at most three of the dearest model calls for each turn).
- Browser, `after-sale` and `held-refunds`, desktop and phone, before that merge: 64 passed. Chromium build 1243, not the pinned one.
- After the merge: `ruff`, `ruff format`, `mypy`: clean. Alembic: one head (`f_review_samples`); upgrade, check, one step down, up again, check: clean.

## Not checked

The other browser tests, the pictures, the Android app, real Stripe, mail or model calls, the live site, `rollback.sh`.
Every part alone: only the places where they meet.
