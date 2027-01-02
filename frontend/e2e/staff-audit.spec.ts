import { expect, test, type Page } from "@playwright/test";
import { join } from "node:path";
import { painted } from "./painted";

/** A narrow page folds the two dates away. */
async function openDates(page: Page) {
  const toggle = page.getByRole("button", { name: /^Khoảng ngày/ });
  if (await toggle.isVisible()) await toggle.press("Enter");
}

for (const [locale, known] of [["vi", "Sửa sản phẩm"], ["en", "Edit product"]] as const) test(`change log shows the raw name of an unknown action (${locale})`, async ({ page }) => {
  await page.route("**/api/stores", (route) => route.fulfill({ json: [{ id: 2, code: "HN", name_vi: "Hà Nội", name_en: "Hanoi" }] }));
  await page.addInitScript((value) => { localStorage.setItem("tori-locale", value); }, locale);
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
  const entry = { actor_id: "fc9aa5b0-6da9-4daf-8a83-56dace17bf45", actor_email: "staff@example.test", occurred_at: "2026-12-22T06:00:00Z", subject_id: null, store_id: null };
  await page.route((url) => url.pathname === "/api/admin/audit", (route) => route.fulfill({ json: { next_before: null, entries: [
    { ...entry, id: 2, action: "future.action" },
    { ...entry, id: 1, action: "product.edit" },
    { ...entry, id: 0, action: "return.rejected", store_id: 2, order_id: "fc9aa5b0-0000-4daf-8a83-56dace17bf45" },
    { ...entry, id: -1, action: "refund.paid_by_hand", refund: { amount_minor: 350_000, currency: "VND", reason: "Ref 42" } },
  ] } }));
  await page.goto("/admin/audit");
  const rows = page.getByRole("listitem").filter({ hasText: "staff@example.test" });
  await expect(rows.nth(0).getByText("future.action", { exact: true })).toBeVisible();
  await expect(rows.nth(1).getByText(known, { exact: true })).toBeVisible();
  await expect(rows.nth(2)).toContainText(locale === "vi" ? "Từ chối yêu cầu trả, đổi hàng" : "Refuse return or exchange");
  await expect(rows.nth(2)).toContainText(locale === "vi" ? "Cửa hàng: Hà Nội" : "Store: Hanoi");
  await expect(rows.nth(2).locator("time")).toHaveText(locale === "vi" ? "13:00 22 thg 12, 2026" : /^Dec 22, 2026, 1:00\sPM$/);
  await expect(rows.nth(2).getByRole("link")).toHaveAttribute("href", "/admin/orders/fc9aa5b0-0000-4daf-8a83-56dace17bf45");
  await expect(rows.nth(3)).toContainText(locale === "vi" ? "Hoàn tiền: 350.000\u00a0₫ · Ref 42" : "Refund: ₫350,000 · Ref 42");
});

test("a wrong date range is told with both dates", async ({ page }) => {
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
  await page.route((url) => url.pathname === "/api/admin/audit", (route) => route.fulfill({ json: { entries: [], next_before: null } }));
  await page.goto("/admin/audit");
  await expect(page.getByText("Không có thay đổi phù hợp.")).toBeVisible();
  await openDates(page);
  const dates = [page.getByLabel("Từ ngày (giờ Việt Nam)"), page.getByLabel("Đến ngày (giờ Việt Nam)")];
  await dates[0].fill("2026-12-22");
  await dates[1].fill("2026-12-21");
  await page.getByRole("button", { name: "Lọc" }).press("Enter");
  for (const date of dates) {
    await expect(date).toHaveAttribute("aria-invalid", "true");
    await expect(date).toHaveAccessibleDescription("Ngày kết thúc phải bằng hoặc sau ngày bắt đầu.");
  }
  await dates[1].fill("2026-12-23");
  await page.getByRole("button", { name: "Lọc" }).press("Enter");
  await expect(dates[0]).not.toHaveAttribute("aria-invalid");
});

test("change log filters and pages with the keyboard", async ({ page }, info) => {
  await page.emulateMedia({ colorScheme: "light", reducedMotion: "reduce" });
  const actor = "fc9aa5b0-6da9-4daf-8a83-56dace17bf45";
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
  await page.route((url) => url.pathname === "/api/admin/audit", (route) => {
    const params = new URL(route.request().url()).searchParams;
    if (!params.has("action")) return route.fulfill({ json: { entries: [], next_before: null } });
    expect(params.get("actor_id")).toBe(actor);
    expect(params.get("action")).toBe("product.edit");
    expect(params.get("since")).toBe("2026-12-21T17:00:00.000Z");
    const older = params.has("before");
    return route.fulfill({ json: {
      entries: [{ id: older ? 1 : 2, actor_id: actor, actor_email: "admin@example.test", action: "product.edit", occurred_at: "2026-12-22T06:00:00Z", subject_id: older ? "10" : "20", store_id: null }],
      next_before: older ? null : 2,
    } });
  });
  await page.goto("/admin/audit");
  await page.getByLabel("Mã người thực hiện").fill(actor);
  await page.getByLabel("Hành động").selectOption("product.edit");
  await openDates(page);
  await page.getByLabel("Từ ngày (giờ Việt Nam)").fill("2026-12-22");
  await page.getByRole("button", { name: "Lọc" }).press("Enter");
  await expect(page.getByText("Mã đối tượng: 20")).toBeVisible();
  await page.getByRole("button", { name: "Trang sau" }).press("Enter");
  await expect(page.getByText("Mã đối tượng: 10")).toBeVisible();
  await page.getByRole("button", { name: "Trang trước" }).press("Enter");
  await expect(page.getByText("Mã đối tượng: 20")).toBeVisible();
  const directory = process.env.TORI_ADMIN_SCREENSHOTS;
  for (const theme of ["light", "dark"]) {
    if (theme === "dark") {
      const account = page.getByRole("button", { name: info.project.name === "phone" ? /^(Mở menu|Open menu)$/ : /^(Tài khoản|Account)$/ });
      await account.click();
      await page.getByRole("button", { name: /Giao diện tối|Dark theme/ }).click();
      await page.keyboard.press("Escape");
    }
    await expect(page.locator(".admin-shell")).toHaveAttribute("data-admin-theme", theme);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(await page.evaluate(() => innerWidth));
    const file = `audit-${info.project.name}-${theme}.png`;
    await painted(page);
    await page.screenshot({ path: directory ? join(directory, file) : info.outputPath(file), fullPage: true });
  }
});

for (const [locale, field, filter] of [["vi", "Email hoặc mã người thực hiện", "Lọc"], ["en", "Actor email or ID", "Filter"]]) test(`the change log is filtered by the email it shows in ${locale}`, async ({ page }) => {
  const actor = "fc9aa5b0-6da9-4daf-8a83-56dace17bf45";
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
  const asked: string[] = [];
  await page.route((url) => url.pathname === "/api/admin/audit", (route) => {
    asked.push(new URL(route.request().url()).search);
    return route.fulfill({ json: { entries: [], next_before: null } });
  });
  await page.goto("/admin/audit");
  for (const [typed, sent] of [["staff@example.test", "?actor_email=staff%40example.test"], [actor, `?actor_id=${actor}`]]) {
    await page.getByLabel(field).fill(typed);
    await page.getByRole("button", { name: filter }).click();
    await expect.poll(() => asked.at(-1)).toBe(sent);
  }
});

for (const [locale, lines] of [
  ["vi", ["Báo giá thu cũ", /^Khoản thu cũ: không có → 2\.000\.000\s₫$/, /^Khoản thu cũ: 2\.000\.000\s₫ → 1\.500\.000\s₫$/, "Từ chối thu cũ", /^Khoản thu cũ: 1\.500\.000\s₫ → không có$/]],
  ["en", ["Quote trade-in", "Trade-in credit: none → ₫2,000,000", "Trade-in credit: ₫2,000,000 → ₫1,500,000", "Decline trade-in", "Trade-in credit: ₫1,500,000 → none"]],
] as const) test(`change log shows trade-in amounts and survives an unknown action (${locale})`, async ({ page }, info) => {
  await page.addInitScript((value) => { localStorage.setItem("tori-locale", value); }, locale);
  await page.emulateMedia({ colorScheme: "light", reducedMotion: "reduce" });
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
  const entry = { actor_id: "fc9aa5b0-6da9-4daf-8a83-56dace17bf45", actor_email: "staff@example.test", occurred_at: "2026-12-22T06:00:00Z", subject_id: "t1", store_id: 1 };
  await page.route((url) => url.pathname === "/api/admin/audit", (route) => route.fulfill({ json: { next_before: null, entries: [
    { ...entry, id: 5, action: "future.action", details: { minutes: 30 } },
    { ...entry, id: 4, action: "trade_in.decline", details: { old_vnd: 1_500_000, new_vnd: null } },
    { ...entry, id: 3, action: "trade_in.quote", details: { old_vnd: 2_000_000, new_vnd: 1_500_000 } },
    { ...entry, id: 2, action: "trade_in.quote", details: { old_vnd: null, new_vnd: 2_000_000 } },
    { ...entry, id: 1, action: "product.edit", details: null },
    // Refused before it had an amount.
    { ...entry, id: 0, action: "trade_in.decline", details: { old_vnd: null, new_vnd: null } },
  ] } }));
  await page.goto("/admin/audit");
  const rows = page.getByRole("listitem").filter({ hasText: "staff@example.test" });
  await expect(rows).toHaveCount(6);
  await expect(rows.nth(5)).not.toContainText(locale === "vi" ? "Khoản thu cũ" : "Trade-in credit");
  await expect(rows.nth(0).getByText("future.action", { exact: true })).toBeVisible();
  // Only the trade-in rows carry amounts.
  await expect(rows.getByText("→")).toHaveCount(3);
  const [quote, first, changed, decline, dropped] = lines;
  for (const [row, name, amounts] of [[1, decline, dropped], [2, quote, changed], [3, quote, first]] as const) {
    await expect(rows.nth(row).getByText(name, { exact: true })).toBeVisible();
    await expect(rows.nth(row).getByText(amounts)).toBeVisible();
  }
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(await page.evaluate(() => innerWidth));
  await painted(page);
  await page.screenshot({ path: info.outputPath(`audit-trade-in-${locale}.png`), fullPage: true });
});

for (const [locale, names, steps] of [
  ["vi", ["Không giao được kiện hàng", "Giao hàng xong"], ["Hàng đã về cửa hàng", "Khách từ chối nhận", "Không gặp khách, lần 2", "Không gặp khách, lần 1"]],
  ["en", ["Parcel not delivered", "Mark delivered"], ["Back at the store", "Refused by the customer", "Customer missed, visit 2", "Customer missed, visit 1"]],
] as const) test(`the change log names each step of a parcel that nobody took (${locale})`, async ({ page }) => {
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
  const entry = { actor_id: "fc9aa5b0-6da9-4daf-8a83-56dace17bf45", actor_email: "staff@example.test", occurred_at: "2026-12-22T06:00:00Z", subject_id: "p1", store_id: 1, action: "shipment.miss" };
  await page.route((url) => url.pathname === "/api/admin/audit", (route) => route.fulfill({ json: { next_before: null, entries: [
    { ...entry, id: 6, details: { return: 1 } },
    { ...entry, id: 5, details: { refuse: 1 } },
    { ...entry, id: 4, details: { absent: 2 } },
    // Missed first, then the customer took it after all.
    { ...entry, id: 3, action: "shipment.deliver", details: null },
    { ...entry, id: 2, details: { absent: 1 } },
    // Written by the release before, which kept no step.
    { ...entry, id: 1, details: null },
  ] } }));
  await page.goto("/admin/audit");
  const rows = page.getByRole("listitem").filter({ hasText: "staff@example.test" });
  await expect(rows).toHaveCount(6);
  for (const [row, step] of [[0, 0], [1, 1], [2, 2], [4, 3]] as const) {
    await expect(rows.nth(row).getByText(names[0], { exact: true })).toBeVisible();
    await expect(rows.nth(row).getByText(steps[step], { exact: true })).toBeVisible();
  }
  await expect(rows.nth(3).getByText(names[1], { exact: true })).toBeVisible();
  for (const row of [3, 5]) for (const step of steps) await expect(rows.nth(row).getByText(step, { exact: true })).toHaveCount(0);
});

for (const [locale, told, unnamed, older] of [
  ["vi", "đã điều chỉnh tồn kho của Xe A (A-1): số lượng từ 17 thành 15; lô L1. Lý do: Đếm lại", "đã đổi giới hạn giảm giá.", "Mục này được ghi khi nhật ký chưa lưu tên và giá trị trước, sau."],
  ["en", "adjusted the stock of Bike A (A-1): quantity from 17 to 15; lot L1. Reason: Đếm lại", "changed the discount limit.", "This entry was written without names and without the values before and after."],
] as const) test(`the change log tells who changed what, from which value to which, and why (${locale})`, async ({ page }, info) => {
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  await page.emulateMedia({ colorScheme: "light", reducedMotion: "reduce" });
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
  const entry = { actor_id: "fc9aa5b0-6da9-4daf-8a83-56dace17bf45", actor_email: "an@example.test", occurred_at: "2026-12-22T06:00:00Z", store_id: null, details: null };
  await page.route((url) => url.pathname === "/api/admin/audit", (route) => route.fulfill({ json: { next_before: null, entries: [
    { ...entry, id: 3, action: "stock.adjust", subject_id: "4711", target: { vi: "Xe A (A-1)", en: "Bike A (A-1)" }, changes: { on_hand: [17, 15], lot: ["L1"] }, reason: "Đếm lại" },
    { ...entry, id: 2, action: "order.ready", subject_id: "e0af9251-d199-4575-b2ca-59a20ae39ab2", order_id: "e0af9251-d199-4575-b2ca-59a20ae39ab2", target: null, changes: { state: ["booked", "ready_to_collect"] }, reason: null },
    { ...entry, id: 1, action: "discount.policy", subject_id: null, target: null, changes: null, reason: null },
  ] } }));
  await page.goto("/admin/audit");
  const rows = page.getByRole("listitem").filter({ hasText: "an@example.test" });
  await expect(rows.nth(0).getByText(told, { exact: true })).toBeVisible();
  // Names stand in place of the codes.
  await expect(rows.nth(0)).not.toContainText("4711");
  await expect(rows.nth(0)).not.toContainText(older);
  await expect(rows.nth(1).getByRole("link", { name: "E0AF9251", exact: true })).toBeVisible();
  await expect(rows.nth(1)).not.toContainText("e0af9251-d199");
  await expect(rows.nth(2).getByText(unnamed, { exact: true })).toBeVisible();
  await expect(rows.nth(2).getByText(older, { exact: true })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(await page.evaluate(() => innerWidth));
  await painted(page);
  await page.screenshot({ path: info.outputPath(`audit-words-${locale}.png`), fullPage: true });
});

test("a change log that fails keeps its filters and loads on a retry", async ({ page }) => {
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
  let down = true;
  await page.route((url) => url.pathname === "/api/admin/audit", (route) => {
    if (!new URL(route.request().url()).searchParams.has("actor_email")) return route.fulfill({ json: { entries: [], next_before: null } });
    return down ? route.fulfill({ status: 503, json: {} }) : route.fulfill({ json: { entries: [], next_before: null } });
  });
  await page.goto("/admin/audit");
  await page.getByLabel("Email hoặc mã người thực hiện").fill("staff@example.test");
  await page.getByRole("button", { name: "Lọc" }).click();
  await expect(page.getByRole("alert")).toContainText("Không tải được nhật ký.");
  down = false;
  await page.getByRole("button", { name: "Thử lại" }).click();
  await expect(page.getByText("Không có thay đổi phù hợp.")).toBeVisible();
  await expect(page.getByLabel("Email hoặc mã người thực hiện")).toHaveValue("staff@example.test");
});

test("a clerk who opens the change log is refused and asks for nothing", async ({ page }) => {
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "staff@example.test", role: "staff" } }));
  const asked: string[] = [];
  page.on("request", (request) => { if (new URL(request.url()).pathname === "/api/admin/audit") asked.push(request.url()); });
  await page.goto("/admin/audit");
  await expect(page.getByRole("heading", { level: 1, name: "Bạn không có quyền truy cập" })).toBeVisible();
  expect(asked).toEqual([]);
});
