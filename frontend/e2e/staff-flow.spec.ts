import { expect, test, type Page } from "@playwright/test";

const orderId = "fc9aa5b0-6da9-4daf-8a83-56dace17bf45";
const code = "FC9AA5B0";
const order = { id: orderId, state: "kept", currency: "VND", payment_reviews: [], operator_store_id: null, shipments: [], transfers: [], units: [], pickup: null, returns: [] };
const stores = [{ id: 1, name_vi: "Hà Nội", name_en: "Hanoi" }, { id: 2, name_vi: "Đà Nẵng", name_en: "Da Nang" }];

async function desk(page: Page, locale: string, answers: Record<string, unknown>) {
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  const all: Record<string, unknown> = { "/api/me": { email: "admin@example.test", role: "admin" }, "/api/admin/desk-stores": stores, "/api/admin/warranty-requests": [], [`/api/admin/orders/${orderId}`]: order, [`/api/admin/orders/${orderId}/warranty`]: [], ...answers };
  await page.route((url) => url.pathname in all, (route) => route.fulfill({ json: all[new URL(route.request().url()).pathname] }));
}

for (const locale of ["vi", "en"]) {
  const vi = locale === "vi";

  test(`a collected card order shows the payment and handover in ${locale}`, async ({ page }) => {
    const scheduled = "2030-01-03T02:00:00Z";
    const collected = "2030-01-03T03:00:00Z";
    await page.setViewportSize({ width: vi ? 390 : 1440, height: vi ? 844 : 900 });
    await page.emulateMedia({ colorScheme: vi ? "light" : "dark", reducedMotion: "reduce" });
    await desk(page, locale, {
      "/api/stores": stores,
      [`/api/admin/orders/${orderId}`]: {
        ...order, total_minor: 6500125, payment_method: "card", payment_status: "paid", amount_due_minor: 0,
        customer_phone: "0901234567", customer_email: "buyer@example.test",
        pickup: { store_id: 2, state: "collected", starts_at: scheduled, collected_at: collected },
      },
    });
    await page.goto(`/admin/orders/${orderId}`);
    const main = page.getByRole("main");
    await expect(main.getByRole("status").filter({ hasText: vi ? "Đã nhận hàng" : "collected" })).toHaveCount(1);
    await expect(main.getByText(vi ? "Đã xác nhận" : "confirmed", { exact: true })).toHaveCount(0);
    await expect(main.getByRole("heading", { name: vi ? "Thanh toán" : "Payment", exact: true })).toBeVisible();
    await expect(main.getByText(vi ? "6.500.125 ₫" : "₫6,500,125", { exact: true })).toBeVisible();
    await expect(main.getByText(vi ? "Thẻ" : "Card", { exact: true })).toBeVisible();
    await expect(main.getByText(vi ? "Đã thanh toán" : "Paid", { exact: true })).toBeVisible();
    await expect(main.getByText(vi ? "0 ₫" : "₫0", { exact: true })).toBeVisible();
    await expect(main.getByText("buyer@example.test", { exact: true })).toBeVisible();
    await expect(main.getByText("0901234567", { exact: true })).toBeVisible();
    await expect(main.locator(`time[datetime="${scheduled}"]`)).toBeVisible();
    await expect(main.locator(`time[datetime="${collected}"]`)).toBeVisible();
    await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(vi ? 390 : 1440);
  });

  for (const answer of ["slow", "failed"]) test(`a ${answer} warranty request leaves the order search and list in ${locale}`, async ({ page }) => {
    await desk(page, locale, { "/api/admin/orders": [{ id: orderId, state: "kept", currency: "VND", payment_reviews: [] }] });
    let release = () => {};
    const held = new Promise<void>((resolve) => { release = resolve; });
    await page.route("**/api/admin/warranty-requests", async (route) => {
      if (answer === "failed") return route.fulfill({ status: 503, json: {} });
      await held;
      return route.fulfill({ json: [{ id: "w1", order_id: orderId, name: "Escape", status: "requested", requested_at: "2030-01-02T03:00:00Z" }] });
    });
    await page.goto("/admin/orders");
    const row = page.getByRole("link", { name: code });
    await expect(row).toBeInViewport();
    const note = page.getByRole("main").getByRole("status");
    await expect(note).toHaveText(answer === "failed" ? vi ? "Không tải được yêu cầu bảo hành." : "Could not load the warranty requests." : vi ? "Đang tải yêu cầu bảo hành…" : "Loading the warranty requests…");
    const search = page.getByRole("searchbox");
    await search.fill("0901");
    if (answer === "failed") return;
    // The late answer moves nothing under the reader's finger and keeps what was typed.
    const place = await row.boundingBox();
    release();
    await expect(page.getByRole("link", { name: "Escape" })).toBeVisible();
    expect(await row.boundingBox()).toEqual(place);
    const requests = note.getByRole("link", { name: vi ? "Bảo hành đang mở · 1" : "Open warranty requests · 1" });
    await expect(requests).toHaveAttribute("href", "#open-warranty");
    await expect(search).toHaveValue("0901");
    await requests.press("Enter");
    await expect(page.locator("#open-warranty")).toBeInViewport();
  });

  test(`an order leads back to the search, the filter and the page it was opened from in ${locale}`, async ({ page }) => {
    const asked: string[] = [];
    await desk(page, locale, {});
    await page.route((url) => url.pathname === "/api/admin/orders", (route) => {
      asked.push(new URL(route.request().url()).search);
      return route.fulfill({ json: Array.from({ length: 25 }, (_, index) => ({ id: index ? `${index + 10}${orderId.slice(2)}` : orderId, state: "kept", currency: "VND", payment_reviews: [] })) });
    });
    await page.goto("/admin/orders");
    const search = page.getByRole("searchbox");
    const status = page.getByLabel(vi ? "Trạng thái" : "Status");
    await search.fill("0901");
    await search.press("Enter");
    const toggle = page.getByRole("button", { name: vi ? /^Bộ lọc/ : /^Filters/ });
    if (await toggle.isVisible()) {
      await expect(status).toBeHidden();
      await toggle.press("Enter");
      await expect(toggle).toHaveAttribute("aria-expanded", "true");
    }
    await status.selectOption("kept");
    await page.getByRole("button", { name: vi ? "Trang sau" : "Next page" }).click();
    await expect.poll(() => asked.at(-1)).toBe("?offset=25&q=0901&state=kept");
    await page.getByRole("link", { name: code }).click();
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(`${vi ? "Chi tiết đơn hàng" : "Order details"} ${code}`);
    await page.getByRole("link", { name: vi ? "← Đơn hàng" : "← Orders" }).click();
    await expect(status).toHaveValue("kept");
    await expect(search).toHaveValue("0901");
    await expect.poll(() => asked.at(-1)).toBe("?offset=25&q=0901&state=kept");
    await expect(page.getByRole("button", { name: vi ? "Trang trước" : "Previous page" })).toBeEnabled();
    await page.getByRole("link", { name: code }).click();
    await expect(status).toHaveCount(0);
    await page.goBack();
    if (await toggle.isVisible() && await toggle.getAttribute("aria-expanded") === "false") await toggle.click();
    await expect(status).toHaveValue("kept");
    // A new filter starts at the first page again.
    await status.selectOption("closed");
    await expect.poll(() => asked.at(-1)).toBe("?offset=0&q=0901&state=closed");
  });

  test(`a trade-in quote and a warranty answer say beside the button what happened in ${locale}`, async ({ page }) => {
    const bike = { id: "t1", store_id: 1, bike: "Old bike", condition: "Scratched", status: "requested", credit_vnd: null, note: null, order_id: null, requested_at: "2030-01-01T03:00:00Z", revision: 1, photo_ids: [], usable: false, customer_email: "a@example.test" };
    const unit = { unit_id: "u1", name: "Escape", sku: "E-1", size: "M", ordinal: 1, serial: "S-1", can_record_serial: false, delivered_at: "2030-01-01T03:00:00Z", terms: [], can_request: false, next_steps: ["accepted", "refused"], requests: [{ id: "w1", status: "requested", description: "Brake noise", requested_at: "2030-01-02T03:00:00Z", note: null }] };
    let refuse = true;
    await desk(page, locale, { "/api/admin/trade-ins": Array.from({ length: 6 }, (_, index) => ({ ...bike, id: `t${index}` })), [`/api/admin/orders/${orderId}/warranty`]: [unit] });
    await page.route(/\/(trade-ins\/t5\/quote|warranty-requests\/w1)$/, (route) => refuse
      ? route.fulfill({ status: 409, json: { detail: { code: route.request().url().endsWith("quote") ? "trade_in_credit_required" : "reason_required" } } })
      : route.fulfill({ json: { ...bike, status: "quoted", credit_vnd: 1, proposed_vnd: null } }));
    const done = page.getByRole("main").getByRole("status").filter({ hasText: vi ? "Đã lưu." : "Saved." });
    await page.goto("/admin/trade-ins");
    const last = page.getByRole("article").nth(5);
    const quote = last.getByRole("button", { name: vi ? "Gửi báo giá" : "Send quote" });
    await quote.click();
    await expect(last.getByRole("alert")).toHaveText(vi ? "Hãy nhập số tiền thu cũ." : "Enter the credit amount.");
    await expect(last.getByRole("alert")).toBeInViewport();
    refuse = false;
    await quote.click();
    await expect(done).toBeFocused();
    refuse = true;
    await page.goto(`/admin/orders/${orderId}`);
    const answer = page.locator("form").filter({ has: page.getByRole("button", { name: vi ? "Từ chối" : "Refuse" }) });
    await answer.getByRole("button", { name: vi ? "Từ chối" : "Refuse" }).click();
    await expect(answer.getByRole("alert")).toHaveText(vi ? "Hãy ghi lý do để khách biết." : "Write the reason for the customer.");
    refuse = false;
    await answer.getByRole("button", { name: vi ? "Từ chối" : "Refuse" }).click();
    await expect(done).toBeFocused();
  });

  test(`the list of visits names the contact and an open warranty request opens at the request in ${locale}`, async ({ page }) => {
    const visit = { id: "0a1b2c3d-6da9-4daf-8a83-56dace17bf45", name: "Kiểm tra", name_en: "Assessment", name_vi: "Kiểm tra", store_id: 1, service_code: "repair-assessment", revision: 1, state: "booked", starts_at: "2030-01-03T03:00:00Z", ends_at: "2030-01-03T03:30:00Z" };
    const unit = { unit_id: "u1", name: "Escape", sku: "E-1", size: "M", ordinal: 1, serial: "S-1", can_record_serial: false, delivered_at: "2030-01-01T03:00:00Z", terms: [], can_request: false, next_steps: ["accepted"], requests: [{ id: "w1", status: "requested", description: "Brake noise", requested_at: "2030-01-02T03:00:00Z", note: null }] };
    await desk(page, locale, {
      "/api/admin/workshop/assessments": [{ ...visit, contact: "0901234567" }, { ...visit, id: "1a1b2c3d-6da9-4daf-8a83-56dace17bf45", contact: null }],
      "/api/admin/orders": [], "/api/admin/warranty-requests": [{ id: "w1", order_id: orderId, name: "Escape", status: "requested", requested_at: "2030-01-02T03:00:00Z" }],
      [`/api/admin/orders/${orderId}/warranty`]: [unit],
      [`/api/admin/orders/${orderId}`]: { ...order, units: Array.from({ length: 40 }, (_, index) => ({ id: `u${index}`, last_event_id: 0, owned_bike: null, name: "Bell", sku: `B-${index}`, size: null, finish: null, disposition: "active", shipment_id: null })) },
    });
    await page.goto("/admin/workshop/assessments");
    await expect(page.getByRole("button", { name: /0901234567/ })).toBeVisible();
    // Without a contact the number of the booking still tells two visits apart.
    await expect(page.getByRole("button", { name: /1a1b2c3d/ })).toBeVisible();
    await page.goto("/admin/orders");
    await page.getByRole("link", { name: "Escape" }).click();
    const request = page.getByRole("heading", { name: vi ? /^Yêu cầu bảo hành/ : /^Warranty request/ });
    await expect(request).toBeInViewport();
    await expect(request).toBeFocused();
  });

  test(`the order says why a step was refused in ${locale}`, async ({ page }) => {
    let code = "goods_needed_by_booking";
    await desk(page, locale, { [`/api/admin/orders/${orderId}`]: { ...order, pickup: { store_id: 1, starts_at: "2030-01-03T01:00:00Z", state: "booked" } } });
    await page.route("**/collect", (route) => route.fulfill({ status: 409, json: { detail: { code } } }));
    await page.goto(`/admin/orders/${orderId}`);
    const collect = page.getByRole("button", { name: vi ? "Xác nhận đã nhận hàng" : "Mark collected" });
    for (const [next, text] of [
      ["goods_needed_by_booking", vi ? "Lịch hẹn xưởng còn cần món hàng trong đơn này. Hãy hoàn tất lịch hẹn trước." : "A workshop booking still needs an item of this order. Finish the booking first."],
      ["order_changed", vi ? "Bước này đã được ghi nhận hoặc không còn làm được. Hãy tải lại đơn để xem trạng thái mới." : "This step was already recorded or is no longer possible. Reload the order to see its new state."],
      ["order_refunded", vi ? "Đơn này đã được hoàn tiền. Đừng giao hàng." : "This order was refunded. Do not hand over the items."],
      ["something_new", vi ? "Không thể xác nhận thay đổi. Hãy tải lại đơn." : "Could not confirm the change. Reload the order."],
    ]) {
      code = next;
      await collect.click();
      await page.getByRole("alertdialog").getByRole("button", { name: vi ? "Xác nhận đã nhận hàng" : "Mark collected" }).click();
      await expect(page.getByRole("alert").filter({ hasText: text })).toBeVisible();
    }
  });

  test(`handing an order over asks once and names the order in ${locale}`, async ({ page }) => {
    await desk(page, locale, { [`/api/admin/orders/${orderId}`]: { ...order, pickup: { store_id: 1, starts_at: "2030-01-03T01:00:00Z", state: "booked" } } });
    let sent = 0;
    await page.route("**/collect", (route) => { sent++; return route.fulfill({ json: {} }); });
    await page.goto(`/admin/orders/${orderId}`);
    const collect = page.getByRole("button", { name: vi ? "Xác nhận đã nhận hàng" : "Mark collected" });
    await collect.click();
    const question = page.getByRole("alertdialog");
    await expect(question).toContainText(`${vi ? "Đơn" : "Order"} ${orderId.slice(0, 8).toUpperCase()} `);
    await expect(question).toContainText(vi ? "thời hạn bảo hành bắt đầu tính. Không thể hoàn tác." : "its warranty starts. This cannot be undone.");
    await question.getByRole("button", { name: vi ? "Hủy" : "Cancel" }).click();
    await expect(question).toHaveCount(0);
    expect(sent).toBe(0);
    await collect.click();
    await question.getByRole("button", { name: vi ? "Xác nhận đã nhận hàng" : "Mark collected" }).click();
    await expect.poll(() => sent).toBe(1);
  });

  test(`the repair quote says what the customer still needs to approve it in ${locale}`, async ({ page }) => {
    const visit = { id: "0a1b2c3d-6da9-4daf-8a83-56dace17bf45", name: "Kiểm tra", store_id: 1, service_code: "repair-assessment", revision: 1, state: "completed", starts_at: "2030-01-03T03:00:00Z", ends_at: "2030-01-03T03:30:00Z", contact: "0901234567" };
    await desk(page, locale, { "/api/admin/workshop/assessments": [visit] });
    let sent = 0;
    await page.route(`**/api/admin/bookings/${visit.id}/*`, (route) => {
      if (route.request().method() === "POST") sent++;
      return route.request().method() === "POST" ? route.fulfill({ status: 422, json: { detail: [] } }) : route.fulfill({ json: null });
    });
    await page.goto("/admin/workshop/assessments");
    await page.getByRole("button", { name: /0a1b2c3d|0901234567/ }).click();
    const send = page.getByRole("button", { name: vi ? "Gửi phiên bản mới" : "Send new version" });
    const missing = page.getByText(vi ? "Khách chưa duyệt được phiên bản này. Còn thiếu:" : "The customer cannot approve this version yet. Missing:");
    await expect(missing).toContainText(vi ? "giờ bắt đầu sửa, công việc hoặc phụ tùng" : "a start time, labour or a part");
    await page.getByLabel(vi ? "Lý do cho phạm vi" : "Reason for scope").fill("Chain");
    await page.getByLabel(vi ? "Giờ bắt đầu sửa" : "Proposed repair start").fill("2030-01-04T09:00");
    await page.getByRole("button", { name: vi ? "Thêm công sửa" : "Add labour" }).click();
    await expect(missing).toHaveCount(0);
    // A line without words is stopped here and never becomes a version the customer reads.
    await send.click();
    await expect(page.getByLabel(vi ? "Mô tả" : "Description")).toBeFocused();
    expect(sent).toBe(0);
    await page.getByLabel(vi ? "Mô tả" : "Description").fill("Fit a chain");
    await send.click();
    const refusal = page.getByRole("alert").filter({ hasText: vi ? "Hãy kiểm tra số tiền, số phút, phụ tùng và giờ bắt đầu trong báo giá rồi gửi lại." : "Check the amounts, minutes, parts and start time of the quote, then send it again." });
    await expect(refusal).toBeInViewport();
  });

  test(`the pickup queue, the pickup calendar and the order name the customer in ${locale}`, async ({ page }) => {
    const name = "Trần Thị Bình";
    await desk(page, locale, {
      "/api/admin/pickup-queue/2": { day: "2030-01-03", items: [{ order_id: orderId, customer_name: name, step: "collect", state: "booked", due_at: "2030-01-03T01:00:00Z", sku: "E-1", quantity: 1, unpaid_vnd: null, pay_by: null }] },
      "/api/admin/pickup-queue/1": { day: "2030-01-03", items: [] },
      [`/api/admin/orders/${orderId}`]: { ...order, customer_name: name },
    });
    await page.route(/\/api\/admin\/pickup-calendar\/\d\/[\d-]+/, (route) => route.fulfill({ json: [{ id: 1, starts_at: "2030-01-03T01:00:00Z", ends_at: "2030-01-03T02:00:00Z", capacity: 1, closed: false, revision: 1, appointments: [{ order_id: orderId, customer_name: name, state: "booked" }] }] }));
    const store = page.getByRole("combobox", { name: vi ? "Cửa hàng" : "Store" });
    await page.goto("/admin/pickup-queue");
    await store.selectOption("2");
    await expect(page.getByText(name)).toBeVisible();
    await page.getByRole("link", { name: new RegExp(code) }).click();
    await expect(page.getByText(name)).toBeVisible();
    await page.getByRole("link", { name: vi ? "← Hàng chờ nhận tại cửa hàng" : "← Pickup queue" }).click();
    await expect(store).toHaveValue("2");
    await page.goto("/admin/pickup-calendar");
    await page.getByLabel(vi ? "Ngày (giờ Việt Nam)" : "Date (Vietnam time)").fill("2030-01-03");
    await page.getByRole("link", { name }).click();
    await page.getByRole("link", { name: vi ? "← Lịch nhận hàng" : "← Pickup calendar" }).click();
    await expect(page.getByLabel(vi ? "Ngày (giờ Việt Nam)" : "Date (Vietnam time)")).toHaveValue("2030-01-03");
  });
}
