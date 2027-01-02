import { expect, test, type Page } from "@playwright/test";

const bar = (page: Page) => page.getByRole("search", { name: "Tìm sản phẩm" });
const field = (page: Page) => bar(page).getByRole("textbox", { name: "Tên, hãng hoặc mã hàng (SKU)" });
const opener = (page: Page) => page.getByRole("button", { name: "Tìm sản phẩm" });
const edit = (page: Page) => page.getByRole("search", { name: "Sửa từ khóa" }).getByRole("textbox");
const count = (page: Page) => page.locator(".list-state, .bike-count").getByRole("status");
const names = (page: Page) => page.getByRole("list", { name: "Tìm sản phẩm" }).getByRole("heading", { level: 2 });

async function search(page: Page, words: string) {
  await opener(page).click();
  await field(page).fill(words);
  await field(page).press("Enter");
}

test("opens over the header by keyboard, moves nothing and leaves the slash key alone", async ({ page }) => {
  await page.goto("/stores");
  const title = page.getByRole("heading", { level: 1 });
  await expect(title).toBeVisible();
  await page.waitForLoadState("networkidle");
  await page.keyboard.press("/");
  await expect(bar(page)).toBeHidden();
  const before = await title.boundingBox();
  await opener(page).press("Enter");
  await expect(field(page)).toBeFocused();
  expect(await title.boundingBox()).toEqual(before);
  await field(page).press("Enter");
  await expect(page).toHaveURL("/stores");
  await expect(field(page)).toBeFocused();
  await expect(bar(page).getByRole("alert")).toHaveText("Nhập tên, hãng hoặc mã hàng.");
  const wipe = bar(page).getByRole("button", { name: "Xóa", exact: true });
  await expect(wipe).toBeHidden();
  await field(page).fill("yên");
  await expect(bar(page).getByRole("alert")).toHaveCount(0);
  await wipe.press("Enter");
  await expect(field(page)).toHaveValue("");
  await expect(field(page)).toBeFocused();
  await field(page).fill("mũ");
  await page.keyboard.press("Escape");
  await expect(bar(page)).toBeHidden();
  await expect(opener(page)).toBeFocused();
  await expect(page).toHaveURL("/stores");
});

test("finds bikes and gear from any page and keeps the search in the address", async ({ page }) => {
  await page.goto("/stores");
  await search(page, "GIÁNT talon");
  await expect(page).toHaveURL(/\/search\?q=/);
  await expect(bar(page)).toBeHidden();
  await expect(count(page)).toHaveText(/^\d+ kết quả$/);
  await expect(names(page).first()).toHaveText(/^Giant Talon/);
  await expect(page).toHaveTitle("Tìm sản phẩm | Tori");

  // The kind of product, without accents.
  await search(page, "khoa xe");
  await expect(names(page).filter({ hasText: "SureLock" }).first()).toBeVisible();
  const locks = await count(page).textContent();
  await page.getByRole("link", { name: /SureLock/ }).first().click();
  await expect(page).toHaveURL(/\/gear\//);
  await page.goBack();
  await expect(count(page)).toHaveText(locks!);
  await page.reload();
  await expect(count(page)).toHaveText(locks!);
  await page.goBack();
  await expect(names(page).first()).toHaveText(/^Giant Talon/);
  await opener(page).click();
  await expect(field(page)).toHaveValue("GIÁNT talon");
});

test("a search works together with the filters and the sort order", async ({ page }) => {
  const prices = async () => (await page.locator(".shop-tile strong").allTextContents()).map((text) => Number(text.replace(/\D/g, "")));
  // "mu" is in the name of some and only in the kind of others. The price order holds for all.
  await page.goto("/search?q=mu&sort=price_asc");
  await expect(count(page)).toHaveText(/^\d+ kết quả$/);
  const cheapest = await prices();
  expect(new Set(cheapest).size).toBeGreaterThan(3);
  expect(cheapest).toEqual(cheapest.toSorted((a, b) => a - b));
  await page.goto("/search?q=giant");
  await expect(count(page)).toHaveText(/^\d+ kết quả$/);
  const all = await names(page).count();
  await expect(edit(page)).toHaveValue("giant");
  await page.getByRole("button", { name: "Xe đạp", exact: true }).press("Enter");
  await page.getByRole("combobox", { name: "Sắp xếp" }).selectOption("price_asc");
  await expect(page).toHaveURL(/q=giant&kind=bike&sort=price_asc/);
  await expect(page.getByRole("list", { name: "Tìm sản phẩm" })).not.toHaveAttribute("aria-busy");
  await expect(names(page)).not.toHaveCount(all);
  await expect.poll(prices).toEqual((await prices()).toSorted((a, b) => a - b));
  await expect(page.getByRole("button", { name: /Bỏ lọc: Từ khóa/ })).toHaveCount(0);
  await edit(page).fill("");
  await edit(page).press("Enter");
  await expect(page).toHaveURL(/search\?kind=bike&sort=price_asc/);
  await expect(names(page).filter({ hasText: "Canyon" }).first()).toBeVisible();
});

test("a new search keeps the chosen sort and filters, and each can be removed", async ({ page }) => {
  await page.goto("/search?q=giant&kind=bike&sort=price_asc&max_price_vnd=90000000");
  await expect(count(page)).toHaveText(/^\d+ kết quả$/);
  await search(page, "trek");
  await expect(page).toHaveURL(/\/search\?q=trek&kind=bike&sort=price_asc&max_price_vnd=90000000$/);
  await expect(names(page).first()).toHaveText(/^Trek/);
  await page.getByRole("button", { name: "Bỏ lọc: Xe đạp" }).click();
  await expect(page).toHaveURL(/\/search\?q=trek&sort=price_asc&max_price_vnd=90000000$/);
  await page.getByRole("button", { name: "Xóa bộ lọc" }).click();
  await expect(page).toHaveURL("/search?q=trek");

  // From a list too, but not its bike type, size and length: they mean nothing among all products.
  await page.goto("/bikes?category=city&size=M&brand=Giant&sort=price_desc&shown=200");
  await expect(count(page)).not.toBeEmpty();
  await search(page, "giant");
  await expect(page).toHaveURL(/\/search\?brand=Giant&sort=price_desc&q=giant$/);
  // Other pages have no such filters.
  await page.goto("/stores?store=hanoi&sort=price_desc");
  await search(page, "giant");
  await expect(page).toHaveURL(/\/search\?q=giant$/);
});

test("a SKU finds the product with its usual price and stock", async ({ page }) => {
  const card = page.getByRole("link", { name: /Giant Escape Disc 2/ });
  await page.goto("/bikes?q=escape");
  await expect(card).toHaveCount(1);
  const usual = await card.textContent();
  await page.goto("/search");
  await search(page, "tori-giant-escape-disc-2-3");
  await expect(card.locator("strong")).toBeVisible();
  expect(usual).toContain(await card.locator("strong").textContent());
  // "24 xe" in the list of bikes, "24 sản phẩm" here.
  expect(usual).toContain((await card.locator("small[data-in]").textContent())!.replace(" sản phẩm", " xe"));
});

for (const [locale, hint, none] of [["vi", "Thử tên hãng hoặc mã hàng.", "Không có kết quả."], ["en", "Try a brand or SKU.", "No results."]]) {
  test(`says what to try when nothing is found, in ${locale}`, async ({ page, viewport }) => {
    await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
    for (const words of ["%", "_", "không-có-gì", "w".repeat(80)]) {
      await page.goto(`/search?q=${encodeURIComponent(words)}`);
      await expect(page.getByText(none)).toBeVisible();
      await expect(page.getByText(hint)).toBeVisible();
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(viewport!.width);
    }
    // The list of bikes says it once too, with a price order.
    await page.goto("/bikes?q=zzzz&sort=price_desc");
    await expect(page.locator(".catalogue-empty").getByRole("status")).toHaveText(locale === "vi" ? "Không có xe phù hợp." : "No matching bikes.");
    await expect(count(page)).toBeEmpty();
    await expect(page.getByText(none)).toHaveCount(0);
    await page.goto("/search?q=zzzz&sort=price_desc");
    await expect(count(page)).toBeEmpty();
    const form = page.locator(".search-query");
    await expect(form.getByRole("textbox")).toHaveValue("zzzz");
    await form.getByRole("textbox").fill("giant");
    await form.getByRole("button", { name: locale === "vi" ? "Tìm lại" : "Search again" }).press("Enter");
    await expect(page).toHaveURL("/search?q=giant&sort=price_desc");
    await expect(page.locator(".shop-tile").first()).toBeVisible();
  });
}

test("retries a failed search without dropping the query or kind", async ({ page }) => {
  let fail = true;
  await page.route("**/api/products?*", async (route) => {
    if (fail && new URL(route.request().url()).searchParams.get("kind") === "bike") await route.fulfill({ status: 503 });
    else await route.continue();
  });
  await page.goto("/search?q=giant&kind=bike");
  await expect(page.getByRole("alert")).toHaveText("Không tải được kết quả.");
  await expect(edit(page)).toHaveValue("giant");
  fail = false;
  await page.getByRole("button", { name: "Thử lại" }).press("Enter");
  await expect(page).toHaveURL("/search?q=giant&kind=bike");
  await expect(count(page)).toHaveText(/^\d+ kết quả$/);
});

test("clears restrictive filters without reporting a search miss", async ({ page }) => {
  const misses: string[] = [];
  page.on("request", (request) => { if (request.url().endsWith("/api/search-misses")) misses.push(request.url()); });
  await page.goto("/search?q=giant&max_price_vnd=1");
  await expect(page.getByRole("status").filter({ hasText: "Không có kết quả với bộ lọc này." })).toBeVisible();
  await page.getByRole("button", { name: "Xóa bộ lọc" }).press("Enter");
  await expect(page).toHaveURL("/search?q=giant");
  await expect(count(page)).toHaveText(/^\d+ kết quả$/);
  expect(misses).toEqual([]);
});

test("shows known VND in English and refuses to present an unverified price", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  await page.route("**/api/products?*", (route) => route.fulfill({ json: [
    { kind: "tool", slug: "known", name: "Known price", from_price_vnd: 399000, from_price_usd_minor: null, price_converted: true, sizes: [], available: 1 },
    { kind: "tool", slug: "unknown", name: "Unknown price", from_price_vnd: null, from_price_usd_minor: 100, sizes: [], available: 1 },
  ] }));
  await page.goto("/search?q=price");
  await expect(page.getByText("USD unavailable. Prices shown in VND.")).toHaveCount(1);
  await expect(page.getByRole("link", { name: /Known price/ }).locator("strong")).toHaveText("≈ 399,000 VND");
  await expect(page.getByRole("link", { name: /Unknown price/ }).locator("strong")).toHaveText("Price unverified");
  await expect(page.getByRole("link", { name: /Unknown price/ }).locator("small[data-in]")).toHaveCount(0);
});
