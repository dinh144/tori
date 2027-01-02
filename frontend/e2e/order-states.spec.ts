import { expect, test, type Page } from "@playwright/test";

const id = "e0af9251-d199-4575-b2ca-59a20ae39ab2";
const parcel = { id: "parcel", store_id: 1, status: "shipped", promised_on: "2026-12-26", tracking: "VN1", cash_delivery_attempts: 0 };
const cash = { method: "cash_delivery", state: "cash_due", amount_minor: 850000, currency: "VND" };
const customerOrder = {
  id, state: "kept", payment_status: "unpaid", revision: 1, currency: "VND", total_minor: 850000, fee_minor: 0, discount_minor: 0,
  appointment: null, pickup_store_id: null, pickup_earliest_at: null, can_book: false, workshop_management: false,
  lines: [], units: [], shipments: [], transfers: [], refunds: [], workshop: [],
  aftercare: { cancel_pickup: false, cancel_shipment_ids: [], return_units: [], return_claims: [] },
};
const deskOrder = {
  id, state: "kept", payment_reviews: [], operator_store_id: 1, pickup: null,
  shipments: [], transfers: [], units: [], returns: [],
};
const locales = ["vi", "en"] as const;

async function open(page: Page, locale: (typeof locales)[number], path: string, json: object, role = "staff") {
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  if (path.startsWith("/admin")) await page.route("**/api/me", (route) => route.fulfill({ json: { email: "staff@example.test", role } }));
  await page.route("**/api/**/warranty", (route) => route.fulfill({ json: [] }));
  await page.route(`**/api${path}`, (route) => route.fulfill({ json }));
  await page.goto(path);
}

for (const locale of locales) test(`the desk reads what an inspection does to an exchange in ${locale}`, async ({ page }) => {
  const claim = { id: "claim", unit_id: "unit", status: "approved", reason: "Small", condition: null, verified_issue: null, inspection_reason: null,
    exchange: { sku: "HELMET-L", options: {}, reserved: true, expires_at: "2099-01-01T00:00:00Z" } };
  await open(page, locale, `/admin/orders/${id}`, { ...deskOrder, returns: [{ ...claim, exchange_lot: "unverified" }] });
  await expect(page.getByText("HELMET-L")).not.toContainText("unverified");
  await open(page, locale, `/admin/orders/${id}`, { ...deskOrder, returns: [{ ...claim, exchange_lot: "A-7" }] });
  await expect(page.getByText("HELMET-L")).toContainText(locale === "vi" ? "lô A-7" : "lot A-7");
  await expect(page.locator(".admin-panel ul > li")).toHaveText(locale === "vi" ? [
    "“Có thể bán” và “Chưa sử dụng”: vẫn đổi hàng, món mới tiếp tục được giữ nếu tiếp nhận trước khi hết hạn giữ.",
    "“Hư hỏng”, “Có lỗi”, “Sai sản phẩm” hoặc “Không vừa”, trừ khi chọn “Không đủ điều kiện”: không đổi nữa, chuyển thành trả hàng và hoàn tiền. Món mới không còn được giữ.",
    "“Không đủ điều kiện”, dù tình trạng nào: không đổi và không hoàn tiền. Món mới không còn được giữ.",
  ] : [
    "“saleable” and “unused”: the exchange goes on and the new item stays held if you receive the item before the hold ends.",
    "“damaged”, “faulty”, “wrong” or “wrong fit”, unless “ineligible” is chosen: no exchange. It becomes a return with a refund, and the new item is no longer held.",
    "“ineligible”, in either condition: no exchange and no refund. The new item is no longer held.",
  ]);
});

for (const locale of locales) test(`the account list says which orders are cancelled in ${locale}`, async ({ page }) => {
  const row = { order_id: id, state: "kept", cancelled: false, currency: "VND", total_minor: 295000 };
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "buyer@example.test", role: "customer" } }));
  await page.route("**/api/me/orders", (route) => route.fulfill({ json: [row, { ...row, order_id: "gone", cancelled: true }] }));
  await open(page, locale, "/account", {});
  const list = page.locator(".account-orders > li");
  await expect(list.first()).toContainText(locale === "vi" ? "Đã xác nhận" : "Confirmed");
  await expect(list.last()).toContainText(locale === "vi" ? "Đã hủy" : "Cancelled");
  const card = list.getByRole("link", { name: locale === "vi" ? "Phiếu bàn giao" : "Handover Card" });
  await expect(card).toHaveCount(1);
  // Both at the same moment: a font that arrives between two measures moves the list.
  const [number, below] = await list.first().getByRole("link").evaluateAll((links) => links.map((link) => link.getBoundingClientRect().toJSON()));
  expect(below!.y).toBeGreaterThanOrEqual(number!.y + number!.height - 1);
});

for (const locale of locales) test(`an order has a short code people can say, and the list says what is paid, in ${locale}`, async ({ page }) => {
  const vi = locale === "vi";
  const row = { order_id: id, state: "kept", cancelled: false, currency: "VND", total_minor: 120160000, placed_at: "2026-12-26T03:00:00Z", name_en: "Escape 3", name_vi: "Escape 3", item_count: 1 };
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "buyer@example.test", role: "customer" } }));
  await page.route("**/api/me/orders", (route) => route.fulfill({ json: [{ ...row, payment_status: "deposit_paid" }, { ...row, payment_status: "paid" }, { ...row, payment_status: "unpaid" }, { ...row, state: "closed", cancelled: true, payment_status: "unpaid" }, { ...row, cancelled: true, payment_status: "paid" }, { ...row, state: "closed", payment_status: "refund_due" }] }));
  await open(page, locale, "/account", {});
  const list = page.locator(".account-orders > li");
  for (const [index, words] of (vi ? ["Đã đặt cọc", "Đã trả", "Chưa trả"] : ["Deposit paid", "Paid", "Not paid"]).entries())
    await expect(list.nth(index)).toContainText(new RegExp(`E0AF9251.*Escape 3 · .*${words}.*120[.,]160[.,]000`));
  await expect(list.nth(3)).not.toContainText(vi ? "Chưa trả" : "Not paid");
  await expect(list.nth(4)).toContainText(vi ? "Đã hủy" : "Cancelled");
  await expect(list.nth(4)).toContainText(vi ? "Chờ hoàn tiền — chưa hoàn" : "Refund due — not yet refunded");
  await expect(list.nth(5)).toContainText(vi ? "Chờ hoàn tiền — chưa hoàn" : "Refund due — not yet refunded");
  for (const path of [`/orders/${id}`, `/orders/${id}/result`]) {
    await page.route(`**/api/orders/${id}`, (route) => route.fulfill({ json: customerOrder }));
    await page.goto(path);
    await expect(page.locator("main strong").getByText("E0AF9251", { exact: true })).toBeVisible();
    await expect(page).toHaveURL(new RegExp(`${path}$`)); // A guest can copy the full ID from the address.
  }
});

for (const locale of locales) test(`the handover form waits until the customer has the bike in ${locale}`, async ({ page }) => {
  const bike = { id: "bike", name: "Escape", sku: "ESCAPE-M", size: "M", finish: null, disposition: "active", shipment_id: null, last_event_id: 0, owned_bike: null, can_hand_over: false };
  const pickup = { store_id: 1, starts_at: "2026-12-26T02:00:00Z", state: "booked" };
  const save = page.getByRole("button", { name: locale === "vi" ? "Ghi nhận bàn giao" : "Record handover" });
  await open(page, locale, `/admin/orders/${id}`, { ...deskOrder, units: [bike], pickup });
  await expect(page.getByText(locale === "vi" ? "Chỉ ghi được phiếu bàn giao sau khi khách đã nhận xe." : "You can fill in the handover card once the customer has the bike.")).toBeVisible();
  await expect(save).toHaveCount(0);
  await open(page, locale, `/admin/orders/${id}`, { ...deskOrder, units: [bike], pickup: { ...pickup, state: "collected" } });
  await expect(page.getByText(locale === "vi" ? "vì xe đã hủy, đã trả hoặc đang có yêu cầu trả, đổi hàng" : "the bike was cancelled or returned, or has an open return")).toBeVisible();
  await open(page, locale, `/admin/orders/${id}`, { ...deskOrder, units: [{ ...bike, can_hand_over: true }], pickup: { ...pickup, state: "collected" } });
  await expect(save).toBeVisible();
  // The store that sent the bike to another store for pickup has nothing to fill in.
  await open(page, locale, `/admin/orders/${id}`, { ...deskOrder, units: [{ ...bike, pickup_store_id: 2 }], transfers: [{ id: "move", source_store_id: 1, destination_store_id: 2, status: "arrived" }] });
  await expect(page.getByRole("heading", { name: locale === "vi" ? "Chuyển kho" : "Transfer" })).toBeVisible();
  await expect(page.getByRole("heading", { name: locale === "vi" ? "Phiếu bàn giao" : "Handover Card" })).toHaveCount(0);
});

for (const locale of locales) test(`a held refund tells staff and admins the next step in ${locale}`, async ({ page }) => {
  const refunds = [{ amount_minor: 550000, status: "needs_review", includes_delivery_fee: false }];
  await open(page, locale, `/admin/orders/${id}`, { ...deskOrder, currency: "VND", refunds });
  await expect(page.getByRole("note")).toHaveText(locale === "vi" ? "Hãy báo cho quản trị viên. Đừng tự trả tiền cho khách." : "Tell an admin. Do not repay the customer yourself.");
  await open(page, locale, `/admin/orders/${id}`, { ...deskOrder, currency: "VND", refunds }, "admin");
  await expect(page.getByRole("note").getByRole("link", { name: locale === "vi" ? "Khoản hoàn tiền bị giữ" : "Held refunds" })).toHaveAttribute("href", "/admin/refunds");
  await expect(page.getByText(locale === "vi" ? "cửa hàng đang kiểm tra" : "the store is checking it")).toHaveCount(0);
  await open(page, locale, `/orders/${id}`, { ...customerOrder, refunds });
  await expect(page.getByText(locale === "vi" ? "Chưa xác nhận đã hoàn tiền — cửa hàng đang kiểm tra" : "Refund not confirmed — the store is checking it")).toBeVisible();
});

for (const locale of locales) test(`an approved exchange says where to bring the item in ${locale}`, async ({ page }) => {
  await page.route("**/api/stores", (route) => route.fulfill({ json: [{ id: 1, code: "HCM", name_vi: "Thành phố Hồ Chí Minh", name_en: "Ho Chi Minh City" }] }));
  const claim = { id: "claim", unit_id: "unit", status: "approved", requested_at: "2026-12-20T02:00:00Z", exchange: { options: {}, reserved: true, expires_at: "2099-01-01T00:00:00Z" } };
  await open(page, locale, `/orders/${id}`, { ...customerOrder, shipments: [{ ...parcel, status: "delivered" }],
    lines: [{ id: "line", name: "Escape", options: {}, quantity: 1 }], units: [{ id: "unit", line_id: "line", shipment_id: "parcel", net_minor: 4250000, disposition: "active" }],
    aftercare: { ...customerOrder.aftercare, return_claims: [claim] } });
  await expect(page.getByRole("heading", { name: locale === "vi" ? "Yêu cầu trả, đổi hàng đã gửi" : "Return and exchange requests" })).toBeVisible();
  const row = page.getByRole("listitem").filter({ hasText: locale === "vi" ? "Đã duyệt" : "Approved" });
  await expect(row).toContainText(locale === "vi" ? "hãy mang món hàng đến TP. Hồ Chí Minh để kiểm tra." : "bring the item to Ho Chi Minh City. We inspect it there.");
  await expect(row).not.toContainText("250");
});

for (const locale of locales) test(`goods that wait at the counter say so like their pickup in ${locale}`, async ({ page }) => {
  const unit = { last_event_id: 1, owned_bike: null, can_hand_over: false, id: "unit", name: "Escape", sku: "ESC", size: "M", finish: null, disposition: "active", shipment_id: null, pickup_store_id: 1 };
  await open(page, locale, `/admin/orders/${id}`, { ...deskOrder, cash: null, units: [unit], pickup: { store_id: 1, starts_at: "2030-01-03T01:00:00Z", state: "booked", ready: true, can_mark_ready: false } });
  await expect(page.getByRole("listitem").filter({ hasText: "ESC" })).toContainText(locale === "vi" ? "Sẵn sàng để nhận" : "ready to collect", { ignoreCase: true });
  // The bike is still here, so the card waits for the customer.
  await expect(page.getByText(locale === "vi" ? "Chỉ ghi được phiếu bàn giao sau khi khách đã nhận xe." : "You can fill in the handover card once the customer has the bike.")).toBeVisible();
});

for (const locale of locales) test(`an unpaid cash order says so to customer and desk in ${locale}`, async ({ page }) => {
  await open(page, locale, `/orders/${id}`, { ...customerOrder, shipments: [parcel], cash });
  await expect(page.getByText(locale === "vi" ? "Chưa thanh toán. Hãy trả 850.000 ₫ tiền mặt khi nhận hàng." : "Not paid yet. Pay ₫850,000 in cash when you receive the order.")).toBeVisible();
  await open(page, locale, `/admin/orders/${id}`, { ...deskOrder, shipments: [parcel], cash });
  await expect(page.getByText(locale === "vi" ? "Chưa thanh toán · Cần thu 850.000 ₫" : "Unpaid · Collect ₫850,000")).toBeVisible();
  await expect(page.getByRole("button", { name: locale === "vi" ? "Thu 850.000 ₫ tiền mặt" : "Collect ₫850,000 in cash" })).toBeVisible();
  await expect(page.getByRole("button", { name: locale === "vi" ? "Xác nhận đã giao" : "Mark delivered" })).toHaveCount(0);
});

for (const locale of locales) test(`an order whose payment is checked says so once in ${locale}`, async ({ page }) => {
  for (const state of ["checking", "pending"]) {
    await open(page, locale, `/orders/${id}`, { ...customerOrder, state, payment_status: "checking" });
    await expect(page.getByText(locale === "vi" ? "Chờ hệ thống xác nhận; không thanh toán lại." : "Wait for confirmation; do not pay again.", { exact: true })).toBeVisible();
    await expect(page.getByText(locale === "vi" ? "Đang kiểm tra thanh toán" : /Checking payment|Payment being checked/)).toHaveCount(1);
    await expect(page.getByRole("link", { name: locale === "vi" ? "Tiếp tục thanh toán bằng thẻ" : "Resume card payment" })).toHaveCount(0);
  }
});

for (const locale of locales) test(`an order whose goods were refunded without the delivery fee says so in ${locale}`, async ({ page }) => {
  await open(page, locale, `/orders/${id}`, { ...customerOrder, payment_status: "partly_refunded", fee_minor: 30000, refunds: [{ amount_minor: 820000, status: "succeeded", includes_delivery_fee: false }] });
  await expect(page.getByText(locale === "vi" ? "Đã hoàn một phần" : "Partly refunded", { exact: true })).toBeVisible();
  await expect(page.getByText(/Bạn không cần thanh toán thêm|No further payment/)).toHaveCount(0);
});

for (const locale of locales) test(`an order that ended says one thing about its money in ${locale}`, async ({ page }) => {
  test.slow(); // Each combination loads a fresh order page.
  const vi = locale === "vi";
  const [half, unit] = [{ amount_minor: 425000, includes_delivery_fee: false }, { id: "unit", line_id: "line", shipment_id: null, net_minor: 850000, disposition: "restored" }];
  const [due, back] = [{ ...half, amount_minor: 850000, status: "due" }, { ...half, amount_minor: 850000, status: "succeeded" }];
  const ends = {
    cancelled: { state: "closed", cancelled: true, units: [unit] },
    cancelledKept: { state: "kept", cancelled: true, units: [unit] },
    late: { state: "closed", cancelled: false, units: [unit] },
    returned: { state: "kept", cancelled: false, units: [unit] },
  };
  const card = vi ? "Chưa hoàn tiền. Tiền sẽ về thẻ bạn đã dùng" : "Not refunded yet. The money goes back to the card you used";
  const all = vi ? "Bạn được hoàn 850.000 ₫" : "You get ₫850,000 back";
  const paid: Record<string, [order: object, words: string[]]> = {
    unpaid: [{ payment_status: "unpaid", state: "closed" }, [vi ? "Bạn không cần trả gì cho đơn này." : "You do not need to pay anything for this order."]],
    deposit: [{ payment_status: "checking", deposit_minor: 85000, cash: { ...cash, method: "cash_pickup", state: "void", deposit_minor: 85000 }, units: [{ ...unit, net_minor: 85000 }], refunds: [{ ...due, amount_minor: 85000 }] }, [vi ? "Bạn được hoàn 85.000 ₫" : "You get ₫85,000 back", card]],
    paid: [{ payment_status: "paid", refunds: [due] }, [all, card]],
    verifying: [{ payment_status: "checking", refunds: [{ ...due, status: "checking" }] }, [all, card]],
    waiting: [{ payment_status: "checking", refunds: [{ ...due, status: "needs_review" }] }, [all, vi ? "Cửa hàng đang kiểm tra khoản hoàn này" : "The store is checking this refund"]],
    partly: [{ payment_status: "paid", refunds: [{ ...half, status: "succeeded" }, { ...half, status: "cash_due" }] }, [all, vi ? "đã hoàn 425.000 ₫" : "₫425,000 is already refunded", vi ? "Cửa hàng trả lại 425.000 ₫ bằng tiền mặt." : "The store pays ₫425,000 back in cash."]],
    partlyRefunded: [{ payment_status: "partly_refunded", refunds: [{ ...half, status: "succeeded" }, { ...half, status: "due" }] }, [all, vi ? "đã hoàn 425.000 ₫" : "₫425,000 is already refunded", vi ? "Phần còn lại chưa hoàn" : "The rest is not refunded yet"]],
    refunded: [{ payment_status: "refunded", refunds: [back] }, [vi ? "Khoản tiền đã được hoàn." : "The money has been refunded."]],
  };
  let shown = {};
  await page.route(`**/api/orders/${id}`, (route) => route.fulfill({ json: { ...customerOrder, ...shown } }));
  await page.route("**/api/**/warranty", (route) => route.fulfill({ json: [] }));
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  for (const [end, ended] of Object.entries(ends)) for (const [money, [order, expected]] of Object.entries(paid)) {
    shown = { ...ended, ...order };
    await page.goto(`/orders/${id}`);
    await expect(page.locator(".checkout-totals")).toBeVisible();
    const words = (await page.locator("main").innerText()).replace(/\s/g, " ");
    for (const sentence of expected) expect(words, `${end} ${money}`).toContain(sentence);
    if (money === "unpaid") continue;
    expect(words, `${end} ${money}`).not.toMatch(/Đang kiểm tra thanh toán|không thanh toán lại|không (cần|phải) (trả|thanh toán)|Checking payment|Payment being checked|do not pay again|not (need|have) to pay|No further payment/);
  }
});

for (const locale of locales) test(`the headline of a returned order says returned, not confirmed, in ${locale}`, async ({ page }) => {
  const vi = locale === "vi";
  const refund = { amount_minor: 850000, status: "succeeded", includes_delivery_fee: false };
  const units = [{ id: "unit", line_id: "line", shipment_id: null, net_minor: 850000, disposition: "restored" }];
  let shown: object = { units, refunds: [refund], payment_status: "refunded" };
  await open(page, locale, `/orders/${id}`, {});
  await page.route(`**/api/orders/${id}`, (route) => route.fulfill({ json: { ...customerOrder, ...shown } }));
  const headline = page.locator("main p[role=status]").first();
  await page.reload();
  await expect(headline).toHaveText(vi ? "Đã trả hàng và hoàn tiền" : "Order returned and refunded");
  shown = { units, refunds: [{ ...refund, status: "due" }], payment_status: "paid" };
  await page.reload();
  await expect(headline).toHaveText(vi ? "Đã trả hàng" : "Order returned");
  // A card order cancelled before delivery, or refused at the door, keeps state "kept".
  const halves = [{ ...refund, amount_minor: 425000 }, { ...refund, amount_minor: 425000, status: "due" }];
  for (const [payment_status, refunds] of [["paid", [{ ...refund, status: "due" }]], ["partly_refunded", halves], ["refunded", [refund]]] as const) {
    shown = { cancelled: true, units, refunds, payment_status };
    await page.reload();
    await expect(headline, payment_status).toHaveText(vi ? "Đã hủy" : "Cancelled");
  }
  // One of two items came back: the order goes on.
  shown = { units: [...units, { ...units[0], id: "kept", disposition: "active" }], refunds: [refund], payment_status: "partly_refunded" };
  await page.reload();
  await expect(headline).toHaveText(vi ? "Đơn hàng đã được xác nhận" : "Order confirmed");
});

for (const locale of locales) test(`cancelling an order with a paid deposit does not say that nothing is owed in ${locale}`, async ({ page }) => {
  const held = { method: "cash_pickup", state: "cash_due", amount_minor: 765000, currency: "VND", deposit_minor: 85000 };
  await open(page, locale, `/orders/${id}`, { ...customerOrder, payment_status: "deposit_paid", deposit_minor: 85000, cash: held, aftercare: { ...customerOrder.aftercare, cancel_pickup: true } });
  await page.route(`**/api/orders/${id}/cancel`, async (route) => {
    await page.route(`**/api/orders/${id}`, (reload) => reload.fulfill({ json: { ...customerOrder, state: "closed", cancelled: true, revision: 2, payment_status: "checking", deposit_minor: 85000, cash: { ...held, state: "void" }, refunds: [{ amount_minor: 85000, status: "due", includes_delivery_fee: false }] } }));
    await route.fulfill({ json: {} });
  });
  await page.getByRole("checkbox").check();
  const cancel = { name: locale === "vi" ? "Hủy toàn bộ hàng nhận tại cửa hàng" : "Cancel all goods for pickup" };
  await page.getByRole("button", cancel).click();
  await page.getByRole("alertdialog").getByRole("button", cancel).click();
  await expect(page.locator(".notice[data-tone=success]")).toContainText(locale === "vi" ? "Xem mục Hoàn tiền" : "Check Refunds");
  await expect(page.getByText(locale === "vi" ? "Bạn được hoàn 85.000 ₫" : "You get ₫85,000 back")).toBeVisible();
});

for (const locale of locales) test(`a cancelled parcel has no expected date in ${locale}`, async ({ page }) => {
  const shipments = [{ ...parcel, status: "cancelled", tracking: null }];
  await open(page, locale, `/orders/${id}`, { ...customerOrder, cancelled: true, shipments });
  await expect(page.getByRole("listitem").filter({ hasText: /^(Đã hủy|Cancelled)$/ })).toBeVisible();
  await open(page, locale, `/admin/orders/${id}`, { ...deskOrder, cancelled: true, shipments });
  await expect(page.locator(".admin-panel p").getByText(/^(Đã hủy|cancelled)$/)).toBeVisible();
});

for (const locale of locales) test(`two parcels have a number and their goods in ${locale}`, async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const shipments = ["one", "two"].map((name) => ({ ...parcel, id: name, status: "preparing", tracking: null }));
  const lines = [{ id: "bottle", name: "Purist Bottle", options: {}, quantity: 3 }, { id: "cage", name: "Zee Cage", options: {}, quantity: 1 }];
  const units = [["bottle", "one"], ["bottle", "two"], ["bottle", "two"], ["cage", "two"]].map(([line_id, shipment_id], index) => ({ id: `unit-${index}`, line_id, shipment_id, net_minor: 200000, disposition: "active" }));
  await open(page, locale, `/orders/${id}`, { ...customerOrder, lines, units, shipments, aftercare: { ...customerOrder.aftercare, cancel_shipment_ids: ["one", "two"] } });
  const row = page.getByRole("listitem").filter({ hasText: locale === "vi" ? "Kiện hàng 2 · Đang chuẩn bị" : "Shipment 2 · Preparing" });
  await expect(row).toContainText("2 × Purist Bottle, 1 × Zee Cage");
  for (const box of await page.getByRole("checkbox").all()) {
    // Beside its text, the box stands in the middle of the row, not on a line of its own. Both are measured at once: the page can still move.
    expect(await box.evaluate((tick) => {
      const [inner, outer] = [tick, tick.parentElement!].map((element) => element.getBoundingClientRect());
      return Math.abs(inner.y + inner.height / 2 - outer.y - outer.height / 2);
    })).toBeLessThan(2);
  }
});

for (const locale of locales) test(`a parcel lists what the customer still has, a cancelled one what it held, in ${locale}`, async ({ page }) => {
  const shipments = [["one", "delivered"], ["two", "delivered"], ["three", "cancelled"]].map(([name, status]) => ({ ...parcel, id: name, status }));
  const lines = [{ id: "blue", name: "Path Mips Blue", options: {}, quantity: 1 }, { id: "green", name: "Path Mips Green", options: {}, quantity: 1 }, { id: "bottle", name: "Purist Bottle", options: {}, quantity: 3 }];
  const units = [["blue", "one", "restored"], ["green", "one", "active"], ["bottle", "two", "quarantined"], ["bottle", "two", "active"], ["bottle", "three", "restored"]]
    .map(([line_id, shipment_id, disposition], index) => ({ id: `unit-${index}`, line_id, shipment_id, net_minor: 200000, disposition }));
  await open(page, locale, `/orders/${id}`, { ...customerOrder, lines, units, shipments });
  await expect(page.getByRole("listitem").filter({ hasText: /^(Kiện hàng|Shipment) \d/ }).locator("p")).toHaveText(["1 × Path Mips Green", "1 × Purist Bottle", "1 × Purist Bottle"]);
});

for (const locale of locales) test(`a cancelled pickup has no time in ${locale}`, async ({ page }) => {
  await open(page, locale, `/orders/${id}`, { ...customerOrder, cancelled: true, appointment: { starts_at: "2026-12-26T02:00:00Z", state: "released" } });
  await expect(page.getByText(locale === "vi" ? "Đã hủy giữ chỗ" : "Released", { exact: true })).toBeVisible();
  await open(page, locale, `/admin/orders/${id}`, { ...deskOrder, cancelled: true, pickup: { store_id: 1, starts_at: "2026-12-26T02:00:00Z", state: "released" } });
  await expect(page.locator(".admin-panel p").getByText(/^(Đã hủy giữ chỗ|released)$/)).toBeVisible();
});

for (const locale of locales) test(`the desk names the stores of parcels and transfers in ${locale}`, async ({ page }) => {
  await page.route("**/api/stores", (route) => route.fulfill({ json: [{ id: 1, code: "HCM", name_vi: "Thành phố Hồ Chí Minh", name_en: "Ho Chi Minh City" }, { id: 2, code: "HN", name_vi: "Hà Nội", name_en: "Hanoi" }] }));
  const transfer = { id: "move", source_store_id: 2, destination_store_id: 1, status: "in_transit" };
  await open(page, locale, `/admin/orders/${id}`, { ...deskOrder, shipments: [parcel], transfers: [transfer] });
  await expect(page.getByRole("heading", { level: 2 }).filter({ hasText: /Giao hàng|Shipment|Chuyển kho|Transfer/ })).toHaveText(locale === "vi"
    ? ["Giao hàng · TP. Hồ Chí Minh", "Chuyển kho · Hà Nội → TP. Hồ Chí Minh"] : ["Shipment · Ho Chi Minh City", "Transfer · Hanoi → Ho Chi Minh City"]);
});

for (const locale of locales) test(`a missed cash delivery says what comes next in ${locale}`, async ({ page }) => {
  await open(page, locale, `/orders/${id}`, { ...customerOrder, cash, shipments: [{ ...parcel, cash_delivery_attempts: 1 }] });
  await expect(page.getByText(locale === "vi" ? "Lần giao đầu không gặp bạn. Chúng tôi sẽ giao thêm một lần nữa." : "We missed you on the first visit. We will try once more.")).toBeVisible();
  await open(page, locale, `/admin/orders/${id}`, { ...deskOrder, cash, shipments: [{ ...parcel, cash_delivery_attempts: 1 }] });
  await expect(page.getByText(locale === "vi" ? "Lần giao đầu không gặp khách. Còn giao thêm một lần nữa." : "The customer was missed on the first visit. One more visit is left.")).toBeVisible();
  for (const [status, customer, desk] of locale === "vi"
    ? [["returning", "Đang chuyển về cửa hàng", "Đang chuyển về cửa hàng"], ["returned", "Đã về cửa hàng", "Đã về cửa hàng"]]
    : [["returning", "Going back to the store", "going back to the store"], ["returned", "Back at the store", "back at the store"]]) {
    const shipments = [{ ...parcel, status, cash_delivery_attempts: 2 }];
    await open(page, locale, `/orders/${id}`, { ...customerOrder, cancelled: true, cash: { ...cash, state: "void" }, shipments });
    await expect(page.locator("p").filter({ hasText: locale === "vi" ? "Bạn không cần trả gì cho đơn này." : "You do not need to pay anything for this order." })).toBeVisible();
    await expect(page.getByRole("listitem").filter({ hasText: customer })).toContainText(locale === "vi" ? "Bạn không phải trả tiền." : "You have nothing to pay.");
    await expect(page.getByText(locale === "vi" ? "Dự kiến" : "Estimated")).toHaveCount(0);
    await open(page, locale, `/admin/orders/${id}`, { ...deskOrder, cash: { ...cash, state: "void" }, shipments });
    await expect(page.getByText(`${desk} · VN1`)).toBeVisible();
    await expect(page.getByText(locale === "vi" ? "Khách không phải trả tiền." : "The customer has nothing to pay.")).toBeVisible();
  }
});

for (const locale of locales) test(`a card parcel nobody took says when its items are refunded in ${locale}`, async ({ page }) => {
  const vi = locale === "vi";
  for (const [status, attempts, customer, desk] of [
    ["shipped", 1, vi ? "Lần giao đầu không gặp bạn. Chúng tôi sẽ giao thêm một lần nữa. Nếu vẫn không gặp, kiện hàng về cửa hàng và tiền hàng được hoàn lại, trừ phí giao hàng." : "We missed you on the first visit. We will try once more. If we miss you again, the parcel goes back to the store and its items are refunded, without the delivery fee.",
      vi ? "Lần giao đầu không gặp khách. Còn giao thêm một lần nữa. Nếu vẫn không gặp, kiện hàng phải về cửa hàng." : "The customer was missed on the first visit. One more visit is left. If they are missed again, the parcel comes back to the store."],
    ["returning", 2, vi ? "Khi hàng về cửa hàng, số tiền bạn đã trả cho các món trong kiện được hoàn lại; phí giao hàng không được hoàn." : "Once it is back at the store, what you paid for its items is refunded; the delivery fee is not.",
      vi ? "Lúc đó tiền hàng mới được hoàn." : "Only then are they refunded."],
    ["returned", 2, vi ? "Hàng đã về cửa hàng. Số tiền bạn đã trả cho các món trong kiện được hoàn lại; phí giao hàng không được hoàn." : "The parcel is back at the store. What you paid for its items is refunded; the delivery fee is not.",
      vi ? "Tiền hàng được hoàn cho khách, không gồm phí giao hàng." : "Its items are refunded, without the delivery fee."],
  ] as const) {
    const shipments = [{ ...parcel, status, cash_delivery_attempts: attempts }];
    await open(page, locale, `/orders/${id}`, { ...customerOrder, shipments });
    await expect(page.getByText(customer)).toBeVisible();
    // The words of an unpaid order would be false here.
    await expect(page.getByText(vi ? "không phải trả tiền" : "nothing to pay")).toHaveCount(0);
    await open(page, locale, `/admin/orders/${id}`, { ...deskOrder, shipments });
    await expect(page.getByText(desk)).toBeVisible();
    await expect(page.getByText(vi ? "không phải trả tiền" : "nothing to pay")).toHaveCount(0);
  }
  await expect(page.getByRole("textbox")).toHaveCount(0);
});

for (const locale of locales) test(`workshop services are named in the page's language in ${locale}`, async ({ page }) => {
  const booking = { id: "visit", order_id: null, name: "Repair Assessment", name_en: "Repair Assessment", name_vi: "Đánh giá sửa chữa", service_code: "quick-check", store_id: 1,
    store_name_en: "Tori Hanoi", store_name_vi: "Tori Hà Nội", revision: 1, state: "booked", starts_at: "2099-06-01T03:00:00Z", ends_at: "2099-06-01T03:30:00Z" };
  const name = page.getByRole("heading", { name: locale === "vi" ? "Đánh giá sửa chữa" : "Repair Assessment" });
  await page.route("**/api/bookings/visit", (route) => route.fulfill({ json: booking }));
  await page.route("**/api/admin/desk-stores", (route) => route.fulfill({ json: [{ id: 1, name_vi: "Hà Nội", name_en: "Hanoi" }] }));
  await page.route("**/api/admin/workshop-calendar/1/*", (route) => route.fulfill({ json: { revision: 1, intervals: [], bookings: [booking] } }));
  await open(page, locale, "/workshop/bookings/visit", booking);
  await expect(name).toBeVisible();
  await open(page, locale, "/admin/workshop-calendar", {});
  await expect(name).toBeVisible();
});

for (const locale of locales) test(`a collected order does not show its booked slot as the collection time in ${locale}`, async ({ page }) => {
  const pickup = { store_id: 1, starts_at: "2026-12-26T02:00:00Z", state: "collected" };
  await open(page, locale, `/orders/${id}`, { ...customerOrder, appointment: pickup });
  await expect(page.locator(".order-record").getByRole("status")).toHaveText(locale === "vi" ? "Đã nhận hàng" : "Collected");
  await expect(page.locator(".order-pickup time")).toHaveCount(0);
  await open(page, locale, `/admin/orders/${id}`, { ...deskOrder, pickup });
  await expect(page.locator("main").getByRole("status").filter({ hasText: locale === "vi" ? /^Đã nhận hàng$/ : /^collected$/ })).toBeVisible();
});

for (const locale of locales) test(`delivery dates are in the page's format in ${locale}`, async ({ page }) => {
  const date = locale === "vi" ? "26 thg 12, 2026" : "Dec 26, 2026";
  const aftercare = { ...customerOrder.aftercare, cancel_shipment_ids: ["parcel"] };
  await open(page, locale, `/orders/${id}`, { ...customerOrder, aftercare, shipments: [{ ...parcel, status: "preparing" }] });
  await expect(page.getByText(date)).toHaveCount(2);
  await open(page, locale, `/admin/orders/${id}`, { ...deskOrder, shipments: [parcel] });
  await expect(page.getByText(date)).toBeVisible();
});

test("the button that refreshes an order stands apart from the button of a form above it", async ({ page }) => {
  await open(page, "vi", `/orders/${id}`, { ...customerOrder, aftercare: { ...customerOrder.aftercare, cancel_pickup: true } });
  const cancel = page.getByRole("button", { name: "Hủy toàn bộ hàng nhận tại cửa hàng" });
  const refresh = page.getByRole("button", { name: "Cập nhật trạng thái" });
  await expect(cancel).toBeVisible();
  await expect(refresh).toBeVisible();
  const [cancelBox, refreshBox] = await Promise.all([cancel.boundingBox(), refresh.boundingBox()]);
  expect(refreshBox!.y - cancelBox!.y - cancelBox!.height).toBeGreaterThanOrEqual(8);
});

for (const locale of locales) test(`an order names its workshop visit in the page's language in ${locale}`, async ({ page }) => {
  const visit = { id: "visit", name: "Quick Check", name_en: "Quick Check", name_vi: "Kiểm tra nhanh", starts_at: "2099-06-01T03:00:00Z", state: "booked", net_minor: 190000 };
  await open(page, locale, `/orders/${id}`, { ...customerOrder, workshop: [visit] });
  await expect(page.getByRole("listitem").filter({ hasText: locale === "vi" ? "Kiểm tra nhanh" : "Quick Check" })).toBeVisible();
});

for (const locale of locales) test(`the desk names a confirmed order and says who decides on a return in ${locale}`, async ({ page }) => {
  const claim = { id: "claim", unit_id: "unit", status: "requested", reason: "Small", condition: null, verified_issue: null, inspection_reason: null };
  await open(page, locale, `/admin/orders/${id}`, { ...deskOrder, returns: [claim] });
  await expect(page.getByRole("status").filter({ hasText: locale === "vi" ? "Đã xác nhận" : "confirmed" })).toHaveCount(1);
  const waits = page.getByRole("note").filter({ hasText: locale === "vi" ? "Đang chờ quản trị viên xử lý." : "Waiting for an admin." });
  await expect(waits).toBeVisible();
  await open(page, locale, `/admin/orders/${id}`, { ...deskOrder, returns: [claim] }, "admin");
  await expect(page.getByRole("button", { name: locale === "vi" ? "Duyệt" : "Approve", exact: true })).toBeVisible();
  await expect(waits).toHaveCount(0);
});

for (const locale of locales) test(`cancelling an unpaid cash order promises no refund in ${locale}`, async ({ page }) => {
  const aftercare = { ...customerOrder.aftercare, cancel_pickup: true };
  await open(page, locale, `/orders/${id}`, { ...customerOrder, cash, aftercare });
  await page.getByRole("checkbox").check();
  await page.route(`**/api/orders/${id}/cancel`, (route) => route.fulfill({ json: {} }));
  await page.route(`**/api/orders/${id}`, (route) => route.fulfill({ json: { ...customerOrder, cancelled: true, cash: { ...cash, state: "void" } } }));
  const cancel = { name: locale === "vi" ? "Hủy toàn bộ hàng nhận tại cửa hàng" : "Cancel all goods for pickup" };
  await page.getByRole("button", cancel).click();
  await page.getByRole("alertdialog").getByRole("button", cancel).click();
  await expect(page.locator(".notice[data-tone=success]")).toHaveText(locale === "vi" ? "Đã ghi nhận hủy hàng. Bạn không phải trả tiền." : "Cancellation recorded. You have nothing to pay.");
});

for (const locale of locales) test(`only a signed-in customer gets the way back to the order list in ${locale}`, async ({ page }) => {
  let status = 200;
  await page.route("**/api/me", (route) => route.fulfill({ status, json: { email: "buyer@example.test", role: "customer" } }));
  const link = page.getByRole("link", { name: locale === "vi" ? "Xem đơn hàng của bạn" : "View your orders" });
  await open(page, locale, `/orders/${id}`, customerOrder);
  for (const path of [`/orders/${id}`, `/orders/${id}/result`]) {
    status = 200;
    await page.goto(path);
    await expect(link).toHaveAttribute("href", "/account");
    status = 401;
    const answered = page.waitForResponse("**/api/me");
    await page.reload();
    await answered;
    await expect(page.getByText(id, { exact: false })).toBeVisible();
    await expect(link).toHaveCount(0);
    await expect(page.getByRole("button", { name: locale === "vi" ? "Xong trên máy này" : "Done on this computer" })).toHaveCount(path.endsWith("result") ? 0 : 1);
  }
});

for (const locale of locales) test(`a home delivery names its recipient, address and phone on both order pages in ${locale}`, async ({ page }) => {
  const delivery = { name: "Trần Bình", address: "12 Lê Lợi, Phường Sài Gòn, Thành phố Hồ Chí Minh", phone: "0900 000 000" };
  const to = `${locale === "vi" ? "Giao đến" : "Deliver to"}: `;
  await open(page, locale, `/orders/${id}`, { ...customerOrder, delivery });
  await expect(page.getByText(`${to}${delivery.name} · ${delivery.address} · ${delivery.phone}`)).toBeVisible();
  await open(page, locale, `/admin/orders/${id}`, { ...deskOrder, delivery });
  const contact = page.locator(".desk-order-contact");
  for (const [label, value] of [
    [locale === "vi" ? "Người nhận" : "Recipient", delivery.name],
    [locale === "vi" ? "Giao đến" : "Deliver to", delivery.address],
    [locale === "vi" ? "Điện thoại" : "Phone", delivery.phone],
  ]) {
    const pair = contact.locator("dl > div").filter({ has: page.getByRole("term").filter({ hasText: label }) });
    const detail = pair.getByRole("definition");
    await expect(detail).toBeVisible();
    await expect(detail).toHaveText(value);
  }
});

for (const locale of locales) test(`the cash notice says where the expected day stands in ${locale}`, async ({ page }) => {
  const vi = locale === "vi";
  const due = { method: "cash_delivery", state: "cash_due", amount_minor: 850000, currency: "VND" };
  const parcel = { id: "parcel", store_id: 1, status: "preparing", promised_on: "2026-12-24", tracking: null, cash_delivery_attempts: 0 };
  const notice = page.locator(".notice[data-tone=info]");
  await open(page, locale, `/orders/${id}`, { ...customerOrder, cash: due, shipments: [parcel] });
  await expect(notice).toContainText(vi ? "Ngày dự kiến giao nằm ở mục Giao hàng bên dưới." : "The expected day is under Shipments below.");
  await expect(page.getByRole("heading", { name: vi ? "Giao hàng" : "Shipments", exact: true })).toBeVisible();
  // After checkout the page shows no parcel, only the link to the order.
  await page.goto(`/orders/${id}/result`);
  await expect(notice).toContainText(vi ? "Ngày dự kiến giao có trong chi tiết đơn hàng." : "The expected day is in the order details.");
  await expect(page.getByRole("link", { name: vi ? "Xem đơn hàng" : "View order" })).toBeVisible();
});

for (const locale of locales) test(`the headline says what became of a delivery that failed in ${locale}`, async ({ page }) => {
  const vi = locale === "vi";
  const parcel = { id: "parcel", store_id: 1, promised_on: "2026-12-24", tracking: null, cash_delivery_attempts: 1 };
  const cash = { method: "cash_delivery", state: "void", amount_minor: 850000, currency: "VND" };
  const missed = vi ? "Lần giao đầu không gặp bạn." : "We missed you on the first visit.";
  const ended = vi ? "Đã hủy. Không giao được hàng nên chúng tôi sẽ không giao lại." : "Cancelled. The parcel could not be delivered and we will not send it again.";
  const headline = page.locator("p[role=status]").first();
  await page.route("**/trips", (route) => route.fulfill({ json: { deliveries: [] } }));
  await open(page, locale, `/orders/${id}`, { ...customerOrder, payment_status: "paid", shipments: [{ ...parcel, status: "shipped" }] });
  await expect(headline).toContainText(missed);
  for (const paid of [{ payment_status: "paid" }, { cash }]) {
    await open(page, locale, `/orders/${id}`, { ...customerOrder, ...paid, cancelled: true, shipments: [{ ...parcel, status: "returning" }] });
    await expect(headline).toHaveText(ended);
  }
  // Back at the store: the list says where it is, the headline still says why.
  await open(page, locale, `/orders/${id}`, { ...customerOrder, payment_status: "paid", cancelled: true, shipments: [{ ...parcel, status: "returned" }] });
  await expect(headline).toHaveText(ended);
  // Of two parcels only the list says which one it was.
  await open(page, locale, `/orders/${id}`, { ...customerOrder, payment_status: "paid", shipments: [{ ...parcel, status: "returning" }, { ...parcel, id: "other", status: "delivered" }] });
  await expect(headline).not.toContainText(vi ? "Không giao được" : "could not be delivered");
});

test("order detail surfaces pending returns and retains the last order on a transport failure", async ({ page }) => {
  test.setTimeout(60_000);
  await page.addInitScript(() => localStorage.setItem("tori-locale", "vi"));
  const path = `/orders/${id}`;
  let response = 200;
  const json = { ...customerOrder, payment_status: "paid",
    appointment: { state: "collected", starts_at: null }, pickup_store_id: 1,
    lines: [{ id: "line", name: "Xe thử", options: {}, quantity: 1, unit_minor: 850000,
      photos: [{ url: "/cutouts/trek-domane-al-2-gen-4.webp", alt_vi: "Ảnh xe thử", alt_en: "Demo bike photo" }] }],
    units: [{ id: "unit", line_id: "line", shipment_id: null, net_minor: 850000, disposition: "active" }],
    aftercare: { ...customerOrder.aftercare,
      return_units: [{ unit_id: "unit", cutoff_at: "2099-01-01T00:00:00Z", change_of_mind: true }],
      return_claims: [{ id: "claim", unit_id: "unit", requested_at: "2026-12-20T02:00:00Z", status: "requested" }] },
  };
  await page.route(`**/api${path}`, (route) => route.fulfill({ status: response, json }));
  await page.route(`**/api${path}/warranty`, (route) => route.fulfill({ json: [{
    unit_id: "unit", line_id: "line", ordinal: 1, name: "Xe thử", size: null, received_at: "2026-12-20T02:00:00Z",
    serial: null, saved_with_order: true, terms: [], requests: [], can_request: false,
  }] }));
  await page.goto(path);
  await expect(page.getByRole("heading", { name: "Đơn hàng E0AF9251" })).toBeFocused({ timeout: 25_000 });
  const product = page.locator(".order-goods > li");
  await expect(product.getByRole("link", { name: "Xe thử" })).toHaveAttribute("href", `/search?q=${encodeURIComponent("Xe thử")}`);
  await expect(product.getByRole("img", { name: "Ảnh xe thử" })).toBeVisible();
  await expect(product.getByText("Số lượng 1", { exact: true })).toBeVisible();
  await expect(product.getByText(/850\.000/)).toBeVisible();
  await expect(product.getByRole("heading", { name: "Bảo hành" })).toBeVisible();
  await expect(product.getByText("Xe thử", { exact: true })).toHaveCount(1);
  await expect(page.getByText("Đã nhận hàng", { exact: true })).toHaveCount(1);
  await expect(page.locator(".order-record")).toContainText("Yêu cầu trả hàng đang chờ duyệt.");
  await expect(page.getByText("Đơn hàng đã được xác nhận", { exact: true })).toHaveCount(0);
  await page.getByRole("link", { name: "Xem yêu cầu trả hàng" }).press("Enter");
  await expect(page.locator("#order-return-requests")).toBeFocused();
  await expect(page.locator(".order-new-return")).not.toHaveAttribute("open");
  response = 503;
  await page.getByRole("button", { name: "Cập nhật trạng thái" }).click();
  await expect(page.getByRole("alert")).toContainText("Không cập nhật được đơn hàng.");
  await expect(page.getByText("Đã nhận hàng", { exact: true })).toBeVisible();
});

test("result links to the confirmed order and refused routes reveal no order details", async ({ page }) => {
  test.setTimeout(60_000);
  await page.addInitScript(() => localStorage.setItem("tori-locale", "vi"));
  const path = `/orders/${id}`;
  let response = 200;
  await page.route(`**/api${path}`, (route) => route.fulfill({ status: response, json: { ...customerOrder, payment_status: "paid" } }));
  await page.goto(`${path}/result`);
  await expect(page.getByRole("heading", { name: "Đơn hàng đã được xác nhận" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Xem đơn hàng" })).toHaveAttribute("href", path);
  await expect(page.getByRole("button", { name: "Cập nhật trạng thái" })).toHaveCount(0);
  for (const status of [401, 404]) {
    response = status;
    await page.goto(path + (status === 401 ? "/result?status=paid" : ""));
    await expect(page.getByRole("heading", { name: status === 401 ? "Chưa kiểm tra được kết quả" : "Không thể mở đơn hàng." })).toBeVisible();
    await expect(page.getByRole("main")).not.toContainText("E0AF9251");
    await expect(page.getByRole("link", { name: "Tra cứu đơn hàng" })).toHaveAttribute("href", "/account/order-access");
    await expect(page.getByRole("main").getByRole("link", { name: "Đăng nhập", exact: true })).toHaveAttribute("href", "/account/login");
    await expect(page.getByRole("button", { name: "Cập nhật trạng thái" })).toHaveCount(0);
  }
});
