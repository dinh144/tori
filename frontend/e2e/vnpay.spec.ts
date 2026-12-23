import { createHmac } from "node:crypto";
import { resolve } from "node:path";
import { expect, test, type Page } from "@playwright/test";
import { createServer } from "vite";

// The values that start-api.sh gives the API. Nothing here reaches VNPay.
const code = "TORIE2E1";
const sign = (text: string) => createHmac("sha512", "browser-fixture").update(text).digest("hex");

const shop = test.extend({
  baseURL: async ({ baseURL }, use) => {
    if (!baseURL || new URL(baseURL).hostname !== "127.0.0.1") throw new Error("Expected the loopback Playwright preview URL");
    const server = await createServer({
      resolve: { alias: { "./card-confirmation": resolve("e2e/payment-confirmation.fixture.tsx") } },
      server: { host: "127.0.0.1", port: 0, proxy: { "/api": { target: baseURL, headers: { origin: baseURL } } } },
    });
    try {
      await server.listen();
      await use(server.resolvedUrls!.local[0]);
    } finally {
      await server.close();
    }
  },
});

async function toFulfilment(page: Page) {
  await page.goto("/gear/wahoo-rpm-cadence-sensor");
  await page.getByRole("button", { name: "Thêm vào giỏ (không lắp đặt)" }).click();
  await expect(page.getByText("Đã thêm vào giỏ hàng.")).toBeVisible();
  await page.goto("/checkout");
  await page.getByRole("textbox", { name: "Họ và tên" }).fill("Browser Buyer");
  await page.getByRole("textbox", { name: "Email" }).fill("buyer@example.test");
  await page.getByRole("textbox", { name: "Điện thoại" }).fill("0900000000");
  await page.getByRole("button", { name: "Tiếp tục", exact: true }).click();
  await page.getByRole("combobox", { name: "Cửa hàng", exact: true }).selectOption({ label: "Thành phố Hồ Chí Minh" });
}

async function review(page: Page, slots = "Giờ nhận hàng", button = "Kiểm tra đơn") {
  await page.getByRole("button", { name: button, exact: true }).click();
  await page.getByRole("combobox", { name: slots }).selectOption({ index: 1 });
  await page.getByRole("button", { name: button, exact: true }).click();
}

/** Stand in for VNPay's payment page and return the signed values it received. */
async function openGateway(page: Page, open: string) {
  await page.route("https://sandbox.vnpayment.vn/**", (route) => route.fulfill({ contentType: "text/html", body: "<h1>Fake VNPay</h1>" }));
  await page.getByRole("button", { name: open }).click();
  await expect(page.getByRole("heading", { name: "Fake VNPay" })).toBeVisible();
  const url = new URL(page.url());
  expect(url.origin + url.pathname).toBe("https://sandbox.vnpayment.vn/paymentv2/vpcpay.html");
  const [query, signature] = url.search.slice(1).split("&vnp_SecureHash=");
  expect(signature).toBe(sign(query));
  return Object.fromEntries(new URLSearchParams(query));
}

function answer(link: Record<string, string>, response: string, status: string) {
  const query = new URLSearchParams({
    vnp_Amount: link.vnp_Amount, vnp_BankCode: "NCB", vnp_OrderInfo: link.vnp_OrderInfo, vnp_ResponseCode: response, vnp_TmnCode: code,
    vnp_TransactionNo: String(Date.now()), vnp_TransactionStatus: status, vnp_TxnRef: link.vnp_TxnRef,
  });
  query.sort();
  return `${query}&vnp_SecureHash=${sign(query.toString())}`;
}

shop("pays with VNPay by keyboard and trusts only the signed IPN", async ({ page }) => {
  await toFulfilment(page);
  const choice = page.getByRole("group", { name: "Cách thanh toán" });
  const card = choice.getByRole("radio", { name: "Thẻ quốc tế" });
  await expect(card).toBeChecked();
  await card.focus();
  await page.keyboard.press("ArrowDown");
  const vnpay = choice.getByRole("radio", { name: /^VNPay/ });
  await expect(vnpay).toBeChecked();
  await expect(vnpay).toBeFocused();
  expect(await choice.locator("img").evaluate((image: HTMLImageElement) => image.complete && image.naturalWidth > 0)).toBe(true);
  await review(page);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
  // The reload restores the quote, and with it the method it was made for.
  const pay = page.getByRole("button", { name: "Tiếp tục đến VNPay" });
  await expect(pay).toBeVisible();
  await page.reload();
  await pay.click();
  await expect(page.getByRole("heading", { name: "Thanh toán qua VNPay" })).toBeFocused();
  const orderId = new URL(page.url()).searchParams.get("payment")!;

  await page.route(`**/api/orders/${orderId}/vnpay`, (route) => route.fulfill({ json: { state: "open", redirect_url: "https://example.test/pay" } }), { times: 1 });
  await page.getByRole("button", { name: "Mở trang VNPay" }).click();
  await expect(page.getByRole("alert")).toHaveText(/Chưa mở được VNPay/);
  const link = await openGateway(page, "Mở trang VNPay");
  expect(link.vnp_TxnRef).toBe(orderId.replaceAll("-", ""));
  expect(link.vnp_ReturnUrl).toMatch(new RegExp(`/orders/${orderId}/result$`));

  // Back from VNPay, before anyone knows whether the customer paid.
  await page.goBack();
  await expect(page.getByRole("status")).toHaveText(/^Bạn đã mở VNPay cho đơn này\. Nếu đã thanh toán thì đừng trả lại/);
  await expect(page.getByRole("button", { name: "Mở lại VNPay" })).toBeEnabled();

  const paid = answer(link, "00", "00");
  await page.goto(`${link.vnp_ReturnUrl}?${paid}`);
  await expect(page.getByRole("heading", { name: "Đơn hàng đang chờ xác nhận" })).toBeVisible();
  await expect.poll(() => page.evaluate(() => location.pathname + location.search)).toBe(`/orders/${orderId}/result`);
  await expect(page.getByRole("link", { name: "Tiếp tục thanh toán qua VNPay" })).toBeVisible();
  const ipn = await page.request.get(`/api/webhooks/vnpay?${paid}`);
  expect(await ipn.json()).toMatchObject({ RspCode: "00" });
  await page.getByRole("button", { name: "Cập nhật trạng thái" }).click();
  await expect(page.getByRole("heading", { name: "Đơn hàng đã được xác nhận" })).toBeVisible();
  // Once the money is known, the payment page leads to the result.
  await page.goto(`/checkout?payment=${orderId}&method=vnpay`);
  await expect(page.getByRole("heading", { name: "Đơn hàng đã được xác nhận" })).toBeVisible();
});

shop("a restored checkout keeps VNPay, also after a lost answer", async ({ page }) => {
  await toFulfilment(page);
  const vnpay = page.getByRole("radio", { name: /^VNPay/ });
  await vnpay.check();
  await page.reload();
  await expect(vnpay).toBeChecked();
  await review(page);

  let order = "";
  await page.route("**/api/orders", async (route) => {
    order ||= (await (await route.fetch()).json()).order_id;
    await route.abort();
  });
  const pay = page.getByRole("button", { name: "Tiếp tục đến VNPay" });
  await pay.click();
  await expect(page.getByRole("alert")).toBeVisible();
  expect(order).toMatch(/^[0-9a-f-]{36}$/);
  await page.unroute("**/api/orders");
  // The order exists, so the way back must lead to VNPay and not to the card form.
  await page.reload();
  await pay.click();
  await expect(page).toHaveURL(`/checkout?payment=${order}&method=vnpay`);
  await expect(page.getByRole("heading", { name: "Thanh toán qua VNPay" })).toBeVisible();
});

shop("shows a cancelled VNPay payment in English, in VND, and keeps the cart", async ({ page }) => {
  await toFulfilment(page);
  await page.getByRole("combobox", { name: "Ngôn ngữ" }).selectOption({ label: "English · USD" });
  await page.getByRole("group", { name: "Payment method" }).getByRole("radio", { name: /^VNPay/ }).check();
  await expect(page.getByText("prices are shown in VND")).toBeVisible();
  await review(page, "Pickup time", "Review order");
  await expect(page.locator(".checkout-totals")).toContainText("₫");
  await expect(page.locator(".checkout-totals")).not.toContainText("$");
  await page.getByRole("button", { name: "Continue to VNPay" }).click();
  await expect(page.getByRole("heading", { name: "Pay with VNPay" })).toBeFocused();
  const link = await openGateway(page, "Open VNPay");
  expect(link.vnp_Locale).toBe("en");
  const cancelled = answer(link, "24", "02");
  expect(await (await page.request.get(`/api/webhooks/vnpay?${cancelled}`)).json()).toMatchObject({ RspCode: "00" });
  // This port, where the browser remembers the language.
  await page.goto(`${new URL(link.vnp_ReturnUrl).pathname}?${cancelled}`);
  await expect(page.getByRole("heading", { name: "Order closed" })).toBeVisible();
  await expect(page.getByText("The VNPay payment was not completed or has expired")).toBeVisible();
  await expect(page.getByText(/refund/i)).toHaveCount(0);
  await page.getByRole("link", { name: "Open cart" }).click();
  await expect(page.getByText("Wahoo").first()).toBeVisible();
});

const tooMuch = (others: string[]) => ({
  status: 409,
  json: { detail: { code: "charge_above_maximum", revision: 1, payment_method: "card", limit_minor: 99_999_999, currency: "VND", other_methods: others } },
});

shop("says that a card cannot take the amount and that VNPay can", async ({ page }) => {
  await toFulfilment(page);
  await page.route("**/api/quotes/preview", (route) => route.fulfill(tooMuch(["vnpay", "cash_pickup"])), { times: 1 });
  await page.getByRole("button", { name: "Kiểm tra đơn", exact: true }).click();
  const reason = page.getByRole("alert");
  await expect(reason).toHaveText(/^Thẻ quốc tế chỉ thanh toán được tối đa 99\.999\.999\s₫ mỗi đơn, thấp hơn tổng tiền của đơn này\. Đơn này thanh toán được qua VNPay\. Hãy chọn VNPay\.$/);
  const card = page.getByRole("radio", { name: "Thẻ quốc tế" });
  await expect(card).toBeDisabled();
  await expect(card).toHaveAccessibleDescription(/tối đa 99\.999\.999/);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
  await page.getByRole("radio", { name: /^VNPay/ }).check();
  await expect(card).toBeDisabled();
  await review(page);
  await expect(page.getByRole("button", { name: "Tiếp tục đến VNPay" })).toBeEnabled();
});

shop("names cash at a store when VNPay is off, in English", async ({ page }) => {
  await page.route("**/api/checkout/payment-methods", (route) => route.fulfill({ json: { vnpay: false } }));
  await toFulfilment(page);
  await page.getByRole("combobox", { name: "Ngôn ngữ" }).selectOption({ label: "English · USD" });
  await page.route("**/api/quotes/preview", (route) => route.fulfill(tooMuch(["cash_pickup"])), { times: 1 });
  await page.getByRole("button", { name: "Review order", exact: true }).click();
  await expect(page.getByRole("alert")).toHaveText(/^International card can take at most ₫99,999,999 per order.* You can pay cash for this order at a store\. Contact the store to order\.$/);
});

shop("says what happens to money that did not settle a closed order", async ({ page }) => {
  await toFulfilment(page);
  await page.getByRole("radio", { name: /^VNPay/ }).check();
  await review(page);
  await page.getByRole("button", { name: "Tiếp tục đến VNPay" }).click();
  const link = await openGateway(page, "Mở trang VNPay");
  const notify = async (response: string, status: string, code: string, changes = {}) =>
    expect(await (await page.request.get(`/api/webhooks/vnpay?${answer({ ...link, ...changes }, response, status)}`)).json()).toMatchObject({ RspCode: code });
  const result = new URL(link.vnp_ReturnUrl).pathname;
  await notify("24", "02", "00");
  await notify("00", "00", "04", { vnp_Amount: "1000000" });
  await page.goto(result);
  await expect(page.getByText(/^VNPay báo một khoản tiền mà cửa hàng cần kiểm tra\. Đừng thanh toán lại\./)).toBeVisible();
  await expect(page.getByText(/hoàn lại|hoàn tiền/i)).toHaveCount(0);
  // The full amount arrives late as well: now a refund exists, and the page shows it.
  const path = `/api${result.replace("/result", "")}`;
  const order = await (await page.request.get(path)).json();
  expect(order.payment_check).toBe("review");
  await page.route(`**${path}`, (route) => route.fulfill({
    json: { ...order, payment_check: "opened", refunds: [{ amount_minor: order.total_minor, status: "due", includes_delivery_fee: false }] },
  }));
  await page.reload();
  await expect(page.getByText(/hoàn lại khoản tiền đó/)).toBeVisible();
  await expect(page.getByText(/Chờ hoàn tiền — chưa hoàn/)).toBeVisible();
});

shop("does not let two refused methods take turns", async ({ page }) => {
  await toFulfilment(page);
  const refuse = (method: string) => page.route("**/api/quotes/preview", (route) => route.fulfill({
    status: 409, json: { detail: { code: "charge_below_minimum", revision: 1, payment_method: method, limit_minor: 10_000, currency: "VND", other_methods: [] } },
  }), { times: 1 });
  const next = page.getByRole("button", { name: "Kiểm tra đơn", exact: true });
  await refuse("card");
  await next.click();
  await expect(next).toBeDisabled();
  await refuse("vnpay");
  await page.getByRole("radio", { name: /^VNPay/ }).check();
  await next.click();
  await expect(page.getByRole("alert")).toHaveCount(2);
  for (const radio of await page.getByRole("radio").all()) await expect(radio).toBeDisabled();
  await expect(next).toBeDisabled();
});

shop("offers VNPay after a failed first question about payment methods", async ({ page }) => {
  await page.route("**/api/checkout/payment-methods", (route) => route.abort(), { times: 1 });
  await toFulfilment(page);
  await expect(page.getByRole("radio", { name: /^VNPay/ })).toBeVisible({ timeout: 10_000 });
});

shop("hides VNPay when the server has no VNPay settings", async ({ page }) => {
  await page.route("**/api/checkout/payment-methods", (route) => route.fulfill({ json: { vnpay: false } }));
  const asked = page.waitForResponse("**/api/checkout/payment-methods");
  await toFulfilment(page);
  await asked;
  await expect(page.getByRole("radio")).toHaveCount(0);
});
