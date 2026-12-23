# Tori

Tori is a bilingual bicycle shop built with FastAPI, PostgreSQL and React.

Use Python 3.12, uv, Node.js 24, pnpm 12 and Docker Compose.

```sh
cp .env.example .env
docker compose up -d --wait
set -a
. ./.env
set +a
(cd backend && uv run --locked alembic upgrade head)
(cd backend && uv run --locked uvicorn tori.main:app --reload --no-access-log)
```

In another terminal, run `cd frontend && pnpm install --frozen-lockfile && pnpm dev`.
Vite proxies `/api` to FastAPI. The health endpoint is `/api/health`.
Keep Uvicorn access logging off and omit OAuth callback query strings from
reverse-proxy access logs. They can contain authorization codes and state.

Run backend checks from `backend/` with `uv run --locked ruff check .`,
`uv run --locked ruff format --check .`, `uv run --locked mypy tori tests migrations`
and `uv run --locked pytest`. Run the frontend type check and production
build from `frontend/` with `pnpm build`.

Run the database-backed tests only against a disposable migrated database by
setting `TORI_TEST_DATABASE_URL` and running `uv run --locked pytest` in
`backend/`. Google and Facebook sign-in tests inject local fake providers.

To send outbox email to a Mailtrap sandbox, export `MAILTRAP_API_TOKEN`,
`MAILTRAP_SANDBOX_ID`, `DATABASE_URL`, and the public `APP_ORIGIN`, then run
`uv run --locked python -m tori.account_mail` in `backend/`. The worker stops on
SIGINT or SIGTERM. Permanent rejections and exhausted retries appear as `failed`
in `outbox_jobs`. A 429 does not count as an attempt: the worker waits for
`Retry-After`, or backs off up to five minutes, until the link in the mail expires
or, for order mail, for 24 hours. A 401 or 403 means the token or sandbox ID is
wrong: the mail stays pending and the worker exits with status 1. Database errors
are logged and waited out. Delivery is at-least-once: an accepted send with a lost
response or interrupted acknowledgment can be retried.

Order mails (ready to collect, shipped, delivered, withdrawn fit) go through the
same outbox, in the language of the order. The worker checks the order again when
it prepares each one and closes it without sending if it is no longer true or has
waited more than 24 hours.

To make a migrated database ready for orders, run
`uv run --locked python -m tori.demo` in `backend/` with `DATABASE_URL` exported.
It adds the source-backed catalogue and simulated stock, delivery to all 34
provinces with weight-based fees, and four weeks of pickup times and workshop
hours. Everything except the catalogue facts is demonstration data, not live
customer or store data. Running it again keeps existing rows and fills the
following weeks. It stops without changes when the database has orders;
`--allow-orders` adds the missing data anyway.

The same command creates the demo accounts whose passwords (12 to 256
characters) are in its environment. An existing account keeps its password.

| Variable | Accounts |
| --- | --- |
| `TORI_DEMO_ADMIN_PASSWORD` | `demo-admin@example.test` |
| `TORI_DEMO_STAFF_PASSWORD` | `demo-staff-hcmc@example.test`, `demo-staff-hanoi@example.test` |
| `TORI_DEMO_CUSTOMER_PASSWORD` | `demo-customer@example.test` |

Checkout offers a delivery area when its code is a province code from
`backend/data/provinces.json` and the area is active. Delivery needs a known
weight: products without one can only be collected.

Sign-in allows 12 attempts a minute for one account from one address, and 120 for
all accounts from that address, so a class can share a connection.

The shop provides Vietnamese/VND and English/USD settings. Enable
`TORI_REFRESH_RATES=1` on one backend process after migrating the database.
It refreshes USD rates at startup and daily at 01:00 UTC. The storefront and
checkout read the same PostgreSQL rates and keep using the last stored rate
during an outage. The storefront shows the rate date and displays USD as
unavailable before the first successful refresh. The theme and language
settings persist in the browser.

## Shopping assistant

Set `ANTHROPIC_API_KEY` in the backend process to enable Claude Haiku 5.5.
Without a key, the same panel offers the existing catalogue filter and staff
chat. The admin assistant switch (`GET`/`PATCH /api/admin/assistant`) pauses
new model requests without disabling the filter or staff inbox. Product pages
offer up to three questions whose answers are recorded for that product, and a
question box.

The assistant uses the public catalogue, current stock, recorded fit rules, and
a minimal view of the signed-in customer's own orders. It never receives account
or order contact fields or review text. Before sending a question the backend
removes phone numbers, email addresses (also spelled out), links, order codes,
street addresses, labelled or long identity, card and account numbers, and
announced names by pattern, and writes shop shorthand as clear values ("1tr5"
becomes 1.500.000 VND, "1m7" becomes 170 cm). Every other word reaches the
model, so a bare personal name can pass, and an unlabelled round number is read
as an amount; the panel asks people not to type private details. Conversation
text is not logged. The last six answered turns (filtered question, checked
answer, product slugs) are stored with the login or guest session, are filtered
again on every read, and are deleted with that session. A guest conversation
ends at sign-in and at sign-out: an answer that arrives later is dropped.
Follow-up requests re-read the recent products; neither the browser nor an old
turn can supply price evidence. The model can propose only an SKU that was read
in this turn, after a message that asks to add or buy; the proposal still needs
the customer's cart confirmation; there are no payment or order action tools.

The model makes at most four calls per turn within 20 seconds. PostgreSQL
reserves a conservative upper bound (US$0.024) for each turn and records the
spend per shop day and month. There is no spending cap by default; an admin can
set or remove a daily and a monthly cap, and switch the assistant off, at
`/admin/assistant`. Each account or guest session gets 30 admitted turns a day,
including timed-out and interrupted turns, and each network address can send 12
questions a minute (`TORI_CHAT_PER_MINUTE`; raise it when a class shares one address). Complete calls settle from reported input, cache and output
usage; interrupted calls without final usage are charged their reservation.
Set a provider spending limit too if the same key is used outside Tori.

The cards are authoritative, and the model is told to leave numbers to them. A
streamed sentence that still states a price, a stock level or a size must match
the record, read in this turn, of the product it is said about; counts are checked
per store. Spelled-out prices, advice on a size without a size-chart result,
offers and percentages off, warranty periods (the assistant does not read the
recorded terms), and a price or stock level next to a product that was not read
never pass. Such a sentence is
replaced by a note that fits the kind of claim, once per kind in an answer. The
check is strict, so a true but unclear sentence can be replaced too. The visitor's
own budget passes as a limit ("no bike under 10 million") or as an opening ("with
16 million, you can ..."), never as a price or a discount. Other facts, such as
weight or material, are not checked. A cart proposal needs a request that names
the cart, or a size, colour or SKU.

Each turn records its result, tools, stop reasons, time, cost and thumbs up or
down, and the kind of each replaced sentence, without the text or the person;
admins see the newest 50 turns and how many answers were corrected this month.
The first admitted turn of a day deletes turns older than 90 days, turn counts of
past days, and expired guest sessions without a checkout, order or booking. A hash of
the turn and its session lets only that session rate it. For staff
help the panel shows the reason, the products, the customer's own last two
questions and the last answer. Nothing is attached until the customer ticks the
box, and they can still edit the message before sending it.

`backend/tests/assistant_eval.py` asks 120 questions through the real chat
route, each on a fresh database copy. From `backend/`, `PYTHONPATH=. uv run
--locked python tests/assistant_eval.py --fake` checks the questions and their
checks, that unbacked sentences are not shown, and that correct ones are kept,
without a key (it needs Docker, or `DATABASE_URL` for a server where it
may create databases). `--live` uses `ANTHROPIC_API_KEY` from the process,
costs real money, and stops before US$1. Its report counts the answers with a
replaced sentence and prints each one, so a person can judge if it was wrong.

## Social sign-in

Enable Google sign-in with `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`, or
Facebook with `FACEBOOK_APP_ID` and `FACEBOOK_APP_SECRET`. Register the exact
callback at `<APP_ORIGIN>/api/auth/<provider>/callback`. Facebook and Google
accounts without provider-proved email need a confirmation email before sign-up.

## Stripe test payments

Tori only accepts Stripe test-mode credentials. In a [Stripe sandbox](https://docs.stripe.com/keys), get the secret test key (`sk_test_…`) and test publishable key (`pk_test_…`). Set `STRIPE_SECRET_KEY` for the API and worker, and `VITE_STRIPE_PUBLISHABLE_KEY` for Vite before starting it or building the frontend. Do not put the secret or webhook signing key in a `VITE_` variable or commit them. Leave `STRIPE_LOG` unset: Stripe debug output can include response data, so the API and the worker refuse to use Stripe while it is set. Set `APP_ORIGIN` to the exact storefront origin so authentication can return customers to their order.

For local webhooks, authenticate the [Stripe CLI](https://docs.stripe.com/stripe-cli) to the same sandbox and keep this running:

```sh
stripe listen --forward-to http://127.0.0.1:8000/api/webhooks/stripe \
  --events checkout.session.completed,checkout.session.expired,payment_intent.succeeded,payment_intent.payment_failed,refund.created,refund.updated,refund.failed,charge.refunded,charge.dispute.created,charge.dispute.updated,charge.dispute.closed
```

Set the listener's `whsec_…` signing secret as `STRIPE_WEBHOOK_SECRET` for the API and restart it. For a remote sandbox endpoint, use that endpoint's signing secret instead of the CLI secret. Run the payment worker alongside the API, with the same database and Stripe test key:

```sh
(cd backend && uv run --locked python -m tori.worker)
```

The worker creates and expires sessions, reconciles payment events and sends refunds. Tori uses its own hold deadline; the worker explicitly expires open Stripe sessions when they can no longer be used. VND is sent as whole dong. Without a secret key the API refuses orders that need a card payment, and without a publishable key the storefront disables that button; free orders still work. Stripe enforces the account's settlement-currency minimum, including after conversion (for example, the equivalent of USD 0.50 for a USD settlement account).

Stock is held for 30 minutes. At that deadline Tori releases it, even if Stripe has not given a final answer yet, and keeps the order closed to a second payment. A payment that arrives later keeps the order only if everything is still available; otherwise Tori refunds it in full. The exception is an order already flagged for review before its deadline: its stock stays held until the review ends.

Tori flags a payment for review when a Stripe record cannot be read or does not match the order, when Stripe collected a different amount, or when there is no final answer after 23 hours. It never opens a second session or sends a second refund because of a review. Flagged orders come first in the staff order list with the reason. The worker keeps checking and clears the flag once the Stripe record is correct, for example after its metadata is corrected. A payment of a different amount stays flagged until Stripe reports the matching payment or you close the order as described below.

### Recover a record that stays missing or wrong

Work in the same Stripe sandbox as the configured key. Tori has no staff button for this, because a wrong decision can lose a payment.

1. **Order.** Wait 24 hours after the order was placed. Search the Stripe Dashboard for `metadata:order_id=<order-id>`. If a payment exists for a different amount, refund it in full there. Continue only when no session is open and no money is left to return. Then close the order, which releases any held stock and frees the cart:

   ```sh
   (cd backend && uv run --locked python -c '
   import sys
   from uuid import UUID
   from sqlalchemy.orm import Session
   from tori.db import database_engine
   from tori.orders import close_without_capture
   with Session(database_engine()) as db, db.begin():
       close_without_capture(db, UUID(sys.argv[1]))
   ' <order-id>)
   ```

2. **Refund.** Confirm with Stripe support that the original refund does not exist and will not be processed. Read the latest attempt for the refund and clear its missing Stripe reference:

   ```sql
   UPDATE refund_attempts SET provider_refund_id = NULL WHERE key = 'tori-refund:<refund-id>:<generation>';
   ```

   Create the refund at Stripe for exactly the same amount with the metadata `tori_refund_key` set to that key. The worker finds it and settles the refund without sending another one.

Try these [test cards](https://docs.stripe.com/testing) in Stripe's payment form with a future expiry and any three-digit CVC: `4242 4242 4242 4242` succeeds, `4000 0000 0000 0002` declines, and `4000 0025 0000 3155` prompts for authentication. Use Stripe's test authentication dialog; never enter a real card.

## VNPay test payments

Tori only talks to the VNPay sandbox. Register at <https://pay.vnpaytest.vn/dev-registration>; VNPay sends the merchant code (`vnp_TmnCode`) and the signing key (`vnp_HashSecret`) by email. Set them as `VNPAY_TMN_CODE` and `VNPAY_HASH_SECRET` for the API and the payment worker. If either is missing, VNPay is off and the storefront does not show it. Leave `VNPAY_BASE_URL` empty: with any value other than `https://sandbox.vnpayment.vn` the API does not start and the worker leaves VNPay off. `VNPAY_PAUSED=1` only stops new VNPay orders: open orders can still be paid, and the IPN, the worker and refunds go on.

Give VNPay this IPN address: `<public HTTPS origin>/api/webhooks/vnpay`. VNPay cannot call `localhost`; without the IPN the worker still finds a payment, about one minute after the customer opened VNPay. The return address is `<APP_ORIGIN>/orders/<order-id>/result`. Tori sends it with each payment, and that page only shows what the database says. Start a local API with `--no-access-log`, so that signed addresses do not reach the log. Production already does this.

- Orders are in VND, also on the English page. The payment link expires together with the 30-minute hold.
- One VNPay order can be 5,000 to 499,999,999 VND. The minimum is VNPay's; it publishes [no maximum of its own](https://sandbox.vnpayment.vn/apis/docs/faqs/), only the customer's limit at the bank, so Tori uses the [cap of an interbank transfer](https://napas.com.vn/dich-vu-chuyen-tien-nhanh). A card order stops at 99,999,999. Cash at the counter has no maximum.
- The reference is the order ID without dashes. A new attempt after a failure is a new order with a new reference. If the first attempt turns out to be paid later, all of that money is refunded.
- Only a signed IPN or a signed `querydr` answer confirms money. The worker asks once a minute during the first hour and then once an hour. It keeps asking about an unpaid order for one day after it closed.
- VNPay has no way to end a link early. An order without payment closes 15 minutes after the link expired, or one hour after it when VNPay's "not found" (code 91) has no valid signature. Money that arrives after that is refunded in full.
- Refunds use the normal refund flow. VNPay does not promise that a repeated refund request is harmless, and it offers no list of refunds. So Tori never repeats a refund whose outcome is unknown, and it cannot see refunds made in VNPay's own portal. Refund VNPay orders only in Tori, otherwise the same item can be refunded twice.

The rules come from VNPay's [payment](https://sandbox.vnpayment.vn/apis/docs/thanh-toan-pay/pay.html) and [query and refund](https://sandbox.vnpayment.vn/apis/docs/truy-van-hoan-tien/querydr&refund.html) pages, read on 22 December 2026. For a [test payment](https://sandbox.vnpayment.vn/apis/vnpay-demo/), choose the bank NCB, card `9704198526191432198`, name `NGUYEN VAN A`, issue date `07/15`, OTP `123456`.

### Decide VNPay money that needs review

The staff order list shows the reason. An administrator decides on the order page, under "Money at VNPay to deal with"; nobody edits the database. Each decision needs a reason and is written to the change log with it. Tori refuses a decision when the money or the refund changed after the page was loaded, and while the worker is talking to VNPay about a refund of the same order. Reload the page and look again.

- **Another amount, or a second transaction.** Refund that transaction in VNPay's sandbox merchant portal, because Tori has no refund for it. Then choose "Mark as dealt with". If the order is still open, the worker closes it and frees the cart, at most about an hour later.
- **Suspicious payment (code 07).** VNPay waits for the shop: accept or reject the transaction in the merchant portal ([specification 2.1.0](https://sandbox.vnpayment.vn/apis/files/VNPAY%20Payment%20Gateway_Techspec%202.1.0-VN.pdf), page 32). Until then the stock stays held. The worker asks VNPay again and settles or closes the order by itself. If VNPay never gives a final answer, treat it like the case above.
- **The record does not match the order.** VNPay's answer had a wrong signature, code or reference. Compare the order with the portal, then choose "Mark as compared".
- **No final result yet.** VNPay did not answer for a day. If the portal has no payment for the order, choose "Close the unpaid order". Money that still arrives is refunded in full.
- **A refund that was refused or has no known result.** Search the portal for the order ID without dashes. If the refund is completed there, choose "Record as refunded" with its transaction number. Only if VNPay confirms that it does not exist and will not be processed, choose "Send the refund again".
- **An item was already refunded in the portal by mistake.** Stop the payment worker first, so that it cannot send the same refund again. Cancel or return the item in Tori, which creates the refund. Check that its amount is the one from the portal, choose "Record as refunded", and start the worker.

## Deploy

[DEPLOY.md](DEPLOY.md) (Vietnamese) has every step from an empty Ubuntu server to
a running site, with keys, backups and restores.

`./deploy.sh <commit>` builds the committed files, backs up, migrates, and then
switches the API and storefront. If activation fails, it restarts the old images.
Deploying the active commit again only applies a changed `.env.prod`. The server
keeps the active and the previous release; `./rollback.sh` returns to the previous
one and does not downgrade the database. Keep migrations compatible with the
running and prior releases. Schedule maintenance for incompatible changes
(including the populated database upgrade to `0018` below). Handle PostgreSQL
image upgrades separately.

`./backup.sh` writes the database and the uploaded photos into one file under
`.tori-deploy/backups/` and keeps seven. `./restore.sh <backup> <new-database>`
rehearses a restore beside the live database. `./restore.sh <backup> --live`
replaces the live data and keeps the old database under a new name.

The API runs the exchange-rate task by default. The mail and payment workers
always run; without a key they stay idle. A worker that stops five times stays
idle and shows as unhealthy until the next deployment; the site is not affected.
An empty provider key leaves that feature off.

Actions are pinned by commit and images by digest. When you change a version,
change its pin in the same commit; `postgres` is pinned in `compose.yaml`,
`compose.prod.yaml`, `ci.yml` and `frontend/e2e/start-api.sh`.

## Withdrawn workshop fits

Pause checkout and workshop fulfilment when upgrading a populated database to
revision `0018`. Run the migration online so it can release affected pending
reservations and place a handover stop on paid bookings. Replaying an admin
withdrawal reconciles missing stops without changing the original timestamp.

To cancel affected work for shop fault, store staff can post the current
booking revision, a reason, and `confirmed_not_fitted: true` to
`/api/admin/bookings/{booking_id}/record-fit-remedy`. This works on booked or
checked-in work even after the scheduled start, reserves the service refund,
and leaves affected goods stopped until the customer accepts loose goods or
the shop removes the affected units from the order and records the removal.
If an installation has already started on checked-in work, submit the actual
`fitted_unit_ids` instead of `confirmed_not_fitted`. The halt records the fitted
units and reserves the service refund without marking the work completed or
clearing the handover stop. For mounted goods, staff must inspect them and
explicitly record `confirmed_safe_clearance: true` with the result before
handover. Loose consent does not change a completed service or a recorded no-show.

Cancelling the purchase still reserves the goods refund and quarantines the
linked host and attachment if fitting was recorded. This applies even when the
fit evidence remains valid. Loose units from the same lot still return to stock.
Handover clearance or recording removal does not certify disassembly or release
quarantined stock. There is no per-unit release action for this quarantine.
Actually fitted accessories with frozen fitted-return terms remain ineligible
for voluntary returns after clearance and collection. Faulty, wrong and wrongly
fitted goods remain eligible for claims and refunds.

## Local account mail

Account signup, password reset, guest order recovery and order claiming queue
email in the database outbox. The account integration tests drain it via
`deliver_mail(engine, FakeMailtrap())` and read the fake adapter's in-memory
messages. This adapter does not contact Mailtrap or expose an inbox endpoint.
Configure `APP_ORIGIN` to the exact first-party storefront origin used for both
email links and mutation checks. Link tokens live in the URL fragment and must
be submitted explicitly before they can be used.

## Staff pickup and stock

The pickup queue uses Vietnam time. It puts booked handovers due today or
earlier first, then shows undated preparation and transfers; bookings for later
days are not listed until their day. Open the order to
use its existing fulfillment actions. An unpaid cash order shows the amount
and deadline, and is not offered as collected until the cash is recorded.

Set `TORI_LOW_STOCK_THRESHOLD` on the API to classify a positive sellable
balance at or below that number as low. The default `0` disables the low
classification. Balances subtract held units across a store's lots; a SKU
without any lot at that store is unrecorded, not zero.

## Browser tests

With Docker, Python 3.12 and uv available, run this from `frontend/` after
installing its locked dependencies.

```sh
pnpm test:e2e
```

The command installs Playwright's Chromium, builds the app, and starts a
disposable PostgreSQL container. It migrates and seeds the real API, then
runs the desktop and touch-phone projects. The container is removed at the
end. To use an existing disposable test database, set
`TORI_E2E_DATABASE_URL` before the run. Traces for failed tests are in
`frontend/test-results/` and can be opened with
`pnpm exec playwright show-trace <path-to-trace.zip>`.

### Uploaded product photos

The API needs ImageMagick (`magick`, or the ImageMagick 6 `convert` command) and
an existing writable directory outside the source tree. For local development,
create the directory yourself and set `TORI_PRODUCT_PHOTO_DIR` to its absolute
path before starting the API. PNG and JPEG uploads are limited to 8 MiB and
4096 × 4096 input pixels; the API re-encodes them as metadata-free JPEGs with
WebP copies 1200, 720 and 320 pixels wide. Browsers keep the copies for five
minutes, so a retired photo stops showing soon; a new upload gets a new address. The first
visitor of a photo uploaded before the copies existed makes them; no command is
needed.

In `compose.prod.yaml`, add `TORI_PRODUCT_PHOTO_DIR: /var/lib/tori/product-photos`
to the API service's environment and mount a persistent volume there (for example,
`tori_product_photos:/var/lib/tori/product-photos`, with `tori_product_photos:`
under top-level `volumes`). Make the mount writable by the API service UID and
include ImageMagick in the API image. Point every API replica at the same storage
and configure the reverse proxy to allow 8 MiB request bodies on photo uploads.
Back up and restore the volume with PostgreSQL. Do not delete retired files:
past orders may still reference them. A failed database commit can leave an
unreferenced file; verify against the database before cleaning up any file.

### Photos in return requests

A customer can add up to three photos of one faulty item to a return request.
They pass through the same decoder and limits as product photos, but the result
is kept in PostgreSQL (`return_photos`), never in the public photo folder. Only
the customer who owns the order and staff who handle the item can open them. One
person can upload 20 photos in 24 hours; the API removes photos that no request
used after 24 hours. Photos in a request are kept with it.

### Exchanges for another size or colour

An exchange is a return request that names another variant of the same product.
It is allowed while the customer can still return the item for a change of mind,
and only when the new variant costs today exactly what the customer paid before
discounts. Approval holds one item at the store that handles the old one, until
the end of the seventh day after approval; the API then frees it and the request
goes on as a normal return, also when the old item arrives later. Staff record
the hand-over after the old item passes inspection. No payment, refund or change
of points takes place, and the new item keeps the original price and return
deadline. `rollback.sh` refuses a release from before exchanges while the database
holds one (see `DEPLOY.md`).
