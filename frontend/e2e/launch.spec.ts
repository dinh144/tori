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
  await expect(page.getByRole("list", { name: "Sản phẩm sắp về" })).toBeVisible();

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

for (const [section, label] of [["products", "Sản phẩm sắp về"], ["builds", "Xe của khách"]]) {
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
