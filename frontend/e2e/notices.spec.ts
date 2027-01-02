import { AxeBuilder } from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const order = "e0af9251-d199-4575-b2ca-59a20ae39ab2";

test("the bell offers recovery when the notices chunk cannot load", async ({ page, isMobile }) => {
  await page.route("**/api/me/notices", (route) => route.fulfill({ json: { unread: 0, items: [] } }));
  await page.route(/\/assets\/notices-[^/]+\.js$/, (route) => route.abort());
  await page.goto("/stores");
  if (isMobile) await page.getByRole("button", { name: "Mở menu" }).click();
  await page.getByRole(isMobile ? "menuitem" : "button", { name: "Thông báo", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Thông báo" });
  await expect(dialog.getByRole("alert")).toContainText("Không tải được thông báo.");
  await expect(dialog.getByRole("button", { name: "Tải lại trang" })).toBeVisible();
  await dialog.getByRole("button", { name: "Đóng" }).click();
  await expect(dialog).toBeHidden();
});

test("the bell keeps notices unread until they are marked and leads to the page", async ({ page }, info) => {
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
  const bell = page.getByRole(info.project.name === "phone" ? "menuitem" : "button", { name: "Thông báo, 2 chưa đọc" });
  if (info.project.name === "phone") await page.getByRole("button", { name: "Mở menu" }).click();
  await bell.click();
  const list = page.getByRole("dialog", { name: "Thông báo" });
  await expect(list.getByRole("link")).toHaveText(["Đơn E0AF9251: hàng đã được gửi đi (mới)", "Cửa hàng đã trả lời tin nhắn của bạn (mới)", "Bạn có tin mới"]);
  expect(sent).toEqual([]);
  const { violations } = await new AxeBuilder({ page }).include("#notices").analyze();
  expect(violations.map(({ id }) => id)).toEqual([]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({ path: info.outputPath("notices.png") });
  await list.getByRole("button", { name: "Đánh dấu đã đọc tất cả" }).click();
  await expect.poll(() => sent).toEqual([{ ids: [items[0].id, items[1].id] }]);
  await expect(list.getByText("(mới)")).toHaveCount(0);
  await list.getByRole("link").first().click();
  await expect(page).toHaveURL(new RegExp(`/orders/${order}$`));
  await expect(list).toBeHidden();
});

test("an expired session closes the private notification panel", async ({ page, isMobile }) => {
  await page.route("**/api/me/notices", (route) => route.fulfill({ json: {
    unread: 1,
    items: [{ id: "11111111-1111-4111-8111-111111111111", kind: "order_shipped", reference: order, created_at: "2026-12-27T03:00:00Z", read: false }],
  } }));
  await page.route("**/api/me/notices/read", (route) => route.fulfill({ status: 401, json: { detail: { code: "sign_in_required" } } }));
  await page.goto("/stores");
  if (isMobile) await page.getByRole("button", { name: "Mở menu" }).click();
  await page.getByRole(isMobile ? "menuitem" : "button", { name: "Thông báo, 1 chưa đọc" }).click();
  await page.getByRole("button", { name: "Đánh dấu đã đọc tất cả" }).click();
  await expect(page).toHaveURL(/\/account\/login$/);
  await expect(page.getByRole("dialog", { name: "Thông báo" })).toBeHidden();
});

for (const vi of [true, false]) {
  test(`order alerts can be enabled and disabled in ${vi ? "Vietnamese" : "English"}`, async ({ page, isMobile }) => {
    await page.emulateMedia({ colorScheme: vi ? "light" : "dark", reducedMotion: "reduce" });
    const endpoint = "https://fcm.googleapis.com/fcm/send/test-device";
    const keys = { p256dh: "fixture", auth: "fixture" };
    await page.addInitScript(({ endpoint, keys, vi }) => {
      localStorage.setItem("tori-locale", vi ? "vi" : "en");
      let denied = true;
      Object.defineProperty(Notification, "requestPermission", {
        value: async () => {
          const permission = denied ? "denied" : "granted";
          denied = false;
          return permission;
        },
      });
      let subscription: { endpoint: string; toJSON: () => { keys: typeof keys } } | null = null;
      const shop = Object.assign(new EventTarget(), { state: "installing" });
      const registration = { active: null as typeof shop | null, installing: shop, pushManager: {
        getSubscription: async () => {
          if (shop.state !== "activated") throw new Error("Shop worker is still installing");
          return subscription;
        },
        subscribe: async () => (subscription = { endpoint, toJSON: () => ({ keys }) }),
      } };
      window.addEventListener("fixture:activate-shop-worker", () => {
        registration.active = shop;
        shop.state = "activated";
        shop.dispatchEvent(new Event("statechange"));
      }, { once: true });
      Object.defineProperty(navigator, "serviceWorker", {
        value: {
          register: async (script: string) => script === "/shop-sw.js" ? registration : {},
          ready: Promise.resolve({ pushManager: {
            getSubscription: async () => { throw new Error("The counter worker cannot handle customer push"); },
          } }),
        },
      });
    }, { endpoint, keys, vi });
    let subscribed = false;
    const changes: unknown[] = [];
    await page.route("**/api/me", (route) => route.fulfill({ json: { email: "order@example.test", role: "customer" } }));
    await page.route("**/api/me/password", (route) => {
      if (route.request().method() === "GET") return route.fulfill({ json: { set: true } });
      if (route.request().postDataJSON().current_password !== "the old password") {
        return route.fulfill({ status: 400, json: { detail: { code: "wrong_password" } } });
      }
      subscribed = false;
      return route.fulfill({ status: 204 });
    });
    await page.route("**/api/me/notices", (route) => route.fulfill({ json: { unread: 0, items: [] } }));
    await page.route("**/api/me/push", (route) =>
      route.fulfill({ json: { supported: true, vapid_public_key: "AQ", subscribed } }));
    await page.route("**/api/me/push/subscribe", (route) => {
      expect(route.request().method()).toBe("POST");
      changes.push(route.request().postDataJSON());
      subscribed = true;
      return route.fulfill({ status: 204 });
    });
    await page.route("**/api/me/push/unsubscribe", (route) => {
      expect(route.request().method()).toBe("POST");
      changes.push("unsubscribe");
      subscribed = false;
      return route.fulfill({ status: 204 });
    });
    const label = vi ? "Thông báo" : "Notifications";
    const bell = page.getByRole(isMobile ? "menuitem" : "button", { name: label, exact: true });
    const dialog = page.getByRole("dialog", { name: label });
    const enable = dialog.getByRole("button", { name: vi ? "Bật thông báo đơn hàng" : "Turn on order alerts" });
    const disable = dialog.getByRole("button", { name: vi ? "Tắt thông báo đẩy" : "Turn off push" });

    await page.goto("/account/security");
    const menu = page.getByRole("button", { name: vi ? "Mở menu" : "Open menu" });
    if (await menu.isVisible() && await menu.getAttribute("aria-expanded") === "false") await menu.click();
    await bell.press("Enter");
    await enable.press("Enter");
    await expect(dialog.getByRole("alert")).toHaveText(vi ? "Trình duyệt không cho phép thông báo." : "The browser blocked notifications.");
    expect(changes).toEqual([]);
    await enable.press("Enter");
    await expect(enable).toBeDisabled();
    expect(changes).toEqual([]);
    await page.evaluate(() => { window.dispatchEvent(new Event("fixture:activate-shop-worker")); });
    await expect(disable).toBeVisible();
    await expect(dialog.getByRole("alert")).toHaveCount(0);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);

    await page.keyboard.press("Escape");
    await expect(dialog).toBeHidden();
    const password = page.getByLabel(vi ? "Mật khẩu hiện tại" : "Current password");
    const nextPassword = page.getByLabel(vi ? "Mật khẩu mới (ít nhất 12 ký tự)" : "New password (at least 12 characters)");
    const change = page.getByRole("button", { name: vi ? "Đổi mật khẩu" : "Change password" });
    await password.fill("incorrect password");
    await nextPassword.fill("the new password");
    await change.press("Enter");
    await expect(password).toHaveAccessibleDescription(vi ? "Mật khẩu hiện tại chưa đúng." : "The current password is not right.");
    if (await menu.isVisible() && await menu.getAttribute("aria-expanded") === "false") await menu.click();
    await bell.press("Enter");
    await expect(disable).toBeVisible();
    await page.keyboard.press("Escape");

    await password.fill("the old password");
    await change.press("Enter");
    await expect(page.locator("#password-title + [role=status]")).toContainText(vi ? "hãy bật lại trong mục Thông báo" : "turn them on again in Notifications");
    if (await menu.isVisible() && await menu.getAttribute("aria-expanded") === "false") await menu.click();
    await bell.press("Enter");
    await expect(enable).toBeVisible();
    expect(changes).toEqual([{ endpoint, keys }]);
    await enable.press("Enter");
    await expect(disable).toBeVisible();
    await disable.press("Enter");
    await expect(enable).toBeVisible();
    expect(changes).toEqual([{ endpoint, keys }, { endpoint, keys }, "unsubscribe"]);
    await page.keyboard.press("Escape");
    await expect(dialog).toBeHidden();
  });
}
