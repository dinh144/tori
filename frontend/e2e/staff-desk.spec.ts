import { expect, test } from "@playwright/test";
import { painted } from "./painted";

const orderId = "fc9aa5b0-6da9-4daf-8a83-56dace17bf45";

for (const colorScheme of ["light", "dark"] as const) {
  test(`staff desk navigation and restrictions in ${colorScheme}`, async ({ page, baseURL }) => {
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    await page.route("**/*", async (route) => {
      const url = new URL(route.request().url());
      if (url.origin !== baseURL) return route.abort();
      const path = url.pathname;
      if (path === "/api/me") return route.fulfill({ json: { email: "staff@example.test", role: "staff" } });
      if (path === "/api/admin/orders") return route.fulfill({ json: [{ id: orderId, state: "kept", payment_reviews: ["dispute_open"] }] });
      if (path === `/api/admin/orders/${orderId}`) return route.fulfill({ json: { id: orderId, state: "kept", payment_reviews: ["refund_outcome_unknown"], operator_store_id: 1, shipments: [], transfers: [], units: [], pickup: null, returns: [] } });
      if (path === "/api/admin/desk-stores") return route.fulfill({ json: [{ id: 1, name_vi: "Hà Nội", name_en: "Hanoi" }] });
      if (path === "/api/admin/stock-balances/1") return route.fulfill({ json: { low_threshold: 0, items: [] } });
      if (path === "/api/admin/stock/1" || path.startsWith("/api/admin/pickup-calendar/1/")) return route.fulfill({ json: [] });
      if (path.startsWith("/api/admin/workshop-calendar/1/")) {
        const booking = { starts_at: "2030-01-03T03:00:00Z", ends_at: "2030-01-03T03:30:00Z", state: "booked", revision: 1 };
        return route.fulfill({ json: { revision: 1, intervals: [], bookings: [
          { ...booking, id: "assessment", order_id: null, name: "Kiểm tra xe" },
          { ...booking, id: "repair", order_id: null, name: "Sửa xe" },
          { ...booking, id: "paid", order_id: orderId, name: "Bảo dưỡng" },
        ] } });
      }
      return route.continue();
    });
    await page.goto("/admin");
    const fitsViewport = async () => expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(await page.evaluate(() => innerWidth));
    const order = page.getByRole("link", { name: new RegExp(orderId) });
    await expect(order).toContainText("Cần kiểm tra thanh toán: Khách đang khiếu nại khoản thanh toán");
    await order.focus();
    await order.press("Enter");
    await expect(page.getByRole("heading", { name: "Chi tiết đơn hàng" })).toBeVisible();
    await expect(page.getByText(orderId, { exact: false })).toBeVisible();
    await expect(page.getByRole("alert")).toHaveText("Cần kiểm tra thanh toán: Chưa rõ Stripe đã hoàn tiền hay chưa");
    await fitsViewport();
    const open = async (name: string) => {
      const menu = page.getByRole("button", { name: "Mở menu" });
      if (await menu.isVisible()) await menu.click();
      await page.getByRole("link", { name }).click();
    };
    await open("Kho hàng");
    await expect(page.getByRole("heading", { name: "Nhập lô mới" })).toBeVisible();
    await fitsViewport();
    await open("Lịch nhận hàng");
    await expect(page.getByText("Không có khung giờ.")).toBeVisible();
    await open("Lịch xưởng");
    await expect(page.getByRole("heading", { name: "Kiểm tra xe" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Sửa xe" })).toBeVisible();
    const orderLink = page.getByRole("link", { name: "Xem đơn hàng" });
    await expect(orderLink).toHaveCount(1);
    await expect(orderLink).toHaveAttribute("href", `/admin/orders/${orderId}`);
    const menu = page.getByRole("button", { name: "Mở menu" });
    if (await menu.isVisible()) await menu.click();
    await expect(page.getByRole("link", { name: "Doanh thu" })).toHaveCount(0);
    await expect(page.getByRole("link", { name: "Người dùng" })).toHaveCount(0);
    await page.goto("/admin/revenue");
    await expect(page.getByRole("heading", { name: "Bạn không có quyền truy cập" })).toBeVisible();
    await fitsViewport();
  });
}

for (const { locale, headline, refunds, reason } of [
  { locale: "vi", headline: "Đã hủy", reason: "Khoản hoàn tiền bị từ chối nhiều lần", refunds: ["14.790.000\u00a0₫ · Chưa xác nhận đã hoàn tiền", "50.000\u00a0₫ · Đã hoàn tiền · Bao gồm phí giao hàng"] },
  { locale: "en", headline: "cancelled", reason: "The refund was refused several times", refunds: ["₫14,790,000 · Refund not confirmed", "₫50,000 · Refunded · Includes delivery fee"] },
]) {
  test(`shows a cancelled order and its refunds to staff in ${locale}`, async ({ page }) => {
    const row = { id: orderId, state: "kept", cancelled: true, payment_reviews: ["refund_refused"] };
    await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
    await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
    await page.route("**/api/admin/desk-stores", (route) => route.fulfill({ json: [] }));
    await page.route((url) => url.pathname === "/api/admin/orders", (route) => route.fulfill({ json: [row] }));
    await page.route(`**/api/admin/orders/${orderId}`, (route) => route.fulfill({ json: {
      ...row, operator_store_id: null, shipments: [], transfers: [], units: [], pickup: null, returns: [], currency: "VND",
      refunds: [{ amount_minor: 14_790_000, status: "needs_review", includes_delivery_fee: false }, { amount_minor: 50_000, status: "succeeded", includes_delivery_fee: true }],
    } }));
    await page.goto("/admin/orders");
    const order = page.getByRole("link", { name: new RegExp(orderId) });
    await expect(order).toContainText(headline);
    await order.click();
    await expect(page.getByText(`${orderId} · ${headline}`)).toBeVisible();
    await expect(page.getByRole("alert")).toContainText(reason);
    await expect(page.getByRole("main").getByRole("listitem")).toHaveText(refunds);
    await expect(page.getByRole("note").getByRole("link")).toHaveAttribute("href", "/admin/refunds");
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
  });
}

test("searches and filters the order list on the server", async ({ page }) => {
  const asked: string[] = [];
  let stores = [{ id: 1, name_vi: "Hà Nội", name_en: "Hanoi" }, { id: 2, name_vi: "Huế", name_en: "Hue" }];
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
  await page.route("**/api/admin/desk-stores", (route) => route.fulfill({ json: stores }));
  await page.route((url) => url.pathname === "/api/admin/orders", (route) => {
    const query = new URL(route.request().url()).searchParams;
    asked.push(query.toString());
    const rows = query.get("q") ? [orderId] : Array.from({ length: 25 }, (_, index) => orderId.slice(0, -2) + String(index + 10));
    return route.fulfill({ json: query.get("q") === "nobody" ? [] : rows.map((id, index) => ({ id, state: "kept", payment_reviews: [], customer_name: index ? "Trần Thị Bình" : null })) });
  });
  await page.goto("/admin/orders");
  const rows = page.getByRole("main").getByRole("listitem");
  await expect(rows).toHaveCount(25);
  await expect(rows.nth(0)).toContainText("Khách chưa có tên");
  await expect(rows.nth(1)).toContainText("Trần Thị Bình");
  await page.getByRole("button", { name: "Trang sau" }).click();
  await expect.poll(() => asked.at(-1)).toBe("offset=25");
  const search = page.getByRole("searchbox", { name: "Tìm theo mã đơn, tên, điện thoại hoặc email" });
  await search.fill("  0901 234 567 ");
  await search.press("Enter");
  await expect(rows).toHaveCount(1);
  expect(asked.at(-1)).toBe("offset=0&q=0901+234+567");
  // Contact details stay out of the page address.
  expect(new URL(page.url()).search).toBe("");
  await page.getByRole("combobox", { name: "Trạng thái" }).selectOption({ label: "Đã xác nhận" });
  await expect.poll(() => asked.at(-1)).toBe("offset=0&q=0901+234+567&state=kept");
  await page.getByRole("combobox", { name: "Cửa hàng" }).selectOption({ label: "Huế" });
  await expect.poll(() => asked.at(-1)).toBe("offset=0&q=0901+234+567&state=kept&store_id=2");
  await search.fill("nobody");
  await page.getByRole("button", { name: "Tìm", exact: true }).click();
  await expect(page.getByText("Không có đơn hàng.")).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
  // A member of one store has no store to choose.
  stores = stores.slice(0, 1);
  await page.reload();
  await expect(rows).toHaveCount(25);
  await expect(page.getByRole("combobox", { name: "Trạng thái" })).toBeVisible();
  await expect(page.getByRole("combobox", { name: "Cửa hàng" })).toHaveCount(0);
});

test("staff see whether the customer already has an item", async ({ page }) => {
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "staff@example.test", role: "staff" } }));
  const unit = (id: string, disposition: string, shipment_id: string | null) => ({ id, sku: id, name: "Sahoo", size: null, finish: null, disposition, shipment_id, last_event_id: 0, owned_bike: null });
  await page.route("**/api/admin/orders/order", (route) => route.fulfill({ json: {
    id: "order", state: "kept", payment_reviews: [], operator_store_id: 1, transfers: [], returns: [],
    shipments: [{ id: "home", store_id: 1, status: "delivered", promised_on: "2030-01-03", tracking: "A" }, { id: "road", store_id: 1, status: "shipped", promised_on: "2030-01-04", tracking: "B" }],
    pickup: { store_id: 1, starts_at: "2030-01-03T01:00:00Z", state: "collected" },
    units: [unit("STORE", "active", null), unit("BACK", "quarantined", null), unit("HOME", "active", "home"), unit("ROAD", "active", "road")],
  } }));
  await page.goto("/admin/orders/order");
  await expect(page.getByRole("listitem").filter({ hasText: "Sahoo" })).toHaveText([/STORE · Đã nhận hàng/, /BACK · Đã cách ly/, /HOME · Đã giao/, /ROAD · Đang xử lý/]);
});

test("admin can open role and currency revenue screens", async ({ page }) => {
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
  await page.route("**/api/admin/desk-stores", (route) => route.fulfill({ json: [{ id: 1, name_vi: "Hà Nội", name_en: "Hanoi" }] }));
  await page.route((url) => url.pathname === "/api/admin/users", (route) => route.fulfill({ json: [{ id: orderId, email: "employee@example.test", role: "staff", store_id: 1, active: true }] }));
  await page.route("**/api/admin/revenue", (route) => route.fulfill({ json: [{ currency: "VND", captured_sales_minor: 120000, settled_sale_refunds_minor: 20000, net_minor: 100000 }] }));
  await page.goto("/admin/users");
  await expect(page.getByRole("button", { name: "Lưu vai trò" })).toBeVisible();
  const menu = page.getByRole("button", { name: "Mở menu" });
  if (await menu.isVisible()) await menu.click();
  await page.getByRole("link", { name: "Doanh thu" }).click();
  await expect(page.getByRole("heading", { name: "VND" })).toBeVisible();
  await expect(page.getByText("Doanh thu ròng")).toBeVisible();
});

test("staff announce a pickup order and its customer sees that it is ready", async ({ page, browser, baseURL }, info) => {
  const headers = { origin: baseURL! };
  const email = `reviewer-${info.project.name}@example.test`;
  const login = await page.request.post("/api/auth/login", { headers, data: { email, password: "aftercare-fixture" } });
  expect(login.status(), await login.text()).toBe(200);
  const stores = await (await page.request.get("/api/stores")).json() as { id: number; code: string }[];
  const store = stores.find((item) => item.code === "hcmc")!.id;
  const slots = await (await page.request.get(`/api/pickup-slots?store_id=${store}`)).json() as { id: number; available: number }[];
  const cart = await (await page.request.get("/api/cart")).json();
  const added = await page.request.put("/api/cart/lines/TORI-WAHOO-RPM-CADENCE-SENSOR-1", {
    headers, data: { checkout_id: cart.checkout_id, revision: cart.revision, quantity: 1 },
  });
  expect(added.status(), await added.text()).toBe(200);
  const { checkout_id, revision } = await added.json();
  const quote = await page.request.post("/api/quotes", {
    headers, data: { checkout_id, revision, locale: "vi", pickup_store_id: store, pickup_slot_id: slots.find((slot) => slot.available > 0)!.id, discount_codes: ["E2E-FREE"] },
  });
  expect(quote.status(), await quote.text()).toBe(201);
  const placed = await page.request.post("/api/orders", {
    headers: { ...headers, "Idempotency-Key": `ready-${info.testId}-${info.retry}-${info.repeatEachIndex}` },
    data: { checkout_id, revision, quote_id: (await quote.json()).quote_id, email, name: "Nguyễn Thị Ngọc Ánh", phone: "0900000000" },
  });
  expect(placed.status(), await placed.text()).toBe(201);
  const order = (await placed.json()).order_id as string;
  const pickup = page.getByRole("main").locator("p").filter({ hasText: /^(Đã đặt lịch|Sẵn sàng để nhận|Ready to collect) · / });
  await page.goto(`/orders/${order}`);
  await expect(pickup).toContainText("Đã đặt lịch");

  const { viewport, isMobile, hasTouch } = info.project.use;
  const context = await browser.newContext({ baseURL, viewport, isMobile, hasTouch });
  try {
    const desk = await context.newPage();
    const signedIn = await desk.request.post("/api/auth/login", { headers, data: { email: "aftercare-staff@example.test", password: "aftercare-fixture" } });
    expect(signedIn.status(), await signedIn.text()).toBe(200);
    await desk.goto("/admin/orders");
    const row = desk.getByRole("link", { name: new RegExp(order) });
    await expect(row).toContainText("Nguyễn Thị Ngọc Ánh");
    await painted(desk);
    await desk.screenshot({ path: info.outputPath("list.png") });
    await row.click();
    const ready = desk.getByRole("button", { name: "Báo sẵn sàng" });
    await ready.scrollIntoViewIfNeeded();
    await desk.screenshot({ path: info.outputPath("button.png") });
    // A refusal shows beside the button, which then works again.
    await desk.route("**/ready", async (route) => {
      await expect(ready).toBeDisabled();
      await expect(ready).toHaveAttribute("aria-busy", "true");
      await route.fulfill({ status: 409, json: { detail: { code: "pickup_not_ready" } } });
    }, { times: 1 });
    await ready.press("Enter");
    await expect(desk.getByRole("alert")).toHaveText("Đơn này chưa đủ hàng tại cửa hàng hoặc không còn chờ khách đến nhận. Hãy tải lại đơn để xem trạng thái mới.");
    const collect = desk.getByRole("button", { name: "Xác nhận đã nhận hàng" });
    const sent: string[] = [];
    desk.on("request", (request) => { if (request.method() === "POST") sent.push(new URL(request.url()).pathname); });
    await ready.click();
    await expect(desk.getByText(/^Sẵn sàng để nhận · /)).toBeFocused();
    await expect(ready).toHaveCount(0);
    // A late second click or Enter must not mark the order collected.
    await desk.mouse.down();
    await desk.mouse.up();
    await desk.keyboard.press("Enter");
    await expect(collect).toBeEnabled();
    expect(sent).toEqual([`/api/admin/orders/${order}/ready`]);
    await expect(desk.getByRole("main").getByRole("alert")).toHaveCount(0);
    expect(await desk.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(desk.viewportSize()!.width);
    await desk.screenshot({ path: info.outputPath("ready.png") });
  } finally {
    await context.close();
  }

  await page.reload();
  await expect(pickup).toContainText("Sẵn sàng để nhận");
  await pickup.scrollIntoViewIfNeeded();
  await page.screenshot({ path: info.outputPath("customer.png") });
  await page.evaluate(() => localStorage.setItem("tori-locale", "en"));
  await page.reload();
  await expect(pickup).toContainText("Ready to collect");
});

test("a refused role grant says what to do next", async ({ page }) => {
  let answer = { status: 401, code: "recent_sign_in_required" };
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
  await page.route("**/api/admin/desk-stores", (route) => route.fulfill({ json: [{ id: 1, name_vi: "Hà Nội", name_en: "Hanoi" }] }));
  await page.route((url) => url.pathname === "/api/admin/users", (route) => route.fulfill({ json: [{ id: orderId, email: "employee@example.test", role: "customer", store_id: null, active: true }] }));
  await page.route(`**/api/admin/users/${orderId}/role`, (route) => route.fulfill({ status: answer.status, json: { detail: { code: answer.code } } }));
  for (const locale of ["vi", "en"] as const) {
    const vi = locale === "vi";
    await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
    await page.goto("/admin/users");
    await page.getByRole("combobox", { name: vi ? "Vai trò" : "Role" }).selectOption("admin");
    await page.getByLabel(vi ? "Lý do" : "Reason").fill("New hire");
    for (const [status, code, text] of [
      [401, "recent_sign_in_required", vi ? "Chưa lưu: bước này cần đăng nhập bằng mật khẩu trong 15 phút gần đây. Hãy đăng xuất, đăng nhập lại bằng mật khẩu rồi lưu." : "Not saved: this step needs a password sign-in from the last 15 minutes. Sign out, sign in again with your password, then save."],
      [409, "password_not_set", vi ? "Chưa lưu: bước này cần mật khẩu, mà tài khoản của bạn chỉ đăng nhập bằng Google hoặc Facebook. Hãy vào cửa hàng, mở Tài khoản, chọn Bảo mật và dữ liệu để đặt mật khẩu, đăng nhập lại bằng mật khẩu rồi lưu." : "Not saved: this step needs a password, and your account only signs in with Google or Facebook. In the shop, open Account, then Security and data, and set a password. Sign in again with it, then save."],
      [409, "role_changed", vi ? "Không xác nhận được thay đổi. Dữ liệu đang được tải lại." : "Could not confirm the change. Refreshing data."],
    ] as const) {
      answer = { status, code };
      await page.getByRole("button", { name: vi ? "Lưu vai trò" : "Save role" }).click();
      await expect(page.getByRole("alert")).toHaveText(text);
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
    }
  }
});

test("the order list shows the day in Vietnam, and the total where the server gives it", async ({ page }) => {
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
  await page.route("**/api/admin/desk-stores", (route) => route.fulfill({ json: [{ id: 1, name_vi: "Hà Nội", name_en: "Hanoi" }] }));
  const row = { state: "kept", payment_reviews: [], customer_name: "Bình", currency: "VND" };
  await page.route((url) => url.pathname === "/api/admin/orders", (route) => route.fulfill({ json: [
    { ...row, id: "full", placed_at: "2026-12-24T17:30:00Z", total_minor: 1234000 },
    { ...row, id: "staff", placed_at: "2026-12-24T16:30:00Z", total_minor: null },
    { ...row, id: "old", placed_at: null, total_minor: null },
  ] }));
  await page.goto("/admin/orders");
  const rows = page.locator(".staff-list li");
  await expect(rows.nth(0)).toContainText("25 thg 12, 2026 · 1.234.000");
  await expect(rows.nth(1)).toContainText("24 thg 12, 2026");
  await expect(rows.nth(1)).not.toContainText("·");
  await expect(rows.nth(2)).not.toContainText(/Invalid|null|·/);
});

test("the buttons of a full support queue show all of their text", async ({ page }) => {
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
  const threads = Array.from({ length: 6 }, (_, index) => ({ id: `${index}0000000-0000-4000-8000-000000000000`, created_at: "2026-12-24T03:05:00Z", assigned: false, closed: false, position: index + 1 }));
  await page.route("**/api/support/**", (route) => route.fulfill({ json: route.request().url().endsWith("/hours")
    ? { revision: 0, week: Array(7).fill(null), holidays: {} }
    : { role: "admin", order_id: null, threads, open: false, next_open: null } }));
  await page.goto("/admin/support");
  const buttons = page.locator(".support-layout aside button");
  await expect(buttons).toHaveCount(6);
  expect(await buttons.evaluateAll((all) => all.filter((button) => button.scrollHeight > button.clientHeight).length)).toBe(0);
});
