import { randomUUID } from "node:crypto";
import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import { painted } from "./painted";

const slot = "2099-06-01T08:00:00+07:00";
const stores = [{ id: 1, code: "hanoi", name_vi: "Tori Hà Nội", name_en: "Tori Hanoi" }, { id: 2, code: "hcmc", name_vi: "Tori TP. HCM", name_en: "Tori HCMC" }];
const visit = (code: string, extra: object) => ({ id: "visit", state: "booked", service_code: code, name: code, revision: 1, store_id: 2, store_name_en: "Tori HCMC", store_name_vi: "Tori TP. HCM", starts_at: slot, ends_at: "2099-06-01T08:30:00+07:00", ...extra });

/** Only the API answers given here; every other request fails, so nothing reaches the network. */
async function mock(page: Page, baseURL: string | undefined, answer: (path: string, method: string, body: unknown, headers: Record<string, string>) => object | undefined, locale: "en" | "vi" = "en") {
  await page.addInitScript((lang) => { localStorage.setItem("tori-locale", lang); }, locale);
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
  await expect(page).toHaveTitle("Book a test ride | Tori");
  await expect(page.getByRole("combobox", { name: "Store", exact: true })).toHaveValue("2");
  await expect(page.getByLabel("Bike and size")).toHaveValue("8");
  await page.getByLabel("Date", { exact: true }).fill("2099-06-01");
  await page.getByRole("radio", { name: "8:00 AM" }).check();
  await page.getByLabel(/^Phone number or email/).fill("0901234567");
  await painted(page);
  await page.screenshot({ path: testInfo.outputPath("test-ride.png") });
  await page.getByRole("button", { name: "Confirm test ride" }).click();
  await expect(page).toHaveURL(/\/workshop\/bookings\/visit$/);
  await expect(page.getByRole("article").getByText("Sirrus · Size L, Gloss", { exact: true })).toBeVisible();
  await expect(page.getByText("Free.", { exact: true })).toBeVisible();
  expect(posted).toEqual([{ store_id: 2, starts_at: slot, service_revision: 1, variant_id: 8, contact: "0901234567" }]);
});

test("a test ride opens on the first day with a free time and with the colour of the bike page", async ({ page, baseURL }) => {
  await page.clock.setFixedTime(new Date("2099-06-01T20:00:00+07:00"));
  const bike = { product: "sirrus", name_en: "Sirrus", name_vi: "Sirrus", size: "M", available: 1 };
  const days: string[] = [];
  await mock(page, baseURL, (path) => {
    if (path === "/stores") return { json: stores };
    if (path === "/test-rides/bikes") return { json: [{ ...bike, variant_id: 7, sku: "SIR-M-G", finish: "Gloss", store_id: 1 }, { ...bike, variant_id: 7, sku: "SIR-M-G", finish: "Gloss", store_id: 2 }, { ...bike, variant_id: 8, sku: "SIR-M-R", finish: "Red", store_id: 2 }] };
  });
  await page.route("**/api/workshop/availability?*", (route) => {
    const day = new URL(route.request().url()).searchParams.get("day")!;
    days.push(day);
    return route.fulfill({ json: { starts_at: day === "2099-06-03" ? [`${day}T08:00:00+07:00`] : [], service_revision: 1 } });
  });
  await page.goto("/test-ride?product=sirrus&sku=SIR-M-R");
  await expect(page.getByLabel("Date", { exact: true })).toHaveValue("2099-06-03");
  await expect(page.getByRole("group", { name: "Vietnam time" }).getByRole("radio")).toHaveCount(1);
  await expect(page.getByRole("combobox", { name: "Store", exact: true })).toHaveValue("2");
  await expect(page.getByLabel("Bike and size")).toHaveValue("8");
  // A date the visitor picks stays, with or without times.
  await page.getByLabel("Date", { exact: true }).fill("2099-06-05");
  await expect(page.getByText("No times left. Pick another day.")).toBeVisible();
  await expect(page.getByLabel("Date", { exact: true })).toHaveValue("2099-06-05");
  expect([...new Set(days)]).toEqual(["2099-06-01", "2099-06-02", "2099-06-03", "2099-06-05"]);
});

test("the bike page hands its colour to the test ride", async ({ page, request }) => {
  const { variants } = await (await request.get("/api/bikes/brompton-c-line-4-speed")).json();
  const { sku } = variants.at(-1);
  await page.goto(`/bikes/brompton-c-line-4-speed?sku=${encodeURIComponent(sku)}`);
  await expect(page.locator(".product-links").getByRole("link", { name: "Đặt lịch thử xe" })).toHaveAttribute("href", `/test-ride?product=brompton-c-line-4-speed&sku=${encodeURIComponent(sku)}`);
});

test("says that test rides are switched off instead of offering a bike", async ({ page, baseURL }) => {
  await mock(page, baseURL, (path) => {
    if (path === "/stores") return { json: stores };
    if (path === "/test-rides/bikes") return { status: 404, json: { detail: { code: "service_unavailable" } } };
  });
  await page.goto("/test-ride?product=sirrus&store=hcmc");
  await expect(page.getByRole("alert")).toHaveText("The workshop is not taking bookings for this service right now.");
  await expect(page.getByRole("button", { name: "Confirm test ride" })).toHaveCount(0);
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

test("a test ride booking is named after the ride and asks before it is cancelled", async ({ page, baseURL }) => {
  let state = "booked";
  let cancelled = 0;
  await mock(page, baseURL, (path) => {
    if (path === "/bookings/visit/cancel") { cancelled += 1; state = "cancelled_by_customer"; }
    if (path.startsWith("/bookings/visit")) return { json: visit("test-ride", { name: "Test Ride", state }) };
  });
  await page.goto("/workshop/bookings/visit");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Test ride booking");
  await expect(page).toHaveTitle("Test ride booking | Tori");
  await page.getByRole("button", { name: "Cancel booking" }).click();
  const question = page.getByRole("alertdialog");
  await question.getByRole("button", { name: "Keep booking" }).click();
  await expect(question).toHaveCount(0);
  expect(cancelled).toBe(0);
  await page.getByRole("button", { name: "Cancel booking" }).click();
  await question.getByRole("button", { name: "Cancel booking" }).click();
  await expect(page.getByRole("status").getByText("Cancelled", { exact: true })).toBeVisible();
  expect(cancelled).toBe(1);
});

test("shows handlebar heights in Vietnamese on the visit and at the staff desk", async ({ page, baseURL }) => {
  const booking = visit("test-ride", { name: "Test Ride", name_en: "Test Ride", name_vi: "Đạp thử xe", visit: { name_en: "C Line", name_vi: "C Line", size: "High handlebar", finish: "standard", sku: "CL-H" } });
  await mock(page, baseURL, (path) => {
    if (path === "/bookings/visit") return { json: booking };
    if (path === "/me") return { json: { id: "admin", role: "admin", email: "admin@example.test", store_id: null } };
    if (path === "/stores") return { json: stores };
    if (path === "/admin/workshop/assessments") return { json: [booking] };
  });
  await page.addInitScript(() => { localStorage.setItem("tori-locale", "vi"); });
  await page.goto("/workshop/bookings/visit");
  await expect(page.getByText("C Line · Tay lái Cao", { exact: true })).toBeVisible();
  await expect(page.getByText(/^08:00\s?[–-]\s?08:30 1 thg 6, 2099$/)).toBeVisible();
  await expect(page.locator(".workshop-booking-when").getByText("Giờ Việt Nam", { exact: true })).toBeVisible();
  await page.goto("/admin/workshop/assessments");
  await page.getByRole("button", { name: /Đạp thử xe/ }).click();
  await expect(page.getByRole("heading", { name: /^Đạp thử xe/ })).toBeVisible();
  await expect(page.getByText("C Line · Tay lái Cao · CL-H", { exact: true })).toBeVisible();
});

test("says on the order that the first-year service is switched off", async ({ page, baseURL }) => {
  const order = { id: "order", state: "kept", payment_status: "no_charge", revision: 1, currency: "VND", total_minor: 0, fee_minor: 0, discount_minor: 0, appointment: null, pickup_store_id: null, pickup_earliest_at: null, can_book: false,
    lines: [], units: [], shipments: [], transfers: [], refunds: [], workshop: [], aftercare: null, workshop_management: false };
  await mock(page, baseURL, (path) => {
    if (path === "/orders/order") return { json: order };
    if (path === "/stores") return { json: stores };
    if (path === "/orders/order/first-service") return { json: [{ unit_id: "unit", name: "Sirrus", size: "M", received_at: "2099-01-01T00:00:00Z", until: "2100-01-01T00:00:00Z", booking_id: null, booking_state: null, can_book: false, paused: true }] };
  });
  await page.goto("/orders/order");
  await expect(page.getByText(/Sirrus · Size M · Free until .* · The workshop is not taking bookings for this service right now\.$/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Book free service" })).toHaveCount(0);
});

test("books the free first-year service from the order page", async ({ page, baseURL }, testInfo) => {
  const order = { id: "order", state: "kept", payment_status: "no_charge", revision: 1, currency: "VND", total_minor: 0, fee_minor: 0, discount_minor: 0, trade_in_minor: 2_000_000, appointment: null, pickup_store_id: null, pickup_earliest_at: null, can_book: false,
    lines: [], units: [], shipments: [], transfers: [], refunds: [], workshop: [], aftercare: null, workshop_management: false };
  const posted: unknown[] = [];
  await mock(page, baseURL, (path, method, body) => {
    if (path === "/orders/order") return { json: order };
    if (path === "/stores") return { json: stores };
    if (path === "/orders/order/first-service" && method === "GET") return { json: [{ unit_id: "unit", name: "Sirrus", size: "M", received_at: "2099-01-01T00:00:00Z", until: "2100-01-01T00:00:00Z", booking_id: null, booking_state: null, can_book: true, paused: false }] };
    if (path === "/workshop/availability") return { json: { starts_at: [slot], service_revision: 1 } };
    if (path === "/bookings/assessment-session") return { status: 204 };
    if (path === "/orders/order/first-service" && method === "POST") { posted.push(body); return { status: 201, json: visit("first-year-service", {}) }; }
    if (path === "/bookings/visit") return { json: visit("first-year-service", { name: "First-Year Service", visit: { name: "Sirrus", size: "M" } }) };
  });
  await page.goto("/orders/order");
  await expect(page.getByText(/Sirrus · Size M · Free until Jan 1, 2100/)).toBeVisible();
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

for (const [locale, compare, ride] of [["vi", "So với xe khác", "Đặt lịch thử xe"], ["en", "Compare", "Test ride"]]) {
  test(`the bike page's compare and test ride links do not overlap (${locale})`, async ({ page }) => {
    await page.addInitScript((value) => { localStorage.setItem("tori-locale", value); }, locale);
    await page.goto("/bikes/brompton-c-line-4-speed");
    const links = [compare, ride].map((name) => page.locator(".product-links").getByRole("link", { name }));
    for (const width of [page.viewportSize()!.width, 320]) {
      await page.setViewportSize({ width, height: 844 });
      const [a, b] = await Promise.all(links.map(async (link) => (await link.boundingBox())!));
      expect(a.x + a.width <= b.x || b.x + b.width <= a.x || a.y + a.height <= b.y || b.y + b.height <= a.y, `${width} px`).toBe(true);
    }
  });
}

// The real API, not a mock: only it knows that a guest is not the owner of the order.
test("a guest reads that the free first-year service needs an account", async ({ page, browser, baseURL }) => {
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
  await expect(page.getByText(/^Để đặt, mở hoặc hủy lịch này, hãy đăng nhập và thêm đơn hàng này vào tài khoản/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Đặt lịch bảo dưỡng" })).toHaveCount(0);
  await page.getByRole("link", { name: "Thêm đơn hàng vào tài khoản" }).click();
  await expect(page.getByRole("heading", { name: "Thêm đơn vào tài khoản" })).toBeVisible();
  const claim = page.getByRole("region", { name: "Thêm đơn vào tài khoản" });
  await expect(claim.getByText("Đăng nhập vào tài khoản sẽ nhận đơn hàng này.")).toBeVisible();
  const login = claim.getByRole("link", { name: "Đăng nhập", exact: true });
  await expect(login).toHaveAttribute("href", "/account/login");
  await expect(login).toHaveAccessibleDescription("Đăng nhập trong thẻ mới rồi quay lại đây.");
  const signIn = page.waitForEvent("popup");
  await login.click();
  const tab = await signIn;
  await expect(tab).toHaveURL("/account/login");
  await tab.getByLabel("Địa chỉ email", { exact: true }).fill("cash-desktop@example.test");
  await tab.getByLabel("Mật khẩu", { exact: true }).fill("aftercare-fixture");
  await tab.getByRole("button", { name: "Đăng nhập", exact: true }).click();
  await expect(tab).toHaveURL("/account");
  await tab.close();
  await page.bringToFront();
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(claim.getByLabel("Mã đơn hàng đầy đủ", { exact: true })).toBeVisible();
});

for (const locale of ["vi", "en"] as const) test(`the page of a first-year visit tells a guest to sign in and claim the order (${locale})`, async ({ page, baseURL }) => {
  const vi = locale === "vi";
  await mock(page, baseURL, (path) => path === "/bookings/visit" ? { status: 401, json: { detail: { code: "order_owner_sign_in_required" } } } : undefined);
  await page.addInitScript((value) => { localStorage.setItem("tori-locale", value); }, locale);
  await page.goto("/workshop/bookings/visit");
  await expect(page.getByText(vi ? /^Để đặt, mở hoặc hủy lịch này, hãy đăng nhập và thêm đơn hàng/ : /^To book, open or cancel this visit, sign in and claim this order/)).toBeVisible();
  await expect(page.getByRole("main").getByRole("alert")).toHaveCount(0);
  const main = page.getByRole("main");
  await expect(main.getByRole("link", { name: vi ? "Đăng nhập" : "Sign in", exact: true })).toHaveAttribute("href", "/account/login");
  await expect(main.getByRole("link", { name: vi ? "Thêm đơn hàng vào tài khoản" : "Claim a guest order" })).toHaveAttribute("href", "/account/claim");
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
      rows.push({ id: "1a2b3c4d-0000-4000-8000-000000000001", store_id: 1, bike: "Old Trek", condition: "Scratched", status: "quoted", credit_vnd: 2_000_000, note: null, order_id: null, requested_at: slot, updated_at: slot, revision: 2, photo_ids: ["photo"], usable: true });
      return { status: 201, json: rows[0] };
    }
  });
  await page.goto("/account/trade-in");
  await expect(page.getByRole("heading", { name: "Trade in your bike" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Trade in your bike" })).toHaveCount(1);
  const history = page.getByRole("region", { name: "Your quote requests" });
  const form = page.getByRole("form", { name: "Tell us about your old bike" });
  await expect(history).toContainText("No quote requests yet.");
  const positions = await Promise.all([history.boundingBox(), form.boundingBox()]);
  if (page.viewportSize()!.width >= 1024) expect(positions[0]!.x).toBeGreaterThan(positions[1]!.x);
  else expect(positions[0]!.y).toBeLessThan(positions[1]!.y);
  const resale = page.getByRole("link", { name: "Browse inspected pre-owned bikes" });
  expect((await resale.boundingBox())!.y).toBeGreaterThan((await form.boundingBox())!.y);
  await page.getByLabel("Old bike (brand, model, year)").fill("Old Trek");
  await page.getByLabel("Condition").fill("Scratched");
  await page.getByLabel("Photos of the old bike").setInputFiles("e2e/sirrus.jpg");
  await page.getByRole("button", { name: "Ask for a quote" }).click();
  await expect(page.getByText("Request sent. The store's quote will show here.", { exact: true })).toBeVisible();
  await expect(page.getByText(/Old Trek · Quoted · ₫2,000,000/)).toBeVisible();
  // The mail about the answer names the request by this number.
  await expect(page.getByText("Request 1A2B3C4D", { exact: true })).toBeVisible();
  await expect(page.getByText("The credit is only for an order you collect at a store. Bring the old bike.", { exact: true })).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath("trade-in.png"), fullPage: true });
  expect(asked).toEqual([{ store_id: 1, bike: "Old Trek", condition: "Scratched", photo_ids: ["photo"] }]);
});

for (const [width, height, theme, locale] of [[390, 844, "light", "vi"], [390, 844, "dark", "en"], [1440, 900, "light", "en"], [1440, 900, "dark", "vi"]] as const) {
  test(`trade-in photo consent is optional and keyboard accessible (${width}, ${theme})`, async ({ page, baseURL }, testInfo) => {
    const bodies: unknown[] = [];
    const vi = locale === "vi";
    await page.setViewportSize({ width, height });
    await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
    await mock(page, baseURL, (path, method, body) => {
      if (path === "/me") return { json: { email: "buyer@example.test", role: "customer" } };
      if (path === "/me/orders" || path === "/me/trade-ins") return { json: [] };
      if (path === "/stores") return { json: stores };
      if (path === "/trade-in-photos") return { status: 201, json: { id: "photo" } };
      if (path === "/trade-ins" && method === "POST") {
        bodies.push(body);
        return { status: 201, json: {} };
      }
    }, locale);
    await page.goto("/account/trade-in");
    await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
    const consent = page.getByRole("checkbox", { name: vi ? /Cho phép AI xem ảnh/ : /Let AI review my photos/ });
    await expect(consent).not.toBeChecked();
    await expect(consent).toHaveAccessibleDescription(vi ? /bên phân tích ảnh cũng nhận ảnh/ : /our photo review provider also receives the photos/);
    await expect(page.getByRole("link", { name: vi ? "Chính sách riêng tư" : "Privacy policy" })).toHaveAttribute("href", "/privacy");
    await consent.focus();
    await page.keyboard.press("Space");
    await expect(consent).toBeChecked();
    await page.keyboard.press("Tab");
    await expect(page.getByRole("button", { name: vi ? "Chọn ảnh" : "Choose photos" })).toBeFocused();
    await page.getByLabel(vi ? "Xe cũ (hãng, mẫu, năm)" : "Old bike (brand, model, year)").fill("Old Trek");
    await page.getByLabel(vi ? "Tình trạng" : "Condition", { exact: true }).fill("Scratched");
    await page.getByLabel(vi ? "Ảnh xe cũ" : "Photos of the old bike").setInputFiles("e2e/sirrus.jpg");
    const form = consent.locator("xpath=ancestor::form");
    await expect.poll(() => form.evaluate((node) => node.scrollWidth <= node.clientWidth)).toBe(true);
    await page.screenshot({ path: testInfo.outputPath("trade-in-photo-consent.png") });
    await page.getByRole("button", { name: vi ? "Gửi yêu cầu báo giá" : "Ask for a quote" }).press("Enter");
    await expect(page.getByText(vi ? "Đã gửi yêu cầu. Báo giá của cửa hàng sẽ hiện ở đây." : "Request sent. The store's quote will show here.")).toBeVisible();
    await expect(consent).not.toBeChecked();
    expect(bodies).toEqual([{ store_id: 1, bike: "Old Trek", condition: "Scratched", photo_ids: ["photo"], photo_review: true }]);
  });
}

test("trade-in recovers history and keeps the photo and request key after a refused quote", async ({ page, baseURL }) => {
  let historyAvailable = false;
  let uploads = 0;
  const requests: { key: string; body: unknown }[] = [];
  await mock(page, baseURL, (path, method, body, headers) => {
    if (path === "/me") return { json: { role: "customer", email: "buyer@example.test" } };
    if (path === "/stores") return { json: stores };
    if (path === "/me/trade-ins") return historyAvailable ? { json: [] } : { status: 503 };
    if (path === "/trade-in-photos") { uploads++; return { status: 201, json: { id: "photo" } }; }
    if (path === "/trade-ins" && method === "POST") {
      requests.push({ key: headers["idempotency-key"], body });
      return requests.length === 1 ? { status: 409, json: { detail: { code: "trade_in_open_limit" } } } : { status: 201, json: {} };
    }
  });
  await page.goto("/account/trade-in");
  const history = page.getByRole("region", { name: "Your quote requests" });
  await expect(history.getByRole("alert")).toHaveText("Could not load previous requests.");
  historyAvailable = true;
  await history.getByRole("button", { name: "Try again" }).press("Enter");
  await expect(history).toContainText("No quote requests yet.");
  const form = page.getByRole("form", { name: "Tell us about your old bike" });
  await form.getByLabel("Old bike (brand, model, year)").fill("Old Trek");
  await form.getByLabel("Condition").fill("Scratched");
  await form.getByLabel("Photos of the old bike").setInputFiles("e2e/sirrus.jpg");
  const submit = form.getByRole("button", { name: "Ask for a quote" });
  await submit.click();
  await expect(form.getByRole("alert")).toHaveText("You already have three requests waiting for a quote.");
  await expect(form.getByLabel("Condition")).toHaveValue("Scratched");
  await submit.click();
  await expect(form.getByRole("status")).toHaveText("Request sent. The store's quote will show here.");
  expect(uploads).toBe(1);
  expect(requests[0].key).toBeTruthy();
  expect(requests).toEqual([requests[0], requests[0]]);
  expect(requests[0].body).not.toHaveProperty("photo_review");
});

for (const role of ["guest", "staff"] as const) test(`trade-in refuses the quote form to ${role}`, async ({ page, baseURL }) => {
  let historyReads = 0;
  await mock(page, baseURL, (path) => {
    if (path === "/me") return role === "guest" ? { status: 401 } : { json: { role, email: "staff@example.test" } };
    if (path === "/me/trade-ins") { historyReads++; return { json: [] }; }
  });
  await page.goto("/account/trade-in");
  if (role === "guest") await expect(page).toHaveURL("/account/login");
  else await expect(page.getByRole("main").getByRole("alert")).toHaveText("Use a customer account to request a quote.");
  await expect(page.getByRole("button", { name: "Ask for a quote" })).toHaveCount(0);
  expect(historyReads).toBe(0);
});

test("store staff review the photo note and quote a trade-in credit", async ({ page, baseURL }, testInfo) => {
  const row = { id: "t1", store_id: 1, bike: "Old Trek", condition: "Scratched", status: "requested", credit_vnd: null, note: null, order_id: null, requested_at: slot, updated_at: slot, revision: 1, photo_ids: ["photo"], photo_findings: ["scratches", "rust", "500 VND"], usable: false, customer_email: "buyer@example.test" };
  const decided: unknown[] = [];
  await mock(page, baseURL, (path, _method, body) => {
    if (path === "/me") return { json: { role: "staff", email: "staff@example.test" } };
    if (path === "/admin/trade-ins") return { json: decided.length ? [] : [row] };
    if (path === "/admin/trade-ins/t1/quote") { decided.push(body); return { json: { ...row, status: "quoted", credit_vnd: 2_000_000, revision: 2 } }; }
  });
  await page.goto("/admin/trade-ins");
  await expect(page.getByText("buyer@example.test")).toBeVisible();
  await expect(page.getByRole("img", { name: "Photo 1" })).toHaveAttribute("src", "/api/admin/trade-ins/t1/photos/photo");
  await expect(page.getByRole("link", { name: /Open full photo 1/ })).toHaveAttribute("href", "/api/admin/trade-ins/t1/photos/photo");
  await expect(page.getByRole("img", { name: "Photo 1" })).toHaveCSS("width", "128px");
  await expect(page.getByText("AI photo note")).toBeVisible();
  await expect(page.getByText(/These observations may be wrong/)).toBeVisible();
  await expect(page.getByRole("listitem").filter({ hasText: /^Rust$/ })).toBeVisible();
  await expect(page.getByText("500 VND")).toHaveCount(0);
  await expect(page.getByLabel("Credit (VND)")).toHaveValue("");
  await page.getByLabel("Credit (VND)").fill("2000000");
  await painted(page);
  await page.screenshot({ path: testInfo.outputPath("trade-in-desk.png") });
  await page.getByRole("button", { name: "Send quote" }).click();
  await expect(page.getByText("Saved.")).toBeVisible();
  expect(decided).toEqual([{ revision: 1, credit_vnd: 2_000_000, note: null }]);
});

test("a large quote waits until an administrator approves or refuses it", async ({ page, baseURL }) => {
  let row: Record<string, unknown> = { id: "t1", store_id: 1, bike: "Old Trek", condition: "Scratched", status: "requested", credit_vnd: null, note: null, order_id: null, requested_at: slot, updated_at: slot, revision: 1, photo_ids: [], usable: false, customer_email: "buyer@example.test", proposed_vnd: null, proposed_note: null };
  let role = "staff";
  const sent: unknown[] = [];
  await mock(page, baseURL, (path, _method, body) => {
    if (path === "/me") return { json: { role, email: "desk@example.test" } };
    if (path === "/admin/trade-ins") return { json: [row] };
    const action = path.match(/^\/admin\/trade-ins\/t1\/(\w+)$/)?.[1];
    if (!action) return;
    sent.push([action, body]);
    row = { ...row, revision: Number(row.revision) + 1, ...(action === "quote" ? { proposed_vnd: 21_000_000, proposed_note: "Carbon" } : action === "reject" ? { proposed_vnd: null, proposed_note: "Too high" } : { status: "quoted", credit_vnd: 21_000_000, proposed_vnd: null, proposed_note: null }) };
    return { json: row };
  });
  await page.goto("/admin/trade-ins");
  await page.getByLabel("Credit (VND)").fill("21000000");
  await page.getByLabel("Note to the customer").fill("Carbon");
  await page.getByRole("button", { name: "Submit for approval" }).click();
  await expect(page.getByText("Sent to an administrator. The customer sees nothing yet.")).toBeVisible();
  await expect(page.getByText("Waiting for an administrator: ₫21,000,000 · Carbon")).toBeVisible();
  await expect(page.getByRole("button", { name: "Approve" })).toHaveCount(0);
  role = "admin";
  await page.goto("/admin/trade-ins");
  await page.getByRole("tab", { name: "To approve" }).click();
  await page.getByLabel("Reason for the staff").fill("Too high");
  await page.getByRole("button", { name: "Refuse" }).click();
  await expect(page.getByText("An administrator refused the last quote: Too high")).toBeVisible();
  row = { ...row, proposed_vnd: 21_000_000, proposed_note: "Carbon" };
  await page.goto("/admin/trade-ins");
  await page.getByRole("button", { name: "Approve" }).click();
  await expect(page.getByText("Saved.")).toBeVisible();
  expect(sent).toEqual([
    ["quote", { revision: 1, credit_vnd: 21_000_000, note: "Carbon" }],
    ["reject", { revision: 2, note: "Too high" }],
    ["approve", { revision: 3, note: null }],
  ]);
});

for (const locale of ["vi", "en"] as const) test(`the customer reads until when a quote holds and that an old one is over (${locale})`, async ({ page, baseURL }) => {
  const quoted = { store_id: 1, condition: "Scratched", status: "quoted", credit_vnd: 2_000_000, note: null, order_id: null, requested_at: slot, updated_at: slot, revision: 2, photo_ids: [] };
  await mock(page, baseURL, (path) => {
    if (path === "/me") return { json: { role: "customer", email: "buyer@example.test" } };
    if (path === "/me/orders") return { json: [] };
    if (path === "/me/trade-ins") return { json: [
      { ...quoted, id: "valid", bike: "Old Trek", expires_at: "2027-01-24T03:30:00Z", usable: true },
      { ...quoted, id: "over", bike: "Old Giant", expires_at: "2026-12-01T03:30:00Z", usable: false },
    ] };
  });
  await page.addInitScript((value) => { localStorage.setItem("tori-locale", value); }, locale);
  await page.goto("/account/trade-in");
  const valid = page.getByRole("listitem").filter({ hasText: "Old Trek" });
  const over = page.getByRole("listitem").filter({ hasText: "Old Giant" });
  await expect(valid.getByText(locale === "vi" ? /Có hiệu lực đến 10:30.*24 thg 1, 2027/ : /Valid until Jan 24, 2027.*10:30 AM/)).toBeVisible();
  await expect(valid.getByText(locale === "vi" ? "Báo giá đã hết hạn" : "This quote is over")).toHaveCount(0);
  await expect(over.getByText(locale === "vi" ? "Báo giá đã hết hạn. Cần cửa hàng báo giá lại để dùng khoản thu cũ." : "This quote is over. The credit needs a new quote from the store.")).toBeVisible();
  await expect(over.getByText(locale === "vi" ? "Có hiệu lực đến" : "Valid until")).toHaveCount(0);
});

for (const locale of ["vi", "en"] as const) test(`staff check the old bike before the handover or cancel with the refund named (${locale})`, async ({ page, baseURL }) => {
  const vi = locale === "vi";
  const sent: unknown[] = [];
  const order = { id: "order", state: "kept", currency: "VND", payment_reviews: [], operator_store_id: 2, cash: null, shipments: [], transfers: [], returns: [], units: [], pickup: { store_id: 2, starts_at: slot, state: "booked", trade_in_refund_minor: 4_500_000,
    trade_in_visits: [{ id: "v1", name: "Fitting", starts_at: slot, ends: true }, { id: "v2", name: "Quick check", starts_at: slot, ends: false }] },
    trade_in: { id: "t1", bike: "Old Trek", condition: "Scratched", photo_ids: [], amount_minor: 2_000_000, currency: "VND", store_id: 1 } };
  await mock(page, baseURL, (path, _method, body) => {
    if (path === "/me") return { json: { role: "staff", email: "staff@example.test" } };
    if (path === "/stores") return { json: stores };
    if (path === "/admin/orders/order") return { json: order };
    if (path === "/admin/orders/order/collect" || path === "/admin/orders/order/trade-in-refusal") { sent.push(body); return { json: {} }; }
  });
  await page.addInitScript((value) => { localStorage.setItem("tori-locale", value); }, locale);
  await page.goto("/admin/orders/order");
  const collected = page.getByRole("button", { name: vi ? "Xác nhận đã nhận hàng" : "Mark collected" });
  await expect(collected).toBeDisabled();
  const refuse = page.getByRole("button", { name: vi ? "Không giao xe và hủy đơn" : "Do not hand over, cancel the order" });
  await expect(refuse).toBeDisabled();
  await page.getByLabel(vi ? "Vấn đề" : "Problem").selectOption("does_not_match");
  await page.getByLabel(vi ? "Khách còn giữ xe cũ không?" : "Does the customer still have the old bike?").selectOption("yes");
  await page.getByLabel(vi ? "Lý do (khách đọc được)" : "Reason (the customer reads it)").fill("Cracked");
  await refuse.click();
  const question = page.getByRole("alertdialog");
  await expect(question).toContainText(vi ? "4.500.000" : "4,500,000");
  await expect(question).toContainText(vi ? "Không thể hoàn tác" : "cannot be undone");
  await expect(question).toContainText(vi ? /bị hủy và hoàn tiền cùng đơn: Fitting \([^)]+\)\. .*vẫn giữ và không hoàn tiền: Quick check \(/ : /cancelled and refunded with the order: Fitting \([^)]+\)\. .*kept and not refunded: Quick check \(/);
  expect(sent).toEqual([]);
  await question.getByRole("button", { name: vi ? "Không giao xe và hủy đơn" : "Do not hand over, cancel the order" }).click();
  await expect.poll(() => sent).toEqual([{ problem: "does_not_match", reason: "Cracked", customer_has_bike: true }]);
  await page.getByRole("checkbox", { name: vi ? "Khách đã mang xe cũ đến và xe đúng như báo giá" : "The old bike is here and matches the quote" }).check();
  await collected.click();
  await question.getByRole("button", { name: vi ? "Xác nhận đã nhận hàng" : "Mark collected" }).click();
  await expect.poll(() => sent.at(-1)).toEqual({ trade_in_confirmed: true });
});

for (const locale of ["vi", "en"] as const) test(`a typed reason stays when the question window is gone after a release (${locale})`, async ({ page, baseURL }) => {
  const vi = locale === "vi";
  const order = { id: "order", state: "kept", currency: "VND", payment_reviews: [], operator_store_id: 2, cash: null, shipments: [], transfers: [], returns: [], units: [], pickup: { store_id: 2, starts_at: slot, state: "booked", trade_in_refund_minor: 0, trade_in_visits: [] },
    trade_in: { id: "t1", bike: "Old Trek", condition: "Scratched", photo_ids: [], amount_minor: 2_000_000, currency: "VND", store_id: 1 } };
  await mock(page, baseURL, (path) => {
    if (path === "/me") return { json: { role: "staff", email: "staff@example.test" } };
    if (path === "/stores") return { json: stores };
    if (path === "/admin/orders/order") return { json: order };
  });
  await page.route("**/assets/Dialog-*.js", (route) => route.fulfill({ status: 404, body: "" }));
  await page.addInitScript((value) => { localStorage.setItem("tori-locale", value); }, locale);
  await page.goto("/admin/orders/order");
  await page.getByLabel(vi ? "Vấn đề" : "Problem").selectOption("does_not_match");
  await page.getByLabel(vi ? "Khách còn giữ xe cũ không?" : "Does the customer still have the old bike?").selectOption("yes");
  const reason = page.getByLabel(vi ? "Lý do (khách đọc được)" : "Reason (the customer reads it)");
  await reason.fill("Cracked");
  await page.getByRole("button", { name: vi ? "Không giao xe và hủy đơn" : "Do not hand over, cancel the order" }).click();
  await expect(page.getByRole("alert").filter({ hasText: vi ? "Không mở được cửa sổ này." : "This window could not open." })).toBeVisible();
  await expect(reason).toHaveValue("Cracked");
  await reason.fill("Cracked frame");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});

for (const locale of ["vi", "en"] as const) test(`cash for a bike with an old bike in part payment waits for the check of the old one (${locale})`, async ({ page, baseURL }) => {
  const vi = locale === "vi";
  const sent: unknown[] = [];
  const order = { id: "order", state: "kept", currency: "VND", payment_reviews: [], operator_store_id: 2, cash: { state: "cash_due", amount_minor: 4_500_000 }, shipments: [], transfers: [], returns: [], units: [], pickup: { store_id: 2, starts_at: slot, state: "booked", trade_in_refund_minor: 0, trade_in_visits: [] },
    trade_in: { id: "t1", bike: "Old Trek", condition: "Scratched", photo_ids: [], amount_minor: 2_000_000, currency: "VND", store_id: 1 } };
  await mock(page, baseURL, (path, _method, body) => {
    if (path === "/me") return { json: { role: "staff", email: "staff@example.test" } };
    if (path === "/stores") return { json: stores };
    if (path === "/admin/orders/order") return { json: order };
    if (path === "/admin/orders/order/cash/pickup") { sent.push(body); return { json: {} }; }
  });
  await page.addInitScript((value) => { localStorage.setItem("tori-locale", value); }, locale);
  await page.goto("/admin/orders/order");
  const cash = page.getByRole("region", { name: vi ? "Tiền mặt" : "Cash" });
  const take = cash.getByRole("button", { name: vi ? /^Thu \d/ : /^Collect / });
  await expect(take).toBeDisabled();
  // One box only: the pickup panel has no collection of its own while cash is due.
  await page.getByRole("checkbox", { name: vi ? "Khách đã mang xe cũ đến và xe đúng như báo giá" : "The old bike is here and matches the quote" }).check();
  await take.click();
  await page.getByRole("alertdialog").getByRole("button", { name: vi ? /^Đã thu / : /^Received / }).click();
  await expect.poll(() => sent).toEqual([{ action: "collect", amount_minor: 4_500_000, trade_in_confirmed: true }]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});

for (const locale of ["vi", "en"] as const) for (const cash of [true, false]) test(`the desk does not ask again for an old bike the shop has, ${cash ? "cash due" : "paid"} (${locale})`, async ({ page, baseURL }) => {
  const vi = locale === "vi";
  const sent: unknown[] = [];
  const first = "3f0e8c1a-5b7d-4a52-9c7e-2d1f6b8a9e40";
  const order = { id: "order", state: "kept", currency: "VND", payment_reviews: [], operator_store_id: 2, cash: cash ? { state: "cash_due", amount_minor: 4_500_000 } : null, shipments: [], transfers: [], returns: [], units: [], pickup: { store_id: 2, starts_at: slot, state: "booked", trade_in_refund_minor: null, trade_in_visits: [] },
    trade_in: { id: "t1", bike: "Old Trek", condition: "Scratched", photo_ids: [], amount_minor: 2_000_000, currency: "VND", store_id: 1, received_order_id: first } };
  await mock(page, baseURL, (path, _method, body) => {
    if (path === "/me") return { json: { role: "staff", email: "staff@example.test" } };
    if (path === "/stores") return { json: stores };
    if (path === "/admin/orders/order") return { json: order };
    if (path === "/admin/orders/order/cash/pickup" || path === "/admin/orders/order/collect") { sent.push(body); return { json: {} }; }
  });
  await page.addInitScript((value) => { localStorage.setItem("tori-locale", value); }, locale);
  await page.goto("/admin/orders/order");
  const code = first.slice(0, 8).toUpperCase();
  await expect(page.getByText(vi ? `Đã nhận xe cũ cùng đơn ${code}` : `Old bike already received with order ${code}`)).toHaveCount(1);
  await expect(page.getByRole("checkbox")).toHaveCount(0);
  await expect(page.getByRole("button", { name: vi ? "Không giao xe và hủy đơn" : "Do not hand over, cancel the order" })).toHaveCount(0);
  const handedOver = vi ? "Xác nhận đã nhận hàng" : "Mark collected";
  await page.getByRole("button", { name: cash ? vi ? /^Thu \d/ : /^Collect / : handedOver }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: cash ? vi ? /^Đã thu / : /^Received / : handedOver }).click();
  await expect.poll(() => sent).toEqual([cash ? { action: "collect", amount_minor: 4_500_000 } : null]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});

for (const locale of ["vi", "en"] as const) test(`the terms say when a credit gets new days and what a return does to the free visit (${locale})`, async ({ page, baseURL }) => {
  const vi = locale === "vi";
  await mock(page, baseURL, () => undefined);
  await page.addInitScript((value) => { localStorage.setItem("tori-locale", value); }, locale);
  await page.goto("/terms");
  await expect(page.getByText(vi ? "khoản thu cũ có hiệu lực thêm 30 ngày kể từ ngày được trả lại" : "it is valid for 30 new days from the day it comes back")).toBeVisible();
  await expect(page.getByText(vi ? "Khi trả xe xong, lịch bảo dưỡng năm đầu đã đặt cho xe đó bị hủy" : "Once a bike is returned, its booked first-year visit is cancelled")).toBeVisible();
  await page.goto("/returns");
  await expect(page.getByText(vi ? "thêm 30 ngày nếu cửa hàng đã nhận xe cũ" : "for 30 new days if the store already has the old bike")).toBeVisible();
});

const refused = {
  vi: { cancelled: "Cửa hàng đã hủy đơn hàng này khi bạn đến nhận xe.", why: "xe cũ không đúng như báo giá", absent: "bạn không mang xe cũ đến", reason: "Lý do: Khung bị nứt", refund: /Bạn được hoàn tổng cộng 4\.650\.000\s₫/, nothing: "Không có khoản tiền nào phải hoàn.", kept: "Bạn dùng lại được khoản thu cũ", ended: "Khoản thu cũ đã kết thúc", gone: /Lịch xưởng đã hủy và được hoàn tiền: Lắp phụ kiện/, stays: /Lịch xưởng đã tiếp nhận hoặc đã xong, vẫn giữ và không hoàn tiền: Kiểm tra nhanh/, state: "Xưởng đã hủy", headline: "Đã hủy" },
  en: { cancelled: "The store cancelled this order when you came to collect the bike.", why: "the old one did not match its quote", absent: "you did not bring the old one", reason: "Reason: Khung bị nứt", refund: /You get back ₫4,650,000 in total/, nothing: "There is no money to refund.", kept: "You can use the credit on another order", ended: "The trade-in credit has ended", gone: /Workshop visits cancelled and refunded: Lắp phụ kiện/, stays: /Workshop visits already checked in or done, kept and not refunded: Kiểm tra nhanh/, state: "Cancelled by shop", headline: "Cancelled" },
};
for (const locale of ["vi", "en"] as const) for (const paid of [true, false]) test(`the customer reads that the order was cancelled at the handover, ${paid ? "with the refund and the visits" : "with nothing to refund"} (${locale})`, async ({ page, baseURL }) => {
  const words = refused[locale];
  const work = (id: string, name: string, state: string) => ({ id, name, state, starts_at: slot, net_minor: 150_000 });
  const order = { id: "3f0e8c1a-5b7d-4a52-9c7e-2d1f6b8a9e40", state: "kept", payment_status: paid ? "paid" : "unpaid", cancelled: true, currency: "VND", total_minor: paid ? 4_800_000 : 4_500_000, cash: paid ? null : { method: "cash_pickup", state: "void", amount_minor: 4_500_000 }, fee_minor: 0, discount_minor: 0, trade_in_minor: 2_000_000,
    trade_in_refusal: { problem: paid ? "does_not_match" : "not_brought", reason: "Khung bị nứt", credit_kept: paid },
    refunds: paid ? [{ amount_minor: 4_500_000, status: "due", includes_delivery_fee: false }, { amount_minor: 150_000, status: "due", includes_delivery_fee: false }] : [],
    shipments: [], transfers: [], lines: [], units: [], appointment: { slot_id: 1, state: "released", starts_at: slot, ready: false }, pickup_store_id: 2, can_book: false, workshop_management: true,
    workshop: paid ? [work("v1", "Lắp phụ kiện", "cancelled_by_shop"), work("v2", "Kiểm tra nhanh", "checked_in")] : [] };
  await mock(page, baseURL, (path) => {
    if (path === "/stores") return { json: stores };
    if (path === `/orders/${order.id}`) return { json: order };
  });
  await page.addInitScript((value) => { localStorage.setItem("tori-locale", value); }, locale);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`/orders/${order.id}`);
  const notice = page.locator(".notice").filter({ hasText: words.cancelled });
  await expect(notice).toContainText(paid ? words.why : words.absent);
  await expect(notice).toContainText(words.reason);
  await expect(notice).toContainText(paid ? words.refund : words.nothing);
  await expect(notice).toContainText(paid ? words.kept : words.ended);
  await expect(page.getByRole("status").filter({ hasText: words.headline })).toBeVisible();
  if (paid) {
    await expect(notice).toContainText(words.gone);
    await expect(notice).toContainText(words.stays);
    await expect(page.getByRole("listitem").filter({ hasText: "Lắp phụ kiện" })).toContainText(words.state);
  } else await expect(notice).not.toContainText(locale === "vi" ? "Lịch xưởng" : "Workshop");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});

for (const locale of ["vi", "en"] as const) test(`an order with a trade-in shows the price it starts from and asks for the old bike while it is open (${locale})`, async ({ page, baseURL }) => {
  const vi = locale === "vi";
  const order = { id: "3f0e8c1a-5b7d-4a52-9c7e-2d1f6b8a9e40", state: "kept", payment_status: "unpaid", currency: "VND", total_minor: 11_790_000, cash: { method: "cash_pickup", state: "cash_due", amount_minor: 11_790_000 }, fee_minor: 0, discount_minor: 0, trade_in_minor: 3_000_000, bring_old_bike: true,
    refunds: [], shipments: [], transfers: [], lines: [], units: [], appointment: { slot_id: 1, state: "booked", starts_at: slot, ready: false }, pickup_store_id: 2, can_book: false, workshop_management: true, workshop: [] };
  await mock(page, baseURL, (path) => {
    if (path === "/stores") return { json: stores };
    if (path === `/orders/${order.id}`) return { json: order };
  });
  await page.addInitScript((value) => { localStorage.setItem("tori-locale", value); }, locale);
  await page.goto(`/orders/${order.id}`);
  const bring = page.getByText(vi ? "Mang xe cũ khi đến nhận xe mới." : "Bring the old bike when you come to collect the new one.");
  await expect(bring).toBeVisible();
  const amount = (label: string) => page.locator(".checkout-totals dt", { hasText: label }).locator("xpath=following-sibling::dd[1]");
  await expect(amount(vi ? "Giá trước khi trừ" : "Price before credit")).toHaveText(vi ? /^14\.790\.000\s₫$/ : "₫14,790,000");
  await expect(amount(vi ? "Trừ khoản thu cũ" : "Trade-in credit")).toHaveText(vi ? /^3\.000\.000\s₫$/ : "₫3,000,000");
  await expect(page.getByText(vi ? /Hãy trả 11\.790\.000\s₫ tiền mặt/ : /Pay ₫11,790,000 in cash/)).toBeVisible();
  // Once the store has the old bike there is nothing left to bring.
  order.bring_old_bike = false;
  await page.reload();
  await expect(amount(vi ? "Giá trước khi trừ" : "Price before credit")).toBeVisible();
  await expect(bring).toHaveCount(0);
});

const desk = {
  vi: { panel: "Thu cũ đổi mới", credit: /^Old Trek 2019 · 2\.000\.000\s₫$/, store: "Cửa hàng báo giá: Tori Hà Nội", used: "Đã dùng cho đơn hàng", quoted: "Đã báo giá", collected: "Xác nhận đã nhận hàng", photo: "Ảnh 2" },
  en: { panel: "Trade-in", credit: "Old Trek 2019 · ₫2,000,000", store: "Quoted by: Tori Hanoi", used: "Used on an order", quoted: "Quoted", collected: "Mark collected", photo: "Photo 2" },
};
for (const locale of ["vi", "en"] as const) {
  test(`the desk order shows its trade-in and the used credit links to it (${locale})`, async ({ page, baseURL }, testInfo) => {
    const text = desk[locale];
    const row = { id: "t1", store_id: 1, bike: "Old Trek 2019", condition: "Scratched", status: "quoted", credit_vnd: 2_000_000, note: null, order_id: "order", order_open: true, requested_at: slot, revision: 2, photo_ids: [], usable: false, customer_email: "open@example.test" };
    const order = { id: "order", state: "kept", payment_reviews: [], operator_store_id: 2, cash: null, shipments: [], transfers: [], returns: [], pickup: { store_id: 2, starts_at: slot, state: "booked" },
      units: [{ id: "unit", last_event_id: 1, owned_bike: null, name: "Sirrus", sku: "SIR-M", size: "M", finish: "Gloss", disposition: "active" }], trade_in: { id: "t1", bike: "Old Trek 2019", condition: "Scratched top tube", photo_ids: ["p1", "p2"], amount_minor: 2_000_000, currency: "VND", store_id: 1 } };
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
    // Staff compare the bike in front of them with what the other store saw.
    await expect(panel.getByText("Scratched top tube")).toBeVisible();
    await expect(panel.getByRole("link", { name: text.photo })).toHaveAttribute("href", "/api/admin/trade-ins/t1/photos/p2");
    await expect(page.getByRole("button", { name: text.collected })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(await page.evaluate(() => innerWidth));
    await page.screenshot({ path: testInfo.outputPath(`desk-order-${locale}.png`), fullPage: true });
  });
}

test("a list of test rides that was cut short leads to all bikes", async ({ page, baseURL }) => {
  const bike = { sku: "SIR-M", product: "sirrus", name_en: "Sirrus", name_vi: "Sirrus", size: "M", finish: "Gloss", store_id: 1, available: 1 };
  let count = 499;
  await mock(page, baseURL, (path) => {
    if (path === "/stores") return { json: stores };
    if (path === "/test-rides/bikes") return { json: Array.from({ length: count }, (_, index) => ({ ...bike, variant_id: index + 1 })) };
    if (path === "/workshop/availability") return { json: { starts_at: [slot], service_revision: 1 } };
  });
  await page.goto("/test-ride");
  await expect(page.getByLabel("Bike and size")).toBeVisible();
  await expect(page.getByRole("link", { name: "See all bikes" })).toHaveCount(0);
  count = 500;
  await page.reload();
  await expect(page.getByRole("link", { name: "See all bikes" })).toHaveAttribute("href", "/bikes");
});
