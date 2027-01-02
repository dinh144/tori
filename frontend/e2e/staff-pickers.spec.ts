import { expect, test, type Page, type TestInfo } from "@playwright/test";

const orderId = "fc9aa5b0-6da9-4daf-8a83-56dace17bf45";
const order = { id: orderId, state: "kept", currency: "VND", payment_reviews: [], operator_store_id: null, shipments: [], transfers: [], units: [], pickup: null, returns: [] };
const stores = [{ id: 1, name_vi: "Hà Nội", name_en: "Hanoi" }, { id: 2, name_vi: "Đà Nẵng", name_en: "Da Nang" }];

async function desk(page: Page, locale: string, answers: Record<string, unknown>) {
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  const all: Record<string, unknown> = { "/api/me": { email: "admin@example.test", role: "admin" }, "/api/admin/desk-stores": stores, "/api/admin/warranty-requests": [], [`/api/admin/orders/${orderId}`]: order, [`/api/admin/orders/${orderId}/warranty`]: [], ...answers };
  await page.route((url) => url.pathname in all, (route) => route.fulfill({ json: all[new URL(route.request().url()).pathname] }));
}

async function look(page: Page, info: TestInfo, name: string) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
  await page.waitForTimeout(300);
  await page.screenshot({ path: info.outputPath(`${name}.png`) });
}

for (const locale of ["vi", "en"]) {
  const vi = locale === "vi";
  test(`a part of a repair quote is picked from the shelf in ${locale}`, async ({ page }, info) => {
    const visit = { id: "0a1b2c3d-6da9-4daf-8a83-56dace17bf45", name: "Kiểm tra", store_id: 1, service_code: "repair-assessment", revision: 1, state: "completed", starts_at: "2030-01-03T03:00:00Z", ends_at: "2030-01-03T03:30:00Z", contact: "0901234567" };
    const chain = { variant_id: 41, sku: "KMC-X11", name: vi ? "Xích KMC" : "KMC chain", options: {}, lot: "L7", available: 3, fit_evidence_id: 9, fits: "TORI-CITY-M" };
    await page.emulateMedia({ colorScheme: vi ? "light" : "dark" });
    await desk(page, locale, { "/api/admin/workshop/assessments": [visit] });
    const searches: string[] = [];
    await page.route("**/api/admin/repair-parts/**", (route) => {
      const url = new URL(route.request().url());
      searches.push(`${url.pathname}?${url.searchParams.get("q")}`);
      return route.fulfill({ json: "kmc".startsWith(url.searchParams.get("q")!) ? [chain] : [] });
    });
    let sent: { lines: unknown[] } | undefined;
    await page.route(`**/api/admin/bookings/${visit.id}/*`, (route) => {
      if (route.request().method() === "POST") sent = route.request().postDataJSON();
      return route.fulfill({ json: null });
    });
    await page.goto("/admin/workshop/assessments");
    await page.getByRole("button", { name: /0a1b2c3d|0901234567/ }).click();
    await page.getByRole("button", { name: vi ? "Thêm phụ tùng" : "Add part" }).click();
    const picker = page.getByRole("combobox", { name: vi ? "Tìm phụ tùng tại cửa hàng này" : "Find a part in this store" });
    await picker.fill("zzz");
    await expect(page.getByText(vi ? "Không có phụ tùng còn hàng nào khớp." : "No part in stock matches.")).toBeVisible();
    await picker.fill("kmc");
    await expect(page.getByRole("option", { name: /KMC-X11.*L7.*TORI-CITY-M/ })).toBeVisible();
    await expect(page.getByRole("option", { name: /KMC-X11/ })).toBeInViewport({ ratio: 1 });
    await look(page, info, "part-open");
    await picker.press("ArrowDown");
    await picker.press("Enter");
    const variant = page.getByLabel(vi ? "Mã biến thể chính xác" : "Exact variant ID");
    await expect(variant).toHaveValue("41");
    await expect(page.getByRole("status").filter({ hasText: "KMC-X11" })).toBeVisible();
    await expect(picker).toHaveValue("");
    await look(page, info, "part-picked");
    expect(searches).toContain("/api/admin/repair-parts/1?kmc");
    await page.getByLabel(vi ? "Lý do cho phạm vi" : "Reason for scope").fill("Chain");
    await page.getByRole("button", { name: vi ? "Gửi phiên bản mới" : "Send new version" }).click();
    await expect.poll(() => sent?.lines).toEqual([{ kind: "part", description: chain.name, amount_vnd: 0, minutes: 0, part: { variant_id: 41, lot: "L7", quantity: 1 }, fit_evidence_id: 9 }]);
    // A typed code still works, and then the picked name no longer stands beside it.
    await variant.fill("42");
    await expect(page.getByRole("status").filter({ hasText: "KMC-X11" })).toHaveCount(0);
  });

  test(`a repair quote keeps what was typed when the part search is gone after a release in ${locale}`, async ({ page }) => {
    const visit = { id: "0a1b2c3d-6da9-4daf-8a83-56dace17bf45", name: "Kiểm tra", store_id: 1, service_code: "repair-assessment", revision: 1, state: "completed", starts_at: "2030-01-03T03:00:00Z", ends_at: "2030-01-03T03:30:00Z", contact: "0901234567" };
    await desk(page, locale, { "/api/admin/workshop/assessments": [visit] });
    await page.route("**/assets/desk-picker-*.js", (route) => route.fulfill({ status: 404, body: "" }));
    let sent: { lines: unknown[] } | undefined;
    await page.route(`**/api/admin/bookings/${visit.id}/*`, (route) => {
      if (route.request().method() === "POST") sent = route.request().postDataJSON();
      return route.fulfill({ json: null });
    });
    await page.goto("/admin/workshop/assessments");
    await page.getByRole("button", { name: /0a1b2c3d|0901234567/ }).click();
    const reason = page.getByLabel(vi ? "Lý do cho phạm vi" : "Reason for scope");
    await reason.fill("Worn chain");
    await page.getByRole("button", { name: vi ? "Thêm phụ tùng" : "Add part" }).click();
    await expect(page.getByRole("alert").filter({ hasText: vi ? "Không tải được ô tìm kiếm. Hãy nhập mã bên dưới." : "The search could not load. Type the code below." })).toBeVisible();
    await expect(reason).toHaveValue("Worn chain");
    await page.getByLabel(vi ? "Mã biến thể chính xác" : "Exact variant ID").fill("41");
    await page.getByLabel(vi ? "Lô hàng" : "Stock lot").fill("L7");
    await page.getByLabel(vi ? "Mô tả" : "Description").fill("Chain");
    await page.getByRole("button", { name: vi ? "Gửi phiên bản mới" : "Send new version" }).click();
    await expect.poll(() => sent?.lines).toMatchObject([{ kind: "part", description: "Chain", part: { variant_id: 41, lot: "L7", quantity: 1 } }]);
  });

  test(`a full part list asks for more letters in ${locale}`, async ({ page }, info) => {
    const visit = { id: "0a1b2c3d-6da9-4daf-8a83-56dace17bf45", name: "Kiểm tra", store_id: 1, service_code: "repair-assessment", revision: 1, state: "completed", starts_at: "2030-01-03T03:00:00Z", ends_at: "2030-01-03T03:30:00Z", contact: "0901234567" };
    const part = (at: number) => ({ variant_id: at, sku: `CHAIN-${at}`, name: "Chain", options: {}, lot: "L7", available: 3, fit_evidence_id: null, fits: null });
    await desk(page, locale, { "/api/admin/workshop/assessments": [visit] });
    await page.route("**/api/admin/repair-parts/**", (route) => route.fulfill({ json: Array.from({ length: new URL(route.request().url()).searchParams.get("q") ? 19 : 20 }, (_, at) => part(at + 1)) }));
    await page.route(`**/api/admin/bookings/${visit.id}/*`, (route) => route.fulfill({ json: null }));
    await page.goto("/admin/workshop/assessments");
    await page.getByRole("button", { name: /0a1b2c3d|0901234567/ }).click();
    await page.getByRole("button", { name: vi ? "Thêm phụ tùng" : "Add part" }).click();
    const picker = page.getByRole("combobox", { name: vi ? "Tìm phụ tùng tại cửa hàng này" : "Find a part in this store" });
    await picker.press("ArrowDown");
    const more = page.getByText(vi ? "Chỉ hiện 20 kết quả đầu. Gõ thêm để thu hẹp." : "Only the first 20 are shown. Type more to narrow.");
    await expect(more).toBeInViewport({ ratio: 1 });
    await look(page, info, "part-full");
    await picker.fill("ch");
    await expect(page.getByRole("option")).toHaveCount(19);
    await expect(more).toHaveCount(0);
  });

  test(`the handover card finds the completed booking of a unit in ${locale}`, async ({ page }, info) => {
    const unit = (id: string, size: string | null) => ({ id, name: "Tori", sku: size ? "BIKE" : "BELL", size, finish: null, disposition: "active", shipment_id: null, transfer_id: null, pickup_store_id: 1, last_event_id: 0, owned_bike: null, can_hand_over: true });
    const bike = unit("11111111-6da9-4daf-8a83-56dace17bf45", "M");
    const visit = { id: "0a1b2c3d-6da9-4daf-8a83-56dace17bf45", name_vi: "Lắp xe", name_en: "Bike build", starts_at: "2030-01-03T03:00:00Z", customer_name: "Nguyễn Ánh" };
    const pickup = { slot_id: 1, store_id: 1, day: "2030-01-03", starts_at: "2030-01-03T03:00:00Z", state: "collected" };
    await page.emulateMedia({ colorScheme: vi ? "light" : "dark" });
    await desk(page, locale, { [`/api/admin/orders/${orderId}`]: { ...order, units: [bike], pickup }, [`/api/admin/units/${bike.id}/completed-visits`]: [visit] });
    let sent: { booking_id?: string; unit_id?: string } = {};
    await page.route("**/handover", (route) => { sent = route.request().postDataJSON(); return route.fulfill({ status: 409, json: { detail: { code: "handover_changed" } } }); });
    await page.goto(`/admin/orders/${orderId}`);
    await page.getByLabel(vi ? "Thực tế bàn giao" : "Actual work").selectOption("service");
    const picker = page.getByRole("combobox", { name: vi ? "Tìm lịch đã hoàn tất của sản phẩm này" : "Find a completed booking of this unit" });
    await picker.fill(vi ? "lap" : "build");
    await expect(page.getByRole("option", { name: /Nguyễn Ánh · 0a1b2c3d/ })).toBeVisible();
    await look(page, info, "booking-open");
    await picker.press("ArrowDown");
    await picker.press("Enter");
    await expect(page.getByLabel(vi ? "Mã lịch đã hoàn tất" : "Completed booking ID")).toHaveValue(visit.id);
    await look(page, info, "booking-picked");
    await page.getByRole("button", { name: vi ? "Ghi nhận bàn giao" : "Record handover" }).click();
    await expect.poll(() => [sent.booking_id, sent.unit_id]).toEqual([visit.id, bike.id]);
  });

  test(`open returns are listed and lead to the order and back in ${locale}`, async ({ page }, info) => {
    const row = { id: "0a1b2c3d-6da9-4daf-8a83-56dace17bf45", order_id: orderId, customer_name: "Nguyễn Ánh", name: "Tori Helmet", sku: "HELMET-M", status: "requested", exchange: true, requested_at: "2030-01-03T03:00:00Z", store_id: 2 };
    await page.emulateMedia({ colorScheme: vi ? "light" : "dark" });
    await desk(page, locale, { "/api/admin/returns": [row, { ...row, id: "1", exchange: false, customer_name: null, status: "approved" }] });
    await page.goto("/admin/returns");
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(vi ? "Trả và đổi hàng" : "Returns and exchanges");
    const first = page.getByRole("article").filter({ hasText: "Nguyễn Ánh" });
    await expect(first).toContainText(vi ? "Đổi hàng · Đã yêu cầu" : "Exchange · requested");
    await expect(first).toContainText(vi ? "Đà Nẵng" : "Da Nang");
    await expect(first).toContainText("Tori Helmet");
    await expect(first).not.toContainText(orderId);
    await expect(page.locator("footer.site-footer")).toHaveCount(0);
    await look(page, info, "returns");
    await first.getByRole("link", { name: vi ? "Mở đơn hàng FC9AA5B0" : "Open order FC9AA5B0" }).press("Enter");
    await expect(page).toHaveURL(new RegExp(`/admin/orders/${orderId}`));
    await expect(page.getByRole("main")).not.toContainText(orderId);
    await page.getByRole("main").locator('a[href="/admin/returns"]').first().click();
    await expect(first).toBeVisible();
    // A store sees only its own returns, so its name says nothing there.
    await page.route("**/api/admin/desk-stores", (route) => route.fulfill({ json: [stores[1]] }));
    await page.reload();
    await expect(first).toBeVisible();
    await expect(first).not.toContainText(vi ? "Đà Nẵng" : "Da Nang");
  });

  test(`a support thread names the customer and links the order in ${locale}`, async ({ page }, info) => {
    const thread = { id: "a12345", assigned: false, closed: false, position: 1, created_at: "2026-12-17T00:00:00Z", customer_name: "Nguyễn Ánh", order_id: orderId, newest_order: true };
    const inbox = { role: "admin", order_id: null, open: true, next_open: null, threads: [thread, { ...thread, id: "b12345", position: 2, customer_name: null, order_id: null, newest_order: false }, { ...thread, id: "c12345", position: 3, customer_name: "Khách lẻ", newest_order: false }] };
    await page.emulateMedia({ colorScheme: vi ? "light" : "dark" });
    await desk(page, locale, { "/api/support/threads": inbox, "/api/support/hours": { revision: 0, week: Array(7).fill(null), holidays: {} } });
    await page.goto("/admin/support");
    await page.getByRole("button", { name: /Nguyễn Ánh/ }).press("Enter");
    const link = page.getByRole("main").getByRole("link", { name: /FC9AA5B0/ });
    await expect(link).toHaveAttribute("href", `/admin/orders/${orderId}`);
    await expect(link).toHaveText(new RegExp(vi ? "^Đơn mới nhất [0-9A-F]" : "^Latest order [0-9A-F]"));
    await expect(page.getByRole("button", { name: vi ? "Tiếp nhận" : "Claim chat" })).toHaveCSS("height", /^(3|4)\d/);
    await look(page, info, "support");
    const back = page.getByRole("button", { name: vi ? "Về hàng chờ" : "Back to queue" });
    if (info.project.name === "phone") await back.click();
    await page.getByRole("button", { name: /b12345/ }).click();
    await expect(link).toHaveCount(0);
    if (info.project.name === "phone") await back.click();
    await page.getByRole("button", { name: /Khách lẻ/ }).click();
    await expect(link).toHaveText(new RegExp(vi ? "^Đơn hàng [0-9A-F]" : "^Order [0-9A-F]"));
    inbox.role = "staff";
    if (info.project.name === "phone") await back.click();
    await page.getByRole("button", { name: /Nguyễn Ánh/ }).click();
    await expect(link).toHaveText(new RegExp(vi ? "^Đơn mới nhất tại cửa hàng của bạn [0-9A-F]" : "^Latest order at your store [0-9A-F]"));
  });
}
