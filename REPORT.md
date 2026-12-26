DONE

# Safari and Firefox (26/12)

Branch **`claude/browsers-0104`**, 3 commits on `main` at dd418bcc, last one 617ea5ae. No pull request, not merged, not deployed. CI settings unchanged.

**Answer: yes, the shop works in both.** Buying, paying (test fixture), workshop, account and staff pages pass. Safari had six faults and Firefox shared one of them. All six are fixed.

Safari was tested with Playwright WebKit 27.2 on Linux, not with a real Mac or iPhone.

## Results per browser
Full suite on the fixed code, against a local stack with demo data. Counts are passed / failed / skipped.

| Browser | All other specs (811) | Checkout again, over https (40) | 3D, film, home, shop | Real faults left |
| --- | --- | --- | --- | --- |
| WebKit, iPhone size (390 x 844, touch) | 778 / 28 / 5 | 40 / 0 / 0 | 80 / 19 / 0 | none found |
| WebKit, desktop (1440 x 900) | 763 / 24 / 24 | 40 / 0 / 0 | 72 / 23 / 4 | none found; the film fault of this run is fixed since |
| Firefox 162, desktop | 773 / 14 / 24 | 40 / 0 / 0 | 88 / 7 / 4 | none found; the film fault of this run is fixed since |
| Chromium, CI | all green | | all green | |

Before the fixes, WebKit at iPhone size had 721 / 79 / 5 on the same specs. The film fix and two test corrections came after these runs; only the film and home specs were repeated with them.

## Faults of the shop, fixed
| # | Browser | What a customer saw | Test |
| --- | --- | --- | --- |
| 1 | Safari | Every product tile was 25 px too wide. On a phone, /bikes, gear and search could be pushed 13 px sideways | `browsers.spec.ts` |
| 2 | Safari, phone | In the filter sheet the two price fields stood on different rows | `browsers.spec.ts` |
| 3 | Safari, phone | An open product video made the whole page 65 px wider than the screen | `browsers.spec.ts` |
| 4 | Safari | The focus ring disappeared when the arrow keys moved between colours, sizes or ways to pay | `browsers.spec.ts`, `keyboard-purchase.spec.ts` |
| 5 | Safari | The first answer of a page and the 3D model (up to 0.9 MB) were loaded twice. Known Safari bugs [236009](https://bugs.webkit.org/show_bug.cgi?id=236009) and [213683](https://bugs.webkit.org/show_bug.cgi?id=213683) | `budget.spec.ts`, `shop.spec.ts`, `early.test.ts` |
| 6 | Safari, Firefox, desktop | The opening film went on playing for one more screen after it had rolled out of sight | `film.spec.ts` |

The new browser tests were also run in WebKit against `main`: each fails there and passes on the branch. CI runs them in Chromium only, so **CI alone will not notice if one of these faults comes back in Safari.**

## Tests corrected, as strict as before
- `words.spec.ts`: set the language before the page had written its own. This alone caused 40 false failures in WebKit.
- `states.spec.ts`: let the server come back before the error page was there.
- `film.spec.ts`: read a property that desktop Firefox does not have; it now reads the attribute.
- `shop.spec.ts`: waited for a lazy photo without scrolling to it.

## Failures that remain, none of them a fault seen by customers
| Reason | WebKit phone | WebKit desktop | Firefox |
| --- | --- | --- | --- |
| `checkout.spec` starts its own http server, which does not fit the local https set-up. Run over https, all 40 pass | 11 | 11 | 11 |
| `bench.spec` starts the browser with Chromium-only options. Without them 15 pass on each size, and 2 (phone) or 4 (desktop) expect Chromium's software graphics | 19 | 19 | 2 |
| The test needs a Chromium-only tool, a mouse wheel on a phone, or the content of an upload that WebKit does not show to tests | 6 | 3 | 1 |
| Rounding: 99.98 % in view instead of 100 %, or 900.00002 px instead of 900 | 4 | 4 | 1 |
| Console messages when a page is left while it loads, or in other words than Chromium's | 4 | 3 | 1 |
| WebKit on Linux stands still for 5 s when a film stops. A bare page with only a video does it too | 0 | 2 | 0 |
| 3D opens by itself, because WebKit reports a real graphics card | 0 | 1 | 0 |
| Focus set by the test's code, not by a key | 0 | 0 | 1 |
| Text left in the shop by another test | 1 | 1 | 1 |
| Measured during an entry animation (1 to 3 px, under 0.7 s) | 1 | 0 | 0 |
| Failed once, passed when repeated | 1 | 1 | 0 |
| Late part of the order page, see open point 1 | 0 | 1 | 1 |
| Fixed since the run: film, and in Firefox the lazy photo | 0 | 1 | 2 |

## Looked at by eye
Home, bike list, product with its 3D bike, gear, cart, checkout (first step), workshop, stores, sign-in, account, and staff orders, products, calendar, revenue, CSV and stock: in all three. The 3D bike is drawn in both browsers.

## Checks
- Type check and `pnpm build`: pass. Unit tests: 181 passed.
- [CI run 51944415968](https://github.com/dinh144/tori/actions/runs/51944415968) on 617ea5ae: all jobs green. No limit in `budget.spec.ts` was changed.
- The backend was not changed.

## Open points
1. **Order page, any browser:** the first-service and warranty parts load after the rest and push the return and cancel forms down. A click in that moment can be lost. It was seen on this slow machine. The script limit of that page leaves little room for a fix.
2. **Real devices:** please check once on an iPhone: the film, the 3D bike, swiping the product photos and moving the page with a finger on the map. The last two could not be tested in WebKit.
3. On a first visit Safari still loads the 3D decoder twice (about 250 KB before compression).
4. In the desktop filter bar Safari puts "Giá (VND)" above the price fields instead of beside them. Only looks.
5. Not tested: Firefox at phone size, the real card form, screen readers.

## Vietnamese PR text
**Sửa lỗi hiển thị và tải trang trên Safari và Firefox**

Đã chạy bộ test trình duyệt bằng WebKit (máy tính và cỡ iPhone) và Firefox. Cửa hàng dùng được trên cả hai. Các lỗi đã sửa:

- Safari: ô sản phẩm không còn rộng quá khổ, nên trang danh sách trên điện thoại không bị trượt ngang.
- Safari trên điện thoại: hai ô giá trong bộ lọc nằm cùng một hàng; mở video sản phẩm không làm trang rộng hơn màn hình.
- Safari: khi chọn màu, cỡ hoặc cách trả tiền bằng phím mũi tên, viền chọn luôn hiện rõ.
- Safari: dữ liệu đầu tiên của trang và mô hình 3D chỉ tải một lần, không còn tải hai lần.
- Safari và Firefox trên máy tính: phim mở đầu dừng khi đã lăn ra khỏi màn hình.

Có test mới trong `frontend/e2e/browsers.spec.ts`. Bốn test cũ được sửa cho trình duyệt chậm hơn, vẫn chặt như trước. Không đổi backend, không đổi cấu hình CI, không tăng giới hạn trong `budget.spec.ts`. CI vẫn chỉ chạy Chromium; muốn kiểm tra lại trên Safari thì phải chạy WebKit trên máy.

Nhờ người duyệt thử một lần trên iPhone thật: phim mở đầu, xe 3D, vuốt ảnh sản phẩm.
