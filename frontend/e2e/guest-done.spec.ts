import { expect, test, type Page } from "@playwright/test";

async function done(page: Page) {
  const button = page.getByRole("button", { name: "Xong trên máy này" });
  await button.focus();
  await page.keyboard.press("Enter");
  const dialog = page.getByRole("alertdialog", { name: "Xong trên máy này?" });
  await dialog.getByRole("button", { name: "Xong trên máy này" }).focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByRole("status").filter({ hasText: "Đã xong." })).toBeFocused();
}

test("a guest ends access from the order page", async ({ page, baseURL }) => {
  const headers = { Origin: baseURL! };
  await page.goto("/gear/wahoo-rpm-cadence-sensor");
  await page.getByRole("button", { name: "Thêm vào giỏ (không lắp đặt)" }).click();
  await expect(page.getByText("Đã thêm vào giỏ hàng.")).toBeVisible();
  await page.goto("/cart");
  await page.getByRole("link", { name: "Tiếp tục thanh toán" }).click();
  await page.getByRole("textbox", { name: "Email" }).fill("done@example.test");
  await page.getByRole("textbox", { name: "Điện thoại" }).fill("0900000000");
  await page.getByRole("textbox", { name: "Họ và tên" }).fill("Done Guest");
  await page.getByRole("button", { name: "Tiếp tục", exact: true }).click();
  await page.getByRole("combobox", { name: "Cửa hàng", exact: true }).selectOption({ label: "Thành phố Hồ Chí Minh" });
  await page.getByRole("button", { name: "Có mã giảm giá?" }).click();
  await page.getByRole("textbox", { name: "Mã giảm giá" }).fill("E2E-FREE");
  const review = page.getByRole("button", { name: "Kiểm tra đơn", exact: true });
  await review.click();
  await page.getByRole("combobox", { name: "Giờ nhận hàng" }).selectOption({ index: 1 });
  await review.click();
  const placed = page.waitForResponse((response) => response.url().endsWith("/api/orders") && response.request().method() === "POST");
  await page.getByRole("button", { name: "Đặt đơn không cần thanh toán" }).click();
  const order = `/orders/${(await (await placed).json()).order_id}`;
  expect((await page.request.get(`/api${order}`, { headers })).ok()).toBe(true);

  await page.goto(order);
  await done(page);

  await page.goto(order);
  await expect(page.getByRole("alert")).toContainText("Không thể mở đơn hàng.");
  await expect(page.getByRole("button", { name: "Xong trên máy này" })).toHaveCount(0);
  await page.getByRole("link", { name: "Tra cứu đơn hàng" }).click();
  await expect(page).toHaveURL(/\/account\/order-access$/);
});

test("a guest ends access from the workshop visit page", async ({ page }) => {
  // A Wednesday at least a week ahead, so the workshop is open.
  const day = new Date(Date.now() + 7 * 86_400_000);
  while (day.getUTCDay() !== 3) day.setUTCDate(day.getUTCDate() + 1);
  await page.goto("/workshop");
  await page.getByRole("button", { name: /^Đánh giá sửa chữa/ }).click();
  await page.getByLabel("Ngày hẹn", { exact: true }).fill(day.toISOString().slice(0, 10));
  // Each project takes its own slot: they share one database.
  await page.getByLabel("Giờ Việt Nam").selectOption({ index: test.info().project.name === "phone" ? 2 : 1 });
  await page.getByLabel(/^Số điện thoại/).fill("0900000000");
  await page.getByRole("button", { name: "Đặt lịch đánh giá miễn phí" }).click();
  await expect(page).toHaveURL(/\/workshop\/bookings\//);
  const visit = new URL(page.url()).pathname;

  // The chat may hold their questions, so it goes too.
  const talk = () => page.evaluate(() => sessionStorage.getItem("tori-talk"));
  await page.evaluate(() => sessionStorage.setItem("tori-talk", JSON.stringify({ recent: [], turns: [
    { key: 1, question: "Lịch hẹn của mình", text: ["Hẹn gặp bạn."], sources: [], cards: [], comparison: [], state: "done" },
  ] })));
  await page.reload();
  await expect(page.getByRole("button", { name: "Xong trên máy này" })).toBeVisible();
  expect(await talk()).toContain("Lịch hẹn của mình");
  await done(page);
  expect(await talk()).not.toContain("Lịch hẹn của mình");

  await page.goto(visit);
  await expect(page.getByRole("heading", { name: "Không mở được lịch hẹn" })).toBeFocused();
  await expect(page.getByRole("link", { name: "Liên hệ hỗ trợ" })).toHaveAttribute("href", "/support");
  await expect(page.getByRole("button", { name: "Xong trên máy này" })).toHaveCount(0);
  expect((await page.request.get(`/api/bookings/${visit.split("/").pop()}`)).status()).toBe(401);
});
