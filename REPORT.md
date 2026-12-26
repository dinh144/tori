DONE

# Does the shop do what it says? (26 December 2026)

Compared: `backend/data/assistant/answers.json`, `frontend/src/faq.tsx`, `policies.tsx`, `privacy.tsx`, the mails in `backend/tori/account_mail.py`, the journal posts, and the short help texts in checkout, workshop and trade-in. Vietnamese and English.
Line numbers are those of `origin/main` at `dd418bcc`. Work branch: `claude/true-words-0104`.

## Result

- 9 texts (18 sentences or lists, both languages) were false, outdated or contradicted another text. All are corrected. No program code was changed.
- 13 rules are true but are not told in the place where customers ask. They are listed, not changed.
- 120 new questions: the existing search hands the right answer to the assistant for **84 of 120 (70 %)**. Without accents or with typing errors it is 30 of 46, and English is weaker than Vietnamese.
- No false sentence was found in the mails, the FAQ or the returns page.

## Corrected sentences

`answers` = `backend/data/assistant/answers.json`; the rules are under `backend/tori/` unless a path is given.

| # | Sentence (vi / en) | Kind | What it said | What the shop does | Rule |
|---|---|---|---|---|---|
| 1 | `frontend/src/policies.tsx:99` / `:125` | false | Opening hours have not been published | The Stores page shows the opening hours of 7 days | `public_stock.py:104-132`, `frontend/src/stores.tsx:65-66` |
| 2 | `answers:278` / `:280` | outdated | The Stores page shows the sellable quantity at each store | It shows only In stock, Few left or Not here for each size | `public_stock.py:135-136`, `frontend/src/stores.tsx:33-37` |
| 3 | `answers:33` / `:35` | false | A free test ride is chosen on the Workshop page | The workshop list leaves it out; it has its own page | `booking_api.py:146-158`, `frontend/src/workshop.tsx:154` |
| 4 | `answers:327` / `:329` | contradiction | You pay the whole amount at once | An order with a deposit pays 10 % now, the rest at the store | `discounts.py:140-142`, `checkout.py:1482-1489` |
| 5 | `answers:306` / `:308` | contradiction | With English you pay in USD | Deposit orders and cash orders are in VND in either language | `checkout.py:1124-1133` |
| 6 | `answers:124` / `:126` | misleading | Named only card, amount and pickup as conditions of a deposit | The goods must also be at that store, and no workshop service in the order | `checkout.py:1482-1488` |
| 7 | `answers:243` / `:245` | incomplete list | List of all mails | The mail "back at the store" was missing (the shipping page names it, `policies.tsx:107`) | `cash.py:380-386`, `account_mail.py:314` |
| 8 | `frontend/src/privacy.tsx:30` / `:67` | outdated | The server keeps the 7 newest backups | Also the last one of each of the 7 newest days with a backup | `backup.sh:29-42` |
| 9 | `frontend/src/privacy.tsx:34` / `:71` | contradiction | List of what holds up a deletion | A trade-in credit that came back after the request also does; the assistant's answer (`answers:264`) already said so | `account_deletion.py:309-321` |

## True, but not told where customers ask (not changed)

| Topic | Where it is missing | Rule |
|---|---|---|
| Deposit: refunded in full when the order is cancelled or runs out (terms and FAQ say it) | `answers:124` | `aftercare.py:146-158`, `orders.py:1153-1154` |
| Deposit: also at most 3 open orders and 2 of one variant; for guests the 2 count per phone number | `answers:124`, `policies.tsx:18,21` | `checkout.py:309-396` |
| Deposit: in English the order is switched to VND by itself; "for orders in VND" can sound like a condition | `faq.tsx:36-37` | `checkout.py:1128-1133` |
| Order above the card limit with delivery or transfer between stores: cannot be paid by card at all | `answers:124`, `faq.tsx:36-37` | `checkout.py:1478-1498`, `discounts.py:152` |
| Faulty, wrong or unsuitable goods can be reported after 7 days, too (the returns page says it) | `answers:187,215` | `aftercare.py:666,672-677` |
| Exchange: the new variant must be in stock at the store that handles it | `answers:194` | `size_exchange.py:46-56,101-105` |
| Warranty request: up to 3 photos (the terms say it) | `answers:229` | `warranty.py:107` |
| Missed first-year service uses up the free visit (the terms say it) | `answers:61` | `after_sale.py:216-217` |
| Free visits: at most 2 open ones of a kind | `answers:33,348` | `booking_api.py:550,702` |
| Trade-in: at most 3 requests waiting for an answer | `answers:341`, `policies.tsx:26` | `after_sale.py:398,519-527` |
| Trade-in: the credit ends when the customer no longer has the old bike | `answers:341`, `policies.tsx:28` | `after_sale.py:771-772,826` |
| Deleting the account needs a sign-in of the last 15 minutes (the privacy page says it) | `answers:264` | `account_security.py:36,82-88` |
| Two child seats are in the catalogue, but the answer about carrying a child does not name them | `answers:82` | `backend/data/catalogue-real.json:9643` and the next entry |

The mail list in `policies.tsx:107,133` also leaves out "missed" and "not delivered"; it reads as examples, so it stayed.

## 120 questions against the existing search

The questions are in `backend/tests/assistant_rule_questions.txt`, 60 in each language; "~" marks typing errors or missing accents. None of them is in `questions.txt`. Used: `knowledge.search` with the assistant's own limits (6 hits, score above 0.3). No model was called.

| Group | Questions | First hit | In the first 3 | Reaches the assistant | Answer holds the fact |
|---|---|---|---|---|---|
| Vietnamese | 35 | 24 | 31 | 32 | 35 |
| Vietnamese, no accents or errors | 25 | 5 | 14 | 17 | 25 |
| English | 39 | 19 | 22 | 22 | 39 |
| English with errors | 21 | 11 | 13 | 13 | 21 |
| **All** | **120** | **59** | **80** | **84** | **120** |

Before the corrections 116 of 120 answers held the fact; the search numbers are the same.

The 36 questions that do not reach the assistant:

- vi, `pickup`: hang chuyen tu sai gon ra ha noi may ngay moi lay dc
- vi, `delivery`: shipper tới mà mình đi vắng thì có giao lại không
- vi, `delivery`: mua tren 5tr co dc freeship ko
- vi, `delivery cancel_order`: khong nhan hang luc ship toi thi co dc tra lai tien ship ko
- vi, `payment`: sao minh ko thay nut tra tien mat o cho thanh toan
- vi, `payment`: shop cho ck ngan hang hog
- vi, `hold`: bo vao gio hang roi co ai mua mat ko
- vi, `faulty`: hang nhan ve bi tray xuoc, gui hinh cho shop o dau
- vi, `trade_in`: báo giá thu xe cũ dùng được trong bao lâu
- vi, `account_change`: mình muốn xóa luôn tài khoản thì làm thế nào
- vi, `account_change`: xoa tk roi bao lau moi mat, co rut lai dc ko
- en, `deposit`: how much do i have to put down to reserve an expensive bike
- en, `pickup`: if i order a bike tonight can i collect it tomorrow morning
- en, `pickup`: where do i choose the time to come and get my order
- en, `delivery`: what happens if nobody is home when the courier comes
- en, `delivery`: can i chose wich day its deliverd
- en, `delivery cancel_order`: will i get the shipping fee back if i refuse the parcel
- en, `late`: my parcel should have been here three days ago
- en, `payment`: how many cash orders can one person have open
- en, `payment`: can i just wire the money from my bank account
- en, `card_safety`: will my real card be charged on this website
- en, `return`: were do i click to retrun an item
- en, `faulty`: item arived scrached where can i upload pictures
- en, `withdraw_return`: i changed my mind and want to keep the item i asked to return
- en, `exchange`: exchnage for a diferent color
- en, `exchange`: how long do you keep the new size for me during an exchange
- en, `warranty`: how to clame waranty for a broken part
- en, `trade_in`: how long is my trade in quote good for
- en, `trade_in`: what if i forget to bring the old bike when i collect the new one
- en, `rewards`: when can i start using the points i earned
- en, `voucher`: how many promo codes can i use on one order
- en, `test_ride`: do i need an acount to book a test rid
- en, `reschedule`: how many times can i resheduel my test ride
- en, `workshop_services`: does a new bike come with a free service
- en, `account_change`: how do i get rid of my account for good
- en, `account_change`: how long til my acount is deletd, can i undo it

The assistant also gets a list of all answers and can open one by its key, so a miss here is not always a wrong answer. Whether it does so was not measured, because that needs the paid model.

## Changes on `claude/true-words-0104`

- `backend/data/assistant/answers.json`: 6 answers, both languages
- `frontend/src/policies.tsx`, `frontend/src/privacy.tsx`: 3 sentences, both languages
- `backend/tests/test_knowledge.py`, `backend/tests/assistant_rule_questions.txt`: every answer tells the fact that is asked for, at least 80 of the 120 questions reach the assistant, and the changed answers agree with the code
- `frontend/src/policies.test.ts`: the changed policy and privacy sentences

## Checks

| Check | Result |
|---|---|
| Backend suite without `test_backup.py` (PostgreSQL 16) | 2693 passed |
| `test_backup.py`, `test_share.py`, `test_knowledge.py` (PostgreSQL 18.7, Docker) | 43 passed |
| ruff check, ruff format, mypy | clean |
| Type check of the frontend, `vite build` | clean |
| Unit tests of the frontend | 180 passed |

## Open points

1. **The privacy pictures must be redrawn.** `frontend/e2e/visual.spec.ts` compares `/privacy` with two stored pictures, and the text is longer now, so that test will fail until they are redrawn. This machine draws the page differently from CI, so they were left alone. Run the CI workflow by hand with `update_snapshots`, then commit `privacy-desktop-linux.png` and `privacy-phone-linux.png`.
2. **Answers that staff have edited keep their old text.** Loading replaces only answers at revision 1 (`knowledge.py:195`). If one of `book`, `deposit`, `emails`, `store_stock`, `usd_prices` or `instalments` was edited in the live shop, correct it there by hand.
3. **English and unaccented questions are the weak side of the search.** The cheapest next step is more example questions in `questions.txt`. Do not copy the 120 test questions into it, or the measurement says nothing any more.
4. Decide which of the 13 missing rules the answers should tell. The deposit refund and faulty goods after 7 days matter most to customers.
5. The browser tests (Playwright) were not run.

## PR text (Vietnamese)

> **Sửa các câu trả lời và trang chính sách cho đúng với cách cửa hàng chạy**
>
> Đã so các câu trả lời của trợ lý, trang hỏi đáp, chính sách, quyền riêng tư và thư với quy tắc trong mã nguồn. Có 9 chỗ sai, cũ hoặc mâu thuẫn, đã sửa cả tiếng Việt và tiếng Anh:
>
> - Trang Giao hàng: giờ mở cửa đã có ở trang Cửa hàng, không còn ghi là chưa công bố.
> - Trang Quyền riêng tư: ghi đúng số bản sao lưu được giữ, và thêm trường hợp khoản thu cũ quay lại làm yêu cầu xóa tài khoản phải chờ.
> - Trợ lý: trang Cửa hàng không ghi số lượng; lịch thử xe đặt ở trang riêng; đơn đặt cọc không trả hết một lần; đơn đặt cọc và đơn tiền mặt tính bằng VND; đủ điều kiện đặt cọc; thêm thư báo hàng đã về cửa hàng.
>
> Không đổi mã chương trình. Thêm 120 câu hỏi thử bằng hai thứ tiếng: tìm kiếm hiện có đưa đúng câu trả lời tới trợ lý ở 84 câu.
>
> **Đã thử:** bộ kiểm thử backend, ruff, mypy, kiểm tra kiểu và kiểm thử đơn vị của frontend đều đạt. Chưa chạy kiểm thử trình duyệt.
>
> **Cần làm trước khi gộp:** chạy CI với `update_snapshots` để vẽ lại hai ảnh của trang Quyền riêng tư.
