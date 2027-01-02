import { expect, test } from "@playwright/test";

const job = {
  id: "61d5b235-0f0b-4c0c-9c11-89934d417bc1",
  completed_on: "2026-01-02",
  store: { en: "Central store", vi: "Cửa hàng trung tâm" },
  service: { en: "Quick Check", vi: "Kiểm tra nhanh" },
  work: [],
  parts: [],
  note: null,
};

for (const locale of ["vi", "en"] as const) {
  const vi = locale === "vi";
  const title = vi ? "Lịch sử dịch vụ" : "Service history";

  test(`service history fits and is keyboard accessible (${locale})`, async ({ page }) => {
    await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
    await page.emulateMedia({ colorScheme: "light", reducedMotion: "reduce" });
    await page.route("**/api/me", (route) => route.fulfill({ json: { role: "customer", email: "rider@example.test" } }));
    for (const resource of ["orders", "trade-ins"]) {
      await page.route(`**/api/me/${resource}`, (route) => route.fulfill({ json: [] }));
    }
    await page.route("**/api/me/rewards", (route) => route.fulfill({ json: { balance: 0, terms: null, waiting: [], next_expiry: null, entries: [] } }));
    await page.route("**/api/me/service-history", (route) => route.fulfill({
      json: [
        { bike_id: "59c4be8b-e81b-4967-8f06-6fe0c884431e", bike_name: "City bike", jobs: [job] },
        {
          bike_id: null, bike_name: null, jobs: [{
            ...job,
            id: "61d5b235-0f0b-4c0c-9c11-89934d417bc2",
            service: { en: "Repair", vi: "Sửa xe" },
          }],
        },
      ],
    }));

    await page.goto("/account");
    const history = page.getByRole("main").getByRole("link", { name: title });
    await history.focus();
    await page.keyboard.press("Enter");
    await expect(page).toHaveURL(/\/account\/service-history$/);
    const panel = page.getByRole("region", { name: title });
    await expect(panel.getByRole("heading", { name: "City bike" })).toBeVisible();
    await expect(panel.getByRole("heading", { name: vi ? "Dịch vụ chưa gắn với xe" : "Jobs without a linked bike" })).toBeVisible();
    await expect(panel.getByRole("heading", { name: job.service[locale] })).toBeVisible();
    await expect(panel.locator("time").first()).toHaveText(vi ? "2 tháng 1, 2026" : "January 2, 2026");

    for (const theme of ["light", "dark"]) {
      const root = page.locator("html");
      const toggle = page.getByRole("switch", { name: vi ? "Giao diện tối" : "Dark theme" });
      if (theme === "dark") await toggle.click();
      await expect(root).toHaveAttribute("data-theme", theme);
      expect(await root.evaluate((element) => element.scrollWidth <= element.clientWidth)).toBe(true);
    }

    const skip = page.getByRole("link", { name: vi ? "Tới nội dung" : "Skip to content" });
    await skip.focus();
    await page.keyboard.press("Enter");
    await page.keyboard.press("Tab");
    await expect(panel.getByRole("link", { name: vi ? "Quay lại tài khoản" : "Back to account" })).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(history).toBeVisible();
  });

  test(`service history shows refusal and empty states (${locale})`, async ({ page }) => {
    await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
    await page.route("**/api/me/service-history", (route) => route.fulfill({
      status: 401, json: { detail: { code: "customer_session_required" } },
    }));
    await page.goto("/account/service-history");
    const signIn = page.getByRole("link", { name: vi ? "Đăng nhập để xem lịch sử dịch vụ" : "Sign in to see your service history" });
    await expect(signIn).toHaveAttribute("href", "/account/login");
    await page.route("**/api/me/service-history", (route) => route.fulfill({ json: [] }));
    await page.reload();
    await expect(page.getByText(vi ? "Bạn chưa có dịch vụ sửa chữa hoặc bảo dưỡng nào đã hoàn tất." : "You have no completed workshop jobs yet.")).toBeVisible();
    await expect(signIn).toHaveCount(0);
  });
}
