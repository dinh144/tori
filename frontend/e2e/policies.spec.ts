import { AxeBuilder } from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const policyPages = [
  {
    path: "/terms",
    heading: { vi: "Điều khoản", en: "Terms" },
    checks: {
      vi: ["đồ án môn học", "không bán hàng thật", "Stripe"],
      en: ["student coursework", "does not sell real goods", "Stripe"],
    },
  },
  {
    path: "/shipping",
    heading: { vi: "Giao hàng", en: "Shipping" },
    checks: {
      vi: ["34 tỉnh", "Hà Nội", "TP.HCM"],
      en: ["34 provinces", "Hanoi", "Ho Chi Minh City"],
    },
  },
  {
    path: "/returns",
    heading: { vi: "Đổi trả", en: "Returns" },
    checks: {
      vi: ["ngày thứ 7", "Đổi cỡ hoặc màu"],
      en: ["7th", "Exchanging for another size or colour"],
    },
  },
  {
    path: "/privacy",
    heading: { vi: "Quyền riêng tư", en: "Privacy" },
    checks: {
      vi: ["Stripe", "Mailtrap", "Google", "Facebook", "Anthropic", "AI"],
      en: ["Stripe", "Mailtrap", "Google", "Facebook", "Anthropic", "AI"],
    },
  },
] as const;

for (const locale of ["vi", "en"] as const) {
  for (const policy of policyPages) {
    test(`${policy.path} renders without sign-in in ${locale}, fits, and passes WCAG in light and dark`, async ({ page }) => {
      await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
      await page.emulateMedia({ colorScheme: "light", reducedMotion: "reduce" });
      await page.goto(policy.path);
      await expect(page.getByRole("heading", { level: 1, name: policy.heading[locale], exact: true })).toBeVisible();
      if (policy.path === "/privacy") await expect(page.getByRole("heading", { level: 2 })).toHaveCount(5);
      const article = page.locator("article.privacy-page");
      for (const phrase of policy.checks[locale]) {
        await expect(article).toContainText(phrase);
      }
      await page.waitForLoadState("networkidle");
      for (const theme of ["light", "dark"] as const) {
        await page.emulateMedia({ colorScheme: theme });
        await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
        expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
        const axe = new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]);
        const { violations } = await axe.analyze();
        expect.soft(violations.flatMap(({ id, nodes }) => nodes.map(({ target, failureSummary }) => `${theme} ${id} ${target}: ${failureSummary}`))).toEqual([]);
      }
    });
  }

  test(`footer and checkout link all four policy pages in ${locale}`, async ({ page }) => {
    await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
    await page.emulateMedia({ colorScheme: "light", reducedMotion: "reduce" });
    await page.goto("/");
    const footer = page.getByRole("contentinfo");
    for (const policy of policyPages) {
      const link = footer.getByRole("link", { name: policy.heading[locale], exact: true });
      await expect(link).toHaveAttribute("href", policy.path);
      await link.click();
      await expect(page).toHaveURL(new RegExp(`${policy.path}$`));
      await expect(page.getByRole("heading", { level: 1, name: policy.heading[locale], exact: true })).toBeVisible();
    }

    await page.goto("/gear/wahoo-rpm-cadence-sensor");
    await page.getByRole("button", { name: locale === "vi" ? "Thêm vào giỏ (không lắp đặt)" : "Add to cart (unfitted)" }).click();
    await expect(page.getByText(locale === "vi" ? "Đã thêm vào giỏ hàng." : "Added to your cart.")).toBeVisible();
    await page.goto("/checkout");
    const main = page.getByRole("main");
    for (const policy of policyPages) {
      await expect(main.getByRole("link", { name: policy.heading[locale], exact: true })).toHaveAttribute("href", policy.path);
    }
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await main.getByRole("link", { name: policyPages[0].heading[locale], exact: true }).click();
    await expect(page).toHaveURL(/\/terms$/);
    await expect(page.getByRole("heading", { level: 1, name: policyPages[0].heading[locale], exact: true })).toBeVisible();
  });
}

for (const [locale, service, tradeIn] of [["vi", "Xem đơn hàng của bạn", "Gửi xe cũ"], ["en", "See your orders", "Trade in a bike"]] as const) test(`the workshop and bike pages tell of the first-year service and the trade-in (${locale})`, async ({ page }) => {
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  for (const path of ["/workshop", "/bikes/brompton-c-line-4-speed"]) {
    await page.goto(path);
    const main = page.getByRole("main");
    await expect(main.getByRole("link", { name: service }), path).toHaveAttribute("href", "/account");
    await expect(main.getByRole("link", { name: tradeIn }), path).toHaveAttribute("href", "/account/trade-in");
  }
});
