import { expect, test } from "@playwright/test";

const photo = {
  name: "label.png",
  mimeType: "image/png",
  buffer: Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aXWQAAAAASUVORK5CYII=", "base64"),
};

for (const locale of ["en", "vi"] as const) {
  const vi = locale === "vi";
  test(`label scan asks before uploading and suggests without buying (${locale})`, async ({ page }) => {
    await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
    await page.emulateMedia({ colorScheme: vi ? "dark" : "light", reducedMotion: "reduce" });
    let uploads = 0;
    const cartWrites: string[] = [];
    page.on("request", (request) => {
      if (new URL(request.url()).pathname.startsWith("/api/cart") && request.method() !== "GET") cartWrites.push(request.method());
    });
    await page.route(/\/api\/scan-label(?:\?|$)/, async (route) => {
      uploads += 1;
      expect(new URL(route.request().url()).searchParams.get("locale")).toBe(locale);
      expect(route.request().postDataBuffer()).toEqual(photo.buffer);
      await route.fulfill({ json: { found: true, section: "gear", slug: "fixture-helmet", name: vi ? "Mũ bảo hiểm" : "Helmet" } });
    });

    await page.goto("/bikes");
    await page.getByRole("button", { name: vi ? "Tìm sản phẩm" : "Find products" }).press("Enter");
    const scan = page.getByRole("link", { name: vi ? "Quét nhãn" : "Scan a label" });
    await expect(scan).toBeVisible();
    await scan.press("Enter");
    await expect(page).toHaveURL(/\/scan$/);
    await expect(page.locator("main").getByText(/Anthropic/)).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);

    const chooser = page.waitForEvent("filechooser");
    await page.getByRole("button", { name: vi ? "Chụp hoặc chọn ảnh" : "Take or choose photo" }).press("Enter");
    await (await chooser).setFiles(photo);
    await expect(page.getByRole("img", { name: vi ? "Ảnh đã chọn" : "Chosen photo" })).toBeVisible();
    expect(uploads).toBe(0);
    await page.getByRole("button", { name: vi ? "Gửi ảnh để đọc nhãn" : "Send photo to read label" }).press("Enter");
    const product = page.getByRole("link", { name: vi ? "Xem sản phẩm" : "View product" });
    await expect(product).toHaveAttribute("href", "/gear/fixture-helmet");
    await expect(page.getByText(vi ? "Mũ bảo hiểm" : "Helmet", { exact: true })).toBeVisible();
    const answer = page.getByRole("heading", { name: vi ? "Sản phẩm gợi ý: Mũ bảo hiểm" : "Suggested product: Helmet" });
    await expect(answer).toBeFocused();
    await expect(page.locator("main").getByRole("status")).toBeEmpty();
    await expect(page.locator("main").getByRole("alert")).toHaveCount(0);
    // The send button is gone: the next Tab must reach the product, not the top of the page.
    await page.keyboard.press("Tab");
    await expect(product).toBeFocused();
    await expect(page).toHaveURL(/\/scan$/);
    expect(cartWrites).toEqual([]);
    expect(uploads).toBe(1);
    await product.press("Enter");
    await expect(page).toHaveURL(/\/gear\/fixture-helmet$/);
    expect(cartWrites).toEqual([]);

    await page.goto("/privacy");
    const policy = page.getByText(vi ? /^Chụp nhãn tìm sản phẩm:/ : /^Label scan:/);
    await expect(policy).toContainText("Anthropic");
    await expect(policy).not.toContainText(vi ? "bị xóa ngay" : "deleted at once");
  });
}

for (const message of ["unreadable", "not_found", "ai_unavailable"] as const) {
  test(`label scan offers text search when ${message}`, async ({ page }) => {
    await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
    await page.route(/\/api\/scan-label(?:\?|$)/, (route) => route.fulfill(message === "ai_unavailable"
      ? { status: 503, json: { detail: { code: message } } }
      : { json: { found: false, message } }));
    await page.goto("/scan");
    await page.locator('input[type="file"]').setInputFiles(photo);
    await page.getByRole("button", { name: "Send photo to read label" }).click();
    await expect(page.getByRole("heading", { name: message === "not_found" ? "No product found" : "Couldn’t read the label" })).toBeFocused();
    await expect(page.locator("main").getByRole("status")).toBeEmpty();
    await expect(page.locator("main").getByRole("alert")).toHaveCount(0);
    await page.getByRole("button", { name: "Search by text" }).press("Enter");
    const keywords = page.getByRole("textbox", { name: "Name, brand or SKU" });
    await expect(keywords).toBeFocused();
    await keywords.fill("helmet");
    await keywords.press("Enter");
    await expect(page).toHaveURL(/\/search\?q=helmet$/);
  });
}

test("refuses invalid photos locally and resends a valid file only after a new click", async ({ page }) => {
  let uploads = 0;
  await page.route("**/api/scan-label?*", (route) => route.fulfill(++uploads === 1
    ? { status: 500 } : { json: { found: false } }));
  await page.goto("/scan");
  const input = page.locator('input[type="file"]');
  await input.setInputFiles({ name: "other.gif", mimeType: "image/gif", buffer: Buffer.from("GIF") });
  await expect(page.getByRole("heading", { name: "Chưa đọc được nhãn" })).toBeFocused();
  await expect(page.getByRole("button", { name: "Gửi ảnh để đọc nhãn" })).toHaveCount(0);
  expect(uploads).toBe(0);
  await input.setInputFiles(photo);
  await page.getByRole("button", { name: "Gửi ảnh để đọc nhãn" }).click();
  await expect(page.getByText("label.png")).toBeVisible();
  await expect(page.getByRole("button", { name: "Gửi lại ảnh" })).toBeVisible();
  expect(uploads).toBe(1);
  await page.getByRole("button", { name: "Gửi lại ảnh" }).press("Enter");
  await expect(page.getByRole("heading", { name: "Không tìm thấy sản phẩm" })).toBeFocused();
  expect(uploads).toBe(2);
});
