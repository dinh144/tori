import { expect, test } from "@playwright/test";

const pages = [
  { path: "/bikes/giant-escape-disc-2", name: "Giant Escape Disc 2" },
  { path: "/gear/fizik-kudo-mips", name: "Fizik Kudo MIPS" },
];

for (const { path, name } of pages) {
  test(`enlarges the photo of ${name} with keyboard and pointer`, async ({ page, isMobile }) => {
    await page.emulateMedia({ colorScheme: isMobile ? "dark" : "light", reducedMotion: "reduce" });
    await page.goto(path);
    const enlarge = page.getByRole("button", { name: "Phóng to ảnh" });
    const dialog = page.getByRole("dialog", { name });
    const photo = page.locator(".product-still img");
    const source = await photo.getAttribute("src");

    // Keyboard: open, zoom in, look around, and come back to the same button.
    await enlarge.focus();
    await page.keyboard.press("Enter");
    await expect(dialog).toBeVisible();
    const large = dialog.getByRole("img", { name });
    await expect(large).toHaveAttribute("src", source!);
    await expect.poll(async () => (await large.boundingBox())!.width).toBeGreaterThan((await photo.boundingBox())!.width * .99);
    await expect(dialog.getByRole("heading", { name })).toBeInViewport({ ratio: 1 });
    await expect(dialog.getByRole("button", { name: "Đóng" })).toBeInViewport({ ratio: 1 });
    expect(await dialog.evaluate((popup) => popup.getAnimations({ subtree: true }).length)).toBe(0);
    expect(await dialog.evaluate((popup) => getComputedStyle(popup).animationName)).toBe("none");
    const closer = dialog.getByRole("button", { name: "Xem gần hơn" });
    await expect(closer).toBeFocused();
    const fitted = (await large.boundingBox())!.width;
    await page.keyboard.press("Enter");
    await expect(closer).toHaveAttribute("aria-pressed", "true");
    expect((await large.boundingBox())!.width).toBeCloseTo(fitted * 2, 0);
    const area = dialog.getByRole("region", { name: "Ảnh phóng to" });
    await page.keyboard.press("Shift+Tab");
    await expect(area).toBeFocused();
    const from = await area.evaluate((box) => box.scrollLeft);
    expect(from).toBeGreaterThan(0);
    await page.keyboard.press("ArrowRight");
    await expect.poll(() => area.evaluate((box) => box.scrollLeft)).toBeGreaterThan(from);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
    await page.keyboard.press("Escape");
    await expect(dialog).toBeHidden();
    await expect(enlarge).toBeFocused();

    // Mouse or touch: the photo itself opens it, a second press looks closer.
    await photo.evaluate((image) => image.scrollIntoView({ block: "center" }));
    if (isMobile) await photo.tap(); else await photo.click();
    await expect(dialog).toBeVisible();
    await expect(closer).toHaveAttribute("aria-pressed", "false");
    if (isMobile) await large.tap(); else await large.click();
    await expect(closer).toHaveAttribute("aria-pressed", "true");
    const close = dialog.getByRole("button", { name: "Đóng" });
    if (isMobile) await close.tap(); else await close.click();
    await expect(dialog).toBeHidden();
    await expect(enlarge).toBeFocused();
  });
}

test("offers no enlarging where there is no photo", async ({ page }) => {
  await page.goto("/gear/giant-race-day-short-sleeve-jersey");
  await expect(page.getByText("Chưa có ảnh sản phẩm")).toBeVisible();
  await expect(page.getByRole("button", { name: "Phóng to ảnh" })).toHaveCount(0);
});
