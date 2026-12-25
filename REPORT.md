# N1: the joined release, branch `claude/train-1` (tip `3589f63`)

All 12 branches plus `trade-in-rules` are joined, one merge commit each, and `main` bd55106 is in (with PR 89, 107, 112 and 131, which landed while I worked). **One backend test is red and needs your decision; everything else passes.**

## Decision for you: the assistant's daily cap
`test_spending_is_capped_unless_an_admin_chooses_otherwise` wants one question to hold back at most 1/50 of the daily cap. PR 89 doubled that hold to US$0.048, so 50 questions hold US$2.40 against the US$2 cap of assistant-limits. Most of the hold is given back after each answer (about US$0.001 is spent). Either raise the default cap to US$2.50 or more, or accept 1/40 in the test. I did neither: one spends your money, the other loosens a test.

## Read this before landing one by one
**Land the joined branch in one release, or change the migration parents first.** The migration line in RULES.md puts `f_delivery_trips` and `f_trade_in_rules` before `f_deletion_notes` and `f_assistant_limits`, but the N1 order lands those two later. I tried it: a database upgraded at the `assistant-limits` merge and then at the tip reports `f_review_samples` as its version and has no `delivery_trips` table. The upgrade gives no error. In one release, the upgrade is clean. (Tried before `f_knowledge` joined the line; the order of the others is unchanged.)

| Migration | Parent on `claude/train-1` | Parent if each branch is deployed alone in the N1 order |
| --- | --- | --- |
| `f_after_sale` (already in `main`) | `f_knowledge` | `f_knowledge` |
| `f_deletion_notes` | `f_trade_in_rules` | `f_after_sale` |
| `f_assistant_limits` | `f_deletion_notes` | `f_deletion_notes` |
| `f_delivery_trips` | `f_after_sale` | `f_assistant_limits` |
| `f_trade_in_rules` | `f_delivery_trips` | `f_delivery_trips` |
| `f_review_samples` | `f_assistant_limits` | `f_trade_in_rules` |

## Merges
"Touched tests" are the backend and browser test files that the merge changes. Screenshot tests are not in them.

| # | Branch | Merge | Conflicts and how they were solved | Touched tests |
| --- | --- | --- | --- | --- |
| 1 | after-sale-joined 9b2dae2 | 7015ed6 | none | full backend 1172 passed; browser 286 passed, 1 timeout (a) |
| 2 | recent-password-grant-export 3b8014e | 29a452e | `test_account_deletion.py`, `staff-desk.spec.ts`: kept both sides | passed |
| 3 | eyes-fixes 426db7c | caed69e | `f_after_sale` parent: ours. `customer-order.tsx`, `staff-orders.tsx`, `workshop.tsx`: theirs. `after-sale.spec.ts`: both, with their date texts | passed |
| 4 | small-follow-ups a801ac4 | 9e8749f | none | browser passed; 4 mail tests failed (b) |
| 5 | held-refunds e25062b | 56cee55 | none | passed |
| 6 | deletion-notes 803cb76 | b34d663 | `privacy.tsx`: both sentences (votes and payment references) | passed |
| 7 | assistant-limits e6856b7 | 1793f1f | two privacy screenshots: theirs. Migration parent changed | passed |
| 8 | delivery-map-2 16f8f05 | 9028fd2 | `account_mail.py`: their simulated-delivery text, then our `order_locale`. `main.py`: both routers. Migration parents changed | passed |
| 9 | cash-on-web f8ae3f8 | 9cfdac8 | none | 1 backend test and 1 browser test (4 runs) failed (c) |
| 10 | trade-in-rules 745f4ff | a5ca3d5 | see below | passed |
| 11 | demo-history 6137aa5 | 293ee5c | `demo_activity.py`: our tracking text "Dữ liệu demo" and their missed visits | passed |
| 12 | staff-charts 8928d4b | b1894fb | `customer-order.tsx`: order date, then the refused handover | passed |
| 13 | product-reviews f6d521f | a366551 | `account_deletion.py`, `account-security.spec.ts`, `admin-nav.tsx`, `admin.tsx`: both. `demo_activity.py`: their reviews. `privacy.tsx`: votes, references and display names. Screenshots: theirs. Migration parent changed | passed |


Later merges, because branches moved:

| What | Merge | Conflicts and how they were solved |
| --- | --- | --- |
| `main` 070e98c (social sign-in) | 0ba2f36 | `account.tsx`, `THIRD_PARTY.md`: both sides |
| after-sale-joined b3cbf95 (chatbot, policy pages) | 633dbb0 | `assistant.tsx`: theirs, since the chat moved to `chat.tsx`; the limit messages, the bikes for a busy minute and the size names of our branches were carried over there. README: our caps with their US$0.048. `assistant.spec.ts`, `test_assistant_ai.py`: both |
| `main` 34268b4, then bd55106 | fc170c1, then the merge before `3589f63` | none |
| deletion-notes dadb3fe, then a674ade | a41e3a6, 3589f63 | `privacy.tsx`: all sentences. Imports: both. Screenshots: theirs |

- **(a)** `checkout.spec.ts:377` hit its 30 s limit while other suites used the same 4 cores. It passed in the final full run.
- **(b)** Test order, see "Fixed". **(c)** The untested last commit of the branch, see "Fixed".
- **Merge 10 in detail:** `DEPLOY.md`, `fuzz/test_hooks.py`, `after_sale.py` and the type lists in the pages: both sides. `fulfilment.py`: their `account_order` and `owned_by_account`, our `staff_user(…, lock=True)`. `test_after_sale.py`: kept the "switched off" test and dropped the test in which a guest books the first-year visit, because this branch now asks for an account and has its own test for that.
- Merge 10 also contains the cash and trade-in work listed first under "Fixed". It should have been its own commit, but it was already pushed.

## Fixed
- **Chat, only in the combination** (633dbb0 and the commit before `3589f63`): without the port above, the new chat showed only a general error at a spending or question limit. My first version listed a bike once per size; the browser test caught it.
- **Cash pickup with an old bike** (a5ca3d5): the cash panel has the old-bike checkbox, "Received" stays disabled until it is ticked, and `trade_in_confirmed` is sent. Browser test in both languages. This page change was written before its test, so the test was not seen failing.
- **Trade-in credit after a cash refusal** (a5ca3d5): it already came back; tests for refusal, expiry and collection now prove it.
- **Two units of one item in unpaid cash orders** (a5ca3d5, 9abc609): the rule works. The backend race test set up two payable carts in one account, which the shop never allows; it now uses two signed-in devices. The browser test counted the sentence in the wrong kind of element.
- **Demo quotes** (57425ff): `expires_at` is now 30 days after the backdated quote.
- **`tori.demo --activity` with `repair-assessment` switched off** (57425ff): it says so, leaves bookings and repairs out, and a rerun adds them once the service is on.
- **New: refunds paid by hand on the wrong day** (bfcd517, held-refunds with staff-charts): the revenue chart dated them by Stripe's attempt or the worker's next try. It now uses the day staff closed them.
- **New: mail tests that depend on test order** (20a5f84): mail left by another test was sent first. Reproduced with a fixed order, then fixed in the fixture. No product code changed.

The two demo faults, the chart fault and the mail tests were each seen failing before the fix.

## Final runs
- **Backend** on a41e3a6 (same backend files as the tip): 2138 passed, 1 failed (the cap above). Ruff, format and mypy clean.
- **Browser** on a41e3a6: 1066 passed, 18 skipped (8 of them screenshots), 6 failed: three tests, each on desktop and phone. Two causes: the repeated bike above, and a chat test that expected "M" where the shop now says "Cỡ M".
- **Browser on the tip `3589f63`**, only the files around the later changes (assistant, chat, account security, accessibility, policies, support): 241 passed, 1 skipped. The full suite was not repeated there.
- tsc and build pass on the tip; unit tests ran on a41e3a6.
- **Alembic:** one head; upgrade, check, one step down, up again; also down to base and up again.
- **Demo history at its default size:** 400 orders, 30 bookings, 25 repairs, 5 trade-ins, 80 sample reviews.

## Open
- **Two privacy screenshots** (`privacy-desktop`, `privacy-phone`) are from deletion-notes and do not show the joined text, so CI will fail on them. Run the CI workflow on this branch with `update_snapshots` and commit the two pictures. I did not start CI.

## Not checked
- Upgrade and rollback with real data in the new tables; only empty databases were used for the migration round trip.
- API fuzzing, the Android build, backup, restore and deploy scripts on a server, real Stripe, mail or model calls.
- The browser suite ran on the installed Chromium build 1243, not the 1259 that this Playwright version expects.
