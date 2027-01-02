import { expect, test, type Page } from "@playwright/test";

const staff = { email: "admin@example.test", role: "admin" };
const stores = [{ id: 1, name_vi: "Hà Nội", name_en: "Hanoi" }];

/** Answers the named API paths: a value, a status code, or a function that decides when to answer. */
async function answer(page: Page, answers: Record<string, unknown>) {
  await page.route((url) => url.pathname in answers, async (route) => {
    const reply = answers[new URL(route.request().url()).pathname];
    const value = typeof reply === "function" ? await reply(route.request()) : reply;
    await route.fulfill(typeof value === "number" ? { status: value, json: {} } : { json: value });
  });
}

/** An answer that waits until the test lets it go. */
function held(value: unknown) {
  let release = () => {};
  const gate = new Promise<void>((resolve) => { release = resolve; });
  return { reply: () => gate.then(() => value), release: () => release() };
}

test.use({ reducedMotion: "reduce" });

for (const [path, api, value, wrong] of [
  ["/stores", "/api/stock/stores", [], "Thử lại"],
  ["/workshop", "/api/services", { services: [], stores: [] }, null],
  ["/admin/workshop/assessments", "/api/admin/workshop/assessments", [], "Không có lịch nào."],
  ["/bikes/giant-defy-advanced-2", "/api/bikes/giant-defy-advanced-2", 500, "Không tải được thông tin xe."],
  ["/journal", "/api/journal", [], "Chưa có bài viết."],
] as const) {
  test(`${path} shows shapes and one status while it loads`, async ({ page }) => {
    const wait = held(value);
    await answer(page, { "/api/me": staff, [api]: wait.reply });
    await page.goto(path);
    const shapes = page.locator("main [data-slot=skeleton]");
    await expect(shapes.first()).toBeVisible();
    await expect(page.getByRole("status").filter({ hasText: /^Đang tải…$/ })).toHaveCount(1);
    if (wrong) await expect(page.getByText(wrong)).toHaveCount(0);
    wait.release();
    if (wrong) await expect(page.getByText(wrong)).toBeVisible();
    await expect(shapes).toHaveCount(0);
  });
}

for (const [language, reload, home] of [["vi", "Tải lại trang", "Về trang chủ"], ["en", "Reload the page", "Go to the home page"]]) {
  test(`product and list pages keep a title and a way on while the server is away, ${language}`, async ({ page }) => {
    await page.addInitScript((value) => localStorage.setItem("tori-locale", value), language);
    let away = true;
    await page.route("**/api/**", (route) => away ? route.fulfill({ status: 502 }) : route.fallback());
    for (const path of ["/bikes/giant-defy-advanced-2", "/gear/abus-bordo-6000k", "/bikes", "/compare"]) {
      await page.goto(path);
      const main = page.getByRole("main");
      await expect(main.getByRole("button", { name: reload }), path).toBeVisible();
      await expect(main.getByRole("heading", { level: 1 }), path).toHaveCount(1);
      // A bike that did not load leads on to the other bikes.
      const [exit, href] = path === "/bikes/giant-defy-advanced-2" ? [language === "vi" ? "Xem tất cả xe" : "See all bikes", "/bikes"] : [home, "/"];
      await expect(main.getByRole("link", { name: exit }), path).toHaveAttribute("href", href);
    }
    await page.goto("/riding-gear");
    await expect(page.getByRole("main").getByRole("button", { name: language === "vi" ? "Thử lại" : "Retry" })).toBeVisible();
    await expect(page.getByRole("main").getByRole("heading", { level: 1 })).toHaveCount(1);
    await page.goto("/bikes/giant-defy-advanced-2");
    // The page can still wait for its answer after it has loaded.
    await expect(page.getByRole("button", { name: reload })).toBeVisible();
    away = false;
    await page.getByRole("button", { name: reload }).click();
    await expect(page.getByRole("heading", { name: "Defy Advanced 2", level: 1 })).toBeVisible();
  });
}

test("only the pressed button shows that it waits, and keeps its width", async ({ page }) => {
  const wait = held({ code: "xe-1", name_vi: "Một", name_en: "One", retired: false });
  await answer(page, {
    "/api/me": staff, "/api/admin/categories": ["xe-1", "xe-2"].map((code) => ({ code, name_vi: code, name_en: code, retired: false })),
    "/api/admin/categories/xe-1": wait.reply,
  });
  await page.goto("/admin/categories");
  await page.getByRole("button", { name: /xe-1/ }).click();
  const save = page.getByRole("form", { name: "xe-1" }).getByRole("button", { name: "Lưu tên" });
  const before = await save.boundingBox();
  await save.click();
  await expect(save).toBeDisabled();
  await expect(page.locator("[aria-busy=true]")).toHaveCount(1);
  await expect(save.locator("[data-slot=spinner]")).toBeVisible();
  // The spinner takes the place of the words, not drawn over them.
  await expect(save).toHaveCSS("color", "rgba(0, 0, 0, 0)");
  expect((await save.boundingBox())!.width).toBeCloseTo(before!.width, 0);
  wait.release();
  await expect(page.locator("[aria-busy=true]")).toHaveCount(0);
});

for (const colorScheme of ["light", "dark"] as const) {
  test(`errors and confirmations stand out from the text in ${colorScheme}`, async ({ page }) => {
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    await answer(page, { "/api/auth/login": 401, "/api/auth/email/forgot": 202 });
    const look = (role: "alert" | "status") => page.getByRole(role).evaluate((node) => {
      const [box, sign] = [getComputedStyle(node), getComputedStyle(node, "::before")];
      return { border: box.borderTopWidth, sign: sign.maskImage.startsWith("url"), tone: sign.backgroundColor };
    });
    await page.goto("/account/login");
    await page.getByLabel("Địa chỉ email").fill("an@example.test");
    await page.getByLabel("Mật khẩu").fill("wrong");
    await page.getByRole("button", { name: "Đăng nhập" }).click();
    const error = await look("alert");
    expect(error).toMatchObject({ border: "1px", sign: true });
    await page.goto("/account/forgot");
    await page.getByLabel("Địa chỉ email").fill("an@example.test");
    await page.locator("main form button").click();
    const info = await look("status");
    expect(info).toMatchObject({ border: "1px", sign: true });
    expect(info.tone).not.toBe(error.tone);
  });
}

test("my bikes asks to sign in only when that is the reason", async ({ page }) => {
  await answer(page, { "/api/me/bikes": 500 });
  await page.goto("/me/bikes");
  await expect(page.getByRole("alert")).toHaveText("Không tải được danh sách xe.");
  await page.unrouteAll();
  await answer(page, { "/api/me/bikes": 401 });
  await page.reload();
  await expect(page.locator("main").getByRole("link", { name: "Đăng nhập", exact: true })).toHaveAttribute("href", "/account/login");
  await expect(page.getByText("Đăng nhập để xem xe và bảo hành.")).toBeVisible();
  await expect(page.locator("main").getByRole("link", { name: "Thêm đơn hàng vào tài khoản" })).toHaveCount(0);
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("the staff menu groups the pages, marks the open one and counts loaded work", async ({ page, isMobile }) => {
  await answer(page, {
    "/api/me": staff, "/api/admin/desk-stores": stores, "/api/admin/orders": [],
    "/api/admin/pickup-queue/1": { day: "2026-12-23", items: ["a", "a", "b"].map((order_id, at) => ({
      order_id, step: "pick", state: "allocated", due_at: null, sku: `sku-${at}`, quantity: 1, unpaid_vnd: null, pay_by: null })) },
  });
  await page.goto("/admin/pickup-queue");
  const menu = page.getByRole("navigation", { name: "Quản trị" });
  const open = page.getByRole("button", { name: "Mở menu" });
  if (isMobile) {
    await expect(menu).toBeHidden();
    await open.focus();
    await page.keyboard.press("Enter");
  }
  await expect(menu.getByRole("list", { name: "Hằng ngày" }).getByRole("link")).toHaveCount(8);
  await expect(menu.getByRole("button", { expanded: false })).toHaveCount(5);
  await expect(menu.locator("[aria-current=page]")).toHaveText("Hàng chờ nhận tại cửa hàng 2 việc đang chờ");
  if (isMobile) {
    await page.keyboard.press("Escape");
    await expect(menu).toBeHidden();
    await expect(open).toBeFocused();
    await open.click();
  }
  await menu.getByRole("link", { name: "Đơn hàng", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Đơn hàng", exact: true })).toBeVisible();
  if (isMobile) {
    await expect(menu).toBeHidden();
    await expect(open).toBeFocused();
    await open.click();
  }
  await expect(menu.locator("[aria-current=page]")).toHaveText("Đơn hàng");
});

test("staff see only the pages of their role", async ({ page, isMobile }) => {
  await answer(page, { "/api/me": { ...staff, role: "staff" }, "/api/admin/desk-stores": stores, "/api/admin/orders": [] });
  await page.goto("/admin/orders");
  if (isMobile) await page.getByRole("button", { name: "Mở menu" }).click();
  const menu = page.getByRole("navigation", { name: "Quản trị" });
  for (const button of await menu.getByRole("button", { expanded: false }).all()) await button.click();
  await expect(menu.getByRole("link", { name: "Dữ liệu CSV" })).toBeVisible();
  await expect(menu.getByRole("link", { name: "Bán tại quầy" })).toBeVisible();
  await expect(menu.getByRole("link", { name: "Trả và đổi hàng" })).toBeVisible();
  await expect(menu.getByRole("link", { name: "Đạp chung" })).toBeVisible();
  await expect(menu.getByRole("link", { name: "Hỏi đáp và báo cáo" })).toBeVisible();
  await expect(menu.getByRole("link")).toHaveCount(19);
  await expect(menu.getByRole("link", { name: "Doanh thu" })).toHaveCount(0);
});

test("a staff save confirms on screen, and a failed one explains itself beside the button", async ({ page }) => {
  const rows = Array.from({ length: 12 }, (_, at) => ({ sku: `sku-${at}`, lot: "a", on_hand: 5, held: 0, revision: 1 }));
  let status = 409;
  await answer(page, { "/api/me": staff, "/api/admin/desk-stores": stores, "/api/admin/stock-balances/1": { low_threshold: 3, items: [] },
    "/api/admin/stock/1": (request: { method(): string }) => request.method() === "GET" ? rows : status === 200 ? {} : status });
  await page.goto("/admin/stock");
  const row = page.locator("section.admin-panel", { has: page.getByRole("heading", { name: "sku-11 · a" }) });
  await row.getByLabel("Thay đổi số lượng").fill("2");
  await expect(row.getByLabel("Lý do")).toHaveAccessibleDescription("Đừng ghi tên hay số điện thoại của khách.");
  await row.getByLabel("Lý do").fill("Kiểm kho");
  const save = row.getByRole("button", { name: "Ghi nhận" });
  await save.click();
  await expect(row.getByRole("alert")).toBeInViewport();
  await expect(page.getByRole("alert")).toHaveCount(1);
  await expect(row.getByLabel("Lý do")).toHaveValue("Kiểm kho");
  status = 200;
  const scrolled = await page.evaluate(() => scrollY);
  expect(scrolled).toBeGreaterThan(0);
  await save.click();
  const toasts = page.getByRole("region", { name: "Thông báo" });
  // Astryx speaks a toast from a polite live region of its own; the card on screen is not live.
  await expect(page.getByRole("status").filter({ hasText: "Đã lưu." })).toHaveAttribute("aria-live", "polite");
  await expect(toasts.getByText("Đã lưu.")).toBeInViewport();
  await expect(toasts.locator("[data-toast-id]")).toHaveText(["Đã lưu."]);
  await expect(page.getByRole("main").getByRole("alert")).toHaveCount(0);
  expect(await page.evaluate(() => scrollY)).toBeGreaterThan(scrolled - 200);
  await toasts.getByLabel("Đóng thông báo").click();
  await expect(toasts.getByText("Đã lưu.")).toHaveCount(0);
});

test("a refused press or another store does not move a staff error to another button", async ({ page }) => {
  const rows = ["sku-1", "sku-2"].map((sku) => ({ sku, lot: "a", on_hand: 5, held: 0, revision: 1 }));
  const lots = (request: { method(): string }) => request.method() === "GET" ? rows : 409;
  const balances = { low_threshold: 3, items: [] };
  await answer(page, { "/api/me": staff, "/api/admin/desk-stores": [...stores, { id: 2, name_vi: "Đà Nẵng", name_en: "Da Nang" }],
    "/api/admin/stock-balances/1": balances, "/api/admin/stock-balances/2": balances, "/api/admin/stock/1": lots, "/api/admin/stock/2": lots });
  await page.goto("/admin/stock");
  const lot = (sku: string) => page.locator("section.admin-panel", { has: page.getByRole("heading", { name: `${sku} · a` }) });
  await lot("sku-1").getByLabel("Thay đổi số lượng").fill("2");
  await lot("sku-1").getByLabel("Lý do").fill("Kiểm kho");
  await lot("sku-1").getByRole("button", { name: "Ghi nhận" }).click();
  await expect(lot("sku-1").getByRole("alert")).toBeVisible();
  // The fields are empty, so the browser refuses this form before anything is sent.
  await lot("sku-2").getByRole("button", { name: "Ghi nhận" }).click();
  await page.getByLabel("Lọc lô theo SKU").fill("sku");
  await expect(lot("sku-1").getByRole("alert")).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(1);
  await page.getByRole("combobox", { name: "Cửa hàng", exact: true }).selectOption({ label: "Đà Nẵng" });
  await expect(lot("sku-2")).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("a staff form stays locked until the data after its save arrives", async ({ page }) => {
  let revision = 1;
  let reads = 0;
  const fresh = held(null);
  await answer(page, { "/api/me": staff, "/api/admin/desk-stores": stores, "/api/admin/stock-balances/1": { low_threshold: 3, items: [] },
    "/api/admin/stock/1": async (request: { method(): string }) => {
      if (request.method() !== "GET") { revision = 2; return {}; }
      reads += 1;
      if (reads > 1) await fresh.reply();
      return [{ sku: "sku-1", lot: "a", on_hand: 4 + revision, held: 0, revision }];
    } });
  await page.goto("/admin/stock");
  const row = page.locator("section.admin-panel", { has: page.getByRole("heading", { name: "sku-1 · a" }) });
  await row.getByLabel("Thay đổi số lượng").fill("1");
  await row.getByLabel("Lý do").fill("Kiểm kho");
  await row.getByRole("button", { name: "Ghi nhận" }).click();
  await expect(page.getByRole("region", { name: "Thông báo" }).getByText("Đã lưu.")).toBeVisible();
  await expect(row.getByRole("button", { name: "Ghi nhận" })).toBeDisabled();
  fresh.release();
  await expect(row.getByText("Trong kho: 6")).toBeVisible();
  await expect(row.getByRole("button", { name: "Ghi nhận" })).toBeEnabled();
});

for (const [path, ready, apis] of [
  ["/admin/assistant", "Trợ lý AI", ["/api/admin/assistant", "/api/admin/assistant/turns"]],
  ["/admin/discounts", "Mã giảm giá", ["/api/admin/discount-policy", "/api/admin/discount-codes"]],
  ["/admin/stock", "Kho hàng", ["/api/admin/stock-balances/1", "/api/admin/stock/1"]],
] as const) {
  test(`${path} says once that its parts load`, async ({ page }) => {
    const wait = held([]);
    await answer(page, { "/api/me": staff, "/api/admin/desk-stores": stores, ...Object.fromEntries(apis.map((api) => [api, wait.reply])) });
    await page.goto(path);
    await expect(page.getByRole("heading", { name: ready, exact: true })).toBeVisible();
    await expect(page.locator("main [data-slot=skeleton]").nth(1)).toBeVisible();
    expect(await page.getByRole("status").filter({ hasText: /^Đang tải…$/ }).count()).toBe(1);
  });
}

test("the staff side keeps a way back to the shop before sign-in", async ({ page }) => {
  await answer(page, { "/api/me": 401 });
  await page.goto("/admin");
  await expect(page.getByRole("heading", { name: "Đăng nhập quản trị" })).toBeVisible();
  await expect(page.locator(".admin-sidebar").getByRole("link", { name: "Cửa hàng ↗" })).toBeVisible();
});

test("cancelling a failed fee change leaves no error behind", async ({ page }) => {
  await answer(page, { "/api/me": staff, "/api/zones/x/weight-bands": [], "/api/admin/zones/x/weight-bands/5000": 500 });
  await page.goto("/admin/delivery-fees?locality=x");
  await page.getByRole("button", { name: "Thêm khoảng phí" }).click();
  await page.getByLabel("Khối lượng tối đa (g)").fill("5000");
  await page.getByLabel("Phí (VND)").fill("1000");
  await page.getByRole("button", { name: "Lưu phí" }).click();
  await expect(page.getByRole("alert")).toHaveText("Không lưu được thay đổi.");
  await page.getByRole("button", { name: "Hủy", exact: true }).click();
  await expect(page.getByLabel("Khối lượng tối đa (g)")).toHaveCount(0);
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("the support chat follows new messages only for a reader at the end", async ({ page }) => {
  const thread = { id: "chat01", assigned: true, closed: false, position: null, created_at: "2026-12-17T00:00:00Z" };
  let count = 30;
  await answer(page, {
    "/api/me": staff, "/api/support/threads": { role: "staff", order_id: null, threads: [thread], open: true, next_open: null },
    "/api/support/threads/chat01/messages": (request: { url(): string }) => ({ messages: Array.from({ length: count }, (_, at) => ({
      seq: at + 1, staff: false, body: `Tin nhắn ${at + 1}`, sent_at: thread.created_at })).slice(Number(new URL(request.url()).searchParams.get("after"))) }),
  });
  await page.goto("/admin/support");
  await page.getByRole("button", { name: /chat01/ }).click();
  const log = page.getByRole("log");
  const fromEnd = () => log.evaluate((node) => node.scrollHeight - node.scrollTop - node.clientHeight);
  await expect(log.getByText("Tin nhắn 30", { exact: true })).toBeAttached();
  expect(await fromEnd()).toBeLessThan(5);
  count = 31;
  await expect(log.getByText("Tin nhắn 31", { exact: true })).toBeAttached();
  await expect.poll(fromEnd).toBeLessThan(5);
  const fresh = page.getByRole("button", { name: "Tin nhắn mới" });
  await expect(fresh).toHaveCount(0);
  await log.evaluate((node) => { node.scrollTop = 0; });
  count = 32;
  await expect(fresh).toBeVisible();
  expect(await log.evaluate((node) => node.scrollTop)).toBe(0);
  await fresh.click();
  await expect.poll(fromEnd).toBeLessThan(5);
  await expect(fresh).toHaveCount(0);
  await expect(log).toBeFocused();
});

test("support stops asking the server once it knows nobody is signed in", async ({ page }) => {
  let asked = 0;
  await answer(page, { "/api/support/threads": () => { asked += 1; return 401; } });
  await page.goto("/support");
  await expect(page.getByRole("link", { name: "mở đơn hàng" })).toBeVisible();
  const first = asked;
  await page.waitForTimeout(6000);
  expect(asked).toBe(first);
});

for (const [path, sentence, action] of [
  ["/cart", "Giỏ hàng đang trống.", "Xem xe đạp"],
  ["/bikes?min_price_vnd=900000000", "Bỏ bớt bộ lọc để thấy thêm sản phẩm.", "Xem tất cả"],
  ["/compare", "Chưa có xe nào để so sánh.", "Chọn xe trong các ô ở trên để bắt đầu."],
  ["/me/bikes", "Chưa có xe đã nhận.", "Xem đơn hàng của bạn"],
  ["/account", "Bạn chưa có đơn hàng nào.", "Xem xe đạp"],
  ["/admin/orders", "Không có đơn hàng.", "Đổi từ khóa, trạng thái hoặc cửa hàng để tìm đơn khác."],
  ["/admin/categories", "Chưa có danh mục.", "Chọn “Thêm danh mục” để tạo danh mục đầu tiên."],
] as const) {
  test(`${path} without content says what to do next`, async ({ page }) => {
    await answer(page, { "/api/me": path === "/account" ? { ...staff, role: "customer" } : staff, "/api/me/bikes": [], "/api/me/orders": [], "/api/admin/orders": [], "/api/admin/categories": [],
      "/api/admin/desk-stores": stores });
    await page.goto(path);
    const empty = page.locator("[data-slot=empty]");
    await expect(empty).toHaveCount(1);
    await expect(empty).toContainText(sentence);
    await expect(empty).toContainText(action);
  });
}

test("clearing the filters of an empty list brings the products back", async ({ page }) => {
  await page.goto("/bikes?min_price_vnd=900000000");
  await page.getByRole("button", { name: "Xem tất cả" }).click();
  await expect(page.locator(".shop-list .shop-tile").first()).toBeVisible();
});

test("the vote choice is a set of tabs that the arrow keys move through", async ({ page }) => {
  await page.goto("/launch");
  const tabs = page.getByRole("tablist").getByRole("tab");
  await tabs.first().focus();
  await page.keyboard.press("ArrowRight");
  await expect(tabs.nth(1)).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(tabs.nth(1)).toHaveAttribute("aria-selected", "true");
  await expect(page.getByRole("tabpanel")).toHaveAccessibleName((await tabs.nth(1).textContent())!);
});

for (const colorScheme of ["light", "dark"] as const) test(`the open tab looks different from the others in ${colorScheme}`, async ({ page }) => {
  await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
  await page.goto("/launch");
  const tabs = page.getByRole("tablist").getByRole("tab");
  const fill = (tab: number) => tabs.nth(tab).evaluate((node) => getComputedStyle(node).backgroundColor);
  await expect(tabs.first()).toHaveAttribute("aria-selected", "true");
  const [open, closed] = [await fill(0), await fill(1)];
  expect(open).not.toBe(closed);
  await tabs.nth(1).click();
  await expect.poll(() => fill(1)).toBe(open);
  await expect.poll(() => fill(0)).toBe(closed);
});

test("an icon button shows its name to a keyboard user", async ({ page }) => {
  await page.goto("/stores");
  const theme = page.getByRole("switch", { name: "Giao diện tối" });
  // Astryx keeps the switch input itself invisible; the field around it shows the name.
  const name = () => theme.evaluate((node) => getComputedStyle(node.closest(".hint")!, "::after").content);
  expect(await name()).not.toContain("Giao diện tối");
  await page.keyboard.press("Tab");
  await theme.focus();
  expect(await name()).toContain("Giao diện tối");
});

test("a sideways swipe changes the product photo, a vertical one does not", async ({ page, isMobile }) => {
  test.skip(!isMobile, "touch only");
  await page.goto("/bikes/brompton-c-line-4-speed");
  const photo = page.locator(".product-still");
  const shown = () => page.locator(".view-thumb").evaluateAll((all) => all.findIndex((node) => node.getAttribute("aria-pressed") === "true"));
  await expect(page.locator(".view-thumb").nth(1)).toBeVisible();
  const start = await shown();
  const box = (await photo.boundingBox())!;
  const touch = await page.context().newCDPSession(page);
  async function swipe(dx: number, dy: number) {
    const [x, y] = [box.x + box.width / 2, box.y + box.height / 2];
    await touch.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x, y }] });
    for (const part of [.25, .5, .75, 1]) await touch.send("Input.dispatchTouchEvent", { type: "touchMove", touchPoints: [{ x: x + dx * part, y: y + dy * part }] });
    await touch.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
  }
  await swipe(10, -60);
  expect(await shown()).toBe(start);
  await swipe(start === 0 ? -120 : 120, 5);
  await expect.poll(shown).toBe(start === 0 ? 1 : start - 1);
  await expect(page.getByRole("dialog")).toHaveCount(0);
});

test("a cancelled touch leaves no swipe behind for a later release", async ({ page }) => {
  await page.goto("/bikes/brompton-c-line-4-speed");
  const shown = () => page.locator(".view-thumb").evaluateAll((all) => all.findIndex((node) => node.getAttribute("aria-pressed") === "true"));
  await expect(page.locator(".view-thumb").nth(1)).toBeVisible();
  const start = await shown();
  await page.locator(".product-still").evaluate((node, dx) => {
    const box = node.getBoundingClientRect();
    const [x, y] = [box.x + box.width / 2, box.y + box.height / 2];
    const send = (type: string, pointerType: string, clientX: number) =>
      node.dispatchEvent(new PointerEvent(type, { bubbles: true, isPrimary: true, pointerType, clientX, clientY: y }));
    send("pointerdown", "touch", x);
    send("pointercancel", "touch", x);
    // A mouse pressed elsewhere and let go over the photo.
    send("pointerup", "mouse", x + dx);
    return new Promise(requestAnimationFrame);
  }, start === 0 ? -120 : 120);
  expect(await shown()).toBe(start);
});
