import { expect, test, type Browser, type Page } from "@playwright/test";
import { painted } from "./painted";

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
  if (process.env.TORI_SCREEN_DIR) {
    await painted(page);
    await page.screenshot({ path: `${process.env.TORI_SCREEN_DIR}/${name}-${size}.png`, fullPage: true });
  }
}

test("an administrator sets a point offer, one customer sees why, turns it off and takes it", async ({ page, browser, baseURL }, info) => {
  const origin = { origin: baseURL! };
  const size = info.project.name;
  await page.addInitScript(() => { if (!localStorage.getItem("tori-locale")) localStorage.setItem("tori-locale", "vi"); });
  await page.emulateMedia({ reducedMotion: "reduce", colorScheme: size === "phone" ? "dark" : "light" });
  const open = (locale: string, path: string) => page.evaluate((value) => localStorage.setItem("tori-locale", value), locale).then(() => page.goto(path));

  const admin = await signedIn(browser, baseURL!, "delivery-admin@example.test");
  const rules = await (await admin.request.get("/api/admin/reward-rules")).json();
  const on = await admin.request.post("/api/admin/reward-rules", { headers: origin, data: {
    revision: rules[0]?.revision ?? 0, earn_vnd: 1000, redeem_vnd: 10, min_points: 500, max_percent: 10, max_vnd: 500000, expires_days: 365,
  } });
  expect(on.ok(), await on.text()).toBe(true);
  try {
    await page.context().addCookies(await admin.cookies());
    await page.goto("/admin/rewards");
    await page.getByRole("heading", { name: "Ưu đãi điểm cho từng khách" }).scrollIntoViewIfNeeded();
    await page.locator("summary", { hasText: "Thêm ưu đãi" }).click();
    const form = page.getByRole("form", { name: "Thêm ưu đãi" });
    await form.getByLabel("Dịch vụ").selectOption("ride-ready");
    await form.getByLabel("Điểm tặng mỗi khách").fill("300");
    await form.getByLabel("Tổng ngân sách điểm").fill("200");
    await form.getByRole("button", { name: "Thêm ưu đãi" }).click();
    await expect(form.getByText("Chưa lưu: hãy kiểm tra ngày, và ngân sách phải đủ cho ít nhất một khách.")).toBeVisible();
    await form.getByLabel("Tổng ngân sách điểm").fill("900");
    await form.getByLabel("Đang bật").focus();
    await page.keyboard.press("Tab");
    await expect(form.getByRole("button", { name: "Thêm ưu đãi" })).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(page.getByText("Đã dùng 0 trên 900 điểm")).toBeVisible();
    await check(page, "offers-admin-vi", size);
    await open("en", "/admin/rewards");
    await expect(page.getByText("0 of 900 points used", { exact: true })).toBeVisible();
    // An offer for a service that was switched off keeps its service in the form.
    await page.route("**/api/admin/services", async (route) => {
      const services = await (await route.fetch()).json();
      await route.fulfill({ json: services.map((row: { code: string }) => row.code === "ride-ready" ? { ...row, active: false } : row) });
    });
    await page.reload();
    await expect(page.getByText("This service is switched off, so customers do not see the offer.").first()).toBeVisible();
    await page.locator("summary", { hasText: /^Edit offer/ }).first().click();
    await page.locator("summary", { hasText: "Add offer" }).click();
    await expect(page.getByRole("form", { name: /^Edit offer/ }).first().locator("select[name=service_code]")).toHaveValue("ride-ready");
    expect(await page.getByRole("form", { name: "Add offer" }).locator("select[name=service_code] option").evaluateAll((options) => options.map((option) => (option as HTMLOptionElement).value))).not.toContain("ride-ready");
    await page.unroute("**/api/admin/services");
    await page.reload();
    await expect(page.getByText("0 of 900 points used", { exact: true }).first()).toBeVisible();
    await check(page, "offers-admin-en", size);

    await page.context().clearCookies();
    const customer = await signedIn(browser, baseURL!, `offers-${size}@example.test`);
    await page.context().addCookies(await customer.cookies());
    await open("vi", "/account");
    const mine = page.getByRole("region", { name: "Ưu đãi dành cho bạn" });
    // Off until the customer asks, and then the keyboard alone turns it on.
    const choice = page.getByRole("switch", { name: "Cho tôi xem ưu đãi điểm cá nhân" });
    const preferences = page.getByText("Tùy chọn cá nhân", { exact: true });
    await preferences.press("Enter");
    await expect(choice).not.toBeChecked();
    await expect(mine).toHaveCount(0);
    await choice.press("Space");
    await expect(mine.getByText(/^Lý do: xe của bạn vào xưởng lần gần nhất ngày /)).toBeVisible();
    await expect(mine.getByText(/thêm 300 điểm/)).toBeVisible();
    await check(page, "offers-account-vi", size);
    // The keyboard alone turns offers off and on again, without losing its place.
    await choice.press("Space");
    await expect(choice).not.toBeChecked();
    await expect(mine).toHaveCount(0);
    await expect(choice).toBeFocused();
    await page.reload();
    await preferences.press("Enter");
    await expect(choice).not.toBeChecked();
    await expect(mine).toHaveCount(0);
    await choice.press("Space");
    await expect(mine.getByText(/thêm 300 điểm/)).toBeVisible();
    await open("vi", "/privacy");
    await expect(page.getByText(/^Ưu đãi điểm cá nhân: .*ngày bạn đặt đơn, nhận xe và đưa xe vào xưởng.*nút tắt/)).toBeVisible();
    await open("en", "/privacy");
    await expect(page.getByText(/^Personal point offers: .*dates of your orders.*workshop visits.*turn offers off/)).toBeVisible();
    await open("en", "/account");
    await expect(page.getByRole("region", { name: "An offer for you" }).getByText(/^Why you see this: your bike was last in our workshop on /)).toBeVisible();
    await check(page, "offers-account-en", size);

    const { stores } = await (await page.request.get("/api/services")).json();
    const store = stores.find((row: { name_en: string }) => row.name_en.includes("Ho Chi Minh")).id;
    const start = new Date(Date.now() + 3 * 86400_000).toLocaleDateString("en-CA", { timeZone: "Asia/Ho_Chi_Minh" });
    const cart = await (await page.request.get("/api/cart")).json();
    const added = await page.request.post("/api/cart/services", { headers: origin, data: {
      checkout_id: cart.checkout_id, revision: cart.revision, service: "ride-ready", store_id: store, starts_at: `${start}T${size === "phone" ? "13" : "09"}:00:00+07:00`,
    } });
    expect(added.ok(), await added.text()).toBe(true);
    await open("vi", "/checkout");
    await page.getByRole("textbox", { name: "Họ và tên" }).fill("Offer Buyer");
    await page.getByRole("textbox", { name: "Email" }).fill("buyer@example.test");
    await page.getByRole("textbox", { name: "Điện thoại" }).fill("0900000000");
    await page.getByRole("button", { name: "Tiếp tục", exact: true }).click();
    const quoted = page.waitForResponse((response) => response.url().endsWith("/api/quotes"));
    await page.getByRole("button", { name: "Kiểm tra đơn", exact: true }).click();
    const quote = await (await quoted).json();
    await expect(page.getByText("Điểm thêm từ ưu đãi")).toBeVisible();
    await check(page, "offers-review-vi", size);

    const placed = await page.request.post("/api/orders", {
      headers: { ...origin, "Idempotency-Key": `offers-${size}` },
      data: { checkout_id: quote.checkout_id, revision: quote.cart_revision, quote_id: quote.quote_id, name: "Offer Buyer", email: "buyer@example.test", phone: "0900000000" },
    });
    expect(placed.status(), await placed.text()).toBe(201);
    const order = (await placed.json()).order_id;
    expect((await page.request.post(`/api/e2e/orders/${order}/capture`, { headers: origin })).ok()).toBe(true);
    await open("en", `/orders/${order}`);
    await expect(page.getByText("Extra points from your offer")).toBeVisible();
    await check(page, "offers-order-en", size);
    const [visit] = (await (await page.request.get(`/api/orders/${order}`)).json()).workshop;
    for (const [action, revision] of [["check-in", 2], ["complete", 3]] as const) {
      const done = await admin.request.post(`/api/admin/bookings/${visit.id}/${action}`, { headers: origin, data: { revision } });
      expect(done.ok(), await done.text()).toBe(true);
    }
    await open("vi", "/account");
    await expect(page.getByText("Điểm từ ưu đãi cá nhân: +300")).toBeVisible();
    await expect(mine.getByText("Hiện chưa có ưu đãi nào cho bạn.")).toBeVisible();
    await customer.close();
  } finally {
    for (const { id, used_points, ...offer } of await (await admin.request.get("/api/admin/point-offers")).json()) {
      expect(used_points).toBeLessThanOrEqual(offer.budget_points);
      await admin.request.put(`/api/admin/point-offers/${id}`, { headers: origin, data: { ...offer, active: false } });
    }
    const [{ revision }] = await (await admin.request.get("/api/admin/reward-rules")).json();
    await admin.request.post("/api/admin/reward-rules", { headers: origin, data: { revision } });
    await admin.close();
  }
});

for (const locale of ["vi", "en"]) test(`an offer for a paid service names the free one of another bike, in ${locale}`, async ({ page, baseURL }, info) => {
  const vi = locale === "vi";
  const order = "e0af9251-d199-4575-b2ca-59a20ae39ab2";
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  const login = await page.request.post("/api/auth/login", { headers: { origin: baseURL! }, data: { email: `rewards-${info.project.name}@example.test`, password: "aftercare-fixture" } });
  expect(login.ok(), await login.text()).toBe(true);
  await page.route("**/api/me/rewards", (route) => route.fulfill({ json: { balance: 0, waiting: [], next_expiry: null, entries: [], terms: { earn_vnd: 1000, redeem_vnd: 10, min_points: 500, max_percent: 10, max_vnd: 500000, expires_days: 365 } } }));
  await page.route("**/api/me/offers", (route) => route.fulfill({ json: { enabled: true, available: true, free_visit_order: order, offer: {
    id: 1, points: 300, rule: "service_due", reason: "service", since: "2026-10-13T05:00:00Z", ends_at: "2027-01-31T16:59:59Z", service_code: "ride-ready", service_vi: "Sẵn sàng đạp xe", service_en: "Ride ready", min_vnd: null,
  } } }));
  await page.goto("/account");
  const offer = page.getByRole("region", { name: vi ? "Ưu đãi dành cho bạn" : "An offer for you" });
  await expect(offer).toContainText(vi ? "Đây là dịch vụ có trả tiền. Một xe khác của bạn còn lượt bảo dưỡng năm đầu miễn phí" : "This is a paid service. Another bike of yours still has its free first-year service");
  await expect(offer.getByRole("link", { name: vi ? "đặt lượt miễn phí" : "book the free one" })).toHaveAttribute("href", `/orders/${order}`);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});
