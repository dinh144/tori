import { AxeBuilder } from "@axe-core/playwright";
import { expect, test, type Locator, type Page } from "@playwright/test";

// 1440 x 900 at 200 percent zoom.
const zoomed = { width: 720, height: 450 };

async function addToCart(page: Page, sku: string) {
  const { checkout_id, revision } = await (await page.request.get("/api/cart")).json();
  const line = await page.request.put(`/api/cart/lines/${sku}`, {
    headers: { Origin: new URL(page.url()).origin }, data: { checkout_id, revision, quantity: 1 },
  });
  expect(line.ok(), await line.text()).toBe(true);
}

/** What lies over the middle or the ends of a control. */
const covers = (control: Locator) => control.evaluate((element) => {
  const { left, top, width, height } = element.getBoundingClientRect();
  return [.02, .5, .98].flatMap((part) => {
    const over = document.elementFromPoint(left + width * part, top + height / 2);
    return over && (element.contains(over) || over.contains(element)) ? [] : [over?.outerHTML.slice(0, 80) ?? "outside the window"];
  });
});

for (const [path, name] of [["/cart", "Wahoo RPM Cadence Sensor"], ["/bikes", "Xe của tôi"]] as const) {
  test(`a link reached with Tab on ${path} at 200 percent zoom lies under no fixed button`, async ({ page }) => {
    await page.setViewportSize(zoomed);
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.goto("/");
    if (path === "/cart") await addToCart(page, "TORI-WAHOO-RPM-CADENCE-SENSOR-1");
    await page.goto(path);
    await expect(page.locator(path === "/cart" ? ".cart-line" : ".shop-tile").first()).toBeVisible();
    // Filters that arrive late move the page under a link that has the focus already.
    await page.waitForLoadState("networkidle");
    const link = page.locator("#root").getByRole("link", { name, exact: true }).last();
    for (let press = 0; press < 120 && !await link.evaluate((element) => element === document.activeElement); press += 1) await page.keyboard.press("Tab");
    await expect(link).toBeFocused();
    await expect.poll(() => covers(link)).toEqual([]);
  });
}

test("Tab keeps the cart drawer quantity controls visible in a short viewport", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 203 });
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/cart");
  await addToCart(page, "TORI-WAHOO-RPM-CADENCE-SENSOR-1");
  await page.reload();
  const trigger = page.getByRole("button", { name: "Giỏ hàng (1)", exact: true });
  await expect(trigger).toBeVisible();
  for (let press = 0; press < 30 && !await trigger.evaluate((element) => element === document.activeElement); press += 1) await page.keyboard.press("Tab");
  await expect(trigger).toBeFocused();
  await page.keyboard.press("Enter");
  const drawer = page.getByRole("dialog");
  await expect(drawer.getByRole("link", { name: "Wahoo RPM Cadence Sensor" })).toBeVisible();
  for (const [role, name] of [["button", /^Đóng$/], ["link", /^Wahoo RPM Cadence Sensor$/], ["button", /^Giảm số lượng:/], ["button", /^Tăng số lượng:/], ["button", /^Xóa:/]] as const) {
    await page.keyboard.press("Tab");
    const control = drawer.getByRole(role, { name });
    await expect(control).toBeFocused();
    await expect.poll(() => control.evaluate((element) => {
      const { left, width, top, bottom } = element.getBoundingClientRect();
      return [top + 2, bottom - 2].every((y) => element.contains(document.elementFromPoint(left + width / 2, y)));
    })).toBe(true);
  }
});

test("the bikes of the wheel sizes stand below the size buttons on a small window", async ({ page }) => {
  await page.setViewportSize(zoomed);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/");
  const picks = page.getByRole("group", { name: "Cỡ bánh" }).getByRole("button");
  await expect(picks.first()).toBeVisible();
  for (const pick of await picks.all()) {
    await pick.click();
    const bike = (await page.locator('.scale-bike[data-on="true"]').boundingBox())!;
    const buttons = (await pick.boundingBox())!;
    expect.soft(bike.y, (await pick.textContent())!).toBeGreaterThanOrEqual(buttons.y + buttons.height);
  }
});

test("the review of an order names the size and colour of each bike", async ({ page }) => {
  await page.goto("/");
  await addToCart(page, "TORI-TREK-MARLIN-6-GEN-3-4");
  await page.goto("/checkout");
  await page.getByRole("textbox", { name: "Họ và tên" }).fill("Walk Buyer");
  await page.getByRole("textbox", { name: "Email" }).fill("walk-buyer@example.test");
  await page.getByRole("textbox", { name: "Điện thoại" }).fill("0900000088");
  await page.getByRole("button", { name: "Tiếp tục", exact: true }).click();
  await page.getByRole("combobox", { name: "Cửa hàng", exact: true }).selectOption({ label: "Thành phố Hồ Chí Minh" });
  await page.getByRole("button", { name: "Kiểm tra đơn", exact: true }).click();
  await page.getByRole("combobox", { name: "Giờ nhận hàng" }).selectOption({ index: 1 });
  await page.getByRole("button", { name: "Kiểm tra đơn", exact: true }).click();
  await expect(page.locator(".checkout-review .cart-lines li")).toHaveText(/^Trek Marlin 6 Gen 3 · 1 × .* · Cỡ S, Đỏ dung nham$/);
});

for (const colorScheme of ["light", "dark"] as const) {
  test(`a switch that is off can be seen, ${colorScheme}`, async ({ page }) => {
    await page.emulateMedia({ colorScheme });
    await page.goto("/compare?bike=trek-marlin-6-gen-3&bike=giant-talon-1");
    const track = page.locator("main .astryx-switch").first();
    await expect(track).toBeVisible();
    // Edge of the track against the page, 3:1 as WCAG 1.4.11 asks.
    const contrast = await track.evaluate((element) => {
      const light = (color: string) => {
        const [r, g, b] = color.match(/[\d.]+/g)!.slice(0, 3).map((part) => Number(part) / 255).map((part) => part <= .04045 ? part / 12.92 : ((part + .055) / 1.055) ** 2.4);
        return .2126 * r + .7152 * g + .0722 * b + .05;
      };
      const edge = getComputedStyle(element).boxShadow.match(/rgba?\([^)]*\)/)?.[0];
      if (!edge) return 0;
      const pair = [light(edge), light(getComputedStyle(document.body).backgroundColor)].sort((a, b) => a - b);
      return pair[1] / pair[0];
    });
    expect(contrast).toBeGreaterThanOrEqual(3);
  });
}

test("the page keeps one banner while the chat is open", async ({ page }) => {
  await page.goto("/bikes/trek-marlin-6-gen-3");
  await page.locator(".chat-open").click();
  await expect(page.locator(".chat-panel")).toBeVisible();
  const { violations } = await new AxeBuilder({ page }).withRules(["landmark-no-duplicate-banner", "landmark-unique"]).analyze();
  expect(violations.map(({ id }) => id)).toEqual([]);
});
