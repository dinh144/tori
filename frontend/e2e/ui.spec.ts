import { expect, test as base } from "@playwright/test";
import { createServer } from "vite";

/** Opens the shop's own components on a page of their own, with the real theme. */
const test = base.extend({
  baseURL: async ({}, use, info) => {
    const server = await createServer({
      // Parallel workers would otherwise rewrite one shared dependency cache under each other.
      cacheDir: `node_modules/.vite-e2e-${info.parallelIndex}`,
      plugins: [{ name: "ui-fixture", transformIndexHtml: { order: "pre", handler: (html) => html.replace("/src/main.tsx", "/e2e/ui.fixture.tsx") } }],
      server: { host: "127.0.0.1", port: 0 },
    });
    try {
      await server.listen();
      await use(server.resolvedUrls!.local[0]);
    } finally {
      await server.close();
    }
  },
});

test.beforeEach(async ({ page }) => {
  await page.goto("/");
  // The first visit compiles the page.
  await page.getByRole("button", { name: "Lưu" }).waitFor({ timeout: 25_000 });
});

test("a disabled or loading button sends nothing and says why", async ({ page }) => {
  const blocked = page.getByRole("button", { name: "Đặt lịch" });
  await expect(blocked).toBeDisabled();
  await page.getByRole("textbox", { name: "Tên" }).press("Tab");
  await expect(blocked).toBeFocused();
  await expect(page.getByRole("tooltip")).toHaveText("Chưa chọn cửa hàng");

  await page.getByRole("textbox", { name: "Tên" }).press("Enter");
  await blocked.click({ force: true });
  await page.getByRole("button", { name: "Đang gửi" }).click({ force: true });
  await expect(page.locator("output")).toBeEmpty();

  const loading = page.getByRole("button", { name: "Đang gửi" });
  await expect(loading).toHaveAttribute("aria-busy", "true");
  // Only a busy button announces itself; an idle one adds no empty status message.
  await expect(page.getByRole("form", { name: "blocked" }).getByRole("status")).toHaveCount(1);
  await expect(page.getByRole("form", { name: "open" }).getByRole("status")).toHaveCount(0);
});

test("the main action and the plain button wear Tori's colours", async ({ page, isMobile }) => {
  const worn = (name: string) => page.getByRole("button", { name, exact: true }).evaluate((button) => {
    const probe = document.body.appendChild(document.createElement("i"));
    const colour = (token: string) => { probe.style.color = `var(${token})`; return getComputedStyle(probe).color; };
    const look = { main: getComputedStyle(button).backgroundColor === colour("--primary"), plain: getComputedStyle(button).backgroundColor === colour("--panel") };
    probe.remove();
    return look;
  });
  expect(await worn("Gửi")).toEqual({ main: true, plain: false });
  expect(await worn("Cất bài")).toEqual({ main: false, plain: true });
  // DESIGN.md: controls are at least 48 px high on compact screens and 44 px on desktop.
  for (const name of ["Gửi", "Cất bài"]) expect((await page.getByRole("button", { name, exact: true }).boundingBox())!.height).toBeGreaterThanOrEqual(isMobile ? 48 : 44);
});

test("a field shows and announces its error, and a group sends each box", async ({ page }) => {
  const form = page.getByRole("form", { name: "open" });
  for (const [field, error] of [
    [form.getByRole("textbox", { name: "Email" }), "Email chưa đúng"],
    [form.getByRole("textbox", { name: "Ghi chú" }), "Quá dài"],
    [form.getByRole("combobox", { name: "Cỡ" }), "Hãy chọn cỡ"],
  ] as const) {
    await expect(field).toHaveAttribute("aria-invalid", "true");
    await expect(field).toHaveAccessibleDescription(error);
    await expect(form.getByText(error)).toBeVisible();
  }
  await form.getByRole("checkbox", { name: "Thứ 3" }).check();
  await form.getByRole("checkbox", { name: "Thứ 2" }).uncheck();
  await form.getByRole("textbox", { name: "Email" }).fill("a@b.vn");
  await form.getByRole("button", { name: "Gửi" }).click();
  await expect(page.locator("output")).toHaveText("email=a%40b.vn&note=&size=M&day=3&day=4");
});

test("dialog, tabs and toast work by keyboard and have names", async ({ page }) => {
  const trigger = page.getByRole("button", { name: "Xóa ảnh" });
  await trigger.press("Enter");
  const dialog = page.getByRole("dialog", { name: "Xóa ảnh này?" });
  await expect(dialog).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await expect(trigger).toBeFocused();
  await trigger.press("Enter");
  await dialog.getByRole("button", { name: "Giữ lại" }).press("Enter");
  await expect(dialog).toHaveCount(0);

  await expect(page.getByRole("tabpanel")).toHaveText("Hai đơn mới");
  await page.getByRole("tab", { name: "Mới" }).press("ArrowRight");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("tab", { name: "Xong" })).toHaveAttribute("aria-selected", "true");
  await expect(page.getByRole("tabpanel")).toHaveText("Chưa có đơn xong");

  await page.getByRole("button", { name: "Lưu" }).click();
  await expect(page.getByText("Đã lưu").first()).toBeVisible();
});

test("a question starts on the harmless answer and says what will happen", async ({ page }) => {
  const trigger = page.getByRole("button", { name: "Cất bài" });
  await trigger.press("Enter");
  const question = page.getByRole("alertdialog", { name: "Cất bài viết?" });
  await expect(question).toHaveAccessibleDescription("Không thể sửa lại.");
  await expect(question.getByRole("button", { name: "Hủy" })).toBeFocused();
  // A press beside the question is no answer.
  await page.mouse.click(5, 5);
  await expect(question).toBeVisible();
  await question.getByRole("button", { name: "Hủy" }).press("Enter");
  await expect(question).toHaveCount(0);
  await expect(trigger).toBeFocused();
});

test("a group of toggles holds the pressed one", async ({ page }) => {
  const group = page.getByRole("group", { name: "Góc nhìn" });
  await expect(group.getByRole("button", { name: "Trước" })).toHaveAttribute("aria-pressed", "true");
  await group.getByRole("button", { name: "Trước" }).press("ArrowRight");
  await expect(group.getByRole("button", { name: "Ngang" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(group.getByRole("button", { pressed: true })).toHaveText("Ngang");
  // A pressed main button looks chosen too, not like the next step.
  const colour = (name: string) => page.getByRole("button", { name, exact: true }).evaluate((button) => getComputedStyle(button).backgroundColor);
  await expect.poll(async () => await colour("Đang xem") === await colour("Ngang")).toBe(true);
});

test("the phone menu is a menu on the keyboard too", async ({ page, isMobile }) => {
  test.skip(!isMobile, "The menu button is only there on a phone");
  const trigger = page.getByRole("button", { name: "Mở menu" });
  await trigger.press("Enter");
  const menu = page.getByRole("menu", { name: "Mở menu" });
  await expect(menu.getByRole("menuitem").first()).toBeFocused();
  await page.keyboard.press("ArrowDown");
  await expect(menu.getByRole("menuitem").nth(1)).toBeFocused();
  await page.keyboard.press("End");
  await expect(menu.getByRole("menuitem").last()).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(menu).toBeHidden();
  await expect(trigger).toBeFocused();
  await trigger.press("Enter");
  await page.keyboard.press("Enter");
  await expect(menu).toBeHidden();
});
