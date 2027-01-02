import { expect, test, type Page } from "@playwright/test";

const count = (page: Page) => page.locator(".list-state, .bike-count").getByRole("status");
const noOverflow = async (page: Page) => expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);

for (const [locale, brand, colour, filters, drop, clear] of [
  ["vi", "Hãng", "Màu", "Bộ lọc", "Bỏ lọc", "Xóa bộ lọc"], ["en", "Brand", "Colour", "Filters", "Remove filter", "Clear filters"],
] as const) test(`filters bikes by brand and colour by keyboard and keeps them on reload, in ${locale}`, async ({ page, isMobile }) => {
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  await page.goto("/bikes");
  await expect(count(page)).toHaveText(/^25 /);
  if (isMobile) await page.getByRole("button", { name: filters }).click();
  const controls = isMobile ? page.getByRole("dialog", { name: locale === "vi" ? "Lọc xe đạp" : "Filter bikes" }) : page;
  const brands = controls.getByRole("combobox", { name: brand });
  const colours = controls.getByRole("combobox", { name: colour });
  // Only makers of bikes: no Shimano, no Fizik.
  await expect(brands.getByRole("option")).toHaveText([locale === "vi" ? "Tất cả" : "All", "Brompton", "Canyon", "Giant", "Liv", "Specialized", "Trek"]);
  await brands.focus();
  await page.keyboard.type("Trek");
  await expect(brands).toHaveValue("Trek");
  // No white Trek is sold.
  await expect(colours.getByRole("option", { name: locale === "vi" ? "Trắng" : "White" })).toHaveCount(0);
  await colours.selectOption("purple");
  await expect(page).toHaveURL(/\/bikes\?brand=Trek&colour=purple$/);
  await expect(brands.getByRole("option")).toHaveText([locale === "vi" ? "Tất cả" : "All", "Canyon", "Trek"]);
  await noOverflow(page);
  if (isMobile) await page.keyboard.press("Escape");
  await expect(count(page)).toHaveText(/^1 /);
  await page.reload();
  await expect(count(page)).toHaveText(/^1 /);
  await page.getByRole("link", { name: /Trek Marlin 6/ }).click();
  await expect(page).toHaveURL(/\/bikes\/trek-marlin/);
  await page.goBack();
  await expect(count(page)).toHaveText(/^1 /);
  await page.getByRole("button", { name: `${drop}: ${colour}: ${locale === "vi" ? "Tím" : "Purple"}` }).click();
  await expect(page.locator("#bike-results")).toBeFocused();
  await expect(count(page)).toHaveText(/^5 /);
  await expect(page).toHaveURL(/\/bikes\?brand=Trek$/);
  await page.getByRole("button", { name: clear }).click();
  await expect(count(page)).toHaveText(/^25 /);
  await expect(page).toHaveURL(/\/bikes$/);
});

test("with a colour filter a card shows the photo of that colour when there is one", async ({ page }) => {
  const photo = (name: RegExp) => page.locator(".shop-tile").filter({ has: page.getByRole("heading", { name }) }).locator("img").first();
  await page.goto("/bikes?brand=Trek");
  await expect(photo(/^Trek Marlin 6/)).toHaveAttribute("src", /\/cutouts\/trek-marlin-6-gen-3\.webp/);
  await page.goto("/bikes?brand=Trek&colour=purple");
  await expect(photo(/^Trek Marlin 6/)).toHaveAttribute("src", /\/cutouts\/trek-marlin-6-gen-3--purple\.webp/);
  await expect.poll(() => photo(/^Trek Marlin 6/).evaluate((image: HTMLImageElement) => image.naturalWidth)).toBeGreaterThan(0);
  // The colour is sold, but no photo shows it: the usual photo stays.
  await page.goto("/riding-gear?brand=Giant&colour=white");
  await expect(photo(/Relay Mips/)).toHaveAttribute("src", /\/cutouts\/giant-relay-mips\.webp/);
});

test("brand and colour work with a search, a sort order and the gear lists", async ({ page, isMobile }) => {
  await page.goto("/search?q=giant&colour=black&sort=price_asc");
  await expect(count(page)).toHaveText(/^\d+ kết quả$/);
  const found = Number.parseInt((await count(page).textContent())!, 10);
  const prices = (await page.locator(".shop-tile strong").allTextContents()).map((text) => Number(text.replace(/\D/g, ""))).filter(Boolean);
  expect(prices.length).toBeGreaterThan(2);
  expect(prices).toEqual(prices.toSorted((a, b) => a - b));
  if (isMobile) await page.getByRole("button", { name: /^Bộ lọc/ }).click();
  const controls = isMobile ? page.getByRole("dialog", { name: "Bộ lọc" }) : page;
  // The makers of what the search found, not of the whole shop.
  await expect(controls.getByRole("combobox", { name: "Hãng" }).getByRole("option", { name: "Giant" })).toHaveCount(1);
  await expect(controls.getByRole("combobox", { name: "Hãng" }).getByRole("option", { name: "Trek" })).toHaveCount(0);
  await controls.getByRole("combobox", { name: "Màu" }).selectOption("");
  if (isMobile) await page.keyboard.press("Escape");
  await expect.poll(async () => Number.parseInt((await count(page).textContent())!, 10)).toBeGreaterThan(found);

  // A colour nobody knows is no filter; a maker the shop does not have says so.
  await page.goto("/riding-gear?brand=Fizik&colour=mauve");
  await expect(count(page)).toHaveText(/^\d+ sản phẩm$/);
  await expect(page.getByRole("button", { name: "Bỏ lọc: Hãng Fizik" })).toBeVisible();
  await expect(page.getByRole("button", { name: /^Bỏ lọc: Màu/ })).toHaveCount(0);
  await page.goto("/parts-tools?brand=Nobody");
  await expect(page.getByText("Không có sản phẩm phù hợp.")).toBeVisible();
});

const line = (slug: string, name: string, bike = false) => ({
  sku: slug, product_slug: slug, name_vi: name, name_en: name, bike_unit_id: null, quantity: 1, unit_vnd: 500000, unit_usd_minor: 2000,
  weight_grams: 500, includes_bike: bike, options: {}, stock: [{ store_id: 1, available: 4 }],
});
const bike = line("giant-escape-disc-2", "Giant Escape Disc 2", true);
const parts = [line("jett-triple-compound-72mm-brake-pads", "Rim Brake Pads"), line("jett-alloy-rear-rack", "Alloy Rear Rack"), line("giant-escape-fender-set", "Escape Fender Set"), line("bell-sidetrack-2", "Bell Sidetrack 2")];

// The cart is made up; the verdicts are the shop's own.
for (const [locale, reason, fix] of [
  ["vi", "Không vừa với Giant Escape Disc 2: loại phanh của xe khác loại phanh của má phanh.", "Xem món vừa với xe này"],
  ["en", "Does not fit Giant Escape Disc 2: the bike's brakes are a different kind.", "See what fits this bike"],
]) test(`the cart warns of a part that does not fit its bike and still sells it, in ${locale}`, async ({ page }) => {
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  let lines = [bike, ...parts];
  const benches: string[] = [];
  page.on("request", (request) => { if (request.url().includes("/api/bench/")) benches.push(request.url()); });
  await page.route("**/api/cart", (route) => route.fulfill({ json: { checkout_id: "fixture", revision: 2, usd_rate: null, card_limit_vnd: 99999999, services: [], lines } }));
  await page.goto("/cart");
  const row = (name: string) => page.locator(".cart-line").filter({ hasText: name });
  const checkout = page.getByRole("link", { name: locale === "vi" ? "Tiếp tục thanh toán" : "Continue to checkout" });
  const note = row("Rim Brake Pads").getByRole("status");
  await expect(note).toHaveText(`${reason} ${fix}`);
  // Unknown (the rack), fitting (the mudguards) and no part of a bike (the helmet): not a word.
  await expect(page.locator(".cart-misfit")).toHaveCount(1);
  await expect(checkout).toBeVisible();
  await expect(checkout).toHaveAttribute("href", "/checkout");
  await noOverflow(page);
  await note.getByRole("link").focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/bench\?bike=giant-escape-disc-2$/);
  await expect(page.locator(".bench-bike select")).toHaveValue("giant-escape-disc-2");
  await expect(page.locator(".bench-bike select").locator("option:checked")).toHaveText("Giant Escape Disc 2");

  // Without a bike there is nothing to compare with, and nothing is asked.
  benches.length = 0;
  lines = parts;
  await page.goto("/cart");
  await expect(row("Rim Brake Pads")).toBeVisible();
  await page.waitForLoadState("networkidle");
  await expect(page.locator(".cart-misfit")).toHaveCount(0);
  expect(benches).toEqual([]);

  // No verdict to be had: the cart works as before.
  lines = [bike, ...parts];
  await page.route("**/api/bench/*", (route) => route.fulfill({ status: 503, json: {} }));
  await page.goto("/cart");
  await expect(checkout).toBeVisible();
  await expect(checkout).toHaveAttribute("href", "/checkout");
  await expect(page.locator(".cart-misfit")).toHaveCount(0);
});

test("the order review repeats the warning and takes the order", async ({ page }) => {
  for (const path of ["/bikes/giant-escape-disc-2", "/gear/jett-triple-compound-72mm-brake-pads"]) {
    await page.goto(path);
    await page.getByRole("button", { name: /^Thêm vào giỏ/ }).first().click();
    await expect(page.getByText("Đã thêm vào giỏ hàng.")).toBeVisible();
  }
  await page.goto("/checkout");
  await page.getByRole("textbox", { name: "Họ và tên" }).fill("Browser Buyer");
  await page.getByRole("textbox", { name: "Email" }).fill("buyer@example.test");
  await page.getByRole("textbox", { name: "Điện thoại" }).fill("0900000000");
  await page.getByRole("button", { name: "Tiếp tục", exact: true }).click();
  await page.getByRole("combobox", { name: "Cửa hàng", exact: true }).selectOption({ label: "Thành phố Hồ Chí Minh" });
  const review = page.getByRole("button", { name: "Kiểm tra đơn", exact: true });
  await review.click();
  await page.getByRole("combobox", { name: "Giờ nhận hàng" }).selectOption({ index: 1 });
  await review.click();
  await expect(page.getByText("Tổng thanh toán", { exact: true })).toBeVisible();
  await expect(page.locator(".cart-misfit")).toHaveText(/^Không vừa với Giant Escape Disc 2: loại phanh/);
  await expect(page.locator(".checkout-review button[type=submit]")).toBeVisible();
  await noOverflow(page);
});

for (const [locale, gone, all] of [["vi", "Bộ lọc theo hãng “Trekk” không còn nữa.", "Xóa bộ lọc"], ["en", "The brand filter “Trekk” no longer exists.", "Clear filters"]] as const)
  test(`the old name of a brand leads to the new one, and a lost one says so, in ${locale}`, async ({ page }) => {
    await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
    let now: string | null = "Trek";
    await page.route("**/api/catalogue/brand-name?*", (route) => route.fulfill({ json: now }));
    await page.goto("/bikes?brand=Trekk&sort=price_asc");
    await expect(page).toHaveURL(/\/bikes\?brand=Trek&sort=price_asc$/);
    await expect(count(page)).toHaveText(/^5 /);

    now = null;
    await page.goto("/bikes?brand=Trekk");
    const empty = page.locator(".catalogue-empty");
    await expect(empty).toContainText(gone);
    await noOverflow(page);
    await empty.getByRole("button", { name: all }).click();
    await expect(count(page)).toHaveText(/^25 /);
  });

test("a list of hundreds shows its first page at once and draws the rest on request", async ({ page }) => {
  const card = { kind: "bike", category: "road", category_name: "Đường trường", brand: "Trek", demo: true, revision: 1, poster_path: null, from_price_vnd: 9_000_000, from_price_usd_minor: null, price_converted: false, sizes: ["M"], colours: ["black"], usd_rate: null, available: 3, search_rank: null };
  const cards = Array.from({ length: 650 }, (_, index) => ({ ...card, slug: `bike-${index + 1}`, name: `Xe số ${index + 1}` }));
  const asked: string[] = [];
  let release = () => {};
  const rest = new Promise<void>((resolve) => { release = resolve; });
  await page.route(/\/api\/bikes\?/, async (route) => {
    const params = new URL(route.request().url()).searchParams;
    const offset = Number(params.get("offset") ?? 0);
    if (!params.has("brand")) asked.push(`${offset}+${params.get("limit")}`);
    if (offset) await rest;
    await route.fulfill({ json: cards.slice(offset, offset + Number(params.get("limit"))) }).catch(() => {});
  });
  const tiles = page.locator(".shop-list a.shop-tile");
  await page.goto("/bikes");
  await expect(tiles).toHaveCount(100);
  await expect(count(page)).toHaveText("Đang tải xe…");
  release();
  await expect(count(page)).toHaveText("650 xe");
  await expect(tiles).toHaveCount(100);
  expect(asked).toEqual(["0+100", "100+500", "600+500"]);
  await page.getByRole("button", { name: "Xem thêm (còn 550)" }).click();
  await expect(tiles).toHaveCount(200);
  await expect(tiles.nth(100)).toBeFocused();
  await expect(page).toHaveURL(/\/bikes\?shown=200$/);
  // The way back from a product keeps what was opened; another list starts over.
  await page.reload();
  await expect(tiles).toHaveCount(200);
  await page.goto("/bikes?shown=200&in_stock=true");
  await expect(tiles).toHaveCount(200);
  await page.getByRole("button", { name: "Bỏ lọc: Còn hàng" }).click();
  await expect(page).toHaveURL(/\/bikes$/);
  await expect(tiles).toHaveCount(100);
});

for (const way of ["button", "backdrop"]) test(`a filter sheet closed by its ${way} in the wide layout leaves the focus on something visible`, async ({ page, isMobile }) => {
  test.skip(!isMobile, "Only a phone has the sheet");
  await page.goto("/bikes");
  await page.getByRole("button", { name: "Bộ lọc" }).tap();
  const sheet = page.getByRole("dialog", { name: "Lọc xe đạp" });
  await expect(sheet).toBeVisible();
  await page.setViewportSize({ width: 844, height: 390 });
  await expect(page.locator(".bike-filter-rail")).toBeVisible();
  if (way === "button") await sheet.getByRole("button", { name: /^Xem \d+ xe$/ }).tap();
  else await page.touchscreen.tap(420, 5);
  await expect(page.locator("[data-slot=sheet-content]")).toHaveCount(0);
  await expect.poll(() => page.evaluate(() => document.activeElement !== document.body && !!document.activeElement?.getClientRects().length)).toBe(true);
});

test("a price drag cut off by the phone layout leaves no price behind", async ({ page, isMobile }) => {
  test.skip(isMobile, "The mouse drags here");
  await page.goto("/bikes");
  const wide = page.locator(".bike-filter-rail");
  await expect(wide.getByRole("slider", { name: "Giá tối đa (VND)" })).toBeEnabled();
  const track = wide.locator('[data-slot="slider-track"]');
  await track.scrollIntoViewIfNeeded();
  const box = (await track.boundingBox())!;
  const highest = wide.getByRole("textbox", { name: "Giá tối đa (VND)" });
  await page.mouse.move(box.x + box.width * .75, box.y + 2);
  await page.mouse.down();
  await expect(highest).not.toHaveValue("");
  await page.setViewportSize({ width: 700, height: 900 });
  await expect(wide).toBeHidden();
  await page.setViewportSize({ width: 1440, height: 900 });
  await expect(highest).toHaveValue("");
  await page.mouse.up();
  await expect(page).not.toHaveURL(/price/);
});
