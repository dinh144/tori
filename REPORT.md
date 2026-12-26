LAND

Redraw the two privacy pictures first (see "Open"): until then `ci-ok` stays red.

Reviewed: `claude/profile-review-0104`, commit `92a9cf96`. It is `claude/profile-0104` with `dinh144/repair-pay-0103` merged in. No pull request, merge or deploy was made.

## Merge

- Conflicts in `backend/tori/repair.py` and `frontend/src/handover.tsx`; both sides kept. The bikes page had moved to `frontend/src/my-bikes.tsx`, so the service history moved there.
- `f_customer_profile` now follows `f_repair_payments`. There is one head. Upgrade on an empty database, downgrade to base, upgrade again and `alembic check` are clean on PostgreSQL 18.7.
- The comments that said repairs have no payment record were no longer true and were corrected. The list shows the accepted quote; the page of the visit shows what is due or paid.

## Faults found and fixed

Each of 1 to 4 has a test that failed before the fix and passes after it.

1. **No rollback guard.** An older release would delete an account but leave its name and phone in the database. `rollback.sh` now stops when any customer has saved one of them. `deploy.sh:123`, `DEPLOY.md:355`.
2. **Workshop visits were missing from "My bikes".** A paid service booked without naming a bike, or for a part not yet recorded on a bike, appeared nowhere. These visits now stand with the repairs in "Visits without a bike" / "Các lần đến xưởng không ghi xe". A paid repair is listed once. `backend/tori/repair.py:264`, `frontend/src/my-bikes.tsx:79`.
3. **Checkout ignored the saved name and phone.** It now fills them in, only into empty fields; typed words and drafts win. The profile page and the privacy page say so in both languages. `frontend/src/checkout.tsx:276`, `frontend/src/account-profile.tsx`, `frontend/src/privacy.tsx`.
4. **The share button copied the whole address**, including extras such as an advert's click number. It now shares only the product and its chosen option. No page was found that puts an order, account or visit in a product address. `frontend/src/share-button.tsx:14`.
5. **The merge broke a browser test.** `frontend/e2e/predictions.spec.ts:36` did not answer the new request for visits; the answer was added and no check was changed.

## Checked, no fault

- **Access:** guests, employees of both stores, administrators and locked accounts get 401 on name, phone and service history. Another customer sees only their own data. A foreign origin cannot change anything. The access test for all these roles is new.
- **Phone:** same rule as checkout, including numbers from abroad and other digits. Errors do not repeat what was typed.
- **Bikes:** visits show only after the handover. A returned bike leaves the page together with its visits.
- **Data:** the download has both fields and all visits; deletion clears both fields. They are in no mail and not in the change log, and database errors hide their values.
- **Old orders** stay the same after a name change.
- **Screens:** screenshots viewed at 390 px and 1440 px, with Vietnamese and English and the light and dark theme each seen at both widths. Keyboard use and the accessibility scan are in the browser tests.

## Test results

| Check | Result |
| --- | --- |
| ruff, format, mypy, type check, build | pass |
| Unit tests | 191 passed |
| Full backend suite | 3,052 passed, 1 failed: a restore test that sends a hang-up signal, which my way of starting the suite blocked. All 11 tests of that file passed when started normally |
| 34 browser specs, desktop and phone | 1,091 passed, 17 skipped, 4 failed: two were fault 5, now passing; two are the cash test below |
| 12 more browser specs | 325 passed, 2 skipped, 1 failed: the photo test below |

Two browser tests also fail on `dinh144/repair-pay-0103` without this work, and were left alone:

- `e2e/cash.spec.ts:75` (cards off, guest signs in): 8 of 40 runs fail on both branches. The test reads an answer after the page has moved on.
- `e2e/shop.spec.ts:167` on desktop: 3 of 3 runs fail on both branches here. A photo on the bike list does not load in time. This may be due to the older browser on this machine.

## Open

- **Redraw** `privacy-desktop-linux.png` and `privacy-phone-linux.png` in CI. The privacy text changed again in this review, so pictures drawn from the author's branch would not fit.
- **The rollback guard is strict.** Once one customer saves a name or phone, going back to a release without this feature is refused. This matches the other guards; the way out is a fix forward.
- **Filling in checkout** is a small addition to the author's work. I read it as wanted from the review question; it is commit `9ad68906` if you want it out.
- A repair booked as a guest does not appear after signing in, as on the booking page today.

## Not checked

- Full CI, and the 3D, motion and home page specs.
- A real phone's share sheet, and any browser other than Chromium. The browser here is older than the one the project pins.
- The Android app was not built. The backend test of its API copy passed.
- `rollback.sh` with real containers. The guard's question was tested against the database, and the script was run with a stand-in for Docker.
