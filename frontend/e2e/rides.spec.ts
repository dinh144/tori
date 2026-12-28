import { expect, test } from "@playwright/test";

test.use({ reducedMotion: "reduce" });

test("staff plan a ride, a customer signs up and leaves, and a cancelled one shows why", async ({ page, browser, baseURL }, info) => {
  const name = `Vòng thử ${info.project.name} ${info.repeatEachIndex}`;
  const headers = { Origin: baseURL! };
  const enter = (one: typeof page, email: string) => one.request.post("/api/auth/login", { headers, data: { email, password: "aftercare-fixture" } });
  const narrow = async (one: typeof page) => expect(await one.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(one.viewportSize()!.width);

  expect((await enter(page, "delivery-admin@example.test")).status()).toBe(200);
  await page.goto("/admin/rides");
  const form = page.locator("form").filter({ has: page.getByRole("heading", { name: "Tạo chuyến" }) });
  await form.getByLabel("Tên tiếng Việt").fill(name);
  await form.getByLabel("Tên tiếng Anh").fill("Test loop");
  await form.getByLabel("Giới thiệu tiếng Việt").fill("Đạp chậm quanh hồ.");
  await form.getByLabel("Giới thiệu tiếng Anh").fill("An easy loop.");
  await form.getByLabel("Ngày giờ xuất phát (giờ Việt Nam)").fill("2020-01-01T06:00");
  await form.getByLabel("Thời gian đi (phút)").fill("90");
  await form.getByLabel("Quãng đường (km)").fill("20");
  await form.getByLabel("Số chỗ").fill("2");
  await form.getByRole("button", { name: "Tạo chuyến" }).click();
  await expect(form.getByRole("alert")).toHaveText("Giờ xuất phát phải ở tương lai.");
  await expect(form.getByLabel("Tên tiếng Việt")).toHaveValue(name);
  const day = new Date(Date.now() + (info.project.name.length + 30) * 86_400_000).toISOString().slice(0, 10);
  await form.getByLabel("Ngày giờ xuất phát (giờ Việt Nam)").fill(`${day}T06:30`);
  await form.getByRole("button", { name: "Tạo chuyến" }).click();
  const managed = page.getByRole("list", { name: "Các chuyến" }).getByRole("listitem").filter({ hasText: name });
  await expect(managed).toContainText("06:30");
  await expect(managed).toContainText("0/2 người đã đăng ký");

  const buyer = await (await browser.newContext({ baseURL, reducedMotion: "reduce", viewport: page.viewportSize() })).newPage();
  await buyer.goto("/stores");
  await buyer.getByRole("link", { name: "Đăng ký chuyến đạp chung" }).first().click();
  await expect(buyer.getByRole("heading", { level: 1, name: "Đạp xe cùng Tori" })).toBeVisible();
  const card = buyer.getByRole("list", { name: "Chuyến sắp tới" }).getByRole("listitem").filter({ hasText: name });
  await expect(card.getByRole("button", { name: `Đăng ký: ${name}` })).toBeDisabled();
  await expect(buyer.getByRole("link", { name: "Đăng nhập tài khoản khách hàng để đăng ký" })).toBeVisible();
  expect((await enter(buyer, `voter-${info.project.name}@example.test`)).status()).toBe(200);
  await buyer.goto("/account");
  await buyer.getByRole("link", { name: "Chuyến đạp chung", exact: true }).click();
  await card.getByRole("button", { name: `Đăng ký: ${name}` }).press("Enter");
  await expect(card).toContainText("Bạn đã đăng ký");
  await expect(card).toContainText("Còn 1/2 chỗ");
  await buyer.reload();
  await card.getByRole("button", { name: `Hủy đăng ký: ${name}` }).click();
  await expect(card).toContainText("Còn 2/2 chỗ");
  await card.getByRole("button", { name: `Đăng ký: ${name}` }).click();
  await expect(card).toContainText("Bạn đã đăng ký");
  await narrow(buyer);
  await buyer.screenshot({ path: info.outputPath("rides.png"), fullPage: true });

  await page.reload();
  await expect(managed).toContainText("1/2 người đã đăng ký");
  await managed.getByText("Danh sách email").click();
  await expect(managed).toContainText(`voter-${info.project.name}@example.test`);
  await managed.locator("summary", { hasText: "Sửa chuyến" }).click();
  await managed.getByLabel("Quãng đường (km)").fill("25");
  // The list on the page is out of date until its answer comes: a second change waits for it.
  let answer = () => {};
  const late = new Promise<void>((resolve) => { answer = resolve; });
  await page.route("**/api/staff/rides?v=*", async (route) => { await late; await route.continue(); });
  await managed.getByRole("button", { name: "Lưu thay đổi" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Đã lưu chuyến." })).toHaveCount(1);
  await expect(managed.getByRole("button", { name: "Lưu thay đổi" })).toBeDisabled();
  answer();
  await expect(managed).toContainText("25 km");
  await page.unroute("**/api/staff/rides?v=*");
  await managed.locator("summary", { hasText: "Hủy chuyến" }).click();
  await managed.getByLabel("Lý do (người đã đăng ký đọc được)").fill("Dự báo có bão.");
  await narrow(page);
  await page.screenshot({ path: info.outputPath("manage.png"), fullPage: true });
  await managed.getByRole("button", { name: "Hủy chuyến này" }).click();
  await expect(managed).toContainText("Lý do: Dự báo có bão.");

  await buyer.reload();
  await expect(card).toContainText("Cửa hàng đã hủy chuyến này. Lý do: Dự báo có bão.");
  await expect(card.getByRole("button")).toHaveCount(0);
  await buyer.getByRole("combobox", { name: "Ngôn ngữ" }).selectOption("en");
  await expect(buyer.getByRole("heading", { level: 1, name: "Ride with Tori" })).toBeVisible();
  await narrow(buyer);
  await buyer.screenshot({ path: info.outputPath("cancelled-en.png"), fullPage: true });
  await buyer.context().close();
});
