import { expect, test } from "@playwright/test";
import { join } from "node:path";
import { painted } from "./painted";

test("category search keeps an open editor and its draft", async ({ page }) => {
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
  await page.route((url) => url.pathname === "/api/admin/categories", (route) => route.fulfill({ json: [
    { code: "city", name_vi: "Thành phố", name_en: "City", retired: false },
    { code: "family", name_vi: "Gia đình", name_en: "Family", retired: false },
  ] }));
  await page.goto("/admin/categories");
  await page.getByRole("button", { name: /city/ }).click();
  const name = page.getByRole("form", { name: "city" }).getByLabel("Tên tiếng Việt");
  await name.fill("Xe thành phố");
  await page.getByLabel("Tìm danh mục").fill("gia dinh");
  await expect(name).toHaveValue("Xe thành phố");
  await expect(page.getByRole("button", { name: /family/ })).toBeVisible();
});

test("category management creates, renames, and retires a bilingual category", async ({ page }, info) => {
  await page.emulateMedia({ colorScheme: "light", reducedMotion: "reduce" });
  const categories = [{ code: "city", name_vi: "Thành phố", name_en: "City", retired: false }];
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
  await page.route((url) => url.pathname.startsWith("/api/admin/categories"), (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (request.method() === "GET") return route.fulfill({ json: categories });
    if (path === "/api/admin/categories") {
      const category = { ...request.postDataJSON(), retired: false };
      categories.push(category);
      return route.fulfill({ status: 201, json: category });
    }
    const category = categories.find(({ code }) => code === "family")!;
    if (request.method() === "PATCH") Object.assign(category, request.postDataJSON());
    else category.retired = true;
    return route.fulfill({ json: category });
  });
  await page.goto("/admin/categories");
  await page.getByRole("button", { name: "Thêm danh mục" }).press("Enter");
  await expect(page.getByLabel("Mã danh mục (ví dụ: xe-gap)")).toBeFocused();
  await page.getByLabel("Mã danh mục (ví dụ: xe-gap)").fill("family");
  await page.getByLabel("Tên tiếng Việt").first().fill("Gia đình");
  await page.getByLabel("Tên tiếng Anh").first().fill("Family");
  await page.getByRole("button", { name: "Thêm danh mục" }).press("Enter");
  const form = page.getByRole("form", { name: "family" });
  await expect(form.getByRole("heading", { name: "Gia đình" })).toBeVisible();
  const row = page.getByRole("button", { name: /family/ });
  await expect(row).toBeFocused();
  await expect(row).toHaveAttribute("aria-expanded", "true");
  await form.getByLabel("Tên tiếng Việt").fill("Cả nhà");
  await form.getByLabel("Tên tiếng Anh").fill("Whole family");
  await form.getByRole("button", { name: "Lưu tên" }).press("Enter");
  await expect(form.getByRole("heading", { name: "Cả nhà" })).toBeVisible();
  expect(categories[1].name_en).toBe("Whole family");
  await form.getByRole("button", { name: "Ngừng dùng" }).press("Enter");
  await expect(form.getByText("family · Đã ngừng dùng")).toBeVisible();
  await form.getByRole("button", { name: "Đóng" }).press("Enter");
  await expect(form).toHaveCount(0);
  await expect(row).toBeFocused();
  // The search reads Vietnamese without its marks.
  await page.getByLabel("Tìm danh mục").fill("thanh pho");
  await expect(row).toHaveCount(0);
  await expect(page.getByRole("button", { name: /city/ })).toBeVisible();
  await page.getByLabel("Tìm danh mục").fill("");
  await row.click();
  if (info.project.name === "desktop") {
    await page.evaluate(() => localStorage.setItem("tori-locale", "en"));
    await page.reload();
    await row.click();
    await expect(page.getByRole("heading", { name: "Whole family" })).toBeVisible();
  }
  const directory = process.env.TORI_ADMIN_SCREENSHOTS;
  for (const theme of ["light", "dark"]) {
    if (theme === "dark") {
      const account = page.getByRole("button", { name: /^(Tài khoản|Account)$/ });
      await account.click();
      await page.getByRole("button", { name: /Giao diện tối|Dark theme/ }).click();
      await page.keyboard.press("Escape");
    }
    await expect(page.locator(".admin-shell")).toHaveAttribute("data-admin-theme", theme);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(await page.evaluate(() => innerWidth));
    const file = `categories-${info.project.name}-${theme}.png`;
    await painted(page);
    await page.screenshot({ path: directory ? join(directory, file) : info.outputPath(file), fullPage: true });
  }
});
