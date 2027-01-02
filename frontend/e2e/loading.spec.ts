import { expect, test, type Page } from "@playwright/test";
import { painted } from "./painted";

const product = "/bikes/giant-defy-advanced-2";

/** Sums the layout shifts of a slow visit, without the ones that follow the visitor's own input. */
async function layoutShift(page: Page, path: string) {
  await page.addInitScript(() => {
    const shifts: { value: number; nodes: string[] }[] = [];
    Object.assign(window, { shifts });
    new PerformanceObserver((list) => {
      for (const entry of list.getEntries() as (PerformanceEntry & { value: number; hadRecentInput: boolean; sources: { node?: Element }[] })[]) {
        if (!entry.hadRecentInput) shifts.push({ value: entry.value, nodes: entry.sources.map(({ node }) => node?.outerHTML?.slice(0, 80) ?? "?") });
      }
    }).observe({ type: "layout-shift", buffered: true });
  });
  await page.route("**/api/**", async (route) => { await new Promise((resolve) => setTimeout(resolve, 400)); await route.fallback(); });
  await page.route(/\.(webp|jpe?g|png)(\?|$)/, async (route) => { await new Promise((resolve) => setTimeout(resolve, 700)); await route.continue(); });
  await page.goto(path);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await page.waitForLoadState("networkidle");
  return page.evaluate(() => (window as unknown as { shifts: { value: number; nodes: string[] }[] }).shifts);
}

for (const path of ["/bikes", "/riding-gear", product, "/stores", "/workshop", "/journal", "/compare"]) {
  test(`${path} does not jump while it loads`, async ({ page }) => {
    const shifts = await layoutShift(page, path);
    expect(shifts.reduce((total, { value }) => total + value, 0), JSON.stringify(shifts, null, 1)).toBeLessThan(0.1);
  });
}

test("the bikes heading keeps its height when Manrope loads", async ({ page }) => {
  let releaseFonts = () => {};
  const held = new Promise<void>((resolve) => { releaseFonts = resolve; });
  await page.route(/manrope-.*\.woff2$/, async (route) => { await held; await route.continue(); });
  await page.goto("/bikes", { waitUntil: "domcontentloaded" });
  const heading = page.getByRole("heading", { level: 1 });
  await expect(heading).toBeVisible();
  const height = () => heading.evaluate((node) => node.getBoundingClientRect().height);
  const before = await height();
  releaseFonts();
  await page.evaluate(() => document.fonts.ready);
  expect(Math.abs(await height() - before)).toBeLessThanOrEqual(1);
});

for (const [path, locale] of ["/riding-gear", "/parts-tools"].flatMap((path) => (["vi", "en"] as const).map((locale) => [path, locale] as const))) {
  test(`${path} keeps as many rows for its filters as they take (${locale})`, async ({ page, isMobile }) => {
    test.skip(isMobile, "a phone has the filters behind one button");
    await page.emulateMedia({ colorScheme: locale === "vi" ? "light" : "dark", reducedMotion: "reduce" });
    await page.addInitScript((language) => localStorage.setItem("tori-locale", language), locale);
    let release = () => {};
    const held = new Promise<void>((resolve) => { release = resolve; });
    await page.route("**/api/**", async (route) => { await held; await route.fallback(); });
    await page.goto(path);
    const filters = page.locator(".list-filters-wide");
    await expect(filters).toHaveAttribute("data-loading");
    await page.evaluate(() => document.fonts.ready);
    // The filters of the gear lists stand beside the products: there the products must not move.
    const gear = path !== "/bikes";
    const height = async (width: number) => {
      await page.setViewportSize({ width, height: 900 });
      return gear
        ? page.locator(".gear-results .shop-list").evaluate((node) => Math.round(node.getBoundingClientRect().top + scrollY))
        : filters.evaluate((node) => Math.round(node.getBoundingClientRect().height));
    };
    const widths = [1440, 1120, 900, 761];
    const kept = new Map<number, number>();
    for (const width of widths) kept.set(width, await height(width));
    release();
    await expect(filters).not.toHaveAttribute("data-loading");
    for (const [width, before] of kept) {
      expect(Math.abs(await height(width) - before), `${width} px`).toBeLessThanOrEqual(1);
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    }
  });
}

test("the catalogue requests the slider when its filters show and keeps typed prices usable", async ({ page, isMobile }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  let release = () => {};
  const held = new Promise<void>((resolve) => { release = resolve; });
  const chunk = /\/assets\/slider-[^/]+\.js$/;
  await page.route(chunk, async (route) => { await held; await route.continue(); });
  const requested = page.waitForRequest(chunk);
  await page.goto("/bikes", { waitUntil: "domcontentloaded" });
  try {
    // A phone asks for it when the filters open, a wide page at once: neither waits for the prices.
    if (isMobile) await page.getByRole("button", { name: /^Bộ lọc/ }).click();
    await requested;
    const filters = isMobile ? page.getByRole("dialog", { name: "Lọc xe đạp" }) : page.getByRole("complementary", { name: "Lọc xe đạp" });
    const price = filters.getByRole("group", { name: "Giá (VND)", exact: true });
    const space = price.locator(".filter-price-slider");
    const height = () => space.evaluate((node) => node.getBoundingClientRect().height);
    await expect(space).toBeVisible();
    await expect(space.getByRole("slider")).toHaveCount(0);
    const kept = await height();
    await price.getByRole("textbox", { name: "Giá từ (VND)" }).fill("1000000");
    await price.getByRole("textbox", { name: "Giá tối đa (VND)" }).fill("30000000");
    await expect(page).toHaveURL((url) => url.searchParams.get("min_price_vnd") === "1000000" && url.searchParams.get("max_price_vnd") === "30000000");
    release();
    await expect(space.getByRole("slider", { name: "Giá từ (VND)" })).toHaveAttribute("aria-valuenow", "1000000");
    expect(Math.abs(await height() - kept)).toBeLessThanOrEqual(1);
  } finally {
    release();
  }
});

test("the staff orders do not jump while the sign-in and the warranty requests are on their way", async ({ page }) => {
  await page.route("**/api/admin/**", (route) => route.fulfill({ json: [] }));
  await page.route("**/api/admin/warranty-requests", (route) => route.fulfill({ json: Array.from({ length: 5 }, (_, id) => ({ id, order_id: id, name: "Giant Escape", status: "requested", requested_at: "2026-12-20T03:00:00Z" })) }));
  await page.route("**/api/me", async (route) => { await new Promise((resolve) => setTimeout(resolve, 400)); await route.fulfill({ json: { email: "staff@example.test", role: "staff" } }); });
  const shifts = await layoutShift(page, "/admin/orders");
  expect(shifts.reduce((total, { value }) => total + value, 0), JSON.stringify(shifts, null, 1)).toBeLessThan(0.1);
});

test("home, list and product load no code of the account, checkout, admin, bench or 3D pages", async ({ page }) => {
  const scripts: string[] = [];
  page.on("request", (request) => { if (request.resourceType() === "script") scripts.push(new URL(request.url()).pathname); });
  const other = /\/assets\/(admin|account|checkout|customer-order|card-confirmation|payment-confirmation|ride-bench|bench-scene|three|GLTFLoader|model-scene|events-|ar-|support|workshop|launch|journal|provinces)/;
  // The Strive has no 3D model yet; a bike with one loads the 3D viewer by itself.
  for (const path of ["/", "/bikes", "/bikes/canyon-strive-on-cfr"]) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await page.waitForLoadState("networkidle");
  }
  expect(scripts.length).toBeGreaterThan(0);
  expect(scripts.filter((path) => other.test(path))).toEqual([]);
  await page.goto("/account/login");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  expect(scripts.some((path) => /\/assets\/account-/.test(path))).toBe(true);
});

test("a page whose file is gone after a new release offers a reload instead of a white page", async ({ page }) => {
  await page.goto("/cart");
  await page.route("**/assets/launch-*.js", (route) => route.fulfill({ status: 404, body: "" }));
  await page.evaluate(() => { Object.assign(window, { sameDocument: true }); });
  await page.getByRole("contentinfo").getByRole("link", { name: "Bình chọn" }).click();
  await expect(page.getByRole("alert").getByRole("heading", { name: "Không tải được trang này." })).toBeVisible();
  // The rest of the shop still works without a reload.
  await page.getByRole("banner").getByRole("link", { name: /Tori/ }).first().click();
  await expect(page).toHaveURL("/");
  await expect(page.getByRole("alert")).toHaveCount(0);
  expect(await page.evaluate(() => "sameDocument" in window)).toBe(true);
  await page.getByRole("contentinfo").getByRole("link", { name: "Bình chọn" }).click();
  await page.unroute("**/assets/launch-*.js");
  await page.getByRole("button", { name: "Tải lại trang" }).click();
  await expect(page).toHaveURL(/\/launch$/);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("the first screen of a product shows its price and the buy button", async ({ page }, testInfo) => {
  await page.goto(product);
  const buy = page.getByRole("button", { name: "Thêm vào giỏ", exact: true });
  await expect(buy).toBeVisible();
  const { height } = page.viewportSize()!;
  for (const part of [page.locator(".price").first(), buy]) {
    const box = (await part.boundingBox())!;
    expect(box.y).toBeGreaterThanOrEqual(0);
    expect(box.y + box.height).toBeLessThanOrEqual(height);
  }
  await painted(page);
  await page.screenshot({ path: testInfo.outputPath("product-first-screen.png"), animations: "disabled" });
});

for (const [colorScheme, language, line, other] of [["light", "vi", "Đang tải…", "Loading…"], ["dark", "en", "Loading…", "Đang tải…"]] as const) {
  test(`the first HTML names the shop in ${colorScheme}, ${language}, before the application is there`, async ({ page }) => {
    await page.emulateMedia({ colorScheme });
    await page.addInitScript((value) => localStorage.setItem("tori-locale", value), language);
    let release = () => {};
    const held = new Promise<void>((resolve) => { release = resolve; });
    await page.route(/\/assets\/index-[^/]+\.js$/, async (route) => { await held; await route.continue(); });
    await page.goto("/bikes", { waitUntil: "commit" });
    const start = page.locator(".starting");
    await expect(start.getByText("Tori", { exact: true })).toBeVisible();
    await expect(start.getByText(line)).toBeVisible();
    await expect(start.getByText(other)).toBeHidden();
    const colours = (node: Element) => [getComputedStyle(node).color, getComputedStyle(node).backgroundColor];
    const first = await start.evaluate(colours);
    release();
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expect(start).toHaveCount(0);
    expect(await page.locator("body").evaluate(colours)).toEqual(first);
  });
}

test("reviews and the condition of a pre-owned bike say when their files are gone", async ({ page }) => {
  await page.route(/\/assets\/(reviews|pre-owned-panel)-[^/]+\.js$/, (route) => route.fulfill({ status: 404, body: "" }));
  await page.route("**/api/bikes/specialized-sirrus-x-2-0?*", async (route) => {
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...await response.json(), pre_owned: { unit_code: "USED-1" } } });
  });
  await page.goto("/bikes/specialized-sirrus-x-2-0");
  for (const text of ["Không tải được đánh giá của khách hàng.", "Không tải được tình trạng của xe cũ này."]) {
    await expect(page.getByRole("alert").filter({ hasText: text }).getByRole("button", { name: "Tải lại trang" })).toBeVisible();
  }
});

test("a gear page that cannot load has a heading, a reload and a way home", async ({ page }) => {
  await page.route(/\/api\/products\/broken-gear(\?|$)/, (route) => route.fulfill({ status: 503 }));
  await page.goto("/gear/broken-gear");
  const failure = page.getByRole("main").getByRole("alert");
  await expect(failure.getByRole("heading", { level: 1, name: "Không tải được trang này." })).toBeVisible();
  await expect(failure.getByRole("button", { name: "Tải lại trang" })).toBeVisible();
  await expect(failure.getByRole("link", { name: "Về trang chủ" })).toHaveAttribute("href", "/");
});
