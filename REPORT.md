DONE

# N9: independent look at the joined features (branch `claude/train-2-checked`, edce37b5)

**Land: yes, but as `dinh144/ideas-1231` plus one commit of mine (3aaf225e), not as this branch.** That branch holds the same join and newer
repairs, and mine lacks the redrawn privacy pictures. Do not land `claude/train-2` by itself: there the two personal switches are on
before the customer agrees.

## What was joined
| Commit | What | Conflicts |
| --- | --- | --- |
| start | `claude/train-2` 438b54b5 (N21 says DONE) | |
| 00b2cd4e | `main` 169fc31d. It already holds `claude/stronger-tests` and `claude/load`, so they were not merged again | 4 files |
| c1d681b5 | `claude/ideas-fixes` 1b7fcac8 (N23 says DONE, merge yes). Not named in the brief: train-2 is not fit to land without it | 6 files |

You joined the same parts on `dinh144/ideas-1231` while this job ran. I compared the trees (50bfb05a): **no difference** apart from your
own newer commits, your pictures and the app's copy of the API. The two joins are not fully independent: I looked at your solution for the
delivery line and the product page, and saw part of your second merge, before I made mine.

## Dropped or doubled
- **Nothing lost without a word.** All ten merges read with `--remerge-diff`. Each source branch and `main` compared with the joined tree
  line by line: every line that is missing was replaced by a later commit or by a conflict solution that says the same.
- **Nothing doubled.** No line stands more often in a merge than the two sides explain.
- **Lost in meaning, no conflict shown:** see the fault below. It is the only one found.

## Fault repaired
| Fault | Commit |
| --- | --- |
| Main's payment status met bank transfer. A customer sends too little, the order runs out, staff send the money back: the order page said "Payment being checked, do not pay again" for ever. The other way round, with two wrong transfers, it could say "Refunded" while one was still owed. Four cases tested; three failed before the repair. **`dinh144/ideas-1231` still has it.** The commit applies there without a conflict; 149 money tests passed on 046363ce with it. | 3aaf225e |
| Test only: the ward test expected main's single delivery day; the joined page shows a range. Same line as your 046363ce. | edce37b5 |

## Where money parts meet
| Meeting | Result |
| --- | --- |
| Deposit by card, rest in the till, both items returned | Card part first, then cash; only the cash leaves the till, difference 0 (new test) |
| Bank order with trade-in credit, old bike missing or wrong | The lower amount goes back by hand, the credit is free or ended (new test) |
| Bank order with a point offer: collected, late, cancelled | Points once, or budget freed once (new test) |
| Bank order with late, short, too large or several transfers | All go back by hand; status right after the repair (new test) |
| Parcel paid by bank comes back | Goods refunded by hand, fee kept, mail names the bank account (test of N21, read) |
| Bank refund on "Held refunds" | Can only be paid by hand; "send again with Stripe" is refused (read, existing test) |
| Counter sale above the card limit, return at the desk, exchange in the next shift | No deposit, till and receipt right (read, existing tests) |
| Limit of 3 open orders | Counts cash and deposit orders, not bank and not counter orders (read) |
| Revenue | Counts bank and counter sales once; wrong transfers never (read, existing tests) |

## Runs
| Check | Result |
| --- | --- |
| Migrations with `main`'s data (400 demo orders, 3 card orders paid in the till): up, check, one down, up; and down to `f_deposit`, up | Passed, one head `f_bank_transfer`. Payments, orders, captures and refunds unchanged |
| Rollback: `main`'s own checkout, cash, deposit, reward and parcel tests on the new database | 292 passed, 1 failed as it must (it runs main's downgrade on a newer database) |
| **Whole backend suite, CI run 51842260053 on edce37b5** | 2697 passed, 9 skipped |
| **Whole browser suite, same run, 3D included** | 1443 passed, 2 failed: the two privacy pictures (the text grew; your 50bfb05a redraws them) |
| Build, unit tests, API fuzz as customer, staff and administrator, same run | Green |
| Whole backend suite, local, 14 workers | 2704 passed, 2 demo tests ran into their 120 s limit on the full machine; alone both pass |
| Android workflow 51841404008 on 3aaf225e | 129 of 138 passed; the 9 others are the known pictures. Lint and APK did not run after them |

## Left out
- `claude/android-checked` (N25): its report says no until nine pictures are looked at. So the app still calls a paid deposit "Not paid yet".
- `claude/steady-tests`: `main` already has all four of its repairs. `claude/words`, `claude/fast-pages`, `claude/fuzz-fixes`: not named, not looked at.
- `main` moved to 34a6d856 (PR 163, account deletion) at the end. It is not in my branch.

## Open
1. Take 3aaf225e into `dinh144/ideas-1231`: `git cherry-pick 3aaf225e`. Then its own CI must be green; I did not run its whole suites.
2. Your seven newest commits there (014cf490 to 046363ce: suggestions, offers, prices, bank limit, privacy) were not reviewed, only run against the money tests.
3. The till counts the rest of a deposit as cash also when staff write a reference for it. Right for a receipt number; wrong if a store
   takes that money by card or transfer. Decide whether that may happen.

## Not checked
A real deploy or rollback, the live site, Stripe, SePay, mail, a real phone. The pictures themselves.
