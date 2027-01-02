import { expect, test } from "@playwright/test";
import { expectDrawn } from "./model-drawn";
import { painted } from "./painted";

test.beforeEach(async ({ page, baseURL }) => {
  await page.route("**/*", (route) =>
    new URL(route.request().url()).origin === baseURL ? route.fallback() : route.abort());
});

for (const locale of ["vi", "en"] as const) {
  test(`public titles, descriptions, and store area in ${locale}`, async ({ page }) => {
    await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
    const vi = locale === "vi";
    const description = page.locator('head meta[name="description"]');
    await page.goto("/");
    await expect(page).toHaveTitle(vi ? "Cửa hàng xe đạp | Tori" : "Bike shop | Tori");
    await expect(description).toHaveAttribute("content", vi ? /^Tori là cửa hàng/ : /^Tori is a bike shop/);
    await page.goto("/journal/no-such-article");
    await expect(page).toHaveTitle(vi ? "Không tìm thấy bài viết | Tori" : "Article not found | Tori");
    await page.goto("/trade-in");
    await expect(page).toHaveURL(/\/account\/login$/);
    await expect(page).toHaveTitle(vi ? "Thu cũ đổi mới | Tori" : "Trade in your bike | Tori");
    await expect(page.locator("main").getByRole("heading", { name: vi ? "Đăng nhập" : "Sign in" })).toBeVisible();
    await page.goto("/stores");
    const store = page.getByRole("article").filter({ has: page.getByRole("heading", { name: vi ? "Khu vực" : "Area", exact: true }) });
    await expect(store.getByText("Phường Bến Thành", { exact: true })).toBeVisible();
  });

  test(`empty checkout offers shopping before any steps in ${locale}`, async ({ page }) => {
    await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
    const vi = locale === "vi";
    await page.goto("/checkout?step=3");
    await expect(page.getByRole("heading", { name: vi ? "Chưa có gì để thanh toán" : "Nothing to check out", level: 1 })).toBeVisible();
    await expect(page.getByRole("heading", { name: vi ? "Liên hệ" : "Contact" })).toHaveCount(0);
    const browse = page.locator("main").getByRole("link", { name: vi ? "Xem xe đạp" : "Shop bikes" });
    await browse.focus();
    await page.keyboard.press("Enter");
    await expect(page).toHaveURL(/\/bikes$/);
  });

  test(`unpriced gear has a contact link and no purchase in ${locale}`, async ({ page }) => {
    await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
    const vi = locale === "vi";
    await page.goto("/gear/shimano-pd-r550");
    const product = page.locator(".product-top");
    await expect(product.getByText(vi ? "Chưa có giá xác minh nên chưa thể đặt mua." : "Ordering is unavailable until the price is verified.")).toBeVisible();
    const priceHelp = product.getByRole("link", { name: vi ? "Hỏi cửa hàng về giá" : "Ask the shop for a price" });
    await expect(priceHelp).toHaveAttribute("href", "/support");
    await expect(product.getByRole("button", { name: vi ? /Thêm vào giỏ/ : /Add to cart/ })).toHaveCount(0);
    await expect(product.locator(".near")).toHaveCount(0);
    await priceHelp.press("Enter");
    await expect(page.getByRole("link", { name: vi ? "Đăng nhập để trò chuyện" : "Sign in to chat" })).toBeVisible();
  });
}

test("the phone leaves the stock, exchange credit and back link clear", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.addInitScript(() => { if (!localStorage.getItem("tori-locale")) localStorage.setItem("tori-locale", "en"); });
  await page.emulateMedia({ colorScheme: "dark", reducedMotion: "reduce" });
  await page.route("**/api/bikes/giant-defy-advanced-2?*", async (route) => {
    const response = await route.fetch();
    const bike = await response.json();
    await route.fulfill({ response, json: { ...bike,
      variants: bike.variants.map((variant: { price_vnd: number | null }) => ({ ...variant,
        price_usd_minor: variant.price_vnd === null ? null : Math.round(variant.price_vnd * 100 / 26200) })),
      usd_rate: { source: "ExchangeRate-API", effective_on: "2027-01-02", vnd_per_usd: "26200" } } });
  });
  await page.goto("/bikes/giant-defy-advanced-2");
  await expect(page.locator(".product-buy")).toHaveCSS("position", "static");
  await expect(page.locator(".site-header .chat-open")).toBeVisible();
  const credit = page.getByRole("link", { name: "Rates By Exchange Rate API" });
  await credit.focus();
  await expect(credit).toBeInViewport({ ratio: 1 });
  await credit.click({ trial: true });
  await page.evaluate(() => localStorage.setItem("tori-locale", "vi"));
  await page.reload();
  const back = page.locator(".product-back .back-link");
  await expect(back).toContainText("Đường trường");
  const links = page.locator(".product-links");
  expect((await back.boundingBox())!.y).toBeLessThan((await links.boundingBox())!.y);
});

test("the Sirrus frame and gears are readable in Vietnamese on a phone", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");
  const frame = page.locator(".turntable dd").filter({ hasText: /^Khung nhôm Specialized A1$/ });
  await expect(frame).toBeVisible();
  const gears = page.locator(".turntable dd").filter({ hasText: /^Bộ đề MicroSHIFT 8 tốc độ$/ });
  await expect(gears).toBeVisible();
  await expect(gears).toHaveCSS("overflow", "visible");
  await page.goto("/bikes/specialized-sirrus-x-2-0");
  await page.locator(".product-disclosure > summary").first().click();
  await expect(page.locator(".product-facts").getByText(/^Khung nhôm Specialized A1 Premium/).first()).toBeVisible();
});

test("sorts catalogue prices and restores the choice from the address", async ({ page, isMobile }) => {
  await page.goto("/bikes");
  const open = async () => {
    if (isMobile) await page.getByRole("button", { name: /^Bộ lọc/ }).click();
  };
  const sort = page.getByRole("combobox", { name: "Sắp xếp" });
  await sort.selectOption("price_desc");
  await expect(page).toHaveURL(/sort=price_desc/);
  await page.reload();
  await expect(sort).toHaveValue("price_desc");
  await sort.selectOption("price_asc");
  await expect(page).toHaveURL(/sort=price_asc/);
  await sort.selectOption("default");
  await expect(page).not.toHaveURL(/sort=/);
  await open();
  const filters = isMobile ? page.getByRole("dialog", { name: "Lọc xe đạp" }) : page;
  await filters.getByRole("textbox", { name: "Giá tối đa (VND)" }).fill("1");
  if (isMobile) await filters.getByRole("button", { name: /^Xem (?:\d+ )?xe$/ }).click();
  const empty = page.getByRole("region", { name: "Không có xe phù hợp." });
  await expect(empty).toBeVisible();
  await expect(empty.getByText(/Đang lọc theo.*Đến/)).toBeVisible();
  await empty.getByRole("button", { name: "Xóa bộ lọc" }).click();
  await expect(page).not.toHaveURL(/max_price_vnd=/);
  await expect(page.getByRole("heading", { name: "Giant Escape Disc 2" })).toBeVisible();
});


for (const locale of ["vi", "en"] as const) {
  test(`renders sorted catalogue prices and empty filters in ${locale}`, async ({ page, isMobile }) => {
    await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);

    try {
      // Keep real API sorting; supply a fixed USD conversion without a live rate feed.
      if (locale === "en") await page.route("**/api/bikes?*", async (route) => {
        const response = await route.fetch();
        const rows = await response.json();
        await route.fulfill({ response, json: rows.map((row: { from_price_vnd: number | null }) => ({
          ...row, from_price_usd_minor: row.from_price_vnd === null ? null : Math.round(row.from_price_vnd / 250),
        })) });
      });

      await page.goto("/bikes");
      const vi = locale === "vi";
      const filterName = vi ? "Bộ lọc" : "Filters";

      const open = async () => {
        if (isMobile) await page.getByRole("button", { name: new RegExp(`^${filterName}`) }).click();
      };

      const filters = isMobile ? page.getByRole("dialog", { name: vi ? "Lọc xe đạp" : "Filter bikes" }) : page;

      for (const direction of ["price_desc", "price_asc"] as const) {
        const sort = page.getByRole("combobox", { name: vi ? "Sắp xếp" : "Sort by" });
        await sort.selectOption(direction);

        await expect(page).toHaveURL(new RegExp(`sort=${direction}`));

        const list = page.locator("ul.shop-list:not([aria-hidden])");
        await expect(list).toBeVisible();
        await expect(list).not.toHaveAttribute("aria-busy", "true");

        const prices = list.locator(".shop-tile > strong");

        await expect.poll(async () => {
          const values = (await prices.allTextContents())
            .filter((text) => /[0-9]/.test(text))
            .map((text) => Number(text.replace(/[^0-9]/g, "")));

          return values.length > 1 &&
            values.some((value) => value !== values[0]) &&
            values.every((value, index) =>
              index === 0 ||
              (direction === "price_asc"
                ? value >= values[index - 1]
                : value <= values[index - 1])
            );
        }).toBe(true);

        await page.reload();
        await expect(sort).toHaveValue(direction);

        await expect(list).toBeVisible();
        await expect(list).not.toHaveAttribute("aria-busy", "true");
        await expect(prices.first()).toBeVisible();
      }

      await open();

      await filters.getByRole("textbox", {
        name: vi ? "Giá tối đa (VND)" : "Maximum price (VND)",
      }).fill("1");

      if (isMobile) await filters.getByRole("button", { name: vi ? /^Xem (?:\d+ )?xe$/ : /^Show bikes/ }).click();

      const empty = page.getByRole("region", {
        name: vi ? "Không có xe phù hợp." : "No matching bikes.",
      });

      await expect(
        empty.getByText(vi ? /Đang lọc theo.*Đến/ : /Current filters.*Up to/)
      ).toBeVisible();

      await empty.getByRole("button", {
        name: vi ? "Xóa bộ lọc" : "Clear filters",
      }).click();

      await expect(page).not.toHaveURL(/max_price_vnd=|sort=/);

      const restoredList = page.locator("ul.shop-list:not([aria-hidden])");
      await expect(restoredList).toBeVisible();
      await expect(restoredList).not.toHaveAttribute("aria-busy", "true");
      await expect(restoredList.locator(".shop-tile").first()).toBeVisible();
    } finally {
      if (locale === "en") {
        await page.unrouteAll({ behavior: "wait" });
      }
    }
  });
}

test("the list and a bike's page load the first photo before everything else", async ({ page }) => {
  const asked: string[] = [];
  page.on("request", (request) => asked.push(new URL(request.url()).pathname));
  const times = (path: string) => asked.filter((item) => item === path).length;
  await page.goto("/bikes");
  const cards = page.locator(".shop-photo img");
  await expect(cards.nth(1)).toHaveAttribute("fetchpriority", "high");
  await expect(cards.nth(1)).toHaveAttribute("loading", "eager");
  await expect(cards.nth(2)).toHaveAttribute("loading", "lazy");
  await expect(page.getByRole("group", { name: "Loại sản phẩm" }).locator("img")).toHaveCount(0);
  await page.waitForLoadState("networkidle");
  // Once, early: the filters take their sizes from the same answer.
  expect(times("/api/bikes")).toBe(1);
  // The Vietnamese files hold every Vietnamese letter and ₫.
  expect(asked.filter((path) => path.includes("-latin-ext-"))).toEqual([]);
  expect(asked.some((path) => /be-vietnam-pro-vietnamese-400/.test(path))).toBe(true);

  asked.length = 0;
  await page.goto("/bikes/brompton-c-line-4-speed");
  await expect(page.locator(".view-thumb img").nth(1)).toHaveAttribute("src", /^\/photos\/.+-160\.webp$/);
  await page.waitForLoadState("networkidle");
  expect(times("/api/bikes/brompton-c-line-4-speed")).toBe(1);
});

test("shop, product, home and cart pages load photos from our own server only", async ({ page, baseURL }) => {
  const external: string[] = [];
  page.on("request", (request) => {
    const url = new URL(request.url());
    if (request.resourceType() === "image" && /^https?:$/.test(url.protocol) && url.origin !== baseURL) external.push(request.url());
  });
  const loaded = async (name: string) => {
    const photo = page.getByRole("img", { name, exact: true }).first();
    await photo.scrollIntoViewIfNeeded();
    await expect.poll(() => photo.evaluate((image: HTMLImageElement) => image.naturalWidth)).toBeGreaterThan(0);
    return photo;
  };
  await page.goto("/bikes");
  const card = page.getByRole("listitem").filter({ hasText: "Trek FX 2" }).locator("img").first();
  await expect(card).toHaveAttribute("src", "/cutouts/trek-fx-2-gen-4.webp");
  await card.scrollIntoViewIfNeeded();
  await expect.poll(() => card.evaluate((image: HTMLImageElement) => image.naturalWidth)).toBeGreaterThan(0);
  await page.goto("/gear/shimano-pd-r550");
  await expect(await loaded("Shimano PD-R550")).toHaveAttribute("src", /^\/photos\/shimano-pd-r550\//);
  await page.goto("/gear/giant-rev-pro");
  await expect(await loaded("Giant Rev Pro")).toHaveAttribute("src", "/cutouts/giant-rev-pro.webp");
  await page.goto("/");
  await page.locator("img.cutout").first().waitFor();
  await page.goto("/cart");
  await page.waitForLoadState("networkidle");
  expect(external).toEqual([]);
});

test("labels converted cart prices as estimates before checkout", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  await page.route("**/api/cart", (route) => route.fulfill({ json: {
    checkout_id: "fixture", revision: 2, services: [], usd_rate: { source: "Fixture", effective_on: "2026-12-20", vnd_per_usd: "25000" },
    lines: [{ sku: "TORI-WAHOO-RPM-CADENCE-SENSOR-1", quantity: 1, name_en: "Wahoo RPM Cadence Sensor", unit_vnd: 1100000, unit_usd_minor: 4400, options: {}, stock: [{ store_id: 1, available: 1 }] }],
  } }));
  await page.goto("/cart");
  await expect(page.getByText(/USD prices are estimates.*Fixture.*Dec 20, 2026/)).toBeVisible();
});

test("finds a bike from home, filters the catalogue and compares two bikes", async ({ page, isMobile }) => {
  await page.goto("/");
  if (isMobile) {
    await page.getByRole("button", { name: "Mở menu" }).click();
    await page.getByRole("menuitem", { name: "Xe đạp", exact: true }).click();
  } else {
    await page.getByRole("link", { name: "Xe đạp", exact: true }).click();
  }
  await expect(page.getByRole("heading", { name: "Xe đạp" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Giant Escape Disc 2" })).toBeVisible();
  const filtersTrigger = page.getByRole("button", { name: /^Bộ lọc/ });
  const filtersSheet = page.getByRole("dialog", { name: "Lọc xe đạp" });
  if (isMobile) {
    await filtersTrigger.click();
    await expect(filtersSheet).toBeVisible();
  }
  const filters = isMobile ? filtersSheet : page;
  await filters.getByRole("button", { name: "Đường trường", exact: true }).click();
  await filters.getByRole("checkbox", { name: "Còn hàng" }).check();
  if (isMobile) {
    await filters.getByRole("button", { name: /^Xem (?:\d+ )?xe$/ }).click();
    await expect(filtersSheet).toBeHidden();
    await expect(filtersTrigger).toHaveAccessibleName("Bộ lọc (2)");
    await expect(filtersTrigger).toBeFocused();
  }
  await expect(page.getByRole("heading", { name: "Giant Defy Advanced 2" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Giant Escape Disc 2" })).toHaveCount(0);
  await page.getByRole("link", { name: /Giant Defy Advanced 2/ }).click();
  await expect(page.getByRole("heading", { name: "Giant Defy Advanced 2", level: 1 })).toBeVisible();
  await page.goBack();
  await page.getByRole("listitem").filter({ hasText: "Giant Defy Advanced 2" }).getByRole("link", { name: "So sánh", exact: true }).click();
  const secondBike = page.getByRole("combobox", { name: "Chọn xe thứ hai" });
  await expect(page.getByRole("table", { name: "So sánh xe đạp." }).getByRole("columnheader", { name: "Giant Defy Advanced 2" })).toBeVisible();
  await expect(secondBike.getByRole("option", { name: "Giant Defy Advanced 2" })).toBeDisabled();
  await secondBike.focus();
  await expect(secondBike).toBeFocused();
  await secondBike.selectOption({ label: "Giant Escape Disc 2" });
  await expect(page).toHaveURL(/bike=giant-defy-advanced-2&bike=giant-escape-disc-2/);
  await expect(page.getByRole("columnheader", { name: "Giant Defy Advanced 2" })).toBeVisible();
  await expect(page.getByRole("columnheader", { name: "Giant Escape Disc 2" })).toBeVisible();
  await expect(page.getByRole("row", { name: /Giá.*86\.526\.000.*14\.790\.000/ })).toBeVisible();
});

test("closes the phone menu with the keyboard", async ({ page, isMobile }) => {
  test.skip(!isMobile, "The wide header has no menu button.");
  await page.goto("/");
  const trigger = page.getByRole("button", { name: "Mở menu" });
  await trigger.focus();
  await page.keyboard.press("Enter");
  const close = page.getByRole("menuitem", { name: "Đóng", exact: true });
  await expect(close).toBeVisible();
  // The last entry of the menu: one step up from the first.
  await expect(page.getByRole("menuitem").first()).toBeFocused();
  await page.keyboard.press("ArrowUp");
  await expect(close).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(close).toHaveCount(0);
  await expect(trigger).toBeFocused();
  await trigger.tap();
  await close.tap();
  await expect(close).toHaveCount(0);
});

test("gets a fit result and switches from Vietnamese VND to English USD", async ({ page, isMobile }) => {
  await page.goto("/");
  await page.getByRole("link", { name: "Tìm cỡ xe", exact: true }).click();
  const model = page.getByRole("combobox", { name: "Mẫu tham khảo" });
  await model.selectOption("city");
  await model.focus();
  await expect(model).toHaveValue("city");
  const height = page.getByRole("textbox", { name: "Chiều cao (cm)" });
  await page.keyboard.press("Tab");
  await expect(height).toBeFocused();
  await height.fill("170");
  await page.keyboard.press("Tab");
  await expect(page.getByRole("button", { name: "Tra cỡ xe" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "Cỡ theo bảng của hãng" })).toBeVisible();
  await expect(page.getByRole("link", { name: /Bảng chiều cao của hãng.*Escape/ })).toBeVisible();
  if (isMobile) {
    await page.getByRole("button", { name: "Mở menu" }).click();
    await page.getByRole("menuitem", { name: "Xe đạp", exact: true }).click();
  } else {
    await page.getByRole("link", { name: "Xe đạp", exact: true }).click();
  }
  await expect(page.getByText(/14\.790\.000\s*₫/)).toBeVisible();
  const menu = page.locator("#phone-menu-trigger");
  if (await menu.isVisible()) await menu.click();
  await page.getByRole("combobox", { name: "Ngôn ngữ" }).selectOption({ label: "English · USD" });
  await expect(page.getByRole("heading", { name: "Bikes" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Giant Escape Disc 2" })).toBeVisible();
  await expect(page.getByText("USD unavailable. Prices shown in VND.")).toBeVisible();
});

test("opens riding gear with the keyboard under reduced motion", async ({ page, isMobile }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");
  const action = (isMobile ? page.getByRole("region", { name: "Xe nổi bật" }) : page.getByRole("banner"))
    .getByRole("navigation", { name: "Danh mục cửa hàng" }).getByRole("link", { name: "Đồ đi xe", exact: true });
  await expect(action).toHaveAttribute("href", "/riding-gear");
  for (let tab = 0; tab < 40; tab++) {
    await page.keyboard.press("Tab");
    if (await action.evaluate((link) => link === document.activeElement)) break;
  }
  await expect(action).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "Đồ đi xe", exact: true, level: 1 })).toBeVisible();
});

test.describe("reviewed Sirrus media", () => {
  test.beforeEach(async ({ page }) => {
    await page.route("**/sirrus.jpg", route => route.fulfill({ path: "e2e/sirrus.jpg" }));
    await page.route("**/api/bikes/specialized-sirrus-x-2-0?*", async (route) => {
      const response = await route.fetch();
      const bike = await response.json();
      const media = {
        id: 1, version: "v1", glb_path: "/sirrus.glb",
        poster_path: "/sirrus.jpg", angle_paths: [], reference_size: null,
      };
      await route.fulfill({ response, json: {
        ...bike, demo: false, media,
        variants: bike.variants.map((variant: object) => ({ ...variant, media })),
      } });
    });
  });

  test("keeps the still available if the 3D model fails", async ({ page }) => {
    await page.route("**/sirrus.glb", (route) => route.abort());
    await page.goto("/bikes/specialized-sirrus-x-2-0");
    const still = page.getByRole("img", { name: "Specialized Sirrus X 2.0" });
    await expect(still).toBeVisible();
    await page.getByRole("button", { name: "Mở mô hình 3D" }).click();
    await expect(page.getByText("Không tải được mô hình 3D. Bạn vẫn có thể xem ảnh xe.")).toBeVisible();
    await expect(still).toBeVisible();
  });

  test("returns from a reviewed single-poster 3D model to its still by keyboard", async ({ page }) => {
    let releaseModel: () => void = () => {};
    const modelReady = new Promise<void>((resolve) => { releaseModel = resolve; });
    await page.route("**/sirrus.glb", async (route) => {
      await modelReady;
      await route.fulfill({ path: "e2e/sirrus.glb", contentType: "model/gltf-binary" });
    });
    await page.addInitScript(() => Object.defineProperty(navigator, "xr", { value: { isSessionSupported: async () => true } }));
    await page.goto("/bikes/specialized-sirrus-x-2-0");
    const still = page.getByRole("img", { name: "Specialized Sirrus X 2.0", exact: true });
    const open = page.getByRole("button", { name: "Mở mô hình 3D" });
    const back = page.getByRole("button", { name: "Quay lại ảnh xe" });
    await expect(still).toBeVisible();
    await expect(page.getByRole("button", { name: "Góc chính" })).toHaveCount(0);
    await open.focus();
    await page.keyboard.press("Enter");
    try {
      await expect(page.getByText("Đang tải mô hình…")).toBeVisible();
      await expect(back).toBeFocused();
    } finally {
      releaseModel();
    }
    await expect(page.getByRole("button", { name: "Xoay 45°" })).toBeVisible({ timeout: 12_000 });
    await expectDrawn(page.locator(".model"));
    // Nobody checked the size of this model, so it has no AR even where the browser can show it.
    await expect(page.getByRole("button", { name: /AR/ })).toHaveCount(0);
    await expect(back).toBeFocused();
    await page.keyboard.press("Space");
    await expect(open).toBeFocused();
    await expect(page.locator(".model")).toHaveCount(0);
    await expect(still).toBeVisible();
  });
});

test("shows the admin sign-in to a logged-out visitor", async ({ page }) => {
  await page.goto("/admin/products");
  await expect(page.getByRole("heading", { name: "Đăng nhập nhân viên" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Đăng nhập" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Sản phẩm", exact: true })).toHaveCount(0);
  await expect(page.getByText("Giant Defy Advanced 2")).toHaveCount(0);
});

const publicPageGroups = {
  "home and catalogue": [
    ["/", "Ngồi lên xe, phố chậm lại."],
    ["/bench", "Ráp thử phụ kiện"],
    ["/bikes", "Xe đạp"],
    ["/missing", "Không tìm thấy trang."],
  ],
  "road, city and mountain bikes": [
    ["/bikes/giant-defy-advanced-2", "Giant Defy Advanced 2"],
    ["/bikes/giant-escape-disc-2", "Giant Escape Disc 2"],
    ["/bikes/giant-talon-1", "Giant Talon 1"],
  ],
  "gravel, city and folding bikes": [
    ["/bikes/liv-devote-2", "Liv Devote 2"],
    ["/bikes/trek-fx-2-gen-4", "Trek FX 2 Gen 4"],
    ["/bikes/brompton-c-line-4-speed", "Brompton C Line - 4-speed"],
  ],
  "comparison, fit and riding gear": [
    ["/compare?bike=giant-defy-advanced-2&bike=giant-escape-disc-2", "So sánh xe đạp."],
    ["/fit", "Tìm cỡ xe"],
    ["/riding-gear", "Đồ đi xe"],
  ],
  "parts, workshop and stores": [
    ["/parts-tools", "Phụ tùng & dụng cụ"],
    ["/workshop", "Đặt lịch xưởng"],
    ["/stores", "Cửa hàng Tori"],
  ],
  "voting": [
    ["/launch", "Bạn muốn Tori nhập gì?"],
  ],
};

for (const [group, pages] of Object.entries(publicPageGroups)) {
  test(`keeps public pages within the viewport and free of browser errors in ${group}`, async ({ page }) => {
    const errors: string[] = [];
    page.on("pageerror", (error) => errors.push(error.message));
    page.on("console", (message) => {
      if (message.type() === "error") errors.push(message.text());
    });
    for (const [path, name] of pages) {
      await page.goto(path);
      await expect(page.getByRole("heading", { name, exact: true, level: 1 })).toBeVisible();
      const fits = await page.evaluate(async () => {
        await document.fonts.ready;
        return document.documentElement.scrollWidth <= innerWidth;
      });
      expect(fits, path).toBe(true);
    }
    expect(errors).toEqual([]);
  });
}

for (const theme of ["light", "dark"] as const) {
  test(`keeps the bike list and detail keyboard-accessible in ${theme}`, async ({ page, viewport, isMobile }) => {
    await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
    const screenshotDir = process.env.TORI_PAIR_SCREENSHOTS;
    async function checkLayout(name: string) {
      expect(await page.evaluate(async () => {
        await document.fonts.ready;
        return document.documentElement.scrollWidth <= innerWidth;
      })).toBe(true);
      if (screenshotDir) {
        await page.evaluate(() => window.scrollTo({ top: 0, behavior: "instant" }));
        await painted(page);
        await page.screenshot({ path: `${screenshotDir}/${name}-${viewport?.width}-${theme}.png`, animations: "disabled" });
      }
    }

    await page.goto("/bikes");
    await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
    await expect(page.getByRole("heading", { name: "Giant Escape Disc 2" })).toBeVisible();
    await checkLayout("list");
    const filtersTrigger = page.getByRole("button", { name: /^Bộ lọc/ });
    if (isMobile) {
      await filtersTrigger.focus();
      await page.keyboard.press("Enter");
      await expect(page.getByRole("dialog", { name: "Lọc xe đạp" })).toBeVisible();
    }
    const road = page.getByRole("button", { name: "Đường trường", exact: true });
    await road.focus();
    await page.keyboard.press("Space");
    await expect(road).toHaveAttribute("aria-pressed", "true");
    const all = page.getByRole("button", { name: "Tất cả", exact: true });
    await all.focus();
    await page.keyboard.press("Space");
    await expect(all).toHaveAttribute("aria-pressed", "true");
    if (isMobile) {
      await page.keyboard.press("Escape");
      await expect(filtersTrigger).toBeFocused();
    }
    await expect(page.getByRole("heading", { name: "Giant Escape Disc 2" })).toBeVisible();

    const bike = page.getByRole("link", { name: /Giant Defy Advanced 2/ });
    await bike.focus();
    await page.keyboard.press("Enter");
    await expect(page.getByRole("heading", { name: "Giant Defy Advanced 2", level: 1 })).toBeVisible();
    const poster = page.getByRole("img", { name: "Giant Defy Advanced 2" });
    await expect(poster).toBeVisible();
    await expect(poster).toHaveAttribute("src", "/cutouts/giant-defy-advanced-2--abyss-black-chrome.webp");
    await expect.poll(() => poster.evaluate((image: HTMLImageElement) => image.naturalWidth)).toBeGreaterThan(0);
    await checkLayout("detail");
    const buy = page.getByRole("button", { name: "Thêm vào giỏ", exact: true });
    await buy.focus();
    await page.keyboard.press("Enter");
    await expect(page.getByText("Đã thêm vào giỏ hàng.")).toBeVisible();
    await expect(page.getByRole("img", { name: "Giant Defy Advanced 2" })).toBeVisible();
  });
}

test("changes the photo of a bike with the keyboard", async ({ page }) => {
  await page.goto("/bikes/trek-fx-2-gen-4");
  const mainView = page.getByRole("button", { name: "Góc chính" });
  const sideView = page.getByRole("button", { name: "Góc 2" });
  // The maker's photos of the other colour, Lava, stay out.
  await expect(page.getByRole("button", { name: "Xem thêm 6 ảnh" })).toBeVisible();
  await mainView.focus();
  await page.keyboard.press("ArrowRight");
  await expect(sideView).toBeFocused();
  await page.keyboard.press("Space");
  await expect(sideView).toHaveAttribute("aria-pressed", "true");
  await mainView.focus();
  await page.keyboard.press("Space");
  await expect(mainView).toHaveAttribute("aria-pressed", "true");
});

test("keeps colour and size apart and marks a pair that is not made", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" }); // keeps the photo in place of the 3D model
  await page.route("**/api/bikes/giant-defy-advanced-2?*", async (route) => {
    const response = await route.fetch();
    const bike = await response.json();
    await route.fulfill({ response, json: { ...bike, variants: bike.variants
      .filter(({ options }: { options: Record<string, string> }) => !(options.finish === "Spruce" && options.size === "XL"))
      .map((variant: { options: Record<string, string> }) => variant.options.finish === "Spruce" && variant.options.size === "L" ? { ...variant, available: 0, purchasable: false } : variant) } });
  });
  await page.goto("/bikes/giant-defy-advanced-2");
  const sizes = page.getByRole("group", { name: "Cỡ", exact: true });
  await expect(sizes.getByRole("radio")).toHaveCount(6);
  await sizes.getByRole("radio", { name: "XL", exact: true }).check();
  // The other colour has no XL: the choice moves to a size that exists, and says so.
  await page.getByRole("radio", { name: "Spruce" }).check();
  await expect(page.getByRole("img", { name: "Giant Defy Advanced 2" })).toHaveAttribute("src", "/cutouts/giant-defy-advanced-2.webp");
  await expect(page.getByText(/Spruce không có cỡ XL\. Đang chọn/)).toBeVisible();
  await expect(sizes.getByRole("radio", { name: "XL, không có" })).toBeDisabled();
  await sizes.getByRole("radio", { name: "L, tạm hết" }).check();
  await expect(page.getByRole("status").filter({ hasText: "Hết hàng" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Thêm vào giỏ", exact: true })).toHaveCount(0);
});

test("says when the photo shows another colour", async ({ page }) => {
  await page.goto("/bikes/brompton-g-line-8-speed");
  await expect(page.getByRole("radio", { name: "Brompton Blue" })).toBeChecked();
  await expect(page.getByText(/Chưa có ảnh màu/)).toHaveCount(0);
  await page.getByRole("radio", { name: "Forest Green" }).check();
  await expect(page.getByText("Ảnh đang hiện màu Brompton Blue. Chưa có ảnh màu Forest Green.")).toBeVisible();
});

test("a long name keeps the photo note and compare link readable", async ({ page }) => {
  await page.emulateMedia({ colorScheme: "light", reducedMotion: "reduce" });
  await page.goto("/bikes/brompton-electric-c-line-4-speed");
  // This colour has no photo, so a note stands above the link.
  await page.getByRole("radio", { name: "Đen", exact: true }).check();
  const deal = page.locator(".product-deal");
  for (const words of [deal.locator(".photo-note"), deal.getByRole("link", { name: "So với xe khác" })]) {
    await expect(words).toBeVisible();
    const behind = await words.screenshot({ animations: "disabled", style: ".product-deal :is(.photo-note, .product-links a) { color: transparent !important }" });
    const contrast = await words.evaluate(async (element, image) => {
      const bitmap = await createImageBitmap(new Blob([Uint8Array.from(atob(image), (letter) => letter.charCodeAt(0))]));
      const context = new OffscreenCanvas(bitmap.width, bitmap.height).getContext("2d")!;
      const light = ([r, g, b]: ArrayLike<number>) => [r, g, b].map((part) => part / 255).map((part) => part <= .04045 ? part / 12.92 : ((part + .055) / 1.055) ** 2.4).reduce((sum, part, index) => sum + part * [.2126, .7152, .0722][index], 0);
      context.fillStyle = getComputedStyle(element).color;
      context.fillRect(0, 0, 1, 1);
      const text = light(context.getImageData(0, 0, 1, 1).data);
      context.drawImage(bitmap, 0, 0);
      const { data } = context.getImageData(0, 0, bitmap.width, bitmap.height);
      let darkest = 1;
      for (let i = 0; i < data.length; i += 4) darkest = Math.min(darkest, light(data.subarray(i, i + 3)));
      return (darkest + .05) / (text + .05);
    }, behind.toString("base64"));
    expect(contrast).toBeGreaterThanOrEqual(4.5);
  }
});

test("leaves out a photo that does not load", async ({ page }) => {
  await page.route("**/*", (route) => /\/photos\/trek-fx-2-gen-4\//.test(route.request().url()) ? route.abort() : route.fallback());
  // The photos are the subject: the bike stays a photo, so its 3D model does not compete with them for the main thread.
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/bikes/trek-fx-2-gen-4");
  await expect(page.getByRole("img", { name: "Trek FX 2 Gen 4" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Góc 2" })).toHaveCount(0);
});

test("a thumbnail without its small copy shows the full photo", async ({ page }) => {
  await page.route("**/photos/trek-fx-2-gen-4/*-160.webp", (route) => route.abort());
  await page.goto("/bikes/trek-fx-2-gen-4");
  const thumb = page.getByRole("button", { name: "Góc 2" }).locator("img");
  await expect(thumb).toHaveAttribute("src", /\/photos\/trek-fx-2-gen-4\/[^-]+\.webp$/);
  await expect.poll(() => thumb.evaluate((image: HTMLImageElement) => image.naturalWidth)).toBeGreaterThan(160);
});

test("a chosen photo that fails hands the keyboard focus to the main view", async ({ page }) => {
  // The photo itself in both widths; its button keeps the 160 px copy.
  await page.route(/\/photos\/trek-fx-2-gen-4\/[^-]+(-720)?\.webp$/, (route) => route.abort());
  await page.goto("/bikes/trek-fx-2-gen-4");
  const main = page.getByRole("button", { name: "Góc chính" });
  await main.focus();
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("Space");
  await expect(page.getByRole("button", { name: "Xem thêm 5 ảnh" })).toBeVisible();
  await expect(main).toBeFocused();
  await expect(main).toHaveAttribute("aria-pressed", "true");
});

test("the photo stays in place when every other photo fails", async ({ page }) => {
  const photo = page.getByRole("img", { name: "Trek FX 2 Gen 4" });
  // The photo is the subject: without motion the bike does not turn into its 3D model.
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/bikes/trek-fx-2-gen-4");
  await expect(page.getByRole("button", { name: "Góc 2" })).toBeVisible();
  await page.waitForLoadState("networkidle");
  const top = (await photo.boundingBox())!.y;
  await page.route("**/photos/trek-fx-2-gen-4/*", (route) => route.abort());
  await page.reload();
  await expect(page.getByRole("button", { name: "Góc 2" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: /^Xem thêm/ })).toHaveCount(0);
  await page.waitForLoadState("networkidle");
  expect((await photo.boundingBox())!.y).toBeCloseTo(top, 0);
});

for (const colorScheme of ["light", "dark"] as const) {
  test(`the focus outline of a main button stands out in ${colorScheme}`, async ({ page }) => {
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    for (const [path, name] of [["/bikes/trek-fx-2-gen-4", "Thêm vào giỏ"], ["/account/login", "Đăng nhập"]] as const) {
      await page.goto(path);
      const button = page.getByRole("button", { name, exact: true }).last();
      await expect(button).toBeEnabled();
      await page.keyboard.press("Tab");
      await button.focus();
      const ratio = await button.evaluate((element) => {
        const brush = document.createElement("canvas").getContext("2d", { willReadFrequently: true })!;
        const light = (color: string) => {
          brush.fillStyle = color;
          brush.fillRect(0, 0, 1, 1);
          const [r, g, b] = [...brush.getImageData(0, 0, 1, 1).data].map((value) => value / 255).map((value) => value <= .04045 ? value / 12.92 : ((value + .055) / 1.055) ** 2.4);
          return .2126 * r + .7152 * g + .0722 * b + .05;
        };
        const style = getComputedStyle(element);
        if (style.outlineStyle !== "solid") return 0;
        let ground = element.parentElement!;
        while (ground.parentElement && getComputedStyle(ground).backgroundColor === "rgba(0, 0, 0, 0)") ground = ground.parentElement;
        const pair = [light(style.outlineColor), light(getComputedStyle(ground).backgroundColor)];
        return Math.max(...pair) / Math.min(...pair);
      });
      expect(ratio, path).toBeGreaterThanOrEqual(3);
    }
  });
}

test("shows price, stock, terms and a whole buy button in the first view", async ({ page }) => {
  for (const [slug, price] of [["giant-defy-advanced-2", /^≈\s86\.526\.000\s*₫$/], ["brompton-g-line-8-speed", /^≈\s93\.284\.731\s*₫$/], ["trek-fx-2-gen-4", /^19\.900\.000\s*₫$/]] as const) {
    await page.goto(`/bikes/${slug}`);
    await expect(page.getByText(price)).toBeVisible();
    const stock = page.locator(".product-deal .near");
    await expect(stock.getByRole("status")).toHaveText(/^Còn [1-9]\d* xe$/);
    await expect(stock.locator('span[data-in="true"]').first()).toBeVisible();
    await expect(page.getByRole("button", { name: "Thêm vào giỏ", exact: true })).toBeInViewport({ ratio: 1 });
  }
  await expect(page.getByText(/trả hàng trong 7 ngày sau ngày nhận/)).toBeVisible();
  await expect(page.locator("article a[href='/support']")).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Bên trong chiếc xe." })).toBeVisible();
  await page.locator(".product-disclosure > summary").first().click();
  await expect(page.getByRole("term").filter({ hasText: /^Phanh$/ })).toBeVisible();
  await expect(page.getByText("Phụ tùng và dịch vụ")).toHaveCount(0);
});

test("compares the main parts, then only the differences, then every maker's row", async ({ page }) => {
  await page.goto("/compare?bike=trek-fx-2-gen-4&bike=giant-escape-disc-2");
  const table = page.getByRole("table", { name: "So sánh xe đạp." });
  await expect(table.getByRole("row", { name: /^Bộ đề Shimano CUES U4000 Shimano CUES U3020$/ })).toBeVisible();
  await expect(table.getByRole("row", { name: /^Lốp Bontrager H2 Comp, .* Giant S-X2,/ })).toBeVisible();
  await expect(table.getByRole("row", { name: /^Loại xe/ })).toBeVisible();
  const rows = await table.getByRole("row").count();
  const differences = page.getByRole("switch", { name: "Chỉ hiện điểm khác" });
  await differences.focus();
  await page.keyboard.press("Space");
  await expect(table.getByRole("row", { name: /^Loại xe/ })).toHaveCount(0);
  await expect(table.getByRole("row", { name: /^Bộ đề/ })).toBeVisible();
  await differences.click();
  await page.getByRole("switch", { name: "Hiện mọi thông số của hãng" }).click();
  await expect.poll(() => table.getByRole("row").count()).toBeGreaterThan(rows + 5);
  await expect(table.getByRole("row", { name: /Hãng chưa công bố/ }).first()).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
});

test("shows both sizes when a height falls in two, and leads to the bikes", async ({ page }) => {
  await page.goto("/fit");
  const height = page.getByRole("textbox", { name: "Chiều cao (cm)" });
  await height.fill("173");
  await page.keyboard.press("Enter");
  await expect(page.locator(".fit-result li")).toHaveCount(2);
  await expect(page.locator(".fit-result li").first()).toContainText("cm");
  await expect(page.getByRole("link", { name: "Xem Giant Defy Advanced 2" })).toHaveAttribute("href", "/bikes/giant-defy-advanced-2");
  await expect(page.getByRole("link", { name: "Xe khác cùng loại" })).toHaveAttribute("href", "/bikes?category=road");
  await height.fill("120");
  await page.keyboard.press("Enter");
  await expect(page.getByText("Chiều cao ngoài bảng cỡ của mẫu này")).toBeVisible();
  await expect(page.getByText("Cỡ của bạn")).toHaveCount(0);
});

for (const vi of [true, false]) test(`reads a height in metres and says when it cannot in ${vi ? "vi" : "en"}`, async ({ page }) => {
  await page.addInitScript((locale) => localStorage.setItem("tori-locale", locale), vi ? "vi" : "en");
  await page.goto("/fit");
  const height = page.getByLabel(vi ? "Chiều cao (cm)" : "Height (cm)");
  for (const text of ["1.7", "1,7", "1m70"]) {
    await height.fill("");
    await height.pressSequentially(text);
    await height.press("Enter");
    await expect(page.getByText("170 cm", { exact: true })).toBeVisible();
  }
  for (const text of ["tall", "5.7", "5,7"]) {
    await height.fill(text);
    await expect(height).toHaveAccessibleDescription(vi ? "Đứng thẳng, đo chiều cao không mang giày." : "Stand straight and measure without shoes.");
    await height.press("Enter");
    await expect(height).toHaveAccessibleDescription(vi ? /Nhập chiều cao bằng cm, ví dụ 170/ : /Enter height in cm, for example 170/);
  }
  await page.screenshot({ path: test.info().outputPath("height.png") });
});

test("the product page asks for its 3D model once", async ({ page }) => {
  const asked: string[] = [];
  page.on("request", (request) => { if (request.url().endsWith(".glb")) asked.push(new URL(request.url()).pathname); });
  await page.goto("/bikes/specialized-sirrus-x-2-0");
  await expect.poll(async () => Number(await page.locator(".viewer .model").getAttribute("data-triangles"))).toBeGreaterThan(1000);
  expect(asked).toEqual(["/models/specialized-sirrus-x-2-0.glb"]);
});

test("comparison starts with one choice and the available demo pair", async ({ page }) => {
  await page.goto("/compare");
  const comparison = page.locator(".compare-page");
  await expect(comparison.getByRole("combobox")).toHaveCount(1);
  await expect(comparison.getByRole("link", { name: "Thử so sánh 3D" })).toBeVisible();
  await comparison.getByRole("combobox", { name: "Chọn xe đầu tiên" }).selectOption("giant-defy-advanced-2");
  const selected = comparison.locator(".compare-selected").filter({ has: page.getByRole("link", { name: "Giant Defy Advanced 2", exact: true }) });
  const next = comparison.locator(".compare-selected").filter({ has: page.getByRole("combobox", { name: "Chọn xe thứ hai" }) });
  await expect(selected).toBeVisible();
  await expect(next).toBeVisible();
  await expect(next).toHaveCSS("border-top-width", "1px");
  if (page.viewportSize()!.width >= 896) {
    const first = (await selected.boundingBox())!;
    const second = (await next.boundingBox())!;
    expect(second.y).toBe(first.y);
    expect(second.height).toBe(first.height);
    expect(second.width).toBeCloseTo(first.width, 0);
  }
  const table = comparison.getByRole("table");
  await expect(table.getByRole("rowheader", { name: "Giá từ" })).toBeVisible();
  const rows = await table.getByRole("row").count();
  await comparison.getByRole("switch", { name: "Hiện mọi thông số của hãng" }).click();
  await expect.poll(() => table.getByRole("row").count()).toBeGreaterThan(rows);
});

test("retries only the failed comparison bike and keeps the selection", async ({ page }) => {
  const chosen = "/api/bikes/trek-fx-2-gen-4";
  const failed = "/api/bikes/giant-escape-disc-2";
  let chosenRequests = 0;
  let failedRequests = 0;
  let unavailable = true;
  await page.route((url) => url.pathname === chosen, (route) => { chosenRequests++; return route.fallback(); });
  await page.route((url) => url.pathname === failed, (route) => {
    failedRequests++;
    return unavailable ? route.fulfill({ status: 503 }) : route.fallback();
  });
  await page.goto("/compare?bike=trek-fx-2-gen-4&bike=giant-escape-disc-2");
  const comparison = page.locator(".compare-page");
  await expect(comparison.getByRole("link", { name: "Trek FX 2 Gen 4", exact: true })).toBeVisible();
  await expect(comparison.getByRole("alert")).toHaveText("Không tải được xe này.");
  const chosenBeforeRetry = chosenRequests;
  const failedBeforeRetry = failedRequests;
  unavailable = false;
  await comparison.getByRole("button", { name: "Thử lại" }).click();
  await expect(comparison.getByRole("table")).toBeVisible();
  await expect(comparison.getByRole("combobox").nth(1)).toHaveValue("giant-escape-disc-2");
  expect(chosenRequests).toBe(chosenBeforeRetry);
  expect(failedRequests).toBe(failedBeforeRetry + 1);
});

test("keeps a missing height inline and retries a failed size chart with the same inputs", async ({ page }) => {
  let requests = 0;
  await page.route("**/api/fit?*", (route) => ++requests === 1
    ? route.fulfill({ status: 503 })
    : route.continue());
  await page.goto("/fit");
  const height = page.getByRole("textbox", { name: "Chiều cao (cm)" });
  const submit = page.getByRole("button", { name: "Tra cỡ xe" });
  await expect(page.locator(".fit-dial")).toHaveCount(0);
  await submit.press("Enter");
  await expect(height).toBeFocused();
  await expect(height).toHaveAttribute("aria-invalid", "true");
  await expect(height).toHaveAccessibleDescription(/Hãy nhập chiều cao của bạn/);
  expect(requests).toBe(0);
  await height.fill("173");
  await submit.click();
  await expect(page.getByRole("alert")).toContainText("Không tải được bảng cỡ");
  await expect(height).toHaveValue("173");
  await page.getByRole("button", { name: "Thử lại" }).press("Enter");
  await expect(page.locator(".fit-result li")).toHaveCount(2);
  await expect(page.locator(".fit-result li strong")).toHaveText(["S", "M"]);
  const positions = await page.locator(".fit-layout").evaluate((layout) => {
    const box = (selector: string) => layout.querySelector(selector)!.getBoundingClientRect();
    return {
      formBottom: box(".fit-form").bottom,
      sizes: box(".fit-result ul").toJSON(),
      dial: box(".fit-dial").toJSON(),
      chartTop: box(".fit-chart").top,
    };
  });
  if (page.viewportSize()!.width < 896) {
    expect(positions.sizes.top).toBeGreaterThan(positions.formBottom);
    expect(positions.dial.top).toBeGreaterThanOrEqual(positions.sizes.bottom);
  } else {
    expect(positions.sizes.top).toBeLessThan(positions.formBottom);
    expect(positions.dial.top).toBeLessThan(positions.sizes.bottom);
    expect(positions.dial.left).toBeGreaterThan(positions.sizes.right);
  }
  expect(positions.dial.bottom).toBeLessThan(positions.chartTop);
  await page.getByLabel("Mẫu tham khảo").selectOption("city");
  await expect(page.locator(".fit-result li")).toHaveCount(0);
});

test("keeps named sample views and zoom after the model fails", async ({ page }) => {
  await page.route("**/pilot/road.glb", (route) => route.abort());
  await page.goto("/bike-scale-demo");
  await page.getByRole("button", { name: "Nhìn ngang" }).press("Enter");
  await expect(page.getByRole("button", { name: "Nhìn ngang" })).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("button", { name: "Mở mô hình 3D" }).press("Enter");
  await expect(page.getByRole("status").filter({ hasText: "Không tải được mô hình 3D" })).toBeVisible();
  await page.getByRole("button", { name: "Phóng to ảnh" }).press("Enter");
  await expect(page.getByRole("dialog")).toBeVisible();
});

test("aligns bike prices and keeps favourite controls outside the photos", async ({ page, isMobile }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/bikes");
  const list = page.getByRole("list", { name: "Xe đạp" });
  await expect(list).not.toHaveAttribute("aria-busy", "true");
  const bikes = list.getByRole("listitem");
  await expect(bikes.first().locator(".shop-tile > strong")).toBeVisible();
  await page.evaluate(() => document.fonts.ready);
  const prices = await bikes.evaluateAll((nodes) => {
    const top = nodes[0].getBoundingClientRect().top;
    return nodes.filter((node) => node.getBoundingClientRect().top === top)
      .map((node) => node.querySelector(".shop-tile > strong")!.getBoundingClientRect().top);
  });
  expect(prices).toHaveLength(isMobile ? 2 : 4);
  expect(new Set(prices).size, prices.join(", ")).toBe(1);
  expect(prices[0]).toBeLessThan(isMobile ? 844 : 900);
  const first = bikes.first();
  await expect(first.getByRole("link", { name: /^Xem xe Brompton/ })).toBeVisible();
  const heart = first.getByRole("button", { name: /^Yêu thích:/ });
  const photo = (await first.locator(".shop-photo").boundingBox())!;
  const price = (await first.locator(".shop-tile > strong").boundingBox())!;
  const title = (await first.getByRole("heading", { level: 2 }).boundingBox())!;
  const favourite = (await heart.boundingBox())!;
  expect(photo.y + photo.height).toBeLessThanOrEqual(price.y);
  expect(price.y + price.height).toBeLessThanOrEqual(favourite.y);
  expect(favourite.x + favourite.width).toBeCloseTo(photo.x + photo.width);
  expect(title.y + title.height).toBeGreaterThan(favourite.y);
  expect(title.y).toBeLessThan(favourite.y + favourite.height);
  await heart.click();
  await expect(page).toHaveURL(/\/account\/login$/);
});

test("keeps VND prices when USD is unavailable and refuses unverified prices", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  await page.route("**/api/bikes?*", async (route) => {
    const response = await route.fetch();
    const rows = await response.json();
    await route.fulfill({ response, json: rows.map((row: { slug: string; from_price_vnd: number | null }) => ({
      ...row, category_name: undefined, from_price_usd_minor: null,
      from_price_vnd: row.slug === "giant-defy-advanced-2" ? null : row.from_price_vnd,
    })) });
  });
  await page.goto("/bikes");
  await expect(page.getByText("USD unavailable. Prices shown in VND.", { exact: true })).toBeVisible();
  const list = page.getByRole("list", { name: "Bikes" });
  await expect(list.locator(".shop-tile > strong").first()).toContainText("VND");
  const defy = list.getByRole("listitem").filter({ has: page.getByRole("link", { name: "View bike Giant Defy Advanced 2" }) });
  await expect(defy).toContainText("Road");
  await expect(defy).toContainText("Price unverified");
  await expect(defy.locator("[data-in]")).toHaveCount(0);
});

test("separates bike sizes, keeps live choices and retries a refused request", async ({ page, isMobile }) => {
  await page.goto("/bikes");
  const trigger = page.getByRole("button", { name: /^Bộ lọc/ });
  if (isMobile) await trigger.press("Enter");
  const filters = isMobile ? page.getByRole("dialog", { name: "Lọc xe đạp" }) : page.getByRole("complementary", { name: "Lọc xe đạp" });
  const frame = filters.getByRole("group", { name: "Cỡ khung" });
  const bar = filters.getByRole("group", { name: "Độ cao tay lái" });
  const high = bar.getByRole("button", { name: "Cao" });
  await expect(frame.getByRole("button", { name: "58" })).toBeVisible();
  await expect(frame.getByRole("button", { name: "Cao" })).toHaveCount(0);
  await high.press("Space");
  await expect(high).toHaveAttribute("aria-pressed", "true");
  await frame.getByRole("button", { name: "58" }).press("Space");
  await expect(high).toHaveAttribute("aria-pressed", "false");
  await expect(page).toHaveURL(/size=58/);
  const min = filters.getByRole("textbox", { name: "Giá từ (VND)" });
  const max = filters.getByRole("textbox", { name: "Giá tối đa (VND)" });
  await min.fill("5000000");
  await max.fill("1");
  await expect(filters.getByRole("alert")).toHaveText("Giá từ đang cao hơn giá tối đa.");
  if (isMobile) {
    await expect(filters.getByRole("button", { name: "Xem xe", exact: true })).toBeInViewport({ ratio: 1 });
    await page.keyboard.press("Escape");
    await expect(trigger).toBeFocused();
  }
  await expect(page.locator("#bike-results [role=status]")).toHaveText("");
  await expect(page).toHaveURL(/size=58.*max_price_vnd=1/);
  const failing = "**/api/bikes?*max_price_vnd=100000000*";
  await page.route(failing, (route) => route.fulfill({ status: 503, json: {} }));
  if (isMobile) await trigger.click();
  await max.fill("100000000");
  if (isMobile) await filters.getByRole("button", { name: "Đóng" }).click();
  await expect(page.getByRole("alert")).toHaveText("Không lọc được xe.");
  await page.unroute(failing);
  await page.getByRole("button", { name: "Thử lại" }).click();
  await expect(page.getByRole("alert")).toHaveCount(0);
  await expect(page.getByRole("list", { name: "Xe đạp" })).toBeVisible();
  await expect(page).toHaveURL(/size=58.*max_price_vnd=100000000/);
});
