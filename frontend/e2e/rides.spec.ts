import { expect, test } from "@playwright/test";

test.use({ reducedMotion: "reduce" });

test("staff plan a ride, a customer signs up and leaves, and a cancelled one shows why", async ({ page, browser, baseURL }, info) => {
  const name = `Vòng thử ${info.project.name} ${Date.now()}`;
  const headers = { Origin: baseURL! };
  const enter = (one: typeof page, email: string) => one.request.post("/api/auth/login", { headers, data: { email, password: "aftercare-fixture" } });
  const narrow = async (one: typeof page) => expect(await one.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(one.viewportSize()!.width);

  expect((await enter(page, "delivery-admin@example.test")).status()).toBe(200);
  await page.goto("/admin/rides");
  await page.getByRole("button", { name: "Tạo chuyến" }).click();
  const form = page.locator("form").filter({ has: page.getByRole("heading", { name: "Chuyến mới" }) });
  await form.getByLabel("Tên tiếng Việt").fill(name);
  await form.getByLabel("Tên tiếng Anh").fill("Test loop");
  await form.getByLabel("Giới thiệu tiếng Việt").fill("Đạp chậm quanh hồ.");
  await form.getByLabel("Giới thiệu tiếng Anh").fill("An easy loop.");
  await form.getByLabel("Ngày giờ xuất phát (giờ Việt Nam)").fill("2020-01-01T06:00");
  await form.getByLabel("Thời gian đi (phút)").fill("90");
  await form.getByLabel("Quãng đường (km)").fill("20");
  await form.getByLabel("Số chỗ").fill("2");
  await form.getByRole("button", { name: "Đăng chuyến" }).click();
  await expect(form.getByRole("alert")).toHaveText("Giờ xuất phát phải ở tương lai.");
  await expect(form.getByLabel("Tên tiếng Việt")).toHaveValue(name);
  const day = new Date(Date.now() + (info.project.name.length + 30) * 86_400_000).toISOString().slice(0, 10);
  await form.getByLabel("Ngày giờ xuất phát (giờ Việt Nam)").fill(`${day}T06:30`);
  await form.getByRole("button", { name: "Đăng chuyến" }).click();
  const managed = page.getByRole("list", { name: "Các chuyến" }).getByRole("listitem").filter({ hasText: name });
  await expect(managed).toContainText("06:30");
  await expect(managed).toContainText("0/2 người đã đăng ký");

  const buyer = await (await browser.newContext({ baseURL, reducedMotion: "reduce", viewport: page.viewportSize() })).newPage();
  await buyer.goto("/stores");
  await buyer.getByRole("link", { name: "Đăng ký chuyến đạp chung" }).first().click();
  await expect(buyer.getByRole("heading", { level: 1, name: "Đạp xe cùng Tori" })).toBeVisible();
  const card = buyer.getByRole("list", { name: "Chuyến sắp tới" }).getByRole("listitem").filter({ hasText: name });
  await expect(card.getByRole("link", { name: `Đăng nhập để đăng ký: ${name}` })).toBeVisible();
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
  const editor = page.locator(".ride-editor");
  const change = managed.getByRole("button", { name: "Sửa chuyến" });
  await change.click();
  await editor.getByLabel("Quãng đường (km)").fill("25");
  // The list on the page is out of date until its answer comes: a second change waits for it.
  let answer = () => {};
  const late = new Promise<void>((resolve) => { answer = resolve; });
  await page.route("**/api/staff/rides?v=*", async (route) => { await late; await route.continue(); });
  await editor.getByRole("button", { name: "Lưu thay đổi" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Đã lưu chuyến." })).toHaveCount(1);
  await expect(change).toBeFocused();
  await change.click();
  await expect(editor.getByRole("button", { name: "Lưu thay đổi" })).toBeDisabled();
  await editor.getByRole("button", { name: "Quay lại" }).click();
  answer();
  await expect(managed).toContainText("25 km");
  await page.unroute("**/api/staff/rides?v=*");
  await change.click();
  await editor.locator("summary", { hasText: "Hủy chuyến" }).click();
  await editor.getByLabel("Lý do (người đã đăng ký đọc được)").fill("Dự báo có bão.");
  await narrow(page);
  await page.screenshot({ path: info.outputPath("manage.png"), fullPage: true });
  await editor.getByRole("button", { name: "Hủy chuyến này" }).click();
  await expect(managed).toContainText("Lý do: Dự báo có bão.");

  await buyer.reload();
  await expect(card).toContainText("Cửa hàng đã hủy chuyến này. Lý do: Dự báo có bão.");
  await expect(card.getByRole("button")).toHaveCount(0);
  const menu = buyer.getByRole("button", { name: "Mở menu" });
  if (await menu.isVisible()) await menu.click();
  await buyer.getByRole("combobox", { name: "Ngôn ngữ" }).selectOption("en");
  await expect(buyer.getByRole("heading", { level: 1, name: "Ride with Tori" })).toBeVisible();
  await narrow(buyer);
  await buyer.screenshot({ path: info.outputPath("cancelled-en.png"), fullPage: true });
  await buyer.context().close();
});

const openRide = {
  id: "3a91fa11-4477-4a37-9175-5de6fac3aec2", store_id: 1, store_vi: "Tori TP. Hồ Chí Minh", store_en: "Tori Ho Chi Minh City",
  name_vi: "Vòng sông", name_en: "River loop", about_vi: "Đạp chậm dọc sông.", about_en: "An unhurried ride by the river.",
  starts_at: "2031-01-10T23:00:00Z", minutes: 90, km: 20, level: "easy", places: 12, left: 12,
};
const fullRide = { ...openRide, id: "1360b3ab-c31a-41b5-83ec-6f69eddde761", name_vi: "Quanh hồ", starts_at: "2031-01-13T23:00:00Z", left: 0 };

for (const twoStep of [false, true]) {
  test(`ride sign-in returns to the selected event ${twoStep ? "after verification" : "after a refused password"}`, async ({ page }) => {
    let signedIn = false;
    let tries = 0;
    let joins = 0;
    await page.route("**/api/**", async (route) => {
      const path = new URL(route.request().url()).pathname;
      if (path === "/api/rides") return route.fulfill({ json: [fullRide, openRide] });
      if (path === "/api/me/rides") return route.fulfill({ json: signedIn ? { verified: true, rides: [] } : null });
      if (path === "/api/auth/providers") return route.fulfill({ json: [] });
      const profile = { role: "customer", email: "rider@example.test" };
      if (path === "/api/me" && signedIn) return route.fulfill({ json: profile });
      if (path === "/api/auth/login") {
        tries++;
        if (twoStep) return route.fulfill({ status: 202, json: { two_step_required: true } });
        if (tries === 1) return route.fulfill({ status: 401 });
        signedIn = true;
        return route.fulfill({ json: profile });
      }
      if (path === "/api/auth/two-step") {
        signedIn = true;
        return route.fulfill({ json: profile });
      }
      if (path.endsWith("/signup")) {
        joins++;
        return route.fulfill({ status: 409, json: { detail: { code: "ride_full" } } });
      }
      return route.fulfill({ status: 404 });
    });
    await page.goto("/rides");
    const list = page.getByRole("list", { name: "Chuyến sắp tới" });
    const cards = list.getByRole("listitem");
    await expect(cards.first().getByRole("heading", { name: "Vòng sông" })).toBeVisible();
    await expect(cards.last().getByRole("button", { name: "Hết chỗ: Quanh hồ" })).toBeDisabled();
    const signIn = cards.first().getByRole("link", { name: "Đăng nhập để đăng ký: Vòng sông" });
    await signIn.press("Enter");
    const submit = page.getByRole("button", { name: "Đăng nhập", exact: true });
    await page.getByLabel("Địa chỉ email", { exact: true }).fill("rider@example.test");
    const password = page.getByLabel("Mật khẩu", { exact: true });
    await password.fill("fixture-password");
    await submit.click();
    if (twoStep) {
      await page.getByLabel("Mã xác minh hoặc mã khôi phục").fill("123456");
      await page.getByRole("button", { name: "Xác minh", exact: true }).click();
    } else {
      await expect(page.getByRole("alert")).toContainText("Email hoặc mật khẩu chưa đúng.");
      await expect(page).toHaveURL(/\/account\/login$/);
      expect(joins).toBe(0);
      await password.fill("correct-fixture-password");
      await submit.click();
    }
    await expect(page).toHaveURL(`/rides?ride=${openRide.id}`);
    const card = cards.first();
    await expect(card.getByRole("heading", { name: "Vòng sông" })).toBeFocused();
    expect(joins).toBe(0);
    await card.getByRole("button", { name: "Đăng ký: Vòng sông" }).press("Enter");
    await expect(card.getByRole("alert")).toHaveText("Chuyến này vừa hết chỗ.");
    await expect(card).toContainText("Còn 12/12 chỗ");
    expect(joins).toBe(1);
  });
}

test("rides retry a failed load and link to stores when empty", async ({ page }) => {
  await page.route("**/api/**", async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname === "/api/rides") return url.searchParams.get("v") === "0"
      ? route.fulfill({ status: 503 })
      : route.fulfill({ json: [] });
    return url.pathname === "/api/me/rides" ? route.fulfill({ json: null }) : route.fulfill({ status: 404 });
  });
  await page.goto("/rides");
  await expect(page.getByRole("alert").filter({ hasText: "Không tải được chuyến" })).toBeVisible();
  await page.getByRole("button", { name: "Thử lại" }).press("Enter");
  await expect(page.getByText("Chưa có chuyến sắp tới")).toBeVisible();
  await expect(page.getByRole("main").getByRole("link", { name: "Xem cửa hàng" })).toHaveAttribute("href", "/stores");
});
