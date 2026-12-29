# Counter desktop: first proof (#54)

The server-side contract works without changing authentication. The desktop runtime
is not verified: this workstation has the Rustup shims and Linux WebKitGTK/GTK,
but `rustup toolchain list` reports no installed compiler. No software was installed
and no request was sent to the live shop.

## What the local proof covers

- `backend/tests/test_auth.py` checks password login, Secure and HttpOnly cookie
  attributes, token rotation, logout, and rejection without the configured Origin.
- `backend/tests/test_counter.py` now checks the staff session specifically: the
  cookie opens the till, an Origin with a trailing slash is rejected without logging
  the clerk out, and successful logout revokes the token on the server. The existing
  sale and store-isolation tests also use the normal password login.
- Run these tests against a fresh migrated disposable PostgreSQL database with
  `TORI_TEST_DATABASE_URL` set. These are in-process HTTPS-origin tests, not a test
  of a Rust cookie jar, TLS, WebView, or IPC.

## Desktop implementation and CI

The desktop build uses Tauri
[`frontendDist`](https://v2.tauri.app/reference/config/#frontenddist) and start the
router at `/admin/counter` from the bundled entry point, without loading the remote
site or registering its service worker. It reuses the counter UI and request adapter
in `frontend/src/staff-request.ts`. Keep unrelated admin and storefront routes out of
the desktop shell. An interrupted connection shows a bilingual retry action. Retry
checks the session and refreshes read-only data; it never resends an uncertain sale.
Use Ctrl/Cmd+K to focus item search and Ctrl/Cmd+P to print an open receipt. The tray
reopens or quits the app. Closing quits on Linux, even if a tray is configured;
on Windows and macOS it hides the window when the tray was created. Relaunching
raises the existing window through Tauri's [Single Instance plugin](https://v2.tauri.app/plugin/single-instance/),
and clicking the macOS Dock icon reopens the window. The plugin needs no new
WebView permissions. On Linux, single-instance detection requires session D-Bus.

The app exposes only a counter [command](https://v2.tauri.app/develop/calling-rust/) to the
local counter window using a [capability](https://v2.tauri.app/security/capabilities/)
and explicitly register the command for that permission. Give no permissions to
remote content, block external navigation and new windows, and keep the WebView CSP
closed to remote network access. The Rust command should accept only the method and
route pairs used by login, profile, logout, desk stores, till, sales and receipts;
make the allowed query and body fields explicit. Resolve the destination from a
single build-time HTTPS origin, not IPC or user input. Set the exact configured
`APP_ORIGIN` as `Origin`, disable all redirects, and keep the session cookie in a
Rust-only in-memory jar. Do not pass arbitrary request headers across IPC; allow
the counter sale's idempotency key explicitly. Return only server status and the
expected JSON body, never `Set-Cookie`, `Cookie`, or raw HTTP diagnostics. The sign-in
form necessarily handles the typed password to send it to Rust; it does not store
it or receive session credentials back from Rust.

The `Counter desktop` workflow builds a bundled frontend, checks and tests Rust,
and uploads unsigned installers for Windows, macOS and Linux. Set the repository
variable `TORI_COUNTER_ORIGIN` to the exact canonical HTTPS value of `APP_ORIGIN`
for a shop build (no trailing slash). Without it the artifact targets the reserved
`https://tori.invalid` domain. The variable is used at compile time, not read from
the webview or machine at runtime. `Cargo.lock` pins
the native dependencies; after a change in `Cargo.toml` run `cargo generate-lockfile`
in `frontend/src-tauri` and commit the result.

Before calling the desktop proof complete, run the actual bundle against one local
HTTPS origin and disposable data. Prove login, till access, sale and logout. The
Rust regression tests validate the origin and route grammar and use local listeners
to check that redirect targets receive nothing; they have not run on this host.
Also check that unsupported paths and methods fail before networking, no
cookie appears in IPC, and the offline page is reachable. If that proof uncovers a
required server authentication change, stop and document the mismatch first.

After that gate, test the tray, keyboard shortcuts and receipt dialog natively and
smoke-test installation on each target OS. None of those native or installer
checks ran on this workstation.
