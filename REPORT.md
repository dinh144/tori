DONE

# N17: review of delivery-0102, PR #176

Branch `claude/delivery-0102`, tip 4ba73b15: `dinh144/delivery-0102` (225ecd64) plus `main` (bf03a37b) plus the fixes below.
PR #176 into `main` is a draft. Not merged, not deployed.

The repository has no AGENTS.md or CLAUDE.md, so CONTRIBUTING.md was followed.
The name `cloud-report-n17` was taken by an earlier report about the Android app, so this one is on `cloud-report-n17-delivery`.

## Findings, all fixed
| Found in the branch | Now | Test |
| --- | --- | --- |
| The desk of a store showed the address of an order that was not paid yet | Shown once the parcel is being prepared | `test_only_the_buyer_and_who_may_send_read_the_address_and_phone` |
| Both new mails promised a refund for goods that cost nothing | No word of money there | `test_the_mails_promise_no_refund_where_nothing_was_paid` (vi, en) |
| Their subjects spoke of the whole order when one of two parcels failed | They name one shipment | `test_the_mail_about_one_of_two_parcels_does_not_speak_of_the_whole_order` (vi, en) |
| After sign-up, "send again" and "another address" the keyboard focus was lost | Focus goes to the answer, or to the email field | `account.spec.ts` (vi, en) |
| With several open chats the support page opened the oldest | The newest | `support.spec.ts` (vi, en) |
| The new headline of the order page broke two older browser tests, and the page was 1 KB over its script limit | State is its own text, a returned parcel is not said twice, less code | `delivery-trip.spec.ts`, `budget.spec.ts` (unchanged), `order-states.spec.ts` |

Each test failed before its fix and passes after. README now lists the new mails.

## Checked, nothing to change
- **Address:** buyer, holder of the guest link, sending store, administrators. Not in lists, trips or mails; gone after an account is erased.
- **Refunds:** goods refunded once when the parcel is back, delivery fee kept, at most 2 visits.
- **Mails:** one job per parcel and event, to the contact of the order, in the order's language; closed if no longer true.
  A lost answer from the mail service can still repeat a send. That is the documented behaviour of all mails.
- **Tests:** the branch only added tests. None was loosened and no limit was raised, by the branch or here.

## Checks
| Check | Result |
| --- | --- |
| Backend tests of the change (4 files) | 139 passed |
| ruff check, ruff format, mypy | Passed |
| pnpm build, pnpm test | Passed, 118 tests |
| pnpm lint | Not run: the frontend has no lint script. Types are checked by `pnpm build` |
| Full CI, run 51867850702 on c3db4433 | Failed: the headline and script size findings above |
| Full CI, run 51869700797 on 4ba73b15 | Passed: 2462 backend and 1552 browser tests, API fuzz too |

## Open
1. A store keeps seeing the address after the parcel is delivered or back. Decide whether it should end at some point.
2. The parcel list on the order page still speaks of a refund when the goods cost nothing. That text is already on `main`.
3. The order page is right at its limit of 339 KB of script; the next addition there will likely go over.
4. Nobody has looked at the pages by eye; only browser tests ran.
5. The PR is a draft, so CI starts on it when it is marked ready. No issue number was given for "Closes #".

## Update, 2026-12-26: merged with the newer `main`
`main` moved to 14b4f007 and clashed with the order page: both sides added a line at the same place. Both are kept.
The buyer's new printed order slip therefore shows the delivery address and phone too.
The branch tip is now bc88dd10. Full CI on it, run 51895946384, passed.
