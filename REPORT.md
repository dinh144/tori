DONE

# Mails when the store answers, branch `claude/event-mails-0102`

Started from `claude/delivery-0102` (4ba73b15). Two commits, last one 0421ade5. No migration. No pull request, merge or deploy.

## What changed
| Event | When a mail goes out | To | Link |
| --- | --- | --- | --- |
| Warranty | the request is accepted or refused | contact of the order, guests too | the order |
| Trade-in | quoted, approved or declined | account | `/account/trade-in` |
| Repair | each quote version sent | account only | the visit |
| Chat | first staff reply after the customer wrote | account, or contact of a guest's order | `/support`, for a guest the order |

- Warranty uses `orders.queue`, `order_mail_kinds` and `order_mail`; the rest uses `queue_proof` and `account_notices`.
- Trade-ins from 20,000,000 VND: nothing when staff propose or the administrator refuses the proposal; one mail on approval. A large quote that an administrator makes personally is mailed at once.
- Language: warranty and guest chats use the language of the order. The site stores no language for an account, so the other mails use that of its newest order, and both languages when there is none.
- The mail is queued in the same transaction as the answer and sent later by the mail worker, so a failed send cannot undo the answer.
- Account and chat mails are queued without a foreign key to the customer: with it, a staff answer waits for a busy customer and the two can block each other.
- `account_deletion.erase` now clears the chats before the unsent mails. Otherwise a reply written during the deletion left the address and a mail behind.
- The assistant's answer "Which emails the shop sends" names the new mails.

## Checks
- New `tests/test_event_mail.py`, 14 tests: all failed before the change, all pass after. No existing test was changed.
- Five guards were also undone one at a time (foreign key, approval, chat limit, warranty steps, deletion order); each time exactly one test failed.
- Full backend suite: the first run had 1 failure (`test_signup_requires_mailbox_proof`), caused by this change: empty fields in the payload of every account mail. Repaired in 0421ade5. Second run: 2479 passed.
- ruff, ruff format, mypy: clean. Alembic: up, check, down one, up; one head (`f_role_reasons`).
- CI started by hand on 0421ade5: run 51875147572, all jobs passed (backend, frontend, browser tests, api-fuzz).

## Open
1. **Going back to an older release:** its mail worker does not know the three new account mails and would stop on one still waiting, holding up all mail until that one expires (at most 24 hours). Before a rollback, let the queue empty. The same can happen for a moment if the site is updated before the mail worker. Found by reading the code, not tried.
2. Warranty: "sent to the brand", "repaired" and "closed" send no mail; they were read as progress, not as an answer. To add them, extend one line in `warranty.py`.
3. Repair: an incomplete quote is mailed too, because the customer sees it at once. Repair guests get nothing (they wait for pull request 165).
4. A trade-in refused at the counter during pickup sends no mail; the customer is there.
5. Pull request 165 also changes `account_mail.py`, `after_sale.py` and `account_deletion.py`: expect conflicts.
6. An account whose newest order is in the other language gets that language. A language saved on the account would need a migration and a change to the site.

## Not checked
Real delivery through Mailtrap, how the mails look in a mail program, a real rollback, the Android app.

## Nội dung PR (tiếng Việt)
**Tiêu đề:** Gửi email khi cửa hàng trả lời bảo hành, thu cũ, báo giá sửa chữa và tin nhắn hỗ trợ

Khách nhận một email ngắn khi:
- cửa hàng chấp nhận hoặc từ chối yêu cầu bảo hành;
- cửa hàng trả lời hoặc từ chối yêu cầu thu cũ đổi mới (từ 20.000.000 ₫ thì chỉ gửi sau khi quản trị viên duyệt);
- xưởng gửi báo giá sửa chữa (chỉ khách đặt lịch bằng tài khoản);
- nhân viên trả lời tin nhắn hỗ trợ (mỗi cuộc trò chuyện tối đa một email cho đến khi khách nhắn lại).

Email chỉ báo là đã có câu trả lời, kèm liên kết; không có lời của cửa hàng hay thông tin cá nhân. Ngôn ngữ theo đơn hàng, hoặc theo đơn mới nhất của tài khoản; chưa có đơn thì gửi cả tiếng Việt và tiếng Anh. Mỗi sự kiện chỉ gửi một lần. Gửi lỗi không làm mất thao tác của cửa hàng.

Khi xóa tài khoản, tin nhắn hỗ trợ được xóa trước thư chưa gửi, để không còn sót địa chỉ email.

Không có migration. Đã kiểm tra: 14 test mới, toàn bộ 2479 test backend, ruff, mypy, CI xanh trên nhánh.

Lưu ý: trước khi quay về bản cũ, hãy đợi hàng đợi thư trống, vì tiến trình gửi thư của bản cũ không biết các loại email mới.
