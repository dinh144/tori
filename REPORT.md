LAND

# Review of failed mails and workshop report

Branch `claude/staff-reports-review-0104`, last commit 0e521bf4. It starts from `claude/staff-reports-0104` (0842e331) and merges `dinh144/repair-pay-0103` (23db2cfb). There is one alembic head, `f_repair_payments`, and no new migration or library. No pull request, merge or deploy. No real mail was sent.

Both sides were kept in the six merge conflicts. The staff menu now has 16 links: the older 14, counter sales and the workshop report.

## Faults found and fixed
Each has a test that failed before the fix and passes after it.

1. **"Try again" mailed locked accounts and sent links that no longer work.** Examples are a password link to a locked account, a sign-up link to an address that already has an account, and an order link after the order moved into an account. The mail worker now makes the same check, so a lock after the press also stops the mail. `backend/tori/account_mail.py:1126` and `:1189`, commits ee062cee and 0e521bf4.
2. **"Try again" went past the sending limit.** A repeated mail was not counted for its inbox. It now counts under the same limit as the first request (3 in half an hour), and the page says when to try again. `backend/tori/failed_mails.py:82` and `:264`, commit 744b2bd6.
3. **Wrong reason after the worker stopped in the last try.** The page showed the reason of an earlier try, for example "could not be reached", although the mail may have arrived. It now says that the program stopped and the mail may have reached the customer. `backend/tori/account_mail.py:986`, `frontend/src/staff-mails.tsx:22`, commit 4b43e0db.
4. **A repair quote could be announced again after the customer had answered it.** This is now refused. `backend/tori/failed_mails.py:203` and `:255`, commit 96303910.

No private point: no security hole was found.

## Checked and found right
- **Rights:** guest, customer and employee get neither the list nor "try again".
- **Private data:** the page, the API and the change log hold no link, code, full address or mail text. The address shows its first letter and domain.
- **Sending twice:** of two administrators who press at once, one succeeds and one is refused. An old page is refused. A mail that a stopped worker still holds cannot be retried.
- **Deleted account:** its proofs and contact are deleted, so there is nothing to send. This comes from reading the code; there is no new test for it.
- **Kinds of mail:** the newest code adds no kind of mail to the queue. It changes the refund words for bank transfers, and a repair payment sends no mail. The rules:

| Mail | "Try again" |
| --- | --- |
| Parcel sent, delivered, returned or not delivered; ready for pickup; fit withdrawn; warranty | while true, up to 24 hours after the first recorded failure |
| Order confirmation | while the order is kept; limited |
| Sign-up, password, order access, claim, Google or Facebook, staff invitation | while the link works; limited |
| Test ride reminder | before the visit, if it was not moved or cancelled; limited |
| Trade-in answer, support reply | for 24 hours, not to a locked account |
| Repair quote | the same, and only while the quote waits for an answer |
| Missed delivery, password changed, deletion requested | never |

- **Workshop figures:** 4 random sets of 60 visits, with quotes, were counted separately in Python and compared with the API for each store and for both, over three periods. The sets had every visit state and answers one minute before, at and after midnight in Vietnam. All figures were equal.
- **Repair payments:** one repair of 60 minutes and 200,000 ₫, unpaid, paid, refunded and paid again through the real API, counts once with the same figures each time. This is a new permanent test (138c121c); it found no fault.
- **Screens:** I looked at five of the 16 screenshots: mails in Vietnamese (dark, 390 px) and English (light, 1440 px), and the report in English (dark, 390 px) and Vietnamese (dark, 1440 px; light, 390 px). Nothing is cut off or overlaps.

## Test results
- ruff, ruff format, mypy, alembic check, type check, build and 191 unit tests: clean.
- Browser tests on desktop and phone: 379 passed, 1 skipped (failed mails, workshop report, states, accessibility, words). They include sending with the keyboard and accessibility scans in both themes. The last commit after them changes only the backend.
- Full backend suite on 138c121c: 3054 passed, 13 failed, 1 error. Eleven failures and the error need Docker, which this machine does not have. The other two came from my first fix and were repaired in 0e521bf4 without changing the tests. After that, the affected files passed (330 tests); the full suite was not run again.

## Open points
1. The report shows quotes, not money received. An accepted total can be unpaid or refunded; revenue has the paid sums. The page does not say this.
2. An assessment and its repair count as two visits.
3. An order confirmation has no age limit, so an old one can be sent again while its order is kept.
4. If the mail service took a mail but its answer was lost, "try again" can still send a second copy. The page can only warn.
5. Shipment mails and store answers have no sending limit, neither the first time nor on "try again".
6. Demo visits are included in the report.
7. The last row of each table has a line under its first cell only. This comes from the shared table style of the revenue page and was left alone.

## Not checked
- Real sending through Mailtrap, the live site and the Android app.
- PostgreSQL 18: tests ran on version 16. CI was not started.
- The visual comparison pictures, which run only in CI.
- The other 11 screenshots by eye; the browser tests covered those pages.
- Keyboard use of the workshop report beyond the accessibility scan.
