import { randomUUID } from "node:crypto";
import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

const slot = "2099-06-01T08:00:00+07:00";
const stores = [{ id: 1, code: "hanoi", name_vi: "Tori Hà Nội", name_en: "Tori Hanoi" }, { id: 2, code: "hcmc", name_vi: "Tori TP. HCM", name_en: "Tori HCMC" }];
const visit = (code: string, extra: object) => ({ id: "visit", state: "booked", service_code: code, name: code, revision: 1, store_id: 2, store_name_en: "Tori HCMC", store_name_vi: "Tori TP. HCM", starts_at: slot, ends_at: "2099-06-01T08:30:00+07:00", ...extra });

/** Only the API answers given here; every other request fails, so nothing reaches the network. */
async function mock(page: Page, baseURL: string | undefined, answer: (path: string, method: string, body: unknown, headers: Record<string, string>) => object | undefined) {
  await page.addInitScript(() => { localStorage.setItem("tori-locale", "en"); });
  await page.route("**/*", (route) => new URL(route.request().url()).origin === baseURL ? route.fallback() : route.abort());
  await page.route("**/api/**", (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname.replace(/^\/api/, "");
    let body: unknown;
    try { body = request.postDataJSON(); } catch { body = request.postDataBuffer(); }
    const found = answer(path, request.method(), body, request.headers());
    return found ? route.fulfill(found) : route.fulfill({ status: 404, json: { detail: { code: "not_found" } } });
  });
}

// Chromium refuses a screenshot before the page's first frame, and text checks and fill() pass without one (microsoft/playwright#44327).
async function painted(page: Page) {
  await expect.poll(() => page.evaluate(() => performance.getEntriesByType("paint").length)).toBeGreaterThan(0);
}

test("books a free test ride for a bike a store has on the floor", async ({ page, baseURL }, testInfo) => {
  const bike = { variant_id: 7, sku: "SIR-M", product: "sirrus", name_en: "Sirrus", name_vi: "Sirrus", size: "M", finish: "Gloss", available: 1 };
  const posted: unknown[] = [];
  await mock(page, baseURL, (path, method, body, headers) => {
    if (path === "/stores") return { json: stores };
    if (path === "/test-rides/bikes") return { json: [{ ...bike, store_id: 1 }, { ...bike, variant_id: 8, size: "L", store_id: 2 }] };
    if (path === "/workshop/availability") return { json: { starts_at: [slot], service_revision: 1 } };
    if (path === "/bookings/assessment-session") return { status: 204 };
    if (path === "/bookings/test-rides" && method === "POST") {
      expect(headers["idempotency-key"]).toBeTruthy();
      posted.push(body);
      return { status: 201, json: visit("test-ride", { name: "Test Ride", visit: { name_en: "Sirrus", name_vi: "Sirrus", size: "L", finish: "Gloss" } }) };
    }
    if (path === "/bookings/visit") return { json: visit("test-ride", { name: "Test Ride", visit: { name_en: "Sirrus", name_vi: "Sirrus", size: "L", finish: "Gloss" } }) };
  });
  await page.goto("/test-ride?product=sirrus&store=hcmc");
  await expect(page.getByRole("heading", { name: "Book a test ride" })).toBeVisible();
  await expect(page.getByRole("combobox", { name: "Store", exact: true })).toHaveValue("2");
  await expect(page.getByLabel("Bike and size")).toHaveValue("8");
  await page.getByLabel("Date", { exact: true }).fill("2099-06-01");
  await page.getByLabel("Time (Vietnam)").selectOption(slot);
  await page.getByLabel(/^Phone number or email/).fill("0901234567");
  await painted(page);
  await page.screenshot({ path: testInfo.outputPath("test-ride.png") });
  await page.getByRole("button", { name: "Confirm time" }).click();
  await expect(page).toHaveURL(/\/workshop\/bookings\/visit$/);
  await expect(page.getByText("Sirrus · L · Gloss")).toBeVisible();
  await expect(page.getByText("Free.", { exact: true })).toBeVisible();
  expect(posted).toEqual([{ store_id: 2, starts_at: slot, service_revision: 1, variant_id: 8, contact: "0901234567" }]);
});

test("shows handlebar heights in Vietnamese in the test ride list", async ({ page, baseURL }) => {
  await mock(page, baseURL, (path) => {
    if (path === "/stores") return { json: stores };
    if (path === "/test-rides/bikes") return { json: [{ variant_id: 7, product: "c-line", name_en: "C Line", name_vi: "C Line", size: "High handlebar", finish: "standard", store_id: 1 }] };
  });
  await page.addInitScript(() => { localStorage.setItem("tori-locale", "vi"); });
  await page.goto("/test-ride");
  await expect(page.getByLabel("Xe và cỡ").locator("option")).toHaveText("C Line · Tay lái Cao");
});

test("books the free first-year service from the order page", async ({ page, baseURL }, testInfo) => {
  const order = { id: "order", state: "kept", revision: 1, currency: "VND", total_minor: 0, fee_minor: 0, discount_minor: 0, trade_in_minor: 2_000_000, appointment: null, pickup_store_id: null, pickup_earliest_at: null, can_book: false,
    lines: [], units: [], shipments: [], transfers: [], refunds: [], workshop: [], aftercare: null, workshop_management: false };
  const posted: unknown[] = [];
  await mock(page, baseURL, (path, method, body) => {
    if (path === "/orders/order") return { json: order };
    if (path === "/stores") return { json: stores };
    if (path === "/orders/order/first-service" && method === "GET") return { json: [{ unit_id: "unit", name: "Sirrus", size: "M", received_at: "2099-01-01T00:00:00Z", until: "2100-01-01T00:00:00Z", booking_id: null, booking_state: null, can_book: true }] };
    if (path === "/workshop/availability") return { json: { starts_at: [slot], service_revision: 1 } };
    if (path === "/bookings/assessment-session") return { status: 204 };
    if (path === "/orders/order/first-service" && method === "POST") { posted.push(body); return { status: 201, json: visit("first-year-service", {}) }; }
    if (path === "/bookings/visit") return { json: visit("first-year-service", { name: "First-Year Service", visit: { name: "Sirrus", size: "M" } }) };
  });
  await page.goto("/orders/order");
  await expect(page.getByText(/Sirrus · M · Free until/)).toBeVisible();
  await expect(page.locator('dt:text-is("Trade-in credit") + dd')).toHaveText("₫2,000,000");
  await page.getByRole("button", { name: "Book free service" }).click();
  await page.getByRole("combobox", { name: "Store", exact: true }).selectOption("2");
  await page.getByLabel("Date", { exact: true }).fill("2099-06-01");
  await page.getByLabel("Time (Vietnam)").selectOption(slot);
  await page.screenshot({ path: testInfo.outputPath("first-service.png") });
  await page.getByRole("button", { name: "Confirm time" }).click();
  await expect(page).toHaveURL(/\/workshop\/bookings\/visit$/);
  await expect(page.getByText(/A missed visit uses it/)).toBeVisible();
  expect(posted).toEqual([{ store_id: 2, starts_at: slot, service_revision: 1, unit_id: "unit" }]);
});

for (const [locale, compare, ride] of [["vi", "So với xe khác", "Đặt lịch thử xe"], ["en", "Compare with another", "Book a test ride"]]) {
  test(`the bike page's compare and test ride links do not overlap (${locale})`, async ({ page }) => {
    await page.addInitScript((value) => { localStorage.setItem("tori-locale", value); }, locale);
    await page.goto("/bikes/brompton-c-line-4-speed");
    const links = [compare, ride].map((name) => page.locator(".product-head").getByRole("link", { name }));
    for (const width of [page.viewportSize()!.width, 320]) {
      await page.setViewportSize({ width, height: 844 });
      const [a, b] = await Promise.all(links.map(async (link) => (await link.boundingBox())!));
      expect(a.x + a.width <= b.x || b.x + b.width <= a.x || a.y + a.height <= b.y || b.y + b.height <= a.y, `${width} px`).toBe(true);
    }
  });
}

// The real API, not a mock: only it knows whether a guest's request without a contact is enough.
test("a guest books the free first-year service without typing a contact", async ({ page, browser, baseURL }) => {
  const headers = { Origin: baseURL! };
  const sent = async (request: APIRequestContext, method: "PUT" | "POST", path: string, data?: object) => {
    const response = await request.fetch(`/api${path}`, { method, headers: { ...headers, "Idempotency-Key": randomUUID() }, data });
    expect(response.ok(), `${path} ${await response.text()}`).toBe(true);
    return response.json();
  };
  const store = (await (await page.request.get("/api/stores")).json() as { id: number; code: string }[]).find((item) => item.code === "hcmc")!.id;
  // A bike needs a day of preparation: the last pickup time is always late enough.
  const slots = await (await page.request.get(`/api/pickup-slots?store_id=${store}`)).json() as { id: number }[];
  const empty = await (await page.request.get("/api/cart")).json();
  const { checkout_id, revision } = await sent(page.request, "PUT", "/cart/lines/TORI-BROMPTON-C-LINE-4-SPEED-1", { checkout_id: empty.checkout_id, revision: empty.revision, quantity: 1 });
  const { quote_id } = await sent(page.request, "POST", "/quotes", { checkout_id, revision, locale: "vi", pickup_store_id: store, pickup_slot_id: slots.at(-1)!.id });
  const { order_id } = await sent(page.request, "POST", "/orders", { checkout_id, revision, quote_id, name: "Guest Rider", email: "guest-rider@example.test", phone: "0900000000" });
  await sent(page.request, "POST", `/e2e/orders/${order_id}/capture`);
  const staff = await browser.newContext({ baseURL });
  await sent(staff.request, "POST", "/auth/login", { email: "aftercare-staff@example.test", password: "aftercare-fixture" });
  await sent(staff.request, "POST", `/admin/orders/${order_id}/collect`);
  await staff.close();

  await page.goto(`/orders/${order_id}`);
  await page.getByRole("button", { name: "Đặt lịch bảo dưỡng" }).click();
  await page.getByRole("combobox", { name: "Cửa hàng", exact: true }).selectOption(String(store));
  // Open in the demo data, and later than the workshop days other specs book.
  await page.getByLabel("Ngày hẹn").fill(new Date(Date.now() + 10 * 86_400_000).toLocaleDateString("sv-SE", { timeZone: "Asia/Ho_Chi_Minh" }));
  await page.getByLabel("Giờ Việt Nam").selectOption({ index: 1 });
  await page.getByRole("button", { name: "Xác nhận giờ hẹn" }).click();
  await expect(page).toHaveURL(/\/workshop\/bookings\/[0-9a-f-]{36}$/);
  await expect(page.getByText(/^Bảo dưỡng năm đầu miễn phí\. Nếu vắng mặt/)).toBeVisible();
  await expect(page.getByText(/Brompton C Line/)).toBeVisible();
});

test("asks for a trade-in quote with a photo and sees the quoted credit", async ({ page, baseURL }, testInfo) => {
  const rows: object[] = [];
  const asked: unknown[] = [];
  await mock(page, baseURL, (path, method, body, headers) => {
    if (path === "/me") return { json: { email: "buyer@example.test", role: "customer" } };
    if (path === "/me/orders") return { json: [] };
    if (path === "/stores") return { json: stores };
    if (path === "/me/trade-ins") return { json: rows };
    if (path === "/trade-in-photos") { expect((body as Buffer).length).toBeGreaterThan(100); return { status: 201, json: { id: "photo" } }; }
    if (path === "/trade-ins" && method === "POST") {
      expect(headers["idempotency-key"]).toBeTruthy();
      asked.push(body);
      rows.push({ id: "t1", store_id: 1, bike: "Old Trek", condition: "Scratched", status: "quoted", credit_vnd: 2_000_000, note: null, order_id: null, requested_at: slot, updated_at: slot, revision: 2, photo_ids: ["photo"], usable: true });
      return { status: 201, json: rows[0] };
    }
  });
  await page.goto("/account");
  await expect(page.getByRole("heading", { name: "Trade in your bike" })).toBeVisible();
  await page.getByLabel("Old bike (brand, model, year)").fill("Old Trek");
  await page.getByLabel("Condition").fill("Scratched");
  await page.getByLabel("Photos of the old bike").setInputFiles("e2e/sirrus.jpg");
  await page.getByRole("button", { name: "Ask for a quote" }).click();
  await expect(page.getByText("Request sent. The store's quote will show here.", { exact: true })).toBeVisible();
  await expect(page.getByText(/Old Trek · Quoted · ₫2,000,000/)).toBeVisible();
  await expect(page.getByText("If you collect the new bike at a store, bring the old bike.", { exact: true })).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath("trade-in.png"), fullPage: true });
  expect(asked).toEqual([{ store_id: 1, bike: "Old Trek", condition: "Scratched", photo_ids: ["photo"] }]);
});

test("store staff quote a trade-in credit", async ({ page, baseURL }, testInfo) => {
  const row = { id: "t1", store_id: 1, bike: "Old Trek", condition: "Scratched", status: "requested", credit_vnd: null, note: null, order_id: null, requested_at: slot, updated_at: slot, revision: 1, photo_ids: ["photo"], usable: false, customer_email: "buyer@example.test" };
  const decided: unknown[] = [];
  await mock(page, baseURL, (path, _method, body) => {
    if (path === "/me") return { json: { role: "staff", email: "staff@example.test" } };
    if (path === "/admin/trade-ins") return { json: decided.length ? [] : [row] };
    if (path === "/admin/trade-ins/t1/quote") { decided.push(body); return { json: { ...row, status: "quoted", credit_vnd: 2_000_000, revision: 2 } }; }
  });
  await page.goto("/admin/trade-ins");
  await expect(page.getByText("buyer@example.test")).toBeVisible();
  await expect(page.getByRole("img", { name: "Photo 1" })).toHaveAttribute("src", "/api/admin/trade-ins/t1/photos/photo");
  await page.getByLabel("Credit (VND)").fill("2000000");
  await painted(page);
  await page.screenshot({ path: testInfo.outputPath("trade-in-desk.png") });
  await page.getByRole("button", { name: "Send quote" }).click();
  await expect(page.getByText("Saved.")).toBeVisible();
  expect(decided).toEqual([{ revision: 1, credit_vnd: 2_000_000, note: null }]);
});

const desk = {
  vi: { panel: "Thu cũ đổi mới", credit: /^Old Trek 2019 · 2\.000\.000\s₫$/, store: "Cửa hàng báo giá: Tori Hà Nội", used: "Đã dùng cho đơn hàng", quoted: "Đã báo giá", collected: "Xác nhận đã nhận hàng" },
  en: { panel: "Trade-in", credit: "Old Trek 2019 · ₫2,000,000", store: "Quoted by: Tori Hanoi", used: "Used on an order", quoted: "Quoted", collected: "Mark collected" },
};
for (const locale of ["vi", "en"] as const) {
  test(`the desk order shows its trade-in and the used credit links to it (${locale})`, async ({ page, baseURL }, testInfo) => {
    const text = desk[locale];
    const row = { id: "t1", store_id: 1, bike: "Old Trek 2019", condition: "Scratched", status: "quoted", credit_vnd: 2_000_000, note: null, order_id: "order", order_open: true, requested_at: slot, revision: 2, photo_ids: [], usable: false, customer_email: "open@example.test" };
    const order = { id: "order", state: "kept", payment_reviews: [], operator_store_id: 2, cash: null, shipments: [], transfers: [], returns: [], pickup: { store_id: 2, starts_at: slot, state: "booked" },
      units: [{ id: "unit", last_event_id: 1, owned_bike: null, name: "Sirrus", sku: "SIR-M", size: "M", finish: "Gloss", disposition: "active" }], trade_in: { bike: "Old Trek 2019", amount_minor: 2_000_000, currency: "VND", store_id: 1 } };
    await mock(page, baseURL, (path) => {
      if (path === "/me") return { json: { role: "staff", email: "staff@example.test" } };
      if (path === "/stores") return { json: stores };
      if (path === "/admin/trade-ins") return { json: [row, { ...row, id: "t2", order_id: "hidden", order_open: false, customer_email: "closed@example.test" }] };
      if (path === "/admin/orders/order") return { json: order };
    });
    await page.addInitScript((value) => { localStorage.setItem("tori-locale", value); }, locale);
    await page.goto("/admin/trade-ins");
    await page.getByRole("tab", { name: text.quoted }).click();
    // An order outside this person's store is named but not linked.
    await expect(page.getByRole("article").filter({ hasText: "closed@example.test" }).getByText(text.used)).toBeVisible();
    await expect(page.getByRole("link", { name: text.used })).toHaveCount(1);
    await page.screenshot({ path: testInfo.outputPath(`trade-in-used-${locale}.png`), fullPage: true });
    await page.getByRole("link", { name: text.used }).click();
    await expect(page).toHaveURL(/\/admin\/orders\/order$/);
    const panel = page.locator("section").filter({ has: page.getByRole("heading", { name: text.panel, exact: true }) });
    await expect(panel.getByText(text.credit)).toBeVisible();
    await expect(panel.getByText(text.store, { exact: true })).toBeVisible();
    await expect(page.getByRole("button", { name: text.collected })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(await page.evaluate(() => innerWidth));
    await page.screenshot({ path: testInfo.outputPath(`desk-order-${locale}.png`), fullPage: true });
  });
}
