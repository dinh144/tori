# Review L7: cart add-ons and personal home

Branch `dinh144/cart-addons-personal-home`, reviewed `git diff 6137aa5 6767d5e`, fixed up to `d507955`.
File:line below is the code before the fixes (`6767d5e`). `S` = `backend/tori/suggestions.py`,
`T` = `backend/tests/test_suggestions.py`. Every test named here failed first.

**Merge: not yet.** The feature is sound after the fixes. The branch cannot go on `main` as it is (see "Left").

## Faults found and fixed

| # | Fault | Where | Proof | Commit |
|---|---|---|---|---|
| 1 | "Often bought with ..." is shown to customers without a mark although simulated orders taught it. Only staff saw that. Now "(dữ liệu demo)" / "(demo data)" as soon as one demo order is in the pair. | S:283, `suggestions.tsx` `why` | T `demo_orders_say_so`, e2e home block | 9aaff67 |
| 2 | One other buyer's purchase changed which product of a group is shown, so a rare item told of one person's order. The minimum of three held for groups only. | S:74, S:258 | T `one_buyer_does_not_change` | 55c7841 |
| 3 | One guest with three browsers (same email) counted as three buyers. | S:107 | T `three_browsers_is_one_buyer` | 55c7841 |
| 4 | Store staff got the order count of the whole shop. | S:457 | T `store_staff_count_only` | 0d1bfd0 |
| 5 | The account switch did not stop the cart from using the customer's own bikes, and the privacy page named only the home page. | S:375, `privacy.tsx` | T `switch_also_keeps` | e8e560a |
| 6 | Locks, light sets and pumps have no recorded weight. One press on "Add to cart" ended home delivery for the whole cart without a word; product pages do say it. | S:268, `suggestions.tsx` | T `ends_delivery_says_so` | 9aaff67 |
| 7 | With one size left in stock, "Add to cart" put that size in the cart without showing it. | S:268-271 | T `chooses_the_size` | 9aaff67 |
| 8 | A road bike could get two helmets among its three items ("adult" and "road"). | S:252, S:283 | T `one_helmet` | 9aaff67 |
| 9 | Goods in an open return still gave "bought with items like ...". | S:128 | T `way_back_suggest_nothing` | 6374393 |
| 10 | On a phone the late add-ons pushed the summary down the page. | `cart.tsx:296` | e2e `late add-ons do not move` (phone fails before) | 24a6ac4 |
| 11 | All orders were read and counted on every cart change and home visit. Now one count serves five minutes, in the API process. | S:382, S:416 | T `counted_once` | 7d8140a |
| 12 | Account deletion left the switch as the person had set it. The export had it, but untested. | `account_deletion.py:574` | `test_account_deletion.py`, `test_account_data.py` | e8e560a |

Test gaps closed (d507955): with the rule broken, the old tests still passed for a used first-year
service and for "three at most". Both changes now fail a test. Withdrawn goods have a test too.

## Cost, 2,000 orders, 4 fast cores, Postgres 18 (median of 15)

| Request | Before | After |
|---|---|---|
| `/cart/addons` | 98 ms | 41 ms |
| `/me/home`, customer with two bikes | 160 ms | 103 ms |
| 40 cart requests, 10 at once | 5.3 s | 2.5 s |

A 2 GB server was not available; expect it to be slower. A visitor's `/me/home` takes 5 ms.

## Checked and found in order

- No sold count in any answer to customers. `available` in a card is the public stock number.
- Stock: sold out, archived and withdrawn goods are not offered. An item only in the other store is
  offered, and checkout moves it between stores (3 to 5 days).
- Fit: an item that mounts on a bike needs a matching rule; staff evidence wins over specifications.
- Used, expired and booked first-year service is not offered; an exchanged bike keeps one service (`test_after_sale.py`).
- Sign-out, then Back twice: the block is gone. The answers are `no-store`.
- New frontend with an API that lacks the routes (404): home and cart stay as before; the account page
  shows "could not read this choice". No script error.
- Migration: up, down, up, `alembic check` clean. The account tests of `6137aa5` pass on the new schema
  (22), so a rollback works.
- The cart page does not wait for the add-ons.

## Left

1. **Two migration heads after a merge with `main`**: `f_personal_home` and `f_service_active`
   (`alembic heads` with both sets of files). `f_after_sale` below it is not on `main` either.
   Merge the base branches first, then set the `down_revision` of the first one to `f_service_active`.
2. **Text conflicts with `main`** in `staff_desk.py`, `admin-nav.tsx`, `customer-order.tsx`,
   `staff-orders.tsx`, `workshop.tsx`.
3. **`privacy-*.png` in `visual.spec.ts-snapshots` must be redrawn on CI.** The branch made the page
   108 px taller at desktop width and never updated the picture. CI fonts are missing here.
4. A cart with a front and a rear light still gets the light set from the plain rule.
5. Another open tab keeps the block after sign-out until it is loaded again, like the other pages.
6. The mark and the counts can be five minutes old.

## Not checked

The live site, a real 2 GB server, Safari and Firefox, a screen reader, the mobile app, the full backend
and browser suites. (`suggestions_eval.py` on demo orders: hit rate 59.4% before and after.)

## Runs on the final commit

ruff, ruff format, mypy, tsc, alembic check clean. Backend 169 passed (the touched files plus after-sale,
returns, exchange, warranty, bench, store scope). vitest 35 passed. Browser 208 passed (suggestions, cart,
account, staff desk, after-sale, accessibility; desktop and phone).

## Screens looked at, 390 px and 1440 px, light (Vietnamese) and dark (English)

Cart with add-ons, home block, account switch, staff order list, over the 400-order demo history. No
sideways scroll. The account text got one more sentence about the switch after these pictures.
