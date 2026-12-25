IN PROGRESS (the whole backend suite is still running)
Verdict: merge yes, from `claude/vietqr-fixes`, not from `claude/vietqr`

# N19: independent review of the VietQR transfer

Reviewed `claude/vietqr` 79712041 against `main` 45e32550 (already joined there, so no new merge). The diff was read before the N16 report. Repairs: `claude/vietqr-fixes`. Postgres 18.7, no real call to SePay or a bank.

## Repaired (each test failed first)
| Fault in `claude/vietqr` | Effect | Repair |
| --- | --- | --- |
| SePay's webhook may leave `referenceCode` empty. The API then listed the same transfer with a reference and it was counted again. | Order "paid" plus a "second" transfer: **staff would send back money that never came** | Without a reference, the same amount, second and order mean the same transfer. Reports of one amount wait for each other |
| `rollback.sh` had no guard for bank transfers | The older release refuses the reports, leaves an open order "checking" and cannot close its refunds | `f_bank_transfer` guard in `deploy.sh`: refuses while an order, a refund or unknown money is open. DEPLOY.md says how to finish them |
| An order that the older release left "checking" never closed, also after the new release came back | The cart and account deletion stay blocked | The sweep closes it |
| A refund that the older release reserved for a bank order is "due" | No worker sends it, no page shows it: **the customer never gets the money** | "Held refunds" shows every unpaid bank refund |
| One unreadable row in SePay's list stopped the reading | Every lost webhook after that row stays lost | Row by row; the log names only the error class |
| OFF was visible: terms, returns, privacy and "Held refunds" spoke of bank transfer | Against "nothing visible" | Shown only while it is on. Unknown money that still waits stays visible to staff |
| After staff had paid money back the order page still said "Staff will send this money back" | Wrong for the customer | It says that the money was sent back |

The two faults of the older release were also reproduced by running the code of `main` on the new schema.

## Attacks that the branch withstood
- Forged, unsigned, altered and old signatures; a body over 64 kB; the same report twice at once and later.
- Amount 1 dong off, three transfers for one order, two at once: one sale, the rest held refunds.
- Ten kinds of bank noise around, inside and after the text; two orders in one transfer goes to staff.
- Transfer, worker and sweep at the deadline together: one end state, stock back once, one refund.
- Late money for an expired bank order after the customer ordered again by card: the card order is untouched.
- Two administrators close one refund at once: one 200, one 409. Revenue goes back to where it was.
- Paid delivery order, two more transfers, then cancellation: each comes back once, the fee included.
- Export lists the transfers; account deletion waits for the refund.
- OFF: no choice, quote refused, webhook 503, no account on older orders.
- Migration: one head; up, check, down, up fine; down refused when bank records exist.

## QR text
Read back by a second reader written for this review (own tag/length/value parser, bitwise CRC with polynomial 1021 and start FFFF), for 1- to 19-character accounts and amounts from 1 to 499,999,999: version 01, dynamic 12, `A000000727`, BIN, account, `QRIBFTTA`, 704, exact amount, VN, text of 16 characters (62.08), CRC. All correct.

## Documentation, read on 2026-12-25
`developer.sepay.vn` and `vietqr.net` are blocked by this session's network settings. The SePay pages were read in the Context7 copy and in search excerpts; **neither gives page dates**.
| Page (developer.sepay.vn/en/...) | Says | Code |
| --- | --- | --- |
| sepay-webhooks/xac-thuc | `sha256=` HMAC of `{timestamp}.{raw_body}`; samples refuse more than 300 s | same |
| sepay-webhooks/tich-hop-webhook | `id` is the same on every retry, use it to tell reports apart; `referenceCode` can be empty; answer 200 `{"success": true}` in 30 s | same, after the repair |
| sepay-webhooks/xu-ly-loi | "Test send" uses a mock ID such as 0; retry only when switched on (8 attempts in about 33 minutes) | ID 0 gets 400, as in SePay's own samples; now in the README |
| sepay-api/v2/giao-dich/danh-sach, sepay-api/v2/sandbox | UUID as ID, whole amounts, at most 100 a page; host `userapi-sandbox.sepay.vn` | same |

**NAPAS/EMVCo: the official PDF was not readable.** Secondary sources that quote NAPAS v1.5.2 (account up to 19 characters, purpose up to 25, CRC ISO/IEC 13239, tags as above) agree with the code: https://dev.to/oddeggs/reading-vietqr-on-the-phone-tlv-napas-and-28-bank-apps-4ghl , https://github.com/RinNguyens/vnlogos/pull/96 .

## Compared with the N16 report
Its table of cases is right, except "counted once, told apart by the bank's reference" (first repair). "Off" was not complete, and rollback was not mentioned. Its open point on the two privacy pictures should be gone, because the privacy page with OFF has the text of `main` again; CI has to show it.

## Run
| Check | Result |
| --- | --- |
| Whole backend suite | RUNNING |
| Browser: bank-transfer, held-refunds, policies, cash; desktop and phone | 92 passed |
| Frontend unit tests, build; ruff, format, mypy | 39 passed; clean |

The browser test for OFF failed on the old pages because they never ask whether the way is on. The delivery-fee, noise, race and QR tests passed at once: they are attacks, not repairs.

## Open (not a reason to wait, the way is off)
- The assistant's written answer says that bank transfer cannot be chosen. Edit it when switching on (README).
- A customer who placed a bank order cannot switch to card until its 30 minutes end, and a guest can hold stock for as long; card orders behave the same.
- A webhook after the deadline is late even when the transfer was in time: staff send it back.
- With the way off again after use, the privacy page no longer names SePay although amounts and references are kept.
- Nothing in a report tells test money from real money. Never enter a live account or secret.

## Not checked
- SePay itself, a banking app, and the drawn QR picture (only its text). A look at public QR packages for a third reader was blocked by the session's permission check and not tried another way.
- `rollback.sh` as a whole with containers: only its question was run on Postgres. The full browser suite and the CI pictures.
