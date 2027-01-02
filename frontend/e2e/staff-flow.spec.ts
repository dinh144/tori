import { expect, test, type Page } from "@playwright/test";

const orderId = "fc9aa5b0-6da9-4daf-8a83-56dace17bf45";
const code = "FC9AA5B0";
const order = { id: orderId, state: "kept", currency: "VND", payment_reviews: [], operator_store_id: null, shipments: [], transfers: [], units: [], pickup: null, returns: [] };
const stores = [{ id: 1, name_vi: "Hà Nội", name_en: "Hanoi" }, { id: 2, name_vi: "Đà Nẵng", name_en: "Da Nang" }];

async function desk(page: Page, locale: string, answers: Record<string, unknown>) {
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  const all: Record<string, unknown> = { "/api/me": { email: "admin@example.test", role: "admin" }, "/api/admin/desk-stores": stores, "/api/admin/warranty-requests": [], "/api/admin/payment-reviews": { count: 0 }, [`/api/admin/orders/${orderId}`]: order, [`/api/admin/orders/${orderId}/warranty`]: [], ...answers };
  await page.route((url) => url.pathname in all, (route) => route.fulfill({ json: all[new URL(route.request().url()).pathname] }));
}

test("searching for another order resets the trade-in check", async ({ page }) => {
  const nextId = "ec9aa5b0-6da9-4daf-8a83-56dace17bf45";
  const pickup = { store_id: 1, starts_at: "2030-01-03T01:00:00Z", state: "booked" };
  const trade_in = { received_order_id: null, photo_ids: [], currency: "VND", amount_minor: 100_000, store_id: 1 };
  await desk(page, "en", {
    [`/api/admin/orders/${orderId}`]: { ...order, pickup, trade_in },
    [`/api/admin/orders/${nextId}`]: { ...order, id: nextId, pickup, trade_in },
    "/api/admin/orders": [{ id: nextId, customer_name: "Next customer" }],
    [`/api/admin/orders/${nextId}/warranty`]: [],
  });
  await page.goto(`/admin/orders/${orderId}`);
  const checked = page.getByRole("checkbox", { name: "The old bike is here and matches the quote" });
  const collect = page.getByRole("button", { name: "Mark collected" });
  await checked.check();
  await expect(collect).toBeEnabled();
  await page.getByRole("button", { name: "Find a page or order" }).click();
  await page.getByRole("combobox", { name: "Find a page or order" }).fill("EC9AA5B0");
  await page.getByRole("option", { name: /EC9AA5B0/ }).click();
  await expect(page).toHaveURL(`/admin/orders/${nextId}`);
  await expect(checked).toBeVisible();
  await expect(checked).not.toBeChecked();
  await expect(collect).toBeDisabled();
});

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
        units: [{ id: "unit", last_event_id: 0, owned_bike: null, name: "Bell", sku: "BELL-LONG-SKU", size: null, finish: null, disposition: "active", shipment_id: null }],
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
    const payment = main.getByRole("heading", { name: vi ? "Thanh toán" : "Payment", exact: true });
    const items = main.getByRole("heading", { name: vi ? "Sản phẩm" : "Items", exact: true });
    const handoff = main.locator(`time[datetime="${collected}"]`);
    const due = main.getByText(vi ? "Còn phải trả" : "Amount due", { exact: true });
    const total = main.getByText(vi ? "Tổng đơn hàng" : "Order total", { exact: true });
    expect((await due.boundingBox())!.y).toBeLessThan((await total.boundingBox())!.y);
    if (vi) expect((await handoff.boundingBox())!.y).toBeLessThan((await items.boundingBox())!.y);
    else expect((await items.boundingBox())!.x).toBeLessThan((await payment.boundingBox())!.x);
    await expect(main.getByRole("button", { name: vi ? "Xác nhận đã nhận hàng" : "Mark collected" })).toHaveCount(0);
    await expect(main.getByRole("link", { name: vi ? "Về danh sách đơn" : "Back to orders" })).toHaveAttribute("href", "/admin/orders");
    await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(vi ? 390 : 1440);
  });

  for (const status of [403, 404]) test(`order ${status} protects the order identity and focuses search in ${locale}`, async ({ page }) => {
    const path = `/api/admin/orders/${orderId}`;
    await desk(page, locale, { "/api/me": { role: "staff", email: "staff@example.test" }, "/api/admin/orders": [] });
    let privateReads = 0;
    page.on("request", (request) => { if (new URL(request.url()).pathname.startsWith(`${path}/`)) privateReads++; });
    await page.route(`**${path}`, (route) => route.fulfill({ status, json: { detail: { customer_email: "hidden@example.test" } } }));
    await page.goto(`/admin/orders/${orderId}`);
    await expect(page.getByRole("heading", { name: vi ? "Không mở được đơn hàng" : "Order unavailable" })).toBeVisible();
    await expect(page.getByText(vi ? "Kiểm tra mã đơn hoặc quyền truy cập" : "Check the order number or your access")).toBeVisible();
    await expect(page.getByRole("main").getByText(/FC9AA5B0|hidden@example.test/)).toHaveCount(0);
    await expect(page.getByRole("button", { name: vi ? "Thử lại" : "Retry" })).toHaveCount(0);
    expect(privateReads).toBe(0);
    await page.getByRole("link", { name: vi ? "Tìm đơn hàng" : "Find an order" }).press("Enter");
    await expect(page.getByRole("searchbox")).toBeFocused();
  });

  test(`order retry reads the same order without repeating an uncertain write in ${locale}`, async ({ page }) => {
    const path = `/api/admin/orders/${orderId}`;
    await desk(page, locale, {});
    const pickup = { store_id: 1, starts_at: "2030-01-03T01:00:00Z", state: "booked" };
    const reads = new Set<string>();
    let writes = 0;
    await page.route((url) => url.pathname === path, (route) => {
      const query = new URL(route.request().url()).search;
      reads.add(query);
      if (!query) return route.fulfill({ status: 503, json: {} });
      return route.fulfill({ json: { ...order, pickup: writes ? { ...pickup, state: "collected" } : pickup } });
    });
    await page.route(`**${path}/collect`, (route) => {
      writes++;
      return route.abort();
    });
    await page.goto(`/admin/orders/${orderId}`);
    await expect(page.getByRole("alert")).toHaveText(vi ? "Không tải được đơn hàng" : "Could not load order");
    await page.getByRole("button", { name: vi ? "Thử lại" : "Retry", exact: true }).press("Enter");
    const collect = vi ? "Xác nhận đã nhận hàng" : "Mark collected";
    await page.getByRole("button", { name: collect }).press("Enter");
    await page.getByRole("alertdialog").getByRole("button", { name: collect }).click();
    await expect(page.getByRole("alert")).toHaveText(vi ? "Chưa xác nhận được thay đổi." : "Could not confirm the change.");
    await page.getByRole("button", { name: vi ? "Tải lại đơn để kiểm tra" : "Reload order to verify" }).press("Enter");
    await expect(page.getByRole("link", { name: vi ? "Về danh sách đơn" : "Back to orders" })).toBeVisible();
    await expect(page.getByRole("button", { name: collect })).toHaveCount(0);
    expect([...reads]).toEqual(["", "?v=1", "?v=2"]);
    expect(writes).toBe(1);
  });

  test(`receipt has a print action beside the document and prints only the slip in ${locale}`, async ({ page }) => {
    const data = { order_id: orderId, store_name_vi: "Hà Nội", store_name_en: "Hanoi", sold_at: "2030-01-03T01:00:00Z",
      total_minor: 315000, received_minor: 400000, change_minor: 85000, repair_visit: null,
      discount_minor: 0, discount_codes: [], lines: [{ name: "Bell", sku: "BELL-1", options: {}, quantity: 1, unit_minor: 315000 }] };
    await page.addInitScript(() => { window.print = () => document.body.setAttribute("data-printed", "yes"); });
    await desk(page, locale, { [`/api/admin/orders/${orderId}/receipt`]: data });
    await page.goto(`/admin/orders/${orderId}/receipt`);
    const heading = page.getByRole("heading", { name: vi ? "Phiếu bán hàng" : "Sales receipt" });
    const print = page.getByRole("button", { name: vi ? "In hoặc lưu PDF" : "Print or save PDF" });
    const openOrder = page.getByRole("link", { name: vi ? "Mở đơn hàng" : "Open the order" });
    await expect(openOrder).toHaveAttribute("href", `/admin/orders/${orderId}`);
    await expect(heading).toBeVisible();
    await expect(print).toBeInViewport();
    const slip = page.getByText(vi ? "Mã đơn hàng" : "Order ID", { exact: false }).last();
    expect((await heading.boundingBox())!.y).toBeLessThanOrEqual((await print.boundingBox())!.y);
    if ((await page.viewportSize())!.width < 768) expect((await slip.boundingBox())!.y).toBeLessThan((await openOrder.boundingBox())!.y);
    await page.evaluate(() => { document.documentElement.style.fontSize = "200%"; });
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual((await page.viewportSize())!.width);
    await page.evaluate(() => { document.documentElement.style.fontSize = ""; });
    await print.press("Enter");
    await expect(page.locator("body")).toHaveAttribute("data-printed", "yes");
    await page.emulateMedia({ media: "print" });
    await expect(heading).toBeVisible();
    await expect(print).toBeHidden();
    await expect(openOrder).toBeHidden();
    await expect(page.getByRole("banner")).toBeHidden();
    await expect(page.getByRole("complementary")).toBeHidden();
    await expect(page.getByText(vi ? "Thối lại" : "Change", { exact: true })).toBeVisible();
    await expect(page.getByText(vi ? /không phải là hóa đơn giá trị gia tăng/ : /not a VAT invoice/)).toBeVisible();
    expect((await page.getByRole("article").boundingBox())!.width).toBeLessThanOrEqual(303);
  });

  test(`receipt refuses printing while loading, after a failure, and for an unavailable receipt in ${locale}`, async ({ page }) => {
    const path = `/api/admin/orders/${orderId}/receipt`;
    await desk(page, locale, {});
    const queries = new Set<string>();
    let down = true;
    let release = () => {};
    const held = new Promise<void>((resolve) => { release = resolve; });
    await page.route((url) => url.pathname === path, async (route) => {
      queries.add(new URL(route.request().url()).search);
      if (down) {
        await held;
        return route.fulfill({ status: 503, json: {} });
      }
      return route.fulfill({ status: 404, json: { detail: { code: "receipt_not_found", customer_email: "hidden@example.test" } } });
    });
    await page.goto(`/admin/orders/${orderId}/receipt`);
    const print = page.getByRole("button", { name: vi ? "In hoặc lưu PDF" : "Print or save PDF" });
    await expect(page.getByRole("status").filter({ hasText: vi ? "Đang tải phiếu…" : "Loading receipt…" })).toBeVisible();
    await expect(print).toHaveCount(0);
    release();
    await expect(page.getByRole("alert")).toHaveText(vi ? "Không tải được phiếu" : "Could not load receipt");
    await expect(print).toHaveCount(0);
    down = false;
    await page.getByRole("button", { name: vi ? "Thử lại" : "Retry" }).press("Enter");
    await expect(page.getByText(vi ? "Không có phiếu cho đơn này" : "No receipt for this order")).toBeVisible();
    await expect(print).toHaveCount(0);
    await expect(page.getByText("hidden@example.test")).toHaveCount(0);
    // The counter app refuses a query on this address.
    expect([...queries]).toEqual([""]);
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
    const note = page.locator(".desk-orders-warranty-link");
    if (answer === "failed") await expect(page.getByRole("alert")).toContainText(vi ? "Không tải được yêu cầu bảo hành" : "Could not load the warranty requests");
    else await expect(note).toHaveText(vi ? "Đang tải yêu cầu bảo hành…" : "Loading the warranty requests…");
    const search = page.getByRole("searchbox");
    await search.fill("0901");
    if (answer === "failed") return;
    // The late answer moves nothing under the reader's finger and keeps what was typed.
    const place = await row.boundingBox();
    release();
    await expect(page.getByRole("link", { name: "Escape" })).toBeVisible();
    expect(await row.boundingBox()).toEqual(place);
    const requests = note.getByRole("link", { name: vi ? "Bảo hành đang mở · 1" : "Open warranties · 1" });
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
    await status.selectOption("kept");
    await page.getByRole("button", { name: vi ? "Trang sau" : "Next page" }).click();
    await expect.poll(() => asked.at(-1)).toBe("?offset=25&q=0901&state=kept");
    await page.getByRole("link", { name: code }).click();
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(`${vi ? "Đơn hàng" : "Order"} ${code}`);
    await page.getByRole("link", { name: vi ? "← Đơn hàng" : "← Orders" }).click();
    await expect(status).toHaveValue("kept");
    await expect(search).toHaveValue("0901");
    await expect.poll(() => asked.at(-1)).toBe("?offset=25&q=0901&state=kept");
    await expect(page.getByRole("button", { name: vi ? "Trang trước" : "Previous page" })).toBeEnabled();
    await page.getByRole("link", { name: code }).click();
    await expect(status).toHaveCount(0);
    await page.goBack();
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
      ["something_new", vi ? "Chưa xác nhận được thay đổi." : "Could not confirm the change."],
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

for (const locale of ["vi", "en"] as const) {
  const vi = locale === "vi";
  test(`the order list retries the submitted search and offset after a refusal in ${locale}`, async ({ page }) => {
    await desk(page, locale, {});
    const asked: string[] = [];
    let fail = true;
    await page.route((url) => url.pathname === "/api/admin/orders", (route) => {
      expect(route.request().method()).toBe("GET");
      const query = new URL(route.request().url()).search;
      asked.push(query);
      if (query.includes("offset=25") && fail) return route.fulfill({ status: 503, json: {} });
      return route.fulfill({ json: query.includes("offset=25") ? [] : Array.from({ length: 25 }, (_, index) => ({
        ...order, id: `${index + 10}${orderId.slice(2)}`, payment_status: "unpaid",
      })) });
    });
    await page.goto("/admin/orders");
    const search = page.getByRole("searchbox");
    await search.fill("0901");
    await search.press("Enter");
    const status = page.getByRole("combobox", { name: vi ? "Trạng thái" : "Status" });
    await status.selectOption("kept");
    const next = page.getByRole("button", { name: vi ? "Trang sau" : "Next page" });
    await next.click();
    await expect(page.getByRole("alert")).toHaveText(vi ? "Không tải được danh sách đơn hàng" : "Could not load the order list");
    await expect(next).toHaveCount(0);
    await expect(page.getByRole("table")).toHaveCount(0);
    await search.fill("0902");
    fail = false;
    await page.getByRole("button", { name: vi ? "Thử lại" : "Retry" }).press("Enter");
    await expect(page.getByText(vi ? "Không có đơn phù hợp" : "No matching orders")).toBeVisible();
    expect(asked.slice(-2)).toEqual(Array(2).fill("?offset=25&q=0901&state=kept"));
    await expect(search).toHaveValue("0902");
    await expect(status).toHaveValue("kept");
    expect(new URL(page.url()).search).toBe("");
    await page.getByRole("button", { name: vi ? "Trang trước" : "Previous page" }).click();
    await expect(page.getByRole("table")).toBeVisible();
  });

  test(`an empty order list refreshes and reports an unavailable payment review count in ${locale}`, async ({ page }) => {
    await desk(page, locale, {});
    let refreshed = false;
    await page.route((url) => url.pathname === "/api/admin/orders", (route) => {
      expect(new URL(route.request().url()).search).toBe("?offset=0");
      return route.fulfill({ json: refreshed ? [{ ...order, payment_status: "unpaid" }] : [] });
    });
    await page.route((url) => url.pathname === "/api/admin/payment-reviews", (route) =>
      route.fulfill({ status: 403, json: {} }));
    await page.goto("/admin/orders");
    await expect(page.getByRole("alert")).toHaveText(vi ? "Không đếm được các đơn cần kiểm tra thanh toán" : "Could not count orders needing payment review");
    await expect(page.getByRole("button", { name: vi ? "Xem các đơn này" : "Show these orders" })).toHaveCount(0);
    await expect(page.getByText(vi ? "Chưa có đơn hàng" : "No orders yet")).toBeVisible();
    await expect(page.getByRole("button", { name: vi ? "Trang sau" : "Next page" })).toHaveCount(0);
    refreshed = true;
    await page.getByRole("button", { name: vi ? "Tải lại" : "Refresh" }).press("Enter");
    await expect(page.locator(".desk-orders-payment strong")).toHaveText(vi ? "Chưa thanh toán" : "Unpaid");
    await expect(page.getByRole("columnheader", { name: vi ? "Tổng tiền" : "Total" })).toHaveCount(0);
  });
}
