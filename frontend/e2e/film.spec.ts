import { expect, test, type Page } from "@playwright/test";
import { expectDrawn } from "./model-drawn";

const film = (page: Page) => page.getByRole("region", { name: "Phim mở đầu" });
declare let answer: (granted: boolean, leaves?: boolean) => void;
declare let ended: number;
declare let inAr: number[];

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
  const asked = films(page);
  await page.goto("/");
  if (await page.evaluate(() => matchMedia("(max-aspect-ratio: 1/1)").matches)) {
    await showsPosterOnly(page);
    await expect(video(page)).toHaveCount(0);
    expect(asked).toEqual([]);
    await page.getByRole("button", { name: "Xem phim" }).press("Enter");
  }
  await expect(video(page)).toHaveAttribute("data-moving", "true");
  expect(await video(page).evaluate((element: HTMLVideoElement) => [element.muted, element.hasAttribute("playsinline"), element.paused])).toEqual([true, true, false]);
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
  await expect(page.locator("video, .turntable-model")).toHaveCount(0);
  expect(asked).toEqual([]);
});

test("a film that does not load leaves its poster", async ({ page }) => {
  await page.route("**/*.mp4", (route) => route.abort());
  await page.goto("/");
  if (await page.evaluate(() => matchMedia("(max-aspect-ratio: 1/1)").matches)) {
    await page.getByRole("button", { name: "Xem phim" }).click();
  }
  await expect(video(page)).toHaveCount(0);
  await showsPosterOnly(page);
  await expect(page.getByRole("button", { name: /phim/ })).toHaveCount(0);
});

test("the keyboard moves the film out of its way to the first bike", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator("html")).toHaveClass(/lenis/);
  await page.getByRole("button", { name: /^(Dừng|Xem) phim$/ }).focus();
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
  await expect(page.locator(".model-canvas canvas")).toHaveCount(1);
  await expectDrawn(page.locator(".turntable-model"));
  const orbit = () => page.locator(".turntable-model").getAttribute("data-orbit");
  const before = await orbit();
  await page.evaluate(() => scrollBy(0, innerHeight * .8));
  await expect.poll(orbit).not.toBe(before);
  await scrolled(page, 0);
  await expect(page.locator(".model-canvas canvas")).toHaveCount(0);
  await expect(page.locator(".turntable .cutout")).toBeAttached();
  expect(models).toEqual(["/models/specialized-sirrus-x-2-0.glb"]);
});

test("the photo of the bike comes back when the browser takes the 3D drawing away", async ({ page }) => {
  test.slow();
  await page.goto("/");
  await page.locator(".turntable").evaluate((element) => scrollTo(0, element.getBoundingClientRect().top + scrollY));
  await expect(page.locator(".turntable-bike[data-live]")).toBeVisible({ timeout: 30_000 });
  await page.locator(".turntable-model canvas").evaluate((canvas: HTMLCanvasElement) => canvas.getContext("webgl2")!.getExtension("WEBGL_lose_context")!.loseContext());
  await expect(page.locator(".turntable-model")).toHaveCount(0);
  await expect(page.locator(".turntable .cutout")).toHaveCSS("opacity", "1");
});

test("a bike page keeps its photo when the 3D model does not load", async ({ page }) => {
  await page.route("**/*.glb", (route) => route.abort());
  await page.goto("/bikes/specialized-sirrus-x-2-0");
  await expect(page.getByText("Không tải được mô hình 3D. Bạn vẫn có thể xem ảnh xe.")).toBeVisible();
  await expect(page.locator(".product-still .cutout")).toBeVisible();
});

for (const [what, file, answer] of [
  ["model that never arrives", "**/*.glb", undefined],
  // What is left of the decoder starts and never answers.
  ["decoder that is cut off", "**/draco_wasm_wrapper.js", { contentType: "text/javascript", body: "var DracoDecoderModule = (function () {" }],
] as const) test(`a ${what} ends in the photo and a message, and the 3D opens on the next press`, async ({ page }) => {
  test.slow();
  await page.clock.install();
  await page.route(file, (route) => answer && route.fulfill(answer));
  const asked = page.waitForRequest(file);
  await page.goto("/bikes/specialized-sirrus-x-2-0");
  await asked;
  await expect(page.locator(".model-canvas")).toBeAttached();
  // The files that do arrive need their time.
  await page.waitForLoadState("load");
  await page.waitForTimeout(2000);
  const failed = page.getByText("Không tải được mô hình 3D. Bạn vẫn có thể xem ảnh xe.");
  await page.clock.fastForward(20_000);
  await expect(failed).toHaveCount(0);
  await page.clock.fastForward(11_000);
  await expect(failed).toBeVisible();
  await expect(page.locator(".product-still .cutout")).toBeVisible();
  await expect(page.getByRole("button", { name: "Thêm vào giỏ", exact: true })).toBeEnabled();
  await page.unroute(file);
  await page.getByRole("button", { name: "Mở mô hình 3D" }).click();
  await expect(page.locator(".model.loaded")).toBeVisible({ timeout: 30_000 });
});

test("a page left while its model loads does not unpack that model on the next page", async ({ page }) => {
  let send = () => {};
  const sent = new Promise<void>((resolve) => { send = resolve; });
  await page.route("**/*.glb", async (route) => { await sent; await route.continue(); });
  let unpacking = 0;
  page.on("worker", () => { unpacking++; });
  await page.goto("/bikes/giant-defy-advanced-2?sku=TORI-GIANT-DEFY-ADVANCED-2-2");
  await expect(page.locator(".model-canvas")).toBeAttached();
  await page.getByRole("link", { name: "Tìm cỡ", exact: true }).click();
  await expect(page.getByLabel("Mẫu tham khảo")).toBeVisible();
  send();
  await page.waitForTimeout(2500);
  expect(unpacking).toBe(0);
});

test("a bike turns from photo to 3D by itself and back by a button", async ({ page }) => {
  test.slow();
  await page.goto("/bikes/specialized-sirrus-x-2-0");
  const model = page.locator(".model.loaded");
  await expect(model).toBeVisible({ timeout: 30_000 });
  await expectDrawn(model);
  // This browser has no AR, so nothing offers it.
  await expect(page.getByRole("button", { name: /AR/ })).toHaveCount(0);
  await page.getByRole("button", { name: "Quay lại ảnh xe" }).click();
  await expect(page.locator(".model")).toHaveCount(0);
  await expect(page.locator(".product-still .cutout")).toBeVisible();
  // The visitor's choice holds.
  await page.waitForTimeout(800);
  await expect(page.locator(".model")).toHaveCount(0);
});

test("a bike does not start its 3D while the next page loads, and does after the way back", async ({ page }) => {
  test.slow();
  let send = () => {};
  const sent = new Promise<void>((resolve) => { send = resolve; });
  let asked = () => {};
  const leaving = new Promise<void>((resolve) => { asked = resolve; });
  await page.route(/\/assets\/fit-[^/]*\.js$/, async (route) => { asked(); await sent; await route.continue(); });
  // The model arrives after the click, while the code of the next page is still on its way.
  await page.route("**/*.glb", async (route) => { await leaving; await route.continue(); });
  const wanted = page.waitForRequest(/\.glb/);
  const model = page.waitForResponse(/\.glb/);
  await page.goto("/bikes/giant-defy-advanced-2?sku=TORI-GIANT-DEFY-ADVANCED-2-2");
  await wanted;
  await page.getByRole("link", { name: "Tìm cỡ", exact: true }).click();
  await (await model).finished();
  await expect(page.locator(".model-canvas")).toBeAttached();
  const drawing = page.locator(".model-canvas canvas").waitFor({ state: "attached", timeout: 3000 });
  await expect(drawing).rejects.toThrow("Timeout");
  await page.goBack();
  await expect(page).toHaveURL(/\/bikes\/giant-defy-advanced-2/);
  await expect(page.locator(".model.loaded")).toBeVisible({ timeout: 30_000 });
  send();
  await page.getByRole("link", { name: "Tìm cỡ", exact: true }).click();
  await expect(page.getByLabel("Mẫu tham khảo")).toHaveValue("road");
});

test("a page left while its 3D is still being drawn does not hold the next page", async ({ page }) => {
  test.slow();
  // The drawing under way ends when the test says so. Losing the context before that makes the browser wait for it.
  await page.addInitScript(() => {
    const drawing = Object.assign(window, { drawn: false, lost: false });
    const read = WebGL2RenderingContext.prototype.getSyncParameter;
    WebGL2RenderingContext.prototype.getSyncParameter = function (sync, name) { return drawing.drawn ? read.call(this, sync, name) : this.UNSIGNALED; };
    const get = WebGL2RenderingContext.prototype.getExtension as (name: string) => unknown;
    WebGL2RenderingContext.prototype.getExtension = function (this: WebGL2RenderingContext, name: string) {
      const found = get.call(this, name) as WEBGL_lose_context | null;
      return name === "WEBGL_lose_context" && found ? { loseContext: () => { drawing.lost = true; found.loseContext(); } } : found;
    } as typeof WebGL2RenderingContext.prototype.getExtension;
  });
  await page.goto("/bikes/giant-defy-advanced-2?sku=TORI-GIANT-DEFY-ADVANCED-2-2");
  await expect(page.locator(".model.loaded")).toBeVisible({ timeout: 30_000 });
  await page.getByRole("link", { name: "Tìm cỡ", exact: true }).click();
  await expect(page.getByLabel("Mẫu tham khảo")).toHaveValue("road");
  const lost = () => page.evaluate(() => (window as unknown as { lost: boolean }).lost);
  expect(await lost()).toBe(false);
  await page.evaluate(() => { (window as unknown as { drawn: boolean }).drawn = true; });
  await expect.poll(lost).toBe(true);
});

test("a closed 3D bike leaves the memory", async ({ page }) => {
  test.slow();
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/bikes/specialized-sirrus-x-2-0");
  const browser = await page.context().newCDPSession(page);
  // The shapes of a model are in buffers beside the heap of the page.
  const buffers = async () => {
    await browser.send("HeapProfiler.collectGarbage");
    return (await browser.send("Runtime.getHeapUsage") as unknown as { backingStorageSize: number }).backingStorageSize / 1e6;
  };
  const visit = async () => {
    await page.getByRole("button", { name: "Mở mô hình 3D" }).click();
    await expect(page.locator(".model.loaded")).toBeVisible({ timeout: 30_000 });
    await page.getByRole("button", { name: "Quay lại ảnh xe" }).click();
    await expect(page.locator(".model")).toHaveCount(0);
  };
  await visit();
  const first = await buffers();
  for (let time = 0; time < 3; time++) await visit();
  // One bike is about 1.6 MB; the last one may stay.
  await expect.poll(async () => await buffers() - first, { timeout: 10_000 }).toBeLessThan(1);
});

test("a bike does not start its 3D while the cart is changing", async ({ page }) => {
  test.slow();
  let answer = () => {};
  const answered = new Promise<void>((resolve) => { answer = resolve; });
  let asked = () => {};
  const changing = new Promise<void>((resolve) => { asked = resolve; });
  await page.route("**/api/cart/lines/*", async (route) => { asked(); await answered; await route.continue(); });
  // The model arrives after the click, while the cart still waits for its answer.
  await page.route("**/*.glb", async (route) => { await changing; await route.continue(); });
  await page.goto("/bikes/brompton-t-line-explore-12-speed");
  const model = page.waitForResponse(/\.glb/);
  await page.getByRole("button", { name: "Thêm vào giỏ", exact: true }).click();
  await (await model).finished();
  await page.waitForTimeout(1500);
  await expect(page.locator(".model-canvas")).toBeAttached();
  await expect(page.locator(".model-canvas canvas")).toHaveCount(0);
  answer();
  await expect(page.getByText("Đã thêm vào giỏ hàng.")).toBeVisible();
  await expect(page.locator(".model.loaded")).toBeVisible({ timeout: 30_000 });
});

test("3D that the visitor opens does not wait for the cart, and no 3D waits for ever", async ({ page }) => {
  test.slow();
  let asked = () => {};
  const changing = new Promise<void>((resolve) => { asked = resolve; });
  await page.route("**/api/cart/lines/*", () => { asked(); }); // It never answers.
  await page.route("**/*.glb", async (route) => { await changing; await route.continue(); });
  await page.goto("/bikes/specialized-sirrus-x-2-0");
  const model = page.waitForResponse(/\.glb/);
  await page.getByRole("button", { name: "Thêm vào giỏ", exact: true }).click();
  await (await model).finished();
  const canvas = page.locator(".model-canvas canvas");
  await expect(canvas).toBeAttached({ timeout: 20_000 });
  await page.getByRole("button", { name: "Quay lại ảnh xe" }).click();
  await expect(canvas).toHaveCount(0);
  await page.getByRole("button", { name: "Mở mô hình 3D" }).click();
  await expect(canvas).toBeAttached({ timeout: 6_000 });
});

test("the button of a part stands on that part of the drawn bike, also after the view is turned", async ({ page }) => {
  test.slow();
  // Without motion the view jumps to where the visitor turns it.
  await page.emulateMedia({ reducedMotion: "reduce" });
  // The foremost point of the front tyre, in metres, read from the measures in the model's file.
  await page.route("**/api/products/specialized-sirrus-x-2-0/parts?*", (route) => route.fulfill({ json: [
    { id: 1, vi: "Lốp trước", en: "Front tyre", dimension: null, interface: "tyre", position: [1.429, .353, 0], options: [], services: [] },
  ] }));
  await page.goto("/bikes/specialized-sirrus-x-2-0");
  await page.getByRole("button", { name: "Mở mô hình 3D" }).click();
  const model = page.locator(".model.loaded");
  await expect(model).toBeVisible({ timeout: 30_000 });
  const standsAt = (end: "left" | "right") => expect(async () => {
    const tyre = (await expectDrawn(model))[end];
    const button = (await page.locator(".model-hotspots button").boundingBox())!;
    expect(Math.hypot(button.x + button.width / 2 - tyre.x, button.y + button.height / 2 - tyre.y)).toBeLessThan(12);
  }).toPass();
  await standsAt("right");
  // From the other side the front wheel is on the left.
  for (let turn = 0; turn < 3; turn++) await page.getByRole("button", { name: "Xoay 45°" }).click();
  await standsAt("left");
});

test("arrow keys and a drag turn the bike, and the side in view is told", async ({ page }) => {
  test.slow();
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.route("**/api/products/specialized-sirrus-x-2-0/parts?*", (route) => route.fulfill({ json: [
    { id: 1, vi: "Lốp trước", en: "Front tyre", dimension: null, interface: "tyre", position: [1.429, .353, 0], options: [], services: [] },
  ] }));
  await page.goto("/bikes/specialized-sirrus-x-2-0");
  await page.getByRole("button", { name: "Mở mô hình 3D" }).click();
  await expect(page.locator(".model.loaded")).toBeVisible({ timeout: 30_000 });
  const stage = page.getByRole("application", { name: /mô hình 3D/ });
  const told = page.locator(".model [aria-live]");
  const box = (await stage.boundingBox())!;
  // The camera carries the button of the front tyre along.
  const tyre = async () => {
    const button = (await page.locator(".model-hotspots button").boundingBox())!;
    return (button.x + button.width / 2 - box.x) / box.width;
  };
  await expect.poll(tyre).toBeGreaterThan(.6);
  await expect(told).toBeEmpty();
  await stage.focus();
  for (let press = 0; press < 8; press++) await page.keyboard.press("ArrowRight");
  // The focus frame goes around the place of the photo, not around the wider canvas.
  await expect(page.locator(".model-fit")).toHaveCSS("outline-style", "solid");
  await expect(stage).toHaveCSS("outline-style", "none");
  await expect.poll(tyre).toBeLessThan(.4);
  await expect(told).toHaveText("Nhìn từ bên trái");
  // The height of the stage is a whole turn: half of it brings the first side back.
  const [x, y] = [box.x + box.width / 2 - box.height / 4, box.y + box.height / 2];
  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.move(x + box.height / 2, y, { steps: 4 });
  await expect.poll(tyre).toBeGreaterThan(.6);
  // Nothing is said before the visitor lets go.
  await expect(told).toHaveText("Nhìn từ bên trái");
  await page.mouse.up();
  await expect(told).toHaveText("Nhìn từ bên phải");
});

test("a turn of gear names no side: its first photo can show any side", async ({ page }) => {
  test.slow();
  await page.goto("/gear/fizik-kudo-mips");
  await page.getByRole("button", { name: "Mở mô hình 3D" }).click();
  await expect(page.locator(".model.loaded")).toBeVisible({ timeout: 30_000 });
  await expect(page.locator(".model [aria-live]")).toHaveCount(0);
});

test("a browser with AR gets its button, and keeps the 3D model when AR does not open", async ({ page }) => {
  test.slow();
  await page.addInitScript(() => Object.assign(window, { answer: undefined, ended: 0, inAr: undefined,
    XRWebGLBinding: undefined, XRWebGLLayer: class { framebufferWidth = 1080; framebufferHeight = 2200; } }));
  await page.addInitScript(() => { WebGL2RenderingContext.prototype.makeXRCompatible = async () => {}; });
  await page.addInitScript(() => Object.defineProperty(navigator, "xr", { value: Object.assign(new EventTarget(), {
    isSessionSupported: async (mode: string) => mode === "immersive-ar",
    requestSession: () => new Promise((resolve, reject) => { answer = (granted, leaves) => {
      if (!granted) return reject(new DOMException("refused", "NotAllowedError"));
      // It cannot do anything a real session does, so its setup fails.
      const session = new EventTarget();
      resolve(Object.assign(session, { end: async () => { ended++; session.dispatchEvent(new Event("end")); } }));
      // This one can, but the visitor leaves while three.js waits for the floor.
      if (leaves) Object.assign(session, {
        updateRenderState() {},
        requestReferenceSpace: async () => {
          const canvas = document.querySelector<HTMLCanvasElement>(".model-canvas canvas")!;
          Object.assign(window, { inAr: [canvas.width, canvas.height] });
          session.dispatchEvent(new Event("end"));
          throw new DOMException("ended", "InvalidStateError");
        },
        end: async () => { throw new DOMException("ended", "InvalidStateError"); },
      });
    }; }),
  }) }));
  const scripts: string[] = [];
  page.on("request", (request) => { if (/\.js$/.test(request.url())) scripts.push(request.url()); });
  await page.goto("/bikes/specialized-sirrus-x-2-0");
  const open = page.getByRole("button", { name: "Xem bằng AR (chưa thử trên máy thật)" });
  const refused = page.getByText("Không mở được AR. Bạn vẫn có thể xem mô hình 3D tại đây.");
  await open.click({ timeout: 30_000 });
  // A second tap must not ask again while the browser asks the visitor.
  await expect(open).toBeDisabled();
  await page.evaluate(() => answer(false));
  await expect(refused).toBeVisible();
  // The camera does not stay on when the session cannot be used.
  await open.click();
  await expect(refused).toHaveCount(0);
  await page.evaluate(() => answer(true));
  await expect(refused).toBeVisible();
  expect(await page.evaluate(() => ended)).toBe(1);
  await page.waitForLoadState("networkidle");
  expect(scripts.some((script) => /\/ar-/.test(script))).toBe(true);
  // The AR library brings a headset emulator with whole rooms.
  expect(scripts.filter((script) => /emulate|iwer|_room|office_/.test(script))).toEqual([]);
  await expectDrawn(page.locator(".model.loaded"));
  // Three.js gives the canvas the size of the AR picture; the page gets its own size back.
  const size = () => page.locator(".model-canvas canvas").evaluate((canvas: HTMLCanvasElement) => [canvas.width, canvas.height]);
  const before = await size();
  await open.click();
  await expect(refused).toHaveCount(0);
  await page.evaluate(() => answer(true, true));
  await expect(refused).toBeVisible();
  expect(await page.evaluate(() => inAr)).toEqual([1080, 2200]);
  expect(await size()).toEqual(before);
  await expectDrawn(page.locator(".model.loaded"));
  // The camera does not stay on when the visitor went back to the photo before the browser said yes.
  await open.click();
  await expect(open).toBeDisabled();
  await page.getByRole("button", { name: "Quay lại ảnh xe" }).click();
  await expect(page.locator(".model")).toHaveCount(0);
  await page.evaluate(() => answer(true));
  await expect.poll(() => page.evaluate(() => ended)).toBe(2);
});

for (const [locale, back, ar] of [["vi", "Quay lại ảnh xe", "Xem bằng AR (chưa thử trên máy thật)"], ["en", "Back to photo", "View in AR (not tested on a real device)"]]) {
  test(`the buttons of a 3D bike stay off the bike and on a phone's screen in ${locale}`, async ({ page, isMobile }) => {
    test.skip(!isMobile, "A wide page has them in a column beside the bike.");
    test.slow();
    await page.addInitScript((language) => localStorage.setItem("tori-locale", language), locale);
    await page.addInitScript(() => Object.defineProperty(navigator, "xr", { value: Object.assign(new EventTarget(), { isSessionSupported: async () => true }) }));
    await page.goto("/bikes/specialized-sirrus-x-2-0");
    await expect(page.locator(".model.loaded")).toBeVisible({ timeout: 30_000 });
    const box = async (name: string) => (await page.getByRole("button", { name, exact: true }).boundingBox())!;
    for (const width of [390, 320]) {
      await page.setViewportSize({ width, height: 844 });
      await expect.poll(async () => (await page.locator(".product-stage").boundingBox())!.width).toBe(width);
      const [stage, toPhoto, toAr, turn] = [(await page.locator(".product-stage").boundingBox())!, await box(back), await box(ar), await box(locale === "vi" ? "Xoay 45°" : "Rotate 45°")];
      expect(toPhoto.y + toPhoto.height, `${back} ends above the bike at ${width}`).toBeLessThanOrEqual(stage.y);
      expect(toAr.x + toAr.width, `the AR label ends on the screen at ${width}`).toBeLessThanOrEqual(width);
      expect(turn.x + turn.width, `the turn button ends before ${back} at ${width}`).toBeLessThan(toPhoto.x);
      expect(toAr.y + toAr.height, `the AR button ends above the others at ${width}`).toBeLessThanOrEqual(Math.min(toPhoto.y, turn.y));
      for (const { height } of [toPhoto, toAr, turn]) expect(height).toBeGreaterThanOrEqual(44);
    }
  });
}

test("a bike page keeps its photo when the browser has no WebGL", async ({ page }) => {
  await page.addInitScript(() => { HTMLCanvasElement.prototype.getContext = () => null; });
  await page.goto("/bikes/specialized-sirrus-x-2-0");
  await expect(page.getByText("Không tải được mô hình 3D. Bạn vẫn có thể xem ảnh xe.")).toBeVisible({ timeout: 30_000 });
  await expect(page.locator(".product-still .cutout")).toBeVisible();
});

test("reduced motion shows the bike's photo and offers 3D", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/bikes/specialized-sirrus-x-2-0");
  await expect(page.locator(".product-still .cutout")).toBeVisible();
  await page.waitForLoadState("networkidle");
  await expect(page.locator(".model")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Mở mô hình 3D" })).toBeVisible();
});
