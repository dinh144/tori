DONE

# N13: review of dinh144/staff2-0102

PR: #173 (claude/staff-0102 into main). Not merged, not deployed.

## Findings and fixes

1. A deposit order that was cancelled, refused or expired showed nothing about its money in the customer's order list while its refund was waiting. Fixed (6e2a58c3); 3 backend cases failed before and pass now.
2. The order page could say "already refunded X" and "Not refunded yet" side by side. Fixed (c74c6f71); new unit test failed before.
3. After the merge with main, two pages were 1 KB over their limits in budget.spec (order page 340 of 339, staff orders 421 of 420). Fixed by loading the repair desk and the wallet only where they are shown (47b749bc). No limit was raised.
4. One existing repair test had lost its input data (its `parametrize` line went to a new test). Restored (c9335984). No other loosened test found.
5. The common questions spoke of cash as if the shop always takes it. Fixed (262a3f86).
6. One merge conflict in tokens.css: both sides had the same footer fix; main's version was kept.
7. checkout.spec still looked for the full order ID on a line of its own (found by CI). It now looks for the labelled line, and its check that a stranger does not see the ID can fail again (98d8a2ce).
8. An older handover test, also on main, left a visit for today and broke test_public_stock when that ran later. The visit is now dated yesterday.

## Reviewed, no change needed

- Rights: other store, customers, guests and administrators on the list, the count and the filter.
- Lost updates: handover checks, stock and repair work lock and compare versions.
- Speed with about 29,000 orders on Postgres 18: first page 0.2 s, count under 0.1 s, review filter about 0.1 s. No index added. Page 100 for a store takes about 1.2 s.
- Handover checks show the colleague's email: the user model has no display name, so this stays.
- Money rules are unchanged. No database change. visual.spec covers no page that changed, so no picture was redrawn.

## Checks

- Full backend suite after the merge, before the fixes: 2458 passed, 2 failed (test_backup INT case, test_public_stock week hours). Both pass alone; the second is explained in 8, the first depends on timing and passed in both CI runs.
- Backend tests of the change after the fixes: 376 passed. ruff, format and mypy: clean.
- pnpm build and pnpm test: passed (118 tests before the fixes; the new one passes on its own, the full run is in CI).
- pnpm lint: the frontend has no lint script; tsc runs in the build.
- Browser tests of the changed pages (15 files, desktop and phone): all pass after the fixes. Four failed at first because old local servers were still running; they passed on a clean rerun.
- CI of PR #173 at 98d8a2ce: every job green (backend, frontend, six browser jobs, three API fuzz jobs, ci-ok). The first run was red because of 7 and 8.
- Later main (14b4f007, with the print button for the order slip) was merged in as cedc42cb. Two conflicts, both sides kept. CI is green on that commit too.

## Open

- The branch name cloud-report-n13 was already used by an older report, so this one is on cloud-report-n13-staff.
- Everything in PR #173 reached main through the release PR #178, merged by the owner on 2026-12-26. PR #173 has nothing left to add and can be closed.
- The changed pages were tested in the browser but not looked at by eye.
- Display names for staff, if wanted, need a new field.
