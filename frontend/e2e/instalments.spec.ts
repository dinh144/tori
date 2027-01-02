import { expect, test } from "@playwright/test";

const copy = {
  vi: {
    title: "Trả góp tại cửa hàng",
    note: "Bạn thu xếp trả góp trực tiếp tại cửa hàng. Trang web này là đồ án môn học của sinh viên và không hỗ trợ trả góp trực tuyến.",
    cart: "Thêm vào giỏ",
  },
  en: {
    title: "Pay in instalments at the store",
    note: "Instalments are arranged in person at the store. This website is a student project and does not offer online instalments.",
    cart: "Add to cart",
  },
} as const;

for (const locale of ["vi", "en"] as const) {
  for (const colorScheme of ["light", "dark"] as const) {
    test(`explains store-only instalments in ${locale} with the ${colorScheme} theme`, async ({ page, baseURL }) => {
      await page.route("**/*", (route) =>
        new URL(route.request().url()).origin === baseURL ? route.fallback() : route.abort());
      await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
      await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
      await page.goto("/bikes/giant-defy-advanced-2");
      await expect(page.locator("html")).toHaveAttribute("data-theme", colorScheme);

      const { title, note, cart } = copy[locale];
      const terms = page.getByRole("listitem").filter({ hasText: title });
      await expect(terms.getByText(title, { exact: true })).toBeVisible();
      await expect(terms).toContainText(note);
      await expect(terms.getByRole("link").or(terms.getByRole("button"))).toHaveCount(0);
      const buy = page.getByRole("button", { name: cart, exact: true });
      await buy.focus();
      await page.keyboard.press("Tab");
      await expect(buy).not.toBeFocused();
      await page.keyboard.press("Shift+Tab");
      await expect(buy).toBeFocused();
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    });
  }
}
