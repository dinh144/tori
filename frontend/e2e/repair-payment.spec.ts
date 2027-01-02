import AxeBuilder from "@axe-core/playwright";
import { createHash } from "node:crypto";
import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";

// checkout-fixture.sql holds one finished repair of 335,000 ₫ per owner and browser size: unpaid, "old" from before repair payments.
const visitOf = (owner: "account" | "guest" | "old") => createHash("md5").update(`repair-${owner}-${test.info().project.name}`).digest("hex").replace(/(.{8})(.{4})(.{4})(.{4})(.{12})/, "$1-$2-$3-$4-$5");
const headers = (page: Page) => ({ Origin: new URL(page.url()).origin });

async function start(page: Page, locale: string) {
  await page.emulateMedia({ colorScheme: "light", reducedMotion: "reduce" });
  await page.goto("/");
  await page.evaluate((language) => localStorage.setItem("tori-locale", language), locale);
}

async function signIn(page: Page, email: string, locale: string) {
  await start(page, locale);
  const login = await page.request.post("/api/auth/login", { headers: headers(page), data: { email, password: "aftercare-fixture" } });
  expect(login.ok(), await login.text()).toBe(true);
}

/** Fits the screen and has no WCAG fault, light and dark; the pictures stay with the test. */
async function looks(page: Page, name: string) {
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), name).toBe(true);
    expect((await new AxeBuilder({ page }).analyze()).violations, name).toEqual([]);
    await page.screenshot({ path: test.info().outputPath(`${name}-${colorScheme}.png`), fullPage: true });
  }
  await page.emulateMedia({ colorScheme: "light", reducedMotion: "reduce" });
}

async function till(page: Page, open: boolean) {
  const [store] = await (await page.request.get("/api/admin/desk-stores")).json() as { id: number }[];
  const { shift } = await (await page.request.get(`/api/admin/till/${store.id}`)).json() as { shift: { id: string } | null };
  if (shift) expect((await page.request.post(`/api/admin/till/${store.id}/${shift.id}/close`, { headers: headers(page), data: { counted_vnd: 0 } })).ok()).toBe(true);
  if (open) expect((await page.request.post(`/api/admin/till/${store.id}`, { headers: headers(page), data: { opening_vnd: 0 } })).ok()).toBe(true);
}

test("staff take the cash of a finished repair once, an admin refunds it, and it is paid again", async ({ page, browser, baseURL }) => {
  test.setTimeout(150_000);
  const visit = visitOf("account");
  const newPage = async () => (await browser.newContext({ baseURL, serviceWorkers: "block", viewport: page.viewportSize() })).newPage();
  const customer = await newPage();
  await signIn(customer, `repair-${test.info().project.name}@example.test`, "vi");
  await customer.goto(`/workshop/bookings/${visit}`);
  await expect(customer.getByText("Còn phải trả: 335.000 ₫. Trả tiền mặt tại cửa hàng khi nhận xe.")).toBeVisible();
  await looks(customer, "customer-due");

  await signIn(page, "aftercare-staff@example.test", "vi");
  await till(page, false);
  await page.goto("/admin/workshop/assessments");
  await page.getByRole("radio", { name: "Đã kiểm tra" }).or(page.getByRole("tab", { name: "Đã kiểm tra" })).click();
  const row = page.getByRole("button", { name: new RegExp(`repair-${test.info().project.name}@example\\.test`) });
  await expect(row).toContainText("Chưa thu");
  // The words stay whole on a narrow screen.
  expect(await row.getByText("Chưa thu", { exact: true }).evaluate((label) => label.getClientRects().length)).toBe(1);
  expect((await row.getByText("Chưa thu", { exact: true }).boundingBox())!.height).toBeLessThan(30);
  await row.click();
  await expect(page.getByText("Chưa thu được tiền: cửa hàng chưa mở ca bán hàng.")).toBeVisible();
  await looks(page, "staff-no-shift");
  await till(page, true);
  await page.goto(`/admin/workshop/assessments?visit=${visit}`);

  // By keyboard: too little cash, then enough.
  const cash = page.getByLabel("Khách đưa (₫)");
  const take = page.getByRole("button", { name: "Thu tiền", exact: true });
  await cash.focus();
  await page.keyboard.type("300000");
  await expect(page.getByText("Còn thiếu 35.000 ₫")).toBeVisible();
  await expect(take).toBeDisabled();
  await looks(page, "staff-short");
  await cash.focus();
  await page.keyboard.press("ControlOrMeta+a");
  await page.keyboard.type("500000");
  await expect(page.getByText("Thối lại 165.000 ₫")).toBeVisible();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("button", { name: "Đưa đủ" })).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(take).toBeFocused();
  await page.keyboard.press("Enter");
  const question = page.getByRole("alertdialog", { name: "Đã nhận 500.000 ₫ tiền mặt?" });
  await expect(question).toContainText("Tổng 335.000 ₫, thối lại 165.000 ₫.");
  await looks(page, "staff-question");
  const sent: string[] = [];
  page.on("request", (request) => { if (request.method() === "POST" && request.url().endsWith("/payment")) sent.push(request.headers()["idempotency-key"]); });
  await question.getByRole("button", { name: "Thu tiền" }).dblclick();
  await expect(page.getByRole("heading", { name: "Đã thu tiền sửa xe" })).toBeFocused();
  await expect(page.getByText("Tiền thối lại 165.000 ₫")).toBeVisible();
  await page.getByRole("button", { name: "Về danh sách lịch hẹn" }).click();
  await expect(row).toContainText("Đã thu");
  await row.click();
  expect(sent).toHaveLength(1);
  await expect(page.getByText("Ghi nhầm? Hãy báo quản trị viên để hoàn tiền.")).toBeVisible();
  await looks(page, "staff-paid");

  await page.getByRole("link", { name: "In phiếu" }).click();
  await expect(page.getByRole("heading", { name: "Phiếu thu tiền sửa xe" })).toBeVisible();
  await looks(page, "receipt");
  await page.emulateMedia({ media: "print" });
  await page.screenshot({ path: test.info().outputPath("receipt-print.png"), fullPage: true });
  await page.emulateMedia({ media: "screen" });
  await page.getByRole("link", { name: "Mở đơn hàng" }).click();
  await expect(page.getByText("Phụ tùng: Má phanh đĩa Shimano B05S-RX · 185.000 ₫")).toBeVisible();
  await expect(page.getByText("Không có sản phẩm được phân công.")).toHaveCount(0);
  await looks(page, "staff-order");
  await page.getByRole("link", { name: "Xem lịch sửa xe" }).click();
  await expect(page.getByRole("heading", { name: "Thu tiền sửa xe" })).toBeVisible();

  await customer.reload();
  await expect(customer.getByText("Đã thanh toán 335.000 ₫ tiền mặt tại cửa hàng.")).toBeVisible();
  await looks(customer, "customer-paid");
  await customer.getByRole("link", { name: "Xem đơn sửa xe" }).click();
  await expect(customer.getByText("Công sửa: Thay má phanh và căn chỉnh phanh sau · 150.000 ₫")).toBeVisible();
  await looks(customer, "customer-order");
  await customer.getByRole("link", { name: "Xem lịch sửa xe" }).click();
  await expect(customer).toHaveURL(`/workshop/bookings/${visit}`);

  const admin = await newPage();
  await signIn(admin, "delivery-admin@example.test", "vi");
  await admin.goto(`/admin/workshop/assessments?visit=${visit}`);
  await admin.getByText("Ghi nhầm? Hoàn tiền").click();
  await looks(admin, "admin-refund");
  await admin.getByLabel("Lý do").fill("Ghi nhầm số tiền");
  await admin.getByRole("button", { name: "Hủy lần thu này" }).click();
  await expect(admin.getByText("Đã hủy lần thu này.")).toBeVisible();
  await looks(admin, "admin-refund-due");
  await admin.getByRole("link", { name: "Mở đơn hàng" }).click();
  await admin.getByRole("button", { name: /trả lại|hoàn/i }).first().click();
  const sure = admin.getByRole("alertdialog");
  await sure.getByRole("button").last().click();
  await expect(sure).toBeHidden();
  await expect.poll(async () => (await (await admin.request.get(`/api/admin/bookings/${visit}/quote`)).json()).payment).toBe("refunded");
  await looks(admin, "admin-order-refunded");

  await page.reload();
  await expect(page.getByText("Lần thu trước đã được hoàn tiền.")).toBeVisible();
  await looks(page, "staff-refunded");
  await page.getByRole("button", { name: "Đưa đủ" }).click();
  await take.click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Thu tiền" }).click();
  await expect(page.getByRole("heading", { name: "Đã thu tiền sửa xe" })).toBeFocused();
  await page.getByRole("button", { name: "Về danh sách lịch hẹn" }).click();
  await expect(row).toContainText("Đã thu");
  await till(page, false);
});

test("a guest sees what a finished repair costs and later that it is paid, in English", async ({ page, browser, baseURL }) => {
  test.setTimeout(90_000);
  const visit = visitOf("guest");
  await start(page, "en");
  await page.context().addCookies([{ name: "__Host-tori-guest", value: `repair-guest-${test.info().project.name}`, url: baseURL!.replace("http:", "https:"), httpOnly: true, secure: true }]);
  await page.goto(`/workshop/bookings/${visit}`);
  await expect(page.getByText(/Still to pay: ₫\s?335,000\. Pay in cash at the store when you collect the bike\./)).toBeVisible();
  await looks(page, "guest-due");

  const staff = await (await browser.newContext({ baseURL, serviceWorkers: "block", viewport: page.viewportSize() })).newPage();
  await signIn(staff, "aftercare-staff@example.test", "en");
  await till(staff, true);
  await staff.goto(`/admin/workshop/assessments?visit=${visit}`);
  await staff.getByLabel("Cash received (₫)").fill("100000");
  await expect(staff.getByText("Still missing")).toBeVisible();
  await looks(staff, "staff-short-en");
  await staff.getByRole("button", { name: "Exact cash" }).click();
  await staff.getByRole("button", { name: "Take payment" }).click();
  await staff.getByRole("alertdialog").getByRole("button", { name: "Take payment" }).click();
  await expect(staff.getByRole("heading", { name: "Repair payment recorded" })).toBeFocused();
  await looks(staff, "staff-paid-en");
  await staff.getByRole("link", { name: "Print receipt" }).click();
  await expect(staff.getByRole("heading", { name: "Repair receipt" })).toBeVisible();
  await looks(staff, "receipt-en");
  await staff.getByRole("link", { name: "Open the order" }).click();
  await expect(staff.getByRole("link", { name: "View the repair visit" })).toBeVisible();
  await looks(staff, "staff-order-en");
  await till(staff, false);

  await page.reload();
  await expect(page.getByText(/Paid ₫\s?335,000 in cash at the store\./)).toBeVisible();
  await expect(page.getByRole("link", { name: "View the repair order" })).toHaveCount(0);
  await looks(page, "guest-paid");
});

for (const [locale, title, sentence] of [
  ["vi", "Tiền sửa xe", "Lúc sửa xong xe này, Tori chưa ghi nhận việc thu tiền sửa xe."],
  ["en", "Repair payment", "When this repair was finished, Tori did not record repair payments yet."],
] as const) {
  test(`a repair from before repair payments shows no debt and takes no money, in ${locale}`, async ({ page, browser, baseURL }) => {
    test.setTimeout(90_000);
    const visit = visitOf("old");
    await start(page, locale);
    await page.context().addCookies([{ name: "__Host-tori-guest", value: `repair-old-${test.info().project.name}`, url: baseURL!.replace("http:", "https:"), httpOnly: true, secure: true }]);
    await page.goto(`/workshop/bookings/${visit}`);
    await expect(page.getByText(/Thay má phanh và căn chỉnh phanh sau/).first()).toBeVisible();
    await page.waitForLoadState("networkidle");
    await expect(page.getByText(/Còn phải trả|Đã thanh toán|Still to pay|Paid ₫/)).toHaveCount(0);
    await looks(page, `customer-old-${locale}`);

    const staff = await (await browser.newContext({ baseURL, serviceWorkers: "block", viewport: page.viewportSize() })).newPage();
    await signIn(staff, "aftercare-staff@example.test", locale);
    await staff.goto(`/admin/workshop/assessments?visit=${visit}`);
    await expect(staff.getByRole("heading", { name: title, exact: true })).toBeVisible();
    await expect(staff.getByText(sentence)).toHaveCount(1);
    await staff.waitForLoadState("networkidle");
    await expect(staff.getByRole("button", { name: /Thu tiền|Take payment/ })).toHaveCount(0);
    await staff.getByRole("button", { name: locale === "vi" ? "Về danh sách lịch hẹn" : "Back to visits" }).click();
    const row = staff.getByRole("button", { name: new RegExp(`khach-cu-${test.info().project.name}@example\\.test`) });
    await expect(row).toBeVisible();
    await expect(row).not.toContainText(/Chưa thu|Đã thu|Not paid|· Paid/);
    await row.click();
    await looks(staff, `staff-old-${locale}`);
  });
}
