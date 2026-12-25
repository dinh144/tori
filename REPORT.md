DONE

# N15: counter sales (issue 53), branch `claude/counter-sales`

Base: `origin/claude/train-1` (3589f63).

## Design
**Reused as it is.** A sale is an `orders` row with quote, lines, units, payment, capture decision, stock movement and
history, made by the same functions as a web cash order (`quote_view`, `snapshot_fulfilment`, `move`, `confirm_cash`,
`record`). Payment: method `cash_pickup`, state `cash_received`. Hand-over: appointment `collected`, history `collect`.
So lists, search, revenue (source cash, day of the sale, this store), returns, exchanges, warranty, serials,
handover card and cash refunds see an ordinary order that was collected.

**New, one migration `f_counter_sales`** after `f_review_samples`:
- `till_shifts`: store, who opened and closed it and when, opening cash, counted cash, expected cash, note.
  One open shift per store (unique index). Each shift owns one closed pickup slot; the appointment of a counter
  order points to it. That is how a counter order is known, and why the release before this one can read it.
- `variants.barcode`: optional, unique. The shop had no bar codes at all.

**Flow.** Open the shift with the counted cash -> scan or search -> cart -> price from the server -> cash received,
change -> order, receipt -> close the shift with the counted cash; the difference is stored.

**States.** Shift: open -> closed. Order: `kept`, paid and collected in one transaction; there is no unpaid state.

**Races.** Same key twice: one order (the guest id comes from staff member and key). Last item, two buyers: inventory
rows are locked in the order of the web checkout. Price changed: refused with the new total. Sale against closing:
the sale shares the lock on the shift, closing takes it alone. Web cash paid at the desk takes the same lock.

**Rights.** Staff only at their own store, admins at every store. Only admins assign bar codes.

**Person.** Contact is optional. With an email the order is a guest order: link, claim, export and deletion follow
the present rules. Without one there is no personal data; staff ask for the return or the warranty at the desk.

**Old release on the new schema.** Only one new table and one nullable column. It reads counter orders as collected
cash pickups. It does not know shifts, so cash it takes while a shift closes can be missing from that count.

**Card.** Not built: the present card way is a Stripe page in the customer's own browser with a wait for the webhook,
so the goods could not leave the desk at once.

## Pages
`/admin/counter` (shift, search and scan, cart, payment, count), `/admin/orders/<id>/receipt` (print or PDF, again at
any time), and on the order page of a counter sale: return and warranty requests by staff.
- No connection: the cart stays on the device (goods only, no contact) and payment is off.
- Answer lost after paying: the cart is locked and the page asks the server for that sale. It is never sent twice.

## Choices the owner should know
1. Cash only; see "Card" above.
2. `TORI_CASH_ENABLED=0` turns off cash for web orders only, not the desk.
3. A sale needs an open shift. There is one shift per store, not per person or per till.
4. The expected cash holds counter sales, web pickups paid in cash and cash deliveries recorded at that store, less cash
   refunds. Cash taken while no shift is open is in no count. Taking cash out during a shift (bank) has no entry of
   its own: it shows as a difference, to explain in the note.
5. Clerks count blind: they see the expected sum only after closing, and only the last shift. Admins see it at any
   time, and the last 20 shifts. A closed shift cannot be changed.
6. Staff may ask for a return or warranty for counter sales only. An admin still approves, settles and pays it back.
7. Discount codes work by the present rules. Points do not: the buyer is a guest, so none are earned or used.
8. The limits of the web cart hold: 10 different items, 10 of each. No workshop services at the desk.
9. Stock comes from this store only, and never what is held for a customer.
10. The receipt says that it is not a VAT invoice. It shows no staff name and no customer.
11. Bar codes: none are filled in. An admin scans an unknown code on the page and types the item code once.
12. The confirmation mail is the present one ("thank you for ordering"), sent only when an email was written down.

## What was run
| Check | Result |
| --- | --- |
| Backend suite (Postgres 18, 4 workers) | 2155 passed, 1 failed: `test_spending_is_capped_unless_an_admin_chooses_otherwise`. It fails the same way on `claude/train-1`; `claude/train-main` has a commit on it (a06c86c). |
| ruff, format, mypy; `pnpm build`; unit tests | clean; clean; 41 passed |
| Alembic | one head; upgrade, check, down one step, up again. Down refuses while counts or bar codes exist. |
| Browser suite without the 3D group | 917 passed, 13 skipped, 2 failed: the count of staff menu entries, now 14 instead of 13. Test updated, file passes. |
| 3D group | `bench` 32 passed, 2 skipped (run apart with the right browser path). `shop.spec.ts:36` (a photo of our own server) fails on desktop, also on `claude/train-1` here. The rest passed. |
| New `counter.spec.ts` | 8 passed: both languages, 1440 px light and 390 px dark, axe, no sideways scrolling, print view. |
| API fuzz of the desk and order routes (admin, staff, customer) | no failure |
| Release before this one (`claude/train-1` code) on the new schema | reads a counter order in list, detail, warranty, revenue, audit log and export |

Commits: 0) backend and migration, 1) pages, 2) menu count in `states.spec.ts`. The browser here was Chromium 1243, not the
1259 that the project pins.

## Open, not checked
- No CI run was started, so the screenshot comparisons (`visual.spec.ts`) did not run. None of them shows a staff page.
- No real scanner or receipt printer. The print page was only seen as a picture.
- `claude/train-main` is not joined. It also edits files touched here, and the migration must stay last in the line.
- Photos of a fault and an exchange for another size are not offered in the desk form; a return and a new sale do it.
