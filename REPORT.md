# Review L2: delivery range and personal point offers

Branch `claude/delivery-and-offers`, change `6137aa5..bfe7785`, reviewed on 2026-12-25.
Head after the fixes: `5fb5bee`.

**Merge now: no.** The feature itself is sound after four small fixes, but the branch cannot
go into `main` as it stands (see "What is left", 1 to 3).

## Faults, all proven by a test that failed first

1. **Deadlock when a customer uses the offers switch for the first time during an order.**
   `backend/tori/point_offers.py:280` `switch_offers` wrote the points account and then needed
   the user row (foreign key). An order locks the user first and then the account.
   Proof: `test_a_first_switch_never_deadlocks_with_an_order` gave PostgreSQL
   `DeadlockDetected`. Fixed in `2bebcf9`: the user is locked first.
2. **A cancelled card order counted as the last purchase.** `point_offers.py:201` `last_order`.
   The budget got its points back, but the customer lost the comeback offer and would be told
   that they bought on that day. Proof: `test_a_cancelled_order_is_not_the_last_purchase`
   (`None` instead of the offer). Fixed in `9e0f858` with the existing `cancelled_orders`.
3. **The range could start on a day without deliveries.** `backend/tori/delivery_estimate.py:98`
   and `:103`: "today" or the order day was used as the first day, also on a day off.
   Proof: `test_the_first_day_is_never_a_day_off` (25/12 instead of 26/12).
   Fixed in `55c778a`.
4. **The privacy page did not name the use of orders, bike receipt and workshop dates for
   offers, nor the switch.** `frontend/src/privacy.tsx`. Proof: new check in
   `frontend/e2e/point-offers.spec.ts` (text not found). Fixed in `ba6461a`, both languages.

`5fb5bee` only formats a test.

## Checked, no fault found

- Points: same request sent twice, two tabs at once, another account with the same quote, an
  offer that ended or whose budget ran out between quote and order. Each gave at most one claim.
  Eight parallel customers stay inside the budget; a database constraint backs it up.
- Cancel, no-show, unpaid order, return, refused return and account deletion settle once.
  Points taken back after a return do not go back to the budget; the admin page says so.
- Other lock orders: account, then offer, always last. No other cycle found by reading.
- The customer sees the reason and can switch offers off. The export contains the choice and claims.
- Range: Vietnam time, pickup orders have none, one range per parcel, orders without
  `reserved_at` use the quote time (read, not run). Always worded as an estimate.
- Old stored quotes: the new fields have defaults (read, not run). New page with old API: missing
  fields and 404 are handled (read, not run).
- Migration: up, down to base, up, `alembic check` clean; downgrade and `rollback.sh` refuse
  while offers exist.

## What is left

1. **The branch stands on work that is not in `main`.** `6137aa5` (after-sale services) is not an
   ancestor of `main`. Merging brings that work along, with conflicts in 11 files; 8 of them
   already conflict without this change.
2. **Two migration heads after a merge.** `f_after_sale` and `f_launch` both follow
   `f_email_stops`; heads are then `f_point_offers` and `f_service_active`. Set
   `down_revision` of `f_after_sale` to `f_service_active` when `main` is merged in.
3. **Privacy screenshots.** The two `privacy-*-linux.png` baselines need a new CI drawing
   (`update_snapshots`, see CONTRIBUTING.md). I did not start it. Until then that check should fail.
4. `main` lets staff switch a service off (`services.active`). After the merge an offer for such a
   service would still be shown; `current_offer` should skip it.
5. Public holidays such as Tet are not known to the range, only the weekdays of the route.
6. The cancel list on the order page and the assistant still give the single planned day, not the range.
7. A cancelled order with only workshop visits still counts as the last order.

## Tests

- Before the fixes: full backend suite, 1196 passed.
- After: `test_point_offers`, `test_account_data`, `test_delivery_estimate`, `test_rewards`:
  72 passed. `ruff`, `mypy`, `tsc`, `alembic check` clean. Vitest: 35 passed.
- Browser: `point-offers` and `delivery-estimate`, desktop and phone: passed, also with themes swapped.
- `test_offers_leave_a_plain_order_as_it_was` would nearly pass without the feature; it is a
  guard for old behaviour, and other tests cover the feature.

## Screens looked at (390 px and 1440 px, light and dark)

Product, checkout review and order with the range; account offer, admin offers, checkout review
and order with offer points. No overflow, text readable. At 1440 px the offer review was seen
only in light and the offer order only in dark. The changed privacy page was not looked at.

## Not checked

The full backend suite after the fixes, all other browser tests, a real deploy with both
versions running, the Android app, real Stripe, screen readers, load on `/api/delivery-estimate`.
