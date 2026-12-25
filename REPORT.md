DONE
Merge: yes, from `claude/ideas-fixes` (not from `claude/ideas-main`), once the two privacy pictures are redrawn (Open 1).

# N23: money review of the ideas

## State
- `claude/ideas-fixes` 1b7fcac = ideas-main ef5f915 + main 65270aa (releases 1226 and 1227, merged in two steps) + the repairs below.
- One migration head, `f_personal_home`. `f_product_views` now follows `f_deposit`: ... f_category_names, f_deposit,
  f_product_views, f_point_offers, f_price_suggestions, f_personal_home.
- `f_point_offers` and `f_personal_home` were changed in place (defaults). A test database that already ran the ideas must be made anew.

## Faults repaired, each with a test that failed first
| # | Fault | Commit |
| --- | --- | --- |
| 1 | Consent: both personal switches were ON for every customer, so offers and the home block were worked out, and an offer was stored in quotes, before anybody agreed. Both are now off until the customer turns them on; the cart leaves the own bikes out until then. | 3d6b920 |
| 2 | An offer in a quote was not limited to customers: a staff account could get one it was never shown. | 3d6b920 |
| 3 | A quote keeps the offer with the date of the last visit or purchase. The export left it out and account deletion left it in the quote. An order keeps its own copy, for the books. | 3d6b920 |
| 4 | A service with price 0 took the offer but never booked the points, and the budget stayed used for ever. | e80ad25 |
| 5 | After part of an order, or its service, was cancelled, the order page still promised the points and the budget stayed used until the rest was handed over. | 9f8d98b |
| 6 | The account page spoke of point offers while the shop ran none. Nothing is shown now, except to a customer who still has the switch on. README and privacy text say that both are off at first. | f8c7bce |

## Answers to the questions of the brief
- **Two reductions:** an offer never lowers a price; it gives points later. An accepted suggestion changes the price itself. But a code,
  points or trade-in credit still work on that lowered price, see Open 2.
- **Negative or changed total:** none found. An offer is not part of any total; a quote with an old price is refused.
- **Points twice:** no. One claim per customer and offer, one per order, one ledger key.
- **One amount:** order placed before a price change, then paid, cancelled and refunded: quote, order, payment, item and refund agree.

## Situations tested on Postgres 18.7 (`backend/tests/test_ideas_money.py`)
| Situation | Result |
| --- | --- |
| Order against changed points, an ended offer, or the customer's own switch | The order keeps what the quote said, or gets `quote_changed`. Both outcomes seen. |
| Order against an accepted lower price | Old price throughout, or `quote_changed`. Both outcomes seen. |
| Two tabs | One order, one claim |
| Collection against cancel | One outcome; points or budget follow it. Both outcomes seen. |
| Card payment under review, offer ended meanwhile | The claim waits; paid books it, closed frees it once |
| Deposit order (120,158,574 dong): collect, cancel, refuse, expire | Points only after the rest is paid; else budget and whole deposit go back once |
| Cash order: collect, cancel, expire | The same |
| Trade-in credit | The least amount counts after the credit |
| Card parcel that nobody takes (new in release 1227) | The offer is freed when the parcel turns back |
| Partial return, refused return, fitted goods returned | Held before this review (`test_point_offers.py`), still holds |

## Runs
- On 1b7fcac (final): whole backend suite 2532 passed; ruff, format and mypy clean; migrations up, check, one down, up, one head.
- On 1b7fcac: browser suite without the 3D group 1165 passed, 13 skipped (the picture comparisons run only in CI); frontend build
  and 42 unit tests passed.
- On f8c7bce (before release 1227 was merged): 3D and motion group 134 passed, 3 skipped. Not run again after that merge.
- The race tests ran 3 more times on the final code, all passed.
- No CI run: everything above ran in this session, with the installed Chromium.

## Open
1. **Privacy pictures:** `privacy-desktop-linux.png` and `privacy-phone-linux.png` must be redrawn in CI. The text changed again, so
   the pictures of N14 no longer fit. `ci-ok` stays red until then.
2. **Owner decides, codes on a lowered price:** a discount code, points or trade-in credit also apply to a price lowered by a suggestion.
   The final amount can go below the lowest price and past the largest percentage set there. Those limits bind the price only.
3. **Owner decides, value of an offer:** the reward rules cap points at 10 percent back; offers have no such cap. An administrator can
   publish an offer that is worth more than the purchase it asks for. The budget still limits it.
4. **Owner decides, what is not off by default:** the popular sort, page view counts, cart add-ons, delivery range and the next service
   date have no shop switch. Add-ons count the orders of all customers without asking; names are never shown and a pair needs 3 buyers.
5. Price suggestions cannot be switched off once limits are saved, and no page raises a price again.

## Not checked
Live site, deploy and rollback, Stripe, mail, a real model, the Android app, Safari, Firefox, a screen reader.
