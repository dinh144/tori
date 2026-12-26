DO NOT LAND

The only known blocker is two reference screenshots, `privacy-desktop-linux.png` and `privacy-phone-linux.png`. They must be redrawn on CI because the privacy page has one more line. The code itself is ready: every fault that was fixed has a test, and no fault that would block the merge is known.

# Review of claude/cart-0104 (change size or colour, save for later), 26/12

Branch **`claude/cart-review-0104`** at 080f5ab0: `claude/cart-0104` plus `origin/dinh144/repair-pay-0103` (23db2cfb). No pull request, merge or deploy.

## Merge
There were conflicts in `account-security.tsx`, `cart.tsx` and `shop.css`. Both sides are kept. "You may also need" (`CartAddons`) moved with the cart page into `frontend/src/cart-page.tsx`.

## Faults found and fixed
All are in `frontend/src/cart-page.tsx`, with tests in `frontend/e2e/cart-change.spec.ts`. Each test failed before its fix and passes now.

| Commit | Line | Fault |
| --- | --- | --- |
| bfeda636 | 52 | If a version sold out between choosing and changing, the shop refused, but the list still said "còn 4" and the button stayed active. A saved line did the same. Price and stock are now asked for again after a refusal, and the focus stays. |
| e9de9401 | 64, 86, 173 | A version already in the cart for one bike of the customer cannot take more. The page offered it anyway, and each try ended with "the cart changed, try again". It now gives the reason. |
| de5f7099 | 81 | A product no longer sold was called "only one version", or the page said to reload. It now says that the shop no longer sells it. |
| 70a298dc | 126 | If a gateway error (502) came after the cart had let the line go, "Để dành" also took it off the saved list, so the item was lost. It now stays saved. |
| acca2a90 | 60 | Two versions of one product had buttons with the same screen reader name. The new buttons now include size and colour. |
| 080f5ab0 | 86 | For a sold-out version the page said "còn 0 … reduce the quantity first". It now says "Hết hàng". |

No fault was found in the backend change.

## Attacks that held
- **Requests:** a foreign or missing origin gets 403, another person's cart 409, and bad input 422. Of six changes at once, one passed and five got 409.
- **Price:** always the server's. A price sent by the browser is ignored.
- **Discount code:** after a version change the old quote is refused, also with the new revision. A new quote uses the new price.
- **Joining lines:** refused above 10 and above the stock, and nothing is lost.
- **Two tabs:** an old tab gets "the cart changed". Moving the same saved line back from both tabs did not double it.
- **Saved list:** it stays when a guest signs in. It is cleared by sign-out (also in another open tab), "Xong trên máy này" and a deletion request. The privacy page is true in both languages.
- **Looked at:** cart screenshots in Vietnamese light and English dark at 390 and 1440 px, and the privacy page. All eight combinations of language, width and theme have no sideways scrolling.

## Checks
| Check | Result |
| --- | --- |
| ruff, ruff format, mypy, type check, build | pass |
| Unit tests | 196 passed |
| Backend: cart change, checkout, mobile contract, suggestions, race guards, account deletion, point offers, query counts | 259 passed on a clean database |
| `cart-change` and `cart` browser specs, final code | 52 passed |
| Accessibility, budget, keyboard, checkout, account, policies, guest and other specs | 547 passed, 15 skipped; run before the last one-line commit |

Three tests in `test_checkout.py` fail when they run a second time on the same database. They pass on a clean one, so this is not a fault of the branch.

## Open
1. **Redraw the two privacy screenshots.** Run the CI workflow on this branch with `update_snapshots`, look at the two files and commit them. The drawings named in the author's report are out of date, because the merge changed that page too.
2. **Shared computer:** if a session expires or is ended from another device, the saved list stays in that browser, while "Recently viewed" is cleared on the next visit to the account page. The privacy page does not promise otherwise. Clearing it there would also empty the list of a guest who only opens "Account", so the owner should decide.
3. If the connection drops while a saved line moves back, it can be in both the cart and the saved list. Nothing is lost.
4. The older buttons (−, +, Xóa) still have the same name for two versions of one product.
5. A saved line does not say "store pickup only" until it is back in the cart.
6. The title "Để dành mua sau" is much larger than "Có thể bạn cần thêm" below it.
7. A workshop service tied to a SKU through the API keeps the old SKU after a change. No page of the shop creates such a tie.

## Not checked
- CI was not started for this branch, and the full backend and browser suites were not run.
- PostgreSQL 16 was used here; the project uses 18.
- Trade-in credit and points were not tried by hand with a version change. By reading the code, the same quote check covers them.
- The item for one bike was tested with a made-up cart answer, not a real order.
- English prices in dollars were seen only in a test with a made-up rate.
- Real phones, real screen readers, Safari, Firefox and the Android app.
