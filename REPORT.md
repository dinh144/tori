# Review of `claude/speed-measured` (diff `a801ac4..64901df`), 25 Dec 2026

Verdict: the change makes the shop faster and returns the same data. I found four faults and fixed them on the branch; its
head is now `b8e3769`. It cannot be merged into `main` yet: nine files conflict (see "What is left").

## Before and after
Same machine (4 cores), production builds behind the project's Caddyfile (Brotli). Phone profile: 390x844 at 3x density,
1.6 Mbit/s, 150 ms, CPU 4x slower. Median of 5 cold visits, old and new alternating. "After" is `b8e3769`, fixes included.
The home film (967 KB, same file in both) is blocked here; it loads once the page is idle.

| Page | KB | JS KB | Pictures KB | Largest paint ms | Network quiet ms |
| --- | --- | --- | --- | --- | --- |
| Home | 815 → 738 | 359 → 317 | 191 → 163 | 5496 → 5084 | 5462 → 5046 |
| Bike list | 1323 → 1171 | 313 → 270 | 775 → 673 | 5572 → 4872 | 8070 → 7267 |
| Bike page | 1240 → 1177 | 495 → 479 | 273 → 233 | 5380 → 4992 | 8237 → 9177 (1) |
| Cart, 1 item | 570 → 527 | 313 → 270 | 22 → 22 | 3592 → 3412 | 3839 → 3701 |

(1) Later on purpose: the photo dialog now loads after the 3D model stands (fix 1). The model stands at 9.9 → 9.1 s.
The 440 px picture is not picked at 3x for most tiles. Whole bike list, all pictures: 1504 → 807 KB at 2x,
1398 → 717 KB at 2.625x, 1378 → 1368 KB at 3x; desktop 1504 → 807 KB at 1x, 3915 → 3314 KB at 2x.

Queries: median of 15 calls in one process. Demo data plus `--activity` / the same with 497 active products and 40 articles.

| Endpoint | Queries | SQL ms | Whole call ms | Larger: queries | Larger: call ms |
| --- | --- | --- | --- | --- | --- |
| `/api/pickup-slots` | 82 → 1 | 24.3 → 1.3 | 59.8 → 7.6 | 82 → 1 | 72 → 10 |
| `/api/test-rides/bikes` | 201 → 2 | 65.7 → 15.4 | 127.6 → 44.3 | 201 → 2 | 165 → 39 |
| `/api/journal` | 9 → 3 | 5.4 → 2.3 | 15.1 → 10.9 | 65 → 3 | 69 → 16 |
| `/api/admin/workshop/assessments` | 123 → 65 | 33.5 → 26.3 | 71.0 → 56.0 | 63 → 35 (2) | 47 → 31 |
| `/api/bench/{slug}` | 4 → 4 | 12.0 → 12.8 | 28.6 → 33.5 | 8 → 4 | 170 → 117 |
| `/api/products/{slug}` | 3 → 3 | 2.9 → 3.2 | 8.9 → 11.7 | 3 → 3 | 15 → 10 |

(2) 15 open bookings there, 30 in the demo. Bench and product gain nothing at demo size; those differences are noise-sized.

## Faults found and fixed
1. **"Enlarge photo" did nothing after a deploy or offline** (`frontend/src/media.tsx:82` at `64901df`). The dialog became a
   separate file; when it could not load, the error was swallowed. The old code opened it. Also `ready` (`media.tsx:215`)
   could never be true while a 3D model stood, because the button is off the page then, so the early load in the commit
   message never ran on bikes with a model; products without a cut-out never loaded it early either.
   Proof: 3 new tests in `e2e/photo.spec.ts`, failing on both projects before. Fixed in `ae3c287`: early load, and a message.
2. **Converted price without "≈" in the cart tray** (`frontend/src/cart.tsx:248`). After adding a bike, the tray showed
   `52.413.780 ₫` as an exact price until the whole catalogue had arrived. Proof: new test in `e2e/cart.spec.ts`, failing before.
   Fixed in `acb249f`: the catalogue is read when the cart holds something or the tray opens. An empty cart still reads nothing.
3. **Tests that passed without the change** (`backend/tests/test_query_counts.py:32`). With the old `bench.py` the test was
   green: the demo has 84 products and a page holds 100. The workshop list was not counted at all. Fixed in `b8e3769`: it now
   fails with the old `bench.py` and with the old `repair.py` (tried both).
4. **Nothing guarded the new 440 px files.** Without one, a tile falls back to another photo and no test notices. Fixed in `e3f5fe0`
   (`src/cutouts.test.mjs`; fails when one file is removed).

## Checked and good
- Rows, order, permissions: 337 and 1281 answers compared as text between old and new code on the same database (both languages,
  all products, 5 kinds of visitor, unknown ids, hidden covers, archived and sold-out variants). No difference.
- Pictures: no file removed. In all 111 changed files the size and the visible colours are identical and transparency differs by
  at most 3 of 255; fully clear and fully solid pixels stay so. Side by side at 390 px and desktop 2x, light and dark: no visible loss.
- Year-long cache: cut-outs carry `?v=<hash of all files>`, which changed (`f35d499a22d4` → `507b6b0a2995`). The plain address
  is cached for one day. The mobile app, e-mails and share previews do not use cut-outs.
- 3D: model and decoder are each downloaded once; a failed model opens on the second try.
- Theme as JSON: only keys with the value `undefined` are lost. The CSS file is the same. Visual baselines: none changed.
- Old tab on the now separate `/fit` and `/stores`: the existing "reload the page" screen covers them (its test uses `/launch`).
- `ruff`, `ruff format`, `mypy`, `tsc`, unit tests: clean. Browser tests: 836 pass, 1 fails (below). Backend: all 1159 pass.

## What is left
- **Conflicts with `main`** (`c524c13`): `test_account_data.py`, `account_export.py`, `booking_api.py`, `staff_desk.py`,
  `admin-nav.tsx`, `customer-order.tsx`, `staff-orders.tsx`, `workshop.tsx`, `media.tsx`. The first eight come from the base
  `a801ac4`, which is not on `main`; only `media.tsx` is from this change. Keep the branch's button and dialog there.
- `e2e/shop.spec.ts:36` (desktop) fails here 4 of 4 times, on the old code too: a lazy photo below the screen. Likely the older Chromium here.
- `python -m tori.demo --activity` on an empty database stops with `AssertionError: ('cash_delivery', 0)`; two separate runs
  work. The old code does the same. Not fixed.
- On a page opened fresh, the tray's price can still lack "≈" for the moment between two parallel answers, as the cart page always did.

## Not checked
Real phones, AR on a device, Safari and Firefox, the live site, real Stripe, `visual.spec.ts` (made for CI), the result of a merge with `main`.
