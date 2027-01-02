import { expect, test } from "@playwright/test";

for (const colorScheme of ["light", "dark"] as const) {
  test(`the comparison weight and source are accessible in ${colorScheme}`, async ({ page }) => {
    const locale = colorScheme === "dark" ? "vi" : "en";
    await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    await page.goto("/bikes/giant-escape-disc-2");

    const label = locale === "vi" ? "Cân nặng ước tính" : "Estimated weight";
    await page.locator(".product-disclosure > summary").first().click();
    const row = page.locator(".product-facts dl > div").filter({
      has: page.getByText(label, { exact: true }),
    });
    await expect(row).toBeVisible();
    await expect(row).toContainText(locale === "vi" ? "12.991 g" : "12,991 g");
    const source = row.getByRole("link", { name: "Trek FX 2 Gen 4" });
    await expect(source).toHaveAttribute("href", /^https:\/\/www\.trekbikes\.com\//);
    await source.focus();
    await page.keyboard.press("Shift+Tab");
    await expect(source).not.toBeFocused();
    await page.keyboard.press("Tab");
    await expect(source).toBeFocused();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  });
}
