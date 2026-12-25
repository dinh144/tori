DONE

# N24: tests that fail only sometimes (branch claude/steady-tests, 2fe3070d)

Joined with origin/main 65270aaa (main moved during the work; no conflicts). No pull request, as the rules say.

## Looked through
The last 40 CI runs (51806086013 back to 51784495046), the Deploy runs, and 40 older CI runs; the red runs of about 240 more.

Red and green on the same commit within the 40:
| Test | Red | Green |
| --- | --- | --- |
| checkout.spec "delivers a bike on the maker's weight" | 51806086013 try 1 | try 2, 51804592556 |
| staff-revenue.spec:115 "two currencies on one screen" | 51784495046 try 1 | try 2 |

The second was also red in 51792805222 and in Deploy 51808278753, where it stopped the deploy of main bddfe36d.
Not unsteady: visual.spec /privacy is red until redrawn; its "green" partner runs redrew the pictures.
"duplicate capture" was red on that branch (2755d274, runs 51758820049, 51759285472, 51759676115) on both screens every
time: two status lines, repaired there. checkout.spec:352 and :360 are not red in any log read; both were found here.

## Causes and repairs
1. **Ward field never came: a real customer meets it.** Until /api/zones answered, the list said "Không tìm thấy", Enter
   sent the unfinished form and the typed text was lost. Now it says "Đang tải…", Enter is kept, and the first match is
   chosen when the areas arrive. Two new tests. (b21f76d5)
2. **Revenue chart: a real administrator meets it.** Recharts swaps a text node for each label. With about 200 :has()
   rules, mostly from the component library, each swap restyled the page (5 to 10 ms, 90 times): 0.6 s frozen here, over
   5 s on a slow CPU. The label element now keeps its text node (0.02 ms). New test. (cfe78222)
   This relies on the element id inside recharts; if an update renames it, the chart is only slow again and the test says so.
3. **staff-product-photos.spec:4** (red once on desktop, 51783627526). A photo dropped before the gallery had loaded
   vanished without a word; now it stays in the queue. New test; the old one waits for the button. (40131bda)
4. **checkout.spec :352, :360, "duplicate capture": the product is right.** They ran on Vite's development server, which
   compiled the page inside the 30 s of the test. They now run on a built shop, as customers get it. (91492e1e)

No time limit raised, no retry, no wait by the clock.

## Proof (desktop, 4 workers, CPU slowed 4 times in the browser)
| Test | Before: red | After: red |
| --- | --- | --- |
| Ward field, zones 1.5 s late | 40 of 40 | 0 of 40 |
| Two currencies | 40 of 40 | 0 of 40 |
| Photos, gallery 0.4 s late, CPU not slowed | 35 of 40 | 0 of 40 |
| duplicate capture, cold cache, 3 workers before | 37 of 40 | 0 of 40 |
| :352 and :360, cold cache | 22 of 40 (10 and 12 of 20 each) | 0 of 40, and 0 of 80 in a longer run |

- With 3 workers :352 and :360 were green 40 of 40 before the repair too; they need 4 workers to fail.
- A first "after" run of "duplicate capture" was red 2 of 40: unpaid orders of my earlier runs gave their stock back after
  30 minutes. Repeated on fresh databases: 0 of 40. CI starts fresh and stops after 20 minutes.
- Before joining main: all specs but the 3D group, both screens: 1037 passed, 13 skipped (some only run on CI).
- After joining main: checkout, staff-revenue and staff-product-photos on desktop: 56 passed; build green.
- Unit tests before joining: 41 passed.

## Open
- cash.spec:290 (51746400077) and chat.spec:192 (51783627526) were red once on one screen; main already has repairs.
- ui.spec.ts still uses the development server. It was not red in any log read, so it was left.
- The :has() rules make every new node on every page cost some milliseconds; only the chart was repaired.

## Not checked
CI on this branch (not started), the 3D group, the picture comparisons (CI only), the backend tests (no backend change),
the full suite after joining main, phones under load. The CI traces could not be downloaded (network rules), so the causes
rest on the CI logs and on the same errors made here.
