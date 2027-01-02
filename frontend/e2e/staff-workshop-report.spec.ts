import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

async function open(page: Page, role: "admin" | "staff" = "admin", locale: "vi" | "en" = "vi") {
  const requests: URLSearchParams[] = [];
  await page.addInitScript((language) => localStorage.setItem("tori-locale", language), locale);
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "workshop@example.test", role } }));
  await page.route("**/api/stores?*", (route) => route.fulfill({
    json: [{ id: 17, name_vi: "Hà Nội", name_en: "Hanoi" }],
  }));
  await page.route("**/api/admin/workshop/report**", (route) => {
    const query = new URL(route.request().url()).searchParams;
    requests.push(query);
    const started = query.has("store_id") ? 2 : 3;
    const point = { first_day: "2026-12-20", last_day: "2026-12-20", started, finished: 1, no_shows: 1 };
    return route.fulfill({
      json: {
        ...point, average_ready_minutes: 90, points: [point],
        services: [{ name_vi: "Kiểm tra xe", name_en: "Bike check", quantity: 1 }],
        parts: [{ sku: "PART-01", quantity: 2 }],
      },
    });
  });
  await page.goto("/admin/workshop-report");
  return requests;
}

for (const { width, height } of [{ width: 390, height: 844 }, { width: 1440, height: 900 }]) {
  for (const colorScheme of ["light", "dark"] as const) {
    test(`workshop figures and filters work at ${width}px in ${colorScheme}`, async ({ page }) => {
      const vi = width === 390;
      await page.setViewportSize({ width, height });
      await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
      const requests = await open(page, "admin", vi ? "vi" : "en");
      const activity = page.getByRole("table", { name: vi ? "Hoạt động theo thời gian" : "Activity over time" });
      const details = page.locator("summary", { hasText: vi ? "Xem chi tiết theo kỳ" : "View period details" });
      await expect(activity).toBeHidden();
      await expect(page.getByText(vi ? /Mức cao nhất.*Đã bắt đầu 3/ : /Peak.*Started 3/)).toBeVisible();
      await details.press("Enter");
      await expect(activity.getByRole("cell", { name: "3", exact: true })).toBeVisible();
      await expect(page.getByText(vi ? "90 phút" : "90 minutes")).toBeVisible();
      await expect(page.getByRole("rowheader", { name: vi ? "Kiểm tra xe" : "Bike check" })).toBeVisible();
      await expect(page.getByRole("rowheader", { name: "PART-01" })).toBeVisible();
      await expect(page.locator(".workshop-report-chart > div")).toHaveCount(1);

      const store = page.getByRole("combobox", { name: vi ? "Cửa hàng" : "Store" });
      await store.focus();
      await expect(store).toBeFocused();
      await store.selectOption("17");
      await expect(page.getByText(vi ? /Mức cao nhất.*Đã bắt đầu 2/ : /Peak.*Started 2/)).toBeVisible();
      await details.press("Enter");
      await expect(activity.getByRole("cell", { name: "2", exact: true })).toBeVisible();
      const period = page.getByRole("tab", { name: vi ? "12 tuần" : "12 weeks" });
      await period.press("Enter");
      await expect(period).toHaveAttribute("aria-selected", "true");
      await expect.poll(() => requests.at(-1)?.get("period")).toBe("12w");
      expect(requests.at(-1)?.get("store_id")).toBe("17");
      await details.press("Enter");
      await expect(activity).toBeVisible();
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
      const found = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
      expect(found.violations.map((rule) => rule.id)).toEqual([]);
    });
  }
}

test("store staff cannot open the workshop report or request its figures", async ({ page }) => {
  const requests = await open(page, "staff", "en");
  await expect(page.getByRole("heading", { name: "Access denied" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Workshop report" })).toHaveCount(0);
  expect(requests).toEqual([]);
});
