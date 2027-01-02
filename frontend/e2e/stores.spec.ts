import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

const card = (page: Page, name: string) => page.getByRole("article", { name, exact: true });
const answers = (page: Page, name: string) => page.getByRole("article").filter({ has: page.getByRole("link", { name, exact: true }) }).getByRole("row");
const wide = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth);

for (const colorScheme of ["light", "dark"] as const) for (const locale of ["vi", "en"] as const) {
  test(`shows both stores with their hours, services and ways to ask, ${locale} ${colorScheme}`, async ({ page, isMobile }, info) => {
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    const vi = locale === "vi";
    await page.goto("/stores");
    if (!vi) {
      const menu = page.getByRole("button", { name: "Mở menu" });
      if (await menu.isVisible()) await menu.click();
      await page.getByRole("combobox", { name: "Ngôn ngữ" }).selectOption("en");
      const englishMenu = page.getByRole("button", { name: "Open menu", expanded: true });
      if (await englishMenu.isVisible()) await englishMenu.click();
    }
    await expect(page.getByText(vi ? "Đây là cửa hàng mô phỏng cho đồ án môn học, các địa điểm chỉ mang tính gần đúng." : "This is a simulated shop for coursework, and the places are approximate.")).toBeVisible();
    const cities = page.getByRole("group", { name: vi ? "Chọn cửa hàng" : "Choose a store" });
    await expect(cities.getByRole("button")).toHaveCount(2);
    await expect(page.locator("#store-details article")).toHaveCount(1);
    expect(await page.getByRole("searchbox").evaluate((input) => !!(input.compareDocumentPosition(document.getElementById("store-details")!) & Node.DOCUMENT_POSITION_FOLLOWING))).toBe(true);
    for (const [name, code, area] of vi
      ? [["Thành phố Hồ Chí Minh", "hcmc", "Phường Bến Thành"], ["Hà Nội", "hanoi", "Phường Hoàn Kiếm"]]
      : [["Ho Chi Minh City", "hcmc", "Phường Bến Thành"], ["Hanoi", "hanoi", "Phường Hoàn Kiếm"]]) {
      const city = cities.getByRole("button", { name: new RegExp(name) });
      await city.press("Enter");
      await expect(city).toHaveAttribute("aria-pressed", "true");
      const store = card(page, name);
      await expect(store).toContainText(area);
      await expect(store.getByRole("definition")).toHaveCount(0);
      await store.getByText(vi ? "Xem giờ cả tuần" : "View weekly hours", { exact: true }).press("Enter");
      await expect(store.getByRole("definition")).toHaveCount(7);
      await expect(store.getByRole("definition").nth(1)).toHaveText("08:00–17:00");
      for (const [link, href] of [
        [vi ? "Đặt lịch thử xe" : "Book a test ride", `/test-ride?store=${code}`], [vi ? "Đặt lịch xưởng" : "Workshop appointments", "/workshop"],
        [vi ? "Xe đạp" : "Bikes", `/bikes?store=${code}`],
      ] as const) await expect(store.getByRole("link", { name: link })).toHaveAttribute("href", href);
    }
    const shared = page.getByRole("main");
    for (const [name, href] of [[vi ? /^Nhận đơn hàng/ : /^Collect an order/, "/checkout"], [vi ? /^Thu cũ đổi mới/ : /^Trade in your bike/, "/account"], [vi ? "Trò chuyện với nhân viên" : "Chat with staff", "/support"]] as const) {
      await expect(shared.getByRole("link", { name, exact: true })).toHaveAttribute("href", href);
    }
    // Nothing of the stock is listed before somebody asks.
    await expect(page.getByRole("table")).toHaveCount(0);
    if (isMobile) expect(await page.evaluate(() => document.documentElement.scrollHeight)).toBeLessThan(3500);
    await page.getByRole("searchbox").fill("talon 1");
    await page.keyboard.press("Enter");
    await expect(answers(page, "Giant Talon 1").nth(1)).toBeVisible();
    // Both stores stand on the screen, without moving the table sideways.
    await answers(page, "Giant Talon 1").nth(1).evaluate((row) => row.scrollIntoView({ block: "center", inline: "start" }));
    for (const cell of await answers(page, "Giant Talon 1").nth(1).getByRole("cell").all()) await expect(cell).toBeInViewport({ ratio: 1 });
    await expect(page.locator("main")).not.toContainText("TORI-");
    expect(await wide(page)).toBeLessThanOrEqual(page.viewportSize()!.width);
    expect((await new AxeBuilder({ page }).include("main").analyze()).violations).toEqual([]);
    await page.screenshot({ path: info.outputPath("stores.png"), fullPage: true, animations: "disabled" });
  });
}

test("the home page opens the store that was chosen there first", async ({ page }) => {
  for (const [city, store] of [["Hà Nội", "Hà Nội"], ["TP. Hồ Chí Minh", "Thành phố Hồ Chí Minh"]]) {
    await page.goto("/");
    await page.getByRole("link", { name: `${city} Thử xe và nhận xe` }).click();
    await expect(page.getByRole("article").first()).toHaveAccessibleName(store);
  }
  await page.getByRole("button", { name: /^Hà Nội/ }).click();
  await card(page, "Hà Nội").getByRole("link", { name: "Đặt lịch xưởng" }).click();
  await expect(page.getByRole("heading", { name: "Đặt lịch xưởng", exact: true })).toBeVisible();
});

test("a store says that it is closed today and when it opens again", async ({ page }) => {
  const day = (ahead: number) => new Date(Date.now() + (7 + ahead * 24) * 3600_000).toISOString().slice(0, 10);
  await page.route("**/api/stock/stores?*", async (route) => {
    const stores = await (await route.fetch()).json() as { code: string; days: unknown[] }[];
    stores[1].days = [{ day: day(0), intervals: [] }, { day: day(1), intervals: null }, { day: day(2), intervals: [[540, 720]] }];
    await route.fulfill({ json: stores });
  });
  await page.goto("/stores");
  const city = page.getByRole("button", { name: /^Hà Nội/ });
  await expect(city).toContainText(/Đang đóng cửa, mở lại 09:00/);
  await city.click();
  await card(page, "Hà Nội").getByText("Xem giờ cả tuần").click();
  await expect(card(page, "Hà Nội").getByRole("definition")).toHaveText(["Đóng cửa", "Chưa có lịch", "09:00–12:00"]);
  await expect(card(page, "Hà Nội")).toContainText("Hôm nay Đóng cửa");
});

test("finds a bike by name and size, in words for each store", async ({ page }) => {
  await page.route("**/api/stock/search?*", async (route) => {
    const answer = await (await route.fetch()).json() as { products: { sizes: { stores: Record<string, string> }[] }[] };
    if (answer.products[0]) answer.products[0].sizes[0].stores = { hcmc: "few", hanoi: "none" };
    await route.fulfill({ json: answer });
  });
  await page.goto("/stores");
  await page.getByRole("searchbox", { name: "Tên xe hoặc phụ kiện" }).fill("talon 1");
  await page.getByRole("button", { name: "Kiểm tra tồn kho", exact: true }).click();
  const rows = answers(page, "Giant Talon 1");
  await expect(rows.nth(2)).toBeVisible();
  await page.getByRole("combobox", { name: "Cỡ" }).selectOption({ index: 1 });
  await expect(rows).toHaveCount(2);
  await expect(rows.nth(1)).toContainText("Sắp hết");
  await expect(rows.nth(1)).toContainText("Không có");
  await expect(page).toHaveURL(/q=talon\+1&size=/);
  await page.getByRole("searchbox").fill("khong co mon nay");
  await page.keyboard.press("Enter");
  await expect(page.getByText("Không có sản phẩm phù hợp")).toBeVisible();
});

test("a product link asks for one version, drops an unconfirmed answer and recovers", async ({ page }) => {
  test.setTimeout(60_000);
  await page.goto("/stores?sku=TORI-GIANT-ESCAPE-DISC-2-3");
  const rows = answers(page, "Giant Escape Disc 2");
  await expect(rows).toHaveCount(2);
  await expect(page.locator("main")).not.toContainText("TORI-");
  await page.route("**/api/stock/search?*", (route) => route.abort());
  await expect(page.getByRole("alert")).toContainText("Chưa xác nhận được tồn kho", { timeout: 15_000 });
  await expect(rows).toHaveCount(0);
  await page.unroute("**/api/stock/search?*");
  await page.getByRole("button", { name: "Thử lại", exact: true }).click();
  await expect(rows).toHaveCount(2);
});

test("the map opens on request at the approximate place", async ({ page }, info) => {
  await page.goto("/stores");
  await page.getByRole("button", { name: /^Hà Nội/ }).click();
  const store = card(page, "Hà Nội");
  await expect(store.locator(".trip-map")).toHaveCount(0);
  await store.getByRole("button", { name: "Xem bản đồ" }).click();
  await expect(store.locator(".trip-map[data-ready]")).toBeVisible({ timeout: 20_000 });
  await expect(store.locator(".trip-pin")).toHaveCount(1);
  await expect(store.getByRole("link", { name: "Chỉ đường tới khu vực này" })).toHaveAttribute("href", /destination=21\.03211,105\.85036$/);
  await store.screenshot({ path: info.outputPath("map.png") });
});
