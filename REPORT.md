DONE

# N22: desktop app for the counter (issue 54), branch `claude/desktop-app`

Base: `origin/claude/counter-sales` (9fb0bd64). No migration, no new dependency.

**The staff pages now install as an app of their own on Windows, macOS and Linux. It opens the counter in its own window.
Your decision: issue 54 says "use Tauri" and asks for installers. I built an installable web app instead (reasons below), so there is no installer file.**

## Why not Tauri or Electron

| | Installable web app (built) | Tauri 2 | Electron |
| --- | --- | --- | --- |
| Size | 4 kB of new files; uses the installed browser | From 600 KB; Windows offline installer adds about 127 MB of WebView2 | Brings its own Chromium |
| Updates | A deploy of the site is the update | Own updater; needs a signing key, cannot be turned off | Own updater; on macOS only for signed apps |
| Without a certificate | No warning, nothing is downloaded | Windows warns, Smart App Control blocks; macOS needs a manual exception | Same kind of blocks |
| Receipt | Print window; silent by browser policy (Chrome, Edge 144+) | Print window; silent needs extra code | `silent: true` with a printer name |
| Scanner | Works as a keyboard | Same | Same |
| Offline | Small worker shows our page | Own page in the app | Own page in the app |
| Engine to test | Chrome/Edge, already in our tests; Safari is not | Three: WebView2, WebKit, WebKitGTK | One |
| CI | The existing jobs | Three systems, Rust, WebKitGTK | Three systems |

The shell would show the same web pages, with no sales offline either. It pays off only with silent printing to a named printer,
a cash drawer or a customer display. Then Electron or Tauri can open the same address; nothing built here is lost.

Sources, read 25/12/2026. This session could not open the pages themselves, so they were read through search results and Context7:
Chrome "Revisiting installability criteria" and "Localization support for web app manifests" (24/04/2026), MDN "Making PWAs installable",
Apple Support 104996 (Safari web apps), Tauri docs v2 (macOS and Windows signing, updater, Windows installer, GitHub pipeline),
Electron docs (code signing, autoUpdater, webContents.print), Microsoft Edge and Chrome Enterprise "SilentPrintingEnabled".

## What was built
- **App:** `counter.webmanifest`, name in Vietnamese and English, start at `/admin/counter`, shortcuts to the counter, orders and pickup queue. Customers are not offered it: the shop keeps its own manifest.
- **"Cài ứng dụng" / "Install app"** beside the email address after sign-in. It shows only when the browser can install.
- **Page without a connection** in both languages and themes: what happened, not to take cash, "Try again". It asks the server every 2 seconds and opens the desk again by itself. The worker covers `/admin` only and stores nothing.
- **Receipt:** fits an 80 mm roll with 4 mm free on each side, and the browser no longer adds the address and date.
- **Caddy** sends the right type for the new manifest. README and DESIGN.md are updated.

## Try it in 5 steps
The branch is not deployed. Use HTTPS after a deploy, or `localhost` on the same computer (README, first section).

**Windows** (Edge or Chrome) and **Linux** (Chrome, Edge or Chromium)
1. Open `/admin/counter` and sign in as staff.
2. Press "Cài ứng dụng" beside the email address, or the install icon in the address bar, and confirm.
3. Open the app from the Start menu or the app list. It opens the counter in its own window.
4. Open a shift, scan or type an item code, take the cash, press "In phiếu", then "In hoặc lưu PDF" and choose the 80 mm paper.
5. Turn the network off and press Ctrl+R: the page without a connection shows. Turn it on: the counter comes back.

**macOS** (Safari on macOS 14 or later; with Chrome follow the steps above, using Cmd+R)
1. Open `/admin/counter` in Safari and sign in as staff.
2. Choose File > Add to Dock and press Add.
3. Open Tori from the Dock. If it asks, sign in again.
4. Sell and print as in step 4 above.
5. Turn Wi-Fi off and press Cmd+R, then turn it on again.

## What a real shop would still need
- A test by one person on each system with a real printer and scanner. Issue 54 asks for this too.
- Printing without the window: the policy `SilentPrintingEnabled` on the counter computer and the receipt printer as default.
- The paper cutter and cash drawer are driver settings; the app cannot open a drawer.
- One system account per counter with a screen lock; the app uses the browser profile's sign-in.
- A legal e-invoice connection. The slip says it is not a VAT invoice.
- A plan for outages: there are no offline sales.

## Checks (code: commit 05a504cc)
- New `desktop-app.spec.ts`, desktop and phone: 8 of 8 desktop tests failed before the change. Now 16 of 16 pass, also in the headless shell that CI uses.
- Staff, counter, cash, order and neighbouring browser tests: 484 passed, 2 skipped by the specs themselves. Again with the worker active, 226 passed.
- Real install in Chromium 159 on Linux, by remote control: no install errors, the browser made the offer, the app opened the counter in its own window.
- Real Caddy 2.11.9 with the changed file: right types, 404 for a missing manifest. Build passes, 41 unit tests pass.
- Fixed on the way: the offline page waited for the browser's "online" signal, which can come too early, and then stayed. It now asks the server.
- The other browser tests now block the worker, because it could hide requests that they replace.

## Not checked
- Windows, macOS, Safari, Edge, Firefox, a real printer or scanner, and the browser's own install dialog.
- Backend tests (no backend change), the home, bike and 3D browser tests, and GitHub CI (it does not run on a push without a pull request).
- The branch merges with `main` (45e32550) without conflicts; that merge was not built or tested.
