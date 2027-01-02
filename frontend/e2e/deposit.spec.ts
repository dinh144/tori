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
  const totals = page.locator(".checkout-totals:not(.checkout-final-total)");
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
  await staff.getByRole("button", { name: `Thu ${vnd(total - deposit)} tiền mặt` }).click();
  await staff.getByRole("alertdialog").getByRole("button", { name: take }).dblclick();
  expect((await sent).postDataJSON()).toEqual({ action: "collect", amount_minor: total - deposit, reference: "PT-7" });
  await expect(staff.getByText(`${take} tiền mặt.`)).toBeFocused();
  await look(staff, "desk-received-vi");
  await page.reload();
  await expect(totals).toContainText(`Đã đặt cọc bằng thẻ${vnd(deposit)}Đã trả tại cửa hàng${vnd(total - deposit)}`);
  await expect(page.locator(".notice[data-tone=info]").filter({ hasText: /cọc/ })).toHaveCount(0);
  await look(page, "order-received-real-vi");
});

test("the English checkout asks the same deposit in dong, and no delivery", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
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
  expect([quote.currency, quote.deposit_minor]).toEqual(["VND", Math.ceil(quote.total_minor / 10_000) * 1_000]);
  await expect(page.locator(".checkout-totals:not(.checkout-final-total)")).toContainText(`Deposit, paid now by card${vnd(quote.deposit_minor, "en")}`);
  await expect(page.locator(".checkout-totals:not(.checkout-final-total)")).toContainText(`Rest, paid at the store${vnd(quote.total_minor - quote.deposit_minor, "en")}`);
  await expect(page.locator(".notice[data-tone=info]")).toContainText("The deposit and the rest are in Vietnamese dong.");
  await expect(page.locator(".notice[data-tone=info]")).toContainText("you get the whole deposit back.");
  await expect(page.getByRole("button", { name: "Continue to card payment" })).toBeVisible();
  await expect(page.getByText("Your cart or quote changed.")).toHaveCount(0);
  await look(page, "checkout-en");
});

for (const locale of ["vi", "en"] as const) test(`the product page and the cart name the deposit before the checkout in ${locale}`, async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" }); // keeps the photo: starting the 3D model blocks a page without a GPU for seconds
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  const rule = locale === "vi" ? `Đơn trên ${vnd(99_999_999)}: trả qua mạng thì đặt cọc 10% bằng thẻ, hàng được giữ 7 ngày; trả tiền mặt, nếu bước Kiểm tra đơn có cách này, thì trả tại cửa hàng. Chỉ nhận tại cửa hàng.`
    : `Orders above ${vnd(99_999_999, "en")}: paying online takes a 10% deposit in Vietnamese dong and holds the goods for 7 days; cash, if the Review step offers it, is paid at the store. Store pickup only.`;
  const add = page.getByRole("button", { name: locale === "vi" ? "Thêm vào giỏ" : "Add to cart", exact: true });
  await page.goto("/bikes/giant-escape-disc-2");
  await expect(add).toBeVisible();
  await expect(page.getByText(rule)).toHaveCount(0);
  await page.goto("/bikes/brompton-t-line-explore-12-speed");
  await expect(page.getByText(rule, { exact: true })).toBeVisible();
  await add.click();
  await expect(page.getByText(locale === "vi" ? "Đã thêm vào giỏ hàng." : "Added to your cart.")).toBeVisible();
  await page.goto("/cart");
  await expect(page.locator(".cart-summary")).toContainText(rule);
  await expect(page.locator(".cart-summary")).toContainText(locale === "vi" ? "Không có cho giỏ hàng này" : "Not available for this cart");
});

for (const locale of ["vi", "en"] as const) test(`the cart ties the deposit and the delivery to the total after discounts and credit in ${locale}`, async ({ page }) => {
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  let services: object[] = [];
  let price: object = {};
  await page.route("**/api/cart", async (route) => {
    const response = await route.fetch();
    const cart = await response.json();
    // With a weight, only the total can rule delivery out.
    await route.fulfill({ response, json: { ...cart, services, lines: cart.lines.map((line: object) => ({ ...line, weight_grams: 15_000, ...price })) } });
  });
  await page.goto("/");
  const headers = { Origin: new URL(page.url()).origin };
  const cart = await (await page.request.get("/api/cart")).json();
  const line = await page.request.put(`/api/cart/lines/${bike}`, { headers, data: { checkout_id: cart.checkout_id, revision: cart.revision, quantity: 1 } });
  expect(line.ok(), await line.text()).toBe(true);
  await page.goto("/cart");
  const summary = page.locator(".cart-summary");
  await expect(summary).toContainText(locale === "vi" ? `Không có cho giỏ hàng này nếu tổng sau giảm giá trên ${vnd(99_999_999)}` : `Not available for this cart if the total after discounts is above ${vnd(99_999_999, "en")}`);
  await expect(summary).toContainText(locale === "vi" ? "Tính theo tổng sau giảm giá và khoản thu cũ." : "This counts the total after discounts and trade-in credit.");
  // The server takes no deposit for a cart with workshop services.
  services = [{ id: "e0af9251-d199-4575-b2ca-59a20ae39ab2", service: "basic", starts_at: "2026-12-28T03:00:00Z" }];
  await page.reload();
  await expect(summary).toContainText(locale === "vi" ? "Dịch vụ xưởng" : "Workshop services");
  await expect(summary).not.toContainText(locale === "vi" ? "giữ hàng 7 ngày" : "goods held 7 days");
  await expect(summary).toContainText(locale === "vi" ? "bỏ dịch vụ sửa xe khỏi giỏ." : "remove workshop services from the cart.");
  // Just under the limit a delivery fee or a service lifts a total in dong over it; a total in dollars stays far below.
  price = { unit_vnd: 99_900_000 };
  await page.reload();
  const over = summary.getByText(locale === "vi" ? /vượt quá mức tối đa|Không có cho giỏ hàng này nếu/ : /more than one card payment allows|Not available for this cart if/);
  await expect(summary).toContainText(locale === "vi" ? "Dịch vụ xưởng" : "Workshop services");
  await expect(over).toHaveCount(locale === "vi" ? 2 : 0);
  await expect(summary).not.toContainText(/cọc|deposit/);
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
  night: { order: { deadline: "2027-01-01T21:44:00Z", collect_by: "2027-01-01T10:00:00Z" },
    vi: ["chậm nhất 17:00 1 thg 1, 2027"], en: ["at the latest Jan 1, 2027, 5:00 PM"] },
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
  test.slow(); // Seven states with pictures in both themes.
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  await page.route("**/api/**/warranty", (route) => route.fulfill({ json: [] }));
  let shown = {};
  await page.route(`**/api/orders/${id}`, (route) => route.fulfill({ json: { ...order, ...shown } }));
  for (const [name, state] of Object.entries(states)) {
    shown = state.order;
    await page.goto(`/orders/${id}`);
    await expect(page.locator(".checkout-totals:not(.checkout-final-total)")).toBeVisible();
    const words = await page.locator("main").innerText();
    for (const sentence of state[locale]) expect(words.replace(/\s/g, " "), name).toContain(sentence);
    // Money already received or given back is never asked for again, and nothing is promised for an order nobody paid.
    if (["received", "returned", "refunded", "unpaid"].includes(name)) expect(words).not.toMatch(/Hãy trả|còn lại tại|Pay the remaining|Rest, paid/);
    if (name === "unpaid") expect(words).not.toMatch(/cọc|deposit/i);
    await look(page, `order-${name}-${locale}`);
  }
});
