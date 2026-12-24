import { expect, test } from "@playwright/test";

const order = "a0bae164-07f7-4074-8653-68c3b3fd436f";
const token = "mail-proof";

test("signup and verification wait for deliberate submission", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  await page.emulateMedia({ colorScheme: "light", reducedMotion: "reduce" });
  await page.route("**/api/auth/email/signup", async (route) => {
    expect(route.request().postDataJSON()).toEqual({ email: "test@example.test" });
    await route.fulfill({ status: 202 });
  });
  let submitted = 0;
  await page.route("**/api/auth/email/verify", async (route) => {
    submitted += 1;
    expect(route.request().postDataJSON()).toEqual({ token, password: "a secure test password" });
    await route.fulfill({ status: 204 });
  });
  await page.goto("/account/signup");
  await page.getByLabel("Email address").fill("test@example.test");
  await page.getByLabel("Email address").press("Enter");
  await expect(page.getByRole("status")).toContainText("a link will arrive");
  await page.goto(`/account/verify#token=${token}`);
  await expect(page).toHaveURL(/\/account\/verify$/);
  expect(submitted).toBe(0);
  await page.getByLabel("New password").fill("a secure test password");
  await page.getByLabel("New password").press("Enter");
  await expect(page.getByRole("status")).toContainText("Password saved");
  expect(submitted).toBe(1);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});

test("reset and guest recovery work without exposing tokens during navigation", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("tori-locale", "vi"));
  await page.emulateMedia({ colorScheme: "dark", reducedMotion: "reduce" });
  await page.route("**/api/auth/email/forgot", (route) => route.fulfill({ status: 202 }));
  await page.route("**/api/auth/email/reset", (route) => route.fulfill({ status: 204 }));
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "test@example.test", role: "customer" } }));
  await page.route("**/api/me/orders", (route) => route.fulfill({ json: [] }));
  await page.route("**/api/order-access", (route) => route.fulfill({ status: 202 }));
  await page.route("**/api/order-access/redeem", async (route) => {
    expect(route.request().postDataJSON()).toEqual({ token });
    await route.fulfill({ json: { order_id: order } });
  });
  await page.goto("/account/forgot");
  await page.getByLabel("Địa chỉ email").fill("test@example.test");
  await page.getByRole("button", { name: "Gửi email" }).click();
  await expect(page.getByRole("status")).toContainText("Nếu thông tin khớp");
  await page.goto(`/account/reset#token=${token}`);
  await page.getByLabel("Mật khẩu mới", { exact: true }).fill("a fresh test password");
  await page.getByRole("button", { name: "Tiếp tục" }).click();
  await expect(page).toHaveURL(/\/account$/);
  await expect(page.getByText("Bạn chưa có đơn hàng nào.")).toBeVisible();
  await expect(page.getByText("lịch hẹn đặt không cần tài khoản sẽ không mở lại được trên web")).toBeVisible();
  await page.goto("/account/order-access");
  await page.getByLabel("Địa chỉ email").fill("test@example.test");
  await page.getByLabel("Mã đơn hàng").fill(order);
  await page.getByRole("button", { name: "Gửi email" }).click();
  await expect(page.getByRole("status")).toContainText("Nếu thông tin khớp");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.goto(`/account/order-access#token=${token}`);
  await expect(page).toHaveURL(/\/account\/order-access$/);
  await page.getByRole("button", { name: "Mở đơn hàng" }).click();
  await expect(page).toHaveURL(new RegExp(`/orders/${order}$`));
});

test("account lists owned orders and claiming uses separate confirmation", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  await page.route("**/api/auth/login", (route) => route.fulfill({ json: { email: "test@example.test", role: "customer" } }));
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "test@example.test", role: "customer" } }));
  await page.route("**/api/me/orders", (route) => route.fulfill({ json: [{ order_id: order, state: "kept", currency: "USD", total_minor: 10000 }] }));
  await page.route("**/api/order-claims/request", (route) => route.fulfill({ status: 202 }));
  let confirmed = 0;
  await page.route("**/api/order-claims", async (route) => {
    confirmed += 1;
    expect(route.request().postDataJSON()).toEqual({ token });
    await route.fulfill({ json: { order_id: order } });
  });
  await page.goto("/account/login");
  await page.getByLabel("Email address").fill("test@example.test");
  await page.getByLabel("Password", { exact: true }).fill("a secure test password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("link", { name: order })).toHaveAttribute("href", `/orders/${order}`);
  await expect(page.getByText("a visit booked without an account cannot be opened online again")).toBeVisible();
  await page.getByRole("link", { name: "Claim a guest order" }).click();
  await page.getByLabel("Email address").fill("test@example.test");
  await page.getByLabel("Order ID").fill(order);
  await page.getByRole("button", { name: "Send email" }).click();
  await expect(page.getByRole("status")).toContainText("a link will arrive");
  await page.goto(`/account/claim#token=${token}`);
  await expect(page).toHaveURL(/\/account\/claim$/);
  expect(confirmed).toBe(0);
  await page.getByRole("button", { name: "Claim this order" }).click();
  await expect(page).toHaveURL(new RegExp(`/orders/${order}$`));
  expect(confirmed).toBe(1);
});
