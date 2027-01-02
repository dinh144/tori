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
    const dialog = page.getByRole("dialog", { name: `Ảnh ${name}` });
    const photo = page.locator(".product-still img");
    const source = await photo.getAttribute("src");
    const frame = page.locator(".product-stage");
    await expect(page.locator("#root")).toHaveCSS("background-image", "none");
    await expect(frame.getByRole("button", { name: "Phóng to ảnh" })).toBeVisible();
    const bounds = (await frame.boundingBox())!;
    const button = (await enlarge.boundingBox())!;
    expect(button.width).toBe(44);
    expect(button.height).toBe(44);
    expect(bounds.x + bounds.width - button.x - button.width).toBeLessThanOrEqual(10);
    expect(bounds.y + bounds.height - button.y - button.height).toBeLessThanOrEqual(10);
    expect(button.y + button.height).toBeLessThan(bounds.y + bounds.height);
    const image = (await photo.boundingBox())!;
    expect(image.y + image.height).toBeLessThanOrEqual(button.y);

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
    const closer = dialog.getByRole("button", { name: /^(Phóng to|Thu nhỏ)$/ });
    await expect(closer).toBeEnabled();
    await expect(closer).toBeFocused();
    const fitted = (await large.boundingBox())!.width;
    await page.keyboard.press("Enter");
    await expect(closer).toHaveAccessibleName("Thu nhỏ");
    await expect(dialog.getByText("Kéo để xem chi tiết")).toBeVisible();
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

test("says so when the enlarged photo cannot load, and opens it once it can", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  // A new release removes the old files under an open tab.
  await page.route("**/assets/large-photo-*.js", (route) => route.fulfill({ status: 404, body: "" }));
  await page.goto("/bikes/giant-escape-disc-2");
  await page.waitForLoadState("networkidle");
  await page.getByRole("button", { name: "Phóng to ảnh" }).click();
  await expect(page.getByText("Không mở được ảnh phóng to.")).toBeVisible();
  await page.unroute("**/assets/large-photo-*.js");
  await page.getByRole("button", { name: "Phóng to ảnh" }).click();
  await expect(page.getByRole("dialog", { name: "Ảnh Giant Escape Disc 2" })).toBeVisible();
  await expect(page.getByText("Không mở được ảnh phóng to.")).toHaveCount(0);
});

for (const { path, name, ready } of [
  // The bike turns into 3D by itself, the rack has a photo without a cut-out.
  { path: "/bikes/giant-escape-disc-2", name: "Giant Escape Disc 2", ready: ".model.loaded" },
  { path: "/gear/jett-alloy-rear-rack", name: "Jett Alloy Rear Rack", ready: ".product-still img.poster" },
]) {
  test(`enlarges the photo of ${name} without a connection once the page has loaded`, async ({ page, context }) => {
    let open = 0;
    let asked = false;
    page.on("request", (request) => { open += 1; asked ||= request.url().includes("/assets/large-photo-"); });
    page.on("requestfinished", () => { open -= 1; });
    page.on("requestfailed", () => { open -= 1; });
    await page.goto(path);
    await expect(page.locator(ready)).toBeAttached({ timeout: 20_000 });
    await expect.poll(() => asked && open === 0, { timeout: 10_000 }).toBe(true);
    await context.setOffline(true);
    if (ready === ".model.loaded") await page.getByRole("button", { name: "Quay lại ảnh xe" }).click();
    await page.getByRole("button", { name: "Phóng to ảnh" }).click();
    await expect(page.getByRole("dialog", { name: `Ảnh ${name}` })).toBeVisible();
  });
}
