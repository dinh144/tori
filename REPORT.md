DONE

# Customer walk in English, in the dark theme and with the keyboard (26/12)

Branch **`claude/walk-0102`**, 7 commits on `main` at bf03a37b, last one 8bd0abe2. No pull request, not merged, not deployed.
Walked on a local stack with demo data and an invented rate of 26,300 dong per dollar: (a) English at 1440 px, (b) dark at 1440 and 390 px, (c) keyboard at 720 x 450, which is 1440 x 900 at 200 percent. The purchase was a bike and a helmet, paid in cash at pickup; staff then handed it over through the API, so that the warranty and return parts of the order page could be seen.

## Findings, all fixed
| # | Page and steps | Expected | Seen | Commit |
| --- | --- | --- | --- | --- |
| 1 | Checkout, step Review, with a bike in the cart | Size and colour, as in the cart and in the order | Only name, quantity and price; two sizes of one bike look the same | 22083770 |
| 2 | Compare, switches "Only show differences" and "Show every maker specification", off | The edge of a control is seen (3:1) | 1.4:1 in dark, 1.5:1 in light: almost gone. The staff switches are the same part | a3989af3 |
| 3 | Cart and bike list at 200 percent, Tab to a product or to "My bikes" in the footer | The link with the focus is in view | It lies under the pay bar, or under the chat button | 46a35bc7, 9a27b618 |
| 4 | Home at 200 percent (window 720 px), "Wheel size sets the ride" | Size buttons free | The saddle of the bike runs through "700c" | 9bcbe1ae, 8bd0abe2 |
| 5 | Any page at 1440 px, open the chat | One page banner for screen readers | Two | c77ebabc, 8bd0abe2 |

The branches staff, delivery, journeys and ideas fix none of these. Each of them merges with this branch without a conflict.

## Checks
| Check | Result |
| --- | --- |
| New tests, `frontend/e2e/customer-walk.spec.ts` (7 cases, two window sizes) | On `main` all but two failed: the chat banner on a phone, where there is no fault, and Tab on /bikes, which passed once at desktop size. All pass on the branch |
| `pnpm build` with type check, `pnpm test` | pass, 118 tests |
| Browser tests here, 7 files of the changed pages, final code | 153 passed, 19 skipped |
| Full CI on 8bd0abe2, [run 51879849408](https://github.com/dinh144/tori/actions/runs/51879849408) | all jobs green: frontend, backend with ruff and mypy, all browser jobs, API fuzz |

- Two earlier CI runs were red because of this branch. The first way of fixing number 3 moved the home page when a pinned button was pressed, so the film did not start again (corrected in 9a27b618). Then the order page was over its script limit (corrected in 8bd0abe2). No test was loosened and no limit was raised.
- In a longer local run of 21 files, on the first version, two tests failed at desktop size: `accessibility.spec.ts` on /cart and "load photos from our own server only". Both also fail here on plain `main`, and both pass on CI.
- The backend was not changed. There is no lint script in the frontend; the type check is its lint step.

## Open, not changed
- The order page has a script limit of 339 KB. `main` is 19 bytes below it and this branch 73. The next branch that adds code there will turn CI red.
- The chat card shows prices in dong in the English shop. The assistant also writes and checks its sentences in dong, so only the card in dollars would contradict them. Needs a decision.
- Delivery of a Wahoo sensor: "only orders of accessories alone can be paid on receipt". The shop files it under Electronics, so the rule holds, but a customer may see it as an accessory.
- Catalogue: the Sahoo 12-in-1 multi tool has "Size 0.5L". The value comes from the source data and needs a look at the maker's page.
- Below 1100 px the chat button can lie over the end of a field or a line until the page is scrolled.

## Matters of taste
- White photo tiles in the journal in the dark theme.
- Raw select boxes on the workshop and test ride pages beside round fields.
- "Change-of-mind cutoff (exclusive)" on the return form; "Fulfilment" next to American dates.
- An empty checkout has only "Back to cart", no link to the shop.
- axe also notes the journal cards, named by their title without the description, and the phone menu outside the page's landmarks.

## Not checked
- Paying by card: there is no Stripe key here. The review step with a card was seen up to its button.
- Real screen readers, real phones, Safari and Firefox. Zoom was done by window size, not by the browser's zoom.

## Vietnamese PR text
**Sửa lỗi tìm thấy khi đi thử cửa hàng bằng tiếng Anh, giao diện tối và bàn phím**

- Bước Kiểm tra đơn ghi rõ cỡ và màu của từng món.
- Công tắc đang tắt có viền thấy rõ ở cả giao diện sáng và tối.
- Khi đi bằng phím Tab, liên kết đang chọn không còn nằm dưới thanh thanh toán hay nút chat.
- Ở cửa sổ nhỏ hoặc khi phóng to 200%, xe ở mục cỡ bánh trên trang chủ không còn đè lên các nút chọn cỡ.
- Khi mở chat, trang chỉ còn một vùng banner cho trình đọc màn hình.

Mỗi lỗi có test trong `frontend/e2e/customer-walk.spec.ts`: trước khi sửa thì đỏ, sau khi sửa thì xanh. Không đổi backend, không nới test, không tăng giới hạn trong `budget.spec.ts`.
