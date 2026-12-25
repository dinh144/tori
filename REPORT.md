# N8: mails, share previews, search engines (`claude/mail-and-share`)

Made from `claude/train-1` (`3589f63`), which had not moved. No migration. No real mail was sent.

## Fixed, each with a test that failed first
| Fault | Commit |
| --- | --- |
| **A cancelled order was still "confirmed" by mail** when the worker ran late. The worker now looks at the order again, as it does for the other order mails. | `be14b16` |
| **Six account mails were one line of English**: guest order link, order claim, Google/Facebook sign-up, address already in use, password changed, deletion asked. They now carry Vietnamese and English, what to do if it was not you, and the 30 minutes where the link runs out. | `be14b16` |
| **The Vietnamese "sent" and "delivered" subjects spoke of the whole order**, though the mail is about one parcel. With two parcels that contradicts the order page. The English was right. | `b695342` |
| **Every shared bike link showed the same card** ("Tori" and the shop picture). Link previews run no scripts. Caddy now asks the API and writes name, description, address and photo of the product into the page. | `4698865a` |
| **An unknown bike or product answered 200.** Now 404, with the same page for people. `/sitemap.xml` answered 200 with the home page; now 404. | `4698865a` |
| Terms, shipping, returns and unknown pages had only "Tori" as tab title; the unknown page had no way on. | `8aa798f` |

## Search engines: your decision
The site is **kept out of search engines on purpose** (`85de07c`, header `noindex, nofollow`: a student demo with real
brand names). I left that. So I did not add a sitemap, canonical links, language links or structured data: they would
do nothing. As there is no structured data, sample reviews are counted nowhere. `/robots.txt` is a 404, which is right:
a robot must be able to read the page to see the `noindex`. Both languages share one address, so language links would
also need new addresses. If the site should be found one day, that is a job of its own.

## The mails
All mails are plain text, no HTML part. So dark mode, small screens and long names are up to the mail app, and cannot
break. No mail names an amount, a date or a product, except the withdrawn fit (goods and reason); they link to the page.

| Mail | Language | Closed unsent when |
| --- | --- | --- |
| confirmed | of the order | cancelled or closed (new) |
| at the pickup store | of the order | collected, cancelled, pickup not possible, 24 hours old |
| parcel sent, delivered (real and simulated) | of the order | the parcel has moved on, order closed, 24 hours old |
| fit withdrawn, order stopped | of the order | settled, cancelled, 24 hours old |
| verify, reset, guest order, claim, social sign-up | both | link used or older than 30 minutes |
| address in use, password changed, deletion asked | both | 30 minutes (first), 24 hours (others) |

**Twice:** each event has one job with a unique key, and a sent job is not taken again. One case remains and is
documented in README: Mailtrap accepts the mail, but its answer is lost; then it is sent again.

## Checked, no fault
- Real Caddy 2.11.9 with the built site, the API and the demo catalogue: 84 of 84 products have their own card, 82 with
  their photo. The other two have no photo and show the shop picture.
- API stopped, slow (over 2 seconds) or failing: a product page still opens as before.
- Names with HTML or template code in them come out as text.
- Titles of 35 addresses in both languages; seven pages with every API call answering 500: each says so, no script error.

## Open
- **WebP pictures.** All catalogue photos are WebP. Facebook is reported to take them, LinkedIn not, and for Zalo I found
  nothing. The shop's PNG is the second picture for apps that try the next one. Try one link in Zalo after the deploy.
- Unknown addresses outside `/bikes/` and `/gear/` still answer 200 (people see "not found"). Journal articles have the
  general card.
- The "30 minutes" count from the request, so a mail that waited in the queue promises more than is left.
- Nothing is mailed about a cancellation, refund, return, exchange or trade-in. The order page shows them.
- A deletion notice is also sent if the request was withdrawn seconds later. I left it: it warns the owner.
- The sender is still `tori@example.com`, as the sandbox needs no other.

## Runs
- Ruff, mypy, `alembic check`, build and unit tests: clean. Browser: `walk-fixes` and `journal`, 40 passed.
- Backend, last commit, Postgres 18.7: 2150 passed, 1 failed. The failure is the daily cap of the assistant
  (`test_spending_is_capped_unless_an_admin_chooses_otherwise`), which N1 left to you; it is not from this job.
- Browser, last commit, without the screenshot tests: 911 passed and 5 skipped, then `shop` and `content-policy` 74 passed, 1 skipped,
  1 failed. The failure (`shop.spec.ts:36`, desktop, a picture below the fold is not loaded yet) also fails 6 of 6 times
  on the build of `claude/train-1`. This machine has another Chromium than CI, which may be the cause; not proven.
- Not run: screenshot tests, and the 3D group (`bench`, `film`, `home`, `photo`). Not checked: a real preview in any
  chat app, a real mail app, and the production image build (the real Caddy ran with the built files instead).
