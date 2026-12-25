**The six branches join cleanly, but two migrations must be re-parented first.** PRs 106 and 140 were merged to `main` while I worked, so the old order breaks. I then took in the new tips, and the tested tree equals today's `main` (`decfbd8`) plus every branch. Nothing was pushed except this report. No ref has an AGENTS.md, so I followed the README.

Tips tested: 106 `cc0ac2a`, 140 `2bb3a70`, delivery-map-2 `16f8f05`, trade-in-rules `745f4ff`, demo-history `6137aa5`, staff-charts `8928d4b`.

## Conflicts and resolutions
- **106** `test_account_data.py`, `account_export.py`: kept both, `"trade_ins"` then `"votes"`.
- **106** `customer-order.tsx` (2 hunks): kept small-follow-ups. It adds `tradeIn` and drops `needs_review`, which moved to `refund-status.ts`.
- **140** `booking_api.py`:
  - `+ .where(Service.active.is_(True), Service.code.not_in(visit_only))`
  - `create_visit`: `db.get(Service, code, …)` (not the fixed `"repair-assessment"`), plus `or not service.active`
- **140** `admin-nav.tsx`: kept both, `trade-ins` then `services`.
- **140** `workshop.tsx`: `export function SlotPicker({ …, storeId, bookingId, … })`.
- **delivery-map-2** `account_mail.py`: kept the `notify_delivered_simulated` branch, then `order_mail_text[text][order_locale(order)]`.
- **trade-in-rules** `DEPLOY.md`, `fuzz/test_hooks.py`: kept both, trips first.
- **trade-in-rules** `fulfilment.py`: kept `account_order` and `owned_by_account`, plus `staff_user(…, lock: bool = True)`.
- **demo-history** `demo_activity.py`: tracking `"Dữ liệu demo"`, plus the new `missed` steps and `if plan.outcome in ("deliver", "missed")`.
- **staff-charts** `customer-order.tsx`: kept both, order date then `RefusedHandover`.

## Migrations
Line: `f_email_stops → f_launch → f_service_active → f_after_sale → f_delivery_trips → f_trade_in_rules` (single head)
- `f_after_sale`: parent `f_email_stops` → **`f_service_active`**
- `f_delivery_trips`: parent stays `f_after_sale`
- `f_trade_in_rules`: parent `f_after_sale` → **`f_delivery_trips`**
- **Correction to my phone alert:** it said three; only these **two** files change.
- **Proof the order matters:** with `f_after_sale` before `f_launch`, a database already at `f_launch` fails with `relation "trade_ins" does not exist`.
- **Data tested:** 94 demo orders, plus votes. I upgraded from `f_launch` and from `f_service_active`; `alembic check` was clean, and downgrading restored identical rows and schema.
- **Downgrades with new data:** refused and rolled back if trade-ins or launch items exist. Simulated trips are dropped without a warning.

## Tests on the final code
- **Backend:** 1248 passed. Ruff, mypy, the build and 36 unit tests are clean.
- **Browser:** 926 passed, 17 skipped, 1 failed.
- **The failure:** `order-states.spec.ts:44` (phone, vi), a position check 0.34 px past its limit. It passed in both earlier full runs and in 80 of 80 repeats, so it looks flaky. The two positions are read one after the other, but I did not prove the cause.
- **Already fixed upstream:** `test_an_exchanged_item_counts_once` failed at staff-charts `75aa78c` and passes at `8928d4b`.

## Faults only in the combination
1. **Free visits can be made paid (140 + after-sale).** `PUT /api/admin/services/test-ride` with `assessment: false` and a price returns 200; only `repair-assessment` is protected. The cart then sells the test ride (201), while real test-ride booking returns 409. `first-year-service` accepts the same edit. The admin page does not send this change.
2. **Switched-off visits are still offered (140 + after-sale).** `/test-rides/bikes` still lists bikes and first-year service still says `can_book: true`; booking then returns 409.
3. **Old demo quotes stay valid (demo-history + trade-in-rules).** Demo quotes dated 28 August and 12 October expire on 24 January 2027. `demo_life.py` backdates `updated_at` but not `expires_at`.

- **Not only in the combination:** with `repair-assessment` switched off, `tori.demo --activity` stops with a traceback. `main` has the same code, but I ran it only on the joined tree.
- **Cash, trade-in and trip on one order:** not possible. Delivery with trade-in gives 409, and a trip on a cash pickup order gives 404.
- **These combinations work:** cash pickup with trade-in shows the right revenue. One account with a trip, a vote and a trade-in exports and deletes correctly.

## Not checked
- Screenshot tests: all 8 fail here, but they also fail on plain `main`, so CI must judge them.
- The browser suite ran on Chromium 159, not the build this Playwright version pins.
- API fuzzing, the Android build, `deploy.sh` and `rollback.sh` on a server, real Stripe, Mailtrap or Claude calls, and production data.
- The three faults are reported, not fixed. The merge commits exist only in this temporary VM.
