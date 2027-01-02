import { spawnSync } from "node:child_process";
import { randomUUID } from "node:crypto";
import { expect, test, type Browser, type Page } from "@playwright/test";
import { painted } from "./painted";

test("shows the card hold and accepts a keyboard cancellation from either order page", async ({ page, isMobile }) => {
  const path = "/orders/card-hold";
  const until = "2099-01-02T10:00:00Z";
  const order = { id: "card-hold", order_id: "card-hold", state: "pending", revision: 1, payment_status: "unpaid", card_hold_until: until, currency: "VND", total_minor: 100_000, fee_minor: 0, discount_minor: 0, lines: [], units: [], shipments: [], refunds: [], workshop: [], transfers: [] };
  await page.emulateMedia({ colorScheme: isMobile ? "dark" : "light", reducedMotion: "reduce" });
  await page.route("**/api/me", (route) => route.fulfill({ json: { role: "customer", email: "buyer@example.test" } }));
  await page.route("**/api/me/orders", (route) => route.fulfill({ json: [order] }));
  await page.route(`**/api${path}`, (route) => route.fulfill({ json: order }));
  await page.route(`**/api${path}/cancel`, (route) => {
    expect(route.request().postDataJSON()).toEqual({ revision: 1, pending_card: true });
    expect(route.request().headers()["idempotency-key"]).toBeTruthy();
    Object.assign(order, { state: "checking", payment_status: "checking", card_hold_until: null, revision: 2 });
    return route.fulfill({ json: { revision: 2 } });
  });
  for (const url of ["/account", path]) {
    Object.assign(order, { state: "pending", payment_status: "unpaid", card_hold_until: until, revision: 1 });
    await page.goto(url);
    await expect(page.getByText(/Giữ hàng đến/).locator("time")).toHaveAttribute("datetime", until);
    await page.getByRole("button", { name: "Hủy đơn hàng", exact: true }).focus();
    await page.keyboard.press("Enter");
    const dialog = page.getByRole("alertdialog", { name: "Hủy đơn chưa thanh toán?" });
    await dialog.getByRole("button", { name: "Hủy đơn hàng", exact: true }).focus();
    await page.keyboard.press("Enter");
    await expect(page.getByText(/Đã gửi yêu cầu hủy/)).toBeFocused();
    await expect(page.getByText(/Giữ hàng đến/)).toHaveCount(0);
  }
});

test("offers only available pickup times at or after the arrived order's cutoff", async ({ page }) => {
  const path = "/orders/arrived-bike";
  const cutoff = "2027-01-12T09:00:00+07:00";
  await page.route(`**/api${path}`, (route) => route.fulfill({ json: {
    id: "arrived-bike", state: "kept", payment_status: "paid", revision: 3, currency: "VND", total_minor: 250_000, fee_minor: 0, discount_minor: 0,
    appointment: null, pickup_store_id: 7, can_book: true, pickup_earliest_at: cutoff,
    lines: [], units: [], shipments: [], workshop: [], transfers: [{ id: "bike", status: "arrived" }], refunds: [],
    aftercare: { cancel_pickup: false, cancel_shipment_ids: [], return_units: [], return_claims: [] },
  } }));
  await page.route("**/api/pickup-slots?store_id=7", (route) => route.fulfill({ json: [
    { id: 11, available: 1, starts_at: "2027-01-12T01:59:00Z" },
    { id: 12, available: 1, starts_at: "2027-01-12T02:00:00Z" },
    { id: 13, available: 0, starts_at: "2027-01-12T03:00:00Z" },
  ] }));
  await page.route("**/api/stores", (route) => route.fulfill({ json: [{ id: 7, code: "HCMC", name_vi: "Thành phố Hồ Chí Minh", name_en: "Ho Chi Minh City" }] }));
  await page.goto(path);
  await expect(page.getByText("Nhận tại cửa hàng: TP. Hồ Chí Minh")).toBeVisible();
  const times = page.getByRole("combobox", { name: "Chọn giờ nhận hàng" });
  await expect(times.locator('option[value="12"]')).toHaveCount(1);
  await expect(times.locator('option:not([value=""])')).toHaveCount(1);
});

for (const { locale, held } of [
  { locale: "vi", held: "Chưa xác nhận đã hoàn tiền — cửa hàng đang kiểm tra" },
  { locale: "en", held: "Refund not confirmed — the store is checking it" },
]) {
  test(`tells the customer that the store checks a held refund in ${locale}`, async ({ page }) => {
    const path = "/orders/held-refund";
    await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
    await page.route(`**/api${path}`, (route) => route.fulfill({ json: {
      id: "held-refund", state: "kept", payment_status: "paid", cancelled: false, revision: 3, currency: "VND", total_minor: 250_000, fee_minor: 0, discount_minor: 0,
      appointment: null, pickup_store_id: null, can_book: false, lines: [], units: [], shipments: [], workshop: [], transfers: [],
      refunds: ["needs_review", "blocked"].map((status) => ({ amount_minor: 100_000, status, includes_delivery_fee: false })),
      aftercare: { cancel_pickup: false, cancel_shipment_ids: [], return_units: [], return_claims: [] },
    } }));
    await page.goto(path);
    await expect(page.getByText(held)).toHaveCount(2);
  });
}

test("selects only eligible shipment and received unit, reviewing the order after a stale edit", async ({ page }, info) => {
  const path = "/orders/aftercare-browser-fixture";
  const returnedUnit = { unit_id: "bike-one", cutoff_at: "2027-01-20T17:00:00Z", change_of_mind: true };
  const order = {
    id: "aftercare-browser-fixture", state: "kept", payment_status: "paid", revision: 4, currency: "VND", total_minor: 29_630_000, fee_minor: 50_000, discount_minor: 0,
    appointment: null, pickup_store_id: null, can_book: false,
    lines: [{ id: "bike", name: "Giant Escape Disc 2", quantity: 2, size: "M", finish: "Asphalt Green", options: { size: "M", finish: "Asphalt Green" } }],
    units: [
      { id: "bike-one", line_id: "bike", shipment_id: "received", disposition: "active", net_minor: 14_790_000 },
      { id: "bike-two", line_id: "bike", shipment_id: "unsent", disposition: "active", net_minor: 14_790_000 },
    ],
    shipments: [
      { id: "received", status: "delivered", promised_on: "2027-01-11", delivered_at: "2027-01-10T03:00:00Z", tracking: "TRACK" },
      { id: "unsent", status: "preparing", promised_on: "2027-01-12", tracking: null },
    ],
    workshop: [],
    transfers: [], refunds: [] as { amount_minor: number; status: string; includes_delivery_fee: boolean }[],
    aftercare: {
      cancel_pickup: false, cancel_shipment_ids: ["unsent"], return_units: [returnedUnit],
      return_claims: [] as { id: string; unit_id: string; status: string; requested_at: string }[],
    },
  };
  await page.route(`**/api${path}`, (route) => route.fulfill({ json: order }));
  const cancelKeys: string[] = [];
  await page.route(`**/api${path}/cancel`, (route) => {
    cancelKeys.push(route.request().headers()["idempotency-key"]);
    if (cancelKeys.length === 1) {
      expect(route.request().postDataJSON()).toEqual({ revision: 4, shipment_ids: ["unsent"] });
      order.revision = 5;
      return route.fulfill({ status: 409, json: { detail: { code: "order_changed", revision: 5 } } });
    }
    expect(route.request().postDataJSON()).toEqual({ revision: 5, shipment_ids: ["unsent"] });
    order.revision = 6;
    order.shipments[1].status = "cancelled";
    order.aftercare.cancel_shipment_ids = [];
    order.refunds.push({ amount_minor: 14_790_000, status: "due", includes_delivery_fee: false });
    return route.fulfill({ json: { revision: 6, refund_minor: 14_790_000, refund_pending: true } });
  });
  await page.route(`**/api${path}/returns`, (route) => {
    expect(route.request().headers()["idempotency-key"]).toBeTruthy();
    expect(route.request().postDataJSON()).toEqual({ revision: 6, unit_ids: ["bike-one"], reason: "Wrong size ordered", issue: "change_of_mind" });
    order.revision = 7;
    order.aftercare.return_units = [];
    order.aftercare.return_claims = [{ id: "claim", unit_id: "bike-one", status: "requested", requested_at: "2027-01-13T05:00:00Z" }];
    return route.fulfill({ status: 201, json: { claim_ids: ["claim"] } });
  });
  await page.goto(path);
  const bike = page.locator(".order-item").filter({ has: page.getByRole("link", { name: "Giant Escape Disc 2", exact: true }) });
  await expect(bike).toContainText("Cỡ M, Asphalt Green");
  await expect(bike.getByText("Số lượng 2", { exact: true })).toBeVisible();
  const delivered = page.getByRole("listitem").filter({ hasText: "TRACK" });
  await expect(delivered.locator("time")).toHaveAttribute("datetime", "2027-01-10T03:00:00Z");
  await expect(delivered).not.toContainText("Dự kiến");
  await expect(page.getByRole("listitem").filter({ hasText: /Kiện hàng 2 ·/ })).toContainText("Dự kiến");
  await delivered.scrollIntoViewIfNeeded();
  await page.screenshot({ path: info.outputPath("delivered.png") });
  const shipment = page.getByRole("checkbox", { name: /Kiện hàng 2.*Món 2/ });
  const confirm = page.getByRole("checkbox", { name: "Tôi muốn hủy các món hàng này" });
  const cancel = page.getByRole("button", { name: "Hủy các kiện hàng đã chọn" });
  await expect(page.getByRole("checkbox", { name: /Kiện hàng 1/ })).toHaveCount(0);
  await shipment.check();
  await confirm.check();
  await cancel.click();
  const question = page.getByRole("alertdialog", { name: "Hủy và nhận lại 14.790.000", exact: false });
  await expect(question).toHaveAccessibleDescription(/14\.790\.000.*Không thể hoàn tác/);
  await question.getByRole("button", { name: "Giữ hàng" }).click();
  await expect(question).toHaveCount(0);
  expect(cancelKeys).toHaveLength(0);
  // By keyboard alone: open, step back, open again, confirm.
  await expect(cancel).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(question).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(cancel).toBeFocused();
  expect(cancelKeys).toHaveLength(0);
  await page.keyboard.press("Enter");
  await question.getByRole("button", { name: "Hủy các kiện hàng đã chọn" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("alert")).toContainText("Đơn hàng hoặc điều kiện đã thay đổi");
  await expect(cancel).toBeDisabled();
  await shipment.check();
  await confirm.check();
  await cancel.click();
  await question.getByRole("button", { name: "Hủy các kiện hàng đã chọn" }).click();
  await expect(page.getByText(/Chờ hoàn tiền — chưa hoàn/)).toBeVisible();
  await expect(page.getByText(/^Đã ghi nhận hủy hàng\./)).toBeFocused();
  expect(cancelKeys[0]).not.toEqual(cancelKeys[1]);
  await page.getByRole("combobox", { name: "Loại yêu cầu trả hàng" }).selectOption("change_of_mind");
  await expect(page.getByRole("checkbox", { name: /Giant Escape Disc 2.*Món 2/ })).toHaveCount(0);
  await page.getByRole("checkbox", { name: /Giant Escape Disc 2 · Cỡ M, Asphalt Green · Món 1.*Hạn đổi ý/ }).check();
  const send = page.getByRole("button", { name: "Gửi yêu cầu trả hàng" });
  await expect(send).toBeDisabled();
  await page.getByRole("textbox", { name: "Lý do trả hàng" }).fill("Wrong size ordered");
  await send.click();
  await expect(page.getByText(/Giant Escape Disc 2.*Món 1.*Chờ xem xét/)).toBeVisible();
  await expect(page.getByText("Đã nhận yêu cầu trả hàng. Việc gửi yêu cầu không đồng nghĩa với hoàn tiền.")).toBeVisible();
  order.refunds[0].status = "succeeded";
  await page.getByRole("button", { name: "Cập nhật trạng thái" }).click();
  await expect(page.getByText(/Đã hoàn tiền/)).toBeVisible();
  await expect(page.getByText(/Chờ hoàn tiền — chưa hoàn/)).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
});

async function placeCapturedOrder(page: Page, origin: string, cart: { checkout_id: string; revision: number }, delivery = false) {
  const headers = { Origin: origin };
  const quote = await page.request.post("/api/quotes", {
    headers,
    data: {
      checkout_id: cart.checkout_id, revision: cart.revision, locale: "vi",
      ...(delivery ? { delivery_locality: "e2e-aftercare", delivery_address: "Fixture delivery address" } : {}),
    },
  });
  expect(quote.status(), await quote.text()).toBe(201);
  const placement = await page.request.post("/api/orders", {
    headers: { ...headers, "Idempotency-Key": randomUUID() },
    data: {
      checkout_id: cart.checkout_id, revision: cart.revision, quote_id: (await quote.json()).quote_id,
      name: "Aftercare Buyer", email: "aftercare-buyer@example.test", phone: "0900000000",
    },
  });
  expect(placement.status(), await placement.text()).toBe(201);
  const { order_id: id } = await placement.json();
  const path = `/orders/${id}`;
  const capture = await page.request.post(`/api/e2e${path}/capture`, { headers });
  expect(await capture.json()).toEqual({ state: "kept" });
  return path;
}

async function placeShipmentOrder(page: Page, origin: string, quantity: number, sku = "TORI-WAHOO-RPM-CADENCE-SENSOR-1") {
  const cart = await page.request.get("/api/cart");
  const currentCart = await cart.json();
  const edit = await page.request.put(`/api/cart/lines/${sku}`, {
    headers: { Origin: origin }, data: { checkout_id: currentCart.checkout_id, revision: currentCart.revision, quantity },
  });
  expect(edit.ok(), await edit.text()).toBe(true);
  return placeCapturedOrder(page, origin, await edit.json(), true);
}

async function staffContext(browser: Browser, baseURL: string, email = "aftercare-staff@example.test") {
  const staff = await browser.newContext({ baseURL });
  const login = await staff.request.post("/api/auth/login", {
    headers: { Origin: baseURL }, data: { email, password: "aftercare-fixture" },
  });
  expect(login.status(), await login.text()).toBe(200);
  return staff;
}

async function deliver(browser: Browser, baseURL: string, path: string, id: string) {
  const staff = await staffContext(browser, baseURL);
  try {
    const headers = { Origin: baseURL };
    const shipment = `/api/admin${path}/shipments/${id}`;
    const dispatch = await staff.request.post(`${shipment}/dispatch`, { headers, data: { tracking: "E2E-DELIVERY" } });
    expect(dispatch.status(), await dispatch.text()).toBe(200);
    const delivery = await staff.request.post(`${shipment}/deliver`, { headers });
    expect(delivery.status(), await delivery.text()).toBe(200);
  } finally {
    await staff.close();
  }
}

async function openOrderDetails(page: Page, path: string) {
  await page.goto(`${path}/result`);
  await page.getByRole("link", { name: "Xem đơn hàng", exact: true }).focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(path);
  await expect(page.getByRole("heading", { name: /^Đơn hàng [A-Z0-9]{8}$/ })).toBeVisible();
}

test("cancels an unsent shipment from a persisted order", async ({ page, baseURL, isMobile }) => {
  await page.emulateMedia({ reducedMotion: "reduce", colorScheme: isMobile ? "dark" : "light" });
  const path = await placeShipmentOrder(page, baseURL!, 1);
  const before = await (await page.request.get(`/api${path}`)).json();
  expect(before.shipments).toMatchObject([{ status: "preparing" }]);
  await openOrderDetails(page, path);
  await page.getByRole("checkbox", { name: /Kiện hàng 1.*Món 1/ }).check();
  await page.getByRole("checkbox", { name: "Tôi muốn hủy các món hàng này" }).check();
  await page.getByRole("button", { name: "Hủy các kiện hàng đã chọn" }).click();
  // The last parcel takes the delivery fee back with it.
  const question = page.getByRole("alertdialog");
  await expect(question).toContainText(`${before.total_minor.toLocaleString("vi-VN")}`);
  await question.getByRole("button", { name: "Hủy các kiện hàng đã chọn" }).click();
  await expect(page.getByRole("status").getByText(/Đã ghi nhận hủy hàng/)).toBeVisible();
  await page.reload();
  await expect(page.getByRole("status").getByText("Đã hủy", { exact: true })).toBeVisible();
  await expect(page.getByText(/Chờ hoàn tiền — chưa hoàn/)).toBeVisible();
  await expect(page.getByRole("checkbox", { name: /Kiện hàng 1/ })).toHaveCount(0);
  expect(await (await page.request.get(`/api${path}`)).json()).toMatchObject({
    revision: before.revision + 1,
    shipments: [{ id: before.shipments[0].id, status: "cancelled" }],
    aftercare: { cancel_shipment_ids: [] },
    refunds: [{ amount_minor: before.total_minor, status: "due", includes_delivery_fee: true }],
  });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
});

test("requests a return for only the selected delivered unit", async ({ page, browser, baseURL, isMobile }) => {
  await page.emulateMedia({ reducedMotion: "reduce", colorScheme: isMobile ? "dark" : "light" });
  const path = await placeShipmentOrder(page, baseURL!, 2);
  const before = await (await page.request.get(`/api${path}`)).json();
  expect(before.shipments).toMatchObject([{ status: "preparing" }]);
  expect(before.units).toHaveLength(2);
  expect(before.units[0].line_id).toBe(before.units[1].line_id);
  await deliver(browser, baseURL!, path, before.shipments[0].id);
  await openOrderDetails(page, path);
  await expect(page.getByText(/Đã giao.*E2E-DELIVERY/)).toBeVisible();
  await expect(page.getByText(/Đã giao.*Dự kiến/)).toHaveCount(0);
  await expect(page.getByRole("checkbox", { name: /Kiện hàng 1/ })).toHaveCount(0);
  await page.getByRole("combobox", { name: "Loại yêu cầu trả hàng" }).selectOption("change_of_mind");
  await expect(page.getByRole("checkbox", { name: /Món 1.*Hạn đổi ý/ })).not.toBeChecked();
  await page.getByRole("checkbox", { name: /Món 2.*Hạn đổi ý/ }).check();
  await page.getByRole("textbox", { name: "Lý do trả hàng" }).fill("One unit is no longer needed");
  await page.getByRole("button", { name: "Gửi yêu cầu trả hàng" }).click();
  await expect(page.getByRole("status").getByText(/Đã nhận yêu cầu trả hàng/)).toBeVisible();
  await page.reload();
  await expect(page.getByText(/Món 2.*Chờ xem xét/)).toBeVisible();
  expect(await (await page.request.get(`/api${path}`)).json()).toMatchObject({
    shipments: [{ id: before.shipments[0].id, status: "delivered" }],
    aftercare: {
      return_claims: [{ unit_id: before.units[1].id, status: "requested" }],
      return_units: [{ unit_id: before.units[0].id }],
    },
    refunds: [],
  });
  await page.getByRole("button", { name: "Rút yêu cầu" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Giữ yêu cầu" }).click();
  await expect(page.getByRole("alertdialog")).toHaveCount(0);
  await expect(page.getByText(/Món 2.*Chờ xem xét/)).toBeVisible();
  await page.getByRole("button", { name: "Rút yêu cầu" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Rút yêu cầu" }).click();
  await expect(page.getByRole("status").getByText("Đã rút yêu cầu.")).toBeVisible();
  await page.reload();
  await expect(page.getByText(/Món 2.*Đã rút/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Rút yêu cầu" })).toHaveCount(0);
  expect((await (await page.request.get(`/api${path}`)).json()).aftercare.return_units).toHaveLength(2);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
});

test("sends photos of a fault that only the customer and the shop can open", async ({ page, browser, baseURL, isMobile }) => {
  test.skip(!!spawnSync("magick", ["-version"]).error && !!spawnSync("convert", ["-version"]).error, "ImageMagick is not installed");
  await page.emulateMedia({ reducedMotion: "reduce", colorScheme: isMobile ? "dark" : "light" });
  const path = await placeShipmentOrder(page, baseURL!, 1);
  const before = await (await page.request.get(`/api${path}`)).json();
  await deliver(browser, baseURL!, path, before.shipments[0].id);
  await openOrderDetails(page, path);
  await painted(page);
  const picture = await page.screenshot();
  const file = (name: string, buffer = picture) => ({ name, mimeType: "image/png", buffer });
  await page.getByRole("combobox", { name: "Loại yêu cầu trả hàng" }).selectOption("faulty");
  await page.getByRole("checkbox", { name: /Món 1/ }).check();
  await page.getByRole("textbox", { name: "Lý do trả hàng" }).fill("Cracked");
  const photos = page.getByLabel(/Ảnh chỗ lỗi/);
  const send = page.getByRole("button", { name: "Gửi yêu cầu trả hàng" });
  await photos.setInputFiles(["1.png", "2.png", "3.png", "4.png"].map((name) => file(name)));
  await expect(page.getByRole("alert")).toHaveText("Chọn tối đa 3 ảnh và chỉ một món.");
  await expect(send).toBeDisabled();
  await photos.setInputFiles([file("1.png", Buffer.from("not a photo"))]);
  await send.click();
  await expect(page.getByRole("alert")).toContainText("Có ảnh không đọc được");
  await photos.setInputFiles([file("1.png"), file("2.png")]);
  await send.click();
  await expect(page.getByRole("status").getByText(/Đã nhận yêu cầu trả hàng/)).toBeVisible();
  const shown = page.getByRole("img", { name: /^Ảnh \d$/ });
  await expect(shown).toHaveCount(2);
  await shown.first().scrollIntoViewIfNeeded();
  await expect.poll(() => shown.first().evaluate((image: HTMLImageElement) => image.naturalWidth)).toBeGreaterThan(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
  const address = (await shown.first().getAttribute("src"))!;
  const stranger = await browser.newContext({ baseURL });
  const staff = await staffContext(browser, baseURL!);
  try {
    expect((await stranger.request.get(address)).status()).toBe(401);
    const desk = await staff.newPage();
    await desk.goto(`/admin${path}`);
    const fault = desk.getByRole("img", { name: /^(Ảnh lỗi|Fault photo) \d$/ });
    await expect(fault).toHaveCount(2);
    await fault.first().scrollIntoViewIfNeeded();
    await expect.poll(() => fault.first().evaluate((image: HTMLImageElement) => image.naturalWidth)).toBeGreaterThan(0);
  } finally {
    await staff.close();
    await stranger.close();
  }
});

test("sends photos with a warranty request that only the customer and the shop can open", async ({ page, browser, baseURL, isMobile }) => {
  test.skip(!!spawnSync("magick", ["-version"]).error && !!spawnSync("convert", ["-version"]).error, "ImageMagick is not installed");
  await page.emulateMedia({ reducedMotion: "reduce", colorScheme: isMobile ? "dark" : "light" });
  const path = await placeShipmentOrder(page, baseURL!, 1);
  const before = await (await page.request.get(`/api${path}`)).json();
  await deliver(browser, baseURL!, path, before.shipments[0].id);
  await openOrderDetails(page, path);
  await painted(page);
  const picture = await page.screenshot();
  await page.getByText("Gửi yêu cầu bảo hành").click();
  await page.getByLabel("Mô tả lỗi").fill("Vỏ bị nứt");
  await page.getByLabel("Tệp ảnh chỗ lỗi").setInputFiles(["1.png", "2.png"].map((name) => ({ name, mimeType: "image/png", buffer: picture })));
  await page.getByRole("button", { name: "Gửi yêu cầu", exact: true }).click();
  await expect(page.getByText("Đã gửi yêu cầu. Cửa hàng sẽ trả lời ngay tại đây.")).toBeFocused();
  const shown = page.getByRole("button", { name: /^Phóng to: Ảnh lỗi \d$/ }).locator("img");
  await expect(shown).toHaveCount(2);
  await shown.first().scrollIntoViewIfNeeded();
  await expect.poll(() => shown.first().evaluate((image: HTMLImageElement) => image.naturalWidth)).toBeGreaterThan(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
  const address = (await shown.first().getAttribute("src"))!;
  const stranger = await browser.newContext({ baseURL });
  const staff = await staffContext(browser, baseURL!);
  try {
    expect((await stranger.request.get(address)).status()).toBe(401);
    const desk = await staff.newPage();
    await desk.goto(`/admin${path}`);
    await desk.getByRole("button", { name: /^(Phóng to: Ảnh lỗi|Enlarge: Fault photo) 1$/ }).click();
    const large = desk.getByRole("dialog").getByRole("img");
    await expect.poll(() => large.evaluate((image: HTMLImageElement) => image.naturalWidth)).toBeGreaterThan(0);
  } finally {
    await staff.close();
    await stranger.close();
  }
});

test("swaps a delivered helmet for its other colour without moving money", async ({ page, browser, baseURL, isMobile }) => {
  await page.emulateMedia({ reducedMotion: "reduce", colorScheme: isMobile ? "dark" : "light" });
  const path = await placeShipmentOrder(page, baseURL!, 1, "TORI-GIANT-PATH-MIPS-1");
  const before = await (await page.request.get(`/api${path}`)).json();
  await deliver(browser, baseURL!, path, before.shipments[0].id);
  await openOrderDetails(page, path);
  await page.getByRole("combobox", { name: "Loại yêu cầu trả hàng" }).selectOption("exchange");
  await page.getByRole("radio", { name: /Cỡ M\/L 53-61CM, .+ · Món 1.*Hạn đổi ý/ }).check();
  await page.getByRole("textbox", { name: "Lý do trả hàng" }).fill("Other colour");
  const send = page.getByRole("button", { name: "Gửi yêu cầu trả hàng" });
  await expect(send).toBeDisabled();
  await page.getByRole("combobox", { name: "Cỡ hoặc màu mới" }).selectOption("TORI-GIANT-PATH-MIPS-2");
  await send.click();
  await expect(page.getByRole("status").getByText(/Đã nhận yêu cầu đổi hàng/)).toBeVisible();
  await expect(page.getByText(/Chờ xem xét.*Đổi sang/)).toBeVisible();
  const admin = await staffContext(browser, baseURL!, "delivery-admin@example.test");
  const staff = await staffContext(browser, baseURL!);
  try {
    for (const context of [admin, staff]) await context.addInitScript(() => localStorage.setItem("tori-locale", "en"));
    const office = await admin.newPage();
    await office.goto(`/admin${path}`);
    await office.getByRole("textbox", { name: "Reason" }).fill("In stock");
    await office.getByRole("button", { name: "Approve and hold new item" }).click();
    await expect(office.getByText(/New item: TORI-GIANT-PATH-MIPS-2.*Phantom Green.*held until/)).toBeVisible();
    await page.reload();
    await expect(page.getByText(/Đã duyệt.*giữ cho bạn đến/)).toBeVisible();
    const desk = await staff.newPage();
    await desk.goto(`/admin${path}`);
    await desk.getByRole("textbox", { name: "Reason" }).fill("Like new");
    await desk.getByRole("combobox", { name: "Condition" }).selectOption("saleable");
    await desk.getByRole("combobox", { name: "Verified issue" }).selectOption("unused");
    await desk.getByRole("button", { name: "Receive return" }).click();
    // Two colours share a name: the desk needs the code of the old item. The demo stock has no verified lot to show.
    await expect(desk.getByRole("heading", { name: /^Exchange · .+ · TORI-GIANT-PATH-MIPS-1$/ })).toBeVisible();
    await expect(desk.getByText(/New item: TORI-GIANT-PATH-MIPS-2.*Phantom Green · held$/)).toBeVisible();
    await desk.getByRole("textbox", { name: "Reason" }).fill("Given to the customer");
    await expect(desk.getByRole("button", { name: "Return instead of exchange" })).toHaveCount(0);
    await desk.getByRole("button", { name: "New item handed over" }).click();
    await expect(desk.getByText(/^exchanged/)).toBeVisible();
  } finally {
    await admin.close();
    await staff.close();
  }
  await page.reload();
  await expect(page.getByText(/Đã đổi.*Đổi sang/)).toBeVisible();
  const item = page.locator(".order-goods").getByRole("listitem").filter({ has: page.getByRole("link", { name: "Giant Path Mips", exact: true }) });
  await expect(item).toHaveCount(1);
  await expect(item.getByText("Cỡ M/L 53-61CM, Phantom Green", { exact: true })).toBeVisible();
  await expect(item.getByText("Số lượng 1", { exact: true })).toBeVisible();
  const after = await (await page.request.get(`/api${path}`)).json();
  expect(after).toMatchObject({ total_minor: before.total_minor, refunds: [] });
  expect(after.aftercare.return_units).toHaveLength(1);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
});

test("opens and cancels a persisted prepaid visit from the order", async ({ page, baseURL, isMobile }) => {
  const headers = { Origin: baseURL! };
  const cart = await (await page.request.get("/api/cart")).json();
  const stores = await (await page.request.get("/api/stores")).json() as { id: number; code: string }[];
  const day = new Date(Date.parse(cart.server_time) + ((isMobile ? 4 : 3) * 24 + 7) * 60 * 60 * 1000).toISOString().slice(0, 10);
  const service = await page.request.post("/api/cart/services", {
    headers, data: {
      checkout_id: cart.checkout_id, revision: cart.revision, service: "quick-check", store_id: stores.find((store) => store.code === "hcmc")!.id,
      starts_at: `${day}T08:00:00+07:00`,
    },
  });
  expect(service.status(), await service.text()).toBe(201);
  const path = await placeCapturedOrder(page, baseURL!, await service.json());
  const order = await (await page.request.get(`/api${path}`)).json();
  expect(order.workshop).toMatchObject([{ state: "booked", net_minor: 190_000 }]);
  await openOrderDetails(page, path);
  await expect(page.getByText(/Đã đặt lịch/)).toBeVisible();
  await page.getByRole("link", { name: "Quản lý lịch hẹn" }).click();
  const visit = order.workshop[0].id;
  await expect(page).toHaveURL(`/workshop/bookings/${visit}`);
  await expect(page.getByRole("heading", { name: "Lịch hẹn xưởng" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Đổi lịch" })).toBeEnabled();
  await expect(page.getByRole("button", { name: "Đổi lịch" })).toHaveAttribute("aria-expanded", "false");
  await page.getByRole("button", { name: "Hủy lịch hẹn" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Hủy lịch hẹn" }).click();
  await expect(page.getByRole("status").getByText("Đã hủy", { exact: true })).toBeVisible();
  expect(await (await page.request.get(`/api${path}`)).json()).toMatchObject({
    workshop: [{ id: visit, state: "cancelled_by_customer" }],
  });
});
