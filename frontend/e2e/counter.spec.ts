import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";
import { fileURLToPath } from "node:url";

const password = "aftercare-fixture";
const sku = "TORI-WAHOO-RPM-CADENCE-SENSOR-1";
const headers = (page: Page) => ({ Origin: new URL(page.url()).origin });

const receiptId = "0190a1b2-0000-7000-8000-000000000000";
const receiptPath = "/admin/orders/" + receiptId + "/receipt";
const receiptFixture = {
  order_id: receiptId, store_name_vi: "Thành phố Hồ Chí Minh", store_name_en: "Ho Chi Minh City",
  sold_at: "2026-12-25T03:00:00Z", repair_visit: null, total_minor: 1_100_000,
  received_minor: 1_100_000, change_minor: 0, discount_minor: 50_000, discount_codes: ["GIAM50"],
  lines: [{ name: "Cảm biến guồng chân Wahoo RPM", sku, options: {}, quantity: 1, unit_minor: 1_150_000 }],
};

test("closing a shift shows the discrepancy from the saved count", async ({ page }) => {
  await setupReceipt(page, "en", "light");
  const shift = { id: "shift", opened_at: "2027-01-02T01:00:00Z", opened_by: "clerk@example.test",
    opening_vnd: 100_000, expected_vnd: 100_000, takings: { counter: 0, pickups: 0, deliveries: 0, paid_back: 0 } };
  await page.route("**/api/admin/desk-stores", (route) => route.fulfill({ json: [{ id: 1, name_vi: "Hà Nội", name_en: "Hanoi" }] }));
  await page.route("**/api/admin/till/1?*", (route) => route.fulfill({ json: { shift, past: [] } }));
  await page.route("**/api/admin/till/1/shift/close", (route) => {
    expect(route.request().postDataJSON()).toMatchObject({ counted_vnd: 120_000 });
    return route.fulfill({ json: { shift: null, past: [{ ...shift, counted_vnd: 120_000, expected_vnd: 130_000, difference_vnd: -10_000 }] } });
  });
  await page.goto("/admin/counter");
  await page.getByRole("button", { name: "Shift", exact: true }).click();
  await page.getByLabel("Cash counted (₫)").fill("120000");
  await page.getByRole("button", { name: "Close shift" }).click();
  const dialog = page.getByRole("alertdialog");
  await expect(dialog).not.toContainText(/\b20,000\b/);
  await dialog.getByRole("button", { name: "Close shift" }).click();
  const history = page.getByRole("heading", { name: "Closed shifts" });
  await expect(history).toBeVisible();
  await expect(history).toBeFocused();
  await expect(page.getByText(/Difference.*10,000/)).toBeVisible();
});

async function setupReceipt(page: Page, locale: string, theme: "light" | "dark") {
  await page.addInitScript(({ locale, theme }) => {
    localStorage.setItem("tori-locale", locale);
    localStorage.setItem("tori-admin-theme", theme);
  }, { locale, theme });
  await page.route("**/api/me", (route) => route.fulfill({ json: { role: "staff", email: "clerk@example.test" } }));
  await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
}

for (const theme of ["light", "dark"] as const) test("staff receipt prints black on white in " + theme, async ({ page }, info) => {
  await setupReceipt(page, "vi", theme);
  await page.route("**/api" + receiptPath, (route) => route.fulfill({ json: receiptFixture }));
  await page.goto(receiptPath);
  await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
  const slip = page.locator(".counter-receipt");
  await expect(slip.getByRole("heading", { name: "Phiếu bán hàng" })).toBeVisible({ timeout: 15_000 });
  const print = page.getByRole("button", { name: "In hoặc lưu PDF" });
  await print.focus();
  await expect(print).toBeFocused();
  await page.emulateMedia({ media: "print" });
  await expect(print).toBeHidden();
  await expect(page.locator("html")).toHaveCSS("color-scheme", "light");
  for (const layer of [page.locator("html"), page.locator("body"), page.locator(".admin-shell"), page.locator(".admin-main"), slip]) {
    await expect(layer).toHaveCSS("background-color", "rgb(255, 255, 255)");
  }
  await expect(slip).toHaveCSS("color", "rgb(0, 0, 0)");
  await expect(slip).toHaveCSS("border-radius", "0px");
  await expect(slip.locator("p br").last()).toHaveCSS("display", "none");
  await expect(slip.locator("dl")).toHaveCSS("break-inside", "avoid");
  await expect(slip.getByText("GIAM50", { exact: false })).toBeVisible();
  await expect(slip.locator("dd").last()).toHaveText(/^0\s*[₫đ]$/);
  for (const width of info.project.name === "phone" ? [390] : [768, 1440]) {
    await page.setViewportSize({ width, height: width === 390 ? 844 : 900 });
    const box = await slip.boundingBox();
    expect(box?.x).toBe(0);
    expect(box?.width).toBeCloseTo(80 * 96 / 25.4, 0);
    await page.screenshot({ path: info.outputPath("staff__counter-print__" + width + "__" + theme + "__vi.jpg"), fullPage: true });
  }
  await page.evaluate(() => document.documentElement.style.fontSize = "200%");
  expect(await slip.getByRole("listitem").evaluate((element) => element.scrollWidth <= element.clientWidth)).toBe(true);
});

test("a refused or empty staff receipt leaves no printable sheet", async ({ page }) => {
  await setupReceipt(page, "en", "dark");
  const request = "**/api" + receiptPath;
  await page.route(request, (route) => route.fulfill({ status: 404, json: { detail: { code: "receipt_not_found" } } }));
  const print = page.getByRole("button", { name: "Print or save PDF" });
  const slip = page.locator(".counter-receipt");
  await page.goto(receiptPath);
  await expect(page.getByText("No receipt for this order")).toBeVisible({ timeout: 15_000 });
  await expect(print).toHaveCount(0);
  await page.emulateMedia({ media: "print" });
  await expect(page.locator(".admin-shell")).toBeHidden();
  await page.emulateMedia({ media: "screen" });
  await page.unroute(request);
  await page.route(request, (route) => route.fulfill({ json: { ...receiptFixture, lines: [] } }));
  await page.reload();
  await expect(slip.getByRole("heading", { name: "Sales receipt" })).toBeVisible();
  await expect(print).toBeHidden();
  await page.emulateMedia({ media: "print" });
  await expect(slip).toBeHidden();
});

test("desktop counter centering does not carry over to the print roll", async ({ page }) => {
  await setupReceipt(page, "vi", "dark");
  await page.route("**/api" + receiptPath, (route) => route.fulfill({ json: receiptFixture }));
  await page.goto(receiptPath);
  const slip = page.locator(".counter-receipt");
  await expect(slip.getByRole("heading", { name: "Phiếu bán hàng" })).toBeVisible();
  await page.locator(".admin-shell").evaluate((shell) => shell.classList.add("counter-desktop"));
  await page.addStyleTag({ path: fileURLToPath(new URL("../src/counter-desktop.css", import.meta.url)) });
  await page.emulateMedia({ media: "print" });
  await expect(slip).toHaveCSS("margin-left", "0px");
  await expect(slip).toHaveCSS("padding-left", /15\.11/);
  await expect(slip).toHaveCSS("width", /302\.3/);
});

test("a workshop repair prints the description and amount with no empty SKU row", async ({ page }) => {
  await setupReceipt(page, "vi", "dark");
  const description = "Thay và căn chỉnh dây phanh";
  await page.route("**/api" + receiptPath, (route) => route.fulfill({ json: {
    ...receiptFixture, repair_visit: receiptId, discount_minor: 0, discount_codes: [],
    lines: [{ name: description, sku: "", options: {}, quantity: 1, unit_minor: receiptFixture.total_minor }],
  } }));
  await page.goto(receiptPath);
  const slip = page.locator(".counter-receipt");
  await expect(slip.getByRole("heading", { name: "Phiếu thu tiền sửa xe" })).toBeVisible();
  await page.emulateMedia({ media: "print" });
  const line = slip.getByRole("listitem");
  await expect(line.getByText(description)).toBeVisible();
  await expect(line.locator("small")).toBeHidden();
  await expect(line.locator("span").first()).toBeHidden();
  await expect(line.locator("span").last()).toBeVisible();
  await expect(page.getByRole("link", { name: "Lịch sửa xe" })).toBeHidden();
});

async function signIn(page: Page, email: string, locale = "vi") {
  await page.emulateMedia({ colorScheme: test.info().project.name === "phone" ? "dark" : "light", reducedMotion: "reduce" });
  await page.goto("/");
  await page.evaluate((language) => localStorage.setItem("tori-locale", language), locale);
  const login = await page.request.post("/api/auth/login", { headers: headers(page), data: { email, password } });
  expect(login.ok(), await login.text()).toBe(true);
}

/** Every test of this file sells at one store: end the shift an earlier one left. */
async function closeTill(page: Page) {
  const [store] = await (await page.request.get("/api/admin/desk-stores")).json();
  const { shift } = await (await page.request.get(`/api/admin/till/${store.id}`)).json();
  if (shift) expect((await page.request.post(`/api/admin/till/${store.id}/${shift.id}/close`, { headers: headers(page), data: { counted_vnd: 0 } })).ok()).toBe(true);
  return store.id as number;
}

async function accessible(page: Page, name: string) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  await page.screenshot({ path: test.info().outputPath(`${name}.png`), fullPage: true });
}

const words = {
  vi: {
    title: "Bán tại quầy", start: "Tiền mặt đầu ca (₫)", open: "Mở ca", scan: "Quét mã hoặc nhập tên hàng", cart: "Giỏ hàng", received: "Khách đưa (₫)", exact: "Đưa đủ", take: /^Kiểm tra/, yes: "Đã nhận tiền", done: "Đã bán xong", print: "Xem phiếu",
    receipt: "Phiếu bán hàng", order: "Mở đơn hàng", counted: "Tiền mặt đếm được (₫)", close: "Đóng ca", past: "Ca đã đóng", missing: /^Còn thiếu/,
  },
  en: {
    title: "Counter sales", start: "Cash at the start (₫)", open: "Open shift", scan: "Scan a code or enter an item name", cart: "Cart", received: "Cash received (₫)", exact: "Exact cash", take: /^Review/, yes: "Confirm receipt of cash", done: "Sale recorded", print: "View receipt",
    receipt: "Sales receipt", order: "Open the order", counted: "Cash counted (₫)", close: "Close shift", past: "Closed shifts", missing: /^Short by/,
  },
};

for (const locale of ["vi", "en"] as const) test(`counter payment layout and cash refusal in ${locale}`, async ({ page }, info) => {
  const vi = locale === "vi";
  const copy = words[locale];
  const phone = info.project.name === "phone";
  await page.emulateMedia({ colorScheme: vi ? "dark" : "light", reducedMotion: "reduce" });
  await page.addInitScript((language) => localStorage.setItem("tori-locale", language), locale);
  const store = { id: 1, name_vi: "Cửa hàng Quận 1", name_en: "District 1 store" };
  let sales = 0;
  await page.route("**/api/**", (route) => {
    const url = new URL(route.request().url());
    switch (url.pathname) {
      case "/api/me": return route.fulfill({ json: { email: "counter@example.test", role: "staff" } });
      case "/api/admin/desk-stores": return route.fulfill({ json: [store] });
      case "/api/admin/till/1": return route.fulfill({ json: { shift: { id: "shift", opened_at: "2027-01-02T01:00:00Z", opened_by: "counter@example.test", opening_vnd: 0 }, past: [] } });
      case "/api/admin/counter/1/items": return route.fulfill({ json: [{ sku: url.searchParams.get("q"), name_vi: "Đèn xe đạp đường phố", name_en: "City bike light", options: {}, unit_vnd: 125000, available: 10, exact: true }] });
      case "/api/admin/counter/1/quote": return route.fulfill({ json: { total_minor: 125000 * url.searchParams.getAll("sku").length, discount_minor: 0, units: {} } });
      case "/api/admin/counter/1/sales":
        sales++;
        return route.fulfill({ json: { order_id: "abcd1234-order", received_minor: 500000, total_minor: 500000, change_minor: 0 } });
      default: return route.fulfill({ status: 404, json: {} });
    }
  });
  await page.goto("/admin/counter");
  await expect(page.getByText(vi ? store.name_vi : store.name_en, { exact: true })).toBeVisible();
  const scan = page.getByLabel(copy.scan);
  const search = page.getByRole("search").getByRole("button", { name: vi ? "Tìm" : "Search" });
  const cart = page.getByRole("region", { name: copy.cart });
  for (const item of ["LIGHT-01", "LIGHT-02", "LIGHT-03", "LIGHT-04"]) {
    await scan.fill(item);
    await scan.press("Enter");
    await expect(cart.getByText(item, { exact: false }).first()).toBeVisible();
  }
  await cart.getByText(vi ? "Mã giảm giá" : "Discount code", { exact: true }).press("Enter");
  const apply = cart.getByRole("button", { name: vi ? "Dùng mã" : "Apply" });
  const exact = cart.getByRole("button", { name: copy.exact });
  const cash = cart.getByLabel(copy.received);
  const take = cart.getByRole("button", { name: copy.take });
  const amount = cart.getByText(vi ? /^500\.000\s*₫$/ : /^₫\s*500,000$/);
  for (const width of phone ? [390] : [1024, 1440]) {
    await page.setViewportSize({ width, height: phone ? 844 : 900 });
    await cart.locator(".counter-ticket").evaluate((ticket) => { ticket.scrollTop = 0; });
    const [scanBox, lineBox, cashBox] = await Promise.all([scan.boundingBox(), cart.getByRole("combobox").first().boundingBox(), cash.boundingBox()]);
    expect(lineBox!.y).toBeGreaterThan(scanBox!.y);
    expect(cashBox!.y).toBeGreaterThan(lineBox!.y);
    const remove = (await cart.getByRole("button", { name: /LIGHT-01/ }).boundingBox())!;
    expect(remove.x).toBeGreaterThan(lineBox!.x);
    for (const [input, button] of [[scan, search], [cart.getByLabel(vi ? "Nhập mã" : "Enter a code"), apply], [cash, exact]] as const) {
      const [field, action] = await Promise.all([input.boundingBox(), button.boundingBox()]);
      expect(action!.x).toBeGreaterThanOrEqual(field!.x + field!.width);
      expect(Math.abs(action!.y - field!.y)).toBeLessThan(1);
      expect(Math.abs(action!.height - field!.height)).toBeLessThan(1);
    }
    await page.evaluate(() => window.scrollTo(0, 0));
    await expect(take).toBeInViewport({ ratio: 1 });
    await expect(take).toContainText(vi ? /500\.000/ : /500,000/);
    if (!phone) await expect(amount).toBeInViewport({ ratio: 1 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);
  }
  await cash.fill("1000");
  await cash.press("Enter");
  await expect(cart.getByText(copy.missing)).toBeVisible();
  await expect(take).toBeDisabled();
  await expect(page.getByRole("alertdialog")).toHaveCount(0);
  expect(sales).toBe(0);
  await exact.press("Enter");
  await expect(take).toBeEnabled();
  const [fill, other] = await Promise.all([take, exact].map((button) => button.evaluate((el) => getComputedStyle(el).backgroundColor)));
  expect(fill).not.toBe(other);
  expect(await amount.evaluate((el) => parseFloat(getComputedStyle(el).fontSize))).toBeGreaterThanOrEqual(24);
  await scan.focus();
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: info.outputPath("counter-payment.png") });
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  await take.press("Enter");
  await page.getByRole("alertdialog").getByRole("button", { name: copy.yes }).press("Enter");
  const sold = page.getByRole("region", { name: copy.done });
  await expect(sold.getByText(/ABCD1234/)).toBeVisible();
  await expect(sold.getByRole("link", { name: copy.print })).toBeVisible();
  expect(sales).toBe(1);
});

for (const locale of ["vi", "en"] as const) test(`a clerk opens the till, scans, sells, prints and counts in ${locale}`, async ({ page }) => {
  test.slow(); // A whole shift.
  const text = words[locale];
  await signIn(page, "aftercare-staff@example.test", locale);
  await closeTill(page);
  await page.goto("/admin/counter");
  await expect(page.getByRole("heading", { level: 1, name: text.title })).toBeVisible();
  await page.getByLabel(text.start).fill("500000");
  await expect(page.getByLabel(text.start)).toHaveValue(locale === "vi" ? "500.000" : "500,000");
  await accessible(page, "counter-closed");
  await page.getByRole("button", { name: text.open, exact: true }).click();

  // A scanner types the code and Enter; twice is two pieces.
  const scan = page.getByLabel(text.scan);
  await expect(scan).toBeFocused();
  const cart = page.getByRole("region", { name: text.cart });
  for (let count = 1; count <= 2; count++) {
    await page.keyboard.type(sku.toLowerCase());
    await page.keyboard.press("Enter");
    await expect(cart.getByRole("combobox")).toHaveValue(String(count));
    await expect(scan).toHaveValue("");
  }
  await cart.getByRole("combobox").selectOption("1");
  await page.keyboard.press("Tab");
  await expect(cart.getByRole("button", { name: text.exact })).toBeEnabled();
  await cart.getByLabel(text.received).fill("1000");
  await expect(cart.getByText(text.missing)).toBeVisible();
  await expect(cart.getByRole("button", { name: text.take })).toBeDisabled();
  await cart.getByLabel(text.received).fill("2000000");
  await accessible(page, "counter-cart");
  await cart.getByRole("button", { name: text.take }).click();
  const question = page.getByRole("alertdialog");
  await expect(question).toBeVisible();
  await accessible(page, "counter-question");
  await question.getByRole("button", { name: text.yes }).dblclick();
  const done = page.getByRole("heading", { name: text.done });
  await expect(done).toBeFocused();
  await expect(cart.getByRole("combobox")).toHaveCount(0);
  await accessible(page, "counter-sold");

  await page.getByRole("link", { name: text.print }).click();
  await expect(page.getByRole("heading", { name: text.receipt })).toBeVisible();
  await expect(page.getByText(sku)).toBeVisible();
  await accessible(page, "receipt");
  await page.emulateMedia({ media: "print" });
  await expect(page.getByRole("heading", { name: text.receipt })).toBeVisible();
  await expect(page.locator(".admin-sidebar, .admin-account, .site-footer, .counter-screen").filter({ visible: true })).toHaveCount(0);
  await page.screenshot({ path: test.info().outputPath("receipt-print.png"), fullPage: true });
  await page.emulateMedia({ media: "screen" });

  await page.goto("/admin/counter");
  await page.getByRole("button", { name: locale === "vi" ? "Ca bán hàng" : "Shift", exact: true }).press("Enter");
  await page.getByLabel(text.counted).fill("0");
  await page.getByRole("button", { name: text.close }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: text.close }).click();
  const past = page.getByRole("region", { name: text.past });
  await expect(past.getByRole("heading", { name: text.past })).toBeFocused();
  await expect(past.getByRole("listitem")).toHaveCount(1);
  // The till held nothing, so the start and the sale are missing.
  await expect(past.getByText(/^-[\d.,₫\s]+$/)).toBeVisible();
  await expect(page.getByLabel(text.start)).toBeVisible();
  await accessible(page, "counter-counted");
});

test("emptying the basket never sends the first customer's contact with the next sale", async ({ page }) => {
  await signIn(page, "aftercare-staff@example.test", "en");
  const store = await closeTill(page);
  expect((await page.request.post(`/api/admin/till/${store}`, { headers: headers(page), data: { opening_vnd: 0 } })).ok()).toBe(true);
  await page.goto("/admin/counter");
  const scan = page.getByLabel(words.en.scan);
  const cart = page.getByRole("region", { name: words.en.cart });
  const contact = cart.getByText("Customer contact (optional)");
  const name = cart.getByLabel("Name", { exact: true });
  const email = cart.getByLabel("Email", { exact: true });
  const phone = cart.getByLabel("Phone", { exact: true });
  const take = cart.getByRole("button", { name: words.en.take });
  const addItem = async () => {
    await scan.fill(sku);
    await scan.press("Enter");
    await expect(cart.getByRole("button", { name: words.en.exact })).toBeEnabled();
  };
  const enterFirstCustomer = async () => {
    await contact.press("Enter");
    await name.fill("First customer");
    await email.fill("first@example.test");
    await phone.fill("0123456789");
    await cart.getByRole("button", { name: words.en.exact }).click();
  };
  await addItem();
  await enterFirstCustomer();
  await cart.getByRole("button", { name: "Clear cart" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Clear cart" }).press("Enter");
  await addItem();
  await contact.press("Enter");
  for (const field of [name, email, phone]) await expect(field).toHaveValue("");
  await expect(take).toBeDisabled();
  await contact.press("Enter");
  await enterFirstCustomer();
  await cart.getByRole("button", { name: `Remove ${sku}` }).click();
  await addItem();
  await contact.press("Enter");
  for (const field of [name, email, phone]) await expect(field).toHaveValue("");
  await contact.press("Enter");
  await enterFirstCustomer();
  await page.reload();
  await contact.press("Enter");
  for (const field of [name, email, phone]) await expect(field).toHaveValue("");
  await expect(take).toBeDisabled();
  await name.fill("Second customer");
  await accessible(page, "counter-new-customer");

  await page.route("**/api/admin/counter/*/sales", async (route) => {
    const { total_minor: total } = route.request().postDataJSON() as { total_minor: number };
    await route.fulfill({ json: { order_id: "test-order", total_minor: total, received_minor: total, change_minor: 0 } });
  });
  await cart.getByRole("button", { name: words.en.exact }).click();
  await take.click();
  const posted = page.waitForRequest((request) => request.method() === "POST" && request.url().endsWith("/sales"));
  await page.getByRole("alertdialog").getByRole("button", { name: words.en.yes }).press("Enter");
  expect((await posted).postDataJSON()).toMatchObject({ name: "Second customer", email: "", phone: "" });
  await expect(page.getByRole("heading", { name: words.en.done })).toBeFocused();
  await closeTill(page);
});

test("without a connection the cart stays and no cash is taken; a lost answer is asked for, not sold again", async ({ page, context }) => {
  test.slow();
  await signIn(page, "aftercare-staff@example.test");
  const store = await closeTill(page);
  await page.goto("/admin/counter");
  await page.getByLabel("Tiền mặt đầu ca (₫)").fill("0");
  await page.getByRole("button", { name: "Mở ca", exact: true }).click();
  await page.getByLabel("Quét mã hoặc nhập tên hàng").fill(sku);
  await page.keyboard.press("Enter");
  const cart = page.getByRole("region", { name: "Giỏ hàng" });
  await cart.getByRole("button", { name: "Đưa đủ" }).click();
  const take = cart.getByRole("button", { name: /^Kiểm tra/ });
  await expect(take).toBeEnabled();
  await context.setOffline(true);
  const cut = page.getByRole("alert").filter({ hasText: "Không nhận tiền. Giỏ hàng vẫn ở đây." });
  await expect(cut).toBeVisible();
  await expect(take).toBeDisabled();
  await accessible(page, "counter-offline");
  await context.setOffline(false);
  await expect(cut).toHaveCount(0);
  // A new page finds the cart again.
  await page.reload();
  await expect(cart.getByRole("combobox")).toHaveValue("1");

  let sales = 0;
  await page.route("**/api/admin/counter/*/sales", async (route) => {
    sales++;
    await route.fetch(); // Recorded, but the answer is lost.
    await route.abort();
  });
  await cart.getByRole("button", { name: "Đưa đủ" }).click();
  await take.click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Đã nhận tiền" }).click();
  const unknown = page.getByRole("alert").filter({ hasText: "Chưa biết lần bán vừa rồi" });
  await expect(unknown).toBeVisible();
  await expect(cart.getByRole("button", { name: /Bỏ/ })).toBeDisabled();
  await accessible(page, "counter-unknown");
  // Also after the page was closed and opened again.
  await page.reload();
  await expect(unknown).toBeVisible();
  await unknown.getByRole("button", { name: "Kiểm tra" }).click();
  await expect(page.getByRole("heading", { name: "Đã bán xong" })).toBeFocused();
  await expect(unknown).toHaveCount(0);
  expect(sales).toBe(1);

  // The customer left no email: staff ask for the return in their place.
  await page.getByRole("link", { name: "Mở đơn hàng" }).click();
  const sale = page.getByRole("region", { name: "Bán tại quầy" });
  await sale.getByLabel("Món hàng").selectOption({ index: 1 });
  await sale.getByLabel("Khách muốn").selectOption("change_of_mind");
  await sale.getByLabel("Mô tả").fill("Mua nhầm loại");
  await accessible(page, "counter-order");
  await sale.getByRole("button", { name: "Ghi yêu cầu" }).click();
  await expect(page.getByRole("heading", { name: /^Trả hàng/ })).toBeVisible();
  await expect(sale.getByLabel("Món hàng")).toHaveCount(0);
  expect(store).toBeGreaterThan(0);
  await closeTill(page);
});

test("an admin links an unknown bar code to an item", async ({ page }) => {
  await signIn(page, "delivery-admin@example.test");
  await closeTill(page);
  const code = `89${Date.now()}`.slice(0, 13);
  await page.goto("/admin/counter");
  await page.getByLabel("Tiền mặt đầu ca (₫)").fill("0");
  await page.getByRole("button", { name: "Mở ca", exact: true }).click();
  await page.getByLabel("Quét mã hoặc nhập tên hàng").fill(code);
  await page.keyboard.press("Enter");
  await page.getByLabel(`Mã hàng của mã vạch ${code}`).fill(sku);
  await accessible(page, "counter-barcode");
  await page.getByRole("button", { name: "Lưu mã vạch" }).click();
  // Out of stock at this store it is shown, in stock it goes straight into the cart.
  await expect(page.getByText(sku).first()).toBeVisible();
  await closeTill(page);
});

/** What a scanner does: the keys come faster than a hand can type, wherever the focus is. `pause`: ms it stops after the fifth key. */
async function scanCode(page: Page, code: string, pause = 0) {
  // Sent as one burst: waiting for the page after each key would make a busy machine type like a hand.
  const keys = await page.context().newCDPSession(page);
  const start = Date.now();
  await Promise.all([...code, "Enter"].flatMap((key, index) => (["keyDown", "keyUp"] as const).map((type) =>
    keys.send("Input.dispatchKeyEvent", { type, key, timestamp: pause ? (start + index + (index < 5 ? 0 : pause)) / 1000 : undefined, text: type === "keyUp" ? undefined : key === "Enter" ? "\r" : key, windowsVirtualKeyCode: key === "Enter" ? 13 : undefined }))));
  await keys.detach();
}

test("a scan reaches the cart wherever the focus is, and never changes a quantity or an amount", async ({ page }) => {
  test.slow();
  await signIn(page, "aftercare-staff@example.test");
  await closeTill(page);
  await page.goto("/admin/counter");
  // Before the shift is open a code is neither an amount nor the press that opens it.
  const start = page.getByLabel("Tiền mặt đầu ca (₫)");
  await start.focus();
  await scanCode(page, "4006381333931");
  await expect(start).toHaveValue("");
  await start.fill("0");
  await page.getByRole("button", { name: "Mở ca", exact: true }).click();
  const cart = page.getByRole("region", { name: "Giỏ hàng" });
  const quantity = cart.getByRole("combobox");
  await expect(page.getByLabel("Quét mã hoặc nhập tên hàng")).toBeFocused();
  await scanCode(page, sku);
  await expect(quantity).toHaveValue("1");
  await quantity.selectOption("3");
  await quantity.focus();
  await scanCode(page, sku);
  await expect(quantity).toHaveValue("4");
  // Digits too: a bar code nobody knows leaves the quantity alone.
  await quantity.focus();
  await scanCode(page, "96385074");
  await expect(page.getByText("Không tìm thấy “96385074”. Thử tên hoặc mã hàng.")).toBeVisible();
  await expect(quantity).toHaveValue("4");
  const received = cart.getByLabel("Khách đưa (₫)");
  // Typed as in the price filter of the shop.
  await received.fill("9tr");
  await received.blur();
  await expect(received).toHaveValue("9.000.000");
  await received.focus();
  await scanCode(page, "96385074");
  await expect(received).toHaveValue("9.000.000");
  // Also behind another key: some scanners send one before each code.
  await received.fill("8000000");
  await received.press("End");
  await scanCode(page, "96385074");
  await expect(received).toHaveValue("8.000.000");
  await expect(page.getByRole("alertdialog")).toHaveCount(0);

  // One more item while the clerk is asked for the cash: the sum is another one, so the question goes.
  await cart.getByRole("button", { name: /^Kiểm tra/ }).click();
  await expect(page.getByRole("alertdialog")).toBeVisible();
  await scanCode(page, sku);
  await expect(page.getByRole("alertdialog")).toHaveCount(0);
  await expect(quantity).toHaveValue("5");

  // The eleventh piece is not in the cart, and the page does not say that it is.
  await quantity.selectOption("10");
  await scanCode(page, sku);
  await expect(page.getByRole("alert").filter({ hasText: "không được thêm" })).toBeVisible();
  await expect(page.getByText(/^Đã thêm/)).toHaveCount(0);

  await quantity.selectOption("1");
  await expect(page.getByRole("alert").filter({ hasText: "không được thêm" })).toHaveCount(0);
  await cart.getByRole("button", { name: "Đưa đủ" }).click();
  await cart.getByRole("button", { name: /^Kiểm tra/ }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Đã nhận tiền" }).click();
  await expect(page.getByRole("heading", { name: "Đã bán xong" })).toBeFocused();
  // The next customer's item, without a click first.
  await scanCode(page, sku);
  await expect(quantity).toHaveValue("1");
  await closeTill(page);
});

test("two tabs of one clerk sell two carts, not one", async ({ page, context }) => {
  test.slow();
  await signIn(page, "aftercare-staff@example.test");
  const store = await closeTill(page);
  await page.request.post(`/api/admin/till/${store}`, { headers: headers(page), data: { opening_vnd: 0 } });
  const second = await context.newPage();
  const tabs = [page, second];
  for (const tab of tabs) {
    await tab.goto("/admin/counter");
    await expect(tab.getByLabel("Quét mã hoặc nhập tên hàng")).toBeVisible();
  }
  const orders = new Set<string>();
  for (const tab of tabs) {
    await tab.bringToFront();
    const cart = tab.getByRole("region", { name: "Giỏ hàng" });
    await tab.getByLabel("Quét mã hoặc nhập tên hàng").fill(sku);
    await tab.keyboard.press("Enter");
    await cart.getByRole("button", { name: "Đưa đủ" }).click();
    await cart.getByRole("button", { name: /^Kiểm tra/ }).click();
    await tab.getByRole("alertdialog").getByRole("button", { name: "Đã nhận tiền" }).click();
    await expect(tab.getByRole("heading", { name: "Đã bán xong" })).toBeVisible();
    orders.add(await tab.getByRole("link", { name: "Mở đơn hàng" }).getAttribute("href") ?? "");
  }
  expect(orders.size).toBe(2);
  await closeTill(page);
});

test("after a price change each line shows the price that the total is made of", async ({ page }) => {
  await signIn(page, "aftercare-staff@example.test");
  const store = await closeTill(page);
  await page.request.post(`/api/admin/till/${store}`, { headers: headers(page), data: { opening_vnd: 0 } });
  // The search still answers with yesterday's price.
  await page.route("**/api/admin/counter/*/items?*", async (route) => {
    const response = await route.fetch();
    await route.fulfill({ response, json: (await response.json()).map((item: object) => ({ ...item, unit_vnd: 12_345 })) });
  });
  await page.goto("/admin/counter");
  await page.getByLabel("Quét mã hoặc nhập tên hàng").fill(sku);
  await page.keyboard.press("Enter");
  const cart = page.getByRole("region", { name: "Giỏ hàng" });
  await expect(cart.getByRole("button", { name: "Đưa đủ" })).toBeEnabled();
  await expect(cart.getByText("12.345")).toHaveCount(0);
  await closeTill(page);
});

test("an ended login is named as such, and the cart stays", async ({ page, context }) => {
  await signIn(page, "aftercare-staff@example.test");
  const store = await closeTill(page);
  await page.request.post(`/api/admin/till/${store}`, { headers: headers(page), data: { opening_vnd: 0 } });
  await page.goto("/admin/counter");
  await page.getByLabel("Quét mã hoặc nhập tên hàng").fill(sku);
  await page.keyboard.press("Enter");
  const cart = page.getByRole("region", { name: "Giỏ hàng" });
  await cart.getByRole("button", { name: "Đưa đủ" }).click();
  await context.clearCookies();
  await cart.getByRole("button", { name: /^Kiểm tra/ }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Đã nhận tiền" }).click();
  await expect(cart.getByText("Phiên đăng nhập đã hết").first()).toBeVisible();
  await expect(cart.getByRole("combobox")).toHaveValue("1");
  await signIn(page, "aftercare-staff@example.test");
  await closeTill(page);
});

/** A signed-in clerk with an open shift on a slow computer, and a second item that is in stock. */
async function slowCounter(page: Page) {
  await signIn(page, "aftercare-staff@example.test");
  const store = await closeTill(page);
  await page.request.post(`/api/admin/till/${store}`, { headers: headers(page), data: { opening_vnd: 0 } });
  const items = await (await page.request.get(`/api/admin/counter/${store}/items?q=TORI`)).json() as { sku: string; available: number }[];
  const other = items.find((item) => item.available > 0 && item.sku !== sku)!.sku;
  await page.goto("/admin/counter");
  await expect(page.getByLabel("Quét mã hoặc nhập tên hàng")).toBeFocused();
  await (await page.context().newCDPSession(page)).send("Emulation.setCPUThrottlingRate", { rate: 6 });
  return other;
}

test("a scanner that stops for a moment inside a code still gives the whole code", async ({ page }) => {
  test.slow();
  await slowCounter(page);
  const scan = page.getByLabel("Quét mã hoặc nhập tên hàng");
  const cart = page.getByRole("region", { name: "Giỏ hàng" });
  const quantity = cart.getByRole("combobox");
  for (let count = 1; count <= 2; count++) {
    await scanCode(page, sku.toLowerCase(), 120);
    await expect(quantity).toHaveValue(String(count));
    await expect(scan).toHaveValue("");
  }
  // Short codes too, and outside the search field.
  const received = cart.getByLabel("Khách đưa (₫)");
  await received.fill("9000000");
  await received.focus();
  await scanCode(page, "96385074", 120);
  await expect(page.getByText("Không tìm thấy “96385074”. Thử tên hoặc mã hàng.")).toBeVisible();
  await expect(received).toHaveValue("9.000.000");
  await closeTill(page);
});

test("no scan is lost while earlier answers are out: the order stays, and what was not added is named", async ({ page }) => {
  test.slow();
  const other = await slowCounter(page);
  const scan = page.getByLabel("Quét mã hoặc nhập tên hàng");
  const cart = page.getByRole("region", { name: "Giỏ hàng" });
  const quantity = (code: string) => cart.getByLabel(`Số lượng ${code}`);
  const take = cart.getByRole("button", { name: /^Kiểm tra/ });
  const held: (() => void)[] = [];
  await page.route("**/api/admin/counter/*/items?*", async (route) => {
    const place = held.length;
    const released = new Promise<void>((resolve) => { held[place] = resolve; });
    const response = await route.fetch();
    await released;
    await route.fulfill({ response });
  });
  /** Answers one question and waits until the page has read it. */
  const answer = async (index: number) => {
    const read = page.waitForResponse("**/api/admin/counter/*/items?*").then((response) => response.finished());
    held[index]();
    await read;
  };

  // The same item twice, a code nobody knows, another item typed by hand, and Enter once more.
  await scanCode(page, sku);
  await scanCode(page, sku);
  await scanCode(page, "96385074");
  await scan.fill(other);
  await page.keyboard.press("Enter");
  await page.keyboard.press("Enter");
  await expect(scan).toHaveValue("");
  await expect.poll(() => held.length).toBe(4);
  // The last answer comes first.
  for (const index of [3, 2, 1, 0]) await answer(index);
  await expect(quantity(sku)).toHaveValue("2");
  await expect(quantity(other)).toHaveValue("1");
  await expect(cart.locator("li small")).toHaveText([new RegExp(`^${sku}`), new RegExp(`^${other}`)]);
  const missed = page.getByRole("alert").filter({ hasText: "“96385074” chưa được thêm" });
  await expect(missed).toBeVisible();

  // No payment while a scan has no answer yet: its item would leave the shop unpaid.
  await cart.getByRole("button", { name: "Đưa đủ" }).click();
  await take.click();
  await expect(page.getByRole("alertdialog")).toBeVisible();
  await scanCode(page, sku);
  await expect(page.getByRole("alertdialog")).toHaveCount(0);
  await expect(take).toBeDisabled();
  await expect.poll(() => held.length).toBe(5);
  await answer(4);
  await expect(quantity(sku)).toHaveValue("3");
  await cart.getByRole("button", { name: "Đưa đủ" }).click();
  await expect(take).toBeEnabled();

  // A lost answer holds back no other scan, and its message outlives the next good one.
  await page.unroute("**/api/admin/counter/*/items?*");
  await page.route("**/api/admin/counter/*/items?q=4006381333931", (route) => route.abort());
  await scanCode(page, "4006381333931");
  await scanCode(page, other);
  await expect(quantity(other)).toHaveValue("2");
  await expect(page.getByRole("alert").filter({ hasText: "Chưa tìm được “4006381333931”" })).toBeVisible();
  // The messages stay until the clerk has read them.
  await expect(missed).toBeVisible();
  await accessible(page, "counter-missed");
  await page.getByRole("button", { name: "Đã xem" }).click();
  await expect(missed).toHaveCount(0);
  await expect(scan).toBeFocused();
  await closeTill(page);
});

test("Marlin recall in counter search and after a scan", async ({ page }, info) => {
  await signIn(page, "aftercare-staff@example.test");
  const store = await closeTill(page);
  await page.request.post(`/api/admin/till/${store}`, { headers: headers(page), data: { opening_vnd: 0 } });
  await page.goto("/admin/counter");
  const scan = page.getByLabel(words.vi.scan);
  await scan.fill("Marlin");
  await scan.press("Enter");
  await expect(page.getByText(/Kiểm tra số sê-ri WTU/).first()).toBeVisible();
  await scan.fill("TORI-TREK-MARLIN-6-GEN-3-1");
  await scan.press("Enter");
  await expect(page.getByRole("region", { name: words.vi.cart }).getByText(/Kiểm tra số sê-ri WTU/)).toBeVisible();
  await page.screenshot({ path: info.outputPath("counter.png"), fullPage: true });
  await closeTill(page);
});
