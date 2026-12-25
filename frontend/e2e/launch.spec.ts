import { expect, test } from "@playwright/test";

test.use({ reducedMotion: "reduce" });

test("opens from the menu, switches section by keyboard and changes language", async ({ page, isMobile }) => {
  await page.goto("/fit");
  if (isMobile) {
    await page.getByRole("button", { name: "Mở menu" }).click();
    await page.getByRole("menuitem", { name: "Bình chọn", exact: true }).click();
  } else {
    await page.getByRole("link", { name: "Bình chọn", exact: true }).click();
  }
  await expect(page.getByRole("heading", { name: "Bình chọn cùng Tori.", level: 1 })).toBeVisible();
  await expect(page.getByRole("tab", { name: "Sản phẩm sắp về", exact: true })).toHaveAttribute("aria-selected", "true");

  await page.getByRole("tab", { name: "Sản phẩm sắp về", exact: true }).focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("tab", { name: "Xe của khách", exact: true })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("list", { name: "Xe của khách" })).toBeVisible();
  await expect(page.getByRole("list", { name: "Sản phẩm sắp về" })).toHaveCount(0);

  await page.getByRole("combobox", { name: "Ngôn ngữ" }).selectOption("en");
  await expect(page.getByRole("heading", { name: "Vote with Tori.", level: 1 })).toBeVisible();
  await expect(page.getByRole("tab", { name: "Customer builds", exact: true })).toHaveAttribute("aria-selected", "true");
  await expect(page.getByRole("list", { name: "Customer builds" })).toBeVisible();
});

for (const [section, label] of [["builds", "Xe của khách"]]) {
  test(`labels sample ${section} and keeps voting closed`, async ({ page }) => {
    await page.goto(`/launch?section=${section}`);
    const cards = page.getByRole("list", { name: label }).getByRole("listitem");
    await expect(cards).not.toHaveCount(0);
    for (const card of await cards.all()) {
      await expect(card.getByText("Mẫu", { exact: true })).toBeVisible();
      await expect(card.getByRole("button", { name: /^Sắp mở/ })).toBeDisabled();
      const photo = card.locator("img");
      await photo.scrollIntoViewIfNeeded();
      await expect.poll(() => photo.evaluate((image: HTMLImageElement) => image.naturalWidth)).toBeGreaterThan(0);
    }
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
  });
}

test("an admin opens an item, a buyer votes and takes it back, and the reason shows after closing", async ({ page, browser, baseURL }, info) => {
  const name = `Áo mưa ${info.project.name} ${info.repeatEachIndex}`;
  const headers = { Origin: baseURL! };
  const enter = (one: typeof page, email: string) => one.request.post("/api/auth/login", { headers, data: { email, password: "aftercare-fixture" } });
  expect((await enter(page, "delivery-admin@example.test")).status()).toBe(200);
  await page.goto("/admin/launch");
  await page.getByLabel("Tên tiếng Việt").fill(name);
  await page.getByLabel("Tên tiếng Anh").fill("Rain cape");
  await page.getByLabel("Giới thiệu tiếng Việt").fill("Che cả người và giỏ xe.");
  await page.getByLabel("Giới thiệu tiếng Anh").fill("Covers the rider and the basket.");
  await page.getByRole("button", { name: "Thêm bản nháp" }).click();
  const managed = page.getByRole("list", { name: "Các mục bình chọn" }).getByRole("listitem").filter({ hasText: name });
  await expect(managed).toContainText("Bản nháp");

  const buyer = await (await browser.newContext({ baseURL })).newPage();
  await buyer.goto("/launch");
  await expect(buyer.getByText(name)).toHaveCount(0);
  // A photo that is refused says so below its own field.
  await page.route("**/photo", (route) => route.fulfill({ status: 413, json: { detail: "Too large" } }));
  await managed.getByLabel(`Ảnh của ${name}`).setInputFiles({ name: "big.jpg", mimeType: "image/jpeg", buffer: Buffer.from("x") });
  await expect(managed.getByRole("alert")).toHaveText("Ảnh vượt quá 8 MB.");
  await page.getByRole("button", { name: `Mở bình chọn: ${name}` }).click();
  await expect(managed).toContainText("Bầu đến");

  await buyer.reload();
  await expect(buyer.getByRole("link", { name: "Đăng nhập tài khoản khách hàng để bầu" })).toBeVisible();
  await expect(buyer.getByRole("button", { name: `Bầu: ${name}` })).toBeDisabled();
  expect((await enter(buyer, `voter-${info.project.name}@example.test`)).status()).toBe(200);
  await buyer.reload();
  const card = buyer.getByRole("list", { name: "Sản phẩm sắp về" }).getByRole("listitem").filter({ hasText: name });
  await buyer.getByRole("button", { name: `Bầu: ${name}` }).press("Enter");
  await expect(card).toContainText("1/10 phiếu");
  await buyer.reload();
  await buyer.getByRole("button", { name: `Rút phiếu: ${name}` }).click();
  await expect(card).toContainText("0/10 phiếu");
  expect(await buyer.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(buyer.viewportSize()!.width);
  await buyer.screenshot({ path: info.outputPath("vote.png"), fullPage: true });

  // Closing cannot be taken back, so it asks first.
  await managed.getByRole("button", { name: "Đóng, Tori sẽ nhập" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Hủy" }).click();
  await expect(managed).toContainText("Bầu đến");
  await managed.getByText("Đóng vì không nhập được").click();
  await managed.getByLabel("Lý do tiếng Việt").fill("Nhà cung cấp ngừng bán.");
  await managed.getByLabel("Lý do tiếng Anh").fill("The supplier stopped selling it.");
  await managed.getByRole("button", { name: "Đóng mục" }).click();
  await expect(managed).toContainText("Tori không nhập được");
  await page.screenshot({ path: info.outputPath("manage.png"), fullPage: true });
  await buyer.reload();
  await expect(card).toContainText("Lý do: Nhà cung cấp ngừng bán.");
  await expect(card.getByRole("button")).toHaveCount(0);
  await buyer.context().close();
});
