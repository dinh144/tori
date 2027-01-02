import { AxeBuilder } from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const policyPages = [
  {
    path: "/terms",
    heading: { vi: "Điều khoản mua hàng", en: "Shopping terms" },
    link: { vi: "Điều khoản", en: "Terms" },
    checks: {
      vi: ["đồ án môn học", "không bán hàng thật", "Stripe"],
      en: ["student coursework", "does not sell real goods", "Stripe"],
    },
  },
  {
    path: "/shipping",
    heading: { vi: "Giao hàng và nhận tại cửa hàng", en: "Delivery and pickup" },
    link: { vi: "Giao hàng", en: "Shipping" },
    checks: {
      vi: ["34 tỉnh", "Hà Nội", "TP.HCM"],
      en: ["34 provinces", "Hanoi", "Ho Chi Minh City"],
    },
  },
  {
    path: "/returns",
    heading: { vi: "Đổi và trả hàng", en: "Exchanges and returns" },
    link: { vi: "Đổi trả", en: "Returns" },
    checks: {
      vi: ["ngày thứ 7", "Đổi cỡ hoặc màu"],
      en: ["7th", "Exchanging for another size or colour"],
    },
  },
  {
    path: "/privacy",
    heading: { vi: "Quyền riêng tư", en: "Privacy" },
    link: { vi: "Quyền riêng tư", en: "Privacy" },
    checks: {
      vi: ["Stripe", "Mailtrap", "Google", "Facebook", "Anthropic", "AI"],
      en: ["Stripe", "Mailtrap", "Google", "Facebook", "Anthropic", "AI"],
    },
  },
] as const;

test("shopping terms let readers jump to payment and hide unavailable transfers", async ({ page }, info) => {
  let offerTransfer = false;
  await page.route("**/api/checkout/payment-methods", (route) => route.fulfill({ json: { bank_transfer: offerTransfer, card: true, cash_methods: [], cash_sign_in_required: false } }));
  await page.goto("/terms", { waitUntil: "domcontentloaded" });
  const menu = page.locator("summary", { hasText: "Tìm theo mục" });
  await expect(page.getByRole("heading", { name: "Điều khoản mua hàng" })).toBeVisible();
  if (info.project.name.includes("phone")) await menu.press("Enter");
  const contents = page.getByRole("navigation", { name: "Tìm theo mục" });
  await expect(contents.getByRole("link")).toHaveCount(5);
  await contents.getByRole("link", { name: "Đặt hàng và thanh toán thử" }).press("Enter");
  await expect(page).toHaveURL(/\/terms#payments$/);
  await expect(page.getByRole("heading", { name: "Đặt hàng và thanh toán thử" })).toBeFocused();
  await expect(page.getByText(/trang đơn hàng hiện mã VietQR/)).toHaveCount(0);
  await expect(page.getByText(/1\.000\.000 ₫/)).toBeVisible();
  offerTransfer = true;
  await page.reload({ waitUntil: "domcontentloaded" });
  await expect(page.getByText(/trang đơn hàng hiện mã VietQR/)).toBeVisible();
  await expect(page.getByRole("heading", { name: "Đặt hàng và thanh toán thử" })).toBeInViewport();
});

test("shipping puts the pickup action before delivery exceptions", async ({ page }) => {
  await page.goto("/shipping", { waitUntil: "domcontentloaded" });
  const delivery = page.getByRole("region", { name: "Giao tận nơi" });
  const pickup = page.getByRole("region", { name: "Nhận tại cửa hàng" });
  await expect(delivery).toContainText("không thể giao tận nơi");
  await expect(pickup).toContainText("3–5 ngày");
  const stores = pickup.getByRole("link", { name: "Xem cửa hàng và tồn kho" });
  await expect(stores).toHaveAttribute("href", "/stores");
  const exceptions = page.getByRole("heading", { name: "Khi giao hàng không thành công" });
  expect(await stores.evaluate((link, title) => Boolean(link.compareDocumentPosition(title!) & Node.DOCUMENT_POSITION_FOLLOWING), await exceptions.elementHandle())).toBe(true);
  await stores.press("Enter");
  await expect(page).toHaveURL(/\/stores$/);
});

test("returns separate eligibility from approval and offer guest order access", async ({ page }) => {
  await page.goto("/returns", { waitUntil: "domcontentloaded" });
  await expect(page.getByRole("region", { name: "Đổi ý" })).toContainText("không được trả vì đổi ý");
  await expect(page.getByRole("region", { name: "Hàng lỗi, giao sai hoặc không tương thích" })).toContainText("Sau hạn đổi ý, bạn vẫn có thể báo");
  await expect(page.getByText(/không tự động hoàn tiền/)).toBeVisible();
  await expect(page.getByRole("link", { name: "Mở đơn hàng", exact: true })).toHaveAttribute("href", "/account");
  await page.getByRole("link", { name: "Tìm đơn mua không cần tài khoản" }).press("Enter");
  await expect(page).toHaveURL(/\/account\/order-access$/);
});

for (const locale of ["vi", "en"] as const) {
  test(`privacy puts personal data controls first and keeps them private (${locale})`, async ({ page }) => {
    const vi = locale === "vi";
    let privateActions = 0;
    await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
    await page.route(/\/api\/me(?:\/|$)/, (route) => {
      const { pathname } = new URL(route.request().url());
      if (pathname === "/api/me/export" || pathname === "/api/me/deletion") privateActions++;
      return route.fulfill({ status: 401 });
    });
    await page.route("**/api/checkout/payment-methods", (route) => route.fulfill({ status: 503 }));
    await page.goto("/privacy");
    const article = page.getByRole("article");
    const manage = article.getByRole("link", { name: vi ? "Quản lý dữ liệu cá nhân" : "Manage personal data" });
    const contents = article.getByRole("navigation", { name: vi ? "Tìm theo mục" : "Browse sections" });
    await expect(manage).toHaveCount(1);
    await expect(manage).toBeInViewport();
    await expect(manage).toHaveAttribute("href", "/account/security");
    await manage.focus();
    await page.keyboard.press("Tab");
    await expect(contents.getByRole("link").first()).toBeFocused();
    await expect(contents.getByRole("link")).toHaveCount(5);
    await expect(article.getByRole("heading", { level: 3 })).toHaveText(vi
      ? ["Tài khoản và đơn hàng", "Nội dung bạn gửi", "Thiết bị và trình duyệt"]
      : ["Account and orders", "Content you send", "Devices and browsers"]);
    await expect(article.getByText(/SePay/)).toHaveCount(0);
    await contents.locator('a[href="#retention"]').press("Enter");
    await expect(page).toHaveURL(/\/privacy#retention$/);
    await expect(article.locator("#retention")).toBeFocused();
    await expect(article.locator("#retention")).toBeInViewport();
    await expect(article.locator('a[href="#retention"]')).toHaveCount(2);
    await expect(article.locator('a[href="#recipients"]')).toHaveCount(2);
    const rejected = page.waitForResponse((response) => new URL(response.url()).pathname === "/api/me" && response.status() === 401);
    await manage.press("Enter");
    await expect(page).toHaveURL(/\/account\/security$/);
    await rejected;
    const signIn = page.getByRole("main").getByRole("link", { name: vi ? "Đăng nhập" : "Sign in", exact: true });
    await expect(signIn).toBeVisible();
    await expect(signIn).toHaveAttribute("href", "/account/login");
    await expect(page.getByRole("heading", { name: vi ? "Tải dữ liệu của tôi" : "Download my data" })).toHaveCount(0);
    await expect(page.getByRole("heading", { name: vi ? "Xóa tài khoản" : "Delete my account" })).toHaveCount(0);
    expect(privateActions).toBe(0);
  });

  for (const policy of policyPages) {
    test(`${policy.path} renders without sign-in in ${locale}, fits, and passes WCAG in light and dark`, async ({ page }) => {
      await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
      await page.emulateMedia({ colorScheme: "light", reducedMotion: "reduce" });
      await page.goto(policy.path);
      await expect(page.getByRole("heading", { level: 1, name: policy.heading[locale], exact: true })).toBeVisible();
      if (policy.path === "/privacy") await expect(page.getByRole("heading", { level: 2 })).toHaveCount(5);
      const article = page.getByRole("main").getByRole("article");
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
      const link = footer.getByRole("link", { name: policy.link[locale], exact: true });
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
      await expect(main.getByRole("link", { name: policy.link[locale], exact: true })).toHaveAttribute("href", policy.path);
    }
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await main.getByRole("link", { name: policyPages[0].link[locale], exact: true }).click();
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
