# N15: counter sales (issue 53), branch `claude/counter-sales` (work in progress)

Base: `origin/claude/train-1` (3589f63). No code is finished yet; this is the design.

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
