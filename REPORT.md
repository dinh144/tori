# Walk 9: DONE, with the gaps listed at the end

Branch `claude/walk9-0104`, from `dinh144/repair-pay-0103`. Eight commits, one fault each, no migration, no new library.
Run on a local stack with the demo data, in Chromium at 390 and 1440 px, in Vietnamese and English.

## Faults

| # | What a person saw | Fixed | Where |
| --- | --- | --- | --- |
| 1 | A customer's repair quote named the variant number, stock lot and fit evidence number. Now: name, price, quantity. Staff keep the full line. | yes, `890b2ed8` | `frontend/src/workshop.tsx:217` |
| 2 | Staff read "You approved this exact version" although the customer had approved it. | yes, `a7063cc7` | `frontend/src/workshop.tsx:234` |
| 3 | A finished repair still showed a planned start and "13 min remaining", to customers and staff. | yes, `3decbed3` | `frontend/src/workshop.tsx:232` |
| 4 | The repair receipt always printed "1 ×", also for two parts. The repair order gave no count. | yes, `51398b32` | `backend/tori/counter.py:840`, `backend/tori/fulfilment.py:344`, `frontend/src/order-repair.tsx` |
| 5 | After a counter sale the search list still showed the stock from before the sale. | yes, `bd6fabf4` | `frontend/src/counter.tsx:377` |
| 6 | The counter search stopped at 20 items without saying so, so a size could seem not to exist. | yes, `d9b406aa` | `frontend/src/counter.tsx:453` |
| 7 | In the address book, the province and ward boxes had a double border and an empty oval beside them. | yes, `60cd3c96` | `frontend/src/tokens.css:381` |
| 8 | After teaching the assistant, the question and its form vanished without a word. Now "Saved." appears in the corner. | yes, `950b3b19` | `frontend/src/staff-knowledge.tsx:168`, `:208` |

## Left for you to decide (not changed)

| What a person sees | Where |
| --- | --- |
| Only administrators can open "Teach the assistant"; an employee is told they have no access. The README says "staff". | `frontend/src/admin.tsx:456` |
| Without an AI key a taught answer is found only for closely similar wording. "Tiệm mình có cho mượn bơm xe không vậy?" scored 0.43 against a limit of 0.5, although "Ghé tiệm mượn bơm được không" had been taught. The page promises that similar questions are answered right away. | `backend/tori/assistant_ai.py:101` |
| On `/assistant` a question without an answer also shows three bikes from the filter beside the chat. The summary for staff then calls them "Products viewed", though the customer opened none. | `backend/tori/assistant_ai.py:598`, `frontend/src/chat.tsx:91` |
| Right under an approved quote, the empty form for a new one says "The customer cannot approve this version yet". An existing test asks for this text. | `frontend/src/workshop.tsx:456` |
| The arrow of the province and ward boxes is hidden behind the field, at checkout too. Typing and clicking work. | `frontend/src/tokens.css:383` |
| "Print receipt" stays after a refund, on the payment panel and on the order. I did not open such a receipt to see whether it mentions the refund. | `frontend/src/repair-payment.tsx:103` |
| Counter and repair part searches match names and codes only: "helmet" and "phanh" find nothing. | `backend/tori/counter.py`, `backend/tori/repair.py` |
| When a count does not match, the difference shows only after the shift is closed, which cannot be undone. | `frontend/src/counter.tsx` |
| Without card payment, an English checkout says "charged to your card now" above "The shop does not take cards at the moment". | `frontend/src/checkout.tsx` |

No private points: this walk did not look for security holes and met none.

## Checks

- ruff check, ruff format, mypy, type check and build: clean. Unit tests: 191 passed.
- Backend: 193 passed, in the nine files around repairs, counter, orders and knowledge. The whole suite was not run.
- Browser: 298 passed, desktop and phone, in nine specs: workshop, repair-payment, counter, desktop-app, address-book, staff-knowledge, staff-flow, account, words. The others, `accessibility` and `visual` among them, were not run.
- Each fix has a test that failed on the base branch and passes now. The one for fault 4 stops on the base at a field that did not exist there yet.
- `e2e/workshop.spec.ts` now expects the short line for the customer and the internal line for staff. The mocked receipt in `e2e/desktop-app.spec.ts` got the new line total.

## Not walked

- Card and bank payment, emails and answers written by the AI model: no keys. English orders stopped at the review step.
- The offer was taken in Vietnamese only, up to the placed cash order. Collecting it and the points being booked were not walked. The "bike due for service" offer was not tried.
- Walk 5 was done as an administrator, because employees have no access.
- Walk 7: main pages opened as an emulated iPhone 13 in Chromium, for customer and employee. The full flows ran at 390 px in a normal window. No real phone, no Safari, not the Android app.
- The 20 addresses were added through the API, not typed by hand; saving a 21st was tried in the form.
- Paper print and dark theme were not reviewed by eye, apart from a few dark pages.
- The dollar rate was typed in locally, because the rate service cannot be reached from here.
- To sign in as customers with old orders, I gave two demo customers a known password in the local database.
