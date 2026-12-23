import { expect, test, type Page } from "@playwright/test";

const film = (page: Page) => page.getByRole("region", { name: "Phim mở đầu" });
const video = (page: Page) => film(page).locator("video");
const poster = (page: Page) => film(page).locator("img");
const fits = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth);
const scrolled = (page: Page, screens: number) => page.evaluate((part) => scrollTo(0, part * innerHeight), screens);

function films(page: Page) {
  const asked: string[] = [];
  page.on("request", (request) => { if (/\.mp4/.test(request.url())) asked.push(request.url()); });
  return asked;
}

async function showsPosterOnly(page: Page) {
  await expect.poll(() => poster(page).evaluate((image: HTMLImageElement) => image.naturalWidth)).toBeGreaterThan(0);
  await page.waitForLoadState("networkidle");
  await expect(poster(page)).toBeVisible();
  await expect(film(page).getByRole("link", { name: "Vào cửa hàng" })).toBeInViewport({ ratio: 1 });
}

test("the film plays after its poster and can be paused", async ({ page }) => {
  const problems: string[] = [];
  page.on("console", (message) => { if (message.type() === "error") problems.push(message.text()); });
  page.on("pageerror", (error) => problems.push(error.message));
  await page.goto("/");
  await expect(video(page)).toHaveAttribute("data-moving", "true");
  expect(await video(page).evaluate((element: HTMLVideoElement) => [element.muted, element.playsInline, element.paused])).toEqual([true, true, false]);
  const pause = page.getByRole("button", { name: "Dừng phim" });
  await expect(pause).toBeInViewport({ ratio: 1 });
  expect((await pause.boundingBox())!.height).toBeGreaterThanOrEqual(44);
  await pause.press("Enter");
  await expect.poll(() => video(page).evaluate((element: HTMLVideoElement) => element.paused)).toBe(true);
  await page.getByRole("button", { name: "Xem phim" }).click();
  await expect.poll(() => video(page).evaluate((element: HTMLVideoElement) => element.paused)).toBe(false);
  for (const part of [.2, .5, .75, .9, 1.4]) {
    await scrolled(page, part);
    await page.waitForTimeout(300);
    expect(await fits(page)).toBe(true);
  }
  await expect.poll(() => video(page).evaluate((element: HTMLVideoElement) => element.paused)).toBe(true);
  expect(problems).toEqual([]);
});

test("reduced motion keeps the poster until the visitor asks for the film", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  const asked = films(page);
  await page.goto("/");
  await showsPosterOnly(page);
  await expect(video(page)).toHaveCount(0);
  expect(asked).toEqual([]);
  await page.getByRole("button", { name: "Xem phim" }).click();
  await expect(video(page)).toHaveAttribute("data-moving", "true");
});

test("a browser that saves data gets the poster and no 3D", async ({ page }) => {
  await page.addInitScript(() => Object.defineProperty(navigator, "connection", { value: { saveData: true } }));
  const asked = films(page);
  page.on("request", (request) => { if (/\.glb/.test(request.url())) asked.push(request.url()); });
  await page.goto("/");
  await showsPosterOnly(page);
  await page.locator(".turntable").scrollIntoViewIfNeeded();
  await page.waitForTimeout(1000);
  await expect(page.locator(".turntable .cutout")).toBeVisible();
  await expect(page.locator("video, model-viewer")).toHaveCount(0);
  expect(asked).toEqual([]);
});

test("a film that does not load leaves its poster", async ({ page }) => {
  await page.route("**/*.mp4", (route) => route.abort());
  await page.goto("/");
  await expect(video(page)).toHaveCount(0);
  await showsPosterOnly(page);
  await expect(page.getByRole("button", { name: /phim/ })).toHaveCount(0);
});

test("the keyboard moves the film out of its way to the first bike", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator("html")).toHaveClass(/lenis/);
  await page.getByRole("button", { name: "Dừng phim" }).focus();
  await page.keyboard.press("Tab");
  await expect.poll(() => page.evaluate(() => scrollY / innerHeight)).toBeGreaterThan(.85);
  const shop = page.getByRole("link", { name: "Xem xe", exact: true });
  await shop.focus();
  await expect(shop).toBeInViewport({ ratio: 1 });
  await shop.click({ trial: true });
});

test("the bike in 3D loads near its place, is the only scene, and leaves with it", async ({ page }) => {
  test.slow();
  const models: string[] = [];
  page.on("request", (request) => { if (/\.glb/.test(request.url())) models.push(new URL(request.url()).pathname); });
  await page.goto("/");
  await expect(page.locator(".turntable")).toBeAttached();
  await page.waitForLoadState("networkidle");
  expect(models).toEqual([]);
  await page.locator(".turntable").evaluate((element) => scrollTo(0, element.getBoundingClientRect().top + scrollY));
  await expect(page.locator(".turntable-bike[data-live]")).toBeVisible({ timeout: 30_000 });
  await expect(page.locator("model-viewer")).toHaveCount(1);
  const orbit = () => page.locator("model-viewer").evaluate((element) => (element as HTMLElement & { cameraOrbit: string }).cameraOrbit);
  const before = await orbit();
  await page.evaluate(() => scrollBy(0, innerHeight * .8));
  await expect.poll(orbit).not.toBe(before);
  await scrolled(page, 0);
  await expect(page.locator("model-viewer")).toHaveCount(0);
  await expect(page.locator(".turntable .cutout")).toBeAttached();
  expect(models).toEqual(["/models/specialized-sirrus-x-2-0.glb"]);
});

test("a bike page keeps its photo when the 3D model does not load", async ({ page }) => {
  await page.route("**/*.glb", (route) => route.abort());
  await page.goto("/bikes/specialized-sirrus-x-2-0");
  await expect(page.getByText("Không tải được mô hình 3D. Bạn vẫn có thể xem ảnh xe.")).toBeVisible();
  await expect(page.locator(".product-still .cutout")).toBeVisible();
});

test("a bike turns from photo to 3D by itself and back by a button", async ({ page }) => {
  test.slow();
  await page.goto("/bikes/specialized-sirrus-x-2-0");
  await expect(page.locator("model-viewer.loaded")).toBeVisible({ timeout: 30_000 });
  await page.getByRole("button", { name: "Quay lại ảnh xe" }).click();
  await expect(page.locator("model-viewer")).toHaveCount(0);
  await expect(page.locator(".product-still .cutout")).toBeVisible();
  // The visitor's choice holds.
  await page.waitForTimeout(800);
  await expect(page.locator("model-viewer")).toHaveCount(0);
});

test("reduced motion shows the bike's photo and offers 3D", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/bikes/specialized-sirrus-x-2-0");
  await expect(page.locator(".product-still .cutout")).toBeVisible();
  await page.waitForLoadState("networkidle");
  await expect(page.locator("model-viewer")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Mở mô hình 3D" })).toBeVisible();
});
