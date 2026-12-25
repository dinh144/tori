# N2: the new ideas joined (`claude/ideas-joined`, head `2d12750`)

All six branches are in. None stays out: every "merge no" in L1 to L7 is about the base not being on `main`,
and every fault those reviews found in the features was already fixed on the branches.
The base is `origin/dinh144/demo-history` (`6137aa5`), as asked. **It does not merge into `main` yet**: see "Open", 1.

## Merges

Each branch has one merge commit, was tested right after it, and was pushed.

| # | Branch | Merge | Conflicts and how they were solved |
| --- | --- | --- | --- |
| 1 | `claude/popular-sort` | `4574dcc` | none |
| 2 | `claude/delivery-and-offers` | `303c8e6` | `main.py`: both imports kept |
| 3 | `claude/price-suggestions` | `b8d98f0` | `main.py`, `admin.tsx`, `staff-audit.tsx`, `checkout-fixture.sql`: both sides kept |
| 4 | `claude/predictions-20261225` | `a34a440` | `accessibility.spec.ts`: one list with both new pages |
| 5 | `dinh144/cart-addons-personal-home` | `0df8863` | `README.md`, `main.py`: both kept. `privacy.tsx`: suggestions line added, longer network address line kept |
| 6 | `claude/speed-measured` | `a1b01e3` | `bench.py`: both changed the same loop. The single query now sits in `every_card`, so cart and home use it too |

Migrations, one line and one head: `f_email_stops`, `f_after_sale`, `f_product_views`, `f_point_offers`,
`f_price_suggestions`, `f_personal_home`. This base has no `f_launch` and no `f_service_active`; they come with `main`.
After every merge: upgrade, check, one step down, up again, all clean.

## Faults that showed only in the combination, fixed

| Fault | Fix | Test |
| --- | --- | --- |
| **Two last visits for one bike.** The account said "last in our workshop 17 Oct", My bikes said 18 Oct. The offer did not see a repair that follows an assessment. It also came while a repair was already planned. | `0959b11` | `test_an_offer_and_my_bikes_name_the_same_last_visit` |
| **Two offers for the same thing.** In the demo history all 9 customers who got points for a paid service still had the free first-year service. The offer now says that it is paid and links the free one. | `0959b11` | `test_a_service_offer_names_the_free_visit_that_is_left`, `point-offers.spec.ts` |
| An exchanged bike had two "received" dates on one card, and the offer used the older one. | `0959b11` | `test_a_swapped_bike_and_the_repair_after_it` |
| My bikes called the last service "the last workshop visit", though it does not count a check without repair. It now says "service or repair". It also names the last day of the free service, as the home page does. | `0959b11` | `predictions.spec.ts`, `test_maintenance.py` |
| Account deletion reset the suggestion switch but not the offer switch. | `0959b11` | `test_account_deletion.py` |
| The switch said "on the home page" but also rules the cart. It now says "Use my orders and bikes for suggestions". | `0959b11` | `suggestions.spec.ts` |

Five tests were wrong, not the shop:
- `test_popularity.py` failed by chance: the database ignores "-" when it sorts, Python does not (`89c6560`).
- Its robot test failed after other files, which left a second user agent in shared headers (`a8ed1d7`).
- `rewards.spec.ts` took the offer form's check box "Đang bật" for the reward status, so it passed without
  rewards being on and failed once an offer existed. It now reads the status line (`a8ed1d7`).
- `price-suggestions.spec.ts`: desktop and phone left out the same product, so the second one failed when both met in one shop (`2d12750`).
- `order-states.spec.ts` measured two boxes at different moments while a font loaded (`2d12750`).

## Do the parts agree?

- **Too much at once?** Home shows at most 3 free services and 3 items, the cart 3 items, the account 1 offer. Acceptable.
  The account page is the crowded one: about 3,500 px on a phone, with the suggestion switch at the very bottom.
- **Page jumping:** none found. With the home block held back and then released, what was on screen did not move
  (phone and desktop, with and without motion, three scroll positions). Late cart add-ons are covered by a test.
- **Requests to the API on a phone:** home 13 (1 new), bike page 14 (2 new: view count, delivery range), cart 4 (1 new),
  account 7 or 8 (2 new), My bikes 3 (1 new). All pages together: home 33 requests, bike list 47.
- **Privacy page:** it is now complete for these features and in one voice. One new part, "Using data to suggest things to you", holds
  suggestions, offers, the next service date and the counts for forecast and prices. Trade-ins and what the browser
  remembers were missing and are added.
- **One switch or many?** Two today: suggestions (home and cart) and point offers. The next service date has none.
  The privacy page says so. One switch would be clearer, see "Open", 2.

## Open, for a decision

1. **Joining with `main`** (`b7e262c`): 14 files conflict, 8 of them from the base alone. The new ones are `main.py`, `test_staff_orders.py`,
   `admin.tsx`, `media.tsx`, `privacy.tsx`, `staff-audit.tsx`. Set `down_revision` of `f_after_sale` to `f_service_active`, and of
   `f_product_views` to the last migration of the joined release. Join after N1.
2. **One place for both switches.** Both choices could stand together near the top of the account page, or become one.
   One switch needs a migration and a rule for people who set the two differently.
3. **Should a paid service be offered while the free one is unused?** Now both are shown. Holding the offer back is a
   small change, but it silences service offers for most first-year customers.
4. After the join with `main`, an offer for a service that was switched off must be skipped (`current_offer`), as L2 said.
   Check the free service on home, account and My bikes for the same.
5. An offer counts the days an administrator typed; My bikes uses the interval of the kind of bike. An offer can
   therefore come months before the estimated date.
6. In the cart I looked at, all three add-ons were "store pickup only", because locks, lights and gloves have no recorded weight. One press
   ends home delivery. The page says it; recording weights would solve it.
7. `/api/me/home` works out all suggestions when the account page only needs the switch.
8. `privacy-desktop-linux.png` and `privacy-phone-linux.png` must be redrawn on CI (`update_snapshots`).

## Runs

- Backend, whole suite on `d86af13`, Postgres 18.7: 1292 passed. `ruff`, `ruff format`, `mypy`, `alembic check`: clean.
- Frontend: build and `tsc` clean, 36 unit tests passed.
- Browser, whole suite on `d86af13`, desktop and phone: 900 passed, 16 skipped, 2 failed. Both were faults of the tests and are
  fixed in `2d12750`; the two files then passed (66). The whole suite was not run again after that commit, which changes only tests.
- `shop.spec.ts:36`, which L5 and L6 saw fail, failed in the two early runs here and passed in the last one.
- Node 24, pnpm 12.30.1. Chromium build 1243, not the pinned 1259.

## Not checked

The branch joined with `main`. A real deploy or `rollback.sh`, the live site, real Stripe, mail or model calls.
Safari, Firefox, a screen reader, the Android app, a slow server. The screenshot tests run only on CI.
By eye I saw the offer, next service, cart and privacy page: phone in Vietnamese and light, desktop in English and dark.
