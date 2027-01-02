import { AxeBuilder } from "@axe-core/playwright";
import { expect, test, type Request } from "@playwright/test";

// The tests' own browser says it is headless, so its searches do not count.
const browser = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36";

test.describe("a visitor's browser", () => {
  test.use({ userAgent: browser });

  test("an empty search sends its words once, a search with results sends nothing", async ({ page }) => {
    const sent: Request[] = [];
    page.on("request", (request) => { if (request.url().endsWith("/api/search-misses")) sent.push(request); });
    await page.addInitScript(() => localStorage.setItem("tori-locale", "vi"));
    await page.goto("/search?q=brompton");
    await expect(page.locator(".shop-list .shop-tile").first()).toBeVisible();

    await page.getByRole("button", { name: "Tìm sản phẩm" }).click();
    const counted = page.waitForResponse((response) => response.url().endsWith("/api/search-misses"));
    await page.getByRole("search", { name: "Tìm sản phẩm" }).getByRole("textbox", { name: "Tên, hãng hoặc mã hàng (SKU)" }).fill("yên trẻ em zzqq");
    await page.keyboard.press("Enter");
    expect((await counted).status()).toBe(204);
    expect(sent.map((request) => request.postDataJSON())).toEqual([{ q: "yên trẻ em zzqq" }]);
    expect(await sent[0].headerValue("cookie")).toBeNull();
  });
});

for (const [locale, colorScheme] of [["vi", "dark"], ["en", "light"]] as const) {
  const vi = locale === "vi";

  test(`administrators read what customers did not find in ${locale}, ${colorScheme}`, async ({ page }, info) => {
    await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
    await page.route("**/api/admin/demand-forecast", (route) => route.fulfill({ json: { first_day: "2026-12-25", last_day: "2027-01-21", weeks: 0, demo: false, groups: [], check: { periods: 0, sold: 0, forecast_error: 0, last_month_error: 0, inside: 0 } } }));
    await page.route("**/api/admin/search-misses?*", (route) => route.fulfill({
      json: new URL(route.request().url()).searchParams.get("days") === "30" ? []
        : [{ words: "mũ trẻ em", times: 14, last: "2026-12-20" }, { words: "x".repeat(80), times: 2, last: "2026-11-02" }],
    }));
    await page.goto("/admin/forecast");
    const section = page.getByRole("region", { name: vi ? "Khách tìm mà không có" : "Searched for, not found" });
    await expect(section).toContainText(vi ? "Chưa có gì trong thời gian này." : "Nothing in this period.");
    await section.getByRole("tab", { name: vi ? "30 ngày" : "30 days" }).focus();
    await page.keyboard.press("ArrowRight");
    await page.keyboard.press("Enter");
    await expect(section.getByRole("row").filter({ has: page.getByRole("rowheader", { name: "mũ trẻ em" }) })).toContainText(vi ? /14.*20 thg 12, 2026/ : /14.*Dec 20, 2026/);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    expect((await new AxeBuilder({ page }).include(".admin-main").withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze()).violations).toEqual([]);
    // A long word wraps: the count and the day stay on the screen.
    const table = (await section.getByRole("table").boundingBox())!;
    expect(table.x + table.width).toBeLessThanOrEqual(page.viewportSize()!.width);
    await section.screenshot({ path: info.outputPath(`misses-${locale}.png`) });
  });
}
