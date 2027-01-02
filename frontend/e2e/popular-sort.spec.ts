import { AxeBuilder } from "@axe-core/playwright";
import { expect, test, type Page, type Request } from "@playwright/test";

// The tests' own browser says it is headless, so its visits do not count.
const browser = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36";

async function views(page: Page, origin: string, slug: string) {
  // From many addresses: other tests of this worker buy things, and each paid order counts as well.
  for (let host = 1; host <= 30; host++) {
    const seen = await page.request.post(`/api/products/${slug}/view`, { headers: { origin, "User-Agent": browser, "X-Forwarded-For": `192.0.2.${host}` } });
    expect(seen.status()).toBe(204);
  }
}

const names = {
  vi: { sort: "Sắp xếp", popular: "Phổ biến nhất", filters: "Bộ lọc", drop: "Bỏ lọc: Phổ biến nhất" },
  en: { sort: "Sort by", popular: "Most popular", filters: "Filters", drop: "Remove filter: Most popular" },
};

for (const [locale, path, slug] of [
  // The same bike as in the size test below: a second one with as many views would tie.
  ["vi", "/bikes", "brompton-p-line-4-speed"],
  // A helmet: the list joins several kinds, and accessories come first in it.
  ["en", "/riding-gear", "fizik-kudo-mips"],
] as const) {
  test(`puts what people look at first on ${path} in ${locale}, by keyboard and in dark mode`, async ({ page, baseURL, isMobile }) => {
    await views(page, baseURL!, slug);
    await page.emulateMedia({ colorScheme: "dark", reducedMotion: "reduce" });
    await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
    await page.goto(path);
    const copy = names[locale];
    const first = page.locator(".shop-list .shop-tile").first();
    await expect(first).toBeVisible();
    await expect(first).not.toHaveAttribute("href", new RegExp(`/${slug}$`));

    // The gear lists keep the sort order beside the filter button.
    const inSheet = isMobile && path === "/bikes";
    if (inSheet) await page.getByRole("button", { name: new RegExp(`^${copy.filters}`) }).click();
    const place = inSheet ? page.getByRole("dialog", { name: copy.filters }) : page;
    const sort = place.getByRole("combobox", { name: copy.sort });
    await sort.focus();
    await page.keyboard.press("ArrowDown");
    await expect(sort).toHaveValue("popular");
    await expect(sort.locator("option:checked")).toHaveText(copy.popular);
    await expect(page).toHaveURL(/sort=popular/);
    expect((await sort.boundingBox())!.height).toBeGreaterThanOrEqual(44);
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);
    const { violations } = await new AxeBuilder({ page }).include(".catalogue-sort").withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
    expect(violations.map(({ id }) => id)).toEqual([]);
    if (inSheet) await page.keyboard.press("Escape");

    await expect(first).toHaveAttribute("href", new RegExp(`/${slug}$`));
    await page.reload();
    await expect(first).toHaveAttribute("href", new RegExp(`/${slug}$`));
    await page.getByRole("button", { name: copy.drop }).click();
    await expect(page).not.toHaveURL(/sort=/);
    await expect(first).not.toHaveAttribute("href", new RegExp(`/${slug}$`));
  });
}

test("keeps the popular order when one size has two spellings", async ({ page, baseURL }) => {
  await views(page, baseURL!, "brompton-p-line-4-speed");
  const bikes = await (await page.request.get("/api/bikes?category=folding&limit=100")).json() as { slug: string; sizes: string[] }[];
  const size = bikes.find(({ slug }) => slug === "brompton-c-line-4-speed")!.sizes.find((name) => /cao|high/i.test(name))!;
  await page.goto(`/bikes?${new URLSearchParams({ category: "folding", size, sort: "popular" })}`);
  const tiles = page.locator(".shop-list .shop-tile");
  await expect(tiles.first()).toHaveAttribute("href", "/bikes/brompton-p-line-4-speed");
  expect(await tiles.count()).toBeGreaterThan(1);
});

test("the popular order keeps the search words, brand and colour", async ({ page, baseURL }) => {
  const filter = { q: "brompton", brand: "Brompton", colour: "black" };
  const shown = await (await page.request.get(`/api/bikes?${new URLSearchParams({ ...filter, limit: "100" })}`)).json() as { slug: string }[];
  expect(shown.length).toBeGreaterThan(2);
  const seen = shown.at(-1)!.slug;
  await views(page, baseURL!, seen);
  const ranked = page.waitForRequest((request) => new URL(request.url()).pathname === "/api/products" && request.url().includes("sort=popular"));
  await page.goto(`/bikes?${new URLSearchParams({ ...filter, sort: "popular" })}`);
  expect(Object.fromEntries(new URL((await ranked).url()).searchParams)).toMatchObject(filter);
  const tiles = page.locator(".shop-list .shop-tile");
  await expect(tiles).toHaveCount(shown.length);
  await expect(tiles.first()).toHaveAttribute("href", `/bikes/${seen}`);
});

for (const [locale, address, count] of [
  ["vi", /Địa chỉ mạng.*lượt xem/, /số lần mỗi trang sản phẩm được mở/],
  ["en", /network address.*page views/, /how often each product page is opened/],
] as const) {
  test(`the privacy page names the view count in ${locale}`, async ({ page }) => {
    await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
    await page.goto("/privacy");
    await expect(page.getByRole("listitem").filter({ hasText: address })).toHaveCount(1);
    await expect(page.getByRole("listitem").filter({ hasText: count })).toHaveCount(1);
  });
}

test.describe("a visitor's browser", () => {
  test.use({ userAgent: browser });

  test("a product page is counted once, without a cookie, and shows no count", async ({ page }) => {
    const sent: Request[] = [];
    page.on("request", (request) => { if (request.url().endsWith("/view")) sent.push(request); });
    await page.context().addCookies([{ name: "probe", value: "1", url: test.info().project.use.baseURL! }]);
    const counted = page.waitForResponse((response) => response.url().endsWith("/api/products/giant-defy-advanced-2/view"));
    await page.goto("/bikes/giant-defy-advanced-2");
    expect((await counted).status()).toBe(204);
    await page.getByRole("group", { name: "Cỡ", exact: true }).getByRole("radio").last().check({ force: true });
    await expect(page).toHaveURL(/sku=/);
    expect(sent.length).toBe(1);
    expect(await sent[0].headerValue("cookie")).toBeNull();
    await expect(page.getByText(/lượt xem|đã bán/i)).toHaveCount(0);

    await page.goto("/gear/fizik-kudo-mips");
    await expect.poll(() => sent.length).toBe(2);
  });
});
