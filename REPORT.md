DONE

# Coursework documents against main (26/12/2026)

Branch `claude/bao-cao-0102`, head `073368aa`, checked against `main` at `bf03a37b`. No pull request, no merge, no deployment.
There is no AGENTS.md or CLAUDE.md; I followed README.md and CONTRIBUTING.md.

## Read first
1. **Do not merge `claude/bao-cao-0102` into `main`.** It was made from `claude/bao-cao-final`, as asked, so it also carries all code of `dinh144/ideas-1231`. To land only the documents, start a branch from `main` and run `git checkout origin/claude/bao-cao-0102 -- docs/bao-cao`.
2. **Decide about the ideas branch.** Everything that exists only there is in one file, `docs/bao-cao/09-dang-cho-quyet-dinh.md`. Not landing it: delete that file, nothing else changes. Landing it: section 9.7 lists what to change elsewhere. The file describes `175f72c5`; the newer `claude/ideas-0102` differs in two points, named in the file.
3. **Rehearse the 5-minute path with a person and a clock.** Its times are estimates.

## What was wrong, and is corrected
| Subject | Before | On main |
| --- | --- | --- |
| API routes | 255 | 225 |
| Routers | 51 | 43 |
| Administration routes; open to staff | 120; 56 | 99; 45 |
| Tables | 103 | 96 |
| Migrations; last one | 68; `f_bank_transfer` | 62; `f_role_reasons` |
| Backend tests in CI | 2,715 passed, 9 skipped | 2,451 passed, none skipped |
| Unit tests of the web | 52 | 118 |
| Browser tests in CI | 1,469 passed, 13 skipped | 1,536 passed, 28 skipped |
| Backend coverage, lines; branches | 96.3%; 89.2% | 95.9%; 88.6% |
| Photo tests in CI | "CI does not cover them" | CI installs ImageMagick and runs them |
| Code line numbers | those of the ideas branch | 544 moved to main |

- Described as present but not on main: counter sales, bank transfer, point offers, price suggestions, forecast, cart suggestions, popular sort, delivery range, next service, returns and warranty asked by staff for a counter buyer. All are now in part 9 only.
- Missing, now added: after 10 seconds without a database turn the API answers 503; sign-in has a limited queue; tests for page weight and for both languages; two more marked shortcuts.
- Demo script: `python -m tori.demo` must run before `--activity`, otherwise it stops with an error; the shorter way to the cart is used.

## Diagrams
All 25 were rendered with Mermaid 11 at page width and looked at: 23 for main, 2 in part 9.
- The nine data diagrams were up to 4,200 pixels wide, so their text could not be read. They now show tables and links; the columns are in a list under each one. `er.py` writes both.
- The architecture picture and six sequence diagrams were redrawn narrower, and cut names were fixed.
- The catalogue diagram (2.2) still has the smallest text, about 9 pixels at page width. Open it large on a slide.

## Demo path of 5 minutes
In `08-kich-ban-10-phut.md`: five steps (bikes, order, delivery and cash, revenue, change log), 4:30 plus 30 seconds spare. Every step has a fallback, with seven pictures of main in `docs/bao-cao/du-phong/`.
- A script clicked through all five steps, and through the 10-minute script, on main with demo data.
- On a local machine the second half of that run asked no address outside the machine. The first half was not recorded for this.
- The demo data has only two of the chosen bottles in Ho Chi Minh City, so return the goods after each rehearsal.

## Gaps the team must fill (marked "cần bổ sung")
- Who did what, and who speaks and clicks at each step.
- Rehearsal times.
- Why these technologies, why an Android app, why the limits of 20,000,000 ₫, 10% and 7 days.
- Expected users, speed goals and results of trying the shop with people.
- The live server: its real size and cost, which features are on (cash is off in the sample settings), if the nightly backup is set up, if a restore was ever tried, and the GitHub ruleset.
- Hand tests on the live site with Stripe, mail and Google sign-in.

## How it was checked
| Check | Result |
| --- | --- |
| Route table against the running application | 225 of 225, with the line of each declaration |
| 107 GET routes called as guest, customer, staff and administrator | Match the table, with the exceptions it names |
| Data diagrams against the models of main (`er.py`) | Match: 96 tables |
| Code references | All 1,168 point to an existing line that is not empty; those of parts 1 to 8 were also read beside their claims |
| CI numbers | Read from the logs of runs 51864455504 (main) and 51863327906 (same code, with the fuzz) |
| Backend tests here, for the coverage | 2,439 passed. 12 could not run without Docker (11 backup, 1 share preview); CI ran them |

Not checked: write routes with every role (read from the code, as before), the live site (this session cannot reach it), the Android app (no SDK), and a build of the merged branch. Its 11 frontend conflicts were resolved with the answers of `claude/ideas-0102`. The local database was PostgreSQL 16, not 18.7.
`er.py` reports differences when run on `claude/bao-cao-0102` itself, because the models of the ideas branch are there. On main it passes.
The older `docs/kich-ban-demo.md` was not changed.
