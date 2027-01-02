import { expect, test } from "@playwright/test";

const pair = "/compare?bike=trek-fx-2-gen-4&bike=giant-escape-disc-2";
const three = /\/(?:models\/|draco\/|(?:assets|src)\/(?:model-scene|three(?:[.-])|GLTFLoader))/;

test("leaving repeated 3D comparisons does not accumulate detached canvases", async ({ page }) => {
  test.setTimeout(120_000);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto(pair);
  const region = page.getByRole("region", { name: "Hai xe, cùng góc nhìn" });
  const toggle = region.getByRole("button", { name: "Góc nhìn 3D" });
  for (let visit = 0; visit < 3; visit++) {
    await toggle.click();
    await expect(region.locator("[data-triangles]")).toHaveCount(2, { timeout: 50_000 });
    await region.locator("canvas").evaluateAll((canvases) => {
      const state = window as Window & { comparisonCanvases?: WeakRef<Element>[] };
      (state.comparisonCanvases ??= []).push(...canvases.map((canvas) => new WeakRef(canvas)));
    });
    await toggle.click();
    await expect(region.locator("canvas")).toHaveCount(0);
  }
  await page.evaluate(() => {
    window.history.pushState(null, "", "/privacy");
    window.dispatchEvent(new PopStateEvent("popstate"));
  });
  await expect(region).toHaveCount(0);
  const session = await page.context().newCDPSession(page);
  await expect.poll(async () => {
    await session.send("HeapProfiler.collectGarbage");
    return page.evaluate(() => (window as Window & { comparisonCanvases: WeakRef<Element>[] }).comparisonCanvases.filter((canvas) => canvas.deref()).length);
  }, { timeout: 12_000 }).toBeLessThanOrEqual(1);
});

test("3D is opt-in and both bikes use the selected keyboard angle", async ({ page }) => {
  test.setTimeout(90_000);
  await page.emulateMedia({ reducedMotion: "reduce" });
  const requests: string[] = [];
  page.on("request", (request) => {
    const path = new URL(request.url()).pathname;
    if (three.test(path)) requests.push(path);
  });
  await page.goto(pair);
  const section = page.getByRole("region", { name: "Hai xe, cùng góc nhìn" });
  const toggle = section.getByRole("button", { name: "Góc nhìn 3D" });
  await expect(toggle).toBeVisible();
  await page.waitForLoadState("networkidle");
  expect(requests).toEqual([]);
  await expect(section.getByRole("img")).toHaveCount(2);
  await expect(section.getByRole("link")).toHaveCount(2);
  await toggle.focus();
  await page.keyboard.press("Enter");
  const quarter = section.getByRole("button", { name: "Góc chéo" });
  await expect(quarter).toBeVisible({ timeout: 50_000 });
  const scenes = section.locator("[data-triangles]");
  await expect(scenes).toHaveCount(2);
  for (const scene of await scenes.all()) await expect(scene.locator("canvas")).toBeVisible();
  await expect(section.locator('[data-orbit="0deg 90deg auto"]')).toHaveCount(2);
  for (const scene of await scenes.all()) {
    const triangles = Number(await scene.getAttribute("data-triangles"));
    expect(triangles).toBeGreaterThan(1000);
    expect(triangles).toBeLessThanOrEqual(60_000);
  }
  await expect.poll(() => requests.filter((path) => path.endsWith(".glb")).length).toBe(2);
  await quarter.focus();
  await page.keyboard.press("Space");
  await expect(quarter).toHaveAttribute("aria-pressed", "true");
  await expect(section.locator('[data-orbit="45deg 75deg auto"]')).toHaveCount(2);
  const right = section.locator('.compare-three-stage[data-ready]').last();
  await right.focus();
  await page.keyboard.press("ArrowLeft");
  await expect(section.locator('[data-orbit="60deg 75deg auto"]')).toHaveCount(2);
  await right.scrollIntoViewIfNeeded();
  const bounds = (await right.boundingBox())!;
  const mouseX = bounds.x + bounds.width / 2;
  const mouseY = bounds.y + bounds.height / 2;
  await page.mouse.move(mouseX, mouseY);
  await page.mouse.down();
  await page.mouse.move(mouseX + 40, mouseY);
  await page.mouse.up();
  await expect(section.locator('[data-orbit="42deg 75deg auto"]')).toHaveCount(2);
  const reducedOrbits = await section.evaluate((node) => new Promise<string[]>((resolve) => {
    const read = () => Array.from(node.querySelectorAll<HTMLElement>("[data-orbit]"), (scene) => scene.dataset.orbit!);
    const frames = [read().join("|")];
    const started = performance.now();
    function sample(time: number) {
      frames.push(read().join("|"));
      if (time - started >= 500) resolve([...new Set(frames)]);
      else requestAnimationFrame(sample);
    }
    requestAnimationFrame(sample);
  }));
  expect(reducedOrbits).toEqual(["42deg 75deg auto|42deg 75deg auto"]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await toggle.focus();
  await page.keyboard.press("Enter");
  await expect(toggle).toBeFocused();
  await expect(section.getByRole("img")).toHaveCount(2);
  await expect(scenes).toHaveCount(0);
  await expect(page.getByRole("table", { name: "So sánh xe đạp." })).toBeVisible();
});

test("both panes drive a shared opening, live drag and inertial release", async ({ page }) => {
  test.setTimeout(90_000);
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.goto(pair);
  const section = page.getByRole("region", { name: "Hai xe, cùng góc nhìn" });
  await section.evaluate((node) => {
    const views: string[][] = [];
    Object.assign(node, { views });
    new MutationObserver(() => {
      const frame = Array.from(node.querySelectorAll<HTMLElement>("[data-ready] [data-orbit]"), (scene) => scene.dataset.orbit!);
      if (frame.length === 2) views.push(frame);
    }).observe(node, { attributeFilter: ["data-orbit", "data-ready"], childList: true, subtree: true });
  });
  await section.getByRole("button", { name: "Góc nhìn 3D" }).click();
  await expect(page.getByRole("table", { name: "So sánh xe đạp." })).toBeVisible();
  const scenes = section.locator("[data-orbit]");
  await expect(section.locator('[data-orbit="45deg 75deg auto"]')).toHaveCount(2, { timeout: 50_000 });
  const samples = () => section.evaluate((node) => (node as HTMLElement & { views: string[][] }).views);
  const opening = await samples();
  expect(opening.some(([orbit]) => {
    const yaw = Number.parseFloat(orbit);
    return yaw > 0 && yaw < 45;
  })).toBe(true);
  const panes = section.locator(".compare-three-stage[data-ready]");
  const front = section.getByRole("button", { name: "Chính diện" });
  await panes.last().evaluate((pane) => {
    const button = pane.closest("section")!.querySelector<HTMLButtonElement>(".compare-three-presets button:last-child")!;
    button.click();
    const observer = new MutationObserver(() => {
      observer.disconnect();
      pane.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true, button: 0, isPrimary: true, pointerId: 1 }));
      pane.dispatchEvent(new PointerEvent("pointerup", { bubbles: true, button: 0, isPrimary: true, pointerId: 1 }));
    });
    observer.observe(pane, { subtree: true, attributes: true, attributeFilter: ["data-orbit"] });
    Object.defineProperty(pane, "setPointerCapture", { configurable: true, value: () => {} });
  });
  await expect(front).toHaveAttribute("aria-pressed", "true");
  await expect(section.locator('[data-orbit="90deg 90deg auto"]')).toHaveCount(2);
  await panes.last().evaluate((pane) => Reflect.deleteProperty(pane, "setPointerCapture"));
  for (const [index, direction] of [1, -1].entries()) {
    const pane = panes.nth(index);
    await pane.scrollIntoViewIfNeeded();
    const bounds = (await pane.boundingBox())!;
    const mouseX = Math.round(bounds.x + bounds.width / 2);
    const mouseY = Math.round(bounds.y + bounds.height / 2);
    await page.mouse.move(mouseX, mouseY);
    const before = await scenes.first().getAttribute("data-orbit");
    await pane.evaluate((node) => {
      node.addEventListener("gotpointercapture", (event) => Object.assign(node, { pointerId: (event as PointerEvent).pointerId }), { once: true });
    });
    await page.mouse.down();
    await page.mouse.move(mouseX + direction * 12, mouseY);
    await pane.evaluate((node, { x, y }) => {
      const pointerId = (node as HTMLElement & { pointerId: number }).pointerId;
      const pointer = { bubbles: true, pointerId, pointerType: "mouse", isPrimary: true, clientX: x, clientY: y };
      node.dispatchEvent(new PointerEvent("pointermove", { ...pointer, buttons: 1 }));
      node.dispatchEvent(new PointerEvent("pointerup", pointer));
    }, { x: mouseX + direction * 28, y: mouseY });
    await page.mouse.up();
    const yaw = Number.parseFloat(before!);
    const live = `${Number((yaw - direction * 28 * .45).toFixed(3))}deg ${before!.split(" ").slice(1).join(" ")}`;
    expect((await samples()).some(([orbit]) => orbit === live)).toBe(true);
    await expect.poll(async () => scenes.first().getAttribute("data-orbit")).not.toBe(live);
    const side = section.getByRole("button", { name: "Ngang", exact: true });
    await side.click();
    await expect(section.locator('[data-orbit="0deg 90deg auto"]')).toHaveCount(2);
  }
  await panes.first().focus();
  await page.keyboard.press("ArrowRight");
  await expect(section.locator('[data-orbit="-15deg 90deg auto"]')).toHaveCount(2);
  expect((await samples()).every(([left, right]) => left === right)).toBe(true);
});

test("an unavailable model falls back to both photos and keeps the table", async ({ page }) => {
  await page.route("**/models/trek-fx-2-gen-4.glb", (route) => route.abort());
  await page.goto(pair);
  const section = page.getByRole("region", { name: "Hai xe, cùng góc nhìn" });
  await section.getByRole("button", { name: "Góc nhìn 3D" }).click();
  await expect(section.getByRole("status")).toContainText("Không tải được 3D");
  await expect(section.getByRole("img")).toHaveCount(2);
  await expect(page.getByRole("table", { name: "So sánh xe đạp." })).toBeVisible();
  await page.goto(`${pair}&bike=giant-defy-advanced-2`);
  await expect(page.getByRole("table", { name: "So sánh xe đạp." })).toBeVisible();
  await expect(section).toHaveCount(0);
});

test("a pre-owned bike without a model compares as a photo without loading 3D", async ({ page }) => {
  const slug = "used-compare-bike";
  const name = "Inspected pre-owned bike";
  const photo = "/cutouts/giant-escape-disc-2.webp";
  const requests: string[] = [];
  page.on("request", (request) => {
    const path = new URL(request.url()).pathname;
    if (three.test(path)) requests.push(path);
  });
  await page.route((url) => url.pathname === `/api/bikes/${slug}`, (route) => route.fulfill({ json: {
    slug, name, category: "city", specs: {}, variants: [], provenance: {},
    photos: [{ url: photo, alt: name }], pre_owned: { unit_code: "USED-COMPARE" }, media: null,
  } }));
  await page.goto(`/compare?bike=${slug}&bike=giant-escape-disc-2`);
  const table = page.getByRole("table", { name: "So sánh xe đạp." });
  await expect(table.getByRole("img", { name })).toBeVisible();
  await expect(table.getByRole("img", { name })).toHaveAttribute("src", photo);
  await expect(table.getByRole("link", { name })).toBeVisible();
  await expect(page.getByRole("button", { name: "Góc nhìn 3D" })).toHaveCount(0);
  await page.waitForLoadState("networkidle");
  expect(requests).toEqual([]);
});
