import { AxeBuilder } from "@axe-core/playwright";
import { expect, test, type BrowserContext, type Page } from "@playwright/test";
import { createHash } from "node:crypto";

const pages = [
  "/", "/bikes", "/bikes/giant-defy-advanced-2", "/riding-gear", "/gear/fizik-kudo-mips", "/compare", "/compare?bike=giant-defy-advanced-2&bike=canyon-grizl-6", "/fit", "/bench", "/search?q=giant", "/search?q=zzzz",
  "/cart", "/checkout", "/account/login", "/account/staff-invite#token=none", "/stores", "/workshop", "/test-ride", "/routes", "/journal", "/launch", "/assistant", "/support",
  "/terms", "/shipping", "/returns", "/privacy",
];

async function check(page: Page, path: string) {
  await page.goto(path);
  await expect(page.getByRole("heading", { level: 1 }).first()).toBeVisible();
  await page.waitForLoadState("networkidle");
  await expect(page.locator("main [data-slot=skeleton]")).toHaveCount(0);
  await scan(page, path);
}

/** The page in the state it is in now, in both themes. */
async function scan(page: Page, path = "") {
  for (const theme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: theme });
    await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
    const axe = new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]);
    // A journal card is named by its title alone on purpose, see journal.spec.ts; the rule wants the description too.
    if (path === "/journal") axe.disableRules("label-content-name-mismatch");
    const { violations } = await axe.analyze();
    expect.soft(violations.flatMap(({ id, nodes }) => nodes.map(({ target, failureSummary }) => `${theme} ${id} ${target}: ${failureSummary}`))).toEqual([]);
  }
}

for (const path of pages) {
  test(`axe finds no WCAG A or AA fault on ${path}`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: "light", reducedMotion: "reduce" });
    if (path === "/cart" || path === "/checkout") await addToCart(page);
    await check(page, path);
  });
}

async function addToCart(page: Page) {
  await page.goto("/gear/wahoo-rpm-cadence-sensor");
  await page.getByRole("button", { name: "Thêm vào giỏ (không lắp đặt)" }).click();
  await expect(page.getByText("Đã thêm vào giỏ hàng.")).toBeVisible();
}

test("axe finds no WCAG A or AA fault in the menus, the cart tray, the chat and the checkout errors", async ({ page, isMobile }) => {
  await page.emulateMedia({ colorScheme: "light", reducedMotion: "reduce" });
  await addToCart(page);
  if (isMobile) {
    await page.getByRole("button", { name: "Mở menu" }).press("Enter");
    await expect(page.getByRole("menuitem").first()).toBeFocused();
    await scan(page);
    await page.keyboard.press("Escape");
  }
  await page.getByRole("button", { name: "Tìm sản phẩm" }).press("Enter");
  await expect(page.getByRole("textbox", { name: "Tên, hãng hoặc mã hàng (SKU)" })).toBeFocused();
  await scan(page);
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: /^Giỏ hàng/ }).press("Enter");
  await expect(page.getByRole("dialog", { name: "Giỏ hàng" }).getByRole("listitem")).toBeVisible();
  await scan(page);
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await page.getByRole("button", { name: "Trò chuyện với Tori" }).press("Enter");
  await expect(page.getByRole("textbox", { name: "Câu hỏi cho AI" })).toBeVisible();
  await scan(page);
  await page.goto("/checkout");
  await page.getByRole("button", { name: "Tiếp tục" }).press("Enter");
  await expect(page.getByRole("textbox", { name: "Họ và tên" })).toBeFocused();
  await scan(page);
});

for (const state of ["empty", "failed"]) {
  test(`axe finds no WCAG A or AA fault when the lists are ${state}`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: "light", reducedMotion: "reduce" });
    await page.route(/\/api\/(bikes|gear|products|stores|services|journal|launch)/, async (route) => {
      if (state === "failed") return route.fulfill({ status: 500, json: {} });
      const response = await route.fetch();
      return Array.isArray(await response.json()) ? route.fulfill({ json: [] }) : route.fulfill({ response });
    });
    for (const path of ["/bikes", "/riding-gear", "/stores", "/workshop", "/launch"]) await check(page, path);
  });
}

// One sign-in per worker and account: every worker has its own API, and sign-ins are limited per minute.
const sessions = new Map<string, Awaited<ReturnType<BrowserContext["cookies"]>>>();

async function signIn(page: Page, origin: string, email: string) {
  const saved = sessions.get(email);
  if (saved) return page.context().addCookies(saved);
  const login = await page.request.post("/api/auth/login", { headers: { origin }, data: { email, password: "aftercare-fixture" } });
  expect(login.status(), await login.text()).toBe(200);
  sessions.set(email, await page.context().cookies());
}

/** Orders one accessory, free with the fixture's code, so no payment is needed. */
async function placeOrder(page: Page, origin: string, key: string) {
  const headers = { origin };
  const stores = await (await page.request.get("/api/stores")).json() as { id: number; code: string }[];
  const store = stores.find((item) => item.code === "hcmc")!.id;
  const slots = await (await page.request.get(`/api/pickup-slots?store_id=${store}`)).json() as { id: number; available: number }[];
  const cart = await (await page.request.get("/api/cart")).json();
  const added = await page.request.put("/api/cart/lines/TORI-WAHOO-RPM-CADENCE-SENSOR-1", {
    headers, data: { checkout_id: cart.checkout_id, revision: cart.revision, quantity: 1 },
  });
  expect(added.status(), await added.text()).toBe(200);
  const { checkout_id, revision } = await added.json();
  const quote = await page.request.post("/api/quotes", {
    headers, data: { checkout_id, revision, locale: "vi", pickup_store_id: store, pickup_slot_id: slots.find((slot) => slot.available > 0)!.id, discount_codes: ["E2E-FREE"] },
  });
  expect(quote.status(), await quote.text()).toBe(201);
  const placed = await page.request.post("/api/orders", {
    headers: { ...headers, "Idempotency-Key": key },
    data: { checkout_id, revision, quote_id: (await quote.json()).quote_id, email: "axe-buyer@example.test", name: "Axe Buyer", phone: "0900000000" },
  });
  expect(placed.status(), await placed.text()).toBe(201);
  return (await placed.json()).order_id as string;
}

// reviewer-* is a fixture customer whose orders no other spec counts.
const buyer = (project: string) => `reviewer-${project}@example.test`;

for (const path of ["/account", "/account/addresses", "/account/security", "/me/bikes", "/cart", "/checkout", "/orders/:id", "/support", "/workshop", "/assistant"]) {
  test(`axe finds no WCAG A or AA fault for a signed-in customer on ${path}`, async ({ page, baseURL }, info) => {
    await page.emulateMedia({ colorScheme: "light", reducedMotion: "reduce" });
    await signIn(page, baseURL!, buyer(info.project.name));
    if (path === "/cart" || path === "/checkout") await addToCart(page);
    const id = path === "/orders/:id" ? await placeOrder(page, baseURL!, `axe-${info.testId}-${info.retry}-${info.repeatEachIndex}`) : "";
    await check(page, path.replace(":id", id));
    // Not the sign-in page that a lost session would have led to.
    await expect(page).toHaveURL(path.replace(":id", id));
    expect((await page.request.get("/api/me")).status()).toBe(200);
  });
}

for (const path of [
  "/admin/orders", "/admin/orders/:id", "/admin/pickup-queue", "/admin/stock", "/admin/pickup-calendar", "/admin/delivery-areas",
  "/admin/delivery-fees", "/admin/workshop-calendar", "/admin/workshop/assessments", "/admin/trade-ins", "/admin/support", "/admin/users",
  "/admin/account-deletions", "/admin/reviews", "/admin/revenue", "/admin/forecast", "/admin/assistant", "/admin/discounts", "/admin/price-suggestions", "/admin/services", "/admin/refunds", "/admin/launch", "/admin/rewards", "/admin/audit",
  "/admin/csv", "/admin/products", "/admin/products/new", "/admin/products/giant-defy-advanced-2", "/admin/products/giant-defy-advanced-2/photos",
  "/admin/categories", "/admin/brands", "/admin/size-rules", "/admin/hotspots", "/admin/fit-evidence", "/admin/journal", "/admin/journal/edit",
]) {
  test(`axe finds no WCAG A or AA fault for an administrator on ${path}`, async ({ page, baseURL }, info) => {
    await page.emulateMedia({ colorScheme: "light", reducedMotion: "reduce" });
    let id = "";
    if (path === "/admin/orders/:id") {
      await signIn(page, baseURL!, buyer(info.project.name));
      id = await placeOrder(page, baseURL!, `axe-${info.testId}-${info.retry}-${info.repeatEachIndex}`);
      await page.context().clearCookies();
    }
    await signIn(page, baseURL!, "delivery-admin@example.test");
    await check(page, path.replace(":id", id));
    // The desk itself, not its sign-in form.
    await expect(page.getByText("delivery-admin@example.test").first()).toBeVisible();
  });
}

test("axe finds no WCAG A or AA fault in the states of a draft product and its SKUs", async ({ page, baseURL }) => {
  test.slow(); // Ten scans.
  await page.emulateMedia({ colorScheme: "light", reducedMotion: "reduce" });
  await signIn(page, baseURL!, "delivery-admin@example.test");
  const slug = `axe-${crypto.randomUUID()}`;
  const made = await page.request.post("/api/admin/products", { headers: { origin: baseURL! }, data: { slug, kind: "accessory", category: "city", vi: { name: "Đèn thử", description: "" }, en: { name: "Test light", description: "" } } });
  expect(made.status(), await made.text()).toBe(201);
  await check(page, `/admin/products/${slug}`);
  const skus = page.getByRole("region", { name: "Mã hàng và giá" });
  await skus.getByLabel("Giá (₫)").fill("abc");
  await skus.getByLabel("Giá (₫)").press("Enter");
  await expect(skus.getByLabel("Mã hàng", { exact: true })).toBeFocused();
  await scan(page);
  await skus.getByLabel("Mã hàng", { exact: true }).fill(slug);
  await skus.getByLabel("Giá (₫)").fill("500k");
  await skus.getByLabel("Giá (₫)").press("Enter");
  // The message fades in and out by its own clock, and a scan would measure its colours half way.
  const messages = page.getByRole("region", { name: "Thông báo" });
  await messages.getByLabel("Đóng thông báo").click();
  await expect(messages.locator("[data-toast-id]")).toHaveCount(0);
  await skus.getByRole("button", { name: /^Sửa/ }).click();
  const edit = page.getByRole("form", { name: /^Sửa/ });
  await edit.getByLabel("Giá (₫)").fill("1,5tr");
  await scan(page);
  await edit.getByRole("button", { name: "Lưu" }).click();
  // Visible is not enough: the question fades in too.
  await expect(page.getByRole("alertdialog")).toHaveCSS("opacity", "1");
  await scan(page);
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Đăng bán" }).click();
  await expect(page.getByRole("alertdialog", { name: "Đăng bán khi chưa có ảnh?" })).toHaveCSS("opacity", "1");
  await scan(page);
});

test("axe finds no WCAG A or AA fault on the staff sign-in and a staff member's desk", async ({ page, baseURL }) => {
  await page.emulateMedia({ colorScheme: "light", reducedMotion: "reduce" });
  await check(page, "/admin");
  await signIn(page, baseURL!, "aftercare-staff@example.test");
  await check(page, "/admin/orders");
  await check(page, "/admin/stores");
  await expect(page.getByText("aftercare-staff@example.test").first()).toBeVisible();
});

// checkout-fixture.sql has the finished repairs; the state of the money is put into the answers, so no test takes it for real.
const repairVisit = (project: string) => createHash("md5").update(`repair-account-${project}`).digest("hex").replace(/(.{8})(.{4})(.{4})(.{4})(.{12})/, "$1-$2-$3-$4-$5");
const repairLines = [{ kind: "labour", description: "Thay má phanh", amount_vnd: 150_000 }, { kind: "part", description: "Má phanh", amount_vnd: 185_000 }];

async function paidAs(page: Page, payment: string, shift: boolean) {
  await page.route("**/api/**/quote", async (route) => {
    const response = await route.fetch();
    const paid = payment === "due" ? null : "e0af9251-d199-4575-b2ca-59a20ae39ab2";
    return route.fulfill({ response, json: { ...await response.json(), payment, order_id: paid } });
  });
  await page.route("**/api/admin/till/*", (route) => route.fulfill({ json: { shift: shift ? { id: "open" } : null } }));
}

for (const [payment, customer, desk, till = "open"] of [
  ["due", "Còn phải trả:", "Khách đưa (₫)"], ["due", "Còn phải trả:", "cửa hàng chưa mở ca bán hàng", "closed"], ["paid", "Đã thanh toán", "Ghi nhầm? Hoàn tiền"],
  ["refund_due", "Cửa hàng sẽ trả lại bạn", "Đã hủy lần thu này."], ["refunded", "Cửa hàng đã trả lại bạn", "Lần thu trước đã được hoàn tiền."],
]) {
  test(`axe finds no WCAG A or AA fault on a finished repair that is ${payment}, with the till ${till}`, async ({ page, baseURL }, info) => {
    await page.emulateMedia({ colorScheme: "light", reducedMotion: "reduce" });
    const visit = repairVisit(info.project.name);
    await paidAs(page, payment, till === "open");
    await signIn(page, baseURL!, `repair-${info.project.name}@example.test`);
    await check(page, `/workshop/bookings/${visit}`);
    await expect(page.getByText(customer)).toBeVisible();
    await page.context().clearCookies();
    await signIn(page, baseURL!, "delivery-admin@example.test");
    await check(page, `/admin/workshop/assessments?visit=${visit}`);
    await expect(page.getByText(desk)).toBeVisible();
    if (payment === "paid") {
      await page.getByText(desk).click();
      await expect(page.getByLabel("Lý do")).toBeVisible();
      await scan(page);
    }
    if (payment === "due" && till === "open") {
      await page.getByLabel(desk).fill("100000");
      await expect(page.getByText("Còn thiếu")).toBeVisible();
      await scan(page);
    }
  });
}

test("axe finds no WCAG A or AA fault on the order of a repair", async ({ page, baseURL }, info) => {
  await page.emulateMedia({ colorScheme: "light", reducedMotion: "reduce" });
  await signIn(page, baseURL!, buyer(info.project.name));
  const id = await placeOrder(page, baseURL!, `axe-${info.testId}-${info.retry}-${info.repeatEachIndex}`);
  await page.route(`**/orders/${id}`, async (route) => {
    if (!route.request().url().includes("/api/")) return route.continue();
    const response = await route.fetch();
    return route.fulfill({ response, json: { ...await response.json(), repair: { visit_id: repairVisit(info.project.name), lines: repairLines } } });
  });
  await check(page, `/orders/${id}`);
  await expect(page.getByText("Phụ tùng: Má phanh")).toBeVisible();
  await page.context().clearCookies();
  await signIn(page, baseURL!, "delivery-admin@example.test");
  await check(page, `/admin/orders/${id}`);
  await expect(page.getByText("Phụ tùng: Má phanh")).toBeVisible();
});
