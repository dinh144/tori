import { AxeBuilder } from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const order = "e0af9251-d199-4575-b2ca-59a20ae39ab2";

test("the bell counts the unread, reads them when opened and leads to the page", async ({ page }, info) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  const items = [
    { id: "11111111-1111-4111-8111-111111111111", kind: "order_shipped", reference: order, created_at: "2026-12-27T03:00:00Z", read: false },
    { id: "22222222-2222-4222-8222-222222222222", kind: "support_reply", reference: null, created_at: "2026-12-26T03:00:00Z", read: false },
    { id: "33333333-3333-4333-8333-333333333333", kind: "a_later_kind", reference: null, created_at: "2026-12-25T03:00:00Z", read: true },
  ];
  const sent: unknown[] = [];
  await page.route("**/api/me/notices", (route) => route.fulfill({ json: { unread: items.filter((one) => !one.read).length, items } }));
  await page.route("**/api/me/notices/read", (route) => {
    sent.push(route.request().postDataJSON());
    for (const one of items) one.read = true;
    return route.fulfill({ status: 204 });
  });
  await page.goto("/stores");
  const bell = page.getByRole("button", { name: "Thông báo, 2 chưa đọc" });
  await bell.click();
  const list = page.getByRole("dialog", { name: "Thông báo" });
  await expect(list.getByRole("link")).toHaveText(["Đơn E0AF9251: hàng đã được gửi đi (mới)", "Cửa hàng đã trả lời tin nhắn của bạn (mới)", "Bạn có tin mới"]);
  await expect.poll(() => sent).toEqual([{ ids: [items[0].id, items[1].id] }]);
  await expect(page.getByRole("button", { name: "Thông báo", exact: true })).toBeAttached();
  const { violations } = await new AxeBuilder({ page }).include("#notices").analyze();
  expect(violations.map(({ id }) => id)).toEqual([]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({ path: info.outputPath("notices.png") });
  await list.getByRole("button", { name: "Đánh dấu đã đọc tất cả" }).click();
  await expect(list.getByText("(mới)")).toHaveCount(0);
  await list.getByRole("link").first().click();
  await expect(page).toHaveURL(new RegExp(`/orders/${order}$`));
  await expect(list).toBeHidden();
});
