DONE

# N27: speed on a slow phone, branch `claude/fast-pages`

**Checkout, the order page and the staff orders show their content 1.2 to 1.7 s sooner; home, the bike list and a bike 0.3 to 0.8 s.**
Every page is still slow on this phone (largest paint 4.2 to 6.9 s): 281 KB of script must arrive before anything shows.

The branch is main bddfe36d, plus `claude/speed-measured` (never merged to main; measured again here, not done twice), plus the
repairs below. Main moved to 65270aaa (release-1227) during the job and is merged in. The table is from before that merge;
the order and staff pages were measured again after it, against the new main: order 5824 → 4170 ms, staff 6756 → 5415 ms.

## Numbers
Lighthouse mobile, real throttling (4x CPU, 1.47 Mbit/s, 562 ms per request), production build behind the project's Caddyfile
(HTTP/2, Brotli), demo data with `--activity`, median of 3 cold visits, old and new in turn. Before (main) → after.

| Page | LCP ms | Blocking ms | CLS | Script KB | Styles KB | Pictures KB | API calls | Queries (1) | Slowest SQL ms (2) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Home | 6735 → 5953 | 524 → 535 | 0.007 → 0.007 | 361 → 335 | 78 → 52 | 64 → 56 | 13 → 5 | 26 → 8 | 25 → 18 |
| Bike list | 7251 → 6910 | 559 → 350 | 0 → 0 | 315 → 289 | 78 → 52 | 336 → 290 | 5 → 3 | 4 → 3 | 20 → 9 |
| Bike in 3D | 6409 → 5929 | 2192 → 2667 (3) | 0.022 → 0.022 | 492 → 468 | 78 → 52 | 202 → 168 | 14 → 13 | 184 → 21 | 13 → 11 |
| Checkout | 5405 → 4213 | 0 → 0 | 0 → 0 | 377 → 356 | 78 → 52 | 0 → 0 | 5 → 5 | 11 → 11 | 12 → 12 |
| Order | 5886 → 4215 | 49 → 15 | 0.055 → 0.058 | 354 → 334 | 79 → 53 | 0 → 0 | 9 → 7 | 63 → 62 | 29 → 36 |
| Staff orders | 6608 → 5375 | 93 → 33 | 0.344 → 0.004 | 435 → 415 | 80 → 55 | 0 → 0 | 4 → 4 | 13 → 13 | 7 → 6 |

(1) Each address counted once, last run. (2) On a loaded machine; differences of a few ms are noise, no query is slow by itself.
(3) Noise: three rounds gave 2399, 2192 (old) and 2309, 1918, 2667 (new). It is the 3D drawing by software here, without a graphics
chip; a real phone will differ. 3D quality and limits are untouched. First paint is about the same on checkout (3809 → 3904) and order.

## Repairs, each with its own number
| Repair | Before → after | Commit |
| --- | --- | --- |
| `claude/speed-measured`: code loaded only where used, smaller cut-outs, no catalogue read for an empty cart, pickup times in one query | script −20 to −26 KB a page, bike page 184 → 21 queries; LCP −0.04 to −0.7 s | d862416a |
| Styles that no code names are left out of the build (Astryx and Tailwind ship all of theirs) | 78 → 52 KB on every page, 620 → 382 KB unpacked | 6f4dd6b3, 348034c1 |
| Checkout, order and staff pages: code and first answer asked for while the application loads, not after it | LCP 5251 → 4213, 5722 → 4215, 6498 → 5375 (with the styles) | 6f4dd6b3 |
| Home read 7 bikes in full for sizes the list already has | 12 → 5 calls | a3006ae7 |
| Bike and gear lists read everything twice; stores asked for twice | bike list 4 → 3 calls | a3006ae7 |
| The staff desk's search field of release-1227 also loaded on the customer's order page | order page 376 → 335 KB (with the speed branch), 359 → at most 339 KB by itself | 81e324d3 |
| Staff orders jumped when the sign-in and the warranty requests arrived | CLS 0.344 → 0.004 | 93190e7f, 64de0c18 |

- The search form of the staff orders now appears together with the warranty requests, one answer later than before.
- `test_query_counts` failed once the speed branch met main (test-ride bikes: 3 queries, limit 2). Same fault as in N14; its fix is taken over (a059e0b6).
- The name of the style file now changes with any change of the frontend code, so no browser keeps an old one for a year.
- `postcss` is named in `package.json`; Vite already brought that version.

## Budget check (new, `e2e/budget.spec.ts`, runs with the browser tests in CI)
Most script per page after Brotli, a few KB above today: home 340, list 295, bike in 3D 482, checkout 361, order 339, staff orders 420;
styles 56. It also fails when a page asks for the same address twice, or when the three early pages stop asking early.
It found its first fault at once: the 25 KB search field above. A branch that adds code to every page can go over it: then load that code where it is used, or raise the number and say why.

## Runs
- New tests on the old code: 8 of 8 behaviour tests failed; on the new code all pass.
- Styles: 54 pages in old and new build, light and dark, phone and desktop, computed styles of every element. The first run found
  4 chart classes lost, which is repaired; the second found none lost. Two pages differed once and not in 3 repeats: loading moment.
- After the merge of release-1227, browser tests outside 3D: 1104 passed, 28 skipped, 2 failed: the budgets of the order and staff
  page. Repaired; then budget, workshop, stores, staff and aftercare specs again: 97 passed. The rest was not repeated.
- 3D group on the last code: 166 passed, 5 skipped, 1 failed: `shop.spec.ts:36` (desktop), which fails the same on plain main here.
- Backend after the merge: 2371 passed, 1 failed: `test_demo_activity_rerun.py` (`cash_received` instead of `delivered`). **That file
  also fails on plain main 65270aaa** with the same message, run alone. Cause not looked into; it can stop the next deploy.
- Alembic: one head (`f_deposit`), up, check, one down, up. No migration here. ruff, mypy, tsc, 42 unit tests: clean.
- Not run by CI: there is no pull request. `shop.spec.ts:10` now expects one read of the bike list, before two.

## Open
1. **The 281 KB of script on every page is the largest cause left.** About half is the Astryx library, which every button uses; the
   rest includes the code of home, product, cart and chat on all pages. Splitting those would save perhaps 50 KB (an estimate), but links between
   pages would then wait for code and lose their transition. A decision for the team.
2. 133 KB of fonts (8 files) load after the script and compete with the first picture of the bike list.
3. On the home page the largest paint is a bike that lies behind the opening film; the film (967 KB) loads at the same time.
4. Joining: no conflict with main. This branch adds one conflict with `claude/ideas-main` (`product-list.tsx`: keep its sort and read the
   unsorted list once) and one with `claude/a11y` (`admin.tsx`); the others there come from release-1227.

## Not checked
Real phones, iOS and Safari, the live site, HTTP/3, the Stripe card form (blocked here, so checkout has no card field in these numbers),
`visual.spec.ts` (CI only), INP (blocking time is given instead), other staff pages.
