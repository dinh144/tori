DONE
# N26: the whole site in English and Vietnamese (branch claude/words)

Made from main bddfe36d. Main moved during the job, so release-1227 (65270aaa) is merged in (314b8f31). No migration was added.

## What was walked
- Local stack: Postgres 18.7, `tori.demo` and `tori.demo --activity` (400 orders), a dollar rate, plus states the demo lacks: dollar, deposit, discount and unpaid card orders, a return, a cancelled parcel, a held payment, votes, points, codes.
- 129 addresses, each in both languages at 390 and 1440 px: guest, customers, administrator, store staff. A script collected all visible text, labels, placeholders and options and compared the two languages. Screenshots were taken of every page; I looked only at the four before/after pairs.
- `/stores` was not changed.
- This walk was on the code before the merge. After the merge the new general test covers 58 pages, the new `/admin/returns` among them.

## Fixed
| Fault | Commit |
| --- | --- |
| `/workshop` and the home page showed dong in English, but an English checkout charges dollars. `/api/services` now sends the rate. Without a rate they stay in dong. | fe80f359 |
| English bike pages and `/compare` showed Vietnamese part names ("Vành xe/Rims", "Gạt líp sau") and Vietnamese descriptions of two Trek bikes; Vietnamese pages showed English part names; `chainring_teeth` was shown raw. | f01be8bb, 5d895138 |
| Two names for one thing: Ride Bench / Accessory bench, Clothing / Apparel, Trail / Mountain, Order ID / Order reference, Delivery / Shipping fees, area / locality, Workshop / Repair services, "Đánh giá sửa chữa" / "Kiểm tra xe". The staff page of free visits is now called that. | 5d895138, 20624251 |
| Raw codes: the AI log (`tool_use`, `budget`, tool names), and on the Vietnamese workshop calendar `checked in`, `no show`, `corrected`. | 5d895138, 56cb2cbb |
| "Tracking number: Dữ liệu demo" on English order pages is now "Demo data". | 5d895138 |
| Dates and numbers: "Vote until 1/5" now names the month in English; chat offers used the clock of the browser, now Vietnam; Vietnamese numbers with a decimal point. | 5d895138 |
| "Thanh toán trước khi đặt hàng" (pay before you order) for a workshop service. It is paid by card with the order. | fe80f359 |

## Sentences against the code
Read: terms, shipping, returns, checkout, cash, deposits, order page, returns and exchanges, and all 62 stored assistant answers. Limits and deadlines (3 cash orders, 2 units, 1,000,000 dong, 7 days, 10 and 30 minutes, 30%, 30 days, 20,000,000 dong) match the code. The button names that the answers quote were compared with the pages by script. One word was changed ("order reference" to "order ID"). No stored answer contradicts a page.

## Tests
- `e2e/words.spec.ts` (new, general): 58 pages in both languages. It fails on Vietnamese in an English page, on the same shop words in both languages, and on codes. On the old main its 30 shop pages fail; part of that is the language menu, which had no `lang` mark.
- New unit tests: part names and values against the real catalogue, staff states and AI tools against the server's lists, prices, times and dates. A backend test for the rate in `/api/services`.
- Changed expectations: `walk-fixes.spec.ts` expected dong on the English home page "it charges"; the checkout charges dollars, so it now expects dollars. Others follow a new name or word (`admin-services`, `delivery-admin`, `support`, `assistant`), and one locator in `shop.spec.ts` is exact because a part now has the same name in both lists.

| Run | Result |
| --- | --- |
| Backend, whole suite, after the merge | 2372 passed |
| Browser, both sizes, without the 3D group, after the merge | 1199 passed, 4 failed. Three were the new test itself: it took a customer's Vietnamese name, left by another test, for a fault. Repaired; then `words` and `warranty` 136 passed. The fourth, `warranty.spec.ts:52` (dark), passed in that rerun, so it fails only sometimes (for N24) |
| 3D group, before the merge | Desktop: `bench` and `shop.spec.ts:502` pass; `shop.spec.ts:36` fails here, and also on untouched main. `film`, `photo`, `home` and `content-policy` passed in the full desktop run. Phone: `shop` and `home` 43 passed. |
| Unit tests, type check, build, `ruff`, `mypy`, `alembic check` (one head, f_deposit) | clean |

This machine has an older Chromium than the project pins. CI was not run.

## Open
1. **The assistant speaks of prices in dong on English pages** (answers, cards, budget field). Its price check works in dong; dollars need a change there. A customer sees $563.63 in the shop and ₫14,790,000 in the chat.
2. Amounts that are really in dong stay in dong in English: cash, deposits, repair quotes, trade-in credit, point rules.
3. Makers' own words stay: colours ("Matt Black"), and English descriptions of parts on Vietnamese pages. "Purpe" is a typing error in a colour of the catalogue.
4. The English of the Trek descriptions is my translation. Someone who knows bikes should read `frontend/src/spec-words.ts`.
5. The Vietnamese privacy page still says "kiểm tra xe". Changing it needs a new picture from CI.
6. The home page says "Xe phố", the shop filter "Thành phố". Left as it is, the home text is built around it.
7. The stored answers say "chạy thử xe", the pages "thử xe" and "đạp thử xe". The assistant's check reads that word there, so it must stay.
8. The live shop keeps its old stored answers until `python -m tori.demo --answers-only` runs.

## Not checked
Mails, the Android app, printed or exported files, error messages that only a failing server shows, dark mode.
