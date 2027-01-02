import { expect, test } from "@playwright/test";
import { painted } from "./painted";

const orderId = "fc9aa5b0-6da9-4daf-8a83-56dace17bf45";

test("staff sign-in and counter show the coursework notice", async ({ page }) => {
  let signedIn = false;
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  await page.route("**/api/me", (route) => signedIn
    ? route.fulfill({ json: { email: "staff@example.test", role: "staff" } })
    : route.fulfill({ status: 401, json: {} }));
  await page.route("**/api/admin/desk-stores", (route) => route.fulfill({ json: [] }));
  const notice = page.getByText(/^Student coursework\. Nothing is really sold/);
  await page.goto("/admin/counter");
  await expect(page.getByRole("heading", { name: "Staff sign-in" })).toBeVisible();
  await expect(notice).toBeVisible();
  signedIn = true;
  await page.reload();
  await expect(page.getByRole("heading", { name: "Counter sales" })).toBeVisible();
  await expect(notice).toBeVisible();
});

test("the current staff menu group can be collapsed on mobile", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "staff@example.test", role: "staff" } }));
  await page.route("**/api/admin/desk-stores", (route) => route.fulfill({ json: [] }));
  await page.goto("/admin/pickup-calendar");
  await page.getByRole("button", { name: "Mở menu" }).click();
  const sales = page.getByRole("button", { name: "Bán hàng", exact: true });
  await expect(sales).toHaveAttribute("aria-expanded", "true");
  await sales.click();
  await expect(sales).toHaveAttribute("aria-expanded", "false");
  await expect(page.getByRole("link", { name: "Lịch nhận hàng" })).toHaveCount(0);
  await sales.click();
  await expect(page.getByRole("link", { name: "Lịch nhận hàng" })).toBeVisible();
});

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
          { ...booking, id: "assessment", order_id: null, visit_id: "assessment", contact: "0901234567", name: "Kiểm tra xe" },
          { ...booking, id: "repair", order_id: null, visit_id: "assessment", name: "Sửa xe" },
          { ...booking, id: "paid", order_id: orderId, name: "Bảo dưỡng" },
        ] } });
      }
      return route.continue();
    });
    await page.goto("/admin");
    await expect(page).toHaveURL("/admin/orders");
    await page.goto("/admin/stock");
    await expect(page.getByRole("heading", { name: "Kho hàng", level: 1 })).toBeVisible();
    await page.keyboard.press("Control+k");
    const search = page.getByRole("dialog").getByRole("combobox");
    await expect(search).toBeFocused();
    await search.fill("Đơn hàng");
    await expect(page.getByRole("option", { name: "Đơn hàng", exact: true })).toHaveAttribute("aria-selected", "true");
    await search.press("Enter");
    const fitsViewport = async () => expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(await page.evaluate(() => innerWidth));
    const order = page.getByRole("link", { name: "FC9AA5B0" });
    await expect(page.locator(".desk-orders-payment")).toContainText("Cần kiểm tra thanh toán: Khách đang khiếu nại khoản thanh toán");
    await order.focus();
    await order.press("Enter");
    await expect(page.getByRole("heading", { name: "Đơn hàng FC9AA5B0" })).toBeVisible();
    await expect(page).toHaveURL(`/admin/orders/${orderId}`);
    await expect(page.getByRole("dialog")).toBeHidden();
    await expect(page.getByRole("alert")).toHaveText("Cần kiểm tra thanh toán: Chưa rõ Stripe đã hoàn tiền hay chưa");
    await fitsViewport();
    const open = async (name: string) => {
      const menu = page.getByRole("button", { name: "Mở menu" });
      if (await menu.isVisible()) await menu.click();
      if (name === "Lịch nhận hàng" || name === "Lịch xưởng") {
        await page.getByRole("button", { name: name === "Lịch xưởng" ? "Xưởng" : "Bán hàng", exact: true }).click();
      }
      await page.getByRole("link", { name }).click();
    };
    await open("Kho hàng");
    await page.getByRole("button", { name: "Nhập lô mới" }).click();
    await expect(page.getByRole("heading", { name: "Nhập lô mới" })).toBeVisible();
    await fitsViewport();
    await open("Lịch nhận hàng");
    await expect(page.getByText("Không có khung giờ.")).toBeVisible();
    await open("Lịch xưởng");
    await expect(page.getByRole("heading", { name: "Kiểm tra xe" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Sửa xe" })).toBeVisible();
    await expect(page.getByText("0901234567 · Lịch #assessme")).toBeVisible();
    await expect(page.getByRole("link", { name: "Mở lịch hẹn" }).last()).toHaveAttribute("href", "/admin/workshop/assessments?visit=assessment");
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
    await page.goto("/admin/does-not-exist");
    await expect(page.getByRole("heading", { name: "Không tìm thấy trang" })).toBeVisible();
    await expect(page).toHaveURL(/\/admin\/does-not-exist$/);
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
    const order = page.getByRole("link", { name: "FC9AA5B0" });
    await expect(page.getByRole("row").filter({ has: order })).toContainText(headline);
    await order.click();
    await expect(page).toHaveURL(`/admin/orders/${orderId}`);
    await expect(page.getByRole("heading", { level: 1 })).toContainText("FC9AA5B0");
    await expect(page.getByRole("main").getByRole("status").filter({ hasText: headline })).toBeVisible();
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
  const rows = page.locator(".desk-orders-table tbody tr");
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
  await expect(page.getByText("Không có đơn phù hợp")).toBeVisible();
  await expect(page.getByRole("button", { name: "Trang sau" })).toHaveCount(0);
  await page.getByRole("button", { name: "Xóa bộ lọc" }).press("Enter");
  await expect.poll(() => asked.at(-1)).toBe("offset=0");
  await expect(rows).toHaveCount(25);
  await expect(search).toBeFocused();
  await expect(search).toBeEmpty();
  await expect(page.getByRole("combobox", { name: "Trạng thái" })).toHaveValue("");
  await expect(page.getByRole("combobox", { name: "Cửa hàng" })).toHaveValue("");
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
  const items = page.getByRole("listitem").filter({ hasText: "Sahoo" });
  await expect(items).toHaveCount(4);
  for (const [sku, state] of [["STORE", "Đã nhận hàng"], ["BACK", "Đã cách ly"], ["HOME", "Đã giao"], ["ROAD", "Đang xử lý"]]) {
    const item = items.filter({ has: page.getByText(sku, { exact: true }) });
    await expect(item.getByText(state, { exact: true })).toBeVisible();
  }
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
  const currency = page.getByRole("heading", { name: "VND", exact: true });
  const totals = page.locator("section").filter({ has: currency });
  await expect(currency).toBeVisible();
  await expect(totals.getByRole("term").filter({ hasText: /^Doanh thu ròng$/ })).toBeVisible();
  await expect(totals.getByRole("definition").filter({
    hasText: new Intl.NumberFormat("vi", { style: "currency", currency: "VND" }).format(100000),
  })).toBeVisible();
});

for (const [locale, colorScheme, action, reason] of [
  ["vi", "light", "Đặt lại xác minh hai bước", "Lý do"],
  ["en", "dark", "Reset two-step verification", "Reason"],
] as const) {
  test(`staff two-step reset requires a reason in ${locale}`, async ({ page }) => {
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
    await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
    await page.route("**/api/admin/desk-stores", (route) => route.fulfill({ json: [{ id: 1, name_vi: "Hà Nội", name_en: "Hanoi" }] }));
    await page.route("**/api/admin/staff-invites*", (route) => route.fulfill({ json: [] }));
    await page.route((url) => url.pathname === "/api/admin/users", (route) => route.fulfill({ json: [{ id: orderId, email: "employee@example.test", role: "staff", store_id: 1, active: true, two_step_enabled: true }] }));
    const path = `**/api/admin/users/${orderId}/two-step/reset`;
    const bodies: unknown[] = [];
    await page.route(path, (route) => {
      bodies.push(route.request().postDataJSON());
      return route.fulfill({ status: 204 });
    });
    await page.goto("/admin/users");
    await page.getByRole("button", { name: `${action} employee@example.test` }).press("Enter");
    const dialog = page.getByRole("alertdialog");
    const field = dialog.getByRole("textbox", { name: reason });
    const confirm = dialog.getByRole("button", { name: action });
    await expect(confirm).toBeDisabled();
    await field.fill("   ");
    await field.press("Enter");
    await expect(confirm).toBeDisabled();
    expect(bodies).toEqual([]);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
    await field.fill("Replace a lost authenticator");
    const posted = page.waitForResponse(path);
    await confirm.press("Enter");
    expect((await posted).status()).toBe(204);
    expect(bodies).toEqual([{ reason: "Replace a lost authenticator" }]);
  });
}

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
    const row = desk.getByRole("link", { name: order.slice(0, 8).toUpperCase() });
    await expect(row).toHaveAccessibleName(/Nguyễn Thị Ngọc Ánh/);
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
    await expect(desk.locator("section", { has: desk.getByRole("heading", { name: "Nhận tại cửa hàng" }) }).getByText("Sẵn sàng để nhận", { exact: true })).toBeFocused();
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
  await page.route("**/api/admin/staff-invites*", (route) => route.fulfill({ json: [] }));
  await page.route(`**/api/admin/users/${orderId}/role`, (route) => route.fulfill({ status: answer.status, json: { detail: { code: answer.code } } }));
  for (const locale of ["vi", "en"] as const) {
    const vi = locale === "vi";
    await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
    await page.goto("/admin/users");
    const person = page.locator(".desk-record", { has: page.getByRole("heading", { name: "employee@example.test" }) });
    await person.getByRole("combobox", { name: vi ? "Vai trò" : "Role" }).selectOption("admin");
    await person.getByLabel(vi ? "Lý do" : "Reason").fill("New hire");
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

for (const [locale, notice, show, status] of [
  ["vi", "2 đơn cần kiểm tra thanh toán.", "Xem các đơn này", "Trạng thái"],
  ["en", "2 orders have a payment that needs review.", "Show these orders", "Status"],
] as const) {
  test(`${locale}: the order list says how many payments need review and shows them`, async ({ page }) => {
    const asked: string[] = [];
    let count = 2;
    await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
    await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
    await page.route("**/api/admin/desk-stores", (route) => route.fulfill({ json: [{ id: 1, name_vi: "Hà Nội", name_en: "Hanoi" }, { id: 2, name_vi: "Huế", name_en: "Hue" }] }));
    await page.route((url) => url.pathname === "/api/admin/payment-reviews", (route) => route.fulfill({ json: { count: new URL(route.request().url()).searchParams.get("store_id") === "2" ? 0 : count } }));
    await page.route((url) => url.pathname === "/api/admin/orders", (route) => {
      asked.push(new URL(route.request().url()).searchParams.toString());
      return route.fulfill({ json: [{ id: orderId, state: "kept", payment_reviews: [], currency: "VND" }] });
    });
    await page.goto("/admin/orders");
    const note = page.getByRole("note").filter({ hasText: notice });
    await expect(note).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
    const search = page.getByRole("searchbox");
    await search.fill("Lan");
    await search.press("Enter");
    await expect.poll(() => asked.at(-1)).toBe("offset=0&q=Lan");
    await note.getByRole("button", { name: show }).click();
    await expect.poll(() => asked.at(-1)).toBe("offset=0&state=payment_review");
    await expect(search).toHaveValue("");
    await expect(page.getByRole("combobox", { name: status })).toHaveValue("payment_review");
    // The number follows the store of the list, and none is no notice.
    await page.getByRole("combobox", { name: locale === "vi" ? "Cửa hàng" : "Store" }).selectOption("2");
    await expect.poll(() => asked.at(-1)).toBe("offset=0&state=payment_review&store_id=2");
    await expect(note).toHaveCount(0);
    count = 0;
    await page.reload();
    await expect(page.locator(".desk-orders-table tbody tr")).toHaveCount(1);
    await expect(page.getByRole("note")).toHaveCount(0);
  });
}

test("the order list shows the day in Vietnam, and the total where the server gives it", async ({ page }) => {
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
  await page.route("**/api/admin/desk-stores", (route) => route.fulfill({ json: [{ id: 1, name_vi: "Hà Nội", name_en: "Hanoi" }] }));
  const row = { state: "kept", payment_reviews: [], customer_name: "Bình", currency: "VND" };
  await page.route((url) => url.pathname === "/api/admin/orders", (route) => route.fulfill({ json: [
    { ...row, id: "full", placed_at: "2026-12-24T17:30:00Z", total_minor: 1234000 },
    { ...row, id: "zero", placed_at: "2026-12-24T17:30:00Z", total_minor: 0 },
    { ...row, id: "staff", placed_at: "2026-12-24T16:30:00Z", total_minor: null },
    { ...row, id: "old", placed_at: null, total_minor: null },
  ] }));
  await page.goto("/admin/orders");
  const rows = page.locator(".desk-orders-table tbody tr");
  await expect(rows.nth(0).locator(".desk-orders-date")).toContainText("25 thg 12, 2026");
  await expect(rows.nth(0).locator(".desk-orders-amount")).toContainText("1.234.000");
  await expect(rows.nth(1).locator(".desk-orders-amount")).toContainText(/0\s*₫/);
  await expect(rows.nth(2).locator(".desk-orders-date")).toContainText("24 thg 12, 2026");
  await expect(rows.nth(2).locator(".desk-orders-amount")).toContainText("—");
  await expect(rows.nth(3)).not.toContainText(/Invalid|null/);
});

for (const [locale, text] of [
  ["vi", ["Giant Escape 3 và 2 món khác", "Đã đặt cọc", "Đã xác nhận · Nhận tại cửa hàng", "Bảo dưỡng", "Chờ hoàn tiền", "Đã hủy · Giao hàng"]],
  ["en", ["Giant Escape 3 and 2 more", "Deposit paid", "confirmed · Pickup", "Tune-up", "Refund due", "cancelled · Delivery"]],
] as const) test(`the order list says what was bought, what is paid and how it is handed over in ${locale}`, async ({ page }) => {
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
  await page.route("**/api/admin/desk-stores", (route) => route.fulfill({ json: [] }));
  const row = { state: "kept", payment_reviews: [], customer_name: "Bình", currency: "VND", placed_at: "2026-12-24T17:30:00Z", total_minor: 1234000 };
  await page.route((url) => url.pathname === "/api/admin/orders", (route) => route.fulfill({ json: [
    { ...row, id: orderId, name_vi: "Giant Escape 3", name_en: "Giant Escape 3", item_count: 3, payment_status: "deposit_paid", fulfilment: "pickup" },
    { ...row, id: "second", cancelled: true, name_vi: "Bảo dưỡng", name_en: "Tune-up", item_count: 1, payment_status: "refund_due", fulfilment: "delivery" },
  ] }));
  await page.goto("/admin/orders");
  const rows = page.locator(".desk-orders-table tbody tr");
  for (const [index, row] of [rows.nth(0), rows.nth(1)].entries()) {
    await expect(row.locator(".desk-orders-items")).toContainText(text[index * 3]);
    await expect(row.locator(".desk-orders-payment")).toContainText(text[index * 3 + 1]);
    await expect(row.locator(".desk-orders-fulfilment")).toContainText(text[index * 3 + 2]);
  }
  await expect(rows.nth(1)).not.toContainText(/món khác|more/);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
});

for (const locale of ["vi", "en"]) test(`the accounts are searched on the server in ${locale}`, async ({ page }) => {
  const asked: (string | null)[] = [];
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
  await page.route("**/api/admin/desk-stores", (route) => route.fulfill({ json: [] }));
  await page.route((url) => url.pathname === "/api/admin/users", (route) => {
    const q = new URL(route.request().url()).searchParams.get("q");
    asked.push(q);
    return route.fulfill({ json: q === "nobody" ? [] : [{ id: orderId, email: "employee@example.test", role: "customer", store_id: null, active: true }] });
  });
  await page.goto("/admin/users");
  const search = page.getByRole("searchbox", { name: locale === "vi" ? "Tìm theo email hoặc tên trên đơn hàng" : "Search by email or by the name on an order" });
  await search.fill("Nguyễn & Ánh");
  await search.press("Enter");
  await expect.poll(() => asked.at(-1)).toBe("Nguyễn & Ánh");
  await expect(page.getByRole("heading", { name: "employee@example.test" })).toBeVisible();
  await search.fill("nobody");
  await search.press("Enter");
  await expect(page.getByText(locale === "vi" ? "Không tìm thấy người dùng." : "No users found.")).toBeVisible();
});

test("the buttons of a full support queue show all of their text", async ({ page }) => {
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
  const threads = Array.from({ length: 6 }, (_, index) => ({ id: `${index}0000000-0000-4000-8000-000000000000`, created_at: "2026-12-24T03:05:00Z", assigned: false, closed: false, position: index + 1 }));
  await page.route("**/api/support/**", (route) => route.fulfill({ json: route.request().url().endsWith("/hours")
    ? { revision: 0, week: Array(7).fill(null), holidays: {} }
    : { role: "admin", order_id: null, threads, open: false, next_open: null } }));
  await page.goto("/admin/support");
  await expect(page.getByRole("heading", { name: "Hàng chờ" })).toBeVisible();
  const buttons = page.getByRole("button", { name: /^Mở trò chuyện/ });
  await expect(buttons).toHaveCount(6);
  expect(await buttons.evaluateAll((all) => all.filter((button) => button.scrollHeight > button.clientHeight).length)).toBe(0);
});

test("the order list keeps its words whole on a tablet", async ({ page }) => {
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
  await page.route("**/api/admin/desk-stores", (route) => route.fulfill({ json: [] }));
  await page.route("**/api/admin/payment-reviews*", (route) => route.fulfill({ json: { count: 0 } }));
  await page.route((url) => url.pathname === "/api/admin/orders", (route) => route.fulfill({ json: [{
    id: orderId, state: "kept", cancelled: true, payment_reviews: [], customer_name: "Nguyễn Thị Thanh Bình", currency: "VND", placed_at: "2026-12-24T17:30:00Z", total_minor: 20_650_000,
    name_vi: "Giant Escape 3 màu xanh", name_en: "Giant Escape 3 blue", item_count: 3, payment_status: "refund_due", fulfilment: "delivery",
  }] }));
  await page.goto("/admin/orders");
  const name = page.locator(".desk-orders-items > span:last-child").first();
  await expect(name).toContainText("Giant Escape 3");
  for (const width of [700, 768, 850, 950, 1024, 1100, 1280]) {
    await page.setViewportSize({ width, height: 900 });
    // At most two lines: a name column of a few letters needs many more.
    expect(await name.evaluate((node) => {
      const range = document.createRange();
      range.selectNodeContents(node);
      return range.getClientRects().length;
    }), `lines at ${width}`).toBeLessThanOrEqual(3);
  }
});

for (const [locale, record, texts] of [
  ["vi", "Ghi nhận", { stock_changed: "đồng nghiệp vừa ghi nhận", stock_outside_bounds: "không thể bớt nhiều hơn", invalid_stock_delta: "nhập hàng cần số lớn hơn 0" }],
  ["en", "Record", { stock_changed: "a colleague may have just recorded", stock_outside_bounds: "cannot take away more", invalid_stock_delta: "needs a number above 0" }],
] as const) test(`each stock refusal says what to correct in ${locale}`, async ({ page }) => {
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "staff@example.test", role: "staff" } }));
  await page.route("**/api/admin/desk-stores", (route) => route.fulfill({ json: [{ id: 1, name_vi: "Hà Nội", name_en: "Hanoi" }] }));
  let code = "";
  await page.route((url) => url.pathname === "/api/admin/stock-balances/1", (route) => route.fulfill({ json: { low_threshold: 2, items: [{ sku: "BIKE-1", sellable: 2, level: "low" }] } }));
  await page.route((url) => url.pathname === "/api/admin/stock/1", (route) => route.request().method() === "POST"
    ? route.fulfill({ status: code === "invalid_stock_delta" ? 422 : 409, json: { detail: { code } } })
    : route.fulfill({ json: [{ sku: "BIKE-1", lot: "A", on_hand: 3, held: 1, available: 2, revision: 4, name: "Bike" }] }));
  await page.goto("/admin/stock");
  await page.getByRole("button", { name: /BIKE-1/ }).click();
  await page.getByText("A", { exact: true }).click();
  const row = page.locator("form", { has: page.locator("select[name=action]") });
  for (const [answer, text] of Object.entries(texts)) {
    code = answer;
    await row.locator("[name=delta]").fill("-2");
    await row.locator("[name=reason]").fill("Count");
    await row.getByRole("button", { name: record }).click();
    await expect(page.getByRole("alert").filter({ hasText: text })).toBeVisible();
  }
});

for (const [locale, title, row] of [
  ["vi", "Đã ghi nhận khi bàn giao", /Kiểm tra xe · BIKE-1 · xe aaaaaaaa.*08:05.*mai@example\.test/],
  ["en", "Recorded at handover", /Inspection · BIKE-1 · bike aaaaaaaa.*8:05 AM.*mai@example\.test/],
] as const) test(`an order lists its saved handover checks in ${locale}`, async ({ page }) => {
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "staff@example.test", role: "staff" } }));
  await page.route("**/api/admin/orders/order", (route) => route.fulfill({ json: {
    id: "order", state: "kept", payment_reviews: [], operator_store_id: 1, transfers: [], returns: [], shipments: [], pickup: null, units: [],
    checks: [{ id: 1, recorded_at: "2030-01-03T01:05:00Z", recorded_by: "mai@example.test", bike_unit_id: "aaaaaaaa-0000", kind: "inspection", sku: "BIKE-1", position: null, service: null }],
  } }));
  await page.goto("/admin/orders/order");
  await expect(page.locator("section", { has: page.getByRole("heading", { name: title }) }).last().getByRole("listitem")).toHaveText(row);
});

test("the notice at the foot of a staff page stands clear of the side menu", async ({ page }) => {
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
  await page.route("**/api/admin/desk-stores", (route) => route.fulfill({ json: [] }));
  await page.route((url) => url.pathname === "/api/admin/users", (route) => route.fulfill({ json: Array.from({ length: 25 }, (_, index) => ({ id: `user-${index}`, email: `employee${index}@example.test`, role: "customer", store_id: null, active: true })) }));
  await page.goto("/admin/users");
  await expect(page.getByText("employee24@example.test")).toBeVisible();
  for (const [width, height] of [[1440, 900], [900, 700], [1280, 500], [390, 844]]) {
    await page.setViewportSize({ width, height });
    await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
    const covered = await page.locator(".site-footer p").evaluateAll((notes) => notes.map((note) => {
      const words = document.createRange();
      words.selectNodeContents(note);
      const first = words.getClientRects()[0];
      return !note.contains(document.elementFromPoint(first.left + 2, first.top + first.height / 2));
    }));
    expect(covered, `${width} by ${height}`).not.toContain(true);
  }
});
