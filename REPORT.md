DONE

# N21: join the finished feature branches, branch `claude/train-2` (tip 438b54b5)

**All six branches are joined on today's `main`. Only pictures are still red: two of the privacy page and nine of the Android app.
They must be looked at and committed by hand.**

`main` moved twice while I worked (PR 153 payment status, PR 159 release 1227). Both are merged in.

## Merges, each a real merge commit
| Commit | Branch | Conflicts |
| --- | --- | --- |
| 1fd0505c | a11y | 1 file |
| 4aac549c | ideas-main | 8 files |
| f5a4582b | counter-fixes | 8 files |
| f01e36a6 | desktop-app | README only; the counter page is the repaired one |
| 24acd087 | vietqr-fixes | 8 files |
| b273473b | android-next-2 | none |
| b2d9cd8b, d805b22b | main, twice | 2 and 8 files |

Migrations, one line, one head: ... f_category_names, f_deposit, f_product_views, f_point_offers, f_price_suggestions, f_personal_home,
f_counter_sales, **f_bank_transfer**. Point offers, price suggestions and bank transfer stay off until somebody switches them on.

## Money-related conflicts, please review
| Where | Solution |
| --- | --- |
| `aftercare.py` `reserve_refund` | Main's split over two payments (deposit, cash). A part that came by bank waits for staff, as in vietqr. |
| `orders.py` `start_order` | The limit on open orders counts cash and deposit orders, not bank orders. |
| `fulfilment.py` order view | Deposit, bank, offer points and payment status side by side. |
| `deploy.sh` rollback questions | Deposits, point offers and bank transfers: all three stay. |
| `checkout.tsx`, `customer-order.tsx` | Deposit notes, offer points, bank panel, returned parcels. No card link for a bank order. |
| `policies.tsx`, `privacy.tsx` | Main's rules plus the new sentences of ideas and vietqr. |
| `cash.py` (no conflict, read) | The till counts only the rest of a deposit order, not the card part. Now held by a test. |

## Faults fixed
| Fault | Commit |
| --- | --- |
| **Git showed no conflict:** the migration of vietqr put back the payment rule from before deposits. The rest of a deposit could not be collected. | 24acd087 |
| A bank order with a wrong transfer said "payment being checked, do not pay again" while it still waited for the right amount. | b2d9cd8b |
| An unpaid bank order told the customer to resume card payment. Its test came with the fix and was not seen red. | b2d9cd8b |
| The mail about a returned parcel told a bank customer that the money goes back to a card. The checkout text now fits too (no test for that line). | d805b22b |
| The size finder opened slowly from the 3D page: 1.7 to 6.8 s on a slowed processor, 0.5 to 1.8 s now. ideas-main loaded it late to save 2.4 kB. | 3c4f7a8a |
| `/api/stock` answered 503 to text with a NUL character, also on `main`. Now 422. | 961ad4e5 |
| **Also on `main`:** a demo test fails every day from 17:00 to 24:00 UTC, because it is already tomorrow in Vietnam. A deploy in these hours stops there. | 438b54b5 |

Tests only: the counter scan now comes as fast as a scanner sends it (3 of 40 failed before, also on counter-fixes alone; now 40 of 40: c5f3c35e).
A check for a phone number no longer trips over random ids (3c4f7a8a). The API fuzz runs with bank test settings, so these routes are really
tried (961ad4e5). Two older tests also expect the amount that main added to the account export. The app's copy of the API was made
anew: calls and bodies are the same, answers only gained fields.

## Runs
| Check | Result |
| --- | --- |
| Migrations after each merge with a new one and after `main`: data of `main` with 149 demo orders, up, check, one down, up | Passed, one head |
| All 107 check rules of the models against the migrated database | Equal |
| **Whole backend suite, CI run 51821482758 on the tip** | 2596 passed, 9 skipped |
| **Whole browser suite, same run, pinned browser, 3D included** | 1411 passed, 2 failed: the two privacy pictures |
| API fuzz as customer, staff and administrator, build and unit tests, same run | Green |
| Backend suite after counter-fixes, local, Postgres 18.7 | 2464 passed |
| Browser, touched files, local: after a11y; after android-next-2; after each `main` | 395, 528, 317 and 464 passed, none failed |
| Android workflow 51816868640 on d805b22b | 129 of 138 passed. The 9 others are the known pictures; lint and APK did not run after them |

## Open
1. **Privacy pictures:** the text changed on purpose. New ones are in CI run 51816870689, artifacts `snapshots-1` and `snapshots-3`, kept until
   28/12/2026. I cannot reach the artifact host, so I have not seen them. `ci-ok` stays red until they are committed.
2. **Join next:** `claude/ideas-fixes` (N23, money review of the ideas) conflicts in 6 files, among them `fulfilment.py`, `deploy.sh` and `checkout.tsx`.
   `claude/android-checked` (N25) conflicts only in `openapi.json`: make it anew with `PYTHONPATH=. uv run python tests/test_mobile_contract.py`
   in `backend/`. `claude/steady-tests` (N24) joins without a conflict. All three were still being worked on, so I left them out.
3. The app calls a paid deposit "Not paid yet" (the amount left is right). `claude/android-checked` has the repair.
4. The app shows "Resume card payment" for a bank order; the page behind it leads to the QR code. Only matters once bank transfer is on.
5. Failed once in CI and passed in the other runs: `staff-revenue.spec.ts:115` (`claude/steady-tests` has a repair of that chart) and
   `test_assistant_ai.py::test_dropped_questions_count_in_the_share_of_an_address` (a timeout; cause not looked for).
6. The open points of the reports N7, N14, N18, N19, N20 and N22 stay.

## Not checked
- A real deploy or rollback, the live site, Stripe, SePay, mail, a real model. Safari, Firefox, a real phone, scanner or printer.
- The backend suite was not run on its own after a11y, ideas-main and desktop-app; it ran on the merges that followed.
- The browser tests of ideas-main, counter-fixes, desktop-app and vietqr ran together after the sixth merge, not after each one.
- Local browser runs used Chromium 1243, not the pinned version; CI uses the pinned one.
