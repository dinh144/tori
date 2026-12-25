# N5: walk of the new ideas (`claude/ideas-walk`)

Three faults are fixed, each with a test that failed before. The rest is listed below for a decision; the first two are the ones a customer would notice most.
The branch starts from `claude/ideas-joined` (`2d12750`). It is not joined with `main`: `main` has moved since (it now holds the after-sale services and the assistant search), so the conflicts named in the N2 report still have to be solved first.

## Fixed

| Commit | Fault | Test |
| --- | --- | --- |
| `c9a9553` | **A child's helmet was suggested to adults** who own a gravel, folding, city or electric bike ("often bought with CamelBak Podium"). It came from parents' orders. Now it needs a child's bike in the cart or in "My bikes". | `test_a_childs_helmet_is_only_offered_beside_a_childs_bike` |
| `08d32f2`, `cd568ed` | **"Most popular" ranked by simulated views and orders without saying so.** The list now carries "Dữ liệu demo" / "Demo data". New `GET /api/popular-sort` answers only yes or no, no count. | `test_the_popular_sort_says_when_it_rests_on_demo_data`, `popular-sort.spec.ts` |
| `ca1679f` | **"My bikes" jumped on a slow phone** when the service date came after the card. Both now appear together; if the date cannot be read, the bike still shows. Layout shift 0.144 before, 0.027 after. | two tests in `predictions.spec.ts` |

## What a customer could find pushy, confusing or untrue

Worst first. Nothing here is changed.

1. **Pushy: "A basic for every ride" for a helmet of 7,500,000 VND** (Fizik Kudo) beside a sensor of 1,100,000. A road bike gets one of 4,990,000 while the shop has one of 2,400,000. The rule takes the best seller, not the cheapest. *Advice: the cheapest for "basic".* An existing test (`test_one_buyer_does_not_change_which_product_is_shown`) fixes today's order, so this is your decision.
2. **Untrue without a mark:** those best sellers are chosen from demo orders too, but only "often bought with" says "demo data".
3. **Confusing: "This bike was serviced or repaired 2 times, more often than that, so we count 60 days."** Two early repairs halve the interval and the page then says "was due". It reads like a reason to sell a service.
4. **Confusing: a paid service with points beside the free one.** The offer says so and links the free one, but the paid one stands first. N2 asked this too.
5. **Confusing: a service offer says "Returning the goods can take these points back".** There are no goods in it. The sentence is true only when the same order has goods.
6. **Confusing: the product page starts with Hanoi, "Expected Dec 26 – 28"**, for a visitor from anywhere, because Hanoi is the quickest area. For Da Nang, checkout then says Dec 28 – Jan 2. *Advice: ask for the area first.*
7. **Untrue in the demo: "Inspection, Dec 25" for a bike received on Jul 7.** The handover ledger cannot be backdated (`demo_life.py`, `check`). Only demo customers have it.
8. **Demo tracking numbers** (`DEMO-demo-activity-order-378`) stand after the plain words "Tracking number". Only demo customers and staff can see them.
9. **Useless: "An offer for you: There is no offer for you right now"** with a button to turn offers off, for a customer without orders.
10. **Odd: a phone holder for a child's 20-inch bike**, because the handlebar fits.
11. **"Most popular" counts as a filter**: the phone shows "Filters (1)", and "Clear filters" also drops the order.
12. For a road bike, all three cart add-ons are "store pickup only", as N2 said. One press ends home delivery; the page says it.

Staff side: price suggestions fill 21,000 px on a phone (23 cards). The forecast table breaks "same as last month" into one word per line at 390 px in English.
The desk still cannot record cash. That comes with `cash-on-web`.

**Already fixed on `dinh144/screen-walk-joined`, so left alone:** two links that run together on "My bikes", the raw date in "vietcombank · 2026-12-25", "Handover Card" for orders without a bike, "Refresh status" touching the form above it.

## The walk

- `tori.demo` and `tori.demo --activity` (400 orders) on Postgres 18.7. I added a dollar rate, reward rules, two point offers and price limits, and gave the demo customers a local password.
- People: guest, new customer without orders, three customers with a bike (one overdue, one with a child's bike, one with a parcel on its way), store staff, administrator.
- Pages: home, bikes, popular sort, bike, gear, cart, three checkout steps, account, My bikes, order, privacy; on the desk orders, order, prices, forecast, rewards, revenue, change log, products.
- 390 and 1280 px, light and dark, Vietnamese and English: 376 pictures. I looked at all of them on contact sheets, most at 36 to 62 % size. Of long pages the sheets show the top 2,000 to 4,600 px.
- By script on every picture: no sideways scroll, no cut text, no axe fault (WCAG A and AA), no script error. Expected 401 answers for guests. One 404 in one checkout picture (new customer, 390, light, English) did not come again in the other seven; not traced.
- Store staff get "Access denied" on prices, forecast and rewards, and do not see them in the menu.

Slow phone (4 times slower processor, 1.6 Mbit/s, 150 ms), time until the new part is there:

| Page | First paint | New part | Requests | Layout shift |
| --- | --- | --- | --- | --- |
| Home, customer | 3.2 s | 3.5 s | 33 | 0.007 |
| Bike page, delivery range | 3.0 s | 5.1 s | 55 | 0.022 |
| Cart, add-ons | 3.0 s | 4.4 s | 24 | 0 |
| Account, offer | 2.9 s | 4.9 s | 31 | 0.004 |
| My bikes, before / after the fix | 2.9 s | 4.3 / 3.8 s | 19 | 0.144 / 0.027 |
| Desk: prices, forecast | 4.3 s | 6.0 / 5.1 s | 38 | 0.140 (the header, on every desk page) |

## Runs

On the last commit, `cd568ed`:

- Backend, whole suite, Postgres 18.7: 1294 passed. `ruff`, `ruff format`, `mypy`: clean. No migration was added; one head (`f_personal_home`): upgrade, check, one step down, up again, all clean.
- Frontend: `tsc` and build clean, unit tests passed.
- Browser, whole suite, desktop and phone: 909 passed, 16 skipped, 1 failed. `bench.spec.ts` needed a second run, because it starts its own browser and could not find it in this machine.
- The failure is `shop.spec.ts:36` on desktop. It fails the same way on `claude/ideas-joined` without my changes; L5, L6 and N2 saw it too.
- Node 24, pnpm 12.30.1. Chromium build 1243, not the pinned 1259. The screenshot tests run only on CI.

## Not checked

The branch joined with `main`. Card payment (no key in this build), so checkout was walked up to the review step. Sending an offer through to booked points, applying a suggested price.
The live site, real mail or model calls, Safari, Firefox, a screen reader, the Android app.
