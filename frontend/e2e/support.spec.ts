import { expect, test } from "@playwright/test";

for (const locale of ["vi", "en"] as const) {
  test(`staff inbox opens a chat before claiming and keeps a refused reply (${locale})`, async ({ page, baseURL }, info) => {
    const vi = locale === "vi";
    const phone = info.project.name === "phone";
    await page.addInitScript(value => localStorage.setItem("tori-locale", value), locale);
    await page.emulateMedia({ colorScheme: vi ? "light" : "dark", reducedMotion: "reduce" });
    await page.route("**/*", route => new URL(route.request().url()).origin === baseURL ? route.fallback() : route.abort());
    await page.route("**/api/**", route => route.fulfill({ status: 404 }));
    await page.route("**/api/me", route => route.fulfill({ json: { role: "staff", email: "staff@example.test" } }));
    const first = {
      id: "abc123000", created_at: "2026-12-17T03:12:00Z", customer_name: "Nguyễn An", position: 1,
      assigned: false, closed: false, preview: "Kiểm tra xe đạp", order_id: "2bc012342", newest_order: true,
    };
    const second = { id: "def987000", created_at: "2026-12-17T03:18:00Z", position: 2, assigned: false, closed: false };
    let claimRefused = true;
    let sendRefused = true;
    let reads = 0;
    let claims = 0;
    const attempts: { body: string; client_id: string }[] = [];
    await page.route("**/api/support/**", route => {
      const request = route.request();
      const path = new URL(request.url()).pathname;
      if (path.endsWith("/threads")) return route.fulfill({ json: { role: "staff", threads: [first, second], open: false, next_open: null } });
      if (path.endsWith("/claim")) {
        claims++;
        if (claimRefused) return route.fulfill({ status: 409, json: {} });
        first.assigned = true;
        return route.fulfill({ json: first });
      }
      if (path.endsWith("/messages") && request.method() === "GET") {
        reads++;
        return route.fulfill({ json: { messages: [{ seq: 1, staff: false, body: "Nội dung đầy đủ", sent_at: first.created_at }] } });
      }
      if (path.endsWith("/messages")) {
        attempts.push(request.postDataJSON());
        return route.fulfill({ status: sendRefused ? 503 : 200, json: first });
      }
      return route.fulfill({ status: 404 });
    });
    await page.goto("/admin/support");
    const queue = page.getByRole("heading", { name: vi ? "Hàng chờ" : "Queue", exact: true });
    const rows = page.getByRole("button", { name: vi ? /^Mở trò chuyện/ : /^Open chat/ });
    const open = rows.first();
    await expect(queue).toBeVisible();
    await expect(rows).toHaveCount(2);
    await expect(open).toContainText(first.customer_name);
    await expect(rows.last()).toContainText("def987");
    const idle = page.getByText(vi ? "Chọn một cuộc trò chuyện" : "Select a conversation");
    if (phone) await expect(idle).toBeHidden();
    else await expect(idle).toBeVisible();
    await open.press("Enter");
    const title = page.getByRole("heading", { name: first.customer_name });
    await expect(title).toBeFocused();
    if (phone) await expect(queue).toBeHidden();
    else await expect(queue).toBeVisible();
    expect(claims).toBe(0);
    expect(reads).toBe(0);
    await expect(page.getByText(first.preview)).toBeVisible();
    await expect(page.getByRole("link", { name: vi ? /Đơn mới nhất tại cửa hàng của bạn/ : /Latest order at your store/ })).toHaveAttribute("href", "/admin/orders/" + first.order_id);
    const claim = page.getByRole("button", { name: vi ? "Tiếp nhận" : "Claim chat" });
    const message = page.getByRole("textbox", { name: vi ? "Tin nhắn" : "Message" });
    await page.getByRole("button", { name: vi ? "Về hàng chờ" : "Back to queue" }).press("Enter");
    await expect(open).toBeFocused();
    await open.press("Enter");
    await claim.press("Enter");
    await expect(page.getByText(vi ? /Không thể hoàn tất/ : /Could not complete the request/)).toBeVisible();
    await expect(message).toHaveCount(0);
    expect(reads).toBe(0);
    claimRefused = false;
    await claim.press("Enter");
    await expect(message).toBeFocused();
    await expect(page.getByRole("log")).toContainText("Nội dung đầy đủ");
    await message.fill("Mai ghé cửa hàng nhé.");
    const send = page.getByRole("button", { name: vi ? "Gửi" : "Send", exact: true });
    await send.press("Enter");
    await expect(page.getByText(vi ? "Chưa gửi được tin nhắn" : "Message not sent")).toBeVisible();
    await expect(message).toHaveValue("Mai ghé cửa hàng nhé.");
    sendRefused = false;
    await send.press("Enter");
    await expect(message).toHaveValue("");
    expect(attempts).toHaveLength(2);
    expect(attempts[1]).toEqual(attempts[0]);
  });

  test(`staff inbox retries a failed read and clears refused content (${locale})`, async ({ page, baseURL }) => {
    const vi = locale === "vi";
    await page.addInitScript(value => localStorage.setItem("tori-locale", value), locale);
    await page.route("**/*", route => new URL(route.request().url()).origin === baseURL ? route.fallback() : route.abort());
    await page.route("**/api/**", route => route.fulfill({ status: 404 }));
    await page.route("**/api/me", route => route.fulfill({ json: { role: "staff", email: "staff@example.test" } }));
    let status = 503;
    const inbox = { role: "staff", open: true, next_open: null, threads: [] as object[] };
    await page.route("**/api/support/threads", route => route.fulfill({ status, json: inbox }));
    await page.goto("/admin/support");
    const offline = page.getByText(vi ? "Mất kết nối. Đang kết nối lại…" : "Connection lost. Reconnecting…");
    const empty = page.getByText(vi ? "Không có yêu cầu đang chờ" : "No requests waiting", { exact: true });
    await expect(offline).toBeVisible();
    await expect(empty).toHaveCount(0);
    status = 200;
    await page.getByRole("button", { name: vi ? "Thử lại" : "Retry" }).press("Enter");
    await expect(empty).toBeVisible();
    await expect(offline).toHaveCount(0);
    inbox.threads = [{ id: "cec123", assigned: false, closed: false, position: 1, created_at: "2026-12-17T03:12:00Z", customer_name: "Scoped customer" }];
    const row = page.getByRole("button", { name: /Scoped customer/ });
    await expect(row).toBeVisible();
    status = 403;
    await expect(row).toHaveCount(0);
    await expect(page.getByRole("textbox", { name: vi ? "Tin nhắn" : "Message" })).toHaveCount(0);
    await expect(page.getByText("Scoped customer")).toHaveCount(0);
  });
}

test("Android WebView support omits shop chrome and still requires sign-in", async ({ browser, page }) => {
  const android = "Mozilla/5.0 (Linux; Android 10; K; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/133.0.0.0 Mobile Safari/537.36";
  const embedded = await browser.newContext({ userAgent: android, viewport: { width: 390, height: 844 }, colorScheme: "dark", reducedMotion: "reduce" });
  try {
    const webview = await embedded.newPage();
    await webview.addInitScript(() => {
      localStorage.setItem("tori-locale", "vi");
      sessionStorage.setItem("tori-embedded", "android");
    });
    await webview.route("**/api/**", (route) => route.fulfill({ status: 401, json: {} }));
    await webview.goto(new URL("/support", test.info().project.use.baseURL).href);
    await expect(webview.getByRole("heading", { name: "Trò chuyện với nhân viên" })).toBeVisible();
    await expect(webview.getByRole("banner")).toHaveCount(0);
    await expect(webview.getByRole("contentinfo")).toHaveCount(0);
    await expect(webview.getByRole("textbox", { name: "Tin nhắn" })).toHaveCount(0);
    await webview.getByRole("link", { name: "Đăng nhập để trò chuyện" }).press("Enter");
    await expect(webview).toHaveURL(/\/account\/login$/);
    await expect(webview.getByRole("banner")).toBeVisible();
    await expect(webview.getByRole("contentinfo")).toBeVisible();
  } finally {
    await embedded.close();
  }
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  await page.route("**/api/**", (route) => route.fulfill({ status: 401, json: {} }));
  await page.goto("/support");
  await expect(page.getByRole("heading", { name: "Chat with staff" })).toBeVisible();
  await expect(page.getByRole("banner")).toBeVisible();
  await expect(page.getByRole("contentinfo")).toBeVisible();
});

for (const colorScheme of ["light", "dark"] as const) {
  test("Support queue, reconnect, claim and hours in " + colorScheme, async ({ page }, info) => {
    const vi = colorScheme === "light";
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    await page.addInitScript(locale => localStorage.setItem("tori-locale", locale), vi ? "vi" : "en");
    const thread = { id: "a12345", assigned: false, closed: false, position: 2, created_at: "2026-12-17T00:00:00Z" };
    let role = "customer";
    let hours = { revision: 0, week: Array(7).fill(null), holidays: {} };
    const messages: { body: string; staff: boolean; seq: number; sent_at: string }[] = [];
    const cursors: number[] = [];
    await page.route("**/api/me", route => route.fulfill({ json: { role, email: "admin@example.test" } }));
    await page.route("**/api/support/**", route => {
      const req = route.request();
      const url = new URL(req.url());
      if (url.pathname.endsWith("/hours")) {
        if (req.method() === "PUT") hours = req.postDataJSON();
        return route.fulfill({ json: hours });
      }
      if (req.method() === "POST") {
        if (url.pathname.endsWith("/claim")) thread.assigned = true;
        else if (url.pathname.endsWith("/close")) thread.closed = true;
        else messages.push({ body: req.postDataJSON().body, staff: role === "admin", seq: messages.length + 1, sent_at: thread.created_at });
        return route.fulfill({ json: thread });
      }
      if (url.pathname.endsWith("/messages")) {
        const after = Number(url.searchParams.get("after"));
        cursors.push(after);
        return route.fulfill({ json: { thread, messages: messages.slice(after) } });
      }
      return route.fulfill({ json: { role, order_id: null, threads: messages.length ? [thread] : [], open: false, next_open: "2026-12-18T02:00:00Z" } });
    });
    async function capture(name: string) {
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
      await expect(page.locator("html")).toHaveAttribute("data-theme", colorScheme);
      await page.screenshot({ path: info.outputPath(name + ".png"), fullPage: true });
    }
    await page.goto("/account/login");
    await page.getByRole("button", { name: vi ? "Trò chuyện với Tori" : "Chat with Tori" }).press("Enter");
    await page.getByRole("link", { name: vi ? "Trò chuyện với nhân viên" : "Talk to staff" }).click();
    await expect(page).toHaveURL(/\/support$/);
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await expect(page.getByText(/Mở lại|Next opening/)).toBeVisible();
    const message = page.getByRole("textbox", { name: vi ? "Tin nhắn" : "Message" });
    await message.fill("City bike");
    await page.getByRole("button", { name: vi ? "Gửi" : "Send", exact: true }).press("Enter");
    await expect(page.getByRole("log")).toContainText("City bike");
    await expect.poll(() => cursors.includes(1), { timeout: 8000 }).toBeTruthy();
    await capture("queue");
    role = "admin";
    await page.goto("/admin/support");
    await page.getByRole("button", { name: /Vị trí chờ|Queue position/ }).click();
    await expect(message).toHaveCount(0);
    await page.getByRole("button", { name: vi ? "Tiếp nhận" : "Claim chat" }).press("Enter");
    await expect(page.getByRole("log")).toContainText("City bike");
    await message.fill("Hello");
    await page.getByRole("button", { name: vi ? "Gửi" : "Send", exact: true }).click();
    await expect(page.getByRole("log")).toContainText("Hello");
    await page.locator(".support-editor summary").press("Enter");
    await page.getByRole("switch", { name: vi ? "Thứ Hai" : "Monday" }).click();
    const times = page.locator("input[type=time]");
    await times.first().fill("09:00");
    await times.last().fill("17:00");
    await page.locator("input[type=date]").fill("2026-12-25");
    await page.getByRole("button", { name: vi ? "Thêm ngày" : "Add date" }).click();
    await page.getByRole("button", { name: vi ? "Lưu lịch" : "Save hours" }).click();
    await expect(page.getByText(/Đã lưu lịch|Hours saved/)).toBeVisible();
    expect(hours.holidays).toEqual({ "2026-12-25": null });
    expect(hours.week[0]).toEqual({ start: "09:00", end: "17:00" });
    await capture("admin");
    role = "customer";
    await page.goto("/support");
    await page.getByRole("button", { name: /nhân viên|team member/ }).click();
    await expect(page.getByRole("log").getByText("Hello")).toHaveCount(1);
    await capture("assigned");
    await page.getByRole("button", { name: vi ? "Kết thúc" : "End chat" }).click();
    await expect(message).toHaveCount(0);
  });
}

for (const locale of ["vi", "en"] as const) test(`a visitor comes back to the open chat, not to an empty question (${locale})`, async ({ page }) => {
  const vi = locale === "vi";
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  const chat = { id: "ceff2e", assigned: false, closed: false, position: 3, created_at: "2026-12-17T00:00:00Z" };
  let threads = [{ ...chat, id: "old111", closed: true }, chat];
  await page.route("**/api/support/threads", (route) => route.fulfill({ json: { role: "customer", order_id: null, threads, open: true, next_open: null } }));
  await page.route("**/api/support/threads/*/messages?*", (route) => route.fulfill({ json: { messages: [{ seq: 1, staff: false, body: "City bike", sent_at: chat.created_at }] } }));
  const question = page.getByRole("heading", { name: vi ? "Bạn cần giúp gì?" : "How can we help?" });
  await page.goto("/support");
  await expect(page.getByRole("log")).toContainText("City bike");
  await expect(question).toHaveCount(0);
  await page.getByRole("button", { name: vi ? "Cuộc trò chuyện mới" : "New conversation" }).click();
  await expect(question).toBeVisible();
  // The next look at the queue leaves the new question on the page.
  await page.waitForResponse("**/api/support/threads");
  await page.waitForResponse("**/api/support/threads");
  await expect(question).toBeVisible();
  threads = threads.slice(0, 1);
  await page.reload();
  await expect(question).toBeVisible();
  // Of several open chats the newest one goes on; the server lists the oldest first.
  threads = [chat, { ...chat, id: "new222", position: 4, created_at: "2026-12-18T00:00:00Z" }];
  await page.reload();
  await expect(page.getByRole("button", { name: /new222/ })).toHaveAttribute("aria-pressed", "true");
});

for (const locale of ["vi", "en"] as const) test(`a guest reads what works without an account and keeps the summary through the sign-in (${locale})`, async ({ page }) => {
  const vi = locale === "vi";
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  let signedIn = false;
  await page.route("**/api/support/threads", (route) => signedIn ? route.fulfill({ json: { role: "customer", order_id: null, threads: [], open: true, next_open: null } }) : route.fulfill({ status: 401, json: {} }));
  let refuse = true;
  await page.route("**/api/auth/login", (route) => {
    if (refuse) return route.fulfill({ status: 401, json: {} });
    signedIn = true;
    return route.fulfill({ json: { email: "test@example.test", role: "customer" } });
  });
  await page.goto("/support");
  // The chat hands its summary over in the state of the history, as React Router keeps it.
  await page.evaluate(() => history.replaceState({ ...history.state, usr: { shoppingChat: ["Summary line"] } }, ""));
  await page.reload();
  const main = page.getByRole("main");
  const guest = main.getByRole("region", { name: vi ? "Mua không cần tài khoản?" : "Checked out as a guest?" });
  await expect(guest.getByRole("link", { name: vi ? "Mở đơn hàng" : "Open guest order" })).toHaveAttribute("href", "/account/order-access");
  await expect(guest).toContainText(vi ? "quay lại trang này" : "come back to this page");
  await expect(main.getByRole("textbox", { name: vi ? "Tin nhắn" : "Message" })).toHaveCount(0);
  await expect(main.getByRole("link", { name: vi ? "Đặt lịch thử xe" : "Book a test ride" })).toHaveAttribute("href", "/test-ride");
  await expect(main.getByRole("link", { name: vi ? "Đánh giá sửa chữa miễn phí" : "Free repair assessment" })).toHaveAttribute("href", "/workshop");
  await main.getByRole("link", { name: vi ? "Đăng nhập để trò chuyện" : "Sign in to chat" }).click();
  await page.getByLabel("Email").first().fill("test@example.test");
  await page.getByLabel(vi ? "Mật khẩu" : "Password", { exact: true }).fill("a secure test password");
  const submit = page.getByRole("button", { name: vi ? "Đăng nhập" : "Sign in" });
  const rejected = page.waitForResponse((response) => response.url().endsWith("/api/auth/login") && response.status() === 401);
  await submit.click();
  await rejected;
  await expect(submit).toBeEnabled();
  await expect(page).toHaveURL(/\/account\/login$/);
  await expect(main.getByRole("textbox", { name: vi ? "Tin nhắn" : "Message" })).toHaveCount(0);
  refuse = false;
  await page.getByLabel(vi ? "Mật khẩu" : "Password", { exact: true }).fill("a secure test password");
  await submit.click();
  await expect(page).toHaveURL(/\/support$/);
  await expect(main.getByRole("textbox", { name: vi ? "Tin nhắn" : "Message" })).toHaveValue("Summary line");
});

test("a temporary message failure offers retry and keeps the draft", async ({ page }) => {
  const thread = { id: "current", created_at: "2026-12-17T00:00:00Z", assigned: true, closed: false, position: null };
  await page.route("**/api/support/threads", (route) => route.fulfill({ json: { role: "customer", threads: [thread], open: true } }));
  let offline = false;
  await page.route("**/api/support/threads/current/messages?*", (route) => route.fulfill(offline ? { status: 503 } : { json: { messages: [] } }));
  await page.goto("/support");
  const draft = page.getByRole("textbox", { name: "Tin nhắn" });
  await expect(page.getByRole("log")).toBeVisible();
  await draft.fill("Xe bị xẹp lốp.");
  offline = true;
  await expect(page.getByRole("alert").filter({ hasText: "Không tải được tin nhắn" })).toBeVisible();
  offline = false;
  await page.getByRole("button", { name: "Thử lại", exact: true }).click();
  await expect(page.getByText("Không tải được tin nhắn")).toHaveCount(0);
  await expect(draft).toHaveValue("Xe bị xẹp lốp.");
});
