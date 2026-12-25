import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const bike = "TORI-BROMPTON-ELECTRIC-C-LINE-4-SPEED-8";
const vnd = (amount: number, locale: "vi" | "en" = "vi") => new Intl.NumberFormat(locale === "vi" ? "vi-VN" : "en-US", { style: "currency", currency: "VND" }).format(amount).replace(/\s/g, " ");

/** Both themes: no sideways scrolling, no accessibility problem, and a picture. */
async function look(page: Page, name: string) {
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
    await page.screenshot({ path: test.info().outputPath(`${name}-${colorScheme}.png`), fullPage: true });
  }
}

async function language(page: Page, locale: "vi" | "en") {
  await page.evaluate((value) => localStorage.setItem("tori-locale", value), locale);
  await page.reload();
}

test("a bike above one card charge is paid with a deposit and the rest at the desk", async ({ page, browser }) => {
  test.slow(); // A whole order with two people, and pictures in both themes.
  await page.goto("/");
  const headers = { Origin: new URL(page.url()).origin };
  const cart = await (await page.request.get("/api/cart")).json();
  const line = await page.request.put(`/api/cart/lines/${bike}`, { headers, data: { checkout_id: cart.checkout_id, revision: cart.revision, quantity: 1 } });
  expect(line.ok(), await line.text()).toBe(true);
  await page.goto("/checkout");
  await page.getByRole("textbox", { name: "Họ và tên" }).fill("Deposit Buyer");
  await page.getByRole("textbox", { name: "Email" }).fill("deposit@example.test");
  await page.getByRole("textbox", { name: "Điện thoại" }).fill("0900000000");
  await page.getByRole("button", { name: "Tiếp tục", exact: true }).click();
  await page.getByRole("combobox", { name: "Cửa hàng", exact: true }).selectOption({ label: "Thành phố Hồ Chí Minh" });
  const review = page.getByRole("button", { name: "Kiểm tra đơn", exact: true });
  await review.click();
  await page.getByRole("combobox", { name: "Giờ nhận hàng" }).selectOption({ index: 1 });
  const quoted = page.waitForResponse((response) => response.url().endsWith("/api/quotes"));
  await review.click();
  const quote = await (await quoted).json();
  const total = quote.total_minor;
  const deposit = quote.deposit_minor;
  expect(deposit).toBe(Math.ceil(total / 10_000) * 1_000);
  const totals = page.locator(".checkout-totals");
  await expect(totals).toContainText(`Đặt cọc, trả ngay bằng thẻ${vnd(deposit)}`);
  await expect(totals).toContainText(`Còn lại, trả tại cửa hàng${vnd(total - deposit)}`);
  await expect(page.getByText("Cửa hàng giữ hàng 7 ngày kể từ khi nhận được tiền cọc.")).toBeVisible();
  await look(page, "checkout-vi");

  const placed = await page.request.post("/api/orders", {
    headers: { ...headers, "Idempotency-Key": `deposit-${test.info().project.name}-${Date.now()}` },
    data: { checkout_id: quote.checkout_id, revision: quote.cart_revision, quote_id: quote.quote_id, name: "Deposit Buyer", email: "deposit@example.test", phone: "0900000000" },
  });
  expect(placed.status(), await placed.text()).toBe(201);
  const path = `/orders/${(await placed.json()).order_id}`;
  await page.goto(path);
  await expect(page.locator(".notice")).toContainText(`Tiền đặt cọc bằng thẻ là ${vnd(deposit)}, ${vnd(total - deposit)} còn lại trả tại cửa hàng.`);
  expect((await page.request.post(`/api/e2e${path}/capture`, { headers })).ok()).toBe(true);
  await page.getByRole("button", { name: "Cập nhật trạng thái" }).click();
  await expect(page.getByText("Đã đặt cọc bằng thẻ, phần còn lại trả tại cửa hàng", { exact: true })).toBeVisible();
  await expect(page.locator(".notice").first()).toContainText(`Đã đặt cọc ${vnd(deposit)}. Hãy trả ${vnd(total - deposit)} còn lại tại cửa hàng.`);

  const staff = await (await browser.newContext({ baseURL: headers.Origin, viewport: page.viewportSize() })).newPage();
  await staff.goto("/");
  expect((await staff.request.post("/api/auth/login", { headers, data: { email: "aftercare-staff@example.test", password: "aftercare-fixture" } })).ok()).toBe(true);
  await staff.goto(`/admin${path}`);
  await expect(staff.getByText(`Đã đặt cọc · Cần thu ${vnd(total - deposit)}`)).toBeVisible();
  await look(staff, "desk-vi");
  await language(staff, "en");
  await expect(staff.getByText(`Deposit paid · Collect ${vnd(total - deposit, "en")}`)).toBeVisible();
  await look(staff, "desk-en");
  await language(staff, "vi");
  await staff.getByRole("textbox", { name: "Mã phiếu thu (không bắt buộc)" }).fill("PT-7");
  const take = `Đã thu ${vnd(total - deposit)}`;
  const sent = staff.waitForRequest("**/cash/pickup");
  await staff.getByRole("button", { name: take }).click();
  await staff.getByRole("alertdialog").getByRole("button", { name: take }).dblclick();
  expect((await sent).postDataJSON()).toEqual({ action: "collect", amount_minor: total - deposit, reference: "PT-7" });
  await expect(staff.getByText(`${take} tiền mặt.`)).toBeFocused();
  await look(staff, "desk-received-vi");
  await page.reload();
  await expect(totals).toContainText(`Đã đặt cọc bằng thẻ${vnd(deposit)}Đã trả tại cửa hàng${vnd(total - deposit)}`);
  await expect(page.locator(".notice[data-tone=info]").filter({ hasText: /cọc/ })).toHaveCount(0);
  await look(page, "order-received-real-vi");
});

test("the English checkout charges the same bike in full, in US dollars, and says so", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  // The local shop has no exchange rate: its own offer comes back in dollars. test_deposit.py proves the real charge.
  await page.route(/\/api\/quotes(\/preview)?$/, async (route) => {
    const response = await route.fetch({ postData: { ...route.request().postDataJSON(), locale: "vi" } });
    const offer = JSON.parse(await response.text(), (key, value) => key.endsWith("_minor") && typeof value === "number" ? Math.round(value / 250) : value);
    await route.fulfill({ response, json: { ...offer, currency: "USD", deposit_minor: 0 } });
  });
  await page.goto("/");
  const headers = { Origin: new URL(page.url()).origin };
  const cart = await (await page.request.get("/api/cart")).json();
  const line = await page.request.put(`/api/cart/lines/${bike}`, { headers, data: { checkout_id: cart.checkout_id, revision: cart.revision, quantity: 1 } });
  expect(line.ok(), await line.text()).toBe(true);
  await page.goto("/checkout");
  await page.getByRole("textbox", { name: "Full name" }).fill("Dollar Buyer");
  await page.getByRole("textbox", { name: "Email" }).fill("dollar@example.test");
  await page.getByRole("textbox", { name: "Phone" }).fill("0900000000");
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await page.getByRole("combobox", { name: "Store", exact: true }).selectOption({ label: "Ho Chi Minh City" });
  const review = page.getByRole("button", { name: "Review order", exact: true });
  await review.click();
  await page.getByRole("combobox", { name: "Pickup time" }).selectOption({ index: 1 });
  const quoted = page.waitForResponse((response) => response.url().endsWith("/api/quotes"));
  await review.click();
  const quote = await (await quoted).json();
  expect([quote.currency, quote.deposit_minor]).toEqual(["USD", 0]);
  const full = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(quote.total_minor / 100);
  await expect(page.locator(".checkout-totals")).toContainText(`Total${full}`);
  await expect(page.locator(".notice[data-tone=info]")).toHaveText(`The full amount of ${full} is charged to your card now, in US dollars.`);
  await expect(page.locator("main")).not.toContainText(/deposit/i);
  await look(page, "checkout-en");
});

for (const locale of ["vi", "en"] as const) test(`the checkout says why a deposit order is refused in ${locale}`, async ({ page }) => {
  const vi = locale === "vi";
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  // An English checkout pays in full, so ask for the deposit offer as the Vietnamese page does.
  let code: string | undefined;
  await page.route("**/api/quotes/preview", (route) => code ? route.fulfill({ status: 409, json: { detail: { code } } })
    : route.continue({ postData: { ...route.request().postDataJSON(), locale: "vi" } }));
  await page.goto("/");
  const headers = { Origin: new URL(page.url()).origin };
  const cart = await (await page.request.get("/api/cart")).json();
  const line = await page.request.put(`/api/cart/lines/${bike}`, { headers, data: { checkout_id: cart.checkout_id, revision: cart.revision, quantity: 3 } });
  expect(line.ok(), await line.text()).toBe(true);
  await page.goto("/checkout");
  await page.getByRole("textbox", { name: vi ? "Họ và tên" : "Full name" }).fill("Deposit Buyer");
  await page.getByRole("textbox", { name: "Email" }).fill("deposit@example.test");
  await page.getByRole("textbox", { name: vi ? "Điện thoại" : "Phone" }).fill("0900000000");
  await page.getByRole("button", { name: vi ? "Tiếp tục" : "Continue", exact: true }).click();
  await page.getByRole("combobox", { name: vi ? "Cửa hàng" : "Store", exact: true }).selectOption({ label: vi ? "Thành phố Hồ Chí Minh" : "Ho Chi Minh City" });
  const review = page.getByRole("button", { name: vi ? "Kiểm tra đơn" : "Review order", exact: true });
  // The first answer is the server's own, for three of one bike.
  for (const [answer, sentence] of [
    [undefined, vi ? "Khi đặt cọc, bạn được mua tối đa 2 cái cho mỗi cỡ hoặc màu của một sản phẩm, tính cả các đơn chưa trả đủ tiền. Muốn mua nhiều hơn, hãy nhắn nhân viên ở trang Hỗ trợ." : "With a deposit you can buy at most 2 of one size or colour of a product, counting your orders that are not fully paid. To buy more, message staff on the Support page."],
    ["deposit_order_limit", vi ? "Bạn đang có 3 đơn chưa trả đủ tiền. Hãy nhận và trả đủ tiền một đơn, hoặc hủy một đơn, trước khi đặt cọc đơn mới." : "You already have 3 orders that are not fully paid. Receive and pay for one, or cancel one, before you pay a deposit on a new order."],
    ["deposit_phone_limit", vi ? "Số điện thoại này đang có 3 đơn chưa trả đủ tiền. Hãy nhận và trả đủ tiền một đơn, hoặc hủy một đơn, trước khi đặt cọc đơn mới." : "This phone number already has 3 orders that are not fully paid. Receive and pay for one, or cancel one, before you pay a deposit on a new order."],
    ["deposit_above_maximum", vi ? "Tổng thanh toán quá lớn, kể cả khi đặt cọc 10%. Hãy tách thành nhiều đơn nhỏ hơn hoặc nhắn nhân viên ở trang Hỗ trợ." : "The total is too high, even with a 10% deposit. Split it into smaller orders or message staff on the Support page."],
  ] as const) {
    code = answer;
    await review.click();
    await expect(page.getByRole("alert")).toHaveText(sentence);
  }
  await look(page, `checkout-refused-${locale}`);
});

const id = "e0af9251-d199-4575-b2ca-59a20ae39ab2";
const [total, deposit] = [108_555_058, 10_856_000];
const rest = total - deposit;
const cash = { method: "cash_pickup", state: "cash_due", amount_minor: rest, currency: "VND", deposit_minor: deposit };
const unit = { id: "unit", line_id: "line", shipment_id: null, net_minor: total, disposition: "active" };
const order = {
  id, state: "kept", payment_status: "deposit_paid", revision: 1, currency: "VND", total_minor: total, deposit_minor: deposit, fee_minor: 0, discount_minor: 0, cash, deadline: "2027-01-01T03:00:00Z",
  appointment: { state: "booked", starts_at: "2026-12-28T03:00:00Z" }, pickup_store_id: 1, pickup_earliest_at: null, can_book: false, workshop_management: false,
  lines: [{ id: "line", name: "Brompton Electric C Line", options: {}, quantity: 1 }], units: [unit], shipments: [], transfers: [], refunds: [], workshop: [],
  aftercare: { cancel_pickup: true, cancel_shipment_ids: [], return_units: [], return_claims: [] },
};
const done = { ...order.aftercare, cancel_pickup: false };
const back = { status: "succeeded", includes_delivery_fee: false };
const states = {
  pending: { order: { state: "pending", payment_status: "unpaid", cash: null, aftercare: done, appointment: { state: "held", starts_at: order.appointment.starts_at } },
    vi: ["Chưa trả — ", "Tiền đặt cọc bằng thẻ là", "Cửa hàng giữ hàng 7 ngày kể từ khi nhận được tiền cọc.", "Còn lại, trả tại cửa hàng"],
    en: ["Not paid — ", "The deposit by card is", "The store holds the goods for 7 days from the moment the deposit is paid.", "Rest, paid at the store"] },
  held: { order: {},
    vi: ["Đã đặt cọc bằng thẻ, phần còn lại trả tại cửa hàng", "Còn lại, trả tại cửa hàng", "chậm nhất 10:00 1 thg 1, 2027"],
    en: ["Deposit paid by card, the rest is due at the store", "Rest, paid at the store", "at the latest Jan 1, 2027, 10:00 AM"] },
  received: { order: { payment_status: "paid", cash: { ...cash, state: "cash_received" }, aftercare: done, appointment: { state: "collected", starts_at: order.appointment.starts_at } },
    vi: ["Đã trả — Bạn không cần thanh toán thêm", "Đã đặt cọc bằng thẻ", "Đã trả tại cửa hàng"], en: ["Paid — No further payment is needed", "Deposit paid by card", "Paid at the store"] },
  returned: { order: { payment_status: "paid", cash: { ...cash, state: "cash_received" }, aftercare: done, units: [{ ...unit, disposition: "restored" }], appointment: { state: "collected", starts_at: order.appointment.starts_at },
    refunds: [{ ...back, amount_minor: deposit }, { ...back, amount_minor: rest, status: "cash_due" }] },
    vi: ["Đã đặt cọc bằng thẻ", "Đã trả tại cửa hàng", "Chờ trả lại tiền mặt"], en: ["Deposit paid by card", "Paid at the store", "Cash refund due"] },
  refunded: { order: { state: "closed", payment_status: "refunded", cancelled: true, cash: { ...cash, state: "void" }, aftercare: done, units: [{ ...unit, disposition: "restored" }], appointment: { state: "released", starts_at: order.appointment.starts_at }, refunds: [{ ...back, amount_minor: deposit }] },
    vi: ["Đã hoàn tiền — ", "Bạn được hoàn lại toàn bộ tiền đặt cọc", "không phải trả phần còn lại"], en: ["Refunded — ", "You get the whole deposit of", "do not have to pay the rest"] },
  unpaid: { order: { state: "closed", payment_status: "unpaid", cash: null, aftercare: done, appointment: { state: "released", starts_at: order.appointment.starts_at } }, vi: [], en: [] },
};

for (const locale of ["vi", "en"] as const) test(`the order page says in every state what is paid and what is left in ${locale}`, async ({ page }) => {
  test.slow(); // Six states with pictures in both themes.
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  await page.route("**/api/**/warranty", (route) => route.fulfill({ json: [] }));
  let shown = {};
  await page.route(`**/api/orders/${id}`, (route) => route.fulfill({ json: { ...order, ...shown } }));
  for (const [name, state] of Object.entries(states)) {
    shown = state.order;
    await page.goto(`/orders/${id}`);
    await expect(page.locator(".checkout-totals")).toBeVisible();
    const words = await page.locator("main").innerText();
    for (const sentence of state[locale]) expect(words.replace(/\s/g, " "), name).toContain(sentence);
    // Money already received or given back is never asked for again, and nothing is promised for an order nobody paid.
    if (["received", "returned", "refunded", "unpaid"].includes(name)) expect(words).not.toMatch(/Hãy trả|còn lại tại|Pay the remaining|Rest, paid/);
    if (name === "unpaid") expect(words).not.toMatch(/cọc|deposit/i);
    await look(page, `order-${name}-${locale}`);
  }
});
