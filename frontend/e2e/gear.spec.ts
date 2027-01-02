import { expect, test } from "@playwright/test";

test("riding gear shows all four categories and toggles them from the catalogue", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/riding-gear");
  const kinds = page.getByRole("group", { name: "Loại sản phẩm" });
  await expect(kinds.getByRole("button")).toHaveText(["Phụ kiện", "Mũ bảo hiểm", "Trang phục", "Thiết bị điện tử"]);
  const helmets = kinds.getByRole("button", { name: "Mũ bảo hiểm" });
  await helmets.press("Enter");
  await expect(helmets).toBeFocused();
  await expect(helmets).toHaveAttribute("aria-pressed", "true");
  await expect(page).toHaveURL(/kind=helmet/);
  await expect(page.getByRole("link", { name: /Fizik Kudo MIPS/ })).toBeVisible();
  await helmets.press("Enter");
  await expect(page).toHaveURL(/\/riding-gear$/);
  await expect(page.getByRole("link", { name: /CamelBak Podium/ })).toBeVisible();
});

test("riding gear retries the same failed request and never presents failure as no stock", async ({ page }) => {
  let fail = true;
  await page.route(/\/api\/products\?.*kind=helmet/, (route) => fail ? route.fulfill({ status: 503 }) : route.continue());
  await page.goto("/riding-gear?kind=helmet");
  await expect(page.getByRole("alert")).toHaveText("Không tải được đồ đi xe.");
  await expect(page.getByText("Không có sản phẩm phù hợp.")).toHaveCount(0);
  fail = false;
  await page.getByRole("button", { name: "Thử lại" }).click();
  await expect(page.getByRole("link", { name: /Fizik Kudo MIPS/ })).toBeVisible();
  await expect(page).toHaveURL(/kind=helmet$/);
});

test("gear prices fall back to explicit VND and never invent an unverified price", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  await page.route(/\/api\/products\?.*kind=accessory/, async (route) => {
    const response = await route.fetch();
    const cards = await response.json();
    await route.fulfill({ response, json: cards.map((card: { slug: string }) =>
      card.slug === "topeak-cagemount" ? { ...card, from_price_vnd: null, from_price_usd_minor: 100 } : card) });
  });
  await page.goto("/riding-gear?kind=accessory");
  await expect(page.getByText("USD unavailable. Prices shown in VND.")).toBeVisible();
  await expect(page.getByRole("link", { name: /CamelBak Podium/ })).toContainText(/275,000\s+VND/);
  await expect(page.getByRole("link", { name: /Topeak CAGEMOUNT/ })).toContainText("Price unverified");
});

test("a signed-out favourite opens sign-in and makes no save request", async ({ page }) => {
  let saves = 0;
  await page.route("**/api/me/favourites/**", (route) => {
    if (route.request().method() !== "GET") saves++;
    return route.continue();
  });
  await page.goto("/riding-gear?kind=helmet");
  await page.getByRole("button", { name: "Yêu thích: Fizik Kudo MIPS" }).press("Enter");
  await expect(page).toHaveURL(/\/account\/login$/);
  expect(saves).toBe(0);
});

for (const colorScheme of ["light", "dark"] as const) {
  test(`filters gear and opens a persisted SKU in ${colorScheme} mode`, async ({ page, isMobile }) => {
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    await page.goto("/riding-gear");
    await expect(page.getByRole("heading", { name: "Đồ đi xe", exact: true })).toBeVisible();
    const sheet = page.getByRole("dialog", { name: "Bộ lọc" });
    if (isMobile) await page.getByRole("button", { name: /^Bộ lọc/ }).click();
    const filters = isMobile ? sheet : page;
    await filters.getByRole("button", { name: "Mũ bảo hiểm", exact: true }).click();
    await filters.getByRole("button", { name: "L", exact: true }).click();
    const maximum = filters.getByRole("textbox", { name: "Giá tối đa (VND)" });
    await maximum.fill("7499999");
    await filters.getByRole("textbox", { name: "Giá từ (VND)" }).fill("7000000");
    await expect(page.getByText("Không có sản phẩm phù hợp.")).toBeVisible();
    await maximum.fill("6000000");
    await expect(filters.getByRole("alert")).toHaveText("Giá từ đang cao hơn giá tối đa.");
    await expect(filters.getByRole("slider", { name: "Giá từ (VND)" })).toBeDisabled();
    await expect(filters.getByRole("slider", { name: "Giá tối đa (VND)" })).toBeDisabled();
    await maximum.fill("7500000");
    const inStock = filters.getByRole("checkbox", { name: "Chỉ hiện hàng có sẵn" });
    await inStock.click();
    await expect(inStock).toBeChecked();
    await expect(page).toHaveURL(/in_stock=true/);
    if (isMobile) {
      await filters.getByRole("button", { name: "Xem sản phẩm (1)" }).click();
      await expect(sheet).toBeHidden();
    }
    // A reload keeps the filters, and the list says what is on.
    await page.reload();
    await expect(page.getByRole("status")).toHaveText("1 sản phẩm");
    await expect(page.getByRole("button", { name: "Bỏ lọc: Cỡ L" })).toBeVisible();

    const helmet = page.getByRole("link", { name: /Fizik Kudo MIPS/ });
    await expect(helmet).toContainText("Còn 12 sản phẩm");
    await helmet.focus();
    await page.keyboard.press("Enter");
    await expect(page.getByRole("heading", { name: "Fizik Kudo MIPS", level: 1 })).toBeVisible();
    const sizes = page.getByRole("group", { name: "Cỡ", exact: true });
    await sizes.getByRole("radio", { name: "M", exact: true }).focus();
    await page.keyboard.press("ArrowRight");
    await expect(sizes.getByRole("radio", { name: "L", exact: true })).toBeChecked();
    await expect(page.getByRole("radio", { name: "Bronze" })).toBeChecked();
    await expect(page.getByRole("status").filter({ hasText: "Còn" })).toHaveText("Còn 4 sản phẩm");
    await expect(page.getByText(/7\.500\.000\s*₫/)).toBeVisible();
    const poster = page.getByRole("img", { name: "Fizik Kudo MIPS" });
    await expect(poster).toBeVisible();
    await expect(poster).toHaveAttribute("src", "/cutouts/fizik-kudo-mips.webp");
    await expect.poll(() => poster.evaluate((image: HTMLImageElement) => image.naturalWidth)).toBeGreaterThan(0);
    await page.getByRole("radio", { name: "White" }).check();
    await expect(poster).toHaveAttribute("src", "/cutouts/fizik-kudo-mips--white.webp");
    await expect(sizes.getByRole("radio", { name: "L", exact: true })).toBeChecked();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);

    await page.getByRole("combobox", { name: "Ngôn ngữ" }).selectOption("en");
    await expect(page.getByRole("group", { name: "Size", exact: true }).getByRole("radio", { name: "L", exact: true })).toBeChecked();
    await expect(page.getByRole("radio", { name: "White" })).toBeChecked();
    await expect(page.getByRole("status").filter({ hasText: "in stock" })).toHaveText("4 in stock");
    await expect(page.getByText("USD unavailable. Prices shown in VND.", { exact: true })).toBeVisible();
  });
}

test("keeps price unknown and excludes bikes from gear detail", async ({ page }) => {
  await page.goto("/parts-tools");
  await page.getByRole("link", { name: /Shimano PD-R550/ }).click();
  await expect(page.getByRole("heading", { name: "Shimano PD-R550" })).toBeVisible();
  await expect(page.getByText("Giá chưa xác minh")).toBeVisible();
  await expect(page.getByRole("button", { name: /Thêm vào giỏ/ })).toHaveCount(0);
  await page.goto("/gear/giant-escape-disc-2");
  await expect(page.getByRole("heading", { name: "Không tìm thấy sản phẩm." })).toBeVisible();
});

test("shows the missing photo message for gear without verified photos", async ({ page }) => {
  await page.goto("/gear/giant-race-day-short-sleeve-jersey");
  await expect(page.getByRole("heading", { name: "Giant Race Day Short Sleeve Jersey" })).toBeVisible();
  await expect(page.getByText("Chưa có ảnh sản phẩm")).toBeVisible();
});

test("half shoe sizes fit their targets and can be selected", async ({ page, isMobile }) => {
  await page.emulateMedia({ colorScheme: isMobile ? "dark" : "light", reducedMotion: "reduce" });
  await page.goto("/gear/fizik-tempo-powerstrap-r5");
  const sizes = page.getByRole("group", { name: /Cỡ/ });
  const half = sizes.getByRole("radio", { name: /^42[.,]5$/ });
  await half.check();
  await expect(half).toBeChecked();
  const fits = await sizes.locator("label").evaluateAll((labels) => labels.every((label) =>
    label.querySelector("span")!.getBoundingClientRect().width + 4 <= label.getBoundingClientRect().width));
  expect(fits).toBe(true);
  await half.focus();
  await page.keyboard.press("ArrowRight");
  await expect(sizes.getByRole("radio", { name: "43", exact: true })).toBeChecked();
});

test("shows the verified Illuminator light set photo", async ({ page }) => {
  await page.goto("/gear/giant-illuminator-light-combo");
  await expect(page.locator(".product-still img").first()).toHaveAttribute("src", /\/photos\/giant-illuminator-light-combo\//);
});

test("lists a part from a newly added category", async ({ page }) => {
  await page.goto("/parts-tools?kind=part");
  await expect(page.getByRole("link", { name: /Schwalbe Tube SV19L/ })).toBeVisible();
});

test("adds a sized jersey to the cart", async ({ page }) => {
  await page.goto("/gear/rapha-mens-core-lightweight-jersey");
  await expect(page.getByRole("heading", { name: "Rapha Men's Core Lightweight Jersey", level: 1 })).toBeVisible();
  await page.getByRole("group", { name: "Cỡ", exact: true }).getByRole("radio", { name: "M", exact: true }).check();
  await page.getByRole("button", { name: /^Thêm vào giỏ/ }).click();
  await expect(page.getByText("Đã thêm vào giỏ hàng.")).toBeVisible();
});

test("drops one filter or all of them, and marks converted prices", async ({ page }) => {
  await page.goto("/bikes?category=road&size=M&min_price_vnd=60000000");
  const status = page.getByRole("status");
  await expect(status).toHaveText("1 xe");
  await expect(page.getByRole("listitem").getByText(/^≈\s86\.526\.000\s*₫$/)).toBeVisible();
  await page.getByRole("button", { name: /^Bỏ lọc: Từ 60\.000\.000/ }).click();
  await expect(status).toHaveText("2 xe");
  await page.getByRole("button", { name: "Xóa bộ lọc" }).click();
  await expect(status).toHaveText("25 xe");
  await expect(page).toHaveURL(/\/bikes$/);
  await expect(page.getByRole("listitem").getByText(/^14\.790\.000\s*₫$/)).toBeVisible();
  // Every bike has a cut-out: no photo of another site stands in the list.
  await expect(page.locator(".shop-photo img:not([src^='/cutouts/'])")).toHaveCount(0);
});

test("offers one button for a size that makers write in two ways", async ({ page, isMobile }) => {
  await page.goto("/bikes?category=folding");
  if (isMobile) await page.getByRole("button", { name: /^Bộ lọc/ }).click();
  const filters = isMobile ? page.getByRole("dialog", { name: "Lọc xe đạp" }) : page;
  await expect(filters.getByRole("button", { name: "S", exact: true })).toHaveCount(1);
  await filters.getByRole("button", { name: "Cao", exact: true }).click();
  if (isMobile) await page.keyboard.press("Escape");
  await expect(page.getByRole("heading", { name: "Brompton C Line - 4-speed" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Brompton P Line - 4-speed" })).toBeVisible();
});

test("lists what is in stock at one store, together with the other filters, and keeps it on reload", async ({ page, isMobile }) => {
  const asked: string[] = [];
  // Hanoi has sold out of one bike; the backend test covers the real query.
  await page.route("**/api/bikes?*", async (route) => {
    const query = new URL(route.request().url()).searchParams;
    asked.push(query.toString());
    const response = await route.fetch();
    const bikes = await response.json() as { slug: string }[];
    await route.fulfill({ response, json: query.get("store") === "hanoi" ? bikes.filter(({ slug }) => slug !== "canyon-endurace-cf-6") : bikes });
  });
  await page.goto("/bikes?category=road");
  const status = page.getByRole("status");
  await expect(status).toHaveText("4 xe");
  if (isMobile) await page.getByRole("button", { name: /^Bộ lọc/ }).click();
  const stores = (isMobile ? page.getByRole("dialog", { name: "Lọc xe đạp" }) : page).getByRole("group", { name: "Còn hàng tại" });
  await stores.getByRole("button", { name: "Hà Nội" }).focus();
  await page.keyboard.press("Space");
  await expect(stores.getByRole("button", { name: "Hà Nội" })).toHaveAttribute("aria-pressed", "true");
  if (isMobile) await page.getByRole("button", { name: "Xem 3 xe" }).click();
  await expect(status).toHaveText("3 xe");
  await expect(page).toHaveURL(/category=road&store=hanoi/);
  await page.reload();
  await expect(status).toHaveText("3 xe");
  await expect(page.getByRole("listitem").getByText(/^Còn \d+ xe tại Hà Nội$/)).toHaveCount(3);
  expect(asked.some((query) => query.includes("category=road") && query.includes("store=hanoi"))).toBe(true);
  await page.getByRole("button", { name: "Bỏ lọc: Còn hàng tại Hà Nội" }).click();
  await expect(status).toHaveText("4 xe");
});

test("ignores a store the shop does not have", async ({ page }) => {
  await page.goto("/bikes?category=road&store=danang");
  await expect(page.getByRole("status")).toHaveText("4 xe");
});

test("keeps every filter when they are chosen faster than the page draws", async ({ page, isMobile }) => {
  await page.goto("/riding-gear?kind=helmet");
  if (isMobile) await page.getByRole("button", { name: /^Bộ lọc/ }).click();
  const filters = isMobile ? page.getByRole("dialog", { name: "Bộ lọc" }) : page.locator(".list-filters-wide");
  await expect(filters.getByRole("button", { name: "Hà Nội" })).toBeVisible();
  await expect(filters.getByRole("button", { name: "L", exact: true })).toBeVisible();
  // One task for all three clicks: React cannot draw in between.
  await filters.evaluate((root) => {
    for (const name of ["L", "Hà Nội"]) [...root.querySelectorAll("button")].find((button) => button.textContent === name)!.click();
    root.querySelector<HTMLInputElement>("input[type=checkbox]")!.click();
  });
  await expect(filters.getByRole("checkbox")).toBeChecked();
  await expect(page).toHaveURL((url) => url.searchParams.get("size") === "L" && url.searchParams.get("store") === "hanoi" && url.searchParams.get("in_stock") === "true");
  const from = filters.getByRole("textbox", { name: "Giá từ (VND)" });
  await from.pressSequentially("1234567");
  await expect(from).toHaveValue("1234567");
  await expect(page).toHaveURL(/size=L.*min_price_vnd=1234567/);
});

for (const [path, close] of [["/bikes", "Xem xe"], ["/riding-gear", "Xem sản phẩm"]] as const) {
  test(`the price handles share the typed filter and keep it on reload (${path})`, async ({ page, isMobile }) => {
    await page.emulateMedia({ reducedMotion: "reduce", colorScheme: "dark" });
    await page.goto(`${path}?sort=price_asc`);
    const open = async () => { if (isMobile) await page.getByRole("button", { name: /^Bộ lọc/ }).click(); };
    await open();
    const filters = isMobile ? page.getByRole("dialog") : page.locator(path === "/bikes" ? ".bike-filter-rail" : ".list-filters-wide");
    const price = filters.getByRole("group", { name: "Giá (VND)", exact: true });
    const from = price.getByRole("slider", { name: "Giá từ (VND)" });
    const to = price.getByRole("slider", { name: "Giá tối đa (VND)" });
    const typed = price.getByRole("textbox", { name: "Giá từ (VND)" });
    await expect(from).toBeEnabled();
    if (!isMobile) {
      await typed.focus();
      await page.keyboard.press("Shift+Tab");
      if (path === "/bikes") await expect(filters.getByRole("group", { name: "Cỡ khác" }).getByRole("button").last()).toBeFocused();
      else await expect(page.getByRole("group", { name: "Loại sản phẩm" }).getByRole("button").last()).toBeFocused();
      await page.keyboard.press("Tab");
      await expect(typed).toBeFocused();
      await page.keyboard.press("Tab");
      await expect(price.getByRole("textbox", { name: "Giá tối đa (VND)" })).toBeFocused();
      await page.keyboard.press("Tab");
      await expect(from).toBeFocused();
    }
    const track = filters.locator('[data-slot="slider-track"]');
    await track.scrollIntoViewIfNeeded();
    const box = (await track.boundingBox())!;
    if (isMobile) {
      await track.tap({ position: { x: Math.round(box.width * .75), y: 2 } });
    } else {
      await page.mouse.move(box.x + box.width * .75, box.y + 2);
      await page.mouse.down();
      await page.mouse.move(box.x + box.width * .85, box.y + 2, { steps: 5 });
      await expect(page).not.toHaveURL(/max_price_vnd/);
      await page.mouse.up();
    }
    await expect(page).toHaveURL(/max_price_vnd=/);
    await to.press("End");
    await expect(page).not.toHaveURL(/max_price_vnd/);
    await from.press("ArrowRight");
    await expect(from).toBeFocused();
    await page.keyboard.press("Tab");
    await expect(to).toBeFocused();
    await to.press("ArrowLeft");
    await expect(page).toHaveURL((url) => url.searchParams.has("min_price_vnd") && url.searchParams.has("max_price_vnd") && url.searchParams.get("sort") === "price_asc");
    const min = new URL(page.url()).searchParams.get("min_price_vnd")!;
    await expect(typed).toHaveValue(min);
    await page.reload();
    await open();
    await expect(from).toHaveAttribute("aria-valuenow", min);
    await expect(to).toBeEnabled();
    await to.press("End");
    await expect(page).not.toHaveURL(/max_price_vnd/);
    if (isMobile && path === "/bikes") {
      await expect(filters.getByRole("button", { name: /^Xem \d+ xe$/ })).toBeVisible();
    } else if (isMobile) {
      await expect(filters.getByRole("button", { name: new RegExp(`^${close} \\(\\d+\\)$`) })).toBeVisible();
      expect(await filters.evaluate((sheet) => sheet.scrollWidth <= sheet.clientWidth)).toBe(true);
    }
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  });
}

test("shows every type name whole on a very wide screen", async ({ page, isMobile }) => {
  test.skip(isMobile, "Only a desktop is this wide");
  await page.setViewportSize({ width: 1920, height: 1000 });
  await page.goto("/bikes");
  const names = page.getByRole("group", { name: "Loại sản phẩm" }).getByRole("button");
  await expect(names).toHaveCount(8);
  for (const name of await names.all()) await expect(name).toBeInViewport({ ratio: .99 });
});

test("keeps the type that has the keyboard focus on the screen", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/bikes");
  const wheel = page.getByRole("group", { name: "Loại sản phẩm" }).first();
  await wheel.getByRole("button", { name: "Đường sỏi" }).focus();
  for (const name of ["Đường trường", "Thành phố", "Trẻ em"]) {
    await page.keyboard.press("Shift+Tab");
    await expect(wheel.getByRole("button", { name })).toBeFocused();
    await expect(wheel.getByRole("button", { name })).toBeInViewport({ ratio: .99 });
  }
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/category=kids/);
  await expect(page.getByRole("status")).toHaveText("2 xe");
});

for (const vi of [true, false]) test(`reads a price as people write it and says when it cannot in ${vi ? "vi" : "en"}`, async ({ page, isMobile }) => {
  await page.addInitScript((locale) => localStorage.setItem("tori-locale", locale), vi ? "vi" : "en");
  await page.goto("/bikes");
  if (isMobile) await page.getByRole("button", { name: vi ? /^Bộ lọc/ : /^Filters/ }).click();
  const filters = isMobile ? page.getByRole("dialog") : page.locator(".bike-filter-rail");
  const from = filters.getByRole("textbox", { name: vi ? /^Giá từ/ : /^Minimum price/ });
  const message = vi ? "Hãy nhập giá bằng số, ví dụ 30.000.000 hoặc 30tr." : "Enter the price as a number, for example 1200.";
  // The test database has no dollar rate, so the English page asks in dong too.
  for (const text of ["30tr", "30 triệu", "30.000.000"]) {
    await from.fill("");
    await from.pressSequentially(text);
    await expect(page).toHaveURL(/min_price_vnd=30000000$/);
    await expect(from).toHaveValue(text);
  }
  await from.fill("cheap");
  await expect(filters.getByText(message)).toHaveCount(0);
  await from.press("Enter");
  await expect(from).toHaveAccessibleDescription(message);
  await expect(page).toHaveURL("/bikes");
  await page.screenshot({ path: test.info().outputPath("price.png") });
  await from.fill("30tr");
  await expect(filters.getByText(message)).toHaveCount(0);
  await expect(page).toHaveURL(/min_price_vnd=30000000$/);
});

test("the words about a price leave with the text they are about", async ({ page, isMobile }) => {
  await page.addInitScript(() => { if (!localStorage.getItem("tori-locale")) localStorage.setItem("tori-locale", "vi"); });
  await page.route(/\/api\/bikes(\?|$)/, async (route) => {
    const response = await route.fetch();
    const bikes = (await response.json()).map((bike: { from_price_vnd: number | null }) => ({ ...bike, from_price_usd_minor: bike.from_price_vnd === null ? null : Math.round(bike.from_price_vnd / 250), usd_rate: { source: "Fixture", effective_on: "2026-12-20", vnd_per_usd: "25000" } }));
    await route.fulfill({ response, json: bikes });
  });
  await page.goto("/bikes");
  const filters = isMobile ? page.getByRole("dialog") : page.locator(".bike-filter-rail");
  const open = async (name: RegExp) => { if (isMobile) await page.getByRole("button", { name }).click(); };
  const unread = filters.getByText(/^(Hãy nhập giá bằng số|Enter the price as a number)/);
  await open(/^Bộ lọc/);
  const from = filters.getByRole("textbox", { name: /^Giá từ/ });
  await from.fill("cheap");
  await from.press("Enter");
  await expect(unread).toBeVisible();
  await from.fill("");
  await expect(unread).toHaveCount(0);
  await from.fill("cheap");
  await from.press("Enter");
  await expect(unread).toBeVisible();
  if (isMobile) await page.keyboard.press("Escape");
  await page.getByRole("combobox", { name: "Ngôn ngữ" }).selectOption({ label: "English · USD" });
  await open(/^Filters/);
  await expect(filters.getByRole("textbox", { name: "Minimum price (USD)" })).toHaveValue("");
  await expect(unread).toHaveCount(0);
  // The list may still be loading: let its route finish before the page closes.
  await page.unrouteAll({ behavior: "wait" });
});

test("sensor shows connection before purchase and can retry a failed delivery estimate", async ({ page }) => {
  const estimate = /\/api\/delivery-estimate\?/;
  let unavailable = true;
  await page.route(estimate, (route) => unavailable ? route.fulfill({ status: 503 }) : route.continue());
  await page.goto("/gear/wahoo-rpm-cadence-sensor");
  const facts = page.locator(".product-deal .gear-summary");
  await expect(facts).toContainText("Bluetooth");
  await expect(facts).toContainText("ANT+");
  await expect(page.getByRole("button", { name: "Thêm vào giỏ (không lắp đặt)" })).toBeVisible();
  await expect(page.getByText("Chưa tính được phí giao hàng.")).toBeVisible();
  unavailable = false;
  const next = page.waitForResponse(estimate);
  await page.getByRole("button", { name: "Thử lại", exact: true }).click();
  expect((await next).ok()).toBe(true);
  await expect(page.getByText("Chưa tính được phí giao hàng.")).toHaveCount(0);
});

test("missing gear opens the shared product search from the keyboard", async ({ page }) => {
  await page.goto("/gear/torishots-missing");
  await expect(page.getByRole("heading", { name: "Không tìm thấy sản phẩm." })).toBeVisible();
  const search = page.getByRole("button", { name: "Tìm sản phẩm khác" });
  await search.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("searchbox").or(page.getByRole("textbox", { name: "Tên, hãng hoặc mã hàng (SKU)" }))).toBeFocused();
});

test("sizes are offered only after a category is chosen", async ({ page, isMobile }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/riding-gear");
  if (isMobile) await page.getByRole("button", { name: /^Bộ lọc/ }).click();
  const filters = isMobile ? page.getByRole("dialog", { name: "Bộ lọc" }) : page;
  const sizes = filters.getByRole("group", { name: "Cỡ", exact: true });
  await expect(filters.getByText("Chọn loại để lọc theo cỡ.")).toBeVisible();
  await expect(sizes).toHaveCount(0);
  await filters.getByRole("button", { name: "Trang phục", exact: true }).click();
  await expect(sizes.getByRole("button", { name: "M", exact: true })).toBeVisible();
  await expect(filters.getByText("Chọn loại để lọc theo cỡ.")).toHaveCount(0);
});
