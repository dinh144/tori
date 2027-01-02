import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const card = (slug: string, name: string) => ({
  kind: "accessory", slug, name, category: "rear-rack", category_name: "rear-rack", brand: null, demo: false, revision: 1, poster_path: null,
  from_price_vnd: 450000, from_price_usd_minor: 1800, price_converted: false, sizes: [], usd_rate: null, available: 3,
});
const mine = {
  on: true,
  gear: [
    { card: card("jett-alloy-rear-rack", "Jett Alloy Rear Rack"), sku: null, reason: "fits_bike", because: null, bike: "Trek FX 2" },
    { card: card("giant-control-tower-1", "Giant Control Tower 1"), sku: "TORI-GIANT-CONTROL-TOWER-1-1", reason: "bought_together", because: "Giant Flex Key Coil 10", bike: null, demo: true, pickup_only: true },
  ],
  services: [{ order_id: "11111111-1111-4111-8111-111111111111", bike: "Trek FX 2", until: "2027-08-20T08:20:00Z" }],
};
const fits = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth);

for (const [colorScheme, locale] of [["light", "vi"], ["dark", "en"]] as const) {
  const vi = locale === "vi";
  test.describe(`${colorScheme} ${locale}`, () => {
    test.use({ colorScheme });
    test.beforeEach(async ({ page }) => {
      await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
      await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    });

    test("adds a suggested item beside the cart by keyboard", async ({ page }) => {
      await page.goto("/gear/fizik-kudo-mips");
      await page.getByRole("button", { name: vi ? "Thêm vào giỏ (không lắp đặt)" : "Add to cart (unfitted)" }).click();
      await expect(page.getByRole("button", { name: vi ? "Giỏ hàng (1)" : "Cart (1)", exact: true })).toBeVisible();
      await page.goto("/cart");
      // No order has taught the shop anything here, so the plain rule answers.
      const addons = page.getByRole("region", { name: vi ? "Có thể bạn cần thêm" : "You may also need" });
      await expect(addons.getByRole("listitem")).toHaveCount(3);
      await expect(addons.getByRole("listitem").first()).toContainText(vi ? "Đồ cơ bản cho mọi chuyến đi." : "A basic for every ride.");
      await expect(addons).not.toContainText("Fizik Kudo MIPS");
      expect(await fits(page)).toBe(true);
      expect((await new AxeBuilder({ page }).include(".cart-addons").analyze()).violations).toEqual([]);

      const add = addons.getByRole("button", { name: /^(Thêm vào giỏ|Add to cart): / }).first();
      const name = (await add.getAttribute("aria-label"))!.replace(/^[^:]+: /, "");
      await add.focus();
      await page.keyboard.press("Enter");
      await expect(page.getByRole("list", { name: vi ? "Giỏ hàng" : "Cart", exact: true })).toContainText(name);
      await expect(addons).not.toContainText(name);
      await expect(addons.getByRole("heading", { level: 2 })).toBeFocused();
    });

    test("shows the customer's own block on the home page", async ({ page }) => {
      await page.route("**/api/me/home?*", (route) => route.fulfill({ json: mine }));
      await page.goto("/");
      const block = page.getByRole("region", { name: vi ? "Dành cho bạn." : "For you." });
      await expect(block).toContainText(vi ? "Theo thông số thì hợp với Trek FX 2." : "Matches the specifications of Trek FX 2.");
      await expect(block).toContainText(vi ? "Hay được mua cùng những món như Giant Flex Key Coil 10 (dữ liệu demo)." : "Often bought with items like Giant Flex Key Coil 10 (demo data).");
      // An item without a weight ends delivery for the whole cart, so its button says it first.
      const pump = block.getByRole("listitem").filter({ hasText: "Giant Control Tower 1" });
      await expect(pump).toContainText(vi ? "Chỉ nhận tại cửa hàng." : "Store pickup only.");
      await expect(block.getByRole("listitem").filter({ hasText: "Jett Alloy Rear Rack" })).not.toContainText(vi ? "Chỉ nhận tại cửa hàng." : "Store pickup only.");
      await expect(block.getByRole("link", { name: vi ? "Đặt lịch: Trek FX 2" : "Book it: Trek FX 2" })).toHaveAttribute("href", `/orders/${mine.services[0].order_id}`);
      await expect(block.getByRole("link", { name: vi ? "Chọn loại: Jett Alloy Rear Rack" : "Choose options: Jett Alloy Rear Rack" })).toHaveAttribute("href", "/gear/jett-alloy-rear-rack");
      expect(await fits(page)).toBe(true);
      expect((await new AxeBuilder({ page }).include(".home-personal").analyze()).violations).toEqual([]);
    });
  });
}

test("a direct cart visit keeps an add-on photo inside its thumbnail", async ({ page }) => {
  await page.route("**/api/cart", (route) => route.fulfill({ json: {
    checkout_id: "thumbnail-fixture", revision: 1, services: [], usd_rate: null,
    lines: [{ sku: "TORI-WAHOO-RPM-CADENCE-SENSOR-1", product_slug: "wahoo-rpm-cadence-sensor",
      name_en: "Wahoo RPM Cadence Sensor", quantity: 1, unit_vnd: 1100000, options: {},
      stock: [{ store_id: 1, available: 1 }] }],
  } }));
  await page.route("**/api/cart/addons?*", (route) => route.fulfill({ json: mine.gear.slice(1) }));
  await page.goto("/cart");

  const thumbnail = page.locator(".cart-addons .cart-photo").first();
  const photo = thumbnail.locator("img");
  await photo.scrollIntoViewIfNeeded();
  await expect(photo).toBeVisible();
  await expect.poll(() => photo.evaluate((img: HTMLImageElement) => img.naturalWidth)).toBeGreaterThan(0);
  await expect(thumbnail).toHaveCSS("width", "80px");
  await expect(thumbnail).toHaveCSS("height", "80px");
  const frame = (await thumbnail.boundingBox())!;
  const image = (await photo.boundingBox())!;
  expect(image.x).toBeGreaterThanOrEqual(frame.x);
  expect(image.y).toBeGreaterThanOrEqual(frame.y);
  expect(image.x + image.width).toBeLessThanOrEqual(frame.x + frame.width);
  expect(image.y + image.height).toBeLessThanOrEqual(frame.y + frame.height);
});

test("late add-ons do not move the total or the way to pay", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/gear/fizik-kudo-mips");
  await page.getByRole("button", { name: "Thêm vào giỏ (không lắp đặt)" }).click();
  await expect(page.getByRole("button", { name: "Giỏ hàng (1)", exact: true })).toBeVisible();
  let answer = () => {};
  const held = new Promise<void>((resolve) => { answer = resolve; });
  await page.route("**/api/cart/addons?*", async (route) => { await held; await route.fulfill({ json: mine.gear }); });
  await page.goto("/cart");
  const summary = page.getByRole("region", { name: "Tóm tắt" });
  await expect(summary).toContainText("Tiếp tục thanh toán");
  await page.waitForLoadState("load");
  await page.evaluate(() => document.fonts.ready);
  const place = () => page.evaluate(() => { const { x, y } = document.querySelector(".cart-summary")!.getBoundingClientRect(); return [x, y + scrollY].map(Math.round); });
  const before = await place();
  answer();
  await expect(page.locator(".cart-addons").getByRole("listitem")).toHaveCount(2);
  expect(await place()).toEqual(before);
});

test("a visitor who is not signed in sees the home page as before", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  const answer = page.waitForResponse(/\/api\/me\/home/);
  await page.goto("/");
  expect(await (await answer).json()).toEqual({ on: false, gear: [], services: [] });
  await expect(page.getByRole("heading", { name: "Đủ đồ rồi hẵng đi." })).toBeVisible();
  await expect(page.locator(".home-personal")).toHaveCount(0);
});

test("the account switch is off at first, turns the block on by keyboard and is kept", async ({ page, baseURL }, testInfo) => {
  const login = await page.request.post("/api/auth/login", { headers: { origin: baseURL! }, data: { email: `reviewer-${testInfo.project.name}@example.test`, password: "aftercare-fixture" } });
  expect(login.status(), await login.text()).toBe(200);
  await page.goto("/account");
  const preferences = page.getByText("Tùy chọn cá nhân", { exact: true });
  await preferences.press("Enter");
  const choice = page.getByRole("switch", { name: "Dùng đơn hàng và xe của tôi để gợi ý" });
  await expect(choice).not.toBeChecked();
  const saved = page.waitForResponse((response) => response.url().endsWith("/api/me/home") && response.request().method() === "PUT");
  await choice.focus();
  await page.keyboard.press("Space");
  expect((await saved).status()).toBe(204);
  await expect(choice).toBeChecked();
  await page.reload();
  await preferences.press("Enter");
  await expect(choice).toBeChecked();
  await choice.press("Space");
  await expect(choice).not.toBeChecked();
});

for (const locale of ["vi", "en"] as const) test(`both personal switches stand together below the orders and work apart, in ${locale}`, async ({ page, baseURL }, testInfo) => {
  const vi = locale === "vi";
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  const login = await page.request.post("/api/auth/login", { headers: { origin: baseURL! }, data: { email: `reviewer-${testInfo.project.name}@example.test`, password: "aftercare-fixture" } });
  expect(login.status(), await login.text()).toBe(200);
  // Slow answers: a choice that is not known yet is never shown as off.
  let answer = () => {};
  const held = new Promise<void>((resolve) => { answer = resolve; });
  await page.route("**/api/me/home", async (route) => { await held; await route.fallback(); });
  // The shop of these tests runs no offer: say that it does.
  await page.route("**/api/me/offers", async (route) => {
    await held;
    const answer = await route.fetch();
    await route.fulfill({ response: answer, json: { ...await answer.json(), available: true } });
  });
  await page.goto("/account");
  const preferences = page.getByText(vi ? "Tùy chọn cá nhân" : "Personal preferences", { exact: true });
  await preferences.press("Enter");
  const both = page.getByRole("region", { name: vi ? "Gợi ý và ưu đãi" : "Suggestions and offers" });
  await expect(both).toBeVisible();
  await expect(both.getByRole("switch")).toHaveCount(0);
  const before = await both.boundingBox();
  answer();
  await expect(both.getByRole("switch")).toHaveCount(2);
  expect((await both.boundingBox())!.height).toBeCloseTo(before!.height, 1);
  const suggestions = both.getByRole("switch", { name: vi ? "Dùng đơn hàng và xe của tôi để gợi ý" : "Use my orders and bikes for suggestions" });
  const offers = both.getByRole("switch", { name: vi ? "Cho tôi xem ưu đãi điểm cá nhân" : "Show me personal point offers" });
  await expect(suggestions).not.toBeChecked();
  await expect(offers).not.toBeChecked();
  await expect(page.getByRole("region", { name: vi ? "Ưu đãi dành cho bạn" : "An offer for you" })).toHaveCount(0);
  const orders = page.getByRole("heading", { level: 2, name: vi ? "Đơn hàng" : "Orders" });
  expect((await both.boundingBox())!.y).toBeGreaterThan((await orders.boundingBox())!.y);
  const saved = page.waitForResponse((response) => response.url().endsWith("/api/me/offers") && response.request().method() === "PUT");
  await offers.press("Space");
  expect((await saved).status()).toBe(200);
  await expect(offers).toBeChecked();
  await expect(offers).toBeFocused();
  await page.reload();
  await preferences.press("Enter");
  await expect(offers).toBeChecked();
  await expect(suggestions).not.toBeChecked();
  await offers.press("Space");
  await expect(offers).not.toBeChecked();
  // A choice that was not saved goes back, with a word about it.
  await page.route("**/api/me/offers", (route) => route.request().method() === "PUT" ? route.fulfill({ status: 500, json: {} }) : route.fallback());
  await offers.press("Space");
  await expect(both.getByRole("alert")).toBeVisible();
  await expect(offers).not.toBeChecked();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});

test("the account says nothing about offers while the shop runs none", async ({ page, baseURL }, testInfo) => {
  const login = await page.request.post("/api/auth/login", { headers: { origin: baseURL! }, data: { email: `reviewer-${testInfo.project.name}@example.test`, password: "aftercare-fixture" } });
  expect(login.status(), await login.text()).toBe(200);
  await page.route("**/api/me/offers", (route) => route.fulfill({ json: { enabled: false, available: false, offer: null, free_visit_order: null } }));
  await page.goto("/account");
  const preferences = page.getByText("Tùy chọn cá nhân", { exact: true });
  await preferences.press("Enter");
  await expect(page.getByRole("switch", { name: "Dùng đơn hàng và xe của tôi để gợi ý" })).toBeVisible();
  await expect(page.getByRole("region", { name: "Gợi ý", exact: true }).getByRole("switch")).toHaveCount(1);
  await expect(page.getByText(/ưu đãi/i)).toHaveCount(0);
  // A choice from before can always be taken back.
  await page.route("**/api/me/offers", (route) => route.fulfill({ json: { enabled: true, available: false, offer: null, free_visit_order: null } }));
  await page.reload();
  await preferences.press("Enter");
  await expect(page.getByRole("region", { name: "Gợi ý và ưu đãi" }).getByRole("switch")).toHaveCount(2);
});

test("store staff read that the count is of their store", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "staff@example.test", role: "staff" } }));
  await page.route("**/api/admin/**", (route) => route.fulfill({ json: new URL(route.request().url()).pathname === "/api/admin/suggestions" ? { orders: 4, demo_orders: 3 } : [] }));
  await page.goto("/admin/products");
  await expect(page.getByText("Add-on suggestions use 4 store orders, including 3 demo orders.")).toBeVisible();
});

test("staff see demo orders marked, and how many teach the add-ons", async ({ page }) => {
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
  await page.route("**/api/admin/**", (route) => {
    const path = new URL(route.request().url()).pathname;
    return route.fulfill({ json: path === "/api/admin/suggestions" ? { orders: 12, demo_orders: 9 }
      : path === "/api/admin/orders" ? [{ id: "a", state: "kept", payment_reviews: [], customer_name: "An", demo: false }, { id: "b", state: "kept", payment_reviews: [], customer_name: "Khách demo 01", demo: true }] : [] });
  });
  await page.goto("/admin/products");
  await expect(page.getByText("Gợi ý mua kèm dựa trên 12 đơn, gồm 9 đơn mẫu.")).toBeVisible();
  await page.goto("/admin/orders");
  const order = (name: RegExp) => page.getByRole("row").filter({ has: page.getByRole("link", { name }) });
  await expect(order(/Khách demo 01/).locator(".desk-orders-fulfilment").getByText(/Dữ liệu demo/)).toBeVisible();
  await expect(order(/\bAn\b/)).toBeVisible();
  await expect(order(/\bAn\b/)).not.toContainText("Dữ liệu demo");
});
