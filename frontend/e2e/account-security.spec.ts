import { expect, test, type Locator, type Page } from "@playwright/test";
import { readFile } from "node:fs/promises";
import { join } from "node:path";
import { painted } from "./painted";

const devices = [
  { id: "7c4f3f0e-0d43-4f0c-9d0c-0e9f7a3c1111", browser: "Edge", system: "Windows", created_at: "2026-12-22T02:00:00Z", last_used_at: "2026-12-23T03:10:00Z", current: true },
  { id: "7c4f3f0e-0d43-4f0c-9d0c-0e9f7a3c2222", browser: "Safari", system: "iPhone", created_at: "2026-12-20T02:00:00Z", last_used_at: "2026-12-21T13:30:00Z", current: false },
  { id: "7c4f3f0e-0d43-4f0c-9d0c-0e9f7a3c3333", browser: null, system: null, created_at: "2026-12-19T02:00:00Z", last_used_at: "2026-12-19T02:00:00Z", current: false },
];

async function noOverflow(page: Page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
}

async function shopTheme(page: Page, locale: "vi" | "en", theme: string) {
  const root = page.locator("html");
  if (await root.getAttribute("data-theme") !== theme) {
    const menu = page.getByRole("button", { name: locale === "vi" ? "Mở menu" : "Open menu" });
    const compact = await menu.isVisible();
    if (compact && await menu.getAttribute("aria-expanded") !== "true") await menu.click();
    await page.getByRole("switch", { name: locale === "vi" ? "Giao diện tối" : "Dark theme" }).click();
    if (compact) await page.keyboard.press("Escape");
  }
  await expect(root).toHaveAttribute("data-theme", theme);
}

async function captureSecurity(page: Page, screen: string, trigger?: Locator) {
  const directory = process.env.TORI_SECURITY_AFTER;
  if (!directory) return;
  const viewport = page.viewportSize()!;
  for (const width of [390, 768, 1440]) {
    await page.setViewportSize({ width, height: width === 390 ? 844 : 900 });
    for (const theme of ["light", "dark"]) {
      await shopTheme(page, "vi", theme);
      await page.mouse.move(0, 0);
      if (trigger) {
        await trigger.press("Enter");
        await expect(page.getByRole("alertdialog")).toBeVisible();
      }
      await page.evaluate(() => document.documentElement.style.fontSize = "200%");
      await noOverflow(page);
      if (trigger) {
        const dialog = page.getByRole("alertdialog");
        expect(await dialog.evaluate((element) => element.scrollWidth <= element.clientWidth)).toBe(true);
      }
      await page.evaluate(() => {
        document.documentElement.style.fontSize = "";
        window.scrollTo(0, 0);
      });
      await painted(page);
      await page.screenshot({ path: join(directory, `account__${screen}__${width}__${theme}__vi.jpg`), fullPage: !trigger });
      if (trigger) {
        await page.keyboard.press("Escape");
        await expect(page.getByRole("alertdialog")).toBeHidden();
      }
    }
  }
  await page.setViewportSize(viewport);
}

async function open(page: Page, locale: "vi" | "en", hasPassword = true, role = "customer") {
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  await page.emulateMedia({ colorScheme: "light", reducedMotion: "reduce" });
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "test@example.test", role } }));
  await page.route("**/api/me/orders", (route) => route.fulfill({ json: [] }));
  await page.route("**/api/me/password", (route) => route.request().method() === "GET" ? route.fulfill({ json: { set: hasPassword } }) : route.fallback());
  await page.route("**/api/me/deletion", (route) => route.request().method() === "GET" ? route.fulfill({ json: { requested_at: null } }) : route.fallback());
  await page.route("**/api/me/rewards", (route) => route.fulfill({ json: { balance: 0, terms: null, waiting: [], next_expiry: null, entries: [] } }));
  await page.route("**/api/me/trade-ins", (route) => route.fulfill({ json: [] }));
  await page.route("**/api/me/sessions", (route) => route.request().method() === "GET" ? route.fulfill({ json: devices }) : route.fallback());
}

test("the current password is asked before a new one is saved", async ({ page }) => {
  await open(page, "en");
  const sent: unknown[] = [];
  await page.route("**/api/me/password", (route) => {
    if (route.request().method() === "GET") return route.fallback();
    sent.push(route.request().postDataJSON());
    return route.fulfill(sent.length === 1 ? { status: 400, json: { detail: { code: "wrong_password" } } } : { status: 204 });
  });
  await page.goto("/account");
  await page.getByRole("link", { name: "Security and data" }).click();
  await page.getByLabel("Current password").fill("not this one");
  await page.getByLabel(/^New password/).fill("a brand new password");
  await page.getByLabel(/^New password/).press("Enter");
  await expect(page.getByRole("alert")).toHaveText("The current password is not right.");
  await expect(page.getByLabel("Current password")).toHaveAccessibleDescription("The current password is not right.");
  await page.getByLabel("Current password").fill("the old password");
  await page.getByRole("button", { name: "Change password" }).click();
  await expect(page.getByRole("region", { name: "Password" }).getByRole("status")).toContainText("Password changed.");
  await expect(page.getByLabel("Current password")).toHaveValue("");
  expect(sent).toEqual(["not this one", "the old password"].map((current_password) => ({ current_password, password: "a brand new password" })));
});

test("an account without a password only gets a mailed link", async ({ page }) => {
  await open(page, "vi", false);
  await page.route("**/api/me/password/link", (route) => route.fulfill({ status: 204 }));
  await page.goto("/account/security");
  await page.getByRole("button", { name: "Gửi liên kết đặt mật khẩu" }).click();
  await expect(page.getByRole("status")).toContainText("Đã gửi liên kết.");
  await expect(page.locator("input[type=password]")).toHaveCount(0);
});

test("one device or all others are signed out, never this one", async ({ page }) => {
  await open(page, "en");
  const ended: string[] = [];
  await page.route(/\/api\/me\/sessions/, (route) => {
    if (route.request().method() !== "DELETE") return route.fallback();
    ended.push(new URL(route.request().url()).pathname);
    return route.fulfill({ status: 204 });
  });
  await page.goto("/account/security?section=devices");
  const rows = page.getByRole("region", { name: "Signed-in devices" }).getByRole("listitem");
  await expect(rows).toHaveCount(3);
  await expect(rows.first()).toContainText("Edge on WindowsThis device");
  await expect(rows.first().getByRole("button")).toHaveCount(0);
  await rows.filter({ hasText: "Safari on iPhone" }).getByRole("button", { name: /^Sign out/ }).press("Enter");
  await expect(page.getByRole("status")).toHaveText("That device was signed out.");
  await expect(rows).toHaveCount(2);
  await page.getByRole("button", { name: "Sign out all other devices" }).click();
  await expect(rows).toHaveCount(1);
  await expect(page.getByText("No other devices.")).toBeVisible();
  expect(ended).toEqual([`/api/me/sessions/${devices[1].id}`, "/api/me/sessions"]);
});

test("data is downloaded as a file and the limit is explained", async ({ page }) => {
  await open(page, "en");
  let asked = 0;
  await page.route("**/api/me/export", (route) => {
    expect(route.request().method()).toBe("POST");
    asked += 1;
    return route.fulfill(asked === 1 ? { json: { profile: { email: "test@example.test" } } } : { status: 429 });
  });
  await page.goto("/account/security?section=data");
  const file = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download data" }).click();
  expect((await file).suggestedFilename()).toBe("tori-data.json");
  expect(JSON.parse(await readFile(await (await file).path(), "utf8"))).toEqual({ profile: { email: "test@example.test" } });
  await expect(page.getByRole("status")).toContainText("File downloaded.");
  await page.getByRole("button", { name: "Download data" }).click();
  await expect(page.getByRole("alert")).toContainText("Try again in 30 minutes.");
});

test("staff manage their password and devices but have no customer data here", async ({ page }) => {
  await open(page, "en", true, "staff");
  await page.goto("/account/security");
  await expect(page.getByLabel("Current password")).toBeVisible();
  await expect(page.getByRole("link", { name: "Download data" })).toHaveCount(0);
  await page.getByRole("link", { name: "Signed-in devices" }).click();
  await expect(page.getByText("This device")).toBeVisible();
  await expect(page.getByRole("button", { name: "Request deletion" })).toHaveCount(0);
});

for (const locale of ["vi", "en"] as const) {
  const vi = locale === "vi";
  test(`password settings retry a read and keep both fields when the change is refused in ${locale}`, async ({ page }) => {
    await open(page, locale);
    let retried = false;
    let allowRead = false;
    let changes = 0;
    await page.route(/\/api\/me\/password(?:\?|$)/, (route) => {
      if (route.request().method() === "POST") {
        changes++;
        return route.fulfill({ status: 409 });
      }
      if (new URL(route.request().url()).searchParams.has("v")) retried = true;
      return route.fulfill(allowRead ? { json: { set: true } } : { status: 503 });
    });
    await page.goto("/account/security");
    const password = page.getByRole("region", { name: vi ? "Mật khẩu" : "Password" });
    const current = password.getByLabel(vi ? "Mật khẩu hiện tại" : "Current password");
    await expect(password.getByRole("alert")).toHaveText(vi ? "Không tải được cài đặt mật khẩu." : "Could not load password settings.");
    await expect(current).toHaveCount(0);
    allowRead = true;
    await password.getByRole("button", { name: vi ? "Thử lại" : "Try again" }).press("Enter");
    const next = password.getByLabel(vi ? /^Mật khẩu mới/ : /^New password/);
    await current.fill("current-test-password");
    await next.fill("replacement-test-password");
    await password.getByRole("button", { name: vi ? "Đổi mật khẩu" : "Change password" }).press("Enter");
    await expect(password.getByRole("alert")).toHaveText(vi ? "Chưa đổi được mật khẩu." : "Could not change password.");
    await expect(current).toHaveValue("current-test-password");
    await expect(next).toHaveValue("replacement-test-password");
    await expect(current).toHaveAttribute("type", "password");
    await expect(next).toHaveAttribute("type", "password");
    expect(retried).toBe(true);
    expect(changes).toBe(1);
    if (vi) await captureSecurity(page, "security-error");
  });

  test(`security checks access before requesting private sections in ${locale}`, async ({ page }) => {
    await open(page, locale);
    let status = 503;
    const requested: string[] = [];
    page.on("request", (request) => {
      const path = new URL(request.url()).pathname;
      if (/^\/api\/me\/(password|sessions|export|deletion|rewards|trade-ins|two-step)$/.test(path)) requested.push(path);
    });
    await page.route(/\/api\/me(?:\?|$)/, (route) => route.fulfill({ status }));
    await page.goto("/account/security?section=deletion");
    await expect(page.getByRole("alert")).toHaveText(vi ? "Không tải được cài đặt bảo mật." : "Could not load security settings.");
    expect(requested).toEqual([]);
    status = 401;
    await page.getByRole("button", { name: vi ? "Thử lại" : "Try again" }).press("Enter");
    await expect(page.getByText(vi ? "Đăng nhập để xem cài đặt bảo mật." : "Sign in to view security settings.", { exact: true })).toBeVisible();
    await expect(page.getByRole("navigation", { name: vi ? "Bảo mật và dữ liệu" : "Security and data" })).toHaveCount(0);
    expect(requested).toEqual([]);
    if (vi) await captureSecurity(page, "privacy-refused");
    await page.locator(".security-gate").getByRole("link", { name: vi ? "Đăng nhập" : "Sign in", exact: true }).press("Enter");
    await expect(page).toHaveURL(/\/account\/login$/);
  });

  test(`a refused export offers a deliberate retry and never downloads the error in ${locale}`, async ({ page }) => {
    await open(page, locale);
    let exports = 0;
    let downloads = 0;
    page.on("download", () => downloads++);
    await page.route("**/api/me/export", (route) => route.fulfill(++exports === 1 ? { status: 503 } : { json: {} }));
    await page.goto("/account/security?section=data");
    const pane = page.getByRole("region", { name: vi ? "Tải dữ liệu của tôi" : "Download my data" });
    const inventory = pane.getByText(vi ? /^Hồ sơ, địa chỉ/ : /^Your profile, addresses/);
    await expect(inventory).toBeHidden();
    await pane.locator("summary").press("Enter");
    await expect(inventory).toBeVisible();
    await pane.locator("summary").press("Enter");
    await pane.getByRole("button", { name: vi ? "Tải dữ liệu" : "Download data" }).press("Enter");
    await expect(pane.getByRole("alert")).toHaveText(vi ? "Không tải được tệp JSON." : "Could not download the JSON file.");
    expect([exports, downloads]).toEqual([1, 0]);
    if (vi) await captureSecurity(page, "data-export-refused");
    const file = page.waitForEvent("download");
    await pane.getByRole("button", { name: vi ? "Tải lại dữ liệu" : "Retry download" }).press("Enter");
    expect((await file).suggestedFilename()).toBe("tori-data.json");
    expect(exports).toBe(2);
  });
}

for (const locale of ["vi", "en"] as const) {
  test(`staff enroll and sign in with a second step in ${locale}`, async ({ page }) => {
    const vi = locale === "vi";
    await open(page, locale, true, "staff");
    const recovery = Array.from({ length: 10 }, (_, index) => index.toString(16).padStart(32, "a"));
    await page.route("**/api/me/two-step", (route) => route.fulfill({ json: { available: true, enabled: false } }));
    const key = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP";
    await page.route("**/api/me/two-step/setup", (route) => route.fulfill({ json: { key, uri: `otpauth://totp/Tori:staff?secret=${key}&issuer=Tori` } }));
    await page.route("**/api/me/two-step/confirm", (route) => {
      expect(route.request().postDataJSON()).toEqual({ code: "123456" });
      return route.fulfill({ json: { recovery_codes: recovery } });
    });
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/account/security");
    const region = page.getByRole("region", { name: vi ? "Xác minh hai bước" : "Two-step verification" });
    await region.getByRole("button", { name: vi ? "Thiết lập xác minh hai bước" : "Set up two-step verification" }).press("Enter");
    await expect(region.locator("svg[role=img], svg title").first()).toBeAttached();
    await expect(region.getByText(key, { exact: true })).toBeVisible();
    const authenticator = region.getByLabel(vi ? "Mã từ ứng dụng xác thực" : "Code from your authenticator app");
    await authenticator.fill("123456");
    await authenticator.press("Enter");
    await expect(region.getByRole("listitem")).toHaveCount(10);
    for (const viewport of [{ width: 390, height: 844 }, { width: 1440, height: 900 }]) {
      await page.setViewportSize(viewport);
      for (const theme of ["light", "dark"]) {
        await shopTheme(page, locale, theme);
        await noOverflow(page);
      }
    }
    await region.getByRole("button", { name: vi ? "Tôi đã lưu mã" : "I saved the codes" }).press("Enter");
    await expect(region.getByRole("listitem")).toHaveCount(0);

    await page.route("**/api/auth/login", (route) => route.fulfill({ status: 202, json: { two_step_required: true } }));
    await page.route("**/api/auth/two-step", (route) => route.request().postDataJSON().code === recovery[0]
      ? route.fulfill({ json: { email: "test@example.test", role: "staff", recovery_codes_left: 0 } })
      : route.fulfill({ status: 400, json: { detail: { code: "two_step_invalid" } } }));
    await page.goto("/account/login");
    await page.locator("input[type=email]").fill("test@example.test");
    await page.locator("input[type=password]").fill("local-test-password");
    await page.locator("input[type=password]").press("Enter");
    await expect(page).toHaveURL(/\/account\/two-step$/);
    const field = page.getByLabel(vi ? "Mã xác minh hoặc mã khôi phục" : "Verification or recovery code");
    await expect(field).toBeFocused();
    await field.fill("wrong");
    await field.press("Enter");
    await expect(page.getByRole("alert")).toContainText(vi ? "Mã không hợp lệ hoặc đã được dùng." : "That code is invalid or has already been used.");
    await field.fill(recovery[0]);
    await field.press("Enter");
    const status = page.getByText(vi ? "Bạn còn 0 mã khôi phục." : "Recovery codes left: 0.", { exact: true });
    await expect(status).toBeFocused();
    for (const viewport of [{ width: 390, height: 844 }, { width: 1440, height: 900 }]) {
      await page.setViewportSize(viewport);
      for (const theme of ["light", "dark"]) {
        await shopTheme(page, locale, theme);
        await expect(status).toBeVisible();
        await noOverflow(page);
      }
    }
    await status.focus();
    await status.press("Tab");
    const next = page.getByRole("button", { name: vi ? "Tiếp tục" : "Continue", exact: true });
    await expect(next).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(page).toHaveURL(/\/admin(?:\/orders)?$/);
  });
}

for (const path of ["/account/two-step", "/admin"]) {
  test(`back from two-step sign-in at ${path} sends sign-out without waiting`, async ({ page }) => {
    await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
    await page.route("**/api/me", (route) => route.fulfill({ status: 401 }));
    await page.route("**/api/auth/login", (route) =>
      route.fulfill({ status: 202, json: { two_step_required: true } }));
    const release = Promise.withResolvers<void>();
    await page.route("**/api/logout", async (route) => {
      await release.promise;
      await route.abort("failed");
    });
    await page.goto(path);
    if (path === "/admin") {
      await page.getByLabel("Email").fill("staff@example.test");
      await page.getByLabel("Password").fill("local-test-password");
      await page.getByLabel("Password").press("Enter");
    }
    const posted = page.waitForRequest((request) =>
      request.url().endsWith("/api/logout") && request.method() === "POST");
    const failed = page.waitForEvent("requestfailed", (request) => request.url().endsWith("/api/logout"));
    try {
      await page.getByRole("button", { name: "Back to sign-in" }).press("Enter");
      await expect(page.getByLabel("Password", { exact: true })).toBeVisible();
      await posted;
      release.resolve();
      await failed;
      await expect(page.getByLabel("Password", { exact: true })).toBeVisible();
    } finally {
      release.resolve();
    }
  });
}

test("deletion is asked for twice and can be withdrawn", async ({ page }) => {
  await open(page, "en");
  const sent: string[] = [];
  await page.route("**/api/me/deletion", (route) => {
    const method = route.request().method();
    if (method === "GET") return route.fallback();
    sent.push(method);
    if (method === "DELETE") return route.fulfill({ status: 204 });
    return route.fulfill(sent.length > 1 ? { status: 429 } : { json: { requested_at: "2026-12-23T03:10:00Z" } });
  });
  await page.goto("/account/security?section=deletion");
  const section = page.getByRole("region", { name: "Delete my account" });
  const ask = section.getByRole("button", { name: "Request deletion" });
  await ask.click();
  const dialog = page.getByRole("alertdialog", { name: "Request account deletion?" });
  const keep = dialog.getByRole("button", { name: "Keep account" });
  await expect(keep).toBeFocused();
  await expect(dialog).toContainText("Orders and payments stay without your name.");
  await expect(dialog).toContainText("You can withdraw before an administrator confirms.");
  await expect(page.getByRole("main")).toHaveCount(0);
  await keep.press("Enter");
  await expect(ask).toBeFocused();
  expect(sent).toEqual([]);
  await ask.press("Enter");
  await page.getByRole("alertdialog").getByRole("button", { name: "Request deletion" }).press("Enter");
  await expect(section.getByRole("status")).toHaveText("Request sent.");
  await expect(section).toContainText("It is waiting for an administrator.");
  await section.getByRole("button", { name: "Withdraw the request" }).click();
  await expect(section.getByRole("status")).toContainText("Request withdrawn.");
  await ask.click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Request deletion" }).click();
  await expect(section.getByRole("alert")).toContainText("Try again in 30 minutes.");
  expect(sent).toEqual(["POST", "DELETE", "POST"]);
});

const deletionCredit = { id: "7c4f3f0e-0d43-4f0c-9d0c-0e9f7a3c4444", store_id: 1, bike: "Old city bike", condition: "Rides well", status: "quoted", credit_vnd: 2_000_000, note: null, order_id: null, requested_at: "2026-12-20T02:00:00Z", expires_at: "2027-01-20T02:00:00Z", revision: 2, photo_ids: [], usable: true, received_order_id: "7c4f3f0e-0d43-4f0c-9d0c-0e9f7a3c5555" };

test("a credit the page had not shown is shown before deletion is asked for again", async ({ page }) => {
  await open(page, "en");
  const credit = deletionCredit;
  const sent: unknown[] = [];
  await page.route("**/api/me/trade-ins", (route) => route.fulfill({ json: sent.length ? [credit] : [] }));
  await page.route("**/api/me/deletion", (route) => {
    if (route.request().method() === "GET") return route.fallback();
    sent.push(route.request().postDataJSON());
    return route.fulfill(sent.length === 1 ? { status: 409, json: { detail: { code: "trade_in_credit_unseen" } } } : { json: { requested_at: "2026-12-23T03:10:00Z" } });
  });
  await page.goto("/account/security?section=deletion");
  const section = page.getByRole("region", { name: "Delete my account" });
  const ask = section.getByRole("button", { name: "Request deletion" });
  const dialog = page.getByRole("alertdialog");
  await expect(section).toContainText("no trade-in credit has come back since you asked");
  await expect(section).not.toContainText("Trade-in credit you will lose");
  await ask.click();
  await dialog.getByRole("button", { name: "Request deletion" }).click();
  await expect(section.getByRole("alert")).toContainText("Your trade-in credit changed.");
  await expect(section).toContainText("Trade-in credit you will lose");
  await section.getByRole("button", { name: "Review request" }).click();
  await expect(dialog).toContainText("Old city bike");
  await dialog.getByRole("button", { name: "Request deletion" }).click();
  await expect(section.getByRole("status")).toHaveText("Request sent.");
  expect(sent).toEqual([{ seen_credits: {} }, { seen_credits: { [credit.id]: 2_000_000 } }]);
});

test("a failed deletion credit check can only retry the read", async ({ page }) => {
  await open(page, "vi");
  let posted = 0;
  let allowRead = false;
  await page.route("**/api/me/trade-ins", (route) => route.fulfill(posted && !allowRead
    ? { status: 503 }
    : { json: allowRead ? [{ ...deletionCredit, bike: "Xe đạp phố" }] : [] }));
  await page.route("**/api/me/deletion", (route) => {
    if (route.request().method() !== "POST") return route.fallback();
    posted++;
    return route.fulfill({ status: 409 });
  });
  await page.goto("/account/security?section=deletion");
  const pane = page.getByRole("region", { name: "Xóa tài khoản" });
  await pane.getByRole("button", { name: "Yêu cầu xóa tài khoản" }).press("Enter");
  await page.getByRole("alertdialog").getByRole("button", { name: "Gửi yêu cầu xóa" }).press("Enter");
  await expect(pane.getByText("Không kiểm tra được khoản thu cũ.")).toBeVisible();
  const review = pane.getByRole("button", { name: "Xem lại yêu cầu" });
  await expect(review).toHaveCount(0);
  allowRead = true;
  await pane.getByRole("button", { name: "Thử lại" }).press("Enter");
  await expect(review).toBeVisible();
  await expect(pane).toContainText(/2\.000\.000\s₫/);
  expect(posted).toBe(1);
  await captureSecurity(page, "deletion-refused");
  await review.press("Enter");
  await expect(page.getByRole("alertdialog")).toBeVisible();
  expect(posted).toBe(1);
});

test("an old sign-in is sent to sign in again and comes back here", async ({ page }) => {
  for (const locale of ["vi", "en"] as const) {
    const vi = locale === "vi";
    await open(page, locale);
    await page.route("**/api/me/deletion", (route) => route.request().method() === "POST" ? route.fulfill({ status: 401, json: { detail: { code: "recent_sign_in_required" } } }) : route.fallback());
    await page.route("**/api/auth/login", (route) => route.fulfill({ json: { signed_in: true } }));
    await page.goto("/account/security?section=deletion");
    const ask = page.getByRole("region", { name: vi ? "Xóa tài khoản" : "Delete my account" }).getByRole("button", { name: vi ? "Yêu cầu xóa tài khoản" : "Request deletion" });
    await ask.click();
    await page.getByRole("alertdialog").getByRole("button", { name: vi ? "Gửi yêu cầu xóa" : "Request deletion" }).click();
    await expect(page).toHaveURL(/\/account\/login$/);
    await expect(page.getByRole("status")).toHaveText(vi ? "Để tải dữ liệu hoặc xóa tài khoản, bạn cần đăng nhập lại bằng mật khẩu. Sau đó bạn sẽ quay về trang bảo mật. Nếu bạn đăng nhập bằng Google hoặc Facebook, hãy đặt mật khẩu ở trang bảo mật trước." : "To download your data or delete your account, sign in again with your password. You will then return to the security page. If you sign in with Google or Facebook, set a password on the security page first.");
    for (const theme of ["light", "dark"]) {
      await shopTheme(page, locale, theme);
      await noOverflow(page);
    }
    await page.locator("input[type=email]").fill("test@example.test");
    await page.locator("input[type=password]").fill("local-test-password");
    await page.locator("input[type=password]").press("Enter");
    await expect(page).toHaveURL(/\/account\/security$/);
    await page.getByRole("link", { name: vi ? "Xóa tài khoản" : "Delete my account" }).click();
    await expect(ask).toBeVisible();
  }
});

test("an old sign-in asking for data is sent to sign in again too", async ({ page }) => {
  for (const locale of ["vi", "en"] as const) {
    const vi = locale === "vi";
    await open(page, locale);
    await page.route("**/api/me/export", (route) => route.fulfill({ status: 401, json: { detail: { code: "recent_sign_in_required" } } }));
    await page.route("**/api/auth/login", (route) => route.fulfill({ json: { signed_in: true } }));
    await page.goto("/account/security?section=data");
    const download = page.getByRole("button", { name: vi ? "Tải dữ liệu" : "Download data" });
    await download.click();
    await expect(page).toHaveURL(/\/account\/login$/);
    await expect(page.getByRole("status")).toContainText(vi ? "Để tải dữ liệu hoặc xóa tài khoản, bạn cần đăng nhập lại bằng mật khẩu." : "To download your data or delete your account, sign in again with your password.");
    await page.locator("input[type=email]").fill("test@example.test");
    await page.locator("input[type=password]").fill("local-test-password");
    await page.locator("input[type=password]").press("Enter");
    await expect(page).toHaveURL(/\/account\/security$/);
    await page.getByRole("link", { name: vi ? "Tải dữ liệu" : "Download data" }).click();
    await expect(download).toBeVisible();
  }
});

test("the points a deletion takes are counted before the request is sent", async ({ page }, info) => {
  const directory = process.env.TORI_ACCOUNT_SCREENSHOTS;
  const wallet = { balance: 20000, terms: null, waiting: [] as { points: number; usable_at: null }[], next_expiry: null, entries: [] };
  for (const locale of ["vi", "en"] as const) {
    await open(page, locale);
    await page.route("**/api/me/rewards", (route) => route.fulfill({ json: wallet }));
    const section = page.getByRole("region", { name: locale === "vi" ? "Xóa tài khoản" : "Delete my account" });
    const ask = section.getByRole("button", { name: locale === "vi" ? "Yêu cầu xóa tài khoản" : "Request deletion" });
    for (const [balance, points, text] of [
      [20000, [], locale === "vi" ? "Số điểm thưởng bạn sẽ mất: 20.000." : "Reward points you will lose: 20,000."],
      [20000, [12000, 990], locale === "vi" ? "Số điểm thưởng bạn sẽ mất: 32.990 (gồm 12.990 điểm đang chờ)." : "Reward points you will lose: 32,990 (including 12,990 still waiting)."],
    ] as [number, number[], string][]) {
      Object.assign(wallet, { balance, waiting: points.map((count) => ({ points: count, usable_at: null })) });
      await page.goto("/account/security?section=deletion");
      await expect(section.getByText(text, { exact: true })).toBeVisible();
      await ask.click();
      await expect(page.getByRole("alertdialog")).toContainText(text);
      await noOverflow(page);
      if (locale === "vi" && !points.length && process.env.TORI_SECURITY_AFTER) {
        await page.getByRole("alertdialog").getByRole("button", { name: "Giữ tài khoản" }).click();
        await captureSecurity(page, "deletion-confirm", ask);
      }
    }
    const file = `deletion-points-${info.project.name}-${locale}.png`;
    await page.screenshot({ path: directory ? join(directory, file) : info.outputPath(file) });
    // Nothing to lose, nothing to say.
    Object.assign(wallet, { balance: 0, waiting: [] });
    await page.goto("/account/security?section=deletion");
    await ask.click();
    await expect(page.getByRole("alertdialog")).toBeVisible();
    await expect(page.getByText(/điểm thưởng bạn sẽ mất|points you will lose/)).toHaveCount(0);
  }
  // Without the count there is no button to press.
  await page.route("**/api/me/rewards", (route) => route.fulfill({ status: 503 }));
  await page.goto("/account/security?section=deletion");
  await expect(page.getByRole("region", { name: "Delete my account" }).getByRole("alert")).toBeVisible();
  await expect(page.getByRole("button", { name: "Request deletion" })).toHaveCount(0);
});

test("a credit for an old bike the shop has is named before the deletion is asked for", async ({ page }) => {
  const credit = { id: "t1", store_id: 1, bike: "Old Trek", condition: "Scratched", status: "quoted", credit_vnd: 2_000_000, note: null, order_id: null, requested_at: "2026-12-01T02:00:00Z", expires_at: "2027-01-24T03:30:00Z", revision: 3, photo_ids: [], usable: true, received_order_id: "3f0e8c1a-5b7d-4a52-9c7e-2d1f6b8a9e40" };
  for (const locale of ["vi", "en"] as const) {
    const vi = locale === "vi";
    const text = vi ? /Khoản thu cũ bạn sẽ mất: 2\.000\.000\s₫\. Cửa hàng đã nhận xe cũ của bạn \(Old Trek\)\./ : /Trade-in credit you will lose: ₫2,000,000\. The store already has your old bike \(Old Trek\)\./;
    await open(page, locale);
    let rows = [credit, { ...credit, id: "t2", bike: "Still at home", received_order_id: null }, { ...credit, id: "t3", bike: "Over", usable: false }];
    await page.route("**/api/me/trade-ins", (route) => route.fulfill({ json: rows }));
    await page.goto("/account/security?section=deletion");
    const section = page.getByRole("region", { name: vi ? "Xóa tài khoản" : "Delete my account" });
    await expect(section.getByText(text)).toBeVisible();
    await section.getByRole("button", { name: vi ? "Yêu cầu xóa tài khoản" : "Request deletion" }).click();
    const question = page.getByRole("alertdialog");
    await expect(question).toContainText(text);
    await expect(question).toContainText(vi ? "hãy dùng khoản này trước hoặc nhắn cho cửa hàng ở trang Hỗ trợ" : "use it first or write to us on the Support page");
    await expect(page.getByText(/Still at home|Over/)).toHaveCount(0);
    await noOverflow(page);
    rows = [];
    await page.goto("/account/security?section=deletion");
    await section.getByRole("button", { name: vi ? "Yêu cầu xóa tài khoản" : "Request deletion" }).click();
    await expect(question).toBeVisible();
    await expect(page.getByText(/Khoản thu cũ bạn sẽ mất|credit you will lose/)).toHaveCount(0);
  }
  // A failed list must not hide the loss.
  await page.route("**/api/me/trade-ins", (route) => route.fulfill({ status: 503 }));
  await page.goto("/account/security?section=deletion");
  await expect(page.getByRole("region", { name: "Delete my account" }).getByRole("alert")).toBeVisible();
  await expect(page.getByRole("button", { name: "Request deletion" })).toHaveCount(0);
});

const waiting = [
  { id: "0b6c2f8e-7d0a-4a51-8d0c-3a9f7a3c0001", email: "blocked@example.test", requested_at: "2026-12-21T02:00:00Z", blockers: ["open_order", "open_warranty", "workshop"] },
  { id: "0b6c2f8e-7d0a-4a51-8d0c-3a9f7a3c0002", email: "ready@example.test", requested_at: "2026-12-22T02:00:00Z", blockers: [] },
];

test("the desk sees why a deletion must wait and confirms the rest", async ({ page }, info) => {
  const directory = process.env.TORI_ACCOUNT_SCREENSHOTS;
  await open(page, "en", true, "admin");
  let rows = waiting;
  const confirmed: string[] = [];
  await page.route("**/api/admin/account-deletions?**", (route) => route.fulfill({ json: rows }));
  await page.route("**/api/admin/account-deletions/*/confirm", (route) => {
    confirmed.push(new URL(route.request().url()).pathname);
    if (confirmed.length < 3) return route.fulfill({ status: confirmed.length === 1 ? 401 : 409 });
    rows = waiting.slice(0, 1);
    return route.fulfill({ status: 204 });
  });
  for (const locale of ["vi", "en"] as const) {
    await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
    await page.goto("/admin/account-deletions");
    const blocked = page.getByRole("region", { name: "blocked@example.test" });
    await expect(blocked.getByRole("listitem")).toHaveCount(3);
    await expect(blocked).toContainText(locale === "vi" ? "Yêu cầu bảo hành chưa xử lý xong" : "A warranty claim is still open");
    await blocked.locator("summary").press("Enter");
    await expect(blocked.getByRole("button")).toBeDisabled();
    for (const theme of ["light", "dark"]) {
      const shell = page.locator(".admin-shell");
      if (await shell.getAttribute("data-admin-theme") !== theme) {
        const account = page.getByRole("button", { name: /^(Tài khoản|Account)$/ });
        await account.click();
        await page.getByRole("button", { name: /Giao diện tối|Giao diện sáng|Dark theme|Light theme/ }).click();
        await page.keyboard.press("Escape");
      }
      await expect(shell).toHaveAttribute("data-admin-theme", theme);
      await noOverflow(page);
      const file = `deletions-${info.project.name}-${locale}-${theme}.png`;
      await painted(page);
      await page.screenshot({ path: directory ? join(directory, file) : info.outputPath(file), fullPage: true });
    }
  }
  const ready = page.getByRole("region", { name: "ready@example.test" });
  for (const answer of ["Sign out, sign in again with your password, then confirm. If you only sign in with Google or Facebook, first set a password: in the shop, open Account, then Security and data.", "Not deleted: something is still open.", "The account's personal data was deleted."]) {
    if (await ready.locator("details").getAttribute("open") === null) await ready.locator("summary").press("Enter");
    await ready.getByRole("button", { name: "Confirm deletion" }).click();
    await expect(page.getByRole("alertdialog")).toContainText("ready@example.test will lose the account.");
    await page.getByRole("alertdialog").getByRole("button", { name: "Confirm deletion" }).click();
    await expect(page.getByRole("status").filter({ hasText: answer })).toBeVisible();
  }
  await expect(ready).toHaveCount(0);
  expect(confirmed).toEqual([1, 2, 3].map(() => `/api/admin/account-deletions/${waiting[1].id}/confirm`));
});

test("the desk pages through more requests than one page holds", async ({ page }) => {
  await open(page, "en", true, "admin");
  const many = Array.from({ length: 51 }, (_, index) => ({ ...waiting[0], id: `0b6c2f8e-7d0a-4a51-8d0c-${String(index).padStart(12, "0")}`, email: `blocked-${index}@example.test` }));
  const asked: string[] = [];
  await page.route("**/api/admin/account-deletions?**", (route) => {
    const offset = Number(new URL(route.request().url()).searchParams.get("offset"));
    asked.push(String(offset));
    return route.fulfill({ json: many.slice(offset, offset + 50) });
  });
  await page.goto("/admin/account-deletions");
  await expect(page.getByRole("region", { name: "blocked-49@example.test" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Previous page" })).toBeDisabled();
  await page.getByRole("button", { name: "Next page" }).click();
  await expect(page.getByRole("region", { name: "blocked-50@example.test" })).toBeVisible();
  await expect(page.getByRole("region", { name: "blocked-0@example.test" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Next page" })).toBeDisabled();
  await page.getByRole("button", { name: "Previous page" }).click();
  await expect(page.getByRole("region", { name: "blocked-0@example.test" })).toBeVisible();
  expect(asked).toEqual(["0", "50", "0"]);
});

test("shop staff cannot open the deletion desk", async ({ page }) => {
  await open(page, "en", true, "staff");
  await page.goto("/admin/account-deletions");
  await expect(page.getByRole("heading", { name: "Access denied" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Account deletions" })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Back to orders" })).toHaveAttribute("href", "/admin/orders");
});

test("the privacy page is reached from every page and fits", async ({ page }, info) => {
  const directory = process.env.TORI_ACCOUNT_SCREENSHOTS;
  for (const locale of ["vi", "en"] as const) {
    await open(page, locale);
    await page.goto("/support");
    await page.getByRole("contentinfo").getByRole("link", { name: locale === "vi" ? "Quyền riêng tư" : "Privacy" }).click();
    await expect(page.getByRole("heading", { level: 1, name: locale === "vi" ? "Quyền riêng tư" : "Privacy" })).toBeVisible();
    await expect(page.getByRole("heading", { level: 2 })).toHaveCount(5);
    // Every use of a customer's own data to suggest something stands in one place.
    const personal = page.getByRole("heading", { level: 2, name: locale === "vi" ? "Dùng dữ liệu để gợi ý cho bạn" : "Using data to suggest things to you" }).locator("..");
    for (const use of locale === "vi" ? ["Gợi ý mua thêm:", "Ưu đãi điểm cá nhân:", "Ngày bảo dưỡng tới", "tắt sẵn, có hai nút bật, tắt riêng", "chỉ khi bạn bật"] : ["Suggestions:", "Personal point offers:", "next service date", "off at first, with two separate switches", "only when you turn them on"]) await expect(personal).toContainText(use);
    await expect(page.getByRole("article")).toContainText(locale === "vi" ? "mô tả và ảnh xe cũ khi hỏi thu cũ" : "the description and photos of an old bike you want to trade in");
    await expect(page.getByText(locale === "vi" ? "Mã tham chiếu thanh toán do nhân viên nhập được giữ nguyên để tra lại khoản tiền." : "Payment references typed by staff stay as they are, so that money can be traced.")).toBeVisible();
    // A review can carry a name its author chose: say what happens to it.
    await expect(page.getByRole("listitem").filter({ hasText: locale === "vi" ? "Tên hiển thị và ảnh của đánh giá bị xóa cùng tài khoản" : "The display name and the photos of a review are removed with the account" }))
      .toContainText(locale === "vi" ? "xóa đánh giá trước" : "delete the review first");
    await expect(page.getByText(locale === "vi" ? "vốn không kèm tên" : "never showed a name")).toHaveCount(0);
    await expect(page.getByText(locale === "vi" ? "Mô tả việc sửa xe và vị trí lắp phụ tùng cũng được giữ nguyên; nhân viên được nhắc không ghi tên hay số điện thoại vào đó." : "Descriptions of repair work and of where a part was fitted stay as they are too; staff are reminded not to write a name or phone number there.")).toBeVisible();
    for (const theme of ["light", "dark"]) {
      await shopTheme(page, locale, theme);
      await noOverflow(page);
      const file = `privacy-${info.project.name}-${locale}-${theme}.png`;
      await page.screenshot({ path: directory ? join(directory, file) : info.outputPath(file), fullPage: true });
    }
  }
});

test("the security page fits in both languages and themes", async ({ page }, info) => {
  const directory = process.env.TORI_ACCOUNT_SCREENSHOTS;
  for (const locale of ["vi", "en"] as const) {
    await open(page, locale);
    await page.goto("/account/security");
    for (const theme of ["light", "dark"]) {
      await shopTheme(page, locale, theme);
      const vi = locale === "vi";
      const password = page.getByLabel(vi ? "Mật khẩu hiện tại" : "Current password");
      const nav = page.getByRole("navigation", { name: vi ? "Bảo mật và dữ liệu" : "Security and data" });
      await expect(nav.getByRole("link", { name: vi ? "Mật khẩu" : "Password" })).toHaveAttribute("aria-current", "page");
      await expect(password).toBeVisible();
      await expect(page.getByRole("region", { name: vi ? "Thiết bị đang đăng nhập" : "Signed-in devices" })).toHaveCount(0);
      const devices = nav.getByRole("link", { name: vi ? "Thiết bị đăng nhập" : "Signed-in devices" });
      await devices.press("Enter");
      await expect(devices).toHaveAttribute("aria-current", "page");
      await expect(page.getByText(/^Edge (trên|on) Windows$/)).toBeVisible();
      await expect(password).toBeHidden();
      await noOverflow(page);
      await page.goBack();
      await expect(password).toBeVisible();
      await noOverflow(page);
      const file = `security-${info.project.name}-${locale}-${theme}.png`;
      await painted(page);
      await page.screenshot({ path: directory ? join(directory, file) : info.outputPath(file), fullPage: true });
    }
    if (locale === "vi") await captureSecurity(page, "security");
  }
});
