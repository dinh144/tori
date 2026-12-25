DONE

# N17: Android app, next slice (issue 55), branch `claude/android-next` (tip 74406d30)

Base: `origin/claude/train-1` (3589f63f). It holds all of `main` (bd55106d) as it was at the start. No migration.
`main` has moved since (45e32550). The branch merges with it without conflicts, but that merge was not built or tested.

**A customer can now find bikes and gear, fill a cart, sign in by email, pay on the shop's own page and follow orders in the app.
Two things are open: seven pictures must be committed, and Google and Facebook sign-in do not work in the app.**

## What the app could do before, read in the code

| Issue 55 | Before | Now |
| --- | --- | --- |
| AR on an emulator | Done, set-up in `mobile/README.md` | Unchanged |
| App frame, two languages, light and dark | Done | Four pages in a bottom bar |
| Bikes and filters | Bikes with type, size, price, stock, store | Also gear by kind, and search without accents |
| Bike page, 3D, AR | Done, with stock per store; "Buy" opened the web | Also gear pages; "Add to cart" |
| Sign-in by email and Google | Missing, the app kept no session | Email yes, Google no |
| Orders and notices | Missing | Own orders with state, parcel, pickup, refund. No notices |
| Cart and payment | Missing | Cart in the app, payment on the web page inside it |
| Workshop booking, AI assistant | Missing | Missing |

## How it works
- **Session:** the app uses the website's cookies and keeps them in Android's web engine (`WebCookies`).
  So the web checkout that the app opens has the same cart and account. The backend is unchanged.
- **Payment:** `WebScreen` opens `/checkout`. The app has no card field and gives the page no functions.
- **Search** runs in the app over the list it has loaded, because the API has no search (issue 8). It covers names, makers and types.
- **Sign-up, forgotten password, set a password** open the website in the phone's browser, where the mailed links open too.
- **Changes to an order** (return, cancel, pickup time) open the order's web page inside the app.
- **Delivery promise fixed:** an item without a recorded weight now says "Store pickup only". Before, the app promised delivery for it.

## What was run
| Check | Result |
| --- | --- |
| Android workflow with `record`, run 51797480374 on the tip | Passed: all 80 tests, among them the saved API copy against the app's classes |
| Android workflow, run 51797477900 on the tip | Red only for 7 of 8 pictures. Lint, debug build and beta build passed |
| Data layer against the real backend, demo data, on this machine | Passed: gear, guest cart, wrong password, sign-in that keeps the cart, sign-out |
| 61 demo orders read through the app's classes | All read (confirmed and closed; parcels, pickups, refunds, cash) |
| `/checkout` opened in Chromium the way the app does it | Shows the guest's cart, in English |
| Backend: ruff, format, `test_mobile_contract.py` | Passed. The other backend tests were not run; only this test file changed |

I started the Android workflow by hand on this branch seven times, because the Android SDK cannot be downloaded here
(`dl.google.com` is blocked). Nothing was signed for a store or uploaded to one.

One new test failed once in CI. The account page showed a sign-out before the cart knew of it; the order is now fixed (74406d30).

New tests cover cart, account, search, cookies, web page addresses, and the cart, sign-in and order screens. They include
Vietnamese with twice as large text, TalkBack names of the cart buttons, no connection and a change under way.

## Changed in files that others use
- `backend/tests/test_mobile_contract.py` and `openapi.json` now also hold calls that change something, with their bodies.
- `.github/workflows/android.yml` runs Gradle with `--continue`: a changed picture still fails the run, but lint and builds run too.
- `BikeScreenTest`: the test of "Buy on the website" now tests "Add to cart", because the button changed.

## Open
1. **Pictures.** Four changed on purpose (catalogue twice, bike twice) and three are new (cart, sign-in, order).
   Download `screenshots` from run 51797480374 (kept 7 days), look at them, and commit them to
   `mobile/app/src/test/screenshots`. I could not download them, so nobody has looked at the new screens yet.
2. **Google and Facebook.** Google refuses sign-in inside an app. The app says so and leads to "set a password" on the website.
   Real support needs a small server step: a one-time code that the browser hands to the app. That needs a table and a migration.
3. **Guest orders** are not listed in the app; only orders of an account are.
4. **Notices, workshop booking, assistant** from issue 55 are not started.

## Could not be seen without an emulator or phone
- The new pages on a screen, moving between them, the bottom bar, and "back" out of the checkout page.
- Whether Android's web engine keeps the secure cookies for `http://localhost` in a debug build. The live shop has https.
- A test card payment, a bank's confirmation page, the keyboard over the forms, and the dark theme of the web page.
- Password managers, TalkBack read aloud, and a really slow network.
