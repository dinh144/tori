import { expect, test, type Page } from "@playwright/test";

async function addSensor(page: Page) {
  await page.goto("/gear/wahoo-rpm-cadence-sensor");
  await page.getByRole("button", { name: "Thêm vào giỏ (không lắp đặt)" }).click();
  await expect(page.getByText("Đã thêm vào giỏ hàng.")).toBeVisible();
}

test("a new page starts at its content, from a card and from the footer", async ({ page }) => {
  await page.goto("/bikes");
  await page.locator(".shop-tile").first().press("Enter");
  await expect(page).toHaveURL(/\/bikes\/./);
  await expect(page.getByRole("main")).toBeFocused();
  await page.getByRole("contentinfo").getByRole("link", { name: "Quyền riêng tư" }).press("Enter");
  await expect(page).toHaveURL("/privacy");
  await expect(page.getByRole("main")).toBeFocused();
});

test("a filter that only changes the address keeps the focus", async ({ page }) => {
  await page.goto("/riding-gear");
  const store = page.getByRole("button", { name: "Hà Nội", exact: true });
  await expect(store.or(page.getByRole("button", { name: "Bộ lọc" })).first()).toBeVisible();
  if (!await store.isVisible()) await page.getByRole("button", { name: "Bộ lọc" }).click();
  await store.press("Enter");
  await expect(page).toHaveURL(/\?/);
  await expect(store).toBeFocused();
});

test("removing the last item from the cart keeps the focus in the cart", async ({ page }) => {
  await addSensor(page);
  await page.goto("/cart");
  await page.getByRole("button", { name: /^Xóa: / }).press("Enter");
  await expect(page.getByText("Giỏ hàng đang trống.")).toBeVisible();
  await expect(page.locator(".cart-page")).toBeFocused();
});

test("opening the 3D model keeps the focus at the photos", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/gear/fizik-kudo-mips");
  await page.getByRole("button", { name: "Mở mô hình 3D" }).press("Enter");
  await expect(page.getByRole("region", { name: "Hình ảnh sản phẩm" })).toBeFocused();
});

test("the pickup times that appear in the checkout get the focus", async ({ page }) => {
  await addSensor(page);
  await page.goto("/checkout");
  await page.getByLabel("Họ và tên").fill("Axe Buyer");
  await page.getByLabel("Email").fill("axe-buyer@example.test");
  await page.getByLabel("Điện thoại").fill("0900000000");
  await page.getByRole("button", { name: "Tiếp tục" }).press("Enter");
  await page.getByRole("combobox", { name: "Cửa hàng" }).selectOption({ label: "Thành phố Hồ Chí Minh" });
  await page.getByRole("button", { name: "Kiểm tra đơn" }).press("Enter");
  await expect(page.getByRole("combobox", { name: "Giờ nhận hàng" })).toBeFocused();
});
