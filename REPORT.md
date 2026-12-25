DONE, except the nine pictures: nobody has seen them yet
Merge: no, not before the nine pictures are looked at and committed. After that yes, from `claude/android-checked`.

# N25: independent review of the Android app

Reviewed: `origin/claude/android-next-2` (e404366e). Repairs: `claude/android-checked` (tip eac2230e), with `origin/main` (bddfe36d)
merged in without conflicts. No migration, no change to the backend except its contract test. The diff was read before the N20 report.

## The pictures: not done
The CI run stores them on `productionresultssa4.blob.core.windows.net`. The network settings of this session refuse that host, and
`dl.google.com` too, so they could be neither downloaded nor drawn here. I did not look for a way around the block.
**What to do:** open run 51811367952 (made on the tip, kept until 1 January), download `screenshots`, look at each one, commit the right ones to
`mobile/app/src/test/screenshots`, start the Android workflow again. The older run 51806512547 no longer fits the order page.

What the test code puts in each picture (not seen):
| Picture | Shows | |
| --- | --- | --- |
| catalogueEnglish, catalogueVietnamese | list of bikes, now with the search field | changed |
| bikeLight, bikeDark | bike page, now with "Add to cart" and the test ride | changed |
| cartLight | cart with a bike and two bottles | new |
| signInVietnamese | sign-in form | new |
| orderDark | order with parcel, warranty and refund | new |
| testRideVietnamese | store, size, day and time of a ride | new |
| requestDark | return of a faulty item | new |

## Faults found and repaired
20 new tests. All 20 failed first (run 51810260907) and pass now.

| Fault | Now | Commit |
| --- | --- | --- |
| Main now takes deposits. The app said "Not paid yet" to somebody who had paid one | Deposit, rest and refund rule as on the web | e3a9df50 |
| An order to pay at the counter did not say until when. After that time it is cancelled | Time and warning shown | e3a9df50 |
| Discount, points and trade-in credit were missing, so the sums did not explain the total | One line for each | e3a9df50 |
| "Checking payment" did not warn against paying again | Warning as on the web | e3a9df50 |
| An order ended at the counter because of the old bike gave no reason | Reason, and whether the credit is kept | e3a9df50 |
| An approved return said "the store" without naming it | Names the store | e3a9df50 |
| A parcel still listed goods that had been given back | Left out | e3a9df50 |
| A ride at real speed promised one minute; the web gives 15 minutes of play | "10:40 – 10:55" | e3a9df50 |
| Orders in the list had only a code; workshop visits only one language | Day, goods and count; both languages | e3a9df50 |
| The cart showed the code `quick-check` for a workshop service | Its name | 9ab354be |
| A sign-out on the shop's page inside the app left visits and reminders on the phone (open point 3 of N20) | Forgotten, shown reminders too | 817391b9 |
| Somebody else signing in there could see the orders of the person before when the list failed to load | Never shown | 817391b9 |
| A hostile file app could hand the web page a private file of the app, such as its cookies, as a "photo" | Only `content:` addresses pass | fd6a0850 |
| A pickup moved to an earlier time on the web page kept its old alarm | The alarm moves with it | b739c1e0 |
| The phone's dark theme switching on in the evening rebuilt the web checkout: typed address lost | The page stays | 817391b9 |
| The request page opened a second time still said "Request received" and used the old order | Asks again; an unanswered request stays | 817391b9 |
| Two old tests failed now and then (run 51810873946): each test reset the main thread under calls still running | Set once; same result in three runs | eac2230e |

Three parts have a test for the rule but none for the wiring: noticing that the web page closed, asking again when the request page
opens, and removing reminders already shown.

## What was run
| Check | Result |
| --- | --- |
| Android workflow on the tip, three times: 51811359711, 51811362127, 51811364383 | Red. 149 of 158 tests pass, the other 9 are the pictures. Lint, debug and beta build ran without a failure |
| Workflow with `record` on the tip, 51811367952 | Passed, pictures taken |
| `test_mobile_contract.py`, ruff, mypy on that file | Passed. No other backend or web test was run |
| Texts: same names and same places for values in both languages | Passed |

## Read and found in order
- **Links into the app:** none are registered. Another app can start it with a visit's id, but only a visit already on the phone opens.
- **Web checkout:** no bridge into the app, no file access, plain `http` and app links refused, a bank's address is not remembered.
- **Kept on the phone:** cookies in the web engine, visits without contact or price. The password is not written. No backup or copy to a new phone.
- **Photos:** the phone's own photo page, no permission; made small, without place data.
- **Lost answers:** a booking, return or warranty request sent again unchanged keeps its key.
- **Guest who books a ride and then signs in:** the server still finds the visit, so it stays on the phone.
- **Cart rules, return kinds, warranty words, refund words, test ride errors:** same as the web.

## Open
1. The nine pictures.
2. The test ride starts on today, often without free times. The web now jumps to the first free day within 14.
3. An outside link on a shop page opens under the title "Checkout" without showing its address. A bank page needs the same way,
   so this needs a decision.
4. Only on the web: free first-year service, exchange, cancelling, choosing a pickup time, delivery map, price of a workshop visit.
5. A session that simply ran out keeps the visits on the phone, so that the reminder still comes. The next person could see them.
6. A guest without an account can end access only with "Done on this computer" on the shop's order or visit page.

## Not checked
No phone and no emulator was available. Everything above about the phone comes from reading and Robolectric tests. Still to try on
Android 10 and the newest: turning and dark theme during a payment (also whether the web page itself changes colour), the file page,
a reminder at its time and after a restart, TalkBack read aloud, the largest text on all pages, a slow network. The checklist in
the N20 report covers most of it; add: sign out on the shop's page inside the app and see that "Your visits" is empty.
