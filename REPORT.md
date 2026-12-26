DONE

# Review of the customer journeys branch (26/12)

Pull request **#174** (`claude/journeys-0102` into `main`), a draft. It was not merged itself; see the update below.
It is `dinh144/journeys-0102` at 83b03301 with `main` at bf03a37b merged in (no conflicts), plus one commit, df70a954.
Later `main` moved to 14b4f007 and both sides had changed the order page. 89299eae merges it: the printable order slip and the trade-in notice are both kept.
d7311e90 then merges `main` at c0e4055e, which changed only two API fuzz test files.

**Update, 26/12 06:16 UTC:** the work is on `main`. Release #178 included this branch up to df70a954, with the fix and its test.
#174 has nothing left to add and can be closed without merging.

## Findings
- **Guest order access and sign-in:** one timing rule was made consistent with the rest of the branch and with the words on the account page. Fixed, see below. Access before and after sign-in, sign-out, a repeated sign-in, a new password and an expired session otherwise does what the branch intends.
- **Orders:** no case found where an order is lost. A guest can open one again with its ID and email.
- **Amounts:** the price before credit adds up with goods, services, delivery fee and trade-in credit. The reminder to bring the old bike leaves once a store has it or the order is closed.
- **Test ride list and confirmation before handover:** no fault found.
- **Vietnamese, English, accessibility:** no fault found.
- **Tests:** none loosened. Changed assertions follow the new confirmation step, or the field that now reads its own message. No limit was raised.

## Fix
| Fix | Test |
| --- | --- |
| An order link opened during a sign-in lasts at most 2 hours, and no longer than the sign-in | `test_a_link_opened_near_the_end_of_a_sign_in_ends_with_it`, 2 cases: failed before, pass after |

## Checks
| Check | Result |
| --- | --- |
| ruff, ruff format, mypy | pass |
| `pnpm build` with type check, `pnpm test` | pass, 128 tests |
| Backend suite here, with the fix | 2496 passed, without the backup tests and one share preview test, which need Docker |
| Browser tests here, 12 files for the pages where both changes meet | 528 passed, 16 skipped |
| Full CI on d7311e90, [run 51903163938](https://github.com/dinh144/tori/actions/runs/51903163938) | all jobs green, including the Docker tests, all browser jobs and the API fuzz |

The local test numbers are from 89299eae; before it, CI on df70a954 was green too, and 16 browser test files gave 622 passed, 16 skipped.
The local backend run used PostgreSQL 16 and the local browser was slightly older than the pinned one. CI used the project's own versions.
The frontend has no lint script, so its lint step was the type check in the build.

## Open
- Close #174: its changes are on `main` through #178.
- A visit booked as a guest closes with the sign-in, at the latest after 7 days, even when the visit is later. The branch chose this and the account page says so. Please confirm that it is wanted.
