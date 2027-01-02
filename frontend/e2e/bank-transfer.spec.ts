import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";
import { createHmac } from "node:crypto";
import { setLanguage } from "./preferences";

const secret = "e2e-only-webhook-secret";
const origin = (page: Page) => ({ Origin: new URL(page.url()).origin });
const bank = async (page: Page, state: "on" | "off") => expect((await page.request.post(`/api/e2e/bank/${state}`, { headers: origin(page) })).ok()).toBe(true);

test.beforeEach(async ({ page, isMobile }) => {
  await page.emulateMedia({ reducedMotion: "reduce", colorScheme: isMobile ? "dark" : "light" });
});
test.afterEach(async ({ page }) => bank(page, "off"));

async function accessible(page: Page, name: string) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  await page.screenshot({ path: test.info().outputPath(`${name}.png`), fullPage: true });
}

let sent = Date.now();
/** What SePay sends when money comes in, signed as its documentation says. */
async function transfer(page: Page, content: string, amount: number) {
  const body = JSON.stringify({ id: ++sent, gateway: "MBBank", transactionDate: "2026-12-25 10:30:00", accountNumber: "SBSEPAYE2E000000001", subAccount: null, code: null, content, transferType: "in", description: "", transferAmount: amount, accumulated: 0, referenceCode: `SB${sent}` });
  const stamp = String(Math.floor(Date.now() / 1000));
  const answer = await page.request.post("/api/webhooks/sepay", {
    headers: { "Content-Type": "application/json", "X-SePay-Timestamp": stamp, "X-SePay-Signature": `sha256=${createHmac("sha256", secret).update(`${stamp}.${body}`).digest("hex")}` },
    data: Buffer.from(body),
  });
  expect(await answer.json()).toEqual({ success: true });
}

/** A guest's cart up to the review step, in Vietnamese; the way to pay is there because the settings are. */
async function review(page: Page) {
  await page.goto("/");
  await bank(page, "on");
  const cart = await (await page.request.get("/api/cart")).json();
  const line = await page.request.put("/api/cart/lines/TORI-WAHOO-RPM-CADENCE-SENSOR-1", { headers: origin(page), data: { checkout_id: cart.checkout_id, revision: cart.revision, quantity: 1 } });
  expect(line.ok(), await line.text()).toBe(true);
  await page.goto("/checkout");
  await page.getByRole("textbox", { name: "Họ và tên" }).fill("Bank Buyer");
  await page.getByRole("textbox", { name: "Email" }).fill("bank-buyer@example.test");
  await page.getByRole("textbox", { name: "Điện thoại" }).fill("0900000044");
  await page.getByRole("button", { name: "Tiếp tục", exact: true }).click();
  await page.getByRole("combobox", { name: "Cửa hàng", exact: true }).selectOption({ label: "Thành phố Hồ Chí Minh" });
  await page.getByRole("button", { name: "Kiểm tra đơn", exact: true }).click();
  await page.getByRole("combobox", { name: "Giờ nhận hàng" }).selectOption({ index: 1 });
  await page.getByRole("button", { name: "Kiểm tra đơn", exact: true }).click();
}

for (const locale of ["vi", "en"] as const) test(`a guest pays by bank transfer and the page notices the money (${locale})`, async ({ page }) => {
  const vi = locale === "vi";
  await review(page);
  const choice = page.getByRole("radio", { name: /Chuyển khoản/ });
  await expect(page.getByRole("radio", { name: "Trả bằng thẻ ngay bây giờ" })).toBeChecked();
  await choice.focus();
  await page.keyboard.press("Space");
  await expect(choice).toBeChecked();
  if (!vi) await setLanguage(page, "en");
  await accessible(page, `choice-${locale}`);
  await page.getByRole("button", { name: vi ? "Đặt hàng và xem mã QR" : "Place order and show the QR code" }).click();
  await expect(page).toHaveURL(/\/orders\/[^/]+\/result$/);
  const id = page.url().split("/").at(-2)!;
  const order = await (await page.request.get(`/api/orders/${id}`)).json();
  const pay = page.getByRole("region", { name: vi ? "Chuyển khoản để thanh toán" : "Pay by bank transfer" });
  await expect(pay.getByRole("img", { name: vi ? /Mã VietQR/ : /VietQR code/ })).toBeVisible();
  await expect(pay).toContainText(vi ? "Đừng chuyển tiền thật" : "Do not send real money");
  for (const words of ["Test Bank", "SBSEPAYE2E000000001", "TORI TEST", order.bank.content]) await expect(pay).toContainText(words);
  await expect(page.getByRole("link", { name: vi ? "Tiếp tục thanh toán bằng thẻ" : "Resume card payment" })).toHaveCount(0);
  await accessible(page, `pay-${locale}`);

  await transfer(page, order.bank.content, order.total_minor - 1000);
  await expect(pay).toContainText(vi ? "không đúng số tiền" : "not the right amount", { timeout: 15_000 });
  await accessible(page, `wrong-amount-${locale}`);
  await transfer(page, `MBVCB ${order.bank.content} CT`, order.total_minor);
  await expect(page.getByRole("heading", { level: 1, name: vi ? "Đơn hàng đã được xác nhận" : "Order confirmed" })).toBeVisible({ timeout: 15_000 });
  await expect(pay).toContainText(vi ? "Đã nhận đủ tiền" : "Payment received");
  await expect(pay.getByRole("img")).toHaveCount(0);
  await accessible(page, `paid-${locale}`);
});

test("the card page sends a bank order to its code", async ({ page }) => {
  await review(page);
  await page.getByRole("radio", { name: /Chuyển khoản/ }).click();
  await page.getByRole("button", { name: "Đặt hàng và xem mã QR" }).click();
  await expect(page).toHaveURL(/\/result$/);
  const id = page.url().split("/").at(-2)!;
  await page.goto(`/orders/${id}`);
  await expect(page.getByText("Chưa trả", { exact: true })).toBeVisible();
  await expect(page.getByRole("region", { name: "Chuyển khoản để thanh toán" })).toBeVisible();
  await expect(page.getByRole("main")).not.toContainText("thanh toán bằng thẻ");
  await page.goto(`/checkout?payment=${id}`);
  await expect(page).toHaveURL(new RegExp(`/orders/${id}/result$`));
});

test("with cards off a guest can still pay by bank transfer and is not told to sign in", async ({ page }) => {
  await page.route("**/api/checkout/payment-methods", async (route) => {
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...await response.json(), card: false } });
  });
  await review(page);
  const choice = page.getByRole("radio", { name: /Chuyển khoản/ });
  await expect(choice).toBeVisible();
  await expect(page.getByRole("radio", { name: "Trả bằng thẻ ngay bây giờ" })).toHaveCount(0);
  await expect(page.getByText("Để mua hàng, hãy đăng nhập")).toHaveCount(0);
  await accessible(page, "choice-card-off");
  await choice.click();
  await page.getByRole("button", { name: "Đặt hàng và xem mã QR" }).click();
  await expect(page).toHaveURL(/\/orders\/[^/]+\/result$/);
});

test("the choice is not there while the settings are absent", async ({ page }) => {
  await review(page);
  await expect(page.getByRole("radio", { name: /Chuyển khoản/ })).toBeVisible();
  await bank(page, "off");
  // Switched off after the page was read: nothing is placed and the customer reads why.
  await page.getByRole("radio", { name: /Chuyển khoản/ }).click();
  await expect(page.getByRole("alert").filter({ hasText: "Hiện không trả bằng chuyển khoản được" })).toBeVisible();
  await expect(page.getByRole("radio", { name: /Chuyển khoản/ })).toHaveCount(0);
});

for (const [locale, words] of [
  ["vi", { title: "Tiền chuyển khoản chưa rõ của đơn nào", returned: "Đã trả lại người chuyển", sure: "Đã trả lại 20.000 ₫ cho người chuyển?", none: "Không có khoản nào chưa rõ.", hand: "Chuyển khoản sai số tiền", send: "Gửi lại qua Stripe" }],
  ["en", { title: "Bank transfers that name no order", returned: "Sent back to the payer", sure: "Did you send ₫20,000 back to the payer?", none: "Every transfer is accounted for.", hand: "The transfer was not the right amount", send: "Send again with Stripe" }],
] as const) test(`an administrator closes a transfer that names no order (${locale})`, async ({ page }) => {
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
  await page.route((url) => url.pathname === "/api/admin/refunds", (route) => route.fulfill({ json: [{ id: "a0000000-0000-4000-8000-000000000001", order_id: "b0000000-0000-4000-8000-000000000002", amount_minor: 15000, currency: "VND", reason: "bank_wrong_amount", can_settle: true, can_retry: false }] }));
  const rows = [{ id: "webhook:12", amount_minor: 20000, reference: "SB12", content: "tien hang", transferred_at: "2026-12-25T03:30:00Z" }];
  await page.route((url) => url.pathname === "/api/admin/bank-transfers", (route) => route.fulfill({ json: rows }));
  const closed: unknown[] = [];
  await page.route("**/api/admin/bank-transfers/*/close", (route) => { closed.push([decodeURIComponent(new URL(route.request().url()).pathname), route.request().postDataJSON()]); rows.splice(0); return route.fulfill({ status: 204 }); });
  await page.goto("/admin/refunds");
  await expect(page.getByText(words.hand)).toBeVisible();
  await expect(page.getByRole("button", { name: words.send })).toHaveCount(0);
  const section = page.getByRole("region", { name: words.title });
  await expect(section).toContainText("SB12");
  await expect(section).toContainText("tien hang");
  await accessible(page, `unmatched-${locale}`);
  await section.getByRole("button", { name: words.returned }).click();
  const dialog = page.getByRole("alertdialog", { name: words.sure });
  await dialog.getByRole("button", { name: words.returned }).click();
  await expect(section).toContainText(words.none);
  expect(closed).toEqual([["/api/admin/bank-transfers/webhook:12/close", { outcome: "returned" }]]);
});

test("while bank transfer is off no page speaks of it", async ({ page }) => {
  await page.goto("/");
  await bank(page, "off");
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  for (const path of ["/terms", "/returns", "/privacy"]) {
    // Terms and privacy use the payment methods setting. Returns has no conditional payment copy.
    const asked = path === "/returns" ? undefined : page.waitForResponse("**/api/checkout/payment-methods");
    await page.goto(path);
    if (asked) expect((await (await asked).json()).bank_transfer).toBe(false);
    await expect(page.getByRole("article")).toContainText("Stripe");
    await expect(page.getByRole("article")).not.toContainText(/bank transfer|VietQR|SePay/i);
  }
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
  await page.route((url) => url.pathname === "/api/admin/refunds", (route) => route.fulfill({ json: [] }));
  await page.route((url) => url.pathname === "/api/admin/bank-transfers", (route) => route.fulfill({ json: [] }));
  const listed = page.waitForResponse((answer) => new URL(answer.url()).pathname === "/api/admin/bank-transfers");
  await page.goto("/admin/refunds");
  await listed;
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(page.getByText("Bank transfers that name no order")).toHaveCount(0);
});

test("while bank transfer is on the terms and the privacy page explain it", async ({ page }) => {
  await page.goto("/");
  await bank(page, "on");
  await page.goto("/terms");
  await expect(page.getByRole("article")).toContainText("VietQR");
  await page.goto("/privacy");
  await expect(page.getByRole("article")).toContainText("SePay");
});
