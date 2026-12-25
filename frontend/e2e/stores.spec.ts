import { expect, test } from "@playwright/test";

for (const colorScheme of ["light", "dark"] as const) {
  test.describe(colorScheme, () => {
    test.use({ colorScheme, reducedMotion: "reduce" });

    test("opens the selected home city and follows the workshop link", async ({ page }) => {
      for (const [city, store] of [["Hà Nội", "Hà Nội"], ["TP. Hồ Chí Minh", "Thành phố Hồ Chí Minh"]]) {
        await page.goto("/");
        await page.getByRole("link", { name: `${city} Thử xe và nhận xe` }).click();
        await expect(page.getByRole("tab", { name: store, exact: true })).toHaveAttribute("aria-selected", "true");
        await expect(page.getByText("Đây là cửa hàng mô phỏng cho đồ án môn học, các địa điểm chỉ mang tính gần đúng.")).toBeVisible();
      }
      await page.getByRole("link", { name: "Đặt lịch xưởng" }).click();
      await expect(page.getByRole("heading", { name: "Xưởng xe", exact: true })).toBeVisible();
    });

    test("reads scoped stock by keyboard and polls until the stream reconnects", async ({ page }) => {
      const stream = "**/api/stock/events?*";
      const snapshot = "**/api/stock?*";
      const item = page.getByRole("listitem").filter({ hasText: "TORI-GIANT-ESCAPE-DISC-2-3" });
      await page.route(stream, (route) => route.abort());
      await page.goto("/stores?sku=TORI-GIANT-ESCAPE-DISC-2-3");
      await expect(item).toBeVisible();
      const hanoi = page.getByRole("tab", { name: "Hà Nội", exact: true });
      await hanoi.focus();
      await page.keyboard.press("Enter");
      await expect(hanoi).toHaveAttribute("aria-selected", "true");
      await expect(item).toBeVisible();
      await expect(page.getByRole("link", { name: "Đặt lịch xưởng" })).toHaveAttribute("href", "/workshop");
      await expect(page.getByRole("link", { name: "Chọn lịch nhận khi thanh toán" })).toHaveAttribute("href", "/checkout");
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);

      await page.route(snapshot, (route) => route.abort());
      await expect(page.getByRole("status")).toContainText("Tồn kho chưa xác nhận", { timeout: 10000 });
      await expect(item).toHaveCount(0);

      await page.unroute(stream);
      await expect(page.getByRole("status")).toContainText("Tồn kho đã xác nhận", { timeout: 10000 });
      await expect(item).toBeVisible();
    });
  });
}

test("the stock list groups sizes and colours under their product, in words and in pages", async ({ page }) => {
  await page.goto("/stores");
  const stock = page.getByRole("region", { name: "Thành phố Hồ Chí Minh" });
  const products = stock.getByRole("heading").filter({ has: page.getByRole("button") });
  await expect(products.first()).toBeVisible();
  expect(await products.count()).toBe(20);
  expect(await page.evaluate(() => document.documentElement.scrollHeight)).toBeLessThan(3500);
  const bell = stock.getByRole("button", { name: /^Bell Sidetrack II/ });
  await expect(bell).toHaveAttribute("aria-expanded", "false");
  await bell.focus();
  await page.keyboard.press("Enter");
  const versions = stock.getByRole("listitem");
  await expect(versions.first()).toContainText(/^Một cỡ, \S.* · \d+ sản phẩm/);
  await expect(versions.filter({ hasText: "TORI-BELL-SIDETRACK-2-1" })).toHaveCount(1);
  await stock.getByRole("button", { name: "Trang sau" }).click();
  await expect(bell).toHaveCount(0);
  await expect(stock.getByRole("heading", { name: "Tồn kho có thể bán" })).toBeFocused();
  await expect(stock.getByRole("button", { name: "Trang trước" })).toBeEnabled();
});
