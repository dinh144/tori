DONE

# N20: Android app, review and next slice (issue 55), branch `claude/android-next-2` (tip e404366e)

Base: `origin/claude/android-next` (74406d30) with `origin/main` (45e32550) merged in, no conflicts. No migration, no change to
the backend except its contract test file.

**A customer can now book a test ride, follow a parcel, ask for a return with photos or a warranty repair, and be reminded of a
visit, all in the app. One thing needs you: nine pictures must be looked at and committed. Until then the Android check is red.**

## Faults found in the review
Each test failed first in run 51804500119 and passes in run 51804693174, except the last two rows.

| Fault | Now | Commit |
| --- | --- | --- |
| Turning the phone built the web checkout anew: typed address or running payment lost | The page stays | 78359ae0 |
| After Android closed the app (bank app open), checkout began at the start | Opens at the shop's last page; a bank's address is never kept | 78359ae0 |
| When Android stopped the web engine, the whole app crashed | "Try again" | 78359ae0 |
| "Choose photo" on the shop's pages did nothing inside the app | Opens the phone's file page | 78359ae0 |
| A lost connection removed the order or account already on the page | It stays, with a note | 010e184f |
| An order page whose session had ended had no way to sign in | "Sign in" button | 010e184f |
| TalkBack could not jump to page titles | Titles are headings | 010e184f |
| Moving to a new phone could copy the sign-in (`allowBackup` does not stop that) | Excluded. No test, only lint | 78359ae0 |
| My own test-ride button was missing for a sold-out size | Always there (red 51806485997, green 51806510262) | e404366e |

Read and found in order: cookies stay in the web engine and leave at sign-out, the password is not written to disk, no card
field in the app, only the shop's own address gets its cookies.

## New for the customer
- **Test ride:** button on each bike page, also when the size is sold out. Store, size, day (14 days), time, contact. No account needed.
- **Your visits:** on the Account page, also for visitors without an account. Moving or cancelling opens the shop's page.
- **Delivery:** steps with times, expected time, a missed visit and its reason, asked again every 15 seconds while the page is open.
  The page says that the delivery is simulated.
- **Warranty and return:** end dates per part, state and answers of the store. One request is for one item. Photos (up to 3) go with
  "faulty" only, because the server has no photos for warranty requests. The app shrinks a photo and drops its location.
- **A lost answer:** sending again uses the same key, so nothing is booked or asked twice.
- **Reminders:** one day and two hours before a visit or pickup, by the phone's own alarm. The app asks the shop first and stays
  silent if the visit was cancelled. It works offline and after a restart. Off until the customer turns it on.

## What was run
| Check | Result |
| --- | --- |
| Android workflow 51806510262 on the tip | Red: 129 of 138 tests passed, the 9 others are the pictures. Lint, debug build and beta build passed |
| Workflow 51806512547 with `record` on the tip | Passed: all 138 tests, new pictures taken |
| App classes against the real backend, demo data, this machine (Postgres 16, not 18) | Passed: ride booked, bad contact and third ride refused, warranty request, bad photo refused, return with 2 photos, 61 orders with warranty and 2 rides read |
| `test_mobile_contract.py`, ruff, mypy on that file | Passed. The other backend tests were not run |

The Android SDK cannot be downloaded here (`dl.google.com` is blocked), so every build and screen test ran in the workflow, which I
started by hand on this branch. Nothing was signed for a store. `ContractTest` now also knows headers, raw photo bytes and
bodies; what the app reads is checked as strictly as before.

## Open
1. **Pictures.** Seven are still open from N17, two are new (test ride, request). Download `screenshots` from run 51806512547
   (kept 7 days), look at them, commit them to `mobile/app/src/test/screenshots`. I could not download them (host blocked), so
   **nobody has seen the new screens yet**.
2. The shop has no list of a customer's test rides. After sign-out, or on another phone, the app cannot find them again.
3. A sign-out on the shop's page inside the app does not remove the visits from the phone; the app's own button does.
4. Exchange, cancelling goods, withdrawing a return, choosing a pickup time and the delivery map stay on the shop's page.
5. From issue 55 still missing: Google sign-in, workshop booking (only test rides), the assistant, notices about orders.

## Needs a real phone
Turning during a payment and in AR (AR and 3D now turn without a restart), the photo page, a reminder arriving at its time and after
a restart, TalkBack read aloud, the bottom bar with very large text, the dark theme of the web pages.

## Checklist for the owner
The APK: commit the nine pictures and start the Android workflow again; a green run uploads `tori-beta-apk`, a red one does not.
Or run `./gradlew assembleBeta` in `mobile/`. It talks to the live shop, so cancel what you book.

1. Open a bike, tap "Book a free test ride", pick a time two days ahead, confirm.
2. Turn on "Remind me on this phone" and allow notifications.
3. Close the app, open it, find the visit under Account; tap "Move or cancel", cancel it, go back: it says cancelled.
4. Book a ride for 2 hours and 15 minutes from now with the reminder on, restart the phone: the notice comes and opens the visit.
5. Put a bike in the cart, open checkout, type an address, turn the phone: the address is still there.
6. Pay with test card 4000 0025 0000 3155, switch to another app and back during the bank's step.
7. Open that order; when staff send the parcel, watch the steps change without a tap.
8. On a delivered order, send "Return: faulty" with two camera photos; staff see them upright.
9. Turn on flight mode on an order page and tap "Refresh status": the order stays, with a note.
10. Set the largest text, Vietnamese and dark theme, and go through the four main pages with TalkBack on.
