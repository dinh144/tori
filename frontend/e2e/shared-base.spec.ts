import { expect, test } from "@playwright/test";

for (const locale of ["vi", "en"] as const) {
  test(`shop bar and keyboard navigation in ${locale}`, async ({ page }) => {
    const vi = locale === "vi";
    await page.addInitScript((language) => localStorage.setItem("tori-locale", language), locale);
    await page.emulateMedia({ colorScheme: vi ? "light" : "dark", reducedMotion: "reduce" });
    await page.route("**/api/**", (route) => route.fulfill({ json: null }));
    await page.route("**/api/chat/capabilities", (route) => route.fulfill({ json: { shop_tools: false } }));
    await page.goto("/faq");
    const header = page.locator(".site-header");
    const chat = header.getByRole("button", { name: vi ? "Trò chuyện với Tori" : "Chat with Tori" });
    const skip = page.locator(".skip-link");
    await expect(header).toBeVisible();
    await page.keyboard.press("Tab");
    await expect(skip).toBeFocused();
    await expect(skip).toBeInViewport();
    await page.keyboard.press("Tab");
    await expect(skip).not.toBeInViewport();
    for (const width of [390, 768, 1024, 1440]) {
      await page.setViewportSize({ width, height: 900 });
      await expect(header).toHaveCSS("height", width < 1024 ? "56px" : "72px");
      await expect(chat).toHaveCSS("width", "48px");
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);
    }
    await page.setViewportSize({ width: 390, height: 844 });
    const menu = page.getByRole("button", { name: vi ? "Mở menu" : "Open menu" });
    await menu.press("Enter");
    const popup = page.locator(".phone-menu-popup");
    await expect(popup.getByRole("menu").getByRole("menuitem").last()).toHaveText(vi ? "Đóng" : "Close");
    // A menu may hold only menu items, so the preferences stand beside it.
    await expect(popup.getByRole("menu").locator("select, [role=switch]")).toHaveCount(0);
    await expect(popup.getByRole("combobox", { name: vi ? "Ngôn ngữ" : "Language" })).toBeVisible();
    await expect(popup.getByRole("switch")).toBeVisible();
    expect((await popup.boundingBox())!.y).toBeLessThan((await page.locator("main").boundingBox())!.y);
    await page.keyboard.press("Escape");
    await expect(menu).toBeFocused();
    await chat.press("Enter");
    await expect(page.locator(".chat-panel")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(chat).toBeFocused();
    await page.evaluate(() => scrollTo(0, document.body.scrollHeight));
    await expect(chat).not.toBeInViewport();
    await expect(skip).not.toBeInViewport();
    const footer = page.getByRole("contentinfo");
    await expect(footer.getByRole("navigation")).toHaveCount(2);
    await expect(footer.getByText(vi ? /Đồ án môn học/ : /Student coursework/)).toHaveCount(1);
  });
}

test("notices displace the page title and clear private data when retry is refused", async ({ page, isMobile }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.route("**/api/**", (route) => route.fulfill({ json: null }));
  let status = 200;
  await page.route("**/api/me/notices", (route) => route.fulfill({ status, json: status === 200 ? {
    unread: 1, items: [{ id: "fixture", kind: "support_reply", reference: null, created_at: "2026-12-26T03:00:00Z", read: false }],
  } : null }));
  await page.goto("/faq");
  const openMenu = async () => { if (isMobile) await page.getByRole("button", { name: "Mở menu" }).click(); };
  await openMenu();
  await page.getByRole(isMobile ? "menuitem" : "button", { name: "Thông báo, 1 chưa đọc" }).click();
  const panel = page.getByRole("dialog", { name: "Thông báo" });
  const item = panel.getByText("Cửa hàng đã trả lời", { exact: false });
  await expect(item).toBeVisible();
  expect((await panel.boundingBox())!.y).toBeGreaterThanOrEqual((await page.locator(".site-header").boundingBox())!.height);
  expect((await panel.boundingBox())!.y + (await panel.boundingBox())!.height).toBeLessThan((await page.locator("main h1").boundingBox())!.y);
  status = 503;
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(panel.getByRole("alert")).toHaveText("Không tải được thông báo.");
  await expect(item).toHaveCount(0);
  status = 200;
  await panel.getByRole("button", { name: "Thử lại" }).click();
  await expect(item).toBeVisible();
  status = 503;
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(panel.getByRole("alert")).toBeVisible();
  status = 401;
  await panel.getByRole("button", { name: "Thử lại" }).click();
  await expect(panel).toHaveCount(0);
  await expect(item).toHaveCount(0);
});

test("catalogue prices precede model names and a guest favourite requires sign-in", async ({ page }) => {
  const card = { slug: "giant-escape-disc-2", category: "city", name: "Giant Escape Disc 2", kind: "bike",
    demo: false, from_price_vnd: 14790000, from_price_usd_minor: null, price_converted: false,
    sizes: ["M"], available: 4, usd_rate: null };
  let mutations = 0;
  await page.route("**/api/**", (route) => route.fulfill({ json: null }));
  await page.route("**/api/bikes?*", (route) => route.fulfill({ json: [card] }));
  await page.route("**/api/catalogue/categories?*", (route) => route.fulfill({ json: [{ code: "city", name: "Thành phố" }] }));
  await page.route("**/api/stores?*", (route) => route.fulfill({ json: [] }));
  await page.route("**/api/me/favourites/*", (route) => { mutations++; return route.fulfill({ status: 401 }); });
  await page.route("**/api/me/favourites/slugs", (route) => route.fulfill({ json: null }));
  await page.goto("/bikes");
  const tile = page.locator(".product-card").first();
  const heart = tile.getByRole("button", { name: "Yêu thích: Giant Escape Disc 2" });
  await expect(heart).toBeVisible();
  const photo = tile.locator(".shop-photo");
  await expect(photo.locator("img")).toHaveCSS("object-fit", "contain");
  expect((await photo.boundingBox())!.y + (await photo.boundingBox())!.height).toBeLessThan((await heart.boundingBox())!.y);
  expect((await tile.locator("strong").boundingBox())!.y).toBeLessThan((await tile.getByRole("heading").boundingBox())!.y);
  await heart.press("Enter");
  await expect(page).toHaveURL(/\/account\/login$/);
  expect(mutations).toBe(0);
});

test("favourites loading failure can be retried to an empty state", async ({ page }) => {
  await page.route("**/api/**", (route) => route.fulfill({ json: null }));
  let status = 503;
  await page.route("**/api/me/favourites?*", (route) => route.fulfill({ status, json: { cards: [], gone: [] } }));
  await page.goto("/favourites");
  const main = page.getByRole("main");
  await expect(main.getByRole("heading", { level: 1 })).toHaveText("Sản phẩm yêu thích");
  await expect(main.getByRole("alert")).toHaveText("Không tải được danh sách.");
  status = 200;
  await main.getByRole("button", { name: "Thử lại" }).press("Enter");
  await expect(main.getByText("Bạn chưa lưu sản phẩm nào.")).toBeVisible();
  await expect(main.getByRole("link", { name: "Xem xe đạp" })).toHaveAttribute("href", "/bikes");
});
