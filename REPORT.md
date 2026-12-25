DONE

# N10: release, backup and rollback drill, branch `claude/drill`

Upgrade, rollback, forward and restore work, and none of them lost a row by itself. Six faults around them were
fixed. The worst: a second `./rollback.sh` could break sign-in for everyone while the site showed as healthy.

## What was drilled, and what was replaced
- `claude/train-1` is already in main (65270aaa), so there was nothing to deploy. I drilled **main -> `claude/train-2`**
  (961ad4e5, six new migrations), and on a second machine **34268b4b -> main** (after-sale and deposits).
- train-2 does not merge cleanly with main yet: `states.spec.ts`, `checkout.tsx`, `policies.tsx`, `staff-audit.tsx`,
  `staff-orders.tsx`, `tokens.css`. The drill used train-2's files as they are, so main's last PRs were missing there.
- Real: `deploy.sh`, `rollback.sh`, `backup.sh`, `restore.sh`, the Compose file, both Dockerfiles, Caddy, Postgres 18.7.
- Replaced: GitHub by a local clone; sslip.io and its certificate by `tori.localhost` with Caddy's own certificate;
  the build network by the VM's proxy; Debian's ImageMagick by the VM's copy (that host is blocked here).
- No Stripe, mail, Google, model or AWS call was made. All keys were empty.

## Result (each time: cash order, review, return with cash refund, trade-in, delivery trip, 31 pages)
| Step | Result | Site down |
|---|---|---|
| main with demo data (400 orders) | works | - |
| Upgrade to train-2 | no row lost; only new columns and tables | 8 s |
| Use, `rollback.sh`, use | works on the newer database | 8 s |
| Forward again, use | works | 8 s |
| Restore the backup from before the upgrade | same rows in every table; `login_limits` is left out on purpose | about 10 s |
| Same backup on a new machine | works | - |
| A release that cannot start | the old one comes back by itself | 19 s |
| Rollback past a trade-in | refused, the site comes back | 6 s |
| Docker restarted (stand-in for a reboot) | the site is back by itself | 5 s |

`/api/admin/returns` answered 404 on train-2 only because main's newest pages are not in it yet.

## Fixed (each with a test that failed first, except the texts)
| Fault | Effect | Commit |
|---|---|---|
| `rollback.sh` twice starts the newer release again, without its migrations | After an old backup was restored in between: every sign-in is a 500, health is green, and `deploy.sh origin/main` does not repair it | 971ba278, reworked in the last commit |
| A failed `restore.sh` leaves a full copy of the customer database, and does not say so | Personal data stays behind unnoticed | f7d51d85 |
| `restore.sh` prints "Restored" while the site still answers 502, also if it never comes back | Misleads | c7c30696 |
| `deploy-entry.sh` cannot move `main` on a server set up from DEPLOY.md | Automatic deployment is blocked on a new machine | 86adc407 |
| Only 7 backups are kept and every deployment takes one | A busy day deletes the whole week. In the drill the backup from before the upgrade was gone within 15 minutes | 6713b9a8 |
| DEPLOY.md, see below | | 6c01115a |

`deploy.sh` now refuses a rollback to a release that has migrations the active one lacks, and names the command to use.
Backups: the 7 newest stay, and the last one of each of the 7 newest days.

## DEPLOY.md
Run as printed and right: section 3 (settings), 4 (first start, demo data, locking accounts), 6 (apply settings), every SQL
command of section 7, and 8. Wrong or missing, now corrected:
- A restore removes everything done since the backup. New: a query that lists the lost orders, and a word on Stripe.
- After a failed deployment do not run `rollback.sh`: the old release already runs, and it would go back one more.
- `./deploy.sh <old commit>` is no way back when there are migrations.
- Backups made after a rollback can only be restored with the newer release.
- The rehearsal database has to be dropped; `.env.prod` is in no backup; nobody is told when the nightly backup fails.
- A new machine also needs `tori-deploy-entry`.

## Tests
- Backend suite with the first five fixes: 2365 passed, 14 failed. 13 were older rollback tests that my first version of the
  rollback fix broke. I changed the fix, not those tests: they pass (24 of 24), as do the 10 script tests.
  The full suite was not run again after that change.
- The other one fails on plain main too: `test_demo_activity_rerun_finishes_an_order_a_crash_left_half_done`
  (`cash_received`, expected `delivered`). I ran it after midnight in Vietnam and did not look for the cause.
- ruff and mypy are clean. `claude/drill` merges into `claude/train-2` without a conflict.

## For you to do
- Look for forgotten copies on the live server: `docker exec tori-prod-postgres-1 sh -c 'psql -U "$POSTGRES_USER" -l'`.
  A name that starts with `restore_` is a copy from a failed restore.
- After the merge, install `deploy-entry.sh` again (section 7). The present one works if the git setting was made by hand.
- Copy a backup to another machine before train-2 goes live.

## Not checked
- The live server, AWS Systems Manager, a real certificate, the 4 GB machine, sections 1 and 2, the cron lines.
- Rolling back with open bank transfers, point offers, counter sales or card deposits in the database.
- A full disk, a power cut in the middle of a step, a real Stripe refund around a restore, the pages in a browser.
