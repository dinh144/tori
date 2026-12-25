# N7: accessibility, branch `claude/a11y` (tip b350605, made from `claude/train-1` 3589f63)

**The keyboard focus no longer disappears after an action, and the last automatic checks find no WCAG A or AA fault that needs a fix.**
The branch is ready to merge: it joins today's `main` (45e3255) without a conflict. The joined result was not tested.
`main` moved while I worked: it now holds the release (PR 155). The branch itself still stands on `claude/train-1`.

## Fixed

| Fault (WCAG) | Fix | Test |
| --- | --- | --- |
| The focus vanished when the pressed control was removed or locked during a request (2.4.3). Seen on 15 controls, among them cart "Xóa", "Mở mô hình 3D", "Mở 3D", new chat, next page of users, assistant switch, both calendars, discounts, rewards, categories, product editor. | 0727bbc: one shared rule, `src/kept-focus.ts`. The control gets the focus back, or else the part of the page around it. | `keyboard.spec.ts` |
| A link inside a shop page dropped the focus, and a footer link left it in the footer of the next page (2.4.3). | 0727bbc: a new shop page starts at its content. b350605: at the staff desk the menu keeps the focus, as an older test asks. | `keyboard.spec.ts`, `states.spec.ts` |
| Checkout: pickup times appeared above the pressed button, without the focus and without a word (2.4.3). | 228fd01 | `keyboard.spec.ts` |
| Staff desk: no way past about 30 menu links (2.4.1), and the menu lay over the footer link and part of its text (2.4.11). | 03d18e8: the shop's "Tới nội dung" link; the footer now stands beside the menu, which is a small visible change. | `keyboard.spec.ts` |
| Repair services: an input error was not tied to its field (3.3.1, 1.3.1). | 7d4a805: the field is marked, described and focused. | `admin-services.spec.ts` |
| Home on a phone with reduced motion: white words on the bright light behind the bike, about 2:1 at the worst spot (1.4.3). | 5624a32: the light stays behind the bike. | `home.spec.ts` |
| Empty product lists: a name on an element that may not have one (4.1.2). | 34a4e63 | `accessibility.spec.ts` |
| "Đổi lịch" did not say if its form is open (4.1.2). | 670a14e | `aftercare.spec.ts` |

The tests failed before the fix, with two exceptions: the lines for "Đổi lịch" and for the repair services field were only run with it.
`accessibility.spec.ts` now also covers the phone menu, cart tray, chat, checkout errors, empty and failed lists,
`/launch`, a filled comparison, and the staff pages for services, held refunds and voting.

## What was checked, in Chromium
- axe, WCAG 2.0 to 2.2 A and AA: 58 addresses, light and dark, 1440 and 390 px. This includes the 24 px target size.
- axe on 32 pages while loading, with a failing server and with empty lists; axe again after each button I pressed.
- Keyboard: Tab through every one of those pages (at most 130 stops on a wide page, 90 on a narrow one) for visible focus,
  covered controls and traps. Then up to 16 buttons per page pressed with Enter, on demo data with 61 orders.
- Whole flows by keyboard, driven by scripts: cart, checkout to the review step for pickup, return and its withdrawal,
  workshop booking and cancelling, sign-in error, support message, phone menu, chat panel, 3D model of a helmet.
- Zoom 200 % and 400 % (720 and 320 px wide), and wider text spacing: no sideways scrolling of a page.
- Contrast that axe cannot decide (text on pictures and gradients) was measured from pixels on 12 pages. One of the four
  parts hit its time limit on its last page, `/riding-gear`, so that page is not complete.

## Test runs
| Run | Result |
| --- | --- |
| Unit tests, type check and build | 39 passed, clean |
| Browser, all but the 3D group (at 670a14e) | 937 passed, 13 skipped, 2 failed |
| Browser, 3D group (at 670a14e) | 129 passed, 4 skipped, 35 failed |
| After the last commit: `states`, `keyboard`, `delivery-trip` | 176 passed |
| After the last commit: `bench`, `home` | 57 passed, 3 skipped |

The failures:
- `states.spec.ts:99` (phone) was my fault: the staff menu did not get the focus back. Fixed in b350605.
- `delivery-trip.spec.ts:276` (phone) passed in the rerun. `main` has since changed how this test measures.
- 34 of the 35 were `bench.spec.ts`: it could not find its browser on this machine. With the path set, all pass.
- **Still red here:** `shop.spec.ts:36` (desktop), 7 of 7 times. It is also red 3 of 3 times on the untouched `claude/train-1`,
  so it does not come from this branch. A photo in the list has not loaded; this machine has an older Chromium than the project asks for.
- The other specs were not run again after b350605, which only narrows the focus rule to the shop.

## Open, not fixed
- Bike and gear pages and the repair services page have no heading when the server fails. The error itself is announced.
- `/bench` says nothing while its lists load.
- The trade-in button stays locked until every field and a photo are there.
- axe reports the page behind an open province list as hidden but focusable. This comes from the Base UI list; I left it.
- Journal cards are named by their title alone, on purpose (`journal.spec.ts`).

## Not checked
- No real screen reader (NVDA, VoiceOver, TalkBack), no Firefox or Safari, no real phone, no forced-colours mode.
- Answers of the AI chat (no model calls), the card form of Stripe, and the Android app.
- The screenshot tests run on CI only. No CI ran, because there is no pull request. No backend code changed, so no backend tests were run.
