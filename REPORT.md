DONE

# N13: the joined release on today's main, branch `claude/train-main` 

## State
- Joined: origin/main bd55106 (PR 112, 131, 89, 107), after-sale-joined b3cbf95, claude/train-1 3589f63 (with N1's own join
  of PR 89), deletion-notes a674ade, quote-stock cf9f9dd. At the last fetch no source was ahead.
- One migration head, `f_review_samples`: ... f_service_active, f_knowledge, f_after_sale, f_delivery_trips,
  f_trade_in_rules, f_deletion_notes, f_assistant_limits, f_review_samples.
- `f_deletion_notes` was changed on its branch after its first push. A database that ran the old text has to go down
  to `f_trade_in_rules` and up again, or the TRUNCATE guards are missing and the downgrade fails. I met this here.

## Conflicts
| File | Solution |
| --- | --- |
| `assistant.tsx`, `chat.tsx` | The page of PR 89. The chat now says which limit was reached (guest, network, budget), shows the matching bikes in a busy minute, and names size and colour like the rest of the shop. |
| `README.md` | Text of PR 89 with the limits of train-1 and the new amounts. |
| `test_assistant_ai.py`, `assistant.spec.ts` | The tests of both sides. Selectors follow the new chat. |
| `account_deletion.py`, `account-security.spec.ts`, `privacy.tsx` | Both sides kept. |
| N1's own join of PR 89 | Nearly the same as mine. This branch's `chat.tsx`, `assistant.tsx`, README and spec were kept. |
| two privacy pictures | Not solved, see "Open". |

## Faults of the combination, fixed
Commits are on `claude/train-main`.
- a06c86c One question booked US$0.048 after PR 89, so 50 questions at once passed the daily cap of US$2. Now US$0.036,
  and a further call is made only when its maximum still fits.
- 9332e43 The assistant's written answers said: no cash, no trade-in, no test ride, no Google or Facebook button. The
  checker held back every true sentence about them. Cash is told as "while the shop has it switched on".
- a320da4 The assistant was told that test rides and the first-year service are booked on /workshop.
- 19ee425 Terms, shipping, returns and privacy, both languages: cash limits (2 units of a variant, 3 orders), deadlines,
  trade-in rules, held refunds, sample reviews, simulated delivery, old-bike photos and account deletion.
- 975e4f4 A busy minute showed the same bike once per colour. Now once, at its lowest price.
- 5021f18, a1be902 On a phone the chat button lay on the contact field of /test-ride. It now comes with the scrolling
  there. The check covers /test-ride, /checkout, the review step and an order page. The staff cash screen has no
  chat button; the test asserts that.
- 9dc131d Already on main: when the deadline passed while a slow connection was being served, the stream broke with an
  exception and no notice. CI found it through one of the new tests.

## Model calls and the three limits
There is one place in the backend that calls the model (`rounds` in `assistant_ai.py`); no background job does. A test
looks at the booking during each call on 7 paths: one call, after a tool, written anew, empty answer asked again,
sentence plus tool, all four calls, handover. Each path is tested whole, with a provider error and with a timeout, and
against each limit. A visitor who leaves is covered by the older test.
What is given back: all of the booking except the calls that were made. A broken call is charged its maximum
(US$0.012), because nobody knows what it cost.

## Runs
- Migrations: up, check, down one, up, down to base, up; one head.
- CI run 51791246316 on 9dc131d: backend 2194 passed, 9 skipped, with ruff, mypy and migrations. API fuzz and 3D green.
  Browser: only the two privacy pictures and one delivery-trip test failed, each on both screen sizes.
- That test measured the picture and its labels at two moments while the page still moved. 5ce527b measures both at once,
  with the same limits.
- Local: all browser tests outside the 3D group on 5021f18: 913 passed, 13 skipped. The 3D group cannot be judged here:
  another browser version, 35 of its tests fail to start or load. In CI all of it passes.
- 0e5d7fa went out with conflict markers in `privacy.tsx`, my mistake. 4793e44 removes them.
- Final CI run on 4793e44: 51792805222: backend 2194 passed, 9 skipped; API fuzz and 3D green; browser 1077 passed,
  3 failed: the two privacy pictures, and once "two currencies on one screen keep their ids apart" (desktop,
  staff-revenue), where the charts did not show within 5 s. `ci-ok` is red.

## Open
1. **Two pictures must be put in by hand.** `privacy-desktop-linux.png` and `privacy-phone-linux.png` are out of date, so
   "/privacy looks as before" fails. They are redrawn in CI run 51789737212 (artifacts `snapshots-1` to `snapshots-4`,
   kept 3 days; the page has not changed since). This session's network blocks the artifact host, so I could neither
   fetch them nor look at them.
2. After the deploy run `python -m tori.demo --answers-only`, or the shop keeps the old answers. Answers that staff have
   edited stay as they are: check payment, trade_in and test_ride by hand.
3. The checker lets "Xưởng lắp ráp xe miễn phí" (free assembly) pass. It did so before this join; not changed.
4. claude/train-1 still has the US$0.048 booking and the old answers. Use this branch, not that one.
5. That revenue test is intermittent: it passed in the CI run before and 25 of 25 times here, and neither it nor its page
   was changed in this job. The cause is not known.

## Not checked
Real model, Stripe, mail; deploy and rollback scripts; mobile app; Safari and Firefox (without scroll timelines the chat
button still lies on the field of /test-ride).
