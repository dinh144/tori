DONE

# N14: the ideas on the joined release

## State
- `claude/train-main-2`: train-main 4793e44, then screen-walk-joined 615d414, then `main` 45e3255. quote-stock cf9f9dd and
  deletion-notes a674ade were already in. **While this job ran, the joined release reached `main` (PR 155).** The branch is now
  exactly `main` plus screen-walk-joined.
- `claude/ideas-main` (ef5f915): that, plus ideas-joined 2d12750, plus the fixes below.
- One migration head, `f_personal_home`: ... f_review_samples, f_category_names, f_product_views, f_point_offers,
  f_price_suggestions, f_personal_home.

## Conflicts
| File | Solution |
| --- | --- |
| `account.tsx` (screen-walk) | Sign-up pages keep main's wording, sign-in errors come from screen-walk. Its test now expects main's words. |
| `assistant.tsx` (screen-walk) | The chat of PR 89. Its summary already names each bike once. |
| `staff-operations.tsx` (screen-walk) | Both sides. |
| `delivery-trip.spec.ts`, two privacy pictures (main) | Main's version. |
| `orders.py` | The lots of a quote are no longer compared (quote-stock); range and offer are left out of the comparison (ideas). |
| `staff_desk.py`, `staff-orders.tsx` | One row with date, amount and the demo mark. |
| `customer-order.tsx` | Simulated ride and delivery range, see fault 3. |
| `privacy.tsx`, `account-security.spec.ts` | Wording of PR 131 plus "Using data to suggest things to you". See below. |
| `main.tsx` | Pages of main; fit finder and stores load late, as in the speed branch. |
| `DEPLOY.md`, `main.py`, `admin.tsx`, `admin-nav.tsx`, `staff-audit.tsx`, `account_deletion.py`, three test files | Both sides. |

`media.tsx` had no conflict and is the same as in claude/speed-measured: early load and error message are kept.
Privacy: one sentence of PR 131 had to change, because the network address now also counts page views. One line is new: what the
browser remembers, with the assistant chat of PR 89, which no page named. The cash text says "the delivery day the store planned",
because the page now shows a range.

## Faults of the combination, fixed
| # | Fault | Commit |
| --- | --- | --- |
| 1 | An offer for a switched-off service was still shown. Now the next offer that fits takes its place. | 822c1f9 |
| 2 | My bikes linked to the free assessment while it was switched off. Home and My bikes already left out a switched-off free service; tests now hold that. | 822c1f9 |
| 3 | A parcel on the road showed a range of days and the arrival time of the simulated ride. The range now shows only without a ride. | 822c1f9 |
| 4 | Saving an offer whose service was switched off would have changed it to another service without a word. | 822c1f9 |
| 5 | The list of test-ride bikes needed 3 queries, the limit is 2. The limit is unchanged. | 4b60e93 |

Rules of the brief: a paid service is not offered while the bike has its free first-year service (822c1f9). Both switches stand
together above the orders (822c1f9). A switch is hidden until its choice is known, so it never shows "off" by mistake (ef5f915).

## For the owner to know
- The free service lasts a year, so an offer "bike due for service" now reaches only bikes older than a year or whose free visit was used.
- It also stays quiet while the free service is switched off: the bike keeps its visit, it just cannot be booked now.
- With two bikes, the offer comes for the one without a free visit, and says that the other still has one.
- Older offer tests used a bike of 200 days; they now use 400 days, because of this rule.

## Runs
- Migrations: up, check, one down, up; one head.
- Backend, whole suite in CI on 4b60e93: 2330 passed, 9 skipped. Later commits change only the frontend and its tests.
- CI run 51800423778 on 4b60e93: API fuzz, build and 3D green. Browser: 10 failed: 8 expected the old privacy text (fixed in
  ef5f915), 2 are the privacy pictures.
- Local, browser tests outside 3D on 4b60e93: 1036 passed, 13 skipped, 11 failed. 10 fixed in ef5f915; the files passed again.
  The other, "shipping fees: create, move a boundary" (desktop), ran out of time once and passed in 9 later runs. Cause not known.
- `train-main-2`: whole backend suite before the merge of `main` (2206 passed); 11 touched browser files (317 passed, 2 fixed after).
  After that merge only `test_payment_recovery.py` and `delivery-trip.spec.ts`, both passed.
- **Final CI run 51801887486 on ef5f915:** backend 2330 passed, 9 skipped; API fuzz and 3D green; browser 1218 passed, 2 failed: only
  the two privacy pictures. `ci-ok` is red because of them.

## Open
1. **Two pictures must be put in by hand:** `privacy-desktop-linux.png`, `privacy-phone-linux.png`. They are redrawn in CI run
   51798611190 (artifacts `snapshots-1` and `snapshots-3`, kept 3 days; the page has not changed since). This session cannot reach
   the artifact host. I looked at the page itself (English light at 1440 px), not at those files.
2. In the cart all three add-ons can be "store pickup only", because locks, lights and gloves have no recorded weight (from N2).
3. `/api/me/home` works out all suggestions when the account page only needs the switch (from N2).

## Not checked
Real deploy or rollback, live site, Stripe, mail, a real model; Safari, Firefox, screen reader; Android app.
