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
            work: ["Vệ sinh xích"],
            parts: [{ name: "Xích 7 tốc độ", quantity: 1 }],
            note: "Đã chạy thử.",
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
    const unlinked = panel.getByRole("region", { name: vi ? "Dịch vụ chưa gắn với xe" : "Jobs without a linked bike" });
    await expect(unlinked.getByText("Vệ sinh xích", { exact: true })).toBeVisible();
    await expect(unlinked.getByText("Xích 7 tốc độ × 1", { exact: true })).toBeVisible();
    await expect(unlinked.getByText("Đã chạy thử.", { exact: true })).toBeVisible();
    await expect(panel.getByRole("region", { name: "City bike" }).getByText("Vệ sinh xích", { exact: true })).toHaveCount(0);

    for (const theme of ["light", "dark"]) {
      const root = page.locator("html");
      if (theme === "dark") {
        const menu = page.getByRole("button", { name: vi ? "Mở menu" : "Open menu" });
        if (await menu.isVisible()) await menu.click();
        await page.getByRole("switch", { name: vi ? "Giao diện tối" : "Dark theme" }).click();
        if (await page.getByRole("menu").isVisible()) await page.keyboard.press("Escape");
      }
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
    await expect(page.getByRole("heading", { level: 2 })).toHaveCount(0);
    await expect(page.getByRole("button", { name: vi ? "Thử lại" : "Try again" })).toHaveCount(0);
    await page.route("**/api/me/service-history", (route) => route.fulfill({ json: [] }));
    await page.reload();
    await expect(page.getByText(vi ? "Bạn chưa có dịch vụ sửa chữa hoặc bảo dưỡng nào đã hoàn tất." : "You have no completed workshop jobs yet.")).toBeVisible();
    await expect(signIn).toHaveCount(0);
  });

  test(`service history retries a failed read by keyboard (${locale})`, async ({ page }) => {
    await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
    let reads = 0;
    let available = false;
    await page.route("**/api/me/service-history", (route) => {
      expect(route.request().method()).toBe("GET");
      reads += 1;
      if (!available) return route.fulfill({ status: 503, json: {} });
      return route.fulfill({ json: [{ bike_id: null, bike_name: null, jobs: [job] }] });
    });
    await page.goto("/account/service-history");
    const panel = page.getByRole("region", { name: title });
    await expect(panel.getByRole("alert")).toHaveText(vi ? "Không thể tải lịch sử dịch vụ của bạn." : "Could not load your service history.");
    await expect(panel.getByRole("heading", { name: job.service[locale] })).toHaveCount(0);
    const failedReads = reads;
    available = true;
    await panel.getByRole("button", { name: vi ? "Thử lại" : "Try again" }).press("Enter");
    await expect(panel.getByRole("heading", { name: title, exact: true })).toBeFocused();
    await expect(panel.getByRole("heading", { name: job.service[locale] })).toBeVisible();
    await expect(panel.getByRole("alert")).toHaveCount(0);
    expect(reads).toBe(failedReads + 1);
  });
}
