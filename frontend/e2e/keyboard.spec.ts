import { expect, test, type Page } from "@playwright/test";

async function signIn(page: Page, origin: string, email: string) {
  const login = await page.request.post("/api/auth/login", { headers: { origin }, data: { email, password: "aftercare-fixture" } });
  expect(login.status(), await login.text()).toBe(200);
}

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

test("a filter that is removed or cleared keeps the focus beside the list, on a phone in its sheet", async ({ page, isMobile }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/search?q=giant&colour=black&brand=Giant");
  await page.getByRole("button", { name: "Bỏ lọc: Hãng Giant" }).press("Enter");
  await expect(page).toHaveURL(/q=giant&colour=black$/);
  await expect(page.locator(".list-state")).toBeFocused();
  if (!isMobile) return;
  await page.getByRole("button", { name: /^Bộ lọc/ }).press("Enter");
  const sheet = page.getByRole("dialog", { name: "Bộ lọc" });
  await expect(sheet.getByRole("combobox", { name: "Màu" })).toBeVisible();
  await sheet.getByRole("button", { name: "Xóa bộ lọc" }).press("Enter");
  await expect(page).toHaveURL(/\/search\?q=giant$/);
  await expect.poll(() => sheet.evaluate((dialog) => dialog.contains(document.activeElement))).toBe(true);
  await page.keyboard.press("Escape");
  await expect(page.getByRole("button", { name: /^Bộ lọc/ })).toBeFocused();
});

test("on a slow device the closed cart panel gives the focus back to its button, not to the new page", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await addSensor(page);
  const bag = page.getByRole("button", { name: "Giỏ hàng (1)" });
  await bag.press("Enter");
  const link = page.getByRole("dialog").getByRole("link", { name: "Xem giỏ hàng" });
  await expect(link).toBeVisible();
  // The panel is then gone before the cart page is drawn.
  const browser = await page.context().newCDPSession(page);
  await browser.send("Emulation.setCPUThrottlingRate", { rate: 20 });
  await link.press("Enter");
  // The page is drawn as late as this slowdown makes it: wait for the page itself, not for the 5 seconds of an expect.
  await page.locator(".cart-page").waitFor();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(bag).toBeFocused();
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

test("the staff desk: a way past the menu, a switch that keeps the focus, and the last controls in view", async ({ page, baseURL, isMobile }) => {
  await signIn(page, baseURL!, "delivery-admin@example.test");
  await page.goto("/admin/assistant");
  const pause = page.getByRole("switch", { name: "Cho phép trợ lý AI" });
  await expect(pause).toBeVisible();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Tới nội dung" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("main")).toBeFocused();
  await pause.press("Space");
  await expect(pause).toHaveAttribute("aria-checked", "false");
  await expect(pause).toBeFocused();
  await pause.press("Space");
  await expect(pause).toHaveAttribute("aria-checked", "true");
  if (isMobile) return;
  // The sticky menu used to lie over the end of the page, and the end of the menu must stay in reach too.
  for (const last of [
    page.getByRole("main").locator("a[href], button:enabled, input:enabled, select:enabled, textarea:enabled").last(),
    page.getByRole("navigation", { name: "Quản trị" }).getByRole("link", { name: "Cửa hàng ↗" }),
  ]) {
    await last.focus();
    await expect(last).toBeFocused();
    await expect.poll(() => last.evaluate((control) => {
      const { x, y, width, height } = control.getBoundingClientRect();
      return control.contains(document.elementFromPoint(x + width / 2, y + height / 2));
    })).toBe(true);
  }
});

test("the staff menu keeps the focus after a page is chosen", async ({ page, baseURL, isMobile }) => {
  await signIn(page, baseURL!, "delivery-admin@example.test");
  await page.goto("/admin/assistant");
  await expect(page.getByRole("switch", { name: "Cho phép trợ lý AI" })).toBeVisible();
  const menu = page.getByRole("button", { name: "Mở menu" });
  if (isMobile) await menu.press("Enter");
  const link = (isMobile ? page.getByRole("dialog") : page.getByRole("complementary")).getByRole("link", { name: "Nhật ký thay đổi" });
  await link.press("Enter");
  await expect(page).toHaveURL("/admin/audit");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(isMobile ? menu : link).toBeFocused();
});

test("the phone menu closes when Back opens another page", async ({ page, isMobile }) => {
  test.skip(!isMobile, "Only a phone has the menu");
  await page.goto("/stores");
  await page.getByRole("contentinfo").getByRole("link", { name: "Bình chọn" }).click();
  await expect(page).toHaveURL(/\/launch$/);
  const menu = page.getByRole("button", { name: "Mở menu" });
  await menu.click();
  await expect(menu).toHaveAttribute("aria-expanded", "true");
  await page.goBack();
  await expect(page).toHaveURL(/\/stores$/);
  await expect(menu).toHaveAttribute("aria-expanded", "false");
  await expect(menu).toBeFocused();
});
