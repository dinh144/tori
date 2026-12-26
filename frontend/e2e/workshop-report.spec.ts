import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { join } from "node:path";
import { painted } from "./painted";

const full = {
  visits: 1234, cancelled: 3, missed: 2, minutes_booked: 450, minutes_open: 1800,
  states: [{ state: "booked", visits: 1229 }, { state: "cancelled_by_customer", visits: 2 }, { state: "cancelled_by_shop", visits: 1 }, { state: "no_show", visits: 2 }],
  services: [{ code: "brake-tune", name_vi: "Chỉnh phanh", name_en: "Brake tune", visits: 7, minutes: 210 }, { code: "repair", name_vi: "Sửa xe", name_en: "Repair", visits: 4, minutes: 240 }],
  accepted: { quotes: 3, total_vnd: 1_250_000 }, refused: { quotes: 1, total_vnd: 400_000 },
};
const none = { visits: 0, cancelled: 0, missed: 0, minutes_booked: 0, minutes_open: 480, states: [], services: [], accepted: { quotes: 0, total_vnd: 0 }, refused: { quotes: 0, total_vnd: 0 } };

async function open(page: Page, { locale = "vi", role = "admin" } = {}) {
  const asked: string[] = [];
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "desk@example.test", role } }));
  await page.route("**/api/admin/desk-stores", (route) => route.fulfill({ json: [{ id: 1, name_vi: "Hà Nội", name_en: "Hanoi" }, { id: 2, name_vi: "Huế", name_en: "Hue" }] }));
  await page.route((url) => url.pathname === "/api/admin/workshop/report", (route) => {
    const query = new URL(route.request().url()).searchParams;
    asked.push(query.toString());
    const start = query.get("start") ?? "2026-11-27";
    return route.fulfill({ json: { first_day: start, last_day: query.get("end") ?? "2026-12-26", ...(start < "2026" ? none : full) } });
  });
  await page.goto("/admin/workshop-report");
  return asked;
}

for (const [locale, words] of [
  ["vi", { title: "Báo cáo xưởng", from: "Từ ngày", to: "Đến ngày", store: "Cửa hàng", show: "Xem", state: "Theo trạng thái", states: ["Đã đặt lịch1.229", "Khách đã hủy2", "Cửa hàng đã hủy1", "Khách vắng mặt2"], services: /Dịch vụ nhiều nhất/, service: "Chỉnh phanh7210", quotes: "Báo giá sửa chữa", money: "1.250.000", open: "trên 1.800 phút mở cửa · 25%", none: "Kỳ này không có lượt hẹn hay báo giá nào.", wrong: "Ngày kết thúc phải từ ngày bắt đầu trở đi.", csv: "Tải CSV" }],
  ["en", { title: "Workshop report", from: "From date", to: "To date", store: "Store", show: "Show", state: "By state", states: ["booked1,229", "cancelled by customer2", "cancelled by shop1", "no show2"], services: /Most frequent services/, service: "Brake tune7210", quotes: "Repair quotes", money: "1,250,000", open: "of 1,800 minutes open · 25%", none: "There were no visits or quotes in this period.", wrong: "The end date must be on or after the start date.", csv: "Download CSV" }],
] as const) test(`the workshop report shows the server's sums for a chosen period (${locale})`, async ({ page }, info) => {
  await page.emulateMedia({ colorScheme: "light", reducedMotion: "reduce" });
  const asked = await open(page, { locale });
  await expect(page.getByRole("heading", { level: 1, name: words.title })).toBeVisible();
  await expect(page.getByLabel(words.from)).toHaveValue("2026-11-27");
  await expect(page.getByRole("table", { name: words.state }).locator("tbody tr")).toHaveText([...words.states]);
  await expect(page.getByRole("table", { name: words.services }).locator("tbody tr").first()).toHaveText(words.service);
  await expect(page.getByRole("table", { name: words.quotes })).toContainText(words.money);
  await expect(page.locator(".revenue-figures")).toContainText(words.open);

  const directory = process.env.TORI_ADMIN_SCREENSHOTS;
  for (const theme of ["light", "dark"]) {
    if (theme === "dark") await page.getByRole("button", { name: /Giao diện tối|Dark theme/ }).click();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
    const found = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
    expect(found.violations.map((rule) => [rule.id, rule.nodes.map((node) => node.target)])).toEqual([]);
    const file = `workshop-report-${theme}-${locale}-${info.project.name}.png`;
    await painted(page);
    await page.screenshot({ path: directory ? join(directory, file) : info.outputPath(file), fullPage: true });
  }

  await page.getByLabel(words.from).fill("2025-02-02");
  await page.getByLabel(words.to).fill("2025-02-01");
  await page.getByRole("button", { name: words.show, exact: true }).click();
  await expect(page.getByRole("alert")).toHaveText(words.wrong);
  expect(asked.at(-1)).toBe("");
  await page.getByLabel(words.to).fill("2025-02-03");
  await page.getByLabel(words.store).selectOption("2");
  await page.getByRole("button", { name: words.show, exact: true }).click();
  await expect(page.getByText(words.none)).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
  await expect(page.getByRole("table")).toHaveCount(0);
  await expect(page.getByLabel(words.from)).toHaveValue("2025-02-02");
  expect(asked.at(-1)).toBe("start=2025-02-02&end=2025-02-03&store_id=2");
  await expect(page.getByRole("link", { name: words.csv })).toHaveAttribute("href", "/api/admin/csv/export/workshop-report?start=2025-02-02&end=2025-02-03&store_id=2");
});

test("store staff open the report of their store and choose no other", async ({ page }) => {
  await open(page, { role: "staff" });
  await expect(page.getByRole("table", { name: "Theo trạng thái" })).toBeVisible();
  await expect(page.getByLabel("Cửa hàng")).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Tải CSV" })).toHaveAttribute("href", "/api/admin/csv/export/workshop-report?start=2026-11-27&end=2026-12-26");
});

test("the file of the real server holds the period of the page", async ({ page, baseURL }) => {
  const login = await page.request.post("/api/auth/login", { headers: { origin: baseURL! }, data: { email: "aftercare-staff@example.test", password: "aftercare-fixture" } });
  expect(login.status(), await login.text()).toBe(200);
  await page.goto("/admin/workshop-report");
  const download = page.waitForEvent("download");
  await page.getByRole("link", { name: "Tải CSV" }).click();
  expect((await download).suggestedFilename()).toBe("tori-workshop-report.csv");
});
