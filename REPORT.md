# Review of claude/price-suggestions (L3, 25/12/2026)

Reviewed: `git diff 6137aa5 955a4dc`. Head after fixes: `5ebea6e`.
**Merge: no, not as it stands.** The feature itself is sound after the fixes, but the branch does not merge into main (see "Left", 1).

## Faults found and fixed
Lines are those of `955a4dc`. Each test failed before its fix and passes after it.

1. **Suggested price not in whole thousands.** `backend/tori/price_suggestions.py:319`: the floor was applied after rounding.
   Floor 6,000,500 gave a price of 6,000,500; the README says rounded up to 1,000. Now 6,001,000.
   Test `test_a_floor_between_whole_thousands_still_gives_a_whole_price`. Fix `7c583c6`.
2. **"Suggested discount: 0%".** `price_suggestions.py:320`: with floor 6,500,000 and price 6,500,125 the page offered a cut of 125 dong,
   shown as 0%, and accepting it used up the 30 days. Cuts under 1% are no longer suggested.
   Test `test_a_reduction_of_almost_nothing_is_not_suggested`. Fix `7c583c6`.
3. **A count correction was read as an arrival.** `price_suggestions.py:211`: every positive stock movement counted.
   Stock written off by mistake and put back made 200-day-old goods "0 days old", so they vanished from the page.
   Now only `receive` is an arrival; a positive correction is a lower bound for the age ("at least").
   Test `test_a_count_correction_is_not_an_arrival`. Fix `9d78630`.
4. **Raw size names.** `frontend/src/admin-prices.tsx:73`: showed "Mid handlebar, standard" on the Vietnamese page.
   Now the shop's own `optionText`: "Tay lái Vừa". Test in `e2e/price-suggestions.spec.ts`. Fix `51f9011`.
5. **Untrue message after a conflict.** `admin-prices.tsx:136`: "so no price was changed" also appears when the other
   administrator has just accepted, or when one's own first answer was lost, and then the price did change.
   Now: "this click changed no price". Same e2e test. Fix `51f9011`.

Added tests for behaviour that was right but untested (`fd47ab7`): an order at a quote from before the accept is refused with
`quote_changed`; goods sold out since the page loaded keep their price; an accepted price rests 30 days even if the limits grow.
README updated in `5ebea6e`.

## Left
1. **Merge blocker.** The branch stands on commits that are not on main, so a merge brings those too. A trial merge with main `c524c13`
   conflicts in 10 files (admin.tsx, admin-nav.tsx, staff-audit.tsx, staff-orders.tsx, customer-order.tsx, workshop.tsx,
   account_export.py, booking_api.py, staff_desk.py, test_account_data.py), and `alembic heads` prints two heads:
   `f_price_suggestions` and `f_service_active`. `f_after_sale` (the parent) must be put after `f_service_active` first.
   Not done here: it belongs to the branch underneath.
2. **No undo.** No page raises a price again; a wrong accept needs SQL. The dialog says so. The change log keeps the old price.
   Dismiss has no confirmation and hides the goods for 30 days. Owner's decision.
3. **Size exchanges.** Only the slow size gets cheaper, and an exchange needs the same price, so accepting makes a new exchange
   between that size and the others impossible (`backend/tori/size_exchange.py:92`). The dialog does not warn. Read, not tested.
4. **Stock in the fingerprint.** If stock changes but the resulting prices do not, an older page is still accepted.
   This is written as intended in the code ("these prices, from these ones"). If prices change or goods sell out: 409.
5. One percentage per product: a size of 60 days gets the extra points of a size of 365 days. The README does not say so.
6. Without `limits.revision` in the fingerprint all tests still pass; it is a second guard, the prices are the first.

## Checked, no fault
- Only `answer_suggestion` writes a price. GET and saving limits write none. The price is on the SKU, the same for all.
- Guests and store staff get 403 on all three routes; requests without Origin are refused.
- Recent sign-in: not asked, the same as for discount codes and the discount policy.
- Two administrators at once: one 200, one 409, one change. Changed price or limits: 409.
- The largest percentage counts from the price before the first accept, so repeated accepting cannot pass it. Floor holds.
- Points and discounts of placed orders use the order's own amounts, not today's price (read).
- USD is computed from the current price; the admin page shows dong in both languages.
- No crossed-out price is shown to customers anywhere in this change.
- New goods under 60 days, goods out of stock and goods without an arrival date get no suggestion.
- Change log: one entry per SKU with old and new price. An older API lists the unknown action by name, so a rollback is safe there;
  prices already lowered stay lowered after a rollback.
- New frontend with the old API: the page can only show its "could not load" message (read).
- Migration on Postgres 18.7: up, down to base, up, `alembic check` clean. Downgrade refuses to drop recorded decisions.
- Mutants caught by tests: rest after accept, revision increase, floor.

## Runs
- Full backend suite before the fixes: 1183 passed. After the fixes, on `5ebea6e`: 1189 passed.
- ruff check and format, mypy, tsc, alembic check: clean. Frontend unit tests: 35 passed.
- e2e `price-suggestions` and the axe check of the page, desktop and phone: passed, on Chromium build 1243, not the pinned 1259.

## Screens looked at
Price suggestions at 1440 px (light Vietnamese, dark English) and 390 px (dark Vietnamese, light English), and its confirm dialog in
light and dark at both widths. No overflow, both themes readable. The other language and theme pairs were only checked for overflow.

## Not checked
- The full e2e suite and visual snapshots. Real deploy and `rollback.sh` with Docker images. The mobile app.
- Rerunning `tori.demo --activity` after a price was accepted. The change log page by eye.
- AGENTS.md: the file is in neither this branch nor main.
