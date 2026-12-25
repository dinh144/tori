# L6: walk of every screen (25 Dec 2026)

**19 faults are fixed on `claude/screen-walk`; 12 stay open.** The worst open ones: staff cannot take cash on the order page, and one customer's purchase cancels every other open checkout for the same item. I found no security hole.

- **Base:** `dinh144/small-follow-ups` with `dinh144/held-refunds` merged in. The merge had no conflicts.
- **Shop:** ran in a VM with `tori.demo` and `tori.demo --activity`. I added a dollar rate, two discount codes, extra stock and five held refunds straight in the database.
- **No AGENTS.md** exists on this branch, so I followed README, CONTRIBUTING and DESIGN.
- **How:** Playwright took 1,282 pictures of 159 screens and states. Each was checked by script for sideways scrolling, cut text, raw codes, mixed language, console errors and axe rules. I looked at roughly one in six pictures myself (about 210), in both languages, sizes and themes.

## Screens walked
"8" means both languages, both themes and both sizes. "4" means four mixes that cover each value twice.

| Role | Screens | Mixes |
| --- | --- | --- |
| Guest | home, bench, bikes, bike (2), unknown bike, compare (empty, 3 bikes), size finder, riding gear, parts, gear page, workshop, test ride, stores, journal, article, vote, empty cart, empty checkout, privacy, assistant, support, unknown page | 8 |
| Guest | sign in, forgot, reset, verify, both social sign-up pages, security, My bikes, desk sign-in, someone else's order | 8 |
| Guest | cart with goods and service; checkout: contact, pickup, delivery, errors, wrong code, review, free order; result, order; size answer; booked test ride and assessment, reschedule; sign-up, claim and order-access forms | 4 |
| Customer | account (empty, with orders), security, My bikes, support, workshop, test ride, vote, orders (shipped, delivered, booked, collected, returned, cancelled, someone else's), result, handover | 8 |
| Customer | support message, trade-in, return, cancel, warranty form, assistant without a model, handover with a received bike | 4 |
| Staff HCMC, Hanoi | orders, order, pickup queue, both calendars, support, assessments, trade-ins, stock, areas, fees, products, product, CSV, pages they may not open | 8 |
| Admin | all of the above plus photos, categories, discounts, rewards, journal (list, new, edit, preview), revenue, refunds, users, deletions, assistant, change log | 8 |
| Staff, admin | support claim and reply, assessment check-in to quote form, return waiting, open fees and area, held refund with its dialog, handover form, phone menu | 4 |

**Checked and fine:** no page scrolls sideways; no keyboard trap or focus out of view on 8 shop pages; the phone menu of the desk keeps the focus. All 178 kinds of inside links open a page. Revenue on the desk matches the database (65,385,000 taken, 12,710,000 repaid).

## Open faults, worst first
Money, login and permission rules were left alone on purpose.

| # | Weight | Fault | Where |
| --- | --- | --- | --- |
| 1 | High | **Staff are stuck on cash orders.** The page says to take the cash first, then that it cannot record it, so the order can never be handed over. The API can do it (`cash.py:128`, `:199`); the page has no button. Known as issue 11. Picture 6. | order on the desk, staff and admin, all mixes; `staff-orders.tsx:178`, `staff-pickup-queue.tsx:57` |
| 2 | High | **One purchase cancels other people's checkouts.** With 62 in stock, two guests were ready to pay for the same bottle. The first got 201, the second 409 `quote_changed` and had to choose store and time again. The cause is a comparison of exact stock counts. A class ordering together will hit this. | checkout, step 3; `orders.py:340` (`same_cart`) |
| 3 | Medium | **38 product categories have codes for names** ("bib-shorts", "tyre-lever") in both languages. Staff see them in lists and filters. Someone must choose the names. Picture 7. | desk: categories, products; data in `product_categories` |
| 4 | Medium | **The stock list of a store is over 28,000 px tall on a phone** and tells sizes and colours apart only by SKU ("Bell Sidetrack II · TORI-BELL-SIDETRACK-2-1"). The API sends no size or colour. Picture 5. | `/stores`, all; `stores.tsx:115`, `public_stock.py` |
| 5 | Medium | **My bikes says "no photo" for a bike that has one in the shop.** The card reads only reviewed media, and the demo data has none. | `/me/bikes`, handover; `handover.py`, `card()` |
| 6 | Medium | **Orders are named only by a 36-character code.** The customer's list shows no date or goods, so five orders look alike. | `/account`; `account.tsx`, `AccountHome` |
| 7 | Low | A wrong password answers "check your details or request a new link", but sign-in has no link. Left alone because it is login. | `/account/login`; `account.tsx`, `labels.error` |
| 8 | Low | A trade-in photo sent while another is processed fails with 503, and the customer must press again. The text and photo stay in the form. The desk retries by itself. | `/account`; `product_photos.py:140`, `trade-in.tsx` |
| 9 | Low | Rescheduling opens on today, not on the day of the booking. | `/workshop/bookings/:id`; `workshop.tsx`, `SlotPicker` |
| 10 | Low | Two held refunds of the same amount have the same name for a screen reader. | `/admin/refunds`; `staff-refunds.tsx` |
| 11 | Low | The change log can only be filtered by the actor's 36-character ID, while the list shows email addresses. | `/admin/audit`; `staff-audit.tsx` |
| 12 | Low | The desk's stock list shows SKUs without product names. | `/admin/stock`; `staff-stock-balances.tsx` |

## Fixed faults
One commit each, with a test that failed before, unless marked "no test".

| Weight | Fault | Where it showed | Commit |
| --- | --- | --- | --- |
| Medium | On a phone, a long support queue squashed its buttons and cut the text. Picture 1. | `support.css`; staff, 390 | 030a9b6 |
| Medium | The open tab looked like the others | stores, vote, trade-ins, assessments; `theme.ts`; all | 3504f3b |
| Medium | Google and Facebook sign-up pages were only in English | `account.tsx`; vi | 6411ecb |
| Medium | The cart showed the code `quick-check` for a service. Picture 3. | `cart.tsx`; all | be16681 |
| Medium | Signed-in staff were told to reload a cart that can never open | cart, checkout; `cart.tsx`; all | 73b7f3f |
| Medium | A chosen workshop service opened its times out of view | `workshop.tsx`; mainly 390 | c4e76ae |
| Medium | A chosen booking on the desk opened below a list of up to 50 | `workshop.tsx`; all | 9086753, 4922475 |
| Medium | Staff saw a return request with no button and no reason; it now says it waits for an admin. English "kept" is now "confirmed". | `staff-orders.tsx`; staff | f5c7c25 |
| Medium | An empty red error box stood under the warranty form. Picture 2. | `warranty.tsx`; all | 82c720c |
| Medium | The assistant said "no photo" for bikes that have one. Picture 4. | `assistant.py`; all | a8cebc3 |
| Medium | Cancelling an unpaid cash order pointed to a refund section that is not there | `customer-aftercare.tsx`; all | b6eab78 |
| Low | Orders without a bike linked to an empty handover card | `account.tsx`, `order_access.py`; all | c27d131 |
| Low | An order kept the language of the booking for its workshop visit | `customer-order.tsx`, `fulfilment.py` | 6d46c9d |
| Low | The fees page was headed `an-giang` instead of the province | `delivery-fees.tsx`; all | b2215f4 |
| Low | Dates as `2026-12-24` or `1/1/00`: rate, checked price, discounts (discounts: no test) | `rate-credit.tsx`, `admin.tsx`, `admin-discounts.tsx` | c426ffd, 8cdcc9a, 04ffa21 |
| Low | The summary for staff named one bike several times | `assistant.tsx`; all | 20b4ca4 |
| Low | The refresh button touched the form above it | `tokens.css`; order page | d59e8f8 |
| Low | Two links ran together: "bảo hànhPhiếu bàn giao" | `handover.tsx`; My bikes | 50bf6a3 |
| Low | Forms touched what followed them (no test) | desk: assistant, categories, photos | 0a7cdd2, 825349b |

## Tests
- **Backend:** all 1,181 tests pass. Ten needed a second run, because I had left `DATABASE_URL` unset. Ruff and mypy are clean.
- **Browser:** all pass except one; 13 are skipped. Bench and one cart test needed a second run: my browser path, and a date format I had changed (`shop.spec.ts:70` now expects "Dec 20, 2026").
- **Still failing:** `shop.spec.ts:36` on desktop, a photo in the bike list that does not load in time. It fails the same way without my changes.
- **Unit tests:** 35 pass, and the build is clean. The screenshot tests run only in CI.

## Not reached
- Card payment: the build has no Stripe key, so the card form never opened. Orders were placed with a 100% code.
- Real Google or Facebook sign-in, links from real mails, answers from the AI model, AR, and the 3D viewer beyond opening it.
- Sending and accepting a repair quote, an exchange, a full account deletion, retrying or closing a refund, publishing an article. I opened the forms but did not finish these.
- The Android app and the live site.
