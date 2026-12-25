DONE

# N4: tests that do not catch faults (branch `claude/stronger-tests`)

**I put 239 small faults into the code, one at a time. The old tests missed 102. New tests now catch 69 of those. Of the other 33, 30 change nothing a user could notice and 3 are small gaps left open.**
No fault was found in the shop itself: every new test passes on the present code. Only tests changed; no product code, no migration.

Base: `origin/main` 65270aaa instead of `claude/train-1`, because `dinh144/guard-tests` is merged there. Report C's rows were not written again.

## Numbers

| Area | Faults | Caught before | Caught now by new tests | Left |
| --- | --- | --- | --- | --- |
| Cash | 22 | 11 | 3 | 8 |
| Held refunds | 8 | 5 | 1 | 2 |
| Trade-in credit and rules | 27 | 22 | 3 | 2 |
| Delivery trips | 12 | 7 | 4 | 1 |
| Support and store rights | 20 | 12 | 7 | 1 |
| Warranty | 20 | 15 | 3 | 2 |
| Repair quotes | 26 | 13 | 12 | 1 |
| Staff desk | 20 | 15 | 3 | 2 |
| Handover | 28 | 13 | 11 | 4 |
| Reviews and samples | 13 | 8 | 2 | 3 |
| Assistant limits | 13 | 6 | 6 | 1 |
| Row locks and races | 30 | 10 | 14 | 6 |

## Closed: what could have broken without a red test

| Risk | What would have gone wrong | Test file |
| --- | --- | --- |
| High | An order link opens the support chat of any other order, or works after it has expired | `test_support` |
| High | A refund that Stripe may already have paid is paid again by hand | `test_held_refunds` |
| High | A cash parcel is refused as a paid one: the goods are stuck and the cash stays due | `test_card_parcel_back` |
| High | Credit is not given back when only an accessory is kept; an order uses an amount the store has just lowered | `test_after_sale` |
| High | A customer reviews a purchase that is not theirs | `test_reviews` |
| High | A customer opens the road to another customer's address | `test_delivery_trips` |
| High | Two workers send the same mail or handle the same payment event | `test_race_guards` |
| High | Two administrators remove each other at the same moment | `test_race_guards` |
| High | A repair uses more parts than were held, parts another order holds, or parts without proof that they fit | `test_repair_guards` |
| High | A repair is booked outside opening hours, or billed for more minutes than were agreed | `test_repair_guards` |
| Medium | A bike counts as received before it is collected, so warranty and "My bikes" open too early | `test_handover_guards` |
| Medium | A service entry names another bike's, another store's or an unfinished visit (no test ran these lines before) | `test_handover_guards` |
| Medium | A part is recorded on a returned bike or on one from another store | `test_handover_guards` |
| Medium | One key sent twice hides a second parcel or a second cash refund | `test_card_parcel_back`, `test_cash` |
| Medium | Stock, workshop hours, codes, pickup slots, quotes and support hours: the later of two people overwrites the first | `test_race_guards`, `test_support` |
| Medium | An order or a pickup takes a slot or a delivery area that is just being closed; a vote counts after its round | `test_race_guards` |
| Medium | A store that only sent goods reads the return reason and the pickup time | `test_desk_pickers` |
| Medium | One answer of the assistant lowers what every other address has used of the daily cap | `test_assistant_ai` |
| Medium | The daily purge ends the session of a guest with a visit, or stops at a cart with a service in it | `test_abuse_limits` |
| Medium | A deposit order's warranty starts at the order, not at the handover; a warranty request goes to the wrong store | `test_deposit`, `test_warranty` |
| Low | Ride of a returned or delivered parcel goes on; road of a ward in another province; samples before real reviews | `test_delivery_trips`, `test_reviews` |

One old test was weaker than it looked: `test_two_admissions_around_midnight_cannot_pass_the_monthly_cap` caught a missing lock when run alone, but not after the rest of its file. It now catches it both ways.

**An old test that fails every evening, also on `main`.** The demo history tests took "today" from UTC, the shop takes it from Vietnam. `test_demo_activity_rerun_finishes_an_order_a_crash_left_half_done` was red after 17:00 UTC (midnight in Vietnam) and green with the machine set to Vietnam time. Fixed in the last commit of the branch, in all seven places. The shop itself is right.

## Left, and why

| Fault | Why no test |
| --- | --- |
| Cash: payment method, parcel state and refund owner checks (5), key per parcel (1) | The store, parcel, order state or settlement key check refuses the same request; a cash order has one parcel |
| Cash and refunds: lock on refund, slot or payment (3); held refund status (1) | The order or refund lock is already held; the two reasons exist only with that status |
| Credit: owner in the search for the old bike's order; photo without content | The credit's own id is searched; a database rule refuses the photo |
| Trips: "order accepted" before a start | An unpaid parcel is not "preparing", so it cannot leave |
| Warranty: "order accepted", capital letters in a brand | "Handed over" checks it; the unique index ignores capitals |
| Repair: report before the start | The clock check beside it refuses it |
| Desk: discount in the trade-in rights | An order with credit is collected at one store |
| Handover: "delivered", "kept", lock on the checkout | The delivery date, "received" and the order lock do the same |
| Reviews: "delivered", "collected", "kept" (3) | The delivery date, the history entry and "received" do the same |
| Assistant: day in the give-back | The name of an address is new every day |
| Locks: checkout, units, cart, mail proof, trade-in photo, discount code (6) | The lock on the order, the account or the discount rules is held first |
| **Open, low:** desk page shows a transfer between two other stores | Needs an order over three stores; the test shop has two |
| **Open, low:** desk offers to link a part to a bike of another store | Saving it is refused, and that is tested now |
| **Open, low:** same message id from two people in one chat | The ids are random |

## Run

- Before the work, on `main`: 2371 backend tests passed.
- Each fault ran in its own copy of the code with its own Postgres 18.7 database, against every test that reaches the changed line. Locks: only against tests that run things at the same time.
- After the work: 2406 of 2407 backend tests passed. The one failure was an old test, see below; after its fix I ran the 12 tests of its three files again (all passed), not the full suite.
- Every new test was seen red on its fault and green without it.
- ruff, ruff format and mypy (strict): clean.

## Not checked

- The demo and assistant-answer test files (`test_demo_*`, `test_assistant_eval`) did not run against the faults: up to 90 seconds each. A fault that I call missed may be caught there.
- Mails, `stripe_adapter`, `account` and `admin_audit` beyond the locks above; frontend, browser tests and mobile.
- Password hashing was made cheap in the copies, to save time. The normal runs use the real one.
