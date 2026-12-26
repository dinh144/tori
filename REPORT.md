PARTIAL

# Release 02/01: seven branches joined (26/12)

Pull request **#178** (`claude/release-0102` into `main`), a draft, last commit 43207001. Not merged, not deployed, no other pull request closed.

PARTIAL for one reason: two comparison pictures of the privacy page must be replaced by hand, see "To do". Until then `ci-ok` is red.

The repository has no AGENTS.md or CLAUDE.md, so CONTRIBUTING.md was followed.

## In and out

| Branch | Tip | State |
| --- | --- | --- |
| claude/staff-0102 | 98d8a2ce | in, was green |
| claude/delivery-0102 | 4ba73b15 | in, was green |
| claude/journeys-0102 | df70a954 | in, was green |
| claude/change-log-0102 | 20e0b78b | in. Its two red tests came from its older base and are fixed by the staff branch |
| claude/warranty-photos-0102 | 87f89b21 | in. Red for the privacy pictures, and for `chat.spec.ts:268`, which passes in the release |
| claude/event-mails-0102 | 0421ade5 | in, was green |
| claude/walk-0102 | 8bd0abe2 | in, was green |
| claude/ideas-0102 | | out, as asked |

`main` moved four times during the work: #172 (money tests), #177 (lighter scripts) and #157 (product videos, printed order slip, recently viewed) and #179 (fuzz hook). All four are merged in.

## Conflicts and answers

| Place | Answer |
| --- | --- |
| Order page, customer | Headline with what became of a failed delivery, one statement about the money, short code plus full ID, address, trade-in note loaded only when needed |
| Order API, staff desk, `admin.tsx` | Fields and imports of both sides |
| Account form | "Full order ID" and the new sign-up answer |
| Warranty and repair answers | The log entry with values, the mail and the photos, all in one transaction |
| Chat | Both imports |
| #157 on the order page | The slip notice, print button and `no-print` parts of `main`, with the short code, address and trade-in note of the release |
| Migrations | `f_product_videos` (from `main`) -> `f_change_log` -> `f_warranty_photos`. One head, no migration of `main` changed |
| Browser tests of handover | The new name of the cash button and the one confirmation |

## Clean merges that were wrong together, fixed

- The handover question showed the full order ID, the page its short code. Now both use the short code.
- Help on reopening an order said "order ID" where the form asks for the full one. All places now say "full".
- The assistant's answer about mails left out the mails for a missed or failed delivery; README left out the warranty answer; the demo script used the old name of the cash button.
- The change log put Vietnamese texts into English sentences without marking the language. `words.spec` found it once the branches ran together. The page now marks them; new unit test.
- A new staff test counted from the wrong starting number and failed when other tests had left held refunds. It now starts from the count of the same filter and still demands exactly one more.
- #157 brought two kinds of change, saving and removing a product video, without a sentence in the new change log. They now have one, with the product name and the values; its test checks this.
- A test of the pickup limit removed the workshop days of other tests when it cleaned up, and failed in CI when one of them had a booking. It now removes only its own days; reproduced before and after.
- DEPLOY.md, section 7, says to let the mails about the store's answers go out before a rollback, with the query to count them.

Looked for and not found: a second confirmation for one action, a mail sent twice, a kind of change without a sentence, a new stored order field missing in the data export.

## Checks

| Check | Result |
| --- | --- |
| Backend suite here, before `main` moved | 2511 passed; 11 backup tests and 1 share test need Docker, which is missing here |
| After the last changes, here | the 7 affected test files: 66 passed |
| ruff, ruff format, mypy | clean |
| Migrations | up, `alembic check`, down one, down another, up, down to base, up: clean (PostgreSQL 16 here, 18 in CI) |
| `pnpm build` with type check, `pnpm test` | pass, 129 tests |
| `pnpm lint` | not run: the project has no such script |
| Browser tests here, 7 files of the joined pages | 368 passed, before the change log fix; the change log, words and budget tests passed after it |
| After #157, here | migrations up, down three, up, down to base, up; ruff, mypy, build; 137 unit tests; 61 backend tests of the change; 352 browser tests in 7 files, 1 failed: a layout check in `order-states.spec.ts`, then 100 of 100 repeats passed. It measures two elements one after the other |
| Full CI on 43207001, [run 51899815776](https://github.com/dinh144/tori/actions/runs/51899815776) | 2612 backend and 1690 browser tests and all 4 API fuzz jobs passed; 2 failed, both the privacy picture |
| Full CI on 844f97ac, before #177 and #157, [run 51892437301](https://github.com/dinh144/tori/actions/runs/51892437301) | 2532 backend and 1674 browser tests and all 4 API fuzz jobs passed; 2 failed, both the privacy picture |

No test was loosened and no limit raised.

## To do

1. **Replace two pictures.** The privacy page is one line longer because it now names warranty photos. CI redraws them through `update_snapshots`, but this session's network does not reach the place where GitHub keeps them (`productionresultssa9.blob.core.windows.net`), so nobody has looked at them. A local render of the page looked right. The other six pictures did not change. They are kept until about 29 December. On the release branch:
   ```sh
   gh run download 51896101972 -n snapshots-2 -D /tmp/s2   # desktop
   gh run download 51896101972 -n snapshots-4 -D /tmp/s4   # phone
   find /tmp/s2 -name 'privacy-desktop-linux.png'
   find /tmp/s4 -name 'privacy-phone-linux.png'
   ```
   Look at both, copy them to `frontend/e2e/visual.spec.ts-snapshots/`, commit, push. Use this run only, once it has finished: #157 changed the same page, so pictures from earlier runs are out of date.
2. Press **Ready for review**, wait for `ci-ok`, then merge. #173, #174 and #176 are contained in #178; closing them is left to the owner.

## Risks

- After the first sent warranty photo, `rollback.sh` refuses a release from before this one: only a fix forward. Copy a backup to another machine before deploying.
- Before going back to an older release, the mails about the store's answers must have gone out. The script does not check this.
- #165 changes the same mail, after-sale and deletion code: expect conflicts there.
- A visit booked as a guest closes with the sign-in, at the latest after 7 days. The journeys report asks the owner to confirm this.
- Not checked: real mail delivery, real phones and screen readers, a real rollback, the Android app (its API contract test passes).
