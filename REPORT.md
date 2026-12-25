DONE. One thing is needed before a merge: redraw the two privacy pictures on CI (see Open).
# N16: bank transfer with a VietQR code, branch `claude/vietqr`

Based on `claude/train-1` 3589f63e; `main` 45e32550 is joined (one conflict, `policies.tsx`, both sides kept). One new migration, `f_bank_transfer`, after `f_review_samples`. The way is **off** until its settings are present, and nothing real was called.

## Design
- **Order.** A guest or a customer chooses "bank transfer" at Review. The price is in VND in both languages. Stock is held for 30 minutes, as with a card. No account sign-in is needed.
- **Code.** `tori/vietqr.py` writes the EMVCo text (NAPAS account transfer, exact amount, text, CRC-16). `qrcode.react` 4.2.0 (no dependencies of its own) draws it. The text is `TORI` plus the first 12 characters of the order ID.
- **Webhook.** `POST /api/webhooks/sepay` checks the HMAC-SHA256 of `{timestamp}.{raw body}` and refuses a stamp more than 5 minutes off. It then records the money and settles the order in one transaction.
- **Client.** With the optional `SEPAY_API_TOKEN` the API reads the last day's transfers from the test host every 30 seconds, for webhooks that got lost.
- **Money that does not fit never pays an order.** It becomes a held refund that an administrator pays by hand. Money that names no order is listed on the same page.

| Case | What happens |
| --- | --- |
| Exact amount and text in time | Order confirmed, counted as revenue |
| Less or more | Held refund for all of it; the order still waits for the right amount until its deadline |
| Wrong text, two orders named, a card order named, another account | Listed for administrators; no order changes |
| After the deadline | Order stays closed, held refund |
| Second transfer | Order stays paid, held refund for the second |
| Same report again, also at the same moment | Counted once |
| Reported by webhook and by API (different IDs there) | Counted once, told apart by the bank's reference; an API row without a reference is skipped |
| Cancellation or return of a paid order | Held refund by hand; "Send again with Stripe" is not offered |

- **Privacy.** The transfer's text is kept only while no order is known, and removed when staff close it. The export lists amount, reference, time and outcome. Deletion waits for open refunds; amount and reference stay afterwards, as cash references do. The log holds SePay's transaction ID and the outcome, never a secret, text or account.

## Documentation used
`developer.sepay.vn` is blocked in this session, so I read the official pages through the Context7 copy on 2026-12-25. **That copy shows no page dates, so I cannot give them.**
- Signature: https://developer.sepay.vn/en/sepay-webhooks/xac-thuc
- Payload, answer `{"success": true}` within 30 s: https://developer.sepay.vn/en/sepay-webhooks/tich-hop-webhook
- 8 attempts in 33 minutes: https://developer.sepay.vn/en/sepay-webhooks/xu-ly-loi
- API v2 list and test host: https://developer.sepay.vn/en/sepay-api/v2/giao-dich/danh-sach , https://developer.sepay.vn/en/sepay-api/v2/sandbox
- Test mode: https://developer.sepay.vn/en/tien-ich-khac/test-mode/tao-webhook , https://developer.sepay.vn/en/tien-ich-khac/test-mode/mo-phong-giao-dich

I did not find the NAPAS specification itself. The field layout follows two public packages (`napas-qr`, `vietqr-ts`), and the checksum matches the sample printed by `napas-qr`.

## Switch it on in test mode (owner)
1. In SePay open **Test mode** and create a simulated bank account. Use only that account, never a real one.
2. Under **Test mode > Webhook integrations > Add webhook**: URL `https://<SITE>/api/webhooks/sepay`, incoming money, JSON, retry on error **on**. Leave the payment-code filter **off**, or transfers with a wrong text never reach the shop.
3. In the Security step choose **HMAC-SHA256** and create a secret of 16 characters or more. Copy it now; SePay shows it only once.
4. In `.env.prod` fill in `TORI_BANK_BIN` (the bank's six digits), `TORI_BANK_NAME`, `TORI_BANK_ACCOUNT`, `TORI_BANK_HOLDER`, `SEPAY_WEBHOOK_SECRET`. Optional: `SEPAY_API_TOKEN`, a token made in Test mode.
5. Run `./deploy.sh` as DEPLOY.md says after a settings change.
6. Place an order by bank transfer. In SePay open **Test mode > Transactions > Simulate**: type In, the exact amount, and the text from the order page. The page confirms the order within seconds.
7. Simulate a wrong amount and a wrong text too, and close both at `/admin/refunds`.
8. To switch it off, empty `SEPAY_WEBHOOK_SECRET` and deploy. Let open bank orders pass their 30 minutes first: reports are refused while it is off.

**Do not scan the code with a real banking app.** The simulated number could belong to somebody at the real bank. Every page with the code says not to send real money.

## Run
Final code: `claude/vietqr` 79712041, with `main` 45e32550 joined.

| Check | Result |
| --- | --- |
| Whole backend suite (Postgres 18.7) | 2251 passed |
| Browser: bank-transfer, cash, checkout, held-refunds, policies, order-states, guest-done, staff-audit, staff-desk, content-policy; desktop and phone | 264 passed |
| Frontend unit tests and build | 39 passed, build fine |
| ruff, format, mypy | clean |
| Alembic: one head, check, one step down and up, down to base and up | fine |
| Nine faults put in on purpose (no signature check, no time window, no amount check, and so on) | each one fails a test |

Before `main` was joined, `test_spending_is_capped_unless_an_admin_chooses_otherwise` failed in the full run, with and without my work (the known one of N1). It passes now.

The new backend tests were written before the code, but I first ran them after it, so I did not see them fail beforehand; the nine faults stand in for that. Three older exact-answer tests got the new fields `bank_transfer` and `can_retry` (79712041).

Commits: 516a330a code text, f09a03d8 webhook and settling, 0500585b pages, 27256a79 settings and guides, ed6820f5 join of `main`, 79712041 older tests.

## Open
- **Privacy pictures.** `privacy-desktop-linux.png` and `privacy-phone-linux.png` must be redrawn on CI (CI workflow, `update_snapshots`), because the privacy page has one new line. The visual check stays red until then. Pictures cannot be drawn here: unchanged pages differ on this machine as well.
- **A webhook that arrives after the deadline** is late even if the customer transferred in time. Issue 51 sends late money to staff, so the order is not revived.
- **Unknown money** can be marked "sent back" or "not for an order". Staff cannot attach it to an order.
- **The chat assistant** does not know about bank transfer; its documents were left alone.

## Not checked
- Nothing ran against SePay, and no banking app scanned the code.
- The code text was not compared with a second program. I tried to run `vietqr-ts` for that, and the session's permission check blocked it.
- SePay's test payload does not mark itself as a test. The shop cannot tell a live webhook from a test one, so only the owner's settings keep it in test mode.
- The full browser suite was not run, only the parts named above.
