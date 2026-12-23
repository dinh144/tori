import { AxeBuilder } from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const pages = [
  "/", "/bikes", "/bikes/giant-defy-advanced-2", "/riding-gear", "/gear/fizik-kudo-mips", "/compare", "/fit", "/bench",
  "/cart", "/checkout", "/account/login", "/stores", "/workshop", "/journal", "/assistant", "/support",
];

for (const path of pages) {
  test(`axe finds no WCAG A or AA fault on ${path}`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: "light", reducedMotion: "reduce" });
    if (path === "/cart" || path === "/checkout") {
      await page.goto("/gear/wahoo-rpm-cadence-sensor");
      await page.getByRole("button", { name: "Thêm vào giỏ (không lắp đặt)" }).click();
      await expect(page.getByText("Đã thêm vào giỏ hàng.")).toBeVisible();
    }
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 }).first()).toBeVisible();
    await page.waitForLoadState("networkidle");
    for (const theme of ["light", "dark"] as const) {
      await page.emulateMedia({ colorScheme: theme });
      await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
      const axe = new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]);
      // A journal card is named by its title alone on purpose, see journal.spec.ts; the rule wants the description too.
      if (path === "/journal") axe.disableRules("label-content-name-mismatch");
      const { violations } = await axe.analyze();
      expect.soft(violations.flatMap(({ id, nodes }) => nodes.map(({ target, failureSummary }) => `${theme} ${id} ${target}: ${failureSummary}`))).toEqual([]);
    }
  });
}
