import { expect, test } from "@playwright/test";

const order = "a0bae164-07f7-4074-8653-68c3b3fd436f";
const token = "mail-proof";

for (const [locale, name, phone, saved, invalid, privacy] of [
  ["vi", "Họ và tên", "Số điện thoại", "Đã lưu thông tin tài khoản.", "Hãy nhập đúng một số điện thoại", "Cả hai có trong bản tải xuống dữ liệu cá nhân và bị xóa khi tài khoản bị xóa."],
  ["en", "Full name", "Phone number", "Account details saved.", "Enter exactly one phone number", "Both are included in your personal data download and removed when your account is deleted."],
] as const) test(`edits the signed-in customer's details with the keyboard (${locale})`, async ({ page }) => {
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  await page.emulateMedia({ colorScheme: locale === "vi" ? "dark" : "light", reducedMotion: "reduce" });
  let contact = { name: "Nguyễn Hà", phone: "0901234567" };
  let writes = 0;
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "buyer@example.test", role: "customer", ...contact } }));
  await page.route("**/api/me/orders", (route) => route.fulfill({ json: [] }));
  await page.route("**/api/me/profile", (route) => {
    expect(route.request().method()).toBe("PUT");
    contact = route.request().postDataJSON();
    writes += 1;
    return route.fulfill({ status: 204 });
  });
  await page.goto("/account");
  const details = page.getByText(locale === "vi" ? "Thông tin tài khoản" : "Account details", { exact: true });
  await details.press("Enter");
  const nameField = page.getByLabel(name, { exact: true });
  const phoneField = page.getByLabel(phone, { exact: true });
  await expect(nameField).toHaveValue(contact.name);
  await nameField.fill(" Nguyễn An ");
  await nameField.press("Tab");
  await expect(phoneField).toBeFocused();
  await phoneField.fill("0901234567, 0912345678");
  await phoneField.press("Enter");
  await expect(phoneField).toBeFocused();
  await expect(phoneField).toHaveAccessibleDescription(new RegExp(invalid));
  expect(writes).toBe(0);
  await phoneField.fill("+84 912 345 678");
  await phoneField.press("Enter");
  await expect(page.getByText(saved)).toBeVisible();
  expect(contact).toEqual({ name: "Nguyễn An", phone: "+84 912 345 678" });
  await page.reload();
  await details.press("Enter");
  await expect(nameField).toHaveValue("Nguyễn An");
  await expect(phoneField).toHaveValue("+84 912 345 678");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.goto("/privacy");
  await expect(page.getByText(privacy)).toBeVisible();
});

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
  await expect(page.getByRole("status")).toContainText("we’ll try to send a link");
  await page.goto(`/account/verify#token=${token}`);
  await expect(page).toHaveURL(/\/account\/verify$/);
  expect(submitted).toBe(0);
  await page.getByLabel("New password").fill("a secure test password");
  await page.getByLabel("New password").press("Enter");
  await expect(page.getByRole("status")).toContainText("Password saved");
  expect(submitted).toBe(1);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});

for (const [locale, field, send, sent, wait, again, repeated, later, change, rule] of [
  ["vi", "Địa chỉ email", "Gửi liên kết xác minh", "Nếu địa chỉ này chưa có tài khoản, chúng tôi sẽ cố gắng gửi liên kết đến lan@exmaple.test.", "Gửi lại được sau 30 giây", "Gửi lại email", "Đã yêu cầu gửi lại.", "hãy thử lại sau 30 phút", "Dùng địa chỉ khác", "Mật khẩu cần ít nhất 12 ký tự."],
  ["en", "Email address", "Send verification link", "If this address has no account yet, we’ll try to send a link to lan@exmaple.test.", "Send again in 30 seconds", "Send the email again", "Requested again.", "try again in 30 minutes", "Use another address", "The password needs at least 12 characters."],
] as const) test(`sign-up names the address, sends again after a wait and shows the password rule (${locale})`, async ({ page }) => {
  await page.clock.install();
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  const asked: unknown[] = [];
  await page.route("**/api/auth/email/signup", (route) => {
    asked.push(route.request().postDataJSON());
    return route.fulfill({ status: 202, json: { accepted: true } });
  });
  await page.goto("/account/signup");
  await page.getByLabel(field).fill("lan@exmaple.test");
  await page.getByRole("button", { name: send }).click();
  await expect(page.getByRole("status")).toContainText(sent);
  // The button that was pressed is gone or locked, so the answer takes the focus.
  await expect(page.getByRole("status")).toBeFocused();
  for (const count of [2, 3]) {
    await expect(page.getByRole("button", { name: wait })).toBeDisabled();
    await page.clock.fastForward(30_000);
    await page.getByRole("button", { name: again }).click();
    await expect(page.getByRole("status")).toContainText(repeated);
    await expect(page.getByRole("status")).toBeFocused();
    await expect.poll(() => asked).toEqual(Array(count).fill({ email: "lan@exmaple.test" }));
  }
  // The server sends no fourth email in this half hour, so the page offers none.
  await expect(page.getByText(later)).toBeVisible();
  await expect(page.getByRole("button", { name: wait })).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.getByRole("button", { name: change }).click();
  await expect(page.getByLabel(field)).toBeFocused();
  await page.goto(`/account/verify#token=${token}`);
  await expect(page.getByText(rule)).toBeVisible();
  await expect(page.locator("input[name=password]")).toHaveAccessibleDescription(rule);
});

for (const [locale, field, words] of [
  ["vi", "Mật khẩu mới", "Chưa thực hiện được yêu cầu. Hãy thử lại sau ít phút."],
  ["en", "New password", "Could not complete this request. Try again in a few minutes."],
] as const) for (const mode of ["verify", "reset"]) {
  test(`${mode} after too many tries asks to wait, not for a new link (${locale})`, async ({ page }) => {
    await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
    await page.route(`**/api/auth/email/${mode}`, (route) => route.fulfill({ status: 429, json: { detail: "Too many sign-in attempts" } }));
    await page.goto(`/account/${mode}#token=${token}`);
    await page.getByLabel(field, { exact: true }).fill("a secure test password");
    await page.getByLabel(field, { exact: true }).press("Enter");
    await expect(page.getByRole("alert")).toHaveText(words);
  });
}

for (const [locale, address, order_, words] of [
  ["vi", "Địa chỉ email", "Mã đơn hàng đầy đủ", "Chưa thực hiện được yêu cầu. Hãy thử lại sau ít phút."],
  ["en", "Email address", "Full order ID", "Could not complete this request. Try again in a few minutes."],
] as const) for (const [mode, path] of [
  ["forgot", "auth/email/forgot"], ["signup", "auth/email/signup"], ["order-access", "order-access"], ["claim", "order-claims/request"],
] as const) {
  test(`${mode} asks to wait when the server is busy (${locale})`, async ({ page }) => {
    await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
    let status = 429;
    if (mode === "claim") await page.route("**/api/me", (route) => route.fulfill({ json: { role: "customer" } }));
    await page.route(`**/api/${path}`, (route) => route.fulfill({ status, json: {} }));
    await page.goto(`/account/${mode}`);
    const field = page.getByLabel(address, { exact: true });
    await field.fill("test@example.test");
    if (mode === "order-access" || mode === "claim") await page.getByLabel(order_, { exact: true }).fill(order);
    const alert = page.getByRole("alert");
    for (status of [429, 503]) {
      const answer = page.waitForResponse(`**/api/${path}`);
      await field.press("Enter");
      await answer;
      await expect(alert).toHaveText(words);
    }
    status = 422;
    await field.press("Enter");
    await expect(alert).not.toHaveText(words);
  });
}

for (const [locale, theme, email, notice] of [
  ["vi", "dark", "Địa chỉ email", "Hãy kiểm tra thư rác và yêu cầu liên kết mới nếu sau 30 phút bạn vẫn chưa nhận được."],
  ["en", "light", "Email address", "Check your spam folder and request a new link if you haven’t received one after 30 minutes."],
] as const) for (const [width, height] of [[390, 844], [1440, 900]] as const) {
  test(`reset gives the same retry guidance for every address (${locale}, ${width}px)`, async ({ page }) => {
    await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
    await page.setViewportSize({ width, height });
    await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
    await page.route("**/api/auth/email/forgot", (route) => route.fulfill({ status: 202 }));
    const answers = [];
    for (const address of ["member@example.test", "unknown@example.test"]) {
      await page.goto("/account/forgot");
      const field = page.getByLabel(email, { exact: true });
      await field.fill(address);
      await field.press("Enter");
      const status = page.getByRole("status").filter({ hasText: notice });
      await expect(status).toBeVisible();
      answers.push(await status.textContent());
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    }
    expect(answers[0]).toEqual(answers[1]);
  });
}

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
  await page.getByRole("button", { name: "Gửi liên kết đặt lại mật khẩu" }).click();
  await expect(page.getByRole("status")).toContainText("Hãy kiểm tra thư rác");
  await page.goto(`/account/reset#token=${token}`);
  await page.getByLabel("Mật khẩu mới", { exact: true }).fill("a fresh test password");
  await page.getByRole("button", { name: "Lưu mật khẩu mới" }).click();
  await expect(page).toHaveURL(/\/account$/);
  await expect(page.getByText("Bạn chưa có đơn hàng nào.")).toBeVisible();
  await page.goto("/account/order-access");
  await page.getByLabel("Địa chỉ email").fill("test@example.test");
  await page.getByLabel("Mã đơn hàng").fill(order);
  await page.getByRole("button", { name: "Gửi liên kết xem đơn" }).click();
  await expect(page.getByRole("status")).toContainText("Nếu thông tin khớp");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.goto(`/account/order-access#token=${token}`);
  await expect(page).toHaveURL(/\/account\/order-access$/);
  await page.getByRole("button", { name: "Mở đơn hàng" }).click();
  await expect(page).toHaveURL(new RegExp(`/orders/${order}$`));
});

for (const [locale, title, email, id, send, missing, invalid] of [
  ["vi", "Tra cứu đơn hàng", "Địa chỉ email", "Mã đơn hàng đầy đủ", "Gửi liên kết xem đơn", "Nhập mã đơn hàng đầy đủ.",
    "Không gửi được yêu cầu. Hãy kiểm tra email và mã đơn đầy đủ."],
  ["en", "Find an order", "Email address", "Full order ID", "Send order link", "Enter the full order ID.",
    "Request failed. Check the email and full order ID."],
] as const) test(`order lookup keeps the full reference and gives a neutral reply on retry (${locale})`, async ({ page }) => {
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  await page.emulateMedia({ colorScheme: locale === "vi" ? "dark" : "light", reducedMotion: "reduce" });
  const requests: unknown[] = [];
  await page.route("**/api/order-access", (route) => {
    expect(route.request().method()).toBe("POST");
    requests.push(route.request().postDataJSON());
    return route.fulfill({ status: requests.length === 1 ? 422 : 202 });
  });
  await page.goto("/account/order-access");
  const panel = page.getByRole("region", { name: title });
  await expect(panel.getByRole("heading", { name: title })).toBeVisible();
  const address = panel.getByLabel(email, { exact: true });
  const reference = panel.getByLabel(id, { exact: true });
  const submit = panel.getByRole("button", { name: send });
  await address.fill("buyer@example.test");
  await address.press("Enter");
  await expect(reference).toBeFocused();
  expect(await reference.evaluate((input: HTMLInputElement) => input.validationMessage)).toBe(missing);
  expect(requests).toHaveLength(0);
  await reference.fill(order);
  await reference.press("Tab");
  await expect(submit).toBeFocused();
  await expect(panel.getByText(order, { exact: true })).toBeVisible();
  await submit.press("Enter");
  await expect(panel.getByRole("alert")).toHaveText(invalid);
  await expect(reference).toHaveValue(order);
  await expect(address).toHaveValue("buyer@example.test");
  await submit.press("Enter");
  const response = panel.getByRole("status");
  await expect(response).toBeFocused();
  const neutral = await response.innerText();
  await page.reload();
  await address.fill("unknown@example.test");
  await reference.fill(order);
  await reference.press("Enter");
  await expect(response).toHaveText(neutral);
  expect(requests).toEqual([
    { email: "buyer@example.test", order_id: order },
    { email: "buyer@example.test", order_id: order },
    { email: "unknown@example.test", order_id: order },
  ]);
});

for (const [locale, email, open, badLink, retry, browser, clear, badClear, cleared] of [
  ["vi", "Địa chỉ email", "Mở đơn hàng", "Không mở được đơn hàng bằng liên kết này.", "Tra cứu lại",
    "Quyền xem trên trình duyệt này", "Xóa quyền xem đơn hàng trên trình duyệt này", "Chưa xóa được quyền xem trên trình duyệt này.", "Đã xóa quyền xem đơn hàng."],
  ["en", "Email address", "Open order", "Could not open the order with this link.", "Look up again",
    "Access on this browser", "Remove guest access from this browser", "Could not remove access on this browser.", "Guest access removed."],
] as const) test(`order lookup clears refused proof and reports browser access refusal beside its action (${locale})`, async ({ page }) => {
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  let redemptions = 0;
  let removals = 0;
  await page.route("**/api/order-access/redeem", (route) => {
    redemptions += 1;
    expect(route.request().postDataJSON()).toEqual({ token });
    return route.fulfill({ status: 400 });
  });
  await page.route("**/api/order-access", (route) => {
    expect(route.request().method()).toBe("DELETE");
    removals += 1;
    return route.fulfill({ status: removals === 1 ? 403 : 204 });
  });
  await page.goto(`/account/order-access#token=${token}`);
  await expect(page).toHaveURL(/\/account\/order-access$/);
  const main = page.getByRole("main");
  const address = main.getByLabel(email, { exact: true });
  await expect(address).toHaveCount(0);
  await expect(main.getByRole("region", { name: browser })).toHaveCount(0);
  expect(redemptions).toBe(0);
  await main.getByRole("button", { name: open }).press("Enter");
  await expect(main.getByRole("alert")).toContainText(badLink);
  await expect(main.getByRole("button", { name: open })).toHaveCount(0);
  await main.getByRole("button", { name: retry }).press("Enter");
  await expect(address).toBeFocused();
  await expect(address).toHaveValue("");
  await address.fill("buyer@example.test");
  const access = main.getByRole("region", { name: browser });
  const remove = access.getByRole("button", { name: clear });
  await expect(remove).toHaveJSProperty("form", null);
  await remove.press("Enter");
  await expect(access.getByRole("alert")).toContainText(badClear);
  await expect(access.getByRole("status")).toHaveCount(0);
  await remove.press("Enter");
  await expect(access.getByRole("status")).toHaveText(cleared);
  await expect(address).toHaveValue("buyer@example.test");
  expect(redemptions).toBe(1);
  expect(removals).toBe(2);
});

for (const [locale, ends, again] of [
  ["vi", "Khi bạn đăng xuất hoặc khi phiên đăng nhập hết hạn sau 7 ngày", "Đơn hàng mở lại được bằng mã đơn hàng đầy đủ và email đã đặt. Về lịch hẹn, bạn hãy liên hệ cửa hàng."],
  ["en", "When you sign out, or when your sign-in ends after 7 days", "You can reopen an order with its full order ID and your email. For a visit, ask the store."],
] as const) {
  test(`account says when guest visits close and how to reach them again (${locale})`, async ({ page }) => {
    await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
    await page.route("**/api/me", (route) => route.fulfill({ json: { email: "test@example.test", role: "customer" } }));
    await page.route("**/api/me/orders", (route) => route.fulfill({ json: [] }));
    await page.goto("/account");
    const help = page.locator("main details p", { hasText: ends });
    const signOut = page.getByRole("button", { name: locale === "vi" ? "Đăng xuất" : "Sign out" });
    await expect(signOut).toHaveAccessibleDescription(locale === "vi" ? "Trình duyệt sẽ quên dữ liệu khách." : "This browser clears guest access.");
    await expect(help).toBeHidden();
    const more = page.getByText(locale === "vi" ? "Tìm hiểu thêm" : "Learn more", { exact: true });
    await more.press("Enter");
    await expect(help).toBeVisible();
    await expect(help).toContainText(again);
    await more.press("Space");
    await expect(help).toBeHidden();
  });
}

for (const locale of ["vi", "en"] as const) test(`claim links an order only after separate confirmation (${locale})`, async ({ page }) => {
  const vi = locale === "vi";
  await page.addInitScript((lang) => localStorage.setItem("tori-locale", lang), locale);
  await page.route("**/api/auth/login", (route) => route.fulfill({ json: { email: "test@example.test", role: "customer" } }));
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "test@example.test", role: "customer" } }));
  await page.route("**/api/me/orders", (route) => route.fulfill({ json: [{ order_id: order, state: "kept", currency: "USD", total_minor: 10000 }] }));
  await page.route("**/api/order-claims/request", (route) => {
    expect(route.request().postDataJSON()).toEqual({ email: "test@example.test", order_id: order });
    return route.fulfill({ status: 202 });
  });
  await page.route(`**/api/orders/${order}`, (route) => route.fulfill({ status: 404 }));
  let confirmed = 0;
  await page.route("**/api/order-claims", async (route) => {
    confirmed += 1;
    expect(route.request().postDataJSON()).toEqual({ token });
    await route.fulfill({ json: { order_id: order } });
  });
  await page.goto("/account/login");
  const main = page.locator("main");
  const email = main.getByLabel(vi ? "Địa chỉ email" : "Email address", { exact: true });
  await email.fill("test@example.test");
  await main.getByLabel(vi ? "Mật khẩu" : "Password", { exact: true }).fill("a secure test password");
  await main.getByRole("button", { name: vi ? "Đăng nhập" : "Sign in", exact: true }).click();
  await expect(main.getByRole("link", { name: vi ? "Xem đơn hàng" : "View order" })).toHaveAttribute("href", `/orders/${order}`);
  await main.getByRole("link", { name: vi ? "Thêm đơn hàng vào tài khoản" : "Claim a guest order" }).click();
  await expect(main.getByRole("heading", { name: vi ? "Thêm đơn vào tài khoản" : "Link an order" })).toBeVisible();
  await expect(main.getByText(vi ? /email bạn dùng để đặt hàng/ : /email address you used to order/)).toBeVisible();
  await expect(main.getByRole("link")).toHaveCount(0);
  await email.fill("test@example.test");
  const fullId = main.getByLabel(vi ? "Mã đơn hàng đầy đủ" : "Full order ID", { exact: true });
  await email.press("Tab");
  await expect(fullId).toBeFocused();
  await fullId.fill(order);
  await main.getByRole("button", { name: vi ? "Gửi liên kết xác nhận" : "Send confirmation link" }).press("Enter");
  const sent = main.getByRole("status").filter({ hasText: vi ? "Nếu thông tin khớp" : "If these details match" });
  await expect(sent).toBeFocused();
  await page.goto(`/account/claim#token=${token}`);
  await expect(page).toHaveURL(/\/account\/claim$/);
  await expect(main.getByText(vi ? /Quyền xem đơn qua liên kết khách sẽ bị xóa/ : /Guest links that opened the order will lose access/)).toBeVisible();
  await expect(main.getByRole("textbox")).toHaveCount(0);
  expect(confirmed).toBe(0);
  await main.getByRole("button", { name: vi ? "Thêm đơn vào tài khoản" : "Link order", exact: true }).press("Enter");
  await expect(page).toHaveURL(new RegExp(`/orders/${order}$`));
  expect(confirmed).toBe(1);
});

test("social sign-in buttons load local marks and use normal links", async ({ page }) => {
  const externalRequests: string[] = [];
  page.on("request", (request) => {
    const url = new URL(request.url());
    if (url.hostname !== "127.0.0.1" && url.hostname !== "localhost") externalRequests.push(request.url());
  });

  await page.route("**/api/auth/providers", (route) => route.fulfill({ json: ["google", "facebook"] }));
  await page.goto("/account/login");
  for (const [locale, theme, googleText, facebookText] of [
    ["vi", "light", "Tiếp tục với Google", "Tiếp tục với Facebook"],
    ["en", "dark", "Continue with Google", "Continue with Facebook"],
  ] as const) {
    await page.evaluate((value) => localStorage.setItem("tori-locale", value), locale);
    await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
    await page.goto("/account/login");

    const google = page.getByRole("link", { name: googleText });
    const facebook = page.getByRole("link", { name: facebookText });
    await expect(google).toHaveAttribute("href", "/api/auth/google/start");
    await expect(facebook).toHaveAttribute("href", "/api/auth/facebook/start");

    for (const [button, src] of [[google, "/google-g.svg"], [facebook, "/facebook-f.svg"]] as const) {
      const image = button.locator("img");
      await expect(image).toHaveAttribute("src", src);
      expect(await image.evaluate((node: HTMLImageElement) => node.complete && node.naturalWidth > 0)).toBe(true);
    }
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  }
  expect(externalRequests).toEqual([]);
});

test("the sign-in page shows only the providers that are switched on", async ({ page }) => {
  let on: string[] | null = ["facebook"];
  await page.route("**/api/auth/providers", (route) => on ? route.fulfill({ json: on }) : route.fulfill({ status: 500 }));
  await page.goto("/account/login");
  await expect(page.getByRole("link", { name: "Tiếp tục với Facebook" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Tiếp tục với Google" })).toHaveCount(0);
  for (on of [[], null]) {
    const answered = page.waitForResponse("**/api/auth/providers");
    await page.reload();
    await answered;
    await expect(page.getByRole("button", { name: "Đăng nhập" })).toBeVisible();
    await expect(page.locator(".social-login")).toHaveCount(0);
  }
});

for (const locale of ["vi", "en"] as const) test(`sign-in resumes checkout and shows validation and pending states (${locale})`, async ({ page }) => {
  const vi = locale === "vi";
  await page.addInitScript((lang) => {
    localStorage.setItem("tori-locale", lang);
    if (location.pathname === "/account/login") history.replaceState({ ...history.state, usr: { next: "/checkout" } }, "");
  }, locale);
  await page.emulateMedia({ colorScheme: vi ? "dark" : "light", reducedMotion: "reduce" });
  await page.route("**/api/auth/providers", (route) => route.fulfill({ json: ["google"] }));
  let release: () => void = () => {};
  const pending = new Promise<void>((resolve) => { release = resolve; });
  await page.route("**/api/auth/login", async (route) => {
    await pending;
    await route.fulfill({ json: { role: "customer", email: "buyer@example.test" } });
  });
  await page.goto("/account/login");
  await expect(page.getByText(vi ? "Đăng nhập xong, bạn sẽ quay lại thanh toán." : "You’ll return to checkout after signing in.")).toBeVisible();
  await expect(page.getByRole("link", { name: vi ? "Tiếp tục với Google" : "Continue with Google" })).toHaveAttribute("href", "/api/auth/google/start?next=checkout");
  const email = page.locator("main").getByLabel(vi ? "Địa chỉ email" : "Email address");
  const password = page.locator("main").getByLabel(vi ? "Mật khẩu" : "Password", { exact: true });
  const submit = page.locator("main form button[type=submit]");
  await submit.press("Enter");
  await expect(email).toBeFocused();
  expect(await email.evaluate((input: HTMLInputElement) => input.validationMessage)).toBe(vi ? "Nhập địa chỉ email." : "Enter your email address.");
  await email.fill("buyer@example.test");
  await email.press("Enter");
  await expect(password).toBeFocused();
  expect(await password.evaluate((input: HTMLInputElement) => input.validationMessage)).toBe(vi ? "Nhập mật khẩu." : "Enter your password.");
  await password.fill("a secure test password");
  await password.press("Enter");
  try {
    await expect(submit).toHaveText(vi ? "Đang đăng nhập…" : "Signing in…");
    await expect(submit).toBeDisabled();
  } finally {
    release();
  }
  await expect(page).toHaveURL(/\/checkout$/);
});

test("social sign-in errors are explained in Vietnamese and English", async ({ page }) => {
  const cases = [
    ["declined", "Bạn đã hủy đăng nhập.", "You cancelled sign-in."],
    ["provider_unavailable", "Cửa hàng chưa bật cách đăng nhập này.", "This sign-in method is not enabled right now."],
    ["provider_error", "Google hoặc Facebook vừa trả lỗi. Vui lòng thử lại.", "Google or Facebook returned an error. Please try again."],
    ["invalid_token", "Google hoặc Facebook trả về thông tin đăng nhập không hợp lệ. Vui lòng thử lại.", "Google or Facebook returned an invalid sign-in response. Please try again."],
    ["invalid_state", "Phiên đăng nhập đã hết hạn hoặc không khớp. Vui lòng thử lại.", "Your sign-in session expired or did not match. Please try again."],
    ["rate_limited", "Bạn đã thử quá nhiều lần. Vui lòng chờ một lúc rồi thử lại.", "Too many attempts. Please wait a moment and try again."],
    ["email_missing", "Tài khoản này chưa cung cấp địa chỉ email nên không thể đăng nhập.", "This account did not share an email address, so sign-in could not continue."],
    ["account_unavailable", "Tài khoản này hiện đã bị khóa hoặc không khả dụng.", "This account is unavailable or has been disabled."],
    ["__proto__", "Không thể hoàn tất yêu cầu. Hãy kiểm tra thông tin hoặc yêu cầu liên kết mới.", "Could not complete this request. Check your details or request a new link."],
    ["constructor", "Không thể hoàn tất yêu cầu. Hãy kiểm tra thông tin hoặc yêu cầu liên kết mới.", "Could not complete this request. Check your details or request a new link."],
    ["unknown_code", "Không thể hoàn tất yêu cầu. Hãy kiểm tra thông tin hoặc yêu cầu liên kết mới.", "Could not complete this request. Check your details or request a new link."],
  ] as const;

  await page.goto("/account/login");
  for (const [locale, idx] of [["vi", 1], ["en", 2]] as const) {
    await page.evaluate((value) => localStorage.setItem("tori-locale", value), locale);
    for (const row of cases) {
      await page.goto(`/account/login?oauth_error=${row[0]}`);
      await expect(page.getByRole("alert")).toHaveText(row[idx]);
    }
  }
});

test("social check and confirmation work in both languages", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/account/social-check");
  for (const [locale, checkHeading, confirmHeading, missingText, backText] of [
    ["vi", "Kiểm tra email để tiếp tục", "Xác nhận email", "Mở liên kết trong trình duyệt đã dùng để đăng ký.", "Quay lại đăng nhập"],
    ["en", "Check your email to continue", "Confirm email", "Open the link in the browser you used to sign up.", "Back to sign in"],
  ] as const) {
    await page.evaluate((value) => localStorage.setItem("tori-locale", value), locale);
    await page.goto("/account/social-check");
    await expect(page.getByRole("heading", { name: checkHeading })).toBeVisible();
    await expect(page.getByRole("link", { name: locale === "en" ? "Go to sign-in" : backText })).toHaveAttribute("href", "/account/login");
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);

    await page.goto("/account/social-confirm");
    await expect(page.getByRole("heading", { name: confirmHeading })).toBeVisible();
    await expect(page.getByText(missingText)).toBeVisible();
    await expect(page.locator("main").getByRole("button")).toHaveCount(0);
    await expect(page.getByRole("link", { name: backText })).toHaveAttribute("href", "/account/login");
  }

  let submitted = 0;
  await page.route("**/api/auth/social/confirm", async (route) => {
    submitted += 1;
    expect(route.request().postDataJSON()).toEqual({ token });
    if (submitted === 1) return route.fulfill({ status: 409 });
    if (submitted === 2) return route.fulfill({ status: 400 });
    return route.fulfill({ json: { signed_in: true } });
  });
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "fb@example.test", role: "customer" } }));
  await page.route("**/api/me/orders", (route) => route.fulfill({ json: [] }));

  await page.evaluate(() => localStorage.setItem("tori-locale", "vi"));
  await page.goto("/account/login");
  await page.goto(`/account/social-confirm?next=checkout#token=${token}`);
  await expect(page).toHaveURL(/\/account\/social-confirm$/);
  expect(submitted).toBe(0);

  const submitButton = page.getByRole("button", { name: "Xác nhận đăng ký" });
  await submitButton.press("Enter");
  await expect(page.getByRole("alert")).toContainText("trình duyệt đã dùng");
  await expect(page).toHaveURL(/\/account\/social-confirm$/);
  await submitButton.press("Enter");
  await expect(page.getByRole("alert")).toContainText("Không thể xác nhận liên kết này.");
  await expect(page.locator("main").getByRole("link", { name: "Quay lại đăng nhập" })).toHaveAttribute("href", "/account/login");
  await submitButton.press("Enter");
  await expect(page).toHaveURL(/\/checkout$/);
  expect(submitted).toBe(3);

  await page.evaluate(() => localStorage.setItem("tori-locale", "en"));
  await page.goto(`/account/social-confirm?next=${encodeURIComponent("https://example.test/checkout")}#token=${token}`);
  await page.getByRole("button", { name: "Confirm signup", exact: true }).press("Enter");
  await expect(page).toHaveURL(/\/account$/);
});


for (const locale of ["vi", "en"] as const) test(`claim gate hides fields while checking, after an error, and for guests and staff (${locale})`, async ({ page }) => {
  const vi = locale === "vi";
  await page.addInitScript((lang) => localStorage.setItem("tori-locale", lang), locale);
  let releaseCheck!: () => void;
  const checking = new Promise<void>((resolve) => { releaseCheck = resolve; });
  let role = "staff";
  let status = 503;
  let writes = 0;
  await page.route("**/api/me", async (route) => {
    await checking;
    return route.fulfill({ status, json: { role } });
  });
  await page.route("**/api/order-claims**", (route) => {
    writes++;
    return route.fulfill({ status: 401 });
  });
  await page.goto("/account/claim");
  const main = page.locator("main");
  const signIn = main.getByRole("link", { name: vi ? "Đăng nhập" : "Sign in", exact: true });
  await expect(main.getByText(vi ? "Đang kiểm tra tài khoản…" : "Checking your account…")).toBeVisible();
  await expect(main.getByRole("textbox")).toHaveCount(0);
  releaseCheck();
  await expect(main.getByRole("alert")).toHaveText(vi ? "Không kiểm tra được tài khoản." : "Could not check account.");
  await expect(signIn).toHaveCount(0);
  await expect(main.getByRole("textbox")).toHaveCount(0);
  status = 401;
  await main.getByRole("button", { name: vi ? "Thử lại" : "Try again" }).press("Enter");
  await expect(signIn).toHaveAttribute("href", "/account/login");
  await expect(main.getByRole("link", { name: vi ? "Chỉ xem đơn hàng" : "Just look up an order" })).toHaveAttribute("href", "/account/order-access");
  await expect(main.getByRole("textbox")).toHaveCount(0);
  status = 200;
  await page.reload();
  await expect(signIn).toBeVisible();
  await expect(main.getByRole("textbox")).toHaveCount(0);
  expect(writes).toBe(0);
});

test("claim proof survives sign-in in a separate tab and refocus requires a deliberate confirmation again after a refused session", async ({ page, context }) => {
  await context.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  let signedIn = false;
  let attempts = 0;
  await context.route("**/api/**", (route) => {
    switch (new URL(route.request().url()).pathname) {
      case "/api/me": return route.fulfill(signedIn ? { json: { role: "customer", email: "buyer@example.test" } } : { status: 401 });
      case "/api/auth/login":
        signedIn = true;
        return route.fulfill({ json: { role: "customer" } });
      case "/api/order-claims":
        expect(route.request().postDataJSON()).toEqual({ token });
        if (++attempts === 1) {
          signedIn = false;
          return route.fulfill({ status: 401 });
        }
        return route.fulfill({ json: { order_id: order } });
      case "/api/me/orders": return route.fulfill({ json: [] });
      default: return route.fulfill({ status: 404 });
    }
  });
  await page.goto(`/account/claim#token=${token}`);
  const main = page.locator("main");
  const signIn = main.getByRole("link", { name: "Sign in", exact: true });
  const confirm = main.getByRole("button", { name: "Link order", exact: true });
  await expect(page).toHaveURL(/\/account\/claim$/);
  await expect(confirm).toHaveCount(0);
  await expect(main.getByRole("textbox")).toHaveCount(0);
  await expect(signIn).toHaveAttribute("target", "_blank");
  const popup = page.waitForEvent("popup");
  await signIn.press("Enter");
  const login = await popup;
  await login.getByLabel("Email address").fill("buyer@example.test");
  await login.getByLabel("Password", { exact: true }).fill("a secure test password");
  await login.getByRole("button", { name: "Sign in", exact: true }).press("Enter");
  await expect(login).toHaveURL(/\/account$/);
  await login.close();
  await page.bringToFront();
  // Headless Chromium can leave both tabs visible and omit window focus on close.
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(confirm).toBeVisible();
  expect(attempts).toBe(0);
  await confirm.press("Enter");
  await expect(signIn).toBeVisible();
  await expect(confirm).toHaveCount(0);
  await expect(page).toHaveURL(/\/account\/claim$/);
  signedIn = true;
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(confirm).toBeVisible();
  expect(attempts).toBe(1);
  await confirm.press("Enter");
  await expect(page).toHaveURL(new RegExp(`/orders/${order}$`));
  expect(attempts).toBe(2);
});

test("claim keeps the same confirmation after network and server failures", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  await page.route("**/api/me", (route) => route.fulfill({ json: { role: "customer" } }));
  await page.route(`**/api/orders/${order}`, (route) => route.fulfill({ status: 404 }));
  let attempts = 0;
  await page.route("**/api/order-claims", (route) => {
    expect(route.request().postDataJSON()).toEqual({ token });
    attempts += 1;
    if (attempts === 1) return route.abort();
    if (attempts === 2) return route.fulfill({ status: 500 });
    return route.fulfill({ json: { order_id: order } });
  });
  await page.goto(`/account/claim#token=${token}`);
  const main = page.getByRole("main");
  const confirm = main.getByRole("button", { name: "Link order", exact: true });
  for (let attempt = 0; attempt < 2; attempt += 1) {
    await confirm.click();
    await expect(main.getByRole("alert")).toHaveText("Could not link the order. Try again.");
    await expect(confirm).toBeEnabled();
  }
  await confirm.click();
  await expect(page).toHaveURL(`/orders/${order}`);
  expect(attempts).toBe(3);
});

for (const locale of ["vi", "en"] as const) test(`claim keeps the failed request fields and gives refused proof its own recovery (${locale})`, async ({ page }) => {
  const vi = locale === "vi";
  await page.addInitScript((lang) => localStorage.setItem("tori-locale", lang), locale);
  await page.route("**/api/me", (route) => route.fulfill({ json: { role: "customer" } }));
  let requests = 0;
  await page.route("**/api/order-claims/request", (route) => route.fulfill({ status: ++requests === 1 ? 422 : 202 }));
  let proofs = 0;
  await page.route("**/api/order-claims", (route) => {
    expect(route.request().postDataJSON()).toEqual({ token });
    return route.fulfill({ status: ++proofs === 1 ? 429 : 400, json: { detail: "Private order details" } });
  });
  await page.goto("/account/claim");
  const main = page.locator("main");
  const email = main.getByLabel(vi ? "Địa chỉ email" : "Email address", { exact: true });
  const fullId = main.getByLabel(vi ? "Mã đơn hàng đầy đủ" : "Full order ID", { exact: true });
  const send = main.getByRole("button", { name: vi ? "Gửi liên kết xác nhận" : "Send confirmation link" });
  await email.fill("buyer@example.test");
  await send.press("Enter");
  await expect(fullId).toBeFocused();
  expect(requests).toBe(0);
  await fullId.fill(order);
  await send.press("Enter");
  const alert = main.getByRole("alert");
  await expect(alert).toHaveText(vi ? "Chưa gửi được yêu cầu thêm đơn. Kiểm tra email và mã đơn đầy đủ." : "Could not request a link. Check your purchase email and full order ID.");
  await expect(email).toHaveValue("buyer@example.test");
  await expect(fullId).toHaveValue(order);
  await expect(main.locator(".order-access-readback")).toHaveText(order);
  await send.press("Enter");
  await expect(main.getByRole("status").filter({ hasText: vi ? "Nếu thông tin khớp" : "If these details match" })).toBeFocused();
  await page.goto(`/account/claim#token=${token}`);
  const confirm = main.getByRole("button", { name: vi ? "Thêm đơn vào tài khoản" : "Link order", exact: true });
  await confirm.press("Enter");
  await expect(alert).toHaveText(vi ? "Chưa thực hiện được yêu cầu. Hãy thử lại sau ít phút." : "Could not complete this request. Try again in a few minutes.");
  await confirm.press("Enter");
  await expect(alert).toHaveText(vi ? "Không thêm được đơn hàng." : "Could not link order.");
  await expect(alert).toBeFocused();
  await expect(main.getByText("Private order details")).toHaveCount(0);
  await expect(confirm).toHaveCount(0);
  const recover = main.getByRole("link", { name: vi ? "Yêu cầu liên kết mới" : "Request a new link" });
  await page.keyboard.press("Tab");
  await expect(recover).toBeFocused();
  await recover.press("Enter");
  await expect(email).toBeVisible();
  await expect(email).toBeEmpty();
  expect(proofs).toBe(2);
});


for (const locale of ["vi", "en"] as const) test(`account puts independently loaded orders before settings and keeps guarded actions in place (${locale})`, async ({ page }) => {
  const vi = locale === "vi";
  await page.addInitScript((lang) => localStorage.setItem("tori-locale", lang), locale);
  await page.emulateMedia({ colorScheme: vi ? "dark" : "light", reducedMotion: "reduce" });
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "member@example.test", role: "customer" } }));
  let denied = true;
  await page.route("**/api/me/orders", (route) => denied ? route.fulfill({ status: 403 }) : route.fulfill({ json: [
    { order_id: order, state: "kept", has_bike: false, name_vi: "Đèn xe", name_en: "Bike light", payment_status: "paid", currency: "VND", total_minor: 295000 },
  ] }));
  await page.route("**/api/logout", (route) => route.fulfill({ status: 503 }));
  await page.goto("/account");
  const main = page.locator("main");
  const purchases = main.getByRole("region", { name: vi ? "Đơn hàng" : "Orders", exact: true });
  const view = purchases.getByRole("link", { name: vi ? "Xem đơn hàng" : "View order" });
  await expect(purchases.getByRole("alert")).toHaveText(vi ? "Không tải được đơn hàng." : "Could not load orders.");
  await expect(view).toHaveCount(0);
  const addresses = main.getByRole("link", { name: vi ? "Sổ địa chỉ" : "Address book" });
  await expect(addresses).toBeVisible();
  await expect(addresses).toHaveCSS("text-decoration-line", "none");
  await expect(addresses.locator('svg[aria-hidden="true"]')).toBeVisible();
  await addresses.focus();
  await expect(addresses).toHaveCSS("outline-style", "solid");
  await expect(main.getByRole("link", { name: vi ? "Thu cũ đổi mới" : "Trade in your bike" })).toHaveAttribute("href", "/account/trade-in");
  await expect(main.locator('input[name="bike"]')).toHaveCount(0);
  denied = false;
  await purchases.getByRole("button", { name: vi ? "Thử lại" : "Try again" }).press("Enter");
  await expect(view).toHaveAttribute("href", `/orders/${order}`);
  await expect(purchases).toContainText(vi ? "Đã trả" : "Paid");
  await expect(purchases.getByRole("link", { name: vi ? "Phiếu bàn giao" : "Handover Card" })).toHaveCount(0);
  const settings = main.getByText(vi ? "Thông tin tài khoản" : "Account details", { exact: true });
  expect((await purchases.boundingBox())!.y).toBeLessThan((await settings.boundingBox())!.y);
  await expect(main.getByLabel(vi ? "Họ và tên" : "Full name", { exact: true })).toBeHidden();
  await main.getByRole("button", { name: vi ? "Đăng xuất" : "Sign out" }).press("Enter");
  await expect(main.locator(".account-identity").getByRole("alert")).toHaveText(vi ? "Chưa đăng xuất được. Hãy thử lại." : "Could not sign out. Try again.");
  await expect(view).toBeVisible();
  await expect(page).toHaveURL(/\/account$/);
});

for (const [mode, heading, field, action, refusal, target] of [
  ["signup", "Create an account", "Email address", "Send verification link", "Could not request verification. Try again.", null],
  ["forgot", "Forgot your password?", "Email address", "Send reset link", "Could not request a password reset.", null],
  ["verify", "Verify email", "New password", "Verify and set password", "Could not verify your email with this link.", "/account/signup"],
  ["reset", "Set a new password", "New password", "Save new password", "Could not reset your password with this link.", "/account/forgot"],
] as const) test(`${mode} gives a specific next step after refusal`, async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  let writes = 0;
  await page.route(`**/api/auth/email/${mode}`, (route) => {
    writes++;
    return route.fulfill({ status: target ? 400 : 500, json: {} });
  });
  const main = page.locator("main");
  await page.goto(`/account/${mode}`);
  await expect(main.getByRole("heading", { name: heading })).toBeVisible();
  if (target) {
    await expect(main.getByRole("link", { name: "Request a new link" })).toHaveAttribute("href", target);
    await page.goto(`/account/${mode}#token=${token}`);
  }
  expect(writes).toBe(0);
  const value = target ? "a secure test password" : "test@example.test";
  await main.getByLabel(field, { exact: true }).fill(value);
  await main.getByRole("button", { name: action }).press("Enter");
  await expect(main.getByRole("alert")).toHaveText(refusal);
  if (target) {
    await expect(main.getByLabel(field, { exact: true })).toHaveCount(0);
    await expect(main.getByRole("link", { name: "Request a new link" })).toHaveAttribute("href", target);
  } else await expect(main.getByLabel(field)).toHaveValue(value);
  expect(writes).toBe(1);
});

test("the staff gate retries identity and gives a customer an exit without mounting staff pages", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  let ready = false;
  const staffRequests: string[] = [];
  await page.route("**/api/admin/**", (route) => {
    staffRequests.push(route.request().url());
    return route.fulfill({ status: 403 });
  });
  await page.route("**/api/me", (route) => route.fulfill(ready
    ? { json: { email: "customer@example.test", role: "customer" } }
    : { status: 500 }));
  await page.goto("/admin/orders");
  const main = page.locator("main");
  await expect(main.getByRole("alert")).toContainText("Could not check the account.");
  await expect(main.getByRole("heading", { name: "Staff sign-in" })).toHaveCount(0);
  ready = true;
  await main.getByRole("button", { name: "Try again" }).press("Enter");
  await expect(main.getByRole("heading", { name: "Staff only" })).toBeVisible();
  await expect(main.getByText("customer@example.test")).toBeVisible();
  await expect(main.getByRole("link", { name: "Back to account" })).toHaveAttribute("href", "/account");
  expect(staffRequests).toEqual([]);
});

test("an unknown account route shows an exit without loading private orders", async ({ page }) => {
  let reads = 0;
  await page.route("**/api/me/orders", (route) => { reads++; return route.fulfill({ json: [] }); });
  await page.goto("/account/old-link");
  const main = page.locator("main");
  await expect(main.getByRole("heading", { name: "Không tìm thấy trang tài khoản" })).toBeVisible();
  await expect(main.getByRole("link", { name: "Về tài khoản" })).toHaveAttribute("href", "/account");
  expect(reads).toBe(0);
});

test("trade-in sign-in keeps its intent across a refused password", async ({ page, baseURL }) => {
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  let signedIn = false;
  let attempts = 0;
  await page.route("**/*", (route) => new URL(route.request().url()).origin === baseURL ? route.fallback() : route.abort());
  await page.route("**/api/**", (route) => {
    switch (new URL(route.request().url()).pathname) {
      case "/api/me": return signedIn ? route.fulfill({ json: { role: "customer", email: "rider@example.test" } }) : route.fulfill({ status: 401 });
      case "/api/auth/login":
        if (++attempts === 1) return route.fulfill({ status: 401 });
        signedIn = true;
        return route.fulfill({ json: { role: "customer", email: "rider@example.test" } });
      case "/api/me/orders": case "/api/me/trade-ins": case "/api/auth/providers": return route.fulfill({ json: [] });
      default: return route.fulfill({ status: 404 });
    }
  });
  await page.goto("/account/trade-in");
  const signIn = page.getByRole("heading", { name: "Sign in to trade in your bike" });
  await expect(signIn).toBeVisible();
  await expect(page.locator('a[href="/account/order-access"]')).toHaveCount(0);
  await page.locator('input[name="email"]').fill("rider@example.test");
  await page.locator('input[name="password"]').fill("incorrect");
  const submit = page.getByRole("button", { name: "Sign in and continue" });
  await submit.click();
  await expect(page.getByRole("alert")).toBeVisible();
  await expect(signIn).toBeVisible();
  await expect(page).toHaveURL(/\/account\/login$/);
  await page.locator('input[name="password"]').fill("correct");
  await submit.click();
  await expect(page).toHaveURL(/\/account\/trade-in$/);
  await expect(page.getByRole("heading", { name: "Trade in your bike" })).toBeVisible();
});
