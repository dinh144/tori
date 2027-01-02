import { readFile } from "node:fs/promises";
import { expect, test } from "@playwright/test";
import { painted } from "./painted";

for (const locale of ["vi", "en"] as const) {
  test(`exports stock, explains bad rows and imports the corrected file in ${locale}`, async ({ page, baseURL }, info) => {
    const vi = locale === "vi";
    await page.addInitScript((language) => localStorage.setItem("tori-locale", language), locale);
    await page.emulateMedia({ colorScheme: vi ? "light" : "dark", reducedMotion: "reduce" });
    const login = await page.request.post("/api/auth/login", {
      headers: { origin: baseURL! }, data: { email: "delivery-admin@example.test", password: "aftercare-fixture" },
    });
    expect(login.ok(), await login.text()).toBe(true);
    await page.goto("/admin/csv");
    await expect(page.getByRole("heading", { name: vi ? "Dữ liệu CSV" : "CSV data" })).toBeVisible();
    await page.getByLabel(vi ? "Dữ liệu cần xuất" : "Data to export").selectOption("stock");
    const link = page.getByRole("link", { name: vi ? "Tải CSV: Tồn kho" : "Download CSV: Stock" });
    async function exported() {
      const download = page.waitForEvent("download");
      await link.press("Enter");
      const file = await download;
      expect(file.suggestedFilename()).toBe("tori-stock.csv");
      const content = await readFile(await file.path(), "utf8");
      expect(content.startsWith("\ufeffstore,sku,lot,on_hand,revision,held\r\n")).toBe(true);
      // The last store's last item: no other test counts it.
      return content.trimEnd().split("\r\n").at(-1)!.split(",");
    }
    const [store, sku, lot, count, revision, held] = await exported();
    const upload = page.getByLabel(vi ? "Tệp CSV" : "CSV file");
    const preview = page.getByRole("button", { name: vi ? "Xem trước" : "Preview" });
    const apply = page.getByRole("button", { name: vi ? "Lưu toàn bộ thay đổi" : "Apply all changes" });
    const next = String(Number(count) + 1);
    const good = [store, sku, lot, next, revision, held].join(",");
    const choose = (...lines: string[]) => upload.setInputFiles({
      name: "stock.csv", mimeType: "text/csv", buffer: Buffer.from(["store,sku,lot,on_hand,revision,held", ...lines].join("\r\n")),
    });
    async function check(name: string) {
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
      if (process.env.TORI_SCREEN_DIR) {
        await painted(page);
        await page.screenshot({ path: `${process.env.TORI_SCREEN_DIR}/${name}-${locale}-${info.project.name}.png`, fullPage: true });
      }
    }

    await choose(good, [store, "no-such-sku", lot, "1", "1", "0"].join(","), [store, sku, lot, "many", revision, held].join(","));
    await preview.press("Enter");
    await expect(page.getByText(vi ? "Dòng 3: SKU không tồn tại." : "Row 3: The SKU does not exist.")).toBeVisible();
    await expect(page.getByText(vi ? /Dòng 4: Số lượng/ : /Row 4: Invalid count/)).toBeVisible();
    await expect(apply).toHaveCount(0);
    await check("csv-errors");

    await choose(good);
    await preview.press("Enter");
    await expect(page.getByText(`${count} → ${next}`)).toBeVisible();
    await check("csv-preview");
    // A preview alone writes nothing.
    expect((await exported())[3]).toBe(count);
    await apply.press("Enter");
    await expect(page.getByRole("region", { name: vi ? "Thông báo" : "Notifications" }).getByText(vi ? "Đã lưu 1 thay đổi." : "Saved 1 changes.")).toBeVisible();
    expect((await exported())[3]).toBe(next);

    await preview.press("Enter");
    await expect(page.getByText(vi ? "Dòng 2: Dữ liệu đã thay đổi. Hãy xuất tệp mới." : "Row 2: This item changed. Export a new file.")).toBeVisible();
  });
}

for (const locale of ["vi", "en"]) test(`a file with wrong columns is told the expected and the missing ones in ${locale}`, async ({ page }) => {
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
  await page.route("**/api/admin/desk-stores", (route) => route.fulfill({ json: [] }));
  await page.route("**/api/admin/csv/import/stock/preview", (route) => route.fulfill({ json: { rows: 0, changes: [], fingerprint: null,
    errors: [{ row: 1, code: "invalid_columns", expected: ["store", "sku", "lot", "on_hand", "revision"], missing: ["store", "lot"] }] } }));
  await page.goto("/admin/csv");
  await page.getByLabel(locale === "vi" ? "Tệp CSV" : "CSV file").setInputFiles({ name: "stock.csv", mimeType: "text/csv", buffer: Buffer.from("sku,on_hand,revision") });
  await page.getByRole("button", { name: locale === "vi" ? "Xem trước" : "Preview" }).click();
  await expect(page.getByText(locale === "vi" ? "Cần đúng các cột: store, sku, lot, on_hand, revision. Còn thiếu: store, lot." : "Expected columns: store, sku, lot, on_hand, revision. Missing: store, lot.")).toBeVisible();
});
