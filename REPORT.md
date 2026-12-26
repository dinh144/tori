PARTIAL

# The Android app catches up with the web shop (26/12, issue #55)

Branch **`claude/android-0104`**, 4 commits on `dinh144/filters-0104` at 13cbebc1, last one 6dd35a9a. No pull request, not merged, not deployed, no key or signing change, no new library, no change of the backend API.

PARTIAL because **the Android check is red until five reference pictures are replaced**. They have changed on purpose or are new. CI has recorded the new ones, but this session's network does not reach the store where GitHub keeps them. Nobody has looked at the new pages yet, not even as pictures. Do step 1 of "What is open" first.

## What the app could do, and what it can do now
| | Before | Now |
| --- | --- | --- |
| Search | Name, maker and type, only in the loaded list | Name, brand and SKU, by the shop's own search, best match first. When the bikes have no match, one button looks in the gear, and the other way round |
| Sort by price | No | Yes, also across the kinds of gear and several spellings of a size; without a price comes last |
| Filter by brand and colour | No | Yes, only what is left with the other choices, as on the web |
| Address book at checkout | Yes: checkout is the shop's page inside the app and offers the saved addresses | The same, and the account page has a button to the address book, with the app's sign-in |
| Assistant | No | Yes: from the lists and from every product page. Answers sentence by sentence, products as links, "New chat", the way to the staff. When it is off, the page says so and shows the shop's stored answer |
| Test ride | Booking works. With an email address as contact the shop sends its reminder; the app also has its own reminder on the phone | Not changed. The app does not say that an email address brings a reminder mail, and does not show when it is sent |
| Warranty request with photos | Request without photos; photos only for the return of a faulty item | Not changed: it was not in the list to build. The API takes up to 3 photos, and the app can already send photos |

The assistant keeps the limits of the web: 640 letters, 20 questions shown, 8 products sent along, and the shop's daily limits with the same words. Beyond the task there is one part: when a visitor asks to put something in the cart, the assistant tells them to press a confirm button, so the app shows that button.

Left out: stopping an answer, rating it, the comparison table (its products come as links), suggested questions. A chat is gone when the app closes.

## Checks
| Check | Result |
| --- | --- |
| Unit and Robolectric tests, CI [run 51932157835](https://github.com/dinh144/tori/actions/runs/51932157835) on 6dd35a9a | 212 tests: 207 pass, 5 fail, all five are pictures (`catalogueEnglish`, `catalogueVietnamese`, `filterSheet`, `assistantLight`, `assistantOffDark`) |
| `lintDebug`, `assembleDebug`, `assembleBeta`, same run | done, no errors; the beta APK is in the run |
| Do the new tests fail without the features? [Run 51931667018](https://github.com/dinh144/tori/actions/runs/51931667018) with the new parts switched off | 25 behaviour tests fail. Not shown to fail: the changed test about clearing the search, the assistant tests about 640 letters and about a new chat, and the two large-text tests, which came later |
| API copy | Written by `tests.test_mobile_contract`, which passes; ruff and mypy pass on it. The list of calls there has three more, and the test now accepts a call that answers with a stream |
| Large text (200 percent) | A test each for the list and for the assistant |
| TalkBack | Labels, headings and the spoken status of an answer are set, partly tested; not heard |

Nothing was built on this machine: the Android tools come from a host that is closed here, and Maven answered 429 for a local try. CI did all of it. Only the last commit and the trial were built, not the first three commits one by one.

## What needs a real phone
- An answer of the assistant over a mobile network: do the sentences come one by one?
- The keyboard on the assistant's page: is the question field above it, also with large text?
- TalkBack through one question and its answer, and through the sort menu.
- Dark theme of the assistant, the filter sheet with many brands.
- Address book from the account page, then a checkout with that address.

## What is open
1. Pictures: open [run 51932715252](https://github.com/dinh144/tori/actions/runs/51932715252) (recorded on 6dd35a9a, kept 7 days), download `screenshots`, **look at each changed picture**, copy them to `mobile/app/src/test/screenshots` and commit.
2. The web release with search, brand and colour has to be live before testers get the app. An older server ignores the words of a search and then shows everything; brand and colour stay hidden with it.
3. Warranty photos and the reminder text of the test ride, see the table. Both look small.
4. `claude/android-0104-trial` was only for trying things in CI and can be deleted; this session was not allowed to delete it.

## Text for the pull request
**App Android: tìm kiếm, sắp xếp, lọc, sổ địa chỉ và trợ lý AI**

Phần của #55.

- Tìm sản phẩm theo tên, hãng và mã SKU bằng chức năng tìm của cửa hàng. Không thấy ở mục Xe đạp thì tìm tiếp ở Phụ kiện bằng một nút, và ngược lại.
- Sắp xếp theo giá, lọc theo hãng và màu.
- Mở sổ địa chỉ từ trang Tài khoản. Trang thanh toán trong app vẫn cho chọn địa chỉ đã lưu như trước.
- Trợ lý AI: hỏi và trả lời bằng chữ, có liên kết đến sản phẩm, cùng giới hạn với web. Khi trợ lý tắt, app báo rõ và hiện câu trả lời có sẵn của cửa hàng.
- Không đổi API của máy chủ, không thêm thư viện, không đổi khóa ký.

Kiểm tra: unit test và Robolectric, lint, bản debug và beta chạy trên CI. Cần xem và thay 5 ảnh chụp so sánh trước khi gộp. Chưa thử trên điện thoại thật.

Chưa có: gửi ảnh kèm yêu cầu bảo hành, dòng báo thư nhắc lịch thử xe.
