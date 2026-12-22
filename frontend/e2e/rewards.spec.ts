import { expect, test, type Browser, type Page } from "@playwright/test";

const sku = "TORI-WAHOO-RPM-CADENCE-SENSOR-1";

async function signedIn(browser: Browser, baseURL: string, email: string) {
  const context = await browser.newContext({ baseURL });
  const login = await context.request.post("/api/auth/login", {
    headers: { origin: baseURL }, data: { email, password: "aftercare-fixture" },
  });
  expect(login.ok(), await login.text()).toBe(true);
  return context;
}

async function check(page: Page, name: string, size: string) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  if (process.env.TORI_SCREEN_DIR) await page.screenshot({ path: `${process.env.TORI_SCREEN_DIR}/${name}-${size}.png`, fullPage: true });
}

test("an administrator turns rewards on, a customer spends and earns points", async ({ page, browser, baseURL }, info) => {
  const origin = { origin: baseURL! };
  const size = info.project.name;
  // This build has no card key, and the order below is placed as a card order.
  await page.route("**/api/checkout/payment-methods", (route) => route.fulfill({ json: { vnpay: false } }));
  await page.addInitScript(() => { if (!localStorage.getItem("tori-locale")) localStorage.setItem("tori-locale", "vi"); });
  await page.emulateMedia({ reducedMotion: "reduce", colorScheme: size === "phone" ? "dark" : "light" });
  const english = (path: string) => page.evaluate(() => localStorage.setItem("tori-locale", "en")).then(() => page.goto(path));
  const vietnamese = (path: string) => page.evaluate(() => localStorage.setItem("tori-locale", "vi")).then(() => page.goto(path));

  const admin = await signedIn(browser, baseURL!, "delivery-admin@example.test");
  await page.context().addCookies(await admin.cookies());
  await page.goto("/admin/rewards");
  await expect(page.getByText("Đang tắt", { exact: true })).toBeVisible();
  // The launch terms are filled in, and stay off until this button is used.
  await expect(page.getByLabel("Số tiền đã trả để tích 1 điểm (đồng)")).toHaveValue("1000");
  await expect(page.getByLabel("Giảm tối đa mỗi đơn (đồng)")).toHaveValue("500000");
  // A typo that would give everything back is refused.
  await page.getByLabel("Số tiền đã trả để tích 1 điểm (đồng)").fill("10");
  await page.getByRole("button", { name: "Bật điểm thưởng" }).click();
  await expect(page.getByText("Chưa lưu: mức ưu đãi quá cao.")).toBeVisible();
  await expect(page.getByText("Đang tắt", { exact: true })).toBeVisible();
  await page.getByLabel("Số tiền đã trả để tích 1 điểm (đồng)").fill("1000");
  await page.getByLabel("Số ngày điểm có hạn").focus();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("button", { name: "Bật điểm thưởng" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByText("Đang bật", { exact: true })).toBeVisible();
  await check(page, "rewards-admin-vi", size);
  await english("/admin/rewards");
  await expect(page.getByText("Enabled", { exact: true })).toBeVisible();
  await check(page, "rewards-admin-en", size);

  try {
    await page.context().clearCookies();
    const customer = await signedIn(browser, baseURL!, `rewards-${size}@example.test`);
    await page.context().addCookies(await customer.cookies());
    await vietnamese("/account");
    await expect(page.getByText("Số dư: 20.000")).toBeVisible();
    await expect(page.getByText("Tích điểm từ đơn hàng: +20.000")).toBeVisible();
    await expect(page.getByText(/^12\.990 điểm đang chờ, dùng được từ \d+\/\d+$/)).toBeVisible();
    await check(page, "rewards-account-vi", size);

    const cart = await (await page.request.get("/api/cart")).json();
    const line = await page.request.put(`/api/cart/lines/${sku}`, {
      headers: origin, data: { checkout_id: cart.checkout_id, revision: cart.revision, quantity: 1 },
    });
    expect(line.ok(), await line.text()).toBe(true);
    const price: number = (await line.json()).lines[0].unit_vnd;
    const most = Math.floor(Math.floor(price / 10) / 10);
    expect(most).toBeGreaterThan(500);

    await english("/checkout");
    await page.getByRole("textbox", { name: "Name" }).fill("Rewards Buyer");
    await page.getByRole("textbox", { name: "Email" }).fill("buyer@example.test");
    await page.getByRole("textbox", { name: "Phone" }).fill("0900000000");
    await page.getByRole("button", { name: "Continue", exact: true }).click();
    await expect(page.getByText(/^12,990 points waiting, usable from [A-Z][a-z]{2} \d+$/)).toBeVisible();
    // Waiting points are not offered: the balance holds only what can be spent.
    await expect(page.getByText("Available points: 20,000")).toBeVisible();
    await check(page, "rewards-checkout-en", size);
    await vietnamese("/checkout");
    await page.getByRole("textbox", { name: "Họ và tên" }).fill("Rewards Buyer");
    await page.getByRole("textbox", { name: "Email" }).fill("buyer@example.test");
    await page.getByRole("textbox", { name: "Điện thoại" }).fill("0900000000");
    await page.getByRole("button", { name: "Tiếp tục", exact: true }).click();
    await page.getByRole("combobox", { name: "Cửa hàng", exact: true }).selectOption({ label: "Thành phố Hồ Chí Minh" });
    const points = page.getByLabel("Điểm muốn dùng");
    await page.getByRole("button", { name: "Có mã giảm giá?" }).click();
    const code = page.getByRole("textbox", { name: "Mã giảm giá" });
    await code.fill("E2E-FREE");
    await expect(points).toBeDisabled();
    await code.fill("");
    await points.fill(String(most));
    await expect(code).toBeDisabled();
    // The points stay after a reload, and more than this order can use is refused beside the field.
    await page.reload();
    await expect(points).toHaveValue(String(most));
    await expect(page.getByRole("button", { name: "Có mã giảm giá?" })).toBeDisabled();
    await points.fill(String(most + 1));
    await page.getByRole("button", { name: "Kiểm tra đơn", exact: true }).click();
    await expect(points).toBeFocused();
    await expect(points).toHaveAccessibleDescription("Hãy nhập số điểm trong mức được dùng cho đơn này, hoặc để trống.");
    await points.fill(String(most));
    await expect(page.getByText(`Đơn này dùng được tối đa: ${most.toLocaleString("vi-VN")}`)).toBeVisible();
    await expect(page.getByText(/^12\.990 điểm đang chờ, dùng được từ/)).toBeVisible();
    await check(page, "rewards-checkout-vi", size);
    const review = page.getByRole("button", { name: "Kiểm tra đơn", exact: true });
    await review.click();
    await page.getByRole("combobox", { name: "Giờ nhận hàng" }).selectOption({ index: 1 });
    const quoted = page.waitForResponse((response) => response.url().endsWith("/api/quotes"));
    await review.click();
    const quote = await (await quoted).json();
    expect(quote.total_minor).toBe(price - most * 10);
    await expect(page.getByText("Giảm từ điểm thưởng")).toBeVisible();
    await check(page, "rewards-review-vi", size);

    const placed = await page.request.post("/api/orders", {
      headers: { ...origin, "Idempotency-Key": `rewards-${size}` },
      data: { checkout_id: quote.checkout_id, revision: quote.cart_revision, quote_id: quote.quote_id, name: "Rewards Buyer", email: "buyer@example.test", phone: "0900000000" },
    });
    expect(placed.status(), await placed.text()).toBe(201);
    const order = (await placed.json()).order_id;
    expect((await page.request.post(`/api/e2e/orders/${order}/capture`, { headers: origin })).ok()).toBe(true);
    const collected = await admin.request.post(`/api/admin/orders/${order}/collect`, { headers: origin });
    expect(collected.ok(), await collected.text()).toBe(true);
    await english(`/orders/${order}`);
    await expect(page.getByText(`Points discount (${most.toLocaleString("en-US")})`)).toBeVisible();
    await check(page, "rewards-order-en", size);
    await page.goto("/account");
    const earned = Math.floor(quote.total_minor / 1000);
    await expect(page.getByText(`Balance: ${(20_000 - most).toLocaleString("en-US")}`)).toBeVisible();
    await expect(page.getByText(new RegExp(`^${earned.toLocaleString("en-US")} points waiting, usable from`))).toBeVisible();
    await expect(page.getByText(`Used on an order: −${most.toLocaleString("en-US")}`)).toBeVisible();
    await check(page, "rewards-account-en", size);
    await customer.close();
  } finally {
    await page.context().clearCookies();
    await page.context().addCookies(await admin.cookies());
    await english("/admin/rewards");
    await page.getByRole("button", { name: "Turn off rewards" }).click();
    await expect(page.getByText("Disabled", { exact: true })).toBeVisible();
    await admin.close();
  }
});
