import { AxeBuilder } from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const bike = "c72ab860-582c-44a0-a838-62ca74cc8fec";
const order = "e0af9251-d199-4575-b2ca-59a20ae39ab2";
const card = {
  bike_unit_id: bike, order_id: order, sku: "TORI-GIANT-ESCAPE-DISC-2-3", ordinal: 1, name: "Giant Escape Disc 2", active: true,
  size: "M", finish: "Asphalt Green", revision: 2, lot: "B12", received_at: "2026-10-01T05:00:00Z", media: null, events: [], notices: [], returns: [],
};
const service = {
  bike_unit_id: bike, order_id: order, category: "city", received_on: "2026-10-01", due_on: "2027-03-30", last_visit_on: null, visits: 0,
  usual_days: 180, interval_days: 180, overdue: false, unmatched_visits: 0, free_service: true, free_until: "2027-10-01", can_assess: true, booked_visit: null, demo: false,
};
const check = { periods: 15, sold: 51.2, forecast_error: 7.9, last_month_error: 8.6, inside: 14 };
const forecast = {
  first_day: "2026-12-25", last_day: "2027-01-21", weeks: 26, demo: true, check: { ...check, periods: 30, forecast_error: 5.1, last_month_error: 5.5, inside: 26 },
  groups: [
    { kind: "electronics", weeks: 26, recent_units: 5, last_month: 2, estimate: null, check: { periods: 0, sold: 0, forecast_error: 0, last_month_error: 0, inside: 0 } },
    { kind: "accessory", weeks: 26, recent_units: 109, last_month: 63, estimate: { expected: 54, low: 36, high: 73, last_month: 63 }, check },
    { kind: "helmet", weeks: 1, recent_units: 12, last_month: 12, estimate: null, check: { periods: 0, sold: 0, forecast_error: 0, last_month_error: 0, inside: 0 } },
  ],
};

async function look(page: Page, locale: string, colorScheme: "light" | "dark") {
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
}

async function sound(page: Page, part: string) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  expect((await new AxeBuilder({ page }).include(part).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze()).violations).toEqual([]);
}

async function myBikes(page: Page, next: object) {
  await page.route("**/api/me/bikes", (route) => route.fulfill({ json: [card] }));
  await page.route("**/api/me/bikes/*/parts?*", (route) => route.fulfill({ json: [] }));
  await page.route("**/api/me/bikes/next-service", (route) => route.fulfill({ json: [{ ...service, ...next }] }));
  await page.goto("/me/bikes");
  return page.getByRole("region", { name: /^(Next service|Lần bảo dưỡng tới)$/ });
}

for (const [locale, colorScheme] of [["vi", "dark"], ["en", "light"]] as const) {
  const vi = locale === "vi";

  test(`a bike shows its next service with the reason in ${locale}, ${colorScheme}`, async ({ page }) => {
    await look(page, locale, colorScheme);
    const next = await myBikes(page, {});
    await expect(next).toContainText(vi ? "Khoảng 30 thg 3, 2027" : "Around Mar 30, 2027");
    await expect(next).toContainText(vi ? "Bạn nhận xe ngày 1 thg 10, 2026. Với xe phố, xưởng thường hẹn sau khoảng 180 ngày." : "You received the bike on Oct 1, 2026. For a city bike the workshop usually suggests about 180 days.");
    await expect(next).toContainText(vi ? "không phải kết quả kiểm tra xe" : "not an inspection");
    await expect(next.getByText(vi ? "Dữ liệu demo" : "Demo data")).toHaveCount(0);
    await sound(page, ".bike-book");
    const book = next.getByRole("link", { name: vi ? "Đặt lịch bảo dưỡng năm đầu miễn phí, còn đến 1 thg 10, 2027" : "Book the free first-year service, free until Oct 1, 2027" });
    await expect(book).toHaveAttribute("href", `/orders/${order}`);
    await book.focus();
    await expect(book).toBeFocused();
  });

  test(`a late bike leads to the workshop with the check chosen in ${locale}, ${colorScheme}`, async ({ page }) => {
    await look(page, locale, colorScheme);
    const next = await myBikes(page, { overdue: true, free_service: false, free_until: null, demo: true, last_visit_on: "2026-11-20", due_on: "2026-12-10", visits: 2, interval_days: 90, unmatched_visits: 1 });
    await expect(next).toContainText(vi ? "Đã tới hạn từ khoảng 10 thg 12, 2026" : "Was due around Dec 10, 2026");
    await expect(next).toContainText(vi ? "Lần bảo dưỡng hoặc sửa gần nhất là 20 thg 11, 2026." : "The last service or repair was on Nov 20, 2026.");
    await expect(next).toContainText(vi ? "Xe đã bảo dưỡng hoặc sửa 2 lần, dày hơn mức đó, nên lần này tính 90 ngày." : "This bike was serviced or repaired 2 times, more often than that, so we count 90 days.");
    await expect(next.getByText(vi ? "Dữ liệu demo" : "Demo data", { exact: true })).toBeVisible();
    await sound(page, ".bike-book");
    await next.getByRole("link", { name: vi ? "Đặt lịch kiểm tra xe miễn phí" : "Book a free assessment" }).press("Enter");
    await expect(page).toHaveURL("/workshop?service=repair-assessment");
    await expect(page.getByRole("region", { name: vi ? "Chọn lịch hẹn" : "Select an appointment" })).toBeVisible();
  });

  test(`administrators read the demand forecast in ${locale}, ${colorScheme}`, async ({ page }) => {
    await look(page, locale, colorScheme);
    await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
    await page.route("**/api/admin/demand-forecast", (route) => route.fulfill({ json: forecast }));
    await page.route("**/api/admin/search-misses?*", (route) => route.fulfill({ json: [] }));
    await page.goto("/admin/revenue");
    await expect(page.getByRole("heading", { level: 1, name: vi ? "Doanh thu" : "Revenue" })).toBeVisible();
    const menu = page.getByRole("button", { name: vi ? "Mở menu" : "Open menu" });
    if (await menu.isVisible()) await menu.press("Enter");
    await page.getByRole("link", { name: vi ? "Dự báo bán hàng" : "Sales forecast" }).press("Enter");
    await expect(page.getByRole("heading", { level: 1, name: vi ? "Dự báo bán hàng" : "Sales forecast" })).toBeVisible();
    const main = page.locator(".admin-main");
    await expect(main.getByText(vi ? "Dữ liệu demo" : "Demo data", { exact: true })).toBeVisible();
    await expect(main).toContainText(vi ? "25 thg 12, 2026 – 21 thg 1, 2027" : "Dec 25, 2026 – Jan 21, 2027");
    await expect(main).toContainText(vi ? "Đơn vị: sản phẩm" : "Units: items");
    const estimates = main.getByRole("table", { name: vi ? "Ước tính" : "Estimates" });
    const insufficient = main.getByRole("table", { name: vi ? "Chưa đủ dữ liệu" : "Insufficient data" });
    const accessories = estimates.getByRole("row").filter({ has: page.getByRole("rowheader", { name: vi ? "Phụ kiện" : "Accessories" }) });
    await expect(estimates.getByRole("columnheader", { name: vi ? "Khoảng dự báo" : "Forecast range" })).toHaveCount(1);
    await expect(accessories.getByRole("cell")).toHaveCount(4);
    await expect(accessories.getByRole("cell").nth(0)).toContainText("54");
    await expect(accessories.getByRole("cell").nth(1)).toContainText("36–73");
    await expect(accessories.getByRole("cell").nth(2)).toContainText("63");
    await expect(accessories.getByRole("cell").nth(3)).toContainText(vi ? /7,9.*8,6/ : /7\.9.*8\.6/);
    await expect(estimates.getByRole("rowheader")).toHaveCount(1);
    await expect(insufficient.getByRole("rowheader")).toHaveCount(2);
    await expect(insufficient).toContainText(vi ? "5 sản phẩm trong 8 tuần qua" : "5 items in the last 8 weeks");
    // A word is never cut in two on a phone.
    if (!vi) for (const name of ["Accessories", "Electronics", "Helmets"]) expect(await page.getByRole("rowheader", { name }).evaluate((cell) => {
      const range = document.createRange();
      range.selectNodeContents(cell);
      return range.getClientRects().length;
    })).toBe(1);
    // A new group in an old shop: its own weeks, not the shop's.
    await expect(insufficient).toContainText(vi ? "1 tuần có dữ liệu" : "1 week of history");
    const accuracy = main.getByText(vi ? "Xem độ chính xác" : "Check accuracy", { exact: true });
    const coverage = main.getByText(vi ? "26 trên 30 lần" : "26 of 30 times", { exact: true });
    await expect(coverage).toBeHidden();
    await accuracy.press("Enter");
    await expect(coverage).toBeVisible();
    await expect(main).toContainText(vi ? /Sai số dự báo.*5,1.*Sai số nếu lấy số tháng trước.*5,5/ : /Forecast error.*5\.1.*Error using last month’s sales.*5\.5/);
    await expect(main).toContainText(vi ? "Các kỳ thử có tuần trùng nhau." : "Test periods overlap.");
    await expect(main).toContainText(vi ? "8 sản phẩm bán ra" : "8 items sold");
    await expect(main).toContainText(vi ? "8 trên 10 kết quả" : "8 in 10 outcomes");
    await expect(main).toContainText(vi ? "Các đơn hàng này là mô phỏng" : "These orders are simulated");
    await sound(page, ".admin-main");

    await page.locator("html").evaluate((node) => { node.style.fontSize = "200%"; });
    for (const width of [390, 768, 1440]) {
      await page.setViewportSize({ width, height: 900 });
      expect(await main.locator(".forecast-page").evaluate((node) => node.scrollWidth <= node.clientWidth + 1), `${width}px at 200% text`).toBe(true);
    }
  });
}

test("a booked free service is linked, not a second booking, and one visit reads as one", async ({ page }) => {
  await look(page, "en", "light");
  const visit = "3b0c8a86-6a37-4d1c-8f0e-0a5a3a0b7c11";
  const next = await myBikes(page, { free_service: false, free_until: null, booked_visit: visit, unmatched_visits: 1 });
  await expect(next.getByRole("link", { name: "View your booked first-year service" })).toHaveAttribute("href", `/workshop/bookings/${visit}`);
  await expect(next.getByRole("link")).toHaveCount(1);
  // The other bike may be gone by now.
  await expect(next).toContainText("You had several bikes at the time, so visits that name no bike are not counted: 1.");
});

test("a bike offers no visit that the shop has switched off", async ({ page }) => {
  await look(page, "en", "light");
  const next = await myBikes(page, { free_service: false, free_until: null, can_assess: false });
  await expect(next).toContainText("Around Mar 30, 2027");
  await expect(next.getByRole("link")).toHaveCount(0);
});

test("a kind of bike without a rule gets no date, and a failed answer still leads to the workshop", async ({ page }) => {
  await look(page, "en", "light");
  const next = await myBikes(page, { category: "cargo", due_on: null, usual_days: null, interval_days: null, free_service: false, free_until: null });
  await expect(next).toContainText("We have no service interval for this kind of bike, so we don’t guess a date.");
  await expect(next.getByRole("link", { name: "Book a free assessment" })).toBeVisible();
  await page.route("**/api/me/bikes/next-service", (route) => route.fulfill({ status: 500, json: {} }));
  await page.reload();
  await expect(page.getByRole("heading", { name: card.name })).toBeVisible();
  await expect(page.getByRole("alert")).toHaveText("Could not load the next service date.");
});

test("a new shop has no forecast yet, and staff can't open the page", async ({ page }) => {
  await look(page, "en", "light");
  let role = "admin";
  const reads: string[] = [];
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "desk@example.test", role } }));
  await page.route("**/api/admin/demand-forecast", (route) => {
    if (role === "staff") reads.push("forecast");
    return route.fulfill({ json: { ...forecast, weeks: 0, demo: false, groups: [], check: { ...check, periods: 0 } } });
  });
  await page.route("**/api/admin/search-misses?*", (route) => {
    if (role === "staff") reads.push("searches");
    return route.fulfill({ json: [] });
  });
  await page.goto("/admin/forecast");
  await expect(page.getByText("Not enough data to forecast")).toBeVisible();
  await expect(page.getByText(/forecast uses sales through yesterday/)).toBeVisible();
  await expect(page.getByText("Demo data", { exact: true })).toHaveCount(0);
  await expect(page.getByText("Nothing in this period.")).toBeVisible();
  role = "staff";
  await page.reload();
  await expect(page.getByRole("heading", { name: "Access denied" })).toBeVisible();
  expect(reads).toEqual([]);
});
