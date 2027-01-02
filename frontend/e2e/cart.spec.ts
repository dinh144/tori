import { expect, test } from "@playwright/test";

test("switching accounts refreshes equal-revision carts before adding", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  let identity = "first";
  let quantity = 1;
  const cart = () => ({
    checkout_id: identity, revision: 2, usd_rate: { source: "Fixture", effective_on: "2026-12-20", vnd_per_usd: "25000" }, services: [],
    lines: identity === "guest" ? [] : [{
      sku: "TORI-FIZIK-KUDO-MIPS-1", product_slug: "fizik-kudo-mips", name_vi: "Fizik Kudo MIPS", name_en: "Fizik Kudo MIPS",
      options: { size: "M", finish: "Bronze" }, quantity: identity === "first" ? 2 : quantity, unit_vnd: 7500000, unit_usd_minor: 30000,
      includes_bike: false, stock: [{ store_id: 1, available: 10 }],
    }],
  });
  await page.route("**/api/cart", (route) => route.fulfill({ json: cart() }));
  await page.route("**/api/logout", (route) => { identity = "guest"; return route.fulfill({ status: 204 }); });
  await page.route("**/api/auth/login", (route) => { identity = "second"; return route.fulfill({ json: {} }); });
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "test@example.test", role: "customer" } }));
  await page.route("**/api/me/orders", (route) => route.fulfill({ json: [] }));
  await page.route("**/api/cart/lines/*", async (route) => {
    const body = route.request().postDataJSON();
    expect(body).toMatchObject({ checkout_id: "second", revision: 2, quantity: 2 });
    quantity = body.quantity;
    await route.fulfill({ json: cart() });
  });
  await page.goto("/account");
  await page.getByRole("button", { name: "Cart", exact: true }).click();
  await expect(page.getByRole("listitem").filter({ hasText: "Fizik Kudo MIPS" })).toContainText("$600.00");
  await page.keyboard.press("Escape");
  await expect(page.getByRole("button", { name: "Cart (2)", exact: true })).toBeVisible();
  await page.evaluate(() => sessionStorage.setItem("tori-checkout", "{}"));
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("button", { name: "Cart (0)", exact: true })).toBeVisible();
  expect(await page.evaluate(() => sessionStorage.getItem("tori-checkout"))).toBeNull();
  await page.getByLabel("Email address").fill("test@example.test");
  await page.getByLabel("Password", { exact: true }).fill("password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("button", { name: "Cart (1)", exact: true }).click();
  await page.getByRole("link", { name: "Fizik Kudo MIPS" }).click();
  await page.getByRole("button", { name: "Add to cart (unfitted)" }).click();
  await expect(page.getByRole("button", { name: "Cart (2)", exact: true })).toBeVisible();
});

for (const colorScheme of ["light", "dark"] as const) {
  test(`edits a persisted gear cart by keyboard in ${colorScheme}`, async ({ page }) => {
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    await page.goto("/gear/fizik-kudo-mips");
    const add = page.getByRole("button", { name: "Thêm vào giỏ (không lắp đặt)" });
    await add.focus();
    await page.keyboard.press("Enter");
    await expect(page.getByText("Đã thêm vào giỏ hàng.")).toBeVisible();
    const tray = page.getByRole("button", { name: "Giỏ hàng (1)", exact: true });
    await tray.focus();
    await page.keyboard.press("Enter");
    const dialog = page.getByRole("dialog", { name: "Giỏ hàng" });
    await expect(dialog.getByRole("link", { name: "Fizik Kudo MIPS" })).toBeVisible();
    await expect(dialog).toHaveAccessibleDescription("Thêm vào giỏ không giữ hàng.");
    await page.keyboard.press("Escape");
    await expect(tray).toBeFocused();
    await page.keyboard.press("Enter");
    await dialog.getByRole("link", { name: "Xem giỏ hàng" }).click();
    await expect(page).toHaveURL(/\/cart$/);
    await expect(dialog).toBeHidden();

    const increase = page.getByRole("button", { name: "Tăng số lượng: Fizik Kudo MIPS" });
    for (const quantity of [2, 3, 4]) {
      await increase.click();
      await expect(page.getByRole("button", { name: `Giỏ hàng (${quantity})`, exact: true })).toBeVisible();
    }
    await expect(increase).toBeDisabled();
    const width = await page.evaluate(() => document.documentElement.scrollWidth);
    expect(width).toBeLessThanOrEqual(page.viewportSize()!.width);

    await page.getByRole("link", { name: "Fizik Kudo MIPS" }).click();
    await add.click();
    await expect(page.getByRole("alert")).toHaveText("Tồn kho đã thay đổi. Hãy xem lại số lượng.");
    await page.goBack();
    await page.reload();
    await expect(page.getByRole("button", { name: "Giỏ hàng (4)", exact: true })).toBeVisible();
    await expect(increase).toBeDisabled();
    await page.getByRole("button", { name: "Giảm số lượng: Fizik Kudo MIPS" }).click();
    await expect(page.getByRole("button", { name: "Giỏ hàng (3)", exact: true })).toBeVisible();
    await page.getByRole("button", { name: "Xóa: Fizik Kudo MIPS" }).click();
    await expect(page.getByText("Giỏ hàng đang trống.")).toBeVisible();
    await page.reload();
    await expect(page.getByText("Giỏ hàng đang trống.")).toBeVisible();
  });
}

test("refuses a stale edit in another tab and refreshes without silently retrying", async ({ page, context }) => {
  await page.goto("/gear/fizik-kudo-mips");
  await page.getByRole("button", { name: "Thêm vào giỏ (không lắp đặt)" }).click();
  await expect(page.getByRole("button", { name: "Giỏ hàng (1)", exact: true })).toBeVisible();
  await page.goto("/cart");
  const increase = page.getByRole("button", { name: "Tăng số lượng: Fizik Kudo MIPS" });
  await expect(increase).toBeEnabled();

  const other = await context.newPage();
  await other.goto("/cart");
  await other.getByRole("button", { name: "Tăng số lượng: Fizik Kudo MIPS" }).click();
  await expect(other.getByRole("button", { name: "Giỏ hàng (2)", exact: true })).toBeVisible();
  await other.close();

  await increase.click();
  await expect(page.getByRole("alert")).toHaveText("Giỏ hàng đã thay đổi. Hãy xem lại rồi thử lại.");
  await expect(page.getByRole("button", { name: "Giỏ hàng (2)", exact: true })).toBeVisible();
  await increase.click();
  await expect(page.getByRole("button", { name: "Giỏ hàng (3)", exact: true })).toBeVisible();
});

test("shows photo, line totals and subtotal with one checkout link in the summary", async ({ page }) => {
  const line = (sku: string, slug: string, name: string, more: object) => ({
    sku, product_slug: slug, name_vi: name, name_en: name, bike_unit_id: null, quantity: 1, unit_vnd: null, unit_usd_minor: null,
    includes_bike: false, options: {}, stock: [{ store_id: 1, available: 4 }], ...more,
  });
  let lines = [
    line("A", "giant-defy-advanced-2", "Giant Defy Advanced 2", { includes_bike: true, unit_vnd: 86526000, options: { size: "M", finish: "Spruce" } }),
    line("B", "camelbak-podium-620", "CamelBak Podium 620 ml", { quantity: 2, unit_vnd: 275000, options: { size: "620ml", finish: "Red" } }),
    line("C", "shimano-pd-r550", "Shimano PD-R550", {}),
    line("D", "giant-race-day-short-sleeve-jersey", "Giant Race Day Short Sleeve Jersey", { unit_vnd: 1750000 }),
  ];
  await page.route("**/api/cart", (route) => route.fulfill({ json: { checkout_id: "fixture", revision: 2, usd_rate: null, services: [], lines } }));
  await page.goto("/cart");
  const row = (name: string) => page.getByRole("listitem").filter({ hasText: name });
  await expect(row("Giant Defy Advanced 2").locator("img")).toHaveAttribute("src", "/cutouts/giant-defy-advanced-2.webp");
  await expect(row("Giant Defy Advanced 2")).toContainText("Cỡ M, Spruce");
  await expect(row("CamelBak Podium 620 ml").locator("img")).toHaveAttribute("src", "/cutouts/camelbak-podium-620--red.webp");
  await expect(row("CamelBak Podium 620 ml")).toContainText(/550\.000\s*₫/);
  await expect(row("CamelBak Podium 620 ml")).toContainText(/275\.000\s*₫ mỗi sản phẩm/);
  await expect(row("Shimano PD-R550")).toContainText("Giá chưa xác minh");
  await expect(row("Giant Race Day Short Sleeve Jersey")).toContainText("Chưa có ảnh");
  const summary = page.getByRole("region", { name: "Tóm tắt" });
  await expect(summary.getByRole("definition").first()).toHaveText(/^≈\s88\.826\.000\s*₫$/);
  await expect(summary).toContainText("Chưa gồm 1 món chưa có giá.");
  await expect(summary).toContainText("Chưa tính, tùy khu vực bạn chọn ở bước sau");
  const checkout = page.getByRole("link", { name: "Tiếp tục thanh toán" });
  await expect(summary).toContainText("Shimano PD-R550 chưa có giá xác minh.");
  await expect(checkout).toHaveCount(0);
  lines = lines.filter(({ sku }) => sku !== "C");
  await page.reload();
  await expect(checkout).toHaveCount(1);
  await checkout.focus();
  await expect(checkout).toBeInViewport({ ratio: 1 });
  expect(await checkout.evaluate((link) => getComputedStyle(link.parentElement!).position)).not.toBe("fixed");
});

test("a cart photo that does not load is not replaced by one of another colour", async ({ page }) => {
  const line = (sku: string, slug: string, name: string, finish: string) => ({
    sku, product_slug: slug, name_vi: name, name_en: name, bike_unit_id: null, quantity: 1, unit_vnd: 19900000, unit_usd_minor: null,
    includes_bike: true, options: { size: "M", finish }, stock: [{ store_id: 1, available: 4 }],
  });
  await page.route("**/api/cart", (route) => route.fulfill({ json: { checkout_id: "fixture", revision: 2, usd_rate: null, services: [], lines: [line("A", "trek-fx-2-gen-4", "Trek FX 2 Gen 4", "Lava")] } }));
  await page.route("**/cutouts/trek-fx-2-gen-4--lava*", (route) => route.abort());
  await page.goto("/cart");
  const row = page.getByRole("listitem").filter({ hasText: "Trek FX 2 Gen 4" });
  await expect(row).toContainText("Chưa có ảnh");
  await page.waitForLoadState("networkidle");
  await expect(row.locator("img")).toHaveCount(0);
});

test("the cart tray marks a converted price from the moment it opens", async ({ page }) => {
  await page.goto("/bikes/canyon-grizl-6");
  await page.getByRole("button", { name: "Thêm vào giỏ", exact: true }).click();
  await expect(page.getByText("Đã thêm vào giỏ hàng.")).toBeVisible();
  await page.waitForLoadState("networkidle");
  // From here the catalogue, which knows that the maker gave the price in another currency, never answers.
  await page.route("**/api/products?*", () => {});
  await page.getByRole("button", { name: "Giỏ hàng (1)", exact: true }).click();
  await expect(page.getByRole("dialog").locator(".cart-unit-price")).toHaveText(/^≈\s52\.413\.780\s*₫$/);
});

for (const [quantity, available, advice] of [
  [1, 0, "Hãy xóa món đó để thanh toán."], [2, 0, "Hãy xóa món đó để thanh toán."], [2, 1, "Hãy giảm số lượng hoặc xóa món đó để thanh toán."],
] as const) test(`${quantity} in the cart with ${available} left says what helps`, async ({ page }) => {
  await page.route("**/api/cart", (route) => route.fulfill({ json: {
    checkout_id: "fc9aa5b0-6da9-4daf-8a83-56dace17bf45", revision: 1, usd_rate: null, card_limit_vnd: 99_999_999, services: [],
    lines: [{ bike_unit_id: null, sku: "GONE", product_slug: null, name_vi: "Đèn", name_en: "Light", options: {}, quantity, unit_vnd: 500_000, unit_usd_minor: null, weight_grams: 100, includes_bike: false, stock: [{ store_id: 1, available }] }],
  } }));
  await page.goto("/cart");
  await expect(page.locator(".cart-summary").getByRole("status")).toHaveText(new RegExp(`\\. ${advice}$`));
});

test("keeps a rejected edit at the server quantity and updates the drawer subtotal on success", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("tori-locale", "vi"));
  let quantity = 1;
  let refused = true;
  const cart = () => ({
    checkout_id: "cart-layout-fixture", revision: quantity, card_limit_vnd: 100_000_000, usd_rate: null, services: [],
    lines: [{ sku: "TEST-SENSOR", name_vi: "Cảm biến thử", name_en: "Test sensor", options: {}, quantity,
      unit_vnd: 999000, unit_usd_minor: null, includes_bike: false, weight_grams: 15, stock: [{ store_id: 1, available: 3 }] }],
  });
  await page.route("**/api/cart", (route) => route.fulfill({ json: cart() }));
  await page.route("**/api/cart/lines/*", (route) => {
    if (refused) return route.fulfill({ status: 409, json: { detail: { code: "stock_unavailable" } } });
    quantity = route.request().method() === "DELETE" ? 0 : route.request().postDataJSON().quantity;
    return route.fulfill({ json: { ...cart(), lines: quantity ? cart().lines : [] } });
  });
  await page.goto("/cart");
  await page.getByRole("button", { name: "Tăng số lượng: Cảm biến thử" }).click();
  await expect(page.getByRole("listitem").filter({ hasText: "Cảm biến thử" })).toContainText("Không cập nhật được số lượng.");
  await expect(page.getByRole("button", { name: "Giỏ hàng (1)" })).toBeVisible();
  refused = false;
  await page.getByRole("button", { name: "Giỏ hàng (1)" }).click();
  const dialog = page.getByRole("dialog", { name: "Giỏ hàng" });
  await expect(dialog.locator("dd")).toContainText("999.000");
  await dialog.getByRole("button", { name: "Tăng số lượng: Cảm biến thử" }).click();
  await expect(dialog.locator("dd")).toContainText("1.998.000");
  await dialog.getByRole("button", { name: "Xóa: Cảm biến thử" }).click();
  await expect(dialog.getByRole("link", { name: "Xem giỏ hàng" })).toHaveCount(0);
  await dialog.getByRole("button", { name: "Tiếp tục mua sắm" }).click();
  await expect(page.getByRole("button", { name: "Giỏ hàng (0)" })).toBeFocused();
  await expect(page.getByRole("link", { name: "Xem đồ đi xe", exact: true })).toHaveAttribute("href", "/riding-gear");
  await expect(page.getByRole("main")).not.toContainText("Thêm vào giỏ không giữ hàng.");
});
