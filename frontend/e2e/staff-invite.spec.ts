import { expect, test } from "@playwright/test";

const password = "a-long-test-password";

test("a person is invited, works, and is signed out by a lock", async ({ page, browser, baseURL }, info) => {
  const email = `invited-${info.project.name}-${Date.now()}@example.test`;
  const shot = async (target: typeof page, name: string) => {
    for (const colorScheme of ["light", "dark"] as const) {
      await target.emulateMedia({ colorScheme, reducedMotion: "reduce" });
      await target.screenshot({ path: info.outputPath(`${name}-${colorScheme}.png`), fullPage: name !== "invite" });
    }
    expect(await target.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  };
  const login = await page.request.post("/api/auth/login", {
    headers: { origin: baseURL! }, data: { email: "delivery-admin@example.test", password: "aftercare-fixture" },
  });
  expect(login.ok()).toBe(true);
  await page.goto("/admin/users");
  const panel = page.locator(".admin-panel", { has: page.getByRole("heading", { name: "Mời nhân viên" }) });
  await panel.getByLabel("Email").fill(email);
  await panel.getByLabel("Cửa hàng").selectOption({ index: 1 });
  await panel.getByLabel("Lý do").fill("Nhân viên mới");
  // The keyboard alone sends it.
  await panel.getByLabel("Lý do").press("Enter");
  const link = await panel.getByLabel("Liên kết mời").inputValue();
  await expect(panel.getByRole("button", { name: `Rút lời mời của ${email}` })).toBeVisible();
  const store = await panel.getByLabel("Cửa hàng").getByRole("option").nth(1).textContent();
  await expect(panel.getByRole("listitem").filter({ hasText: email })).toContainText(`Nhân viên · ${store} · hết hạn`);
  await shot(page, "invite");

  const context = await browser.newContext({ ...info.project.use, baseURL });
  const person = await context.newPage();
  await person.goto(link);
  await expect(person).toHaveURL(/\/account\/staff-invite$/);
  await person.getByLabel("Mật khẩu mới").fill(password);
  await shot(person, "accept");
  await person.getByRole("button", { name: "Nhận lời mời" }).click();
  await expect(person.getByRole("status")).toContainText("Đã tạo tài khoản nhân viên");
  await expect(person.getByRole("status")).toBeFocused();
  await expect(person).toHaveTitle("Nhận lời mời làm nhân viên | Tori");
  await person.getByRole("status").getByRole("link", { name: "Đăng nhập" }).click();
  await person.locator("input[type=email]").fill(email);
  await person.locator("input[type=password]").fill(password);
  await person.locator("input[type=password]").press("Enter");
  await expect(person).toHaveURL(/\/admin\/orders$/);
  await person.goto("/account");
  await person.getByRole("link", { name: "Mở trang quản lý" }).click();
  await expect(person).toHaveURL(/\/admin\/orders$/);
  expect((await person.request.get("/api/admin/desk-stores")).status()).toBe(200);

  await page.getByRole("searchbox").fill(email);
  await page.getByRole("searchbox").press("Enter");
  const row = page.locator(".admin-panel", { has: page.getByRole("heading", { name: email }) });
  await row.getByLabel("Lý do khóa").fill("Nghỉ việc");
  await shot(page, "lock");
  await row.getByRole("button", { name: "Khóa tài khoản" }).click();
  await expect(row).toContainText("Đã khóa");
  await expect(row.getByRole("button", { name: "Mở khóa" })).toBeVisible();
  expect((await person.request.get("/api/me")).status()).toBe(401);
  await expect(row.getByLabel("Vai trò").getByRole("option")).toHaveText(["Khách hàng"]);
  await row.getByLabel("Lý do", { exact: true }).fill("Không làm ở đây nữa");
  await row.getByRole("button", { name: "Lưu vai trò" }).click();
  await expect(row).toContainText("Khách hàng · Đang hoạt động");
  await context.close();
});
