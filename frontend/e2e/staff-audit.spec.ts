import { expect, test } from "@playwright/test";
import { join } from "node:path";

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
  await page.getByLabel("Từ ngày (giờ Việt Nam)").fill("2026-12-22");
  await page.getByRole("button", { name: "Lọc" }).press("Enter");
  await expect(page.getByText("Mã đối tượng: 20")).toBeVisible();
  await page.getByRole("button", { name: "Trang sau" }).press("Enter");
  await expect(page.getByText("Mã đối tượng: 10")).toBeVisible();
  await page.getByRole("button", { name: "Trang trước" }).press("Enter");
  await expect(page.getByText("Mã đối tượng: 20")).toBeVisible();
  const directory = process.env.TORI_ADMIN_SCREENSHOTS;
  for (const theme of ["light", "dark"]) {
    if (theme === "dark") await page.getByRole("button", { name: /Giao diện tối|Dark theme/ }).click();
    await expect(page.locator(".admin-shell")).toHaveAttribute("data-admin-theme", theme);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(await page.evaluate(() => innerWidth));
    const file = `audit-${info.project.name}-${theme}.png`;
    await page.screenshot({ path: directory ? join(directory, file) : info.outputPath(file), fullPage: true });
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
  ] } }));
  await page.goto("/admin/audit");
  const rows = page.getByRole("listitem").filter({ hasText: "staff@example.test" });
  await expect(rows).toHaveCount(5);
  await expect(rows.nth(0).getByText("future.action", { exact: true })).toBeVisible();
  // Only the trade-in rows carry amounts.
  await expect(rows.getByText("→")).toHaveCount(3);
  const [quote, first, changed, decline, dropped] = lines;
  for (const [row, name, amounts] of [[1, decline, dropped], [2, quote, changed], [3, quote, first]] as const) {
    await expect(rows.nth(row).getByText(name, { exact: true })).toBeVisible();
    await expect(rows.nth(row).getByText(amounts)).toBeVisible();
  }
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(await page.evaluate(() => innerWidth));
  await page.screenshot({ path: info.outputPath(`audit-trade-in-${locale}.png`), fullPage: true });
});
