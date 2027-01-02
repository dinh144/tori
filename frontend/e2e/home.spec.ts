import { expect, test, type Page } from "@playwright/test";

const kinds = (page: Page) => page.getByRole("group", { name: /Chọn loại xe|Choose a type of bike/ });
const fits = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth);

for (const colorScheme of ["light", "dark"] as const) {
  test.describe(colorScheme, () => {
    test.use({ colorScheme });

    test("changes the featured bike by keyboard and opens its detail and category", async ({ page }) => {
      await page.emulateMedia({ reducedMotion: "reduce" });
      await page.goto("/");
      await expect(page.getByRole("heading", { level: 1, name: "Ngồi lên xe, phố chậm lại." })).toBeVisible();
      for (const [kind, all, category, bike] of [
        ["Trẻ em", "Mọi xe trẻ em", "kids", "Trek Precaliber 20"],
        ["Địa hình", "Mọi xe địa hình", "mtb", "Specialized P.4"],
      ]) {
        const button = kinds(page).getByRole("button", { name: kind });
        await button.focus();
        await page.keyboard.press("Enter");
        await expect(button).toHaveAttribute("aria-current", "true");
        await expect(button).toBeFocused();
        await expect(page.getByRole("link", { name: new RegExp(`^${bike}`) })).toBeVisible();
        await page.getByRole("link", { name: all }).click();
        await expect(page).toHaveURL(new RegExp(`/bikes\\?category=${category}$`));
        await expect(page.getByRole("heading", { name: new RegExp(`^${bike}`) })).toBeVisible();
        await page.goto("/", { waitUntil: "domcontentloaded" });
      }
      await page.getByRole("region", { name: "Xe nổi bật" }).getByRole("link", { name: "Giant Defy Advanced 2" }).click();
      await expect(page.getByRole("heading", { level: 1, name: "Giant Defy Advanced 2" })).toBeVisible();
    });
  });
}

test("shows the whole bike, its price and one primary action on the first screen", async ({ page }) => {
  await page.goto("/");
  const opening = page.getByRole("region", { name: "Xe nổi bật" });
  const image = opening.getByRole("link", { name: "Giant Defy Advanced 2" }).locator("img");
  await expect(image).toBeInViewport({ ratio: 1 });
  await expect.poll(() => image.evaluate((photo: HTMLImageElement) => photo.naturalWidth)).toBeGreaterThan(0);
  await expect(image).toHaveCSS("object-fit", "contain");
  await expect(opening.locator(".ride-caption")).toContainText("₫");
  await expect(opening.locator('[data-variant="default"]')).toHaveCount(1);
  for (const name of ["Xem xe đạp", "Đồ đi xe", "Phụ tùng & dụng cụ"]) {
    await expect(opening.getByRole("link", { name, exact: true })).toBeInViewport({ ratio: 1 });
  }
});

test("keeps shop links and omits pricing when there are no bikes", async ({ page }) => {
  await page.route("**/api/products?*", (route) => route.fulfill({ json: [] }));
  await page.goto("/");
  const opening = page.getByRole("region", { name: "Xe nổi bật" });
  await expect(opening.getByRole("status")).toHaveText("Chưa có xe nổi bật.");
  await expect(opening.locator(".ride-caption")).toHaveCount(0);
  await expect(opening.getByRole("link", { name: "Xem xe đạp" })).toHaveAttribute("href", "/bikes");
});

test("shows the refusal when the featured price is unverified", async ({ page }) => {
  await page.route("**/api/products?*", async (route) => {
    const response = await route.fetch();
    const products = await response.json();
    await route.fulfill({ response, json: products.map((product: { slug: string }) =>
      product.slug === "giant-defy-advanced-2" ? { ...product, from_price_vnd: null, from_price_usd_minor: null } : product) });
  });
  await page.goto("/");
  await expect(page.locator(".ride-caption")).toContainText("Giá chưa xác minh");
});

test("stays still and loads no motion code under reduced motion", async ({ page }) => {
  const scripts: string[] = [];
  page.on("request", (request) => { if (/home-motion/.test(request.url())) scripts.push(request.url()); });
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Đủ đồ rồi hẵng đi." })).toBeVisible();
  await kinds(page).scrollIntoViewIfNeeded();
  const before = await page.evaluate(() => scrollY);
  await kinds(page).getByRole("button", { name: "Xe phố" }).click();
  await expect(page.getByRole("region", { name: "Xe nổi bật" }).getByRole("link", { name: /^Specialized Sirrus/ })).toBeVisible();
  expect(await page.evaluate(() => scrollY)).toBe(before);
  expect(scripts).toEqual([]);
});

test("compares wheel sizes and links gear, workshop and the bench", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");
  const sizes = page.getByRole("group", { name: "Cỡ bánh" });
  await sizes.getByRole("button", { name: "16″" }).click();
  await expect(sizes.getByRole("button", { name: "16″" })).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator(".tell")).toContainText("Brompton C Line");
  await expect(page.getByRole("link", { name: /^Fizik Kudo MIPS/ })).toHaveAttribute("href", "/gear/fizik-kudo-mips");
  await expect(page.getByRole("link", { name: /^Đánh giá sửa chữa.*Miễn phí/ })).toHaveAttribute("href", "/workshop");
  await page.getByRole("main").getByRole("link", { name: "Ráp thử" }).click();
  await expect(page.getByRole("heading", { name: "Ráp thử phụ kiện" })).toBeVisible();
});

test("switches language in place and fits 360 px", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");
  await kinds(page).getByRole("button", { name: "Trẻ em" }).click();
  expect(await fits(page)).toBe(true);
  await page.locator("#phone-menu-trigger").click();
  await page.getByRole("combobox", { name: "Ngôn ngữ" }).selectOption({ label: "English · USD" });
  await page.locator("#phone-menu-trigger").press("Escape");
  await expect(page.getByRole("heading", { level: 1, name: "On a bike, the city slows down." })).toBeVisible();
  await expect(kinds(page).getByRole("button", { name: "Kids" })).toHaveAttribute("aria-current", "true");
  // The photo's link carries this name too until the English catalogue has loaded.
  await expect(page.getByRole("link", { name: "All kids’ bikes" })).toHaveCount(1);
  await expect(page.getByRole("link", { name: "All kids’ bikes" })).toBeVisible();
  expect(await fits(page)).toBe(true);
});

test("still offers the shop when the catalogue is down, then recovers", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.route("**/api/products?*", (route) => route.abort());
  await page.route("**/api/services", (route) => route.abort());
  await page.goto("/");
  await expect(page.getByText("Không tải được xe.")).toBeVisible();
  await expect(page.getByText("Chưa tải được bảng giá xưởng.")).toBeVisible();
  await expect(page.getByRole("heading", { level: 1, name: "Ngồi lên xe, phố chậm lại." })).toBeVisible();
  await expect(page.getByRole("link", { name: "Xem xe đạp", exact: true })).toHaveAttribute("href", "/bikes");
  await expect(page.locator(".ride-caption")).toHaveCount(0);
  await page.unroute("**/api/products?*");
  await page.getByRole("button", { name: "Tải lại" }).click();
  await expect(page.getByRole("link", { name: "Giant Defy Advanced 2" })).toBeVisible();
  await expect(page.getByText("Không tải được xe.")).toHaveCount(0);
});

test("shows the catalogue photo when a cut-out is missing", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.route("**/cutouts/giant-defy*", (route) => route.abort());
  await page.goto("/");
  await expect(page.getByRole("link", { name: "Giant Defy Advanced 2" }).locator(".photo-disc")).toBeVisible();
});

test("says where to pick up and how long a return may take, without moving the main buttons", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  let answer = () => {};
  const held = new Promise<void>((resolve) => { answer = resolve; });
  await page.route("**/api/stores", async (route) => { await held; await route.continue(); });
  await page.goto("/");
  await expect(page.getByText("Nhận miễn phí tại cửa hàng.")).toBeVisible();
  await page.evaluate(() => document.fonts.ready);
  const shop = page.getByRole("link", { name: "Xem xe đạp", exact: true });
  const before = await shop.boundingBox();
  answer();
  await expect(page.getByText("Nhận miễn phí tại TP. Hồ Chí Minh hoặc Hà Nội.")).toBeVisible();
  await expect(page.getByText("Đổi ý trả trong 7 ngày, trừ món xưởng đã lắp.")).toBeVisible();
  expect(await shop.boundingBox()).toEqual(before);
  await expect(shop).toBeInViewport({ ratio: 1 });
  await expect(page.getByRole("main").getByRole("link", { name: "Ráp thử" })).toBeInViewport({ ratio: 1 });
});

test("says on every page that this is coursework in test mode", async ({ page }) => {
  const notice = { vi: "Đồ án môn học của sinh viên. Không bán hàng thật, thanh toán ở chế độ thử.", en: "Student coursework. Nothing is really sold; payments run in test mode." };
  for (const locale of ["vi", "en"] as const) {
    await page.goto("/");
    await page.evaluate((value) => localStorage.setItem("tori-locale", value), locale);
    for (const path of ["/", "/bikes", "/cart", "/account/login", "/admin", "/no-such-page"]) {
      await page.goto(path);
      await expect(page.getByText(notice[locale], { exact: true }), path).toBeVisible();
    }
  }
});

test("an uploaded photo replaces the cut-out art on the home gear strip", async ({ page }) => {
  const upload = "/api/catalogue/photos/uploaded";
  await page.route(new RegExp(upload), (route) => route.fulfill({
    contentType: "image/png",
    body: Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==", "base64"),
  }));
  await page.route(/\/api\/products\?/, async (route) => {
    const response = await route.fetch();
    const items = await response.json() as { slug: string; poster_path: string | null }[];
    await route.fulfill({ response, json: items.map((item) => item.slug === "fizik-kudo-mips" ? { ...item, poster_path: upload } : item) });
  });
  await page.goto("/");
  const photo = page.locator(`.goods-photo img[src="${upload}"]`);
  await expect(photo).toHaveCount(1);
  await photo.scrollIntoViewIfNeeded();
  await expect.poll(() => photo.evaluate((image: HTMLImageElement) => image.currentSrc)).toContain(`${upload}/320.webp`);
});

test("shows the shop's own numbers and a strip of brand names that can be stopped", async ({ page, request }, info) => {
  const brands: string[] = await (await request.get("/api/catalogue/brands")).json();
  const stores: unknown[] = await (await request.get("/api/stores")).json();
  await page.goto("/");
  const numbers = page.getByRole("region", { name: "Trong cửa hàng." });
  await numbers.scrollIntoViewIfNeeded();
  await expect(numbers.getByRole("listitem").filter({ hasText: "thương hiệu" }).locator(".sr-only")).toHaveText(String(brands.length));
  await expect(numbers.getByRole("listitem").filter({ hasText: "thương hiệu" }).locator("[aria-hidden]")).toHaveText(String(brands.length));
  await expect(numbers.getByRole("listitem").filter({ hasText: "cửa hàng" }).locator(".sr-only")).toHaveText(String(stores.length));
  await expect(numbers.getByRole("list", { name: "Thương hiệu đang bán" })).toBeHidden();
  await numbers.getByText("Thương hiệu", { exact: true }).click();
  // One list in the accessibility tree, each name in it once.
  const strip = numbers.getByRole("list", { name: "Thương hiệu đang bán" });
  await expect(strip.getByRole("listitem")).toHaveCount(brands.length);
  expect(await strip.getByRole("listitem").evaluateAll((items) => items.map((item) => item.querySelector("img")?.alt ?? item.textContent))).toEqual(brands);
  // Each logo file loads; a brand without one shows its name.
  const logos = strip.locator("img");
  await logos.evaluateAll((images) => images.forEach((image) => { (image as HTMLImageElement).loading = "eager"; }));
  await expect.poll(() => logos.evaluateAll((images) => images.every((image) => (image as HTMLImageElement).naturalWidth > 0))).toBe(true);
  await expect(numbers.getByRole("list")).toHaveCount(2);
  const running = numbers.locator(".name-loop-window > div");
  const speed = () => running.evaluate((element) => element.getAnimations()[0].playbackRate);
  await page.mouse.move(0, 0);
  await expect.poll(speed).toBe(1);
  await numbers.getByRole("button", { name: "Dừng chạy chữ" }).press("Enter");
  await page.mouse.move(0, 0);
  await expect.poll(speed).toBe(0);
  await numbers.getByRole("button", { name: "Cho chữ chạy" }).press("Enter");
  await expect.poll(speed).toBe(1);
  await numbers.locator(".name-loop-window").hover();
  await expect.poll(speed).toBe(0);
  await page.mouse.move(0, 0);
  await numbers.getByRole("button", { name: "Dừng chạy chữ" }).press("Enter");
  await expect.poll(speed).toBe(0);
  // The three numbers stand on one row, each at the left of its label.
  const places = await numbers.locator(".counts li").evaluateAll((items) => items.map((item) => [item.getBoundingClientRect().top, item.querySelector("strong")!.getBoundingClientRect().left - item.querySelector("li > span")!.getBoundingClientRect().left]));
  expect(new Set(places.map(([top]) => top)).size).toBe(1);
  expect(places.map(([, offset]) => offset)).toEqual([0, 0, 0]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(await page.evaluate(() => innerWidth));
  const directory = process.env.TORI_HOME_SCREENSHOTS;
  for (const theme of ["light", "dark"] as const) {
    await page.evaluate((value) => { document.documentElement.dataset.theme = value; }, theme);
    const file = `numbers-${info.project.name}-${theme}.png`;
    await numbers.screenshot({ path: directory ? `${directory}/${file}` : info.outputPath(file) });
  }
  await page.emulateMedia({ reducedMotion: "reduce" });
  await expect.poll(() => running.evaluate((element) => getComputedStyle(element).animationName)).toBe("none");
  await expect(numbers.getByRole("button")).toHaveCount(0);
  await expect(numbers.getByText(brands[0], { exact: true }).first()).toBeVisible();
});

test("the bike's facts stand below its light when the page does not move", async ({ page, isMobile }) => {
  test.skip(!isMobile, "A wide page has them beside the bike.");
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");
  const stage = page.locator(".turntable-stage");
  await expect(stage.getByRole("definition").first()).toBeVisible();
  const [glow, lit] = await stage.evaluate((element) => [
    getComputedStyle(element, "::before").content, getComputedStyle(element.querySelector(".turntable-bike")!).backgroundImage]);
  expect(glow).toBe("none");
  expect(lit).toContain("radial-gradient");
  const bike = (await stage.locator(".turntable-bike").boundingBox())!;
  const facts = (await stage.locator("dl").boundingBox())!;
  expect(facts.y).toBeGreaterThanOrEqual(bike.y + bike.height);
});
