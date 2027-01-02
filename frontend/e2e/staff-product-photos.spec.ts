import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";
import { join } from "node:path";
import { painted } from "./painted";

/** The settings are in the account menu, and in the staff menu on a phone. */
async function toggleTheme(page: Page) {
  const toggle = page.getByRole("button", { name: /^(Giao diện tối|Dark theme)$/ });
  await page.getByRole("button", { name: /^(Tài khoản|Account|Mở menu|Open menu)$/ }).click();
  await toggle.click();
  await page.keyboard.press("Escape");
  await expect(toggle).toBeHidden();
}

test("product photos upload, reorder, edit alt text, and retire by keyboard", async ({ page }, info) => {
  await page.emulateMedia({ colorScheme: "light", reducedMotion: "reduce" });
  const api = "/api/admin/products/road-bike/photos";
  const image = "/api/catalogue/photos";
  const first = { id: "first", url: `${image}/first`, alt_vi: "Xe nhìn ngang", alt_en: "Bike from the side", retired: false };
  let photos = [first];
  const png = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aA1sAAAAASUVORK5CYII=", "base64");
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
  await page.route(`**${image}/*`, (route) => route.fulfill({
    path: route.request().url().endsWith("/first") ? "public/pilot/city-side.webp" : "public/pilot/city-poster.webp",
    contentType: "image/webp",
  }));
  await page.route((url) => url.pathname.startsWith(api), (route) => {
    const request = route.request();
    const url = new URL(request.url());
    if (request.method() === "GET") return route.fulfill({ json: [...photos].sort((left, right) => Number(left.retired) - Number(right.retired)) });
    if (url.pathname === api) {
      expect(request.postDataBuffer()).toEqual(png);
      const photo = { id: "second", url: `${image}/second`, alt_vi: url.searchParams.get("alt_vi")!, alt_en: url.searchParams.get("alt_en")!, retired: false };
      photos.push(photo);
      return route.fulfill({ status: 201, json: photo });
    }
    if (request.method() === "PUT") {
      const data: { previous: string[]; ids: string[] } = request.postDataJSON();
      expect(data.previous).toEqual(["first", "second"]);
      photos = data.ids.map((id) => photos.find((photo) => photo.id === id)!);
      return route.fulfill({ json: photos });
    }
    const photo = photos.find(({ id }) => id === "second")!;
    if (request.method() === "PATCH") Object.assign(photo, request.postDataJSON());
    else photo.retired = true;
    return route.fulfill({ json: photo });
  });
  await page.goto("/admin/products/road-bike/photos");
  await page.getByLabel("Tệp ảnh").setInputFiles({ name: "photo.png", mimeType: "image/png", buffer: png });
  await page.getByLabel("Mô tả ảnh tiếng Việt").first().fill("Khung xe");
  await page.getByLabel("Mô tả ảnh tiếng Anh").first().fill("Bike frame");
  const send = page.getByRole("button", { name: "Tải ảnh lên" });
  // A key on a button that is still switched off does nothing, and `press` does not wait for it.
  await expect(send).toBeEnabled();
  await send.press("Enter");
  const second = page.getByRole("form", { name: "Ảnh 2" });
  await expect(second.getByRole("img", { name: "Khung xe" })).toBeVisible();
  await second.getByRole("button", { name: "Đưa lên" }).press("Enter");
  const top = page.getByRole("form", { name: "Ảnh 1" });
  await expect(top.getByRole("img", { name: "Khung xe" })).toBeVisible();
  await top.getByLabel("Mô tả ảnh tiếng Việt").fill("Khung xe màu đen");
  await top.getByLabel("Mô tả ảnh tiếng Anh").fill("Black bike frame");
  await top.getByRole("button", { name: "Lưu mô tả" }).press("Enter");
  await expect(top.getByRole("img", { name: "Khung xe màu đen" })).toBeVisible();
  expect(photos[0].alt_en).toBe("Black bike frame");
  await top.getByRole("button", { name: "Ngừng dùng" }).press("Enter");
  await expect(second).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Mở ảnh 1, ảnh bìa: Xe nhìn ngang" })).toHaveAttribute("aria-pressed", "true");
  await page.getByText("Ảnh đã ngừng dùng (1)").click();
  await expect(page.getByRole("img", { name: "Khung xe màu đen" })).toBeVisible();
  if (info.project.name === "desktop") {
    await page.evaluate(() => localStorage.setItem("tori-locale", "en"));
    await page.reload();
    await page.getByText("Retired photos (1)").click();
    await expect(page.getByRole("img", { name: "Black bike frame" })).toBeVisible();
  }
  const directory = process.env.TORI_ADMIN_SCREENSHOTS;
  for (const theme of ["light", "dark"]) {
    if (theme === "dark") await toggleTheme(page);
    await expect(page.locator(".admin-shell")).toHaveAttribute("data-admin-theme", theme);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(await page.evaluate(() => innerWidth));
    const file = `photos-${info.project.name}-${theme}.png`;
    await painted(page);
    await page.screenshot({ path: directory ? join(directory, file) : info.outputPath(file), fullPage: true });
  }
});

test("a photo picked before the gallery has loaded is kept", async ({ page }) => {
  let answer = () => {};
  const held = new Promise<void>((resolve) => { answer = resolve; });
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
  await page.route("**/api/admin/products/road-bike/photos", async (route) => { await held; await route.fulfill({ json: [] }); });
  await page.goto("/admin/products/road-bike/photos");
  await page.getByLabel("Tệp ảnh").setInputFiles({ name: "early.png", mimeType: "image/png", buffer: Buffer.from("early") });
  await expect(page.getByRole("group", { name: "early.png" })).toBeVisible();
  const send = page.getByRole("button", { name: "Tải ảnh lên" });
  await expect(send).toBeDisabled();
  answer();
  await expect(send).toBeEnabled();
  await expect(page.getByRole("group", { name: "early.png" })).toBeVisible();
});

test("several photos go one after another, wait for a busy server and keep a failed file", async ({ page }, info) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  const api = "/api/admin/products/road-bike/photos";
  const png = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aA1sAAAAASUVORK5CYII=", "base64");
  const sent: string[] = [];
  let busy = 1;
  let inFlight = 0;
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
  await page.route("**/api/catalogue/photos/*", (route) => route.fulfill({ body: png, contentType: "image/png" }));
  await page.route((url) => url.pathname === api, async (route) => {
    const request = route.request();
    if (request.method() === "GET") return route.fulfill({ json: [] });
    const alt = new URL(request.url()).searchParams.get("alt_en")!;
    sent.push(alt);
    expect(inFlight++).toBe(0);
    await new Promise((done) => setTimeout(done, 100));
    inFlight -= 1;
    if (alt === "one" && busy-- > 0) return route.fulfill({ status: 503, json: { detail: "Another photo is being processed" } });
    if (alt === "two") return route.fulfill({ status: 422, json: { detail: "bad" } });
    return route.fulfill({ status: 201, json: { id: alt, url: `/api/catalogue/photos/${alt}`, alt_vi: alt, alt_en: alt, retired: false } });
  });
  await page.goto("/admin/products/road-bike/photos");
  const submit = page.getByRole("button", { name: "Tải ảnh lên", exact: true });
  await expect(submit).toHaveCount(0);

  // The button opens the picker from the keyboard.
  const chooser = page.waitForEvent("filechooser");
  await page.getByRole("button", { name: "Chọn ảnh" }).press("Enter");
  await (await chooser).setFiles([{ name: "one.png", mimeType: "image/png", buffer: png }, { name: "note.gif", mimeType: "image/gif", buffer: png }]);
  await expect(page.getByRole("status").filter({ hasText: "note.gif" })).toBeVisible();

  // A dropped file joins the queue.
  const dropped = await page.evaluateHandle((bytes) => {
    const data = new DataTransfer();
    data.items.add(new File([new Uint8Array(bytes)], "two.png", { type: "image/png" }));
    return data;
  }, [...png]);
  await page.getByText("Kéo ảnh vào đây").dispatchEvent("drop", { dataTransfer: dropped });
  await page.getByLabel("Tệp ảnh").setInputFiles({ name: "three.png", mimeType: "image/png", buffer: png });

  // Both descriptions are required before anything is sent.
  await submit.press("Enter");
  expect(sent).toEqual([]);
  for (const name of ["one", "two", "three"]) {
    const item = page.getByRole("group", { name: `${name}.png` });
    await item.getByLabel("Mô tả ảnh tiếng Việt").fill(name);
    await item.getByLabel("Mô tả ảnh tiếng Anh").fill(name);
  }
  const directory = process.env.TORI_ADMIN_SCREENSHOTS;
  const picture = async (name: string) => {
    for (const theme of ["light", "dark"]) {
      if (theme === "dark") await toggleTheme(page);
      await expect(page.locator(".admin-shell")).toHaveAttribute("data-admin-theme", theme);
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(await page.evaluate(() => innerWidth));
      const file = `${name}-${info.project.name}-${theme}.png`;
      await painted(page);
      await page.screenshot({ path: directory ? join(directory, file) : info.outputPath(file), fullPage: true });
    }
    await toggleTheme(page);
  };
  await expect(page.getByRole("group", { name: "one.png" }).getByText("1 KB")).toBeVisible();
  await picture("upload-queue");
  await submit.press("Enter");

  await expect(page.getByRole("status").filter({ hasText: "Đã tải 2 ảnh, 1 ảnh chưa tải được." })).toBeVisible({ timeout: 10_000 });
  expect(sent).toEqual(["one", "one", "two", "three"]);
  await expect(page.getByRole("group", { name: "two.png" }).getByRole("alert")).toContainText("JPEG hoặc PNG");
  await expect(page.getByRole("group", { name: "one.png" })).toHaveCount(0);
  await expect(page.getByRole("img", { name: "three" })).toBeVisible();
  await picture("upload-failed");
  await page.getByRole("button", { name: "Bỏ two.png" }).press("Enter");
  await expect(submit).toHaveCount(0);
});
