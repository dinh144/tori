import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";
import { setLanguage } from "./preferences";
import { underBird } from "./under-bird";

// The page may still load a list when its test ends; without this wait route.fetch fails on the closed page.
test.afterEach(({ page }) => page.unrouteAll({ behavior: "wait" }));

test("the size finder opens at the bike's own chart and keeps the chosen colour", async ({ page }) => {
  await page.goto("/bikes/giant-defy-advanced-2");
  const colours = page.locator(".finishes:not(.product-sizes) input");
  await expect(colours.nth(1)).toBeAttached();
  const other = page.locator(".finishes:not(.product-sizes) input:not(:checked)").first();
  const colour = await other.getAttribute("value");
  await page.locator(".finishes:not(.product-sizes) label").filter({ has: page.locator(`input[value="${colour}"]`) }).click();
  const chosen = page.locator(`.finishes:not(.product-sizes) input[value="${colour}"]`);
  await expect(chosen).toBeChecked();
  const size = await page.locator(".product-sizes input:checked").getAttribute("value");
  await page.getByRole("link", { name: "Tìm cỡ", exact: true }).click();
  await expect.soft(page.getByLabel("Mẫu tham khảo")).toHaveValue("road");
  await page.goBack();
  await expect.soft(chosen).toBeChecked();
  await expect.soft(page.locator(".product-sizes input:checked")).toHaveValue(size!);

  await page.goto("/bikes/giant-talon-1");
  await page.getByRole("link", { name: "Tìm cỡ", exact: true }).click();
  await expect.soft(page.getByLabel("Mẫu tham khảo")).toHaveValue("mountain");
  await page.goto("/bikes/trek-fx-2-gen-4");
  await expect(page.locator(".size-hint")).toBeVisible();
  await expect.soft(page.getByRole("link", { name: "Tìm cỡ", exact: true })).toHaveCount(0);
});

/** The shop's own prices at a fixed rate of 25,000 dong; the test database holds no rate. */
async function dollars(page: Page, rate: { vnd_per_usd?: string } = { vnd_per_usd: "25000" }) {
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  await page.route("**/api/services", async (route) => {
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...await response.json(), usd_rate: { source: "Test", effective_on: "2026-12-25", ...rate } } });
  });
  await page.route(/\/api\/(bikes|products)\?/, async (route) => {
    const response = await route.fetch();
    const cards = await response.json() as { from_price_vnd: number | null }[];
    await route.fulfill({ response, json: cards.map((card) => ({
      ...card, from_price_usd_minor: card.from_price_vnd && Math.round(card.from_price_vnd / 250), usd_rate: { source: "Test", effective_on: "2026-12-25", ...rate },
    })) });
  });
}

test("the price filter takes dollars on an English page", async ({ page, isMobile }) => {
  await dollars(page);
  await page.goto("/bikes");
  await expect(page.locator(".shop-tile").first()).toBeVisible();
  if (isMobile) await page.getByRole("button", { name: /^Filters/ }).click();
  const most = page.getByRole("textbox", { name: "Maximum price (USD)" });
  await most.fill("1000");
  await expect(most).toHaveValue("1000");
  await expect(page).toHaveURL(/max_price_vnd=250001\d\d$/);
  const high = page.getByRole("slider", { name: "Maximum price (USD)" });
  const low = page.getByRole("slider", { name: "Minimum price (USD)" });
  await expect(high).toHaveAttribute("aria-valuenow", "1000");
  await low.press("End");
  await expect(low).toHaveAttribute("aria-valuenow", "1000");
  await expect(page).toHaveURL((url) =>
    url.searchParams.get("min_price_vnd") === "24999875" && url.searchParams.get("max_price_vnd") === "25000124");
  // The lower handle cannot cross the upper handle.
  await low.press("ArrowRight");
  await expect(low).toHaveAttribute("aria-valuenow", "1000");
  await expect(page.getByText("The minimum price is above the maximum.")).toHaveCount(0);
  await low.press("Home");
  await expect(page).not.toHaveURL(/min_price_vnd/);
  if (isMobile) await page.getByRole("button", { name: /^Show bikes/ }).click();
  await expect(page.getByRole("button", { name: "Remove filter: Up to $1,000.00" })).toBeVisible();
  await expect(page.locator("ul.shop-list")).not.toHaveAttribute("aria-busy", "true");
  const prices = await page.locator(".shop-tile > strong").allTextContents();
  expect(prices.length).toBeGreaterThan(0);
  for (const price of prices) expect(Number(price.replace(/[^\d.]/g, ""))).toBeLessThanOrEqual(1000);
});

test("a USD handle cannot cross a saved VND bound rounded to the same dollar", async ({ page, isMobile }) => {
  await dollars(page);
  await page.goto("/bikes?max_price_vnd=24990000");
  if (isMobile) await page.getByRole("button", { name: /^Filters/ }).click();
  const high = page.getByRole("slider", { name: "Maximum price (USD)" });
  const low = page.getByRole("slider", { name: "Minimum price (USD)" });
  await expect(high).toHaveAttribute("aria-valuenow", "1000");
  await expect(low).toBeEnabled();
  await low.press("End");
  await expect(page).toHaveURL((url) =>
    url.searchParams.get("min_price_vnd") === "24990000" && url.searchParams.get("max_price_vnd") === "24990000");
  await expect(page.getByText("The minimum price is above the maximum.")).toHaveCount(0);
});

test("an English page shows the bench and the workshop in the dollars that checkout charges", async ({ page }) => {
  await dollars(page);
  await page.goto("/bench");
  await expect.soft(page.getByTestId("bench-total")).toHaveText(/^\$[\d,]+\.\d\d$/);
  await page.goto("/");
  const prices = (kicker: string) => page.locator(kicker).filter({ hasNotText: /free/i });
  await expect(prices(".jobs b").first()).toHaveText(/^\$[\d,]+\.\d\d$/);
  await expect(page.locator(".jobs b").filter({ hasText: "₫" })).toHaveCount(0);
  await page.goto("/workshop");
  await expect(prices(".workshop-service-list .workshop-service-facts").first()).toHaveText(/ · \$[\d,]+\.\d\d$/);
  await expect(page.locator(".workshop-service-list .workshop-service-facts").filter({ hasText: "₫" })).toHaveCount(0);
  await expect(page.locator("main").getByText("USD prices are estimates.")).toBeVisible();
});

test("without the rate from an older server the filter and the bench stay in dong", async ({ page, isMobile }) => {
  await dollars(page, {});
  await page.goto("/bench");
  await expect(page.getByTestId("bench-total")).toHaveText(/^₫[\d,]{6,}$/);
  await page.goto("/bikes?max_price_vnd=25000124");
  await expect(page.locator(".shop-tile").first()).toBeVisible();
  await expect(page.getByRole("button", { name: "Remove filter: Up to ₫25,000,124" })).toBeVisible();
  if (isMobile) await page.getByRole("button", { name: /^Filters/ }).click();
  await expect(page.getByRole("textbox", { name: "Maximum price (VND)" })).toHaveValue("25000124");
});

test("each page names its tab, and clothes have a plain cart button", async ({ page }) => {
  await page.goto("/");
  await expect.soft(page).toHaveTitle("Cửa hàng xe đạp | Tori");
  await page.goto("/stores");
  await expect.soft(page).toHaveTitle("Cửa hàng | Tori");
  for (const [path, title] of [["/terms", "Điều khoản"], ["/shipping", "Giao hàng"], ["/returns", "Đổi trả"], ["/no-such-page", "Không tìm thấy trang."]]) {
    await page.goto(path);
    await expect.soft(page).toHaveTitle(`${title} | Tori`);
  }
  await expect.soft(page.locator("main").getByRole("link", { name: "Xem tất cả xe" })).toHaveAttribute("href", "/bikes");
  await page.goto("/bikes/giant-talon-1");
  await expect.soft(page).toHaveTitle(/Talon 1.* \| Tori$/);
  await page.locator(".back-link").click();
  await expect.soft(page).toHaveTitle("Xe đạp | Tori");
  await page.goto("/gear/giant-podium-gel-gloves");
  await expect.soft(page).toHaveTitle(/Gloves.* \| Tori$/);
  await expect.soft(page.locator(".product-buy").getByRole("button", { name: "Thêm vào giỏ", exact: true })).toBeVisible();
});

test("an unknown product leads on to both gear pages", async ({ page }) => {
  await page.goto("/gear/no-such-gear");
  await expect(page.getByRole("heading", { level: 1, name: "Không tìm thấy sản phẩm." })).toBeVisible();
  const main = page.locator("main");
  await expect(main.getByRole("link", { name: "Đồ đi xe" })).toHaveAttribute("href", "/riding-gear");
  await expect(main.getByRole("link", { name: "Phụ tùng & dụng cụ" })).toHaveAttribute("href", "/parts-tools");
});

test("an unknown page leads home or to the product search", async ({ page }) => {
  await page.goto("/no-such-page");
  const main = page.locator("main");
  await expect(main.getByRole("link", { name: "Về trang chủ" })).toHaveAttribute("href", "/");
  await main.getByRole("button", { name: "Tìm sản phẩm" }).press("Enter");
  await expect(page.getByRole("textbox", { name: "Tên, hãng hoặc mã hàng (SKU)" })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(main.getByRole("button", { name: "Tìm sản phẩm" })).toBeFocused();
});

test("an unknown bike leads back to the list", async ({ page }) => {
  await page.goto("/bikes/no-such-bike");
  await expect(page.getByRole("heading", { name: "Không tìm thấy xe." })).toBeVisible();
  await page.getByRole("link", { name: "Xem tất cả xe" }).click();
  await expect(page).toHaveURL(/\/bikes$/);
});

test("the size text sits below plain controls, the rate line keeps the margin and black photos are lit", async ({ page }) => {
  await dollars(page);
  await page.goto("/bikes/trek-fx-2-gen-4");
  await expect.soft(page.locator(".product-sizes")).toBeVisible();
  await expect.soft(page.locator(".size-hint")).toBeVisible();
  await expect.soft(page.locator(".view-thumb img").nth(1)).toHaveAttribute("data-dark", "");
  await expect.soft(page.locator(".view-thumb img").first()).not.toHaveAttribute("data-dark", "");
  await page.goto("/bikes");
  const credit = page.locator("main small").filter({ hasText: "USD prices are estimates." });
  await expect(credit).toBeVisible();
  expect.soft((await credit.boundingBox())!.x).toBeGreaterThanOrEqual(16);
});

test("the pages of a Google or Facebook sign-up speak Vietnamese", async ({ page }) => {
  await page.goto("/account/social-check");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Kiểm tra email để tiếp tục");
  await page.goto("/account/social-confirm");
  await expect(page.locator("main")).toContainText("Mở liên kết trong trình duyệt đã dùng để đăng ký.");
  for (const [status, message] of [[409, "Mở liên kết trong trình duyệt đã dùng để đăng ký."], [400, "Không thể xác nhận liên kết này."]] as const) {
    await page.route("**/api/auth/social/confirm", (route) => route.fulfill({ status, json: {} }));
    await page.goto("/account/social-check");
    await page.goto("/account/social-confirm#token=fixture");
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Xác nhận email");
    await expect(page.locator("main")).toContainText("Chỉ xác nhận nếu chính bạn đã bắt đầu đăng ký tài khoản này.");
    await page.getByRole("button", { name: "Xác nhận đăng ký" }).click();
    await expect(page.getByRole("alert")).toHaveText(message);
    await expect(page.locator("main").getByRole("link", { name: "Quay lại đăng nhập" })).toHaveAttribute("href", "/account/login");
  }
});

test("only an order with a bike links to a handover card", async ({ page }) => {
  const row = { state: "kept", cancelled: false, currency: "VND", total_minor: 295000 };
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "buyer@example.test", role: "customer" } }));
  await page.route("**/api/me/orders", (route) => route.fulfill({ json: [{ ...row, order_id: "bottle", has_bike: false }, { ...row, order_id: "bike", has_bike: true }] }));
  await page.goto("/account");
  await expect(page.getByRole("link", { name: "Phiếu bàn giao" })).toHaveCount(1);
  await expect(page.getByRole("link", { name: "Phiếu bàn giao" })).toHaveAttribute("href", "/orders/bike/handover");
});

for (const [locale, bike, visit] of [
  ["vi", "20 thg 12, 2026 · Escape 3 · 3 sản phẩm", "24 thg 12, 2026 · Kiểm tra nhanh"],
  ["en", "Dec 20, 2026 · Escape 3 · 3 items", "Dec 24, 2026 · Quick check"],
]) test(`the account list names an order by its day and goods in ${locale}`, async ({ page }) => {
  const row = { state: "kept", cancelled: false, has_bike: false, currency: "VND", total_minor: 295000 };
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "buyer@example.test", role: "customer" } }));
  await page.route("**/api/me/orders", (route) => route.fulfill({ json: [
    { ...row, order_id: "goods", placed_at: "2026-12-19T18:00:00Z", name_en: "Escape 3", name_vi: "Escape 3", item_count: 3 },
    { ...row, order_id: "visit", placed_at: "2026-12-24T03:00:00Z", name_en: "Quick check", name_vi: "Kiểm tra nhanh", item_count: 0 },
    { ...row, order_id: "old", placed_at: null, name_en: null, name_vi: null, item_count: 0 },
  ] }));
  await page.goto("/account");
  const list = page.locator(".account-orders > li");
  await expect(list.first()).toContainText(bike.replace(" · ", ""));
  await expect(list.nth(1).getByRole("link")).toHaveAccessibleName(visit);
  await expect(list.last().getByRole("link")).toHaveAccessibleName("OLD");
  await expect(list.first()).toContainText("GOODS");
});

test("the day of the exchange rate and of a checked price reads like every other date", async ({ page }) => {
  await dollars(page);
  await page.goto("/bikes");
  await expect(page.locator("main small time")).toHaveText("Dec 25, 2026");
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
  await page.route("**/api/admin/products/bike?*", (route) => route.fulfill({ json: { slug: "bike", kind: "bike", category: "city", lifecycle: "active", revision: 1, translations: {}, stock: [],
    provenance: { id: "bike", price: { vnd: 19900000, source: { accessed_on: "2026-12-15" } } } } }));
  await page.goto("/admin/products/bike");
  await expect(page.locator(".admin-panel p").filter({ hasText: "19,900,000" })).toContainText("Dec 15, 2026");
});

test("the cart names a workshop service, not its code", async ({ page }) => {
  await page.route("**/api/cart", (route) => route.fulfill({ json: { checkout_id: "fixture", revision: 2, usd_rate: null, lines: [],
    services: [{ id: "visit", service: "quick-check", store_id: 1, starts_at: "2099-06-01T03:00:00Z" }] } }));
  await page.goto("/cart");
  await expect(page.locator(".cart-service strong")).toHaveText("Kiểm tra nhanh");
  await setLanguage(page, "en");
  await expect(page.locator(".cart-service strong")).toHaveText("Quick Check");
});

test("choosing a workshop service brings its times into view", async ({ page }) => {
  await page.goto("/workshop");
  await page.getByRole("button", { name: /^Lắp ráp và kiểm tra/ }).click();
  const service = page.getByRole("region", { name: "Chọn lịch hẹn" }).getByRole("heading", { name: "Lắp ráp và kiểm tra" });
  await expect(service).toBeInViewport();
  await expect(service).toBeFocused();
});

test("the desk shows whole buttons in a long support queue", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "staff@example.test", role: "staff" } }));
  const threads = Array.from({ length: 8 }, (_, index) => ({ id: `${index}0000000-0000-4000-8000-000000000001`, assigned: false, position: index + 1, closed: false, created_at: "2026-12-25T02:00:00Z" }));
  await page.route("**/api/support/**", (route) => route.fulfill({ json: route.request().url().endsWith("/hours")
    ? { revision: 0, week: Array(7).fill(null), holidays: {} } : { role: "staff", order_id: null, threads, open: false, next_open: null } }));
  await page.goto("/admin/support");
  const queued = page.getByRole("button", { name: /^Mở trò chuyện/ });
  await expect(queued).toHaveCount(8);
  for (const button of await queued.all()) expect(await button.evaluate((node) => node.scrollHeight - node.clientHeight)).toBeLessThanOrEqual(1);
});

test("the desk brings a chosen booking into view", async ({ page }) => {
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "staff@example.test", role: "staff" } }));
  const booking = (index: number) => ({ id: `visit-${index}`, service_code: "test-ride", name: "Test Ride", name_vi: "Đạp thử xe", name_en: "Test Ride", state: "booked", revision: 1, starts_at: "2099-06-01T03:00:00Z", ends_at: "2099-06-01T03:30:00Z" });
  await page.route("**/api/admin/workshop/assessments?*", (route) => route.fulfill({ json: Array.from({ length: 30 }, (_, index) => booking(index)) }));
  await page.goto("/admin/workshop/assessments");
  await page.getByRole("button", { name: /\bvisit-0\b/ }).click();
  await expect(page.getByRole("heading", { level: 2, name: /^Đạp thử xe/ })).toBeInViewport();
});

test("a signed-in member of staff learns why the cart does not open", async ({ page }) => {
  await page.route("**/api/cart", (route) => route.fulfill({ status: 401, json: { detail: { code: "customer_session_required" } } }));
  for (const path of ["/cart", "/checkout"]) {
    await page.goto(path);
    await expect(page.locator("main")).toContainText("Tài khoản nhân viên không có giỏ hàng. Hãy đăng xuất ở trang Tài khoản để mua hàng.");
    await expect(page.getByRole("button", { name: "Tải lại giỏ hàng" })).toHaveCount(0);
  }
});

for (const [locale, wrong, broken] of [
  ["vi", "Email hoặc mật khẩu chưa đúng.", "Chưa đăng nhập được. Hãy thử lại sau ít phút."],
  ["en", "Incorrect email or password.", "Could not sign you in. Try again in a few minutes."],
] as const) test(`a refused sign-in says what to do and not whether the account exists in ${locale}`, async ({ page }) => {
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  let status = 401;
  await page.route("**/api/auth/login", (route) => route.fulfill({ status, json: { detail: "Account does not exist" } }));
  await page.goto("/account/login");
  const email = page.locator("input[name=email]");
  await email.fill("buyer@example.test");
  await page.locator("input[name=password]").fill("a wrong password");
  await page.locator("main form button[type=submit]").click();
  const alert = page.locator("main form").getByRole("alert");
  await expect(alert).toHaveText(wrong);
  expect((await alert.boundingBox())!.y).toBeLessThan((await email.boundingBox())!.y);
  await expect(email).toHaveValue("buyer@example.test");
  await expect(page.locator("main form").getByRole("link", { name: locale === "vi" ? "Quên mật khẩu?" : "Forgot your password?" })).toHaveAttribute("href", "/account/forgot");
  await expect(page).toHaveURL(/\/account\/login$/);
  status = 429;
  await page.locator("main form button[type=submit]").click();
  await expect(alert).toHaveText(broken);
});

test("rescheduling opens on the day of the visit, or today when that day is over", async ({ page }) => {
  const visit = { id: "visit", name: "Quick Check", store_id: 1, store_name_en: "Hanoi", store_name_vi: "Hà Nội", service_code: "quick-check", revision: 1, state: "booked" };
  const days: (string | null)[] = [];
  await page.route("**/api/workshop/availability?*", (route) => {
    const day = new URL(route.request().url()).searchParams.get("day");
    days.push(day);
    // A free time on every day: with none the picker goes on to the next day.
    return route.fulfill({ json: { starts_at: [`${day}T03:00:00Z`], service_revision: 1 } });
  });
  const date = page.locator("input[type=date]");
  // 18:00 UTC is already the next day in Vietnam.
  await page.route("**/api/bookings/visit", (route) => route.fulfill({ json: { ...visit, starts_at: "2099-06-01T18:00:00Z", ends_at: "2099-06-01T18:30:00Z" } }));
  await page.goto("/workshop/bookings/visit");
  await page.getByRole("button", { name: "Đổi lịch" }).click();
  await expect(date).toHaveValue("2099-06-02");
  await expect.poll(() => [...new Set(days)]).toEqual(["2099-06-02"]);
  await page.route("**/api/bookings/visit", (route) => route.fulfill({ json: { ...visit, starts_at: "2020-06-01T03:00:00Z", ends_at: "2020-06-01T03:30:00Z" } }));
  await page.reload();
  await page.getByRole("button", { name: "Đổi lịch" }).click();
  await expect(date).toHaveValue((await date.getAttribute("min"))!);
});

for (const [answers, notice] of [
  [[503, 201], "Đã gửi yêu cầu. Báo giá của cửa hàng sẽ hiện ở đây."],
  [[503, 503], "Không thể hoàn tất yêu cầu. Chưa có gì thay đổi, hãy thử lại."],
  [[415], "Hãy kiểm tra lại thông tin. Ảnh phải là JPEG hoặc PNG, tối đa 8 MiB và 4096 px mỗi chiều."],
] as const) test(`a trade-in photo that gets ${answers.join(", ")} is sent ${answers.length} times`, async ({ page }) => {
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "buyer@example.test", role: "customer" } }));
  await page.route("**/api/me/orders", (route) => route.fulfill({ json: [] }));
  await page.route("**/api/me/trade-ins", (route) => route.fulfill({ json: [] }));
  await page.route("**/api/stores", (route) => route.fulfill({ json: [{ id: 1, name_vi: "Tori Hà Nội", name_en: "Tori Hanoi" }] }));
  await page.route("**/api/trade-ins", (route) => route.fulfill({ status: 201, json: {} }));
  let sent = 0;
  await page.route("**/api/trade-in-photos", (route) => route.fulfill({ status: answers[sent++] ?? 500, json: { id: "photo" } }));
  await page.goto("/account/trade-in");
  const form = page.getByRole("region", { name: "Thu cũ đổi mới" });
  await form.locator("input[name=bike]").fill("Giant Escape 2019");
  await form.getByLabel("Tình trạng", { exact: true }).fill("Used");
  await form.locator("input[type=file]").setInputFiles({ name: "bike.jpg", mimeType: "image/jpeg", buffer: Buffer.from("photo") });
  await form.getByRole("button", { name: "Gửi yêu cầu báo giá" }).click();
  await expect(form).toContainText(notice);
  expect(sent).toBe(answers.length);
});

test("the English workshop shows the dollars that its checkout charges", async ({ page }) => {
  const { services } = await (await page.request.get("/api/services")).json() as { services: { name_en: string; assessment: boolean; price_vnd: number }[] };
  const paid = services.find((service) => !service.assessment)!;
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  await page.route("**/api/services", (route) => route.fulfill({ json: { stores: [], services, usd_rate: { source: "Test", effective_on: "2026-12-25", vnd_per_usd: "25000" } } }));
  const price = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(paid.price_vnd / 25_000);
  await page.goto("/workshop");
  const card = page.getByRole("article").filter({ has: page.getByText(paid.name_en, { exact: true }) });
  await expect(card).toContainText(price);
  await expect(page.getByText("USD prices are estimates. Check the total at checkout.")).toBeVisible();
  await expect(page.locator("main")).not.toContainText("₫");
});

test("an unknown journal article has a heading, and /trade-in opens the account page", async ({ page }) => {
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "buyer@example.test", role: "customer" } }));
  const response = page.waitForResponse(item => new URL(item.url()).pathname === "/api/journal/khong-co-bai");
  await page.goto("/journal/khong-co-bai");
  expect((await response).status()).toBe(404);
  const main = page.getByRole("main");
  await expect(main.getByRole("heading", { level: 1 })).toHaveText("Không tìm thấy bài viết");
  await expect(main.getByRole("article")).toHaveCount(0);
  await expect(main.locator(".discussion")).toHaveCount(0);
  await expect(main.getByRole("link")).toHaveCount(1);
  await main.getByRole("link", { name: "Xem nhật ký" }).press("Enter");
  await expect(page).toHaveURL("/journal");
  await page.goto("/trade-in");
  await expect(page).toHaveURL("/account/trade-in");
  await expect(page.getByRole("heading", { name: "Thông tin xe cũ" })).toBeVisible();
});

test("the review step asks a guest for no points and keeps the chat bird off its words", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" }); // keeps the photo: starting the 3D model blocks a page without a GPU for seconds
  const refused: string[] = [];
  page.on("response", (response) => { if (response.status() === 401) refused.push(response.url()); });
  await page.goto("/bikes/brompton-t-line-explore-12-speed");
  await page.getByRole("button", { name: "Thêm vào giỏ", exact: true }).click();
  await expect(page.getByText("Đã thêm vào giỏ hàng.")).toBeVisible();
  await page.goto("/checkout");
  await page.getByRole("textbox", { name: "Họ và tên" }).fill("Bird Buyer");
  await page.getByRole("textbox", { name: "Email" }).fill("bird@example.test");
  await page.getByRole("textbox", { name: "Điện thoại" }).fill("0900000000");
  await page.getByRole("button", { name: "Tiếp tục", exact: true }).click();
  await page.getByRole("combobox", { name: "Cửa hàng", exact: true }).selectOption({ label: "Thành phố Hồ Chí Minh" });
  const review = page.getByRole("button", { name: "Kiểm tra đơn", exact: true });
  await review.click();
  await page.getByRole("combobox", { name: "Giờ nhận hàng" }).selectOption({ index: 1 });
  await review.click();
  await expect(page.locator(".checkout-final-total")).toBeVisible();
  await expect(page.getByText("Hãy đăng nhập nếu bạn muốn trả tiền khi nhận hàng.")).toBeVisible();
  expect(refused).toEqual([]);
  await expect(page.locator(".site-header .chat-open")).toBeVisible();
  await page.evaluate(() => scrollTo({ top: document.documentElement.scrollHeight, behavior: "instant" }));
  expect(await underBird(page)).toEqual([]);
  await page.screenshot({ path: test.info().outputPath("review-end.png"), fullPage: true });
  await page.locator(".chat-open").click();
  await expect(page.locator(".chat-panel")).toBeVisible();
});

for (const vi of [true, false]) test(`an added product shows in the bag, links to the cart and stays clear of the chat bird in ${vi ? "vi" : "en"}`, async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.addInitScript((locale) => localStorage.setItem("tori-locale", locale), vi ? "vi" : "en");
  await page.goto("/bikes/brompton-t-line-explore-12-speed");
  await page.getByRole("button", { name: vi ? "Thêm vào giỏ" : "Add to cart", exact: true }).click();
  const added = page.getByRole("status").filter({ hasText: vi ? "Đã thêm vào giỏ hàng." : "Added to your cart." });
  await expect(added).toBeVisible();
  const phone = page.viewportSize()!.width <= 700;
  if (phone) await expect(page.locator(".cart-trigger-count")).toHaveText("1");
  await expect(page.locator(".cart-trigger-count")).toBeVisible({ visible: phone });
  if (phone) expect(await underBird(page)).toEqual([]);
  await page.screenshot({ path: test.info().outputPath("added.png") });
  await added.getByRole("link", { name: vi ? "Xem giỏ hàng" : "View cart" }).click();
  await expect(page).toHaveURL("/cart");
  const remove = page.getByRole("button", { name: vi ? /^Xóa:/ : /^Remove:/ });
  await expect(remove).toBeVisible();
  if (phone) for (let at = 0; at <= await page.evaluate(() => document.documentElement.scrollHeight - innerHeight + 50); at += 50) {
    await page.evaluate((top) => scrollTo({ top, behavior: "instant" }), at);
    // The bird passes behind the pay bar, so what counts is the one on top where they meet.
    expect(await page.locator(".chat-open").evaluate((bird) => [...document.querySelectorAll(".cart-page :is(a, button)")].filter((other) => {
      const [a, b] = [bird.getBoundingClientRect(), other.getBoundingClientRect()];
      const [left, right, top, bottom] = [Math.max(a.left, b.left), Math.min(a.right, b.right), Math.max(a.top, b.top), Math.min(a.bottom, b.bottom)];
      return left < right && top < bottom && bird.contains(document.elementFromPoint((left + right) / 2, (top + bottom) / 2));
    }).map((other) => other.textContent)), `at ${at}`).toEqual([]);
  }
  expect(await underBird(page)).toEqual([]);
  await page.screenshot({ path: test.info().outputPath("cart.png"), fullPage: true });
});


test("the phone cart drawer gives the cart link primary styling", async ({ page, isMobile }) => {
  test.skip(!isMobile);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/bikes/brompton-t-line-explore-12-speed");
  await page.getByRole("button", { name: "Thêm vào giỏ", exact: true }).click();
  await expect(page.getByText("Đã thêm vào giỏ hàng.")).toBeVisible();
  await page.getByRole("button", { name: /^Giỏ hàng/ }).click();
  const cart = page.getByRole("dialog").getByRole("link", { name: "Xem giỏ hàng" });
  await expect(cart).toBeVisible();
  await expect(cart).toHaveAttribute("data-variant", "default");
  await cart.focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL("/cart");
  await expect(page.getByRole("dialog")).toHaveCount(0);
});

test("bike-only search uses the product type and bike stock count", async ({ page }) => {
  await page.goto("/search?q=marlin");
  await expect(page.getByRole("status").filter({ hasText: /\d+ kết quả/ })).toBeVisible();
  const bike = page.getByRole("link", { name: /Marlin 6/ }).first();
  await expect(bike).toContainText("Xe đạp");
  await expect(bike).toContainText(/Còn \d+ xe/);
});

test("the phone purchase details and checkout errors are clear of overlays", async ({ page, isMobile }) => {
  test.skip(!isMobile);
  await page.emulateMedia({ reducedMotion: "reduce", colorScheme: "light" });
  await page.goto("/gear/bell-sidetrack-2");
  const price = page.locator(".product-head .price");
  await expect(price).toBeInViewport();
  const buy = page.locator(".product-buy");
  await expect(buy).toHaveCSS("position", "static");
  await expect(page.locator(".product-fulfilment").filter({ hasText: "Đổi ý" })).not.toHaveCSS("background-color", "rgba(0, 0, 0, 0)");
  await expect(page.locator(".site-header .chat-open")).toBeVisible();
  await page.locator(".product-disclosure > summary").first().click();
  await expect(page.getByText("Nhựa polycarbonate và xốp EPS", { exact: true })).toBeVisible();
  await page.goto("/checkout");
  await expect(page.locator(".site-header .chat-open")).toBeVisible();
});

test("the home bike's overview shows short Vietnamese specifications", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");
  await expect(page.getByText("Khung nhôm Specialized A1", { exact: true })).toBeVisible();
  await expect(page.getByText("Bộ đề MicroSHIFT 8 tốc độ", { exact: true })).toBeVisible();
});
