import { expect, test } from "@playwright/test";
import { painted } from "./painted";

for (const locale of ["vi", "en"]) for (const theme of ["light", "dark"] as const) {
  test(`Marlin recall before purchase in ${locale} ${theme}`, async ({ page }, info) => {
    const vi = locale === "vi";
    await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
    await page.addInitScript((language) => localStorage.setItem("tori-locale", language), locale);
    await page.goto("/bikes/trek-marlin-6-gen-3");
    const notice = page.getByRole("region", { name: vi ? "Thông báo thu hồi · 10/12/2026" : "Recall notice · 10 December 2026" });
    await expect(notice).toBeVisible();
    await expect(notice).toContainText(vi ? "phuộc trước" : "fork can separate");
    await expect(notice).toContainText(vi ? "Chưa rõ xe bán tại Việt Nam" : "unclear whether bikes sold in Vietnam");
    const check = notice.getByRole("link", { name: vi ? "Kiểm tra số sê-ri (WTU) tại Trek" : "Check the serial number (WTU) at Trek" });
    const source = notice.getByRole("link", { name: vi ? "Thông báo CPSC 27-126" : "CPSC notice 27-126" });
    await expect(check).toHaveAttribute("href", "https://www.trekbikes.com/us/en_US/marlin-recall-inquiry/");
    await expect(source).toHaveAttribute("href", "https://www.cpsc.gov/Recalls/2027/Trek-Bicycle-Recalls-Marlin-Bicycles-Due-to-Risk-of-Serious-Injury-from-Fall-Hazard");
    const buy = page.getByRole("button", { name: vi ? "Thêm vào giỏ" : "Add to cart", exact: true });
    await expect(buy).toBeEnabled();
    await painted(page);
    await notice.evaluate((node) => node.scrollIntoView({ block: "center" }));
    await expect(buy).toBeInViewport();
    await page.screenshot({ path: info.outputPath("recall.png") });
    await buy.focus();
    await page.keyboard.press("Shift+Tab");
    await expect(source).toBeFocused();
    await page.keyboard.press("Shift+Tab");
    await expect(check).toBeFocused();
    await buy.press("Enter");
    await expect(page.locator(".cart-trigger")).toHaveAccessibleName(vi ? "Giỏ hàng (1)" : "Cart (1)");
    await page.goto("/bikes/giant-escape-disc-2");
    await expect(page.getByRole("heading", { level: 1 })).toContainText("Escape");
    await expect(page.locator(".recall")).toHaveCount(0);
  });
}
