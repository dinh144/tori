import { expect, test, type Page, type TestInfo } from "@playwright/test";
import { painted } from "./painted";

async function configure(page: Page, baseURL: string, isMobile: boolean) {
  await page.emulateMedia({ colorScheme: isMobile ? "dark" : "light", reducedMotion: "reduce" });
  if (!isMobile) await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  const headers = { Origin: baseURL };
  const login = await page.request.post("/api/auth/login", {
    headers, data: { email: "delivery-admin@example.test", password: "aftercare-fixture" },
  });
  expect(login.status(), await login.text()).toBe(200);
  return headers;
}

async function screenshot(page: Page, testInfo: TestInfo, screen: string) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
  const file = `${screen}-${testInfo.project.name}.png`;
  const directory = process.env.TORI_DELIVERY_SCREENSHOTS;
  await painted(page);
  await page.screenshot({ path: directory ? `${directory}/${file}` : testInfo.outputPath(file), fullPage: true });
}

test("delivery areas: search, create, update coverage, retire and restore", async ({ page, baseURL, isMobile }, testInfo) => {
  await configure(page, baseURL!, isMobile);
  const text = (en: string, vi: string) => isMobile ? vi : en;
  const code = `e2e-delivery-area-${testInfo.project.name}`;
  await page.goto("/admin/delivery-areas");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(text("Delivery areas", "Khu vực giao hàng"));
  await page.getByRole("button", { name: text("Add area", "Thêm khu vực") }).press("Enter");
  await page.getByLabel(text("Area code (permanent)", "Mã khu vực (không đổi)")).fill(code);
  await page.getByLabel(text("Vietnamese name", "Tên tiếng Việt")).fill("Thành phố Đà Nẵng");
  await page.getByLabel(text("English name", "Tên tiếng Anh")).fill("Da Nang City");
  await page.getByRole("button", { name: text("Save area", "Lưu khu vực") }).press("Enter");

  const store = page.getByRole("region", { name: text("Hanoi", "Hà Nội"), exact: false });
  await store.getByLabel(text("Lead time (days)", "Số ngày chuẩn bị")).fill("3");
  await store.getByRole("checkbox", { name: text("Sun", "Chủ nhật"), exact: true }).press("Space");
  await store.getByRole("button", { name: text("Add coverage", "Thêm phạm vi") }).press("Enter");
  await expect(store.getByRole("button", { name: text("Save coverage", "Lưu phạm vi") })).toBeVisible();
  const localityStatus = page.locator(".locality-detail").getByRole("combobox", { name: text("Status", "Trạng thái") }).first();
  await localityStatus.selectOption("false");
  await page.getByRole("button", { name: text("Save area", "Lưu khu vực") }).press("Enter");
  await expect(page.getByText(text("This area is retired.", "Khu vực đã ngừng."), { exact: false })).toBeVisible();
  await page.getByRole("button", { name: text("Back to list", "Về danh sách") }).press("Enter");
  await page.getByRole("searchbox").fill(code);
  await page.locator(".locality-layout > .staff-actions").getByRole("combobox", { name: text("Status", "Trạng thái") }).selectOption("inactive");
  await page.getByRole("button", { name: text("Open Da Nang City", "Mở Thành phố Đà Nẵng") }).press("Enter");
  await localityStatus.selectOption("true");
  await page.getByRole("button", { name: text("Save area", "Lưu khu vực") }).press("Enter");
  await expect(page.getByText(text("This area is retired.", "Khu vực đã ngừng."), { exact: false })).toHaveCount(0);
  await expect(store.getByLabel(text("Lead time (days)", "Số ngày chuẩn bị"))).toHaveValue("3");
  await expect(store.getByRole("checkbox", { name: text("Sun", "Chủ nhật"), exact: true })).not.toBeChecked();
  await screenshot(page, testInfo, "delivery-areas");
  // An active area shows at checkout, where later tests count the provinces.
  await localityStatus.selectOption("false");
  await page.getByRole("button", { name: text("Save area", "Lưu khu vực") }).press("Enter");
  await expect(page.getByText(text("This area is retired.", "Khu vực đã ngừng."), { exact: false })).toBeVisible();
});

test("shipping fees: create, move a boundary, reject overlap and delete", async ({ page, baseURL, isMobile }, testInfo) => {
  const headers = await configure(page, baseURL!, isMobile);
  const text = (en: string, vi: string) => isMobile ? vi : en;
  const code = `e2e-delivery-fees-${testInfo.project.name}`;
  const locality = await page.request.put(`/api/admin/zones/${code}`, {
    headers, data: { name_vi: "Tỉnh biểu phí", name_en: "Rates province", revision: 0, active: true },
  });
  expect(locality.status(), await locality.text()).toBe(200);
  await page.goto("/admin/delivery-fees");
  await page.getByRole("searchbox").fill(code);
  const area = page.getByRole("listitem").filter({ hasText: text("Rates province", "Tỉnh biểu phí") });
  await expect(area).toBeVisible();
  await expect(area).not.toContainText(code);
  await page.getByRole("button", { name: text("View fees for Rates province", "Xem biểu phí Tỉnh biểu phí") }).press("Enter");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(text("Delivery fees", "Phí giao hàng"));
  await expect(page.getByRole("heading", { level: 2 })).toHaveText(text("Rates province", "Tỉnh biểu phí"));
  for (const [max, fee] of [[5000, 65000], [10000, 90000]]) {
    await page.getByRole("button", { name: text("Add weight band", "Thêm khoảng phí") }).press("Enter");
    await page.getByLabel(text("Maximum weight (g)", "Khối lượng tối đa (g)")).fill(String(max));
    await page.getByLabel(text("Fee (VND)", "Phí (VND)")).fill(String(fee));
    await page.getByRole("button", { name: text("Save fee", "Lưu phí") }).press("Enter");
    await expect(page.getByLabel(text("Maximum weight (g)", "Khối lượng tối đa (g)"))).toHaveCount(0);
    await expect(page.getByText(text("Fee saved.", "Đã lưu biểu phí."), { exact: true }).first()).toBeVisible();
  }
  const edit = page.getByRole("button", { name: new RegExp(`^${text("Edit band", "Sửa khoảng")} 1–`) });
  await edit.press("Enter");
  await page.getByLabel(text("Maximum weight (g)", "Khối lượng tối đa (g)")).fill("10000");
  await page.getByRole("button", { name: text("Save fee", "Lưu phí") }).press("Enter");
  await expect(page.getByRole("main").getByRole("alert")).toContainText(text("boundary overlaps", "Ngưỡng bị trùng"));
  await edit.press("Enter");
  await page.getByLabel(text("Maximum weight (g)", "Khối lượng tối đa (g)")).fill("6000");
  await page.getByRole("button", { name: text("Save fee", "Lưu phí") }).press("Enter");
  await expect(page.getByText(text("6,001–10,000 g", "6.001–10.000 g"), { exact: true })).toBeVisible();
  await screenshot(page, testInfo, "shipping-fees");
  await page.getByRole("button", { name: new RegExp(`^${text("Delete band", "Xóa khoảng")} 1–`) }).press("Enter");
  const dialog = page.getByRole("alertdialog");
  await expect(dialog).toBeVisible();
  await dialog.getByRole("button", { name: text("Confirm deletion", "Xác nhận xóa") }).press("Enter");
  await expect(page.getByText(text("1–10,000 g", "1–10.000 g"), { exact: true })).toBeVisible();
});

test("staff can read coverage and retry a tariff without getting editing controls", async ({ page }) => {
  const store = { id: 1, name_vi: "Hà Nội", name_en: "Hanoi" };
  const zone = { code: "ha-noi", name_vi: "Hà Nội", name_en: "Hanoi", active: false, coverage: [{ store_id: 1, active: true, service_days: [0], lead_days: 2 }] };
  let tariffReads = 0;
  await page.route("**/api/**", (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/me") return route.fulfill({ json: { role: "staff", email: "staff@example.test" } });
    if (path === "/api/stores") return route.fulfill({ json: [store] });
    if (path === "/api/admin/zones") return route.fulfill({ json: { items: [zone], has_next: false } });
    if (path === "/api/zones/ha-noi/weight-bands") return ++tariffReads === 1
      ? route.fulfill({ status: 503, json: {} })
      : route.fulfill({ json: [{ max_weight_grams: 1000, fee_vnd: 0 }] });
    return route.fulfill({ status: 404, json: {} });
  });
  await page.goto("/admin/delivery-areas");
  await page.getByRole("button", { name: "Mở Hà Nội" }).press("Enter");
  await expect(page.getByText("Không giao hàng", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: /Lưu khu vực|Thêm phạm vi/ })).toHaveCount(0);
  await page.getByRole("link", { name: "Xem biểu phí" }).press("Enter");
  await expect(page.getByRole("alert")).toHaveText("Không tải được biểu phí");
  await page.getByRole("button", { name: "Thử lại" }).press("Enter");
  await expect(page.getByText("1–1.000 g")).toBeVisible();
  await expect(page.getByRole("button", { name: /Thêm khoảng phí|Sửa khoảng/ })).toHaveCount(0);
});
