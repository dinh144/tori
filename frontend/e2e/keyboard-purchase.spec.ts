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

test("a bike is found, chosen and brought to the review with the keyboard alone", async ({ page }) => {
  test.slow();
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");
  const main = page.getByRole("main");
  await press(page, main.getByRole("link", { name: "Xem xe", exact: true }).first());
  await expect(page).toHaveURL(/\/bikes$/);
  await expect(main).toBeFocused();
  await expect(main.locator(".shop-tile").first()).toBeVisible();

  // Each tile of the list has a link, a heart and a comparison.
  await press(page, main.locator('.shop-tile[href="/bikes/trek-marlin-6-gen-3"]'), 130);
  await expect(page).toHaveURL(/\/bikes\/trek-marlin-6-gen-3/);
  await expect(main).toBeFocused();
  const colours = main.locator('input[name="product-finish"]');
  await tabTo(page, colours.and(page.locator(":checked")));
  await arrowTo(page, () => colours.and(page.locator('[value="Purple"]')).isChecked());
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
  await expect(main).toContainText("Purple");
  await expect(main).toContainText("Cỡ L");
  await press(page, main.getByRole("link", { name: "Thanh toán" }));
  await expect(page).toHaveURL(/\/checkout$/);
  await expect(main).toBeFocused();
  await type(page, "Họ và tên", "Keyboard Buyer");
  await type(page, "Email", "keyboard-buyer@example.test");
  await type(page, "Điện thoại", "0900000000");
  await press(page, page.getByRole("button", { name: "Tiếp tục", exact: true }));
  await expect(page.getByRole("heading", { name: "Nhận hàng", exact: true })).toBeFocused();

  // Pickup: the times come after the first press of the button, above it.
  const store = page.getByRole("combobox", { name: "Cửa hàng", exact: true });
  await tabTo(page, store);
  await arrowTo(page, async () => await store.locator("option:checked").textContent() === "Thành phố Hồ Chí Minh");
  const check = page.getByRole("button", { name: "Kiểm tra đơn", exact: true });
  await press(page, check);
  const times = page.getByRole("combobox", { name: "Giờ nhận hàng" });
  await expect(times).toBeFocused();
  await seen(page);
  await page.keyboard.press("ArrowDown");
  await expect(times).not.toHaveValue("");
  await press(page, check);
  const review = page.getByRole("heading", { name: "Kiểm tra đơn", exact: true });
  await expect(review).toBeFocused();
  await seen(page);
  await expect(main).toContainText(/Trek Marlin 6 Gen 3 · 1 ×/);

  // Delivery, from the same review.
  await press(page, main.getByRole("button", { name: "Quay lại", exact: true }));
  await expect(page.getByRole("heading", { name: "Nhận hàng", exact: true })).toBeFocused();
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
  await page.keyboard.press("Tab");
  await seen(page);
});
