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
  ["vi", "Địa chỉ email", "Gửi email", "Nếu địa chỉ này chưa có tài khoản, chúng tôi sẽ cố gắng gửi liên kết đến lan@exmaple.test.", "Gửi lại được sau 30 giây", "Gửi lại email", "Đã yêu cầu gửi lại.", "hãy thử lại sau 30 phút", "Dùng địa chỉ khác", "Mật khẩu cần ít nhất 12 ký tự."],
  ["en", "Email address", "Send email", "If this address has no account yet, we’ll try to send a link to lan@exmaple.test.", "Send again in 30 seconds", "Send the email again", "Requested again.", "try again in 30 minutes", "Use another address", "The password needs at least 12 characters."],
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
  await page.getByRole("button", { name: "Gửi email" }).click();
  await expect(page.getByRole("status")).toContainText("Hãy kiểm tra thư rác");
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

for (const [locale, ends, again] of [
  ["vi", "Khi bạn đăng xuất hoặc khi phiên đăng nhập hết hạn sau 7 ngày", "Đơn hàng mở lại được bằng mã đơn hàng đầy đủ và email đã đặt. Về lịch hẹn, bạn hãy liên hệ cửa hàng."],
  ["en", "When you sign out, or when your sign-in ends after 7 days", "You can reopen an order with its full order ID and your email. For a visit, ask the store."],
] as const) {
  test(`account says when guest visits close and how to reach them again (${locale})`, async ({ page }) => {
    await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
    await page.route("**/api/me", (route) => route.fulfill({ json: { email: "test@example.test", role: "customer" } }));
    await page.route("**/api/me/orders", (route) => route.fulfill({ json: [] }));
    await page.goto("/account");
    const help = page.locator("p", { hasText: ends });
    await expect(help).toBeVisible();
    await expect(help).toContainText(again);
  });
}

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
  await expect(page.getByRole("link", { name: order.slice(0, 8).toUpperCase() })).toHaveAttribute("href", `/orders/${order}`);
  await expect(page.getByText("a visit booked without an account cannot be opened online again")).toBeVisible();
  await page.getByRole("link", { name: "Claim a guest order" }).click();
  await expect(page.getByText("Enter the email used to order", { exact: false })).toBeVisible();
  await expect(page.getByRole("link", { name: "Sign in", exact: true })).toHaveCount(0);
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
    ["vi", "Kiểm tra email để tiếp tục", "Xác nhận email của bạn", "Hãy mở liên kết trong email để tiếp tục.", "Quay lại đăng nhập"],
    ["en", "Check your email to continue", "Confirm your email", "Open the link from your email to continue.", "Go to sign-in"],
  ] as const) {
    await page.evaluate((value) => localStorage.setItem("tori-locale", value), locale);
    await page.goto("/account/social-check");
    await expect(page.getByRole("heading", { name: checkHeading })).toBeVisible();
    await expect(page.getByRole("link", { name: backText })).toHaveAttribute("href", "/account/login");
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

  const submitButton = page.getByRole("button", { name: "Xác nhận" });
  await submitButton.press("Enter");
  await expect(page.getByRole("alert")).toContainText("trình duyệt bạn đã dùng");
  await expect(page).toHaveURL(/\/account\/social-confirm$/);
  await submitButton.press("Enter");
  await expect(page.getByRole("alert")).toContainText("Không thể xác nhận liên kết này");
  await expect(page.getByRole("alert").getByRole("link", { name: "Quay lại đăng nhập" })).toHaveAttribute("href", "/account/login");
  await submitButton.press("Enter");
  await expect(page).toHaveURL(/\/checkout$/);
  expect(submitted).toBe(3);

  await page.evaluate(() => localStorage.setItem("tori-locale", "en"));
  await page.goto(`/account/social-confirm?next=${encodeURIComponent("https://example.test/checkout")}#token=${token}`);
  await page.getByRole("button", { name: "Confirm", exact: true }).press("Enter");
  await expect(page).toHaveURL(/\/account$/);
});


test("a signed-out claim request still requires sign-in", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  await page.goto("/account/claim");
  await expect(page.getByRole("link", { name: "Sign in", exact: true })).toBeVisible();
  await page.getByLabel("Email address").fill("test@example.test");
  await page.getByLabel("Order ID").fill(order);
  const refused = page.waitForResponse("**/api/order-claims/request");
  await page.getByRole("button", { name: "Send email" }).click();
  expect((await refused).status()).toBe(401);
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
  await expect(page.getByRole("heading", { name: "Trade in your bike" })).toBeFocused();
});
