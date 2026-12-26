import { AxeBuilder } from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const helmet = "TORI-FIZIK-KUDO-MIPS-";
const name = "Fizik Kudo MIPS";

/** Fills the cart of this browser through the shop itself. */
async function fill(page: Page, lines: Record<string, number>) {
  await page.goto("/");
  for (const [sku, quantity] of Object.entries(lines)) {
    const { checkout_id, revision } = await (await page.request.get("/api/cart")).json();
    const added = await page.request.put(`/api/cart/lines/${sku}`, { headers: { Origin: new URL(page.url()).origin }, data: { checkout_id, revision, quantity } });
    expect(added.ok(), await added.text()).toBe(true);
  }
  await page.goto("/cart");
}

const inCart = async (page: Page) => Object.fromEntries((await (await page.request.get("/api/cart")).json()).lines.map((line: { sku: string; quantity: number }) => [line.sku, line.quantity]));
const lines = (page: Page) => page.getByRole("list", { name: "Giỏ hàng" }).getByRole("listitem");
const saved = (page: Page) => page.getByRole("region", { name: "Để dành mua sau" });

/** The shop's answer about a product with something else in one version. */
async function sellNow(page: Page, slug: string, sku: string, change: object | null) {
  await page.route(`**/api/products/${slug}?*`, async (route) => {
    const response = await route.fetch();
    const product = await response.json();
    product.variants = product.variants.flatMap((variant: { sku: string }) => variant.sku !== sku ? [variant] : change ? [{ ...variant, ...change }] : []);
    await route.fulfill({ response, json: product });
  });
}

for (const colorScheme of ["light", "dark"] as const) {
  test(`changes the size and colour of a line with the keyboard in ${colorScheme}`, async ({ page }) => {
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    await fill(page, { [`${helmet}1`]: 2 });
    await expect(lines(page)).toContainText("Cỡ M, Bronze");
    await page.getByRole("button", { name: `Đổi cỡ, màu: ${name}` }).press("Enter");
    const choice = page.getByRole("combobox", { name: `Cỡ và màu: ${name}` });
    await expect(choice).toBeFocused();
    await expect(choice.getByRole("option")).toHaveCount(6);
    await expect(choice.getByRole("option", { name: /Cỡ L, Black/ })).toHaveText(/7\.500\.000\s*₫ · còn 4/);
    await choice.selectOption(`${helmet}6`);
    // Nothing changes before it is confirmed.
    expect(await inCart(page)).toEqual({ [`${helmet}1`]: 2 });
    const axe = await new AxeBuilder({ page }).include(".cart-body").withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
    expect(axe.violations).toEqual([]);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
    await page.getByRole("button", { name: "Đổi", exact: true }).press("Enter");
    await expect(lines(page)).toContainText("Cỡ L, Black");
    await expect(choice).toHaveCount(0);
    expect(await inCart(page)).toEqual({ [`${helmet}6`]: 2 });
    // The keyboard goes on in the cart, not from the top of the page.
    await expect.poll(() => page.evaluate(() => !!document.activeElement?.closest(".cart-page"))).toBe(true);
  });
}

test("joins two lines that become the same version, but not above the stock", async ({ page }) => {
  await fill(page, { [`${helmet}1`]: 2, [`${helmet}2`]: 2, [`${helmet}3`]: 3 });
  const bronze = lines(page).filter({ hasText: "Bronze" });
  await bronze.getByRole("button", { name: "Đổi cỡ, màu" }).click();
  await bronze.getByRole("combobox").selectOption(`${helmet}3`);
  await expect(bronze.getByRole("status")).toHaveText("Phiên bản này còn 4, giỏ sẽ có 5. Hãy giảm số lượng trước.");
  await expect(bronze.getByRole("button", { name: "Đổi", exact: true })).toBeDisabled();
  await bronze.getByRole("combobox").selectOption(`${helmet}2`);
  await expect(bronze.getByRole("status")).toHaveText("Phiên bản này đã có trong giỏ. Hai dòng sẽ gộp thành một, số lượng 4.");
  await bronze.getByRole("button", { name: "Đổi", exact: true }).click();
  await expect(lines(page)).toHaveCount(2);
  expect(await inCart(page)).toEqual({ [`${helmet}2`]: 4, [`${helmet}3`]: 3 });
});

test("the price, the pickup rule and the subtotal follow the new version", async ({ page }) => {
  const line = (sku: string, more: object) => ({
    sku, product_slug: "fizik-kudo-mips", name_vi: name, name_en: name, bike_unit_id: null, quantity: 1, unit_usd_minor: null, includes_bike: false,
    stock: [{ store_id: 1, available: 4 }], ...more,
  });
  const cart = (one: object) => ({ checkout_id: "fixture", revision: 2, usd_rate: null, card_limit_vnd: 99_999_999, services: [], lines: [one] });
  const medium = line(`${helmet}1`, { unit_vnd: 7500000, weight_grams: 288, options: { size: "M", finish: "Bronze" } });
  const large = line(`${helmet}4`, { unit_vnd: 8100000, weight_grams: null, options: { size: "L", finish: "Bronze" } });
  await page.route("**/api/cart", (route) => route.fulfill({ json: cart(medium) }));
  await page.route(`**/api/cart/lines/${helmet}1/variant`, (route) => {
    expect(route.request().postDataJSON()).toEqual({ checkout_id: "fixture", revision: 2, sku: `${helmet}4` });
    return route.fulfill({ json: cart(large) });
  });
  await sellNow(page, "fizik-kudo-mips", `${helmet}4`, { price_vnd: 8100000, pickup_only: true });
  await page.goto("/cart");
  const summary = page.getByRole("region", { name: "Tóm tắt" });
  await expect(summary).toContainText(/7\.500\.000\s*₫/);
  await expect(page.getByText("Chỉ nhận tại cửa hàng")).toHaveCount(0);
  await page.getByRole("button", { name: /^Đổi cỡ, màu/ }).click();
  await page.getByRole("combobox", { name: /^Cỡ và màu/ }).selectOption(`${helmet}4`);
  // Said before the change, and it stays with the line after it.
  await expect(page.locator("p").filter({ hasText: /^8\.100\.000\s*₫ · còn 4$/ })).toBeVisible();
  await expect(page.getByText("Chỉ nhận tại cửa hàng")).toBeVisible();
  await page.getByRole("button", { name: "Đổi", exact: true }).click();
  await expect(page.getByRole("combobox", { name: /^Cỡ và màu/ })).toHaveCount(0);
  await expect(page.getByText("Chỉ nhận tại cửa hàng")).toBeVisible();
  await expect(summary).toContainText(/8\.100\.000\s*₫/);
  await expect(summary).toContainText("Không có cho giỏ hàng này");
});

test("the fit warning still stands beside a part whose bike changes size", async ({ page }) => {
  await fill(page, { "TORI-GIANT-ESCAPE-DISC-2-3": 1 });
  const benches = await (await page.request.get("/api/bench/giant-escape-disc-2?locale=vi")).json();
  const part = benches.find((item: { sku: string | null; fit: { result: string } }) => item.sku && item.fit.result === "does_not_fit");
  await fill(page, { [part.sku]: 1 });
  const warning = page.getByRole("status").filter({ hasText: "Không vừa với" });
  await expect(warning).toBeVisible();
  await page.getByRole("button", { name: /^Đổi cỡ, màu: Giant Escape Disc 2/ }).click();
  await page.getByRole("combobox", { name: /^Cỡ và màu/ }).selectOption("TORI-GIANT-ESCAPE-DISC-2-1");
  await page.getByRole("button", { name: "Đổi", exact: true }).click();
  await expect(lines(page).filter({ hasText: "Cỡ L" })).toBeVisible();
  await expect(warning).toBeVisible();
});

test("saves a line for later and brings it back, outside every total", async ({ page }) => {
  await fill(page, { [`${helmet}1`]: 2, [`${helmet}2`]: 1 });
  const summary = page.getByRole("region", { name: "Tóm tắt" });
  await expect(summary).toContainText(/22\.500\.000\s*₫/);
  await lines(page).filter({ hasText: "Bronze" }).getByRole("button", { name: `Để dành: ${name}` }).press("Enter");
  await expect(saved(page).getByRole("listitem")).toContainText("Cỡ M, Bronze");
  await expect(saved(page)).toContainText("Danh sách chỉ có trên trình duyệt này, không giữ hàng và không giữ giá.");
  await expect(saved(page).getByRole("listitem")).toContainText("Số lượng: 2");
  await expect(summary).toContainText(/7\.500\.000\s*₫/);
  await expect(page.getByRole("button", { name: "Giỏ hàng (1)", exact: true })).toBeVisible();
  expect(await inCart(page)).toEqual({ [`${helmet}2`]: 1 });
  // Nothing is reserved.
  const product = await (await page.request.get("/api/products/fizik-kudo-mips?locale=vi")).json();
  expect(product.variants.find(({ sku }: { sku: string }) => sku === `${helmet}1`).available).toBe(4);

  await page.reload();
  await saved(page).getByRole("button", { name: `Chuyển vào giỏ: ${name}` }).press("Enter");
  await expect(saved(page)).toHaveCount(0);
  await expect(lines(page)).toHaveCount(2);
  expect(await inCart(page)).toEqual({ [`${helmet}1`]: 2, [`${helmet}2`]: 1 });
});

test("a saved line stays when the cart is empty and can be removed for good", async ({ page }) => {
  await fill(page, { [`${helmet}1`]: 1 });
  await page.getByRole("button", { name: `Để dành: ${name}` }).click();
  await expect(page.getByText("Giỏ hàng đang trống.")).toBeVisible();
  const axe = await new AxeBuilder({ page }).include(".cart-body").withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
  expect(axe.violations).toEqual([]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
  await saved(page).getByRole("button", { name: `Xóa khỏi danh sách để dành: ${name}` }).click();
  await expect(saved(page)).toHaveCount(0);
  await page.reload();
  await expect(page.getByText("Giỏ hàng đang trống.")).toBeVisible();
  await expect(saved(page)).toHaveCount(0);
});

test("tells a changed price of a saved line in English and dollars", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  let there = true;
  await page.route("**/api/cart", (route) => route.fulfill({ json: cart() }));
  const cart = () => ({ checkout_id: "fixture", revision: 2, usd_rate: { source: "Fixture", effective_on: "2026-12-20", vnd_per_usd: "25000" }, card_limit_vnd: 99_999_999, services: [], lines: there ? [{
    sku: `${helmet}1`, product_slug: "fizik-kudo-mips", name_vi: name, name_en: name, bike_unit_id: null, quantity: 1, unit_vnd: 7500000, unit_usd_minor: 30000, weight_grams: 288,
    includes_bike: false, options: { size: "M", finish: "Bronze" }, stock: [{ store_id: 1, available: 4 }],
  }] : [] });
  await page.route("**/api/cart/lines/**", (route) => { there = false; return route.fulfill({ json: cart() }); });
  await sellNow(page, "fizik-kudo-mips", `${helmet}1`, { price_vnd: 6000000, price_usd_minor: 24000 });
  await page.goto("/cart");
  await expect(page.getByRole("button", { name: `Change size, colour: ${name}` })).toBeVisible();
  await page.getByRole("button", { name: `Save for later: ${name}` }).click();
  const row = page.getByRole("region", { name: "Saved for later" }).getByRole("listitem");
  await expect(row).toContainText("$240.00");
  await expect(row).toContainText("The price has changed. It was $300.00 when you saved it.");
  await expect(row.getByRole("button", { name: `Move to cart: ${name}` })).toBeEnabled();
});

test("tells a changed price, a small stock, a sold out and a withdrawn version of a saved line", async ({ page }) => {
  await fill(page, { [`${helmet}1`]: 3 });
  await page.getByRole("button", { name: `Để dành: ${name}` }).click();
  const row = saved(page).getByRole("listitem");
  const back = row.getByRole("button", { name: `Chuyển vào giỏ: ${name}` });
  await expect(back).toBeEnabled();
  await expect(row).not.toContainText("Giá đã đổi");

  await sellNow(page, "fizik-kudo-mips", `${helmet}1`, { price_vnd: 8000000, available: 2 });
  await page.reload();
  await expect(row).toContainText(/8\.000\.000\s*₫/);
  await expect(row).toContainText(/Giá đã đổi\. Lúc để dành là 7\.500\.000\s*₫\./);
  await expect(row).toContainText("Lúc này chỉ chuyển được 2 vào giỏ, phần còn lại vẫn để dành.");
  await back.click();
  await expect(row).toContainText("Số lượng: 1");
  expect(await inCart(page)).toEqual({ [`${helmet}1`]: 2 });
  await expect(row).toContainText("Giỏ đã có hết số lượng mua được của phiên bản này.");
  await expect(back).toBeDisabled();

  await page.unroute("**/api/products/fizik-kudo-mips?*");
  await sellNow(page, "fizik-kudo-mips", `${helmet}1`, { available: 0, purchasable: false });
  await page.reload();
  await expect(row).toContainText("Hết hàng");
  await expect(back).toBeDisabled();

  await page.unroute("**/api/products/fizik-kudo-mips?*");
  await sellNow(page, "fizik-kudo-mips", `${helmet}1`, null);
  await page.reload();
  await expect(row).toContainText("Cửa hàng không còn bán phiên bản này.");
  await expect(back).toHaveCount(0);

  await page.unroute("**/api/products/fizik-kudo-mips?*");
  await page.route("**/api/products/fizik-kudo-mips?*", (route) => route.fulfill({ status: 500, json: {} }));
  await page.reload();
  await expect(row).toContainText("Chưa xem được giá và tồn kho hiện tại. Hãy tải lại trang.");
  await expect(row).not.toContainText("₫");
  await expect(back).toHaveCount(0);
});

test("a line stays in the cart when the browser cannot keep it", async ({ page }) => {
  await page.addInitScript(() => {
    const set = Storage.prototype.setItem;
    Storage.prototype.setItem = function (key: string, value: string) {
      if (key === "tori-saved-for-later") throw new DOMException("Full", "QuotaExceededError");
      set.call(this, key, value);
    };
  });
  await fill(page, { [`${helmet}1`]: 1 });
  await page.getByRole("button", { name: `Để dành: ${name}` }).click();
  await expect(page.getByRole("alert")).toHaveText("Trình duyệt không lưu được, món hàng vẫn ở trong giỏ.");
  expect(await inCart(page)).toEqual({ [`${helmet}1`]: 1 });
});

test("a line that the shop refused to take out is not saved a second time", async ({ page }) => {
  await fill(page, { [`${helmet}1`]: 1 });
  await expect(lines(page)).toHaveCount(1);
  await page.route("**/api/cart/lines/**", (route) => route.fulfill({ status: 409, json: { detail: { code: "cart_changed" } } }));
  await page.getByRole("button", { name: `Để dành: ${name}` }).click();
  await expect(page.getByRole("alert")).toHaveText("Giỏ hàng đã thay đổi. Hãy xem lại rồi thử lại.");
  await expect(saved(page)).toHaveCount(0);
  await expect(lines(page)).toHaveCount(1);
});

test("the saved list ends with the sign-out", async ({ page }) => {
  await fill(page, { [`${helmet}1`]: 1 });
  await page.getByRole("button", { name: `Để dành: ${name}` }).click();
  await expect(saved(page)).toBeVisible();
  await page.route("**/api/logout", (route) => route.fulfill({ status: 204 }));
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "test@example.test", role: "customer" } }));
  await page.route("**/api/me/orders", (route) => route.fulfill({ json: [] }));
  await page.goto("/account");
  await page.getByRole("button", { name: "Đăng xuất" }).click();
  await expect(page).toHaveURL(/\/account\/login$/);
  expect(await page.evaluate(() => localStorage.getItem("tori-saved-for-later"))).toBeNull();
});

test("a version that sells out between choosing and changing is shown as sold out", async ({ page }) => {
  await fill(page, { [`${helmet}1`]: 2 });
  await page.getByRole("button", { name: /^Đổi cỡ, màu/ }).click();
  const choice = page.getByRole("combobox", { name: /^Cỡ và màu/ });
  await choice.selectOption(`${helmet}2`);
  await sellNow(page, "fizik-kudo-mips", `${helmet}2`, { available: 0, purchasable: false });
  await page.route("**/api/cart/lines/**", (route) => route.fulfill({ status: 409, json: { detail: { code: "stock_unavailable" } } }));
  await page.getByRole("button", { name: "Đổi", exact: true }).click();
  await expect(page.getByRole("alert")).toHaveText("Tồn kho đã thay đổi. Hãy xem lại số lượng.");
  await expect(choice.getByRole("option", { name: /Cỡ M, White/ })).toHaveText(/hết hàng/);
  await expect(page.getByRole("button", { name: "Đổi", exact: true })).toBeDisabled();
  await expect(choice).toHaveValue(`${helmet}2`);
  // A smaller quantity would not help.
  await expect(lines(page).getByRole("status")).toHaveText("Hết hàng");
});

test("a saved line that sells out while the page is open is shown as sold out", async ({ page }) => {
  await fill(page, { [`${helmet}1`]: 1 });
  await page.getByRole("button", { name: /^Để dành/ }).click();
  const back = saved(page).getByRole("button", { name: /^Chuyển vào giỏ/ });
  await expect(back).toBeEnabled();
  await sellNow(page, "fizik-kudo-mips", `${helmet}1`, { available: 0, purchasable: false });
  await page.route("**/api/cart/lines/**", (route) => route.fulfill({ status: 409, json: { detail: { code: "stock_unavailable" } } }));
  await back.click();
  await expect(saved(page)).toContainText("Hết hàng");
  await expect(back).toBeDisabled();
});

test("says that a version bought for one bike cannot take another line", async ({ page }) => {
  await fill(page, { [`${helmet}1`]: 1, [`${helmet}2`]: 1, [`${helmet}3`]: 1 });
  await page.route("**/api/cart", async (route) => {
    const response = await route.fetch();
    const cart = await response.json();
    for (const line of cart.lines) if (line.sku === `${helmet}2`) line.bike_unit_id = "00000000-0000-4000-8000-000000000001";
    await route.fulfill({ response, json: cart });
  });
  const bronze = lines(page).filter({ hasText: "Bronze" });
  await bronze.getByRole("button", { name: /^Để dành/ }).click();
  await expect(saved(page)).toBeVisible();
  // The answer to an edit says it too; here the page reads the cart anew.
  await page.evaluate(() => localStorage.setItem("tori-saved-for-later", localStorage.getItem("tori-saved-for-later")!.replaceAll("MIPS-1", "MIPS-2")));
  await page.reload();
  await expect(saved(page)).toContainText("Phiên bản này trong giỏ dành cho một xe của bạn nên không đổi số lượng được.");
  await expect(saved(page).getByRole("button", { name: /^Chuyển vào giỏ/ })).toBeDisabled();
  const black = lines(page).filter({ hasText: "Black" });
  await black.getByRole("button", { name: /^Đổi cỡ, màu/ }).click();
  await black.getByRole("combobox").selectOption(`${helmet}2`);
  await expect(black.getByRole("status")).toHaveText("Phiên bản này trong giỏ dành cho một xe của bạn nên không đổi số lượng được.");
  await expect(black.getByRole("button", { name: "Đổi", exact: true })).toBeDisabled();
});

for (const [state, answer] of [["withdrawn", { json: { variants: [] } }], ["unknown", { status: 404, json: {} }]] as const) {
  test(`does not call a ${state} product one with a single version`, async ({ page }) => {
    await fill(page, { [`${helmet}1`]: 1 });
    await page.route("**/api/products/fizik-kudo-mips?*", (route) => route.fulfill(answer));
    await page.getByRole("button", { name: /^Đổi cỡ, màu/ }).click();
    await expect(lines(page)).toContainText("Cửa hàng không còn bán phiên bản này.");
    await expect(lines(page)).not.toContainText("chỉ có một phiên bản");
  });
}

test("a line stays saved when a gateway error hides whether the cart let it go", async ({ page }) => {
  await fill(page, { [`${helmet}1`]: 1 });
  await page.route("**/api/cart/lines/**", async (route) => { await route.fetch(); await route.fulfill({ status: 502, body: "" }); });
  await page.getByRole("button", { name: /^Để dành/ }).click();
  await expect(page.getByRole("alert")).toHaveText(/^Không thể xác nhận giỏ hàng/);
  await page.getByRole("button", { name: "Tải lại giỏ hàng" }).click();
  expect(await inCart(page)).toEqual({});
  await expect(saved(page).getByRole("listitem")).toContainText("Cỡ M, Bronze");
});

test("the buttons of two versions of one product have different names", async ({ page }) => {
  await fill(page, { [`${helmet}1`]: 1, [`${helmet}2`]: 1, [`${helmet}3`]: 1 });
  await page.getByRole("button", { name: `Đổi cỡ, màu: ${name}, Cỡ M, White`, exact: true }).click();
  await expect(page.getByRole("combobox", { name: `Cỡ và màu: ${name}, Cỡ M, White`, exact: true })).toBeVisible();
  for (const version of ["Cỡ M, Bronze", "Cỡ M, Black"]) await page.getByRole("button", { name: `Để dành: ${name}, ${version}`, exact: true }).click();
  await saved(page).getByRole("button", { name: `Xóa khỏi danh sách để dành: ${name}, Cỡ M, Bronze`, exact: true }).click();
  await saved(page).getByRole("button", { name: `Chuyển vào giỏ: ${name}, Cỡ M, Black`, exact: true }).click();
  await expect(saved(page)).toHaveCount(0);
  expect(await inCart(page)).toEqual({ [`${helmet}2`]: 1, [`${helmet}3`]: 1 });
});
