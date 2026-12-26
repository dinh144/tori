DONE

Accessibility and wording of the pages added since 24 December. Work branch: `claude/access-0104` (from `origin/main` at `dd418bcc`), commit `c9a8900d`. No pull request was opened, nothing was merged or deployed.

## What was checked

- Local stack with the demo catalogue and the test accounts: guest, customer, store clerk, administrator.
- 29 addresses at 1440 px, 390 px and 720 px (the layout of a 1440 px window at 200% zoom), Vietnamese and English, light and dark, reduced motion on: axe with the WCAG A/AA tags of the project's helper plus its best-practice rules, sideways scrolling, targets under 24 px, buttons with the same name. Axe found nothing and no page scrolled sideways.
- By keyboard, in the states behind those pages: errors, edit, cancel, delete, dialogs, the filter sheet, an invitation made and accepted, a used invitation, a test ride booked, moved and cancelled, a warranty request with photos, the large photo.
- Wording: the text of these pages in both languages, plurals, dates and money.

## Faults found and fixed

| Page and state | Fault | Change |
| --- | --- | --- |
| Address book, form, every width and theme | The province and ward fields were drawn broken: a second frame behind the field and an empty circle beside it | They use the same style as in the checkout |
| Address book, list | Every card had the same button names "Sửa", "Xóa", "Đặt làm mặc định" | The names end with the label of the address, or its recipient and street |
| Address book, edit cancelled | Focus went to the whole form | Focus returns to the edit button of that address |
| Search and lists, phone, filter sheet, "Xóa bộ lọc" | Focus was lost: it left the open sheet | The shared focus rule now knows the browser's own dialog element, so this holds for every sheet |
| Search and lists, a filter chip removed | Focus jumped to the start of the page | Focus stays in the line of chosen filters |
| Search and lists, phone, filter sheet | The product type buttons were named "Chọn trên vành…", but the sheet has no wheel | Named "Loại sản phẩm" / "Type of product" |
| Staff invitation accepted | Focus went to the whole page part, not to the answer; the tab title said only "Tài khoản" | Focus goes to the answer; the tab has the title of the page |
| Users, open invitations | Expiry as 12/29/26 in English, which can be read two ways | Date with the month as a word, as elsewhere |
| Products, SKU list | All "Lưu trữ" buttons had the same name | The name ends with the SKU |
| Brands and tags, tabs | Arrow keys did nothing and no panel belonged to the tabs | The shared tabs component |
| Brands and tags, taken code or name | The message was not tied to its field | The field is marked and carries the message; in the add form it also gets the focus |
| Brands and tags, item in use, English | "1 product(s) use" | "1 product uses" / "2 products use" |
| 3D points, edit | The form opens far above the button and the focus stayed below | Focus goes to the heading of the form, and back to the button after a cancel |
| 3D points, list | "Sửa" and "Xóa" had no item in the name; services were shown as codes (`quick-check`) | Item in the name; the service has its name in the language of the page |
| 3D points, chosen parts | A label on an element without a role | A named group |
| 3D points, errors in English | "SKU(s)", "code(s)" | Plain sentences |
| Size rules, bar of sizes | It can scroll sideways, but not by keyboard, and its name was on an element without a role | A named region that takes the focus |
| Size rules, choice of bike, English | "(1 rules)" | "(1 size)" / "(3 sizes)" |
| Fit evidence | The reason was a code (`interface_and_installation_verified`); "order(s)"; short US date; long details scrolled sideways inside a box | Sentences in both languages, right plural, clear date, details wrap |
| Change log, wrong date range | The message was not tied to the two date fields | Both are marked and carry it |
| Change log, English | "1 days", "1 minutes" | "1 day", "1 minute" |

## Tests

New checks: focus in the lists and the phone sheet, button names, cancelled edit and field size in the address book, tabs and field errors of brands, edit of a 3D point, date range and plural in the change log, focus and title after an invitation. The project's axe list now also opens the brands, size rules, 3D points, fit evidence and staff invitation pages.

In `admin-products.spec.ts` two lookups of the button "Lưu trữ" now ask for the name with the SKU, because the name changed. No other existing check was changed, and the limits in `budget.spec.ts` are as they were.

Every new behaviour check was also run against the old code and fails there.

Results:

- ruff, ruff format, mypy, the type check and the build: passed. Unit tests: 179 passed.
- Local browser tests, desktop and phone: 94 passed in the first group of touched specs. In the second group (accessibility, budget, warranty, search, account, gear, test ride and others) 432 passed; the 38 tests of `bench.spec.ts` could not start, because that spec sets its own browser options and the browser of this machine is in another place. CI ran them.
- CI run 51932822614 on `claude/access-0104` (started by hand, as there is no pull request): green on the second attempt. In the first attempt one test of all failed: `loading.spec.ts`, "/bikes does not jump while it loads", desktop, 0.17 where 0.1 is allowed. The menu, the title and the filter line had moved while the filters were still loading. The same test passed 24 of 24 times locally on this branch and 24 of 24 on `main`, and passed in the second attempt. A font that arrives late on a busy machine is likely, but not proven. No limit was changed.

## Open points

Not changed, because they need a decision or are larger:

1. Size rules: the save button is locked while a row is incomplete, and the message comes as soon as an empty row is added, below the list and not at the field. Better: check on save and mark the field. An existing test requires the locked button.
2. Brands and tags are deleted, and the official video is removed, without a question; the other delete buttons ask first.
3. Fit evidence, "Sources & measurement details" shows raw data with English keys.
4. Staff words that a new colleague may not know, also in Vietnamese: "Media", "bản ghi media", "slug", "VI/EN", "Interface".
5. Test ride booked less than 24 hours ahead: the page says that the reminder "will be sent" at the present minute. A sentence such as "sent now" would be clearer.
6. Test ride form: one message covers the contact and the time without saying which is wrong, and it is not tied to a field.
7. Invite staff and other staff forms show the server's answer at the button, not at the field (for example an address that is already on the staff). This is the pattern of the whole desk.
8. Users: "Lưu vai trò" and "Khóa tài khoản" repeat for every person without the address in the name. The cards for brands, tags and categories are named forms, so there it is less of a problem.
9. No result, "Xem tất cả": the pressed button goes away with its box, and the focus goes to the start of the page content.
10. Address book that does not load: there is a message but no button to try again.
11. Messages for empty required fields on several forms, and the format in date fields, come from the browser, so they follow its language and not that of the page.
12. Vietnamese product pages show the makers' English colour names ("Matt Black"). This is catalogue data.

Not checked: a real screen reader, a real phone, Safari and Firefox, and the 3D preview of the points page. No bike in the demo data has the media record that a 3D point needs, so its list was tested with prepared answers only. The reminder mail was read in the code, not received.

## Vietnamese PR text

**Tiêu đề:** Giữ vị trí bàn phím, đặt tên nút và gắn lỗi vào ô nhập trên các trang mới

**Nội dung:**

Kiểm tra khả năng tiếp cận và câu chữ của các trang thêm từ ngày 24/12: tìm kiếm và bộ lọc, sổ địa chỉ, bảo hành có ảnh, nhắc lịch thử xe, quản lý sản phẩm, mời nhân viên, nhật ký thay đổi.

Đã sửa:

- Sổ địa chỉ: ô chọn tỉnh và phường hiển thị đúng; nút Sửa, Xóa, Đặt làm mặc định nói rõ địa chỉ nào; hủy sửa thì quay về đúng nút.
- Danh sách sản phẩm: bỏ hoặc xóa bộ lọc không làm mất vị trí bàn phím, kể cả trong bảng bộ lọc trên điện thoại.
- Thương hiệu và nhãn: chuyển thẻ bằng phím mũi tên; lỗi trùng mã, trùng tên nằm ngay ở ô nhập.
- Điểm bấm 3D: bấm Sửa thì tới biểu mẫu, hủy thì về lại nút; dịch vụ hiện bằng tên thay vì mã.
- Bằng chứng tương thích: lý do hiện bằng câu tiếng Việt hoặc tiếng Anh thay vì mã.
- Lời mời nhân viên: nhận xong thì tới thẳng dòng kết quả; tiêu đề trang đúng tên.
- Nhật ký thay đổi: lỗi khoảng ngày gắn với hai ô ngày; sửa số ít, số nhiều và ngày tháng tiếng Anh.

Đã thử: từng trang ở 1440 và 390 px, phóng to 200%, giao diện sáng và tối, tiếng Việt và tiếng Anh, chỉ dùng bàn phím. Có test mới cho các chỗ đã sửa; giới hạn dung lượng không đổi.

Còn lại để nhóm quyết định: cách báo lỗi ở trang quy tắc chọn cỡ, hỏi lại trước khi xóa thương hiệu hoặc nhãn, và một số từ kỹ thuật ở trang nhân viên.
