import { expect, test, type Locator, type Page } from "@playwright/test";

/** Fails when the focus is on nothing, out of sight, covered, or not marked. */
async function seen(page: Page) {
  await expect.poll(() => page.evaluate(() => {
    const focused = document.activeElement;
    if (!focused || focused === document.body) return "the focus is lost";
    // A drawn choice hides its radio button and marks the label; a button on the wheel marks its name.
    const parts = [focused, focused.closest("label"), focused.nextElementSibling, focused.parentElement, focused.lastElementChild].filter((part) => part !== null);
    const marked = parts.find((part) => {
      const { outlineStyle, outlineWidth, opacity } = getComputedStyle(part);
      return outlineStyle !== "none" && parseFloat(outlineWidth) > 0 && opacity !== "0";
    });
    const { left, right, top, bottom } = (marked ?? focused).getBoundingClientRect();
    const inside = right > 0 && left < innerWidth && bottom > 0 && top < innerHeight;
    const x = (Math.max(left, 0) + Math.min(right, innerWidth)) / 2;
    const y = (Math.max(top, 0) + Math.min(bottom, innerHeight)) / 2;
    const over = document.elementFromPoint(x, y);
    const covered = !over || !parts.some((part) => part.contains(over) || over.contains(part));
    const name = `${focused.tagName} ${focused.getAttribute("aria-label") ?? focused.textContent?.trim().slice(0, 40)}`;
    return marked && inside && !covered ? "" : `${name}: marked ${!!marked}, inside ${inside}, covered ${covered}`;
  }), { message: "the focused control can be seen" }).toBe("");
}

async function tabTo(page: Page, target: Locator, key = "Tab", most = 90) {
  await expect(target).toBeVisible();
  for (let press = 0; press < most; press += 1) {
    if (await target.evaluate((element) => element === document.activeElement)) return;
    await page.keyboard.press(key);
    await seen(page);
  }
  throw new Error(`${target} was not reached with ${most} presses of ${key}`);
}

async function press(page: Page, target: Locator, most?: number) {
  await tabTo(page, target, "Tab", most);
  await page.keyboard.press("Enter");
}

/** The arrow keys move through a group of choices or a closed list. */
async function arrowTo(page: Page, reached: () => Promise<boolean>) {
  for (let move = 0; move < 12; move += 1) {
    if (await reached()) return;
    await page.keyboard.press("ArrowDown");
  }
  expect(await reached()).toBe(true);
}

async function type(page: Page, name: string, value: string) {
  await tabTo(page, page.getByRole("textbox", { name, exact: true }));
  await page.keyboard.press("ControlOrMeta+A");
  await page.keyboard.type(value);
}

async function choosePlace(page: Page, name: string, typed: string, chosen: string) {
  const field = page.getByRole("combobox", { name });
  await tabTo(page, field);
  await page.keyboard.type(typed);
  await expect(page.getByRole("option", { name: chosen, exact: true })).toBeVisible();
  await page.keyboard.press("Enter");
  await expect(field).toHaveValue(chosen);
  await expect(field).toBeFocused();
}

for (const colorScheme of ["light", "dark"] as const) test(`a bike is bought with the keyboard alone in ${colorScheme} mode`, async ({ page, isMobile }) => {
  test.slow();
  await page.emulateMedia({ reducedMotion: "reduce", colorScheme });
  await page.goto("/");
  const main = page.getByRole("main");
  await press(page, main.getByRole("link", { name: "Xem xe đạp", exact: true }).first());
  await expect(page).toHaveURL(/\/bikes$/);
  await expect(main).toBeFocused();
  await expect(main.locator(".shop-tile").first()).toBeVisible();

  // Each tile of the list has a link, a heart and a comparison.
  await press(page, main.locator('.shop-tile[href="/bikes/trek-marlin-6-gen-3"]'), 130);
  await expect(page).toHaveURL(/\/bikes\/trek-marlin-6-gen-3/);
  await expect(main).toBeFocused();
  const colours = main.locator('input[name="product-finish"]');
  const purple = colours.and(main.getByRole("radio", { name: "Tím", exact: true }));
  await expect(purple).toHaveValue("Purple");
  await expect(colours.and(main.getByRole("radio", { name: "Xanh lá", exact: true }))).toHaveValue("Green");
  await tabTo(page, colours.and(page.locator(":checked")));
  await arrowTo(page, () => purple.isChecked());
  await seen(page);
  const sizes = main.locator('input[name="product-size"]');
  await tabTo(page, sizes.and(page.locator(":checked")));
  await arrowTo(page, () => sizes.and(page.locator('[value="L"]')).isChecked());
  await seen(page);
  await press(page, page.getByRole("button", { name: "Thêm vào giỏ", exact: true }));
  await expect(page.getByText("Đã thêm vào giỏ hàng.")).toBeVisible();
  await seen(page);

  // The bag stands in the header, before the page.
  const bag = page.getByRole("button", { name: "Giỏ hàng (1)" });
  await tabTo(page, bag, "Shift+Tab");
  await page.keyboard.press("Enter");
  await press(page, page.getByRole("dialog").getByRole("link", { name: "Xem giỏ hàng" }));
  await expect(page).toHaveURL(/\/cart$/);
  // The closed cart panel gives the focus back to its button.
  await expect(bag).toBeFocused();
  await seen(page);
  await expect(main).toContainText("Tím");
  await expect(main).toContainText("Cỡ L");
  await press(page, main.getByRole("link", { name: "Thanh toán" }));
  await expect(page).toHaveURL(/\/checkout$/);
  await expect(main).toBeFocused();
  const email = `cash-keyboard-${isMobile ? "phone" : "desktop"}@example.test`;
  const fulfilment = page.getByRole("heading", { name: "Nhận hàng", exact: true });
  const contact = async () => {
    await type(page, "Họ và tên", "Keyboard Buyer");
    await type(page, "Email", email);
    await type(page, "Điện thoại", `09000000${isMobile ? 1 : 2}${colorScheme === "dark" ? 3 : 4}`);
    await press(page, page.getByRole("button", { name: "Tiếp tục", exact: true }));
    await expect(fulfilment).toBeFocused();
  };
  const store = page.getByRole("combobox", { name: "Cửa hàng", exact: true });
  const check = page.getByRole("button", { name: "Kiểm tra đơn", exact: true });
  const review = page.getByRole("heading", { name: "Kiểm tra đơn", exact: true });
  const pickup = async () => {
    await tabTo(page, store);
    await arrowTo(page, async () => await store.locator("option:checked").textContent() === "Thành phố Hồ Chí Minh");
    await press(page, check);
    const times = page.getByRole("combobox", { name: "Giờ nhận hàng" });
    await expect(times).toBeFocused();
    await seen(page);
    await page.keyboard.press("ArrowDown");
    await expect(times).not.toHaveValue("");
    await press(page, check);
    await expect(review).toBeFocused();
    await seen(page);
    await expect(main).toContainText(/Trek Marlin 6 Gen 3 · 1 ×/);
  };
  await contact();
  await pickup();
  const cash = main.getByRole("radio", { name: /Trả tiền mặt tại quầy khi nhận hàng/ });
  const signIn = main.getByText(/Hãy đăng nhập nếu bạn muốn trả tiền khi nhận hàng/);
  await expect(signIn).toBeVisible();
  await expect(cash).toHaveCount(0);
  await press(page, signIn.getByRole("link", { name: "Đăng nhập" }));
  await expect(page).toHaveURL(/\/account\/login$/);
  const login = main.locator("form");
  const loginEmail = login.getByLabel("Địa chỉ email", { exact: true });
  const password = login.getByLabel("Mật khẩu", { exact: true });
  await tabTo(page, loginEmail);
  await page.keyboard.type(email);
  await tabTo(page, password);
  await page.keyboard.type("aftercare-fixture");
  await press(page, login.getByRole("button", { name: "Đăng nhập" }));
  await expect(page).toHaveURL(/\/checkout$/);
  await contact();

  const way = page.getByRole("combobox", { name: "Cách nhận hàng" });
  await tabTo(page, way);
  await arrowTo(page, async () => await way.inputValue() === "delivery");
  await choosePlace(page, "Tỉnh hoặc thành phố", "da nang", "Thành phố Đà Nẵng");
  await choosePlace(page, "Phường, xã hoặc đặc khu", "hai chau", "Phường Hải Châu");
  await type(page, "Số nhà, tên đường", "12 Lê Lợi");
  await press(page, check);
  await expect(review).toBeFocused();
  await seen(page);
  await expect(main.getByText(/350\.000/)).toBeVisible();
  await press(page, main.getByRole("button", { name: "Quay lại", exact: true }));
  await expect(fulfilment).toBeFocused();
  await tabTo(page, way);
  await page.keyboard.press("ArrowUp");
  await expect(way).toHaveValue("pickup");
  await pickup();

  await expect(cash).toBeVisible();
  await tabTo(page, main.getByRole("radio", { checked: true }));
  await page.keyboard.press("ArrowUp");
  await expect(cash).toBeChecked();
  await expect(cash).toBeFocused();
  await seen(page);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await press(page, main.getByRole("button", { name: "Đặt hàng, trả tiền khi nhận" }));
  await expect(page).toHaveURL(/\/orders\/[^/]+\/result$/);
  await expect(main.getByRole("heading", { level: 1 })).toBeFocused();
  await seen(page);
  await expect(main.getByText(/Chưa thanh toán\. Hãy trả .* tiền mặt khi nhận hàng\./)).toContainText(/Trả tại quầy của cửa hàng nhận hàng/);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await press(page, main.getByRole("link", { name: "Xem đơn hàng", exact: true }));
  await expect(page).toHaveURL(/\/orders\/[^/]+$/);
  await expect(main.getByRole("heading", { name: /^Đơn hàng [A-Z0-9]{8}$/ })).toBeFocused();
  await seen(page);
  const item = main.locator(".order-item").filter({ has: page.getByRole("link", { name: "Trek Marlin 6 Gen 3", exact: true }) });
  await expect(item.getByText("Số lượng 1", { exact: true })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});
