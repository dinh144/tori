# Tori

Tori is a bilingual bicycle shop built with FastAPI, PostgreSQL and React.

Use Git, Python 3.12 (uv downloads it), [uv](https://docs.astral.sh/uv/getting-started/installation/),
Node.js 24 or newer, pnpm 12 (`npm install -g pnpm@12.30.1`) and Docker Compose, with
Docker running. On Windows, type the commands in Git Bash. The same steps in Vietnamese
are in [CONTRIBUTING.md](CONTRIBUTING.md#cài-lần-đầu).

1. Get the code and, in its folder, copy the settings:

   ```sh
   git clone https://github.com/dinh144/tori.git
   cd tori
   cp .env.example .env
   ```

2. Open `.env` and choose the three `TORI_DEMO_…_PASSWORD` values: 12 or more letters and
   digits, no spaces or signs, because the shell reads this file. They become the
   passwords of the [demo accounts](#demo-data-and-accounts). Every key of an outside
   service can stay empty.

3. Start the database, create its tables, fill the shop and start the API. Keep this
   terminal open:

   ```sh
   docker compose up -d --wait
   set -a
   . ./.env
   set +a
   (cd backend && uv run --locked alembic upgrade head)
   (cd backend && uv run --locked python -m tori.demo)
   (cd backend && uv run --locked uvicorn tori.main:app --reload --reload-dir tori --no-access-log)
   ```

4. In another terminal, in the folder of the repository, start the storefront. Vite reads
   the Stripe key from the environment, so the settings are loaded here too:

   ```sh
   set -a
   . ./.env
   set +a
   cd frontend
   pnpm install --frozen-lockfile
   pnpm dev
   ```

5. Open <http://localhost:5173>, not `127.0.0.1`: sign-in accepts only the address in
   `APP_ORIGIN`. Staff pages are at `/admin` after signing in with a staff or admin account.
   If port 5173 is busy, Vite opens the next one and sign-in fails there: stop the program
   that uses 5173, then run `pnpm dev` again.

If port 5432 is taken by another PostgreSQL, stop that one first. After a change to `.env`,
load it again and restart both programs. `docker compose down` stops the database and keeps
its data; `docker compose down --volumes` deletes the data for a fresh start. Compose names the
database after the folder, so a second clone in another folder `tori` gets the data of the first
one: run that command in the first clone before you start the second.

What works without any key: the catalogue, sign-in with the demo accounts, orders paid in
cash on receipt (`TORI_CASH_ENABLED=1`, only for signed-in customers), the staff desk and
written answers in place of the assistant. Not without keys: card payments, emails (so no new
account can confirm its address), model answers, Google and Facebook sign-in. Uploading product
photos needs ImageMagick and a folder, see [Uploaded product photos](#uploaded-product-photos).

A script for showing the shop to an audience is in
[docs/kich-ban-demo.md](docs/kich-ban-demo.md) (Vietnamese).

Vite proxies `/api` to FastAPI. The health endpoint is `/api/health`.
Keep Uvicorn access logging off and omit OAuth callback query strings from
reverse-proxy access logs. They can contain authorization codes and state.

## Checks and tests

Run backend checks from `backend/` with `uv run --locked ruff check .`,
`uv run --locked ruff format --check .` and `uv run --locked mypy tori tests migrations`.
Run the frontend type check and production build from `frontend/` with `pnpm build`, and its
unit tests with `pnpm test`. The [browser tests](#browser-tests) have their own command.

Run the backend tests in a new terminal where `.env` is not loaded: with its
`TORI_REFRESH_RATES=1` some of them fail. `uv run --locked pytest` in `backend/` skips every
test that needs a database, more than half of them. To run them all, create a disposable
database next to the one of the shop, never the shop's own. In the folder of the repository:

```sh
docker compose exec postgres createdb -U tori tori_test
cd backend
export DATABASE_URL=postgresql+psycopg://tori:replace-for-local-development@127.0.0.1:5432/tori_test
export TORI_TEST_DATABASE_URL="$DATABASE_URL"
uv run --locked alembic upgrade head
uv run --locked pytest -n 4
```

The password is the one of `.env.example`. `-n 4` runs four tests at a time, each on its own
copy of the database; allow 10 to 15 minutes. Photo tests are skipped without ImageMagick. Google and Facebook sign-in
tests inject local fake providers.

The Android app has its own guide, [mobile/README.md](mobile/README.md).

## Sending mail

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

Order mails (confirmed, ready to collect, shipped, delivered, missed visit, not
delivered, back at the store, withdrawn fit, warranty answer) go through the same
outbox, in the language of the order. The worker checks the order again when it prepares each one
and closes it without sending if it is no longer true. All but the confirmation are
also closed after waiting more than 24 hours.
Account mails carry both languages. The mails that say the store answered a trade-in,
a repair visit or a chat use the language of the newest order when there is one.

## Demo data and accounts

To make a migrated database ready for orders, run
`uv run --locked python -m tori.demo` in `backend/` with `DATABASE_URL` exported.
It adds the source-backed catalogue and simulated stock, delivery to all 34
provinces with weight-based fees, and four weeks of pickup times and workshop
hours. Everything except the catalogue facts is demonstration data, not live
customer or store data. Running it again keeps existing rows and fills the
following weeks. It stops without changes when the database has orders;
`--allow-orders` adds the missing data anyway.

For a staff desk with something to pick in a local demo, run it with `--activity` and
then with `--desk-samples --local-only`: open returns, workshop visits and fit evidence
that nobody measured. Never use the last one on a public shop, because it would tell
customers that those parts fit; without `--local-only` it stops and changes nothing.
`--activity` takes one to three minutes and prints many lines "Order confirmation dropped by
the inbox cap"; they are expected. Run both before you place an order of your own: they
stop when somebody else than the demo people has made an order, booking, chat or
trade-in.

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

Customers ask the assistant from the bird on every shop page, from the question box on a
product page, or at `/assistant`. Set `ANTHROPIC_API_KEY` in the backend process to enable
Claude Haiku 5.5. Without a key, or when a limit is reached, the chat shows the closest
answer that the shop has written and the products that the question names; the catalogue
filter and staff chat keep working. The admin assistant switch
(`GET`/`PATCH /api/admin/assistant`) pauses new model requests.

An answer is made in four steps, so that the model only has to write:

1. **Look up** (`assistant_shop.py`, `knowledge.py`). Code finds the products that a
   question names or points at ("this one", "the second one"), the goods of the kind it asks
   for, what a budget buys, the sizes for a height and the difference of two prices. A search
   finds the written answers that fit.
2. **Write** (`assistant_ai.py`). The instructions hold one page with every product, price
   and stock level, read anew for each question. The provider caches it, so the first words
   come after about a second.
3. **Check**. Each sentence is compared with the records before the visitor sees it. Of the
   goods (`assistant_grounding.py`, `assistant_specs.py`): prices, totals and differences,
   stock per store, sizes, colours, how many of them and of the models there are, weights and
   other measures, frame, brakes, gears and fitted parts, which of two costs or weighs more,
   and which is the cheapest or lightest. Of the shop (`assistant_rules.py`): delivery,
   deadlines and fees, what is free, ways to pay, services, offers and gifts, warranties,
   address, hours and telephone, and promises that the assistant cannot keep. A sentence that
   names no product is about the goods of the question, and a bare "yes" says what the
   question has asked. When an answer begins wrong the model writes it anew, once; a wrong
   sentence later on is left out.
   Mobile and account numbers, email addresses and links to other sites never pass, even when
   staff have written them down.

   The check is a net and no proof. It knows wordings, so a rule that is told wrongly in new
   words ("you can cancel after it was sent") can pass, and a true but unclear sentence can
   go. Of 240 sentences that a second reader wrote without seeing the code, it let 41 of the
   120 false ones pass and held 8 of the 120 true ones. Taste and general advice are not
   checked.
4. **Learn** (`assistant_desk.py`). A question without a good answer waits at
   `/admin/knowledge`. Staff write it in their own words for an answer in use, or write a new
   answer, and the next customer who asks something close to it gets that answer.

`data/assistant/answers.json` holds the written answers and `questions.txt` the ways in which
people ask for them. `python -m tori.demo` loads both (`--answers-only` on a shop that has
orders) and never overwrites an answer that staff have edited. The search compares letters
(`pg_trgm`), which also finds what is misspelt or has no accents.

The assistant uses the public catalogue, current stock, recorded fit rules, and
a minimal view of the signed-in customer's own orders. It never receives account
or order contact fields or review text. Before sending a question the backend
removes phone numbers, email addresses (also spelled out), links, order codes,
street addresses, labelled or long identity, card and account numbers, and
announced names by pattern, and writes shop shorthand as clear values ("1tr5"
becomes 1.500.000 VND, "1m7" becomes 170 cm). Every other word reaches the
model, so a bare personal name can pass, and an unlabelled round number is read
as an amount; the panel asks people not to type private details.

Conversation text is not logged. The last six answered turns (filtered question, checked
answer, product slugs) are stored with the login or guest session, are filtered
again on every read, and are deleted with that session or by "New chat". A guest conversation
ends at sign-in and at sign-out: an answer that arrives later is dropped. Only a question
without a good answer is kept for staff, filtered in the same way, with the question before it
and the answer that was given. It is deleted after 90 days, with the account, or by "New
chat" before the visitor signs out or the guest session expires; the privacy page says so. Staff teach the assistant in their own words: an answer
that repeats a customer's sentence of more than three words is refused, and none is copied.
A changed or withdrawn answer also ends the stored turns of every chat, so that no open chat
repeats it.

The model can propose only an SKU that was read in this turn, after a message that asks to
add or buy; the proposal still needs the customer's cart confirmation; there are no payment or
order action tools. A cart proposal needs a request that names the cart, or a size, colour or
SKU.

The model makes at most four calls per turn within 20 seconds. PostgreSQL
reserves a conservative upper bound (US$0.036) for each turn, also for the calls after the
first one, and records the spend per shop day and month. An answer costs about US$0.001. The
caps are US$2 a day and US$20 a month until an admin changes them at `/admin/assistant`; an
empty field there means no cap, and the same page switches the assistant off. Each account or
guest session gets 30 admitted turns a day, including timed-out and interrupted turns. Each
network address (an IPv6 /64 counts as one) can send 12 questions a minute
(`TORI_CHAT_PER_MINUTE`) and gets 200 admitted turns a day (`TORI_CHAT_PER_DAY`); raise both
when a class shares one address. One address can also book at most a quarter of the daily cap,
so that it cannot use up the day for everyone else; only its first question is let in when a
quarter is less than one reservation. The daily count holds a keyed hash of the address, never
the address. Its key is random for each day, stays out of the backups, and is deleted with the
counts when the day ends. Complete calls settle from reported input, cache and output usage;
an interrupted call without final usage is charged the most that one call can cost (US$0.012),
and the rest of the reservation is given back. Set a provider spending limit too if the same key
is used outside Tori.

Each turn records its result, tools, stop reasons, time, cost and thumbs up or
down, and the kind of each held sentence, without the text or the person;
admins see the newest 50 turns and how many answers were corrected this month.
Turns older than 90 days are deleted within a minute. The first admitted turn of a day
deletes turn counts of past days, and expired guest sessions without a checkout, order or
booking. A hash of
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
held sentence and prints each one, so a person can judge if it was wrong.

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

Set the listener's `whsec_…` signing secret as `STRIPE_WEBHOOK_SECRET` for the API and restart it. For a remote sandbox endpoint, send it the same events and use its signing secret instead of the CLI secret. Run the payment worker alongside the API, with the same database and Stripe test key:

```sh
(cd backend && uv run --locked python -m tori.worker)
```

The worker creates and expires sessions, reconciles payment events and sends refunds. Tori uses its own hold deadline; the worker explicitly expires open Stripe sessions when they can no longer be used. VND is sent as whole dong. Without a secret key the API refuses orders that need a card payment, and without a publishable key the storefront disables that button; free orders still work. Stripe enforces the account's settlement-currency minimum, including after conversion (for example, the equivalent of USD 0.50 for a USD settlement account).

Stock is held for 30 minutes. At that deadline Tori releases it, even if Stripe has not given a final answer yet, and keeps the order closed to a second payment. A payment that arrives later keeps the order only if everything is still available; otherwise Tori refunds it in full. The exception is an order already flagged for review before its deadline: its stock stays held until the review ends.

Tori flags a payment for review when a Stripe record cannot be read or does not match the order, when Stripe collected a different amount, or when there is no final answer after 23 hours. It never opens a second session or sends a second refund because of a review. When Stripe refuses a refund, the worker sends a new one, at the earliest 10 minutes after the first send and 1 hour after the second. After the third refusal it stops and flags the refund. A refund that Stripe first reports as succeeded and later as failed or canceled is flagged at once and not sent again; Tori learns this only from the `refund.updated` or `refund.failed` event. In both cases the money is back in the Stripe balance and staff have to repay the customer another way: [close the refund first, then pay](#close-a-refund-that-staff-repay). Flagged orders come first in the staff order list with the reason. The worker keeps checking and clears the flag once the Stripe record is correct, for example after its metadata is corrected. A payment of a different amount stays flagged until Stripe reports the matching payment or you close the order as described below.

### Close a refund that staff repay

An administrator does this on the page "Held refunds" (`/admin/refunds`), before any rollback. Do not close a refund with SQL: that leaves no entry in the order history or the change log. Tori never sends a closed refund, and only one person can close it, so at no moment can two sides both pay.

1. Find the refund on the page. If it has no form "How you will pay, and why", do not repay it: the shop may still send it itself. "Send again with Stripe" lets the shop try once more instead.
2. Write how you will pay and why, then choose "Close it and pay by hand" and confirm. The page asks Stripe first, closes the refund and writes the change log.
3. Only after the page says "Closed", pay the customer the amount that it shows, once and right away. After any other answer, do not pay; follow what the page says.

From step 2 on, the refund leaves the page, the customer's page shows the refund as done, and revenue counts it. Tori does not remind you of the payment, so do not leave step 3 for later.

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

## Deploy

[DEPLOY.md](DEPLOY.md) (Vietnamese) has every step from an empty Ubuntu server to
a running site, with keys, backups and restores.

`./deploy.sh <commit>` builds the committed files, backs up, migrates, and then
switches the API and storefront. If activation fails, it restarts the old images.
Deploying the active commit again only applies a changed `.env.prod`. The server
keeps the active and the previous release; `./rollback.sh` returns to the previous
one and does not downgrade the database. To go forward again use
`./deploy.sh`, which makes the backup and runs the migrations. Keep migrations compatible with the
running and prior releases. Schedule maintenance for incompatible changes
(including the populated database upgrade to `0018` below). Handle PostgreSQL
image upgrades separately.

`./backup.sh` writes the database and the uploaded photos into one file under
`.tori-deploy/backups/`. It keeps the seven newest and the last one of each of the
seven newest days. `./restore.sh <backup> <new-database>`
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

A card order above 99,999,999 VND, the most the shop takes in one card charge, is
paid with a deposit: 10% of the total after every reduction, rounded up to 1,000 VND,
by card now, and the rest at the store. It needs pickup at a store
that has all the items and no workshop service in the cart. The store holds the
goods for 7 days from the payment of the deposit, so the pickup time must end
within 7 days. An English order whose goods are above the limit is in VND too, not in
USD, so the same rule holds. Unpaid cash orders and open deposit orders count together: at most
3 per account and per phone number, and 2 units of one variant. Staff record the exact rest in the “Cash” section, with a payment
reference if there is one, before handing over the items. If the customer cancels
before pickup, staff refuse the order or nobody collects it in time, the order
closes and the whole deposit goes back to the card. A return after pickup is
refunded from the card payment first and the remainder in cash.

The pickup queue uses Vietnam time. It puts booked handovers due today or
earlier first, then shows undated preparation and transfers; bookings for later
days are not listed until their day. Open the order to
use its existing fulfillment actions. An unpaid cash order shows the amount
and deadline, and is not offered as collected until the cash is recorded.
Record the cash in the “Cash” section of the order page: at pickup, at the door
together with the delivery, or as a missed visit, a refusal or a returned parcel. A simulated ride of a cash
order ends there too, not with “Mark delivered”.
Only an administrator can record there that a cash refund was paid back.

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

The command installs Playwright's Chromium, builds the app, and starts one
disposable PostgreSQL container, API and preview for each of the four
workers. It migrates and seeds each API, then runs the desktop and
touch-phone projects. The containers are removed at the end. To use an
existing disposable test server instead, set `TORI_E2E_DATABASE_URL` before
the run; the run drops and recreates the databases `<name>_0` to `<name>_3`
there. Traces for failed tests are in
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

`compose.prod.yaml` sets this folder already and keeps it on the volume
`product_photos`; the API image includes ImageMagick, and the web server allows photo
uploads of this size. Point every API replica at the same storage. `backup.sh` and
`restore.sh` handle the volume together with PostgreSQL. Do not delete retired files:
past orders may still reference them. A failed database commit can leave an
unreferenced file; verify against the database before cleaning up any file.

### Photos in return and warranty requests

A customer can add up to three photos of one faulty item to a return request or a
warranty request.
They pass through the same decoder and limits as product photos, but the result
is kept in PostgreSQL (`return_photos`), never in the public photo folder. Only
the customer who owns the order and staff who handle the item can open them. One
person can upload 20 photos in 24 hours; the API removes photos that no request
used after 24 hours. Photos in a request are kept with it until the account is
deleted. `rollback.sh` refuses a release from before warranty photos while the
database holds one: that release would delete it after 24 hours.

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
