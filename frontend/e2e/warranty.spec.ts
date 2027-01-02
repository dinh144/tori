import { AxeBuilder } from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const order = "e0af9251-d199-4575-b2ca-59a20ae39ab2";
const frame = {
  part: { vi: "Khung xe", en: "Frame" }, term: 60, condition: { vi: "Cần phiếu bảo hành.", en: "Needs the warranty card." },
  source_url: "https://giant.vn/bao-hanh", read_on: "2026-12-23", vietnam: true,
};

for (const colorScheme of ["light", "dark"] as const) {
  test("product pages show the maker's terms with the source, or say none " + colorScheme, async ({ page }) => {
    const vi = colorScheme === "dark";
    await page.addInitScript((v) => localStorage.setItem("tori-locale", v ? "vi" : "en"), vi);
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    const warranty = page.getByRole("region", { name: vi ? "Bảo hành." : "Warranty." });
    await page.goto("/bikes/giant-escape-disc-2");
    await expect(warranty.getByText(vi ? "5 năm" : "5 years")).toBeVisible();
    await expect(warranty.getByRole("link", { name: "giant.vn" })).toHaveAttribute("href", "https://giant.vn/bao-hanh");
    await expect(warranty.getByText(vi ? /đọc ngày/ : /read on/)).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await page.goto("/gear/sahoo-le-saddle-bag");
    await expect(warranty.getByText(vi ? "Chưa ghi nhận bảo hành, hãy hỏi cửa hàng." : "No recorded warranty, ask the store.")).toBeVisible();
  });

  test("an order dates the warranty only from a known handover and term " + colorScheme, async ({ page }) => {
    const vi = colorScheme === "dark";
    await page.addInitScript((v) => localStorage.setItem("tori-locale", v ? "vi" : "en"), vi);
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    await page.route(`**/api/orders/${order}`, (route) => route.fulfill({ json: {
      id: order, state: "kept", payment_status: "paid", revision: 4, currency: "VND", total_minor: 100, fee_minor: 0, discount_minor: 0,
      appointment: null, pickup_store_id: null, can_book: false, lines: [], units: [], shipments: [], workshop: [], transfers: [], refunds: [],
      aftercare: { cancel_pickup: false, cancel_shipment_ids: [], return_units: [], return_claims: [] },
    } }));
    const unit = { line_id: "bike", name: "Giant Escape Disc 2", size: "M", saved_with_order: true, serial: null, requests: [], can_request: false };
    await page.route(`**/api/orders/${order}/warranty`, (route) => route.fulfill({ json: [
      { ...unit, unit_id: "one", ordinal: 1, received_at: "2026-12-20T03:00:00Z", terms: [
        { ...frame, ends_on: "2031-12-20" }, { ...frame, part: { vi: "Phuộc", en: "Fork" }, term: 12, ends_on: null },
      ] },
      { ...unit, unit_id: "two", ordinal: 2, received_at: null, terms: [{ ...frame, ends_on: null }] },
    ] }));
    await page.goto(`/orders/${order}`);
    await expect(page.getByRole("heading", { name: vi ? "Giant Escape Disc 2 · Cỡ M" : "Giant Escape Disc 2 · Size M" })).toBeVisible();
    await expect(page.getByText(vi ? "Khung xe: đến 20 thg 12, 2031" : "Frame: until Dec 20, 2031")).toBeVisible();
    await expect(page.getByText(vi ? /Phuộc: chưa xác định ngày hết hạn/ : /Fork: end date unknown/)).toBeVisible();
    await expect(page.getByText(vi ? "Chưa ghi nhận ngày bàn giao" : "No handover date recorded")).toBeVisible();
    await page.getByText(vi ? "Điều kiện bảo hành" : "Warranty terms").press("Enter");
    await expect(page.getByRole("link", { name: "giant.vn" })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  });
}

for (const colorScheme of ["light", "dark"] as const) {
  test("staff record and correct a frame serial " + colorScheme, async ({ page }) => {
    const vi = colorScheme === "dark";
    await page.addInitScript((v) => localStorage.setItem("tori-locale", v ? "vi" : "en"), vi);
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    await page.route("**/api/me", (route) => route.fulfill({ json: { email: "staff@example.test", role: "staff" } }));
    await page.route(`**/api/admin/orders/${order}`, (route) => route.fulfill({ json: {
      id: order, state: "kept", payment_reviews: [], operator_store_id: 1, shipments: [], transfers: [], returns: [], pickup: null, units: [],
    } }));
    const unit = { unit_id: "one", line_id: "bike", ordinal: 1, name: "Giant Escape Disc 2", size: "M", received_at: "2026-12-20T03:00:00Z",
      saved_with_order: true, terms: [], serial: null as string | null, can_record_serial: true, requests: [], can_request: false, next_steps: [] };
    await page.route(`**/api/admin/orders/${order}/warranty`, (route) => route.fulfill({ json: [unit] }));
    const sent: object[] = [];
    await page.route(`**/api/admin/orders/${order}/units/one/serial`, (route) => {
      sent.push(route.request().postDataJSON());
      if (sent.length === 2) return route.fulfill({ status: 409, json: { detail: { code: "serial_taken" } } });
      unit.serial = String(route.request().postDataJSON().serial);
      return route.fulfill({ json: { serial: unit.serial } });
    });
    await page.goto(`/admin/orders/${order}`);
    await expect(page.getByText(vi ? "Giant Escape Disc 2 · Cỡ M · #1" : "Giant Escape Disc 2 · Size M · #1")).toBeVisible();
    const field = page.getByLabel(vi ? "Số khung trên xe" : "Serial on the frame");
    await field.fill("K1234");
    await field.press("Enter");
    await expect(page.getByText(vi ? "Đã lưu." : "Saved.")).toBeVisible();
    await field.fill("K1235");
    const reason = page.getByLabel(vi ? "Lý do sửa" : "Reason for the correction");
    await expect(reason).toHaveAccessibleDescription(vi ? "Đừng ghi tên hay số điện thoại của khách." : "Do not write the customer's name or phone number.");
    await reason.fill("Typo");
    await page.getByRole("button", { name: vi ? "Sửa số khung" : "Correct serial" }).click();
    await expect(page.getByText(vi ? /đã thuộc về một xe khác/ : /already belongs to another bike/)).toBeVisible();
    expect(sent).toEqual([{ serial: "K1234", previous: null, reason: null }, { serial: "K1235", previous: "K1234", reason: "Typo" }]);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  });

  test("a customer reads the frame serial on my bikes " + colorScheme, async ({ page }) => {
    const vi = colorScheme === "dark";
    await page.addInitScript((v) => localStorage.setItem("tori-locale", v ? "vi" : "en"), vi);
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    const bike = { order_id: order, sku: "TORI-GIANT-ESCAPE-DISC-2-3", ordinal: 1, name: "Giant Escape Disc 2", active: false,
      size: "M", finish: "Asphalt Green", revision: 2, lot: "B12", received_at: "2026-12-01", media: null, events: [], notices: [], returns: [] };
    await page.route("**/api/me/bikes", (route) => route.fulfill({ json: [
      { ...bike, bike_unit_id: "one", serial: "K1234" }, { ...bike, bike_unit_id: "two", serial: null },
    ] }));
    await page.goto("/me/bikes");
    await expect(page.getByText(vi ? "Số khung: K1234" : "Frame serial: K1234")).toBeVisible();
    await expect(page.getByText(vi ? "Số khung: chưa ghi nhận" : "Frame serial: not recorded")).toBeVisible();
    const first = page.locator(".bike-record-links").first();
    await expect(first.getByRole("link", { name: vi ? "Bảo hành và yêu cầu bảo hành" : "Warranty and warranty requests" })).toHaveAttribute("href", `/orders/${order}`);
    await expect(first.getByRole("link", { name: vi ? "Phiếu bàn giao" : "Handover Card" })).toHaveAttribute("href", `/orders/${order}/handover`);
  });
}

for (const colorScheme of ["light", "dark"] as const) {
  test("a customer asks for warranty service and the store answers " + colorScheme, async ({ page }) => {
    const vi = colorScheme === "dark";
    await page.addInitScript((v) => localStorage.setItem("tori-locale", v ? "vi" : "en"), vi);
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    const request = { id: "ask", status: "requested", fault: "The headset creaks", note: null as string | null, requested_at: "2026-12-22T03:00:00Z", updated_at: "2026-12-22T03:00:00Z" };
    const unit = { unit_id: "one", line_id: "bike", ordinal: 1, name: "Giant Escape Disc 2", size: "M", received_at: "2026-12-20T03:00:00Z", serial: "K1234",
      saved_with_order: true, terms: [{ ...frame, ends_on: "2031-12-20" }], requests: [] as object[], can_request: true, can_record_serial: false, next_steps: [] as string[] };
    await page.route(`**/api/orders/${order}`, (route) => route.fulfill({ json: {
      id: order, state: "kept", payment_status: "paid", revision: 4, currency: "VND", total_minor: 100, fee_minor: 0, discount_minor: 0,
      appointment: null, pickup_store_id: null, can_book: false, lines: [], units: [], shipments: [], workshop: [], transfers: [], refunds: [],
      aftercare: { cancel_pickup: false, cancel_shipment_ids: [], return_units: [], return_claims: [] },
    } }));
    await page.route(`**/api/orders/${order}/warranty`, (route) => route.fulfill({ json: [unit] }));
    const keys: string[] = [];
    await page.route(`**/api/orders/${order}/warranty-requests`, (route) => {
      keys.push(route.request().headers()["idempotency-key"]);
      expect(route.request().postDataJSON()).toEqual({ unit_id: "one", fault: "The headset creaks" });
      if (keys.length === 1) return route.fulfill({ status: 503, json: {} });
      Object.assign(unit, { requests: [request], can_request: false, next_steps: ["accepted", "refused"] });
      return route.fulfill({ status: 201, json: { request_id: "ask" } });
    });
    await page.goto(`/orders/${order}`);
    await page.getByText(vi ? "Gửi yêu cầu bảo hành" : "Request warranty service").press("Enter");
    await page.getByLabel(vi ? "Mô tả lỗi" : "Describe the fault").fill("The headset creaks");
    await expect(page.locator(".order-warranty p[role=alert]")).toHaveCount(0);
    const send = page.getByRole("button", { name: vi ? "Gửi yêu cầu" : "Send request", exact: true });
    await send.click();
    await expect(page.getByText(vi ? /Hãy bấm gửi lại/ : /Send it again/)).toBeVisible();
    await send.click();
    await expect(page.getByText(vi ? "Đang chờ cửa hàng xem" : "Waiting for the store")).toBeVisible();
    await expect(send).toHaveCount(0);
    expect(keys).toEqual([keys[0], keys[0]]);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);

    await page.route("**/api/me", (route) => route.fulfill({ json: { email: "staff@example.test", role: "staff" } }));
    await page.route("**/api/admin/orders?*", (route) => route.fulfill({ json: [] }));
    await page.route("**/api/admin/warranty-requests", (route) => route.fulfill({ json: [{ ...request, order_id: order, name: unit.name }] }));
    await page.route(`**/api/admin/orders/${order}`, (route) => route.fulfill({ json: {
      id: order, state: "kept", payment_reviews: [], operator_store_id: 1, shipments: [], transfers: [], returns: [], pickup: null, units: [],
    } }));
    await page.route(`**/api/admin/orders/${order}/warranty`, (route) => route.fulfill({ json: [unit] }));
    const steps: object[] = [];
    await page.route(`**/api/admin/orders/${order}/warranty-requests/ask`, (route) => {
      steps.push(route.request().postDataJSON());
      if (steps.length === 1) return route.fulfill({ status: 409, json: { detail: { code: "reason_required" } } });
      request.status = "refused";
      request.note = "Bent in a fall";
      unit.next_steps = [];
      return route.fulfill({ json: request });
    });
    await page.goto("/admin/orders");
    await page.getByRole("link", { name: "Giant Escape Disc 2" }).click();
    await expect(page.getByText(vi ? "Khung xe: đến 20 thg 12, 2031" : "Frame: until Dec 20, 2031")).toBeVisible();
    await expect(page.getByRole("heading", { name: vi ? "Yêu cầu bảo hành · Giant Escape Disc 2 · Cỡ M · #1" : "Warranty request · Giant Escape Disc 2 · Size M · #1" })).toBeVisible();
    const refuse = page.getByRole("button", { name: vi ? "Từ chối" : "Refuse" });
    await refuse.click();
    await expect(page.getByText(vi ? /Hãy ghi lý do/ : /Write the reason/)).toBeVisible();
    await page.getByLabel(vi ? /Lời nhắn cho khách/ : /Message to the customer/).fill("Bent in a fall");
    await refuse.click();
    await expect(page.getByText(vi ? "Bị từ chối" : "Refused", { exact: true })).toBeVisible();
    expect(steps).toEqual([
      { previous: "requested", status: "refused", note: null }, { previous: "requested", status: "refused", note: "Bent in a fall" },
    ]);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);

    await page.goto(`/orders/${order}`);
    await expect(page.getByText(vi ? "Cửa hàng: Bent in a fall" : "Store: Bent in a fall")).toBeVisible();
  });
}

// One white pixel.
const pixel = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8/5+hHgAHggJ/PchI7wAAAABJRU5ErkJggg==", "base64");
const file = (name: string, mimeType = "image/png", buffer = pixel) => ({ name, mimeType, buffer });

for (const colorScheme of ["light", "dark"] as const) {
  test("a customer adds photos to a warranty request and staff enlarge them " + colorScheme, async ({ page }) => {
    const vi = colorScheme === "dark";
    await page.addInitScript((v) => localStorage.setItem("tori-locale", v ? "vi" : "en"), vi);
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    const request = { id: "ask", status: "requested", fault: "The frame is cracked", note: null, requested_at: "2026-12-22T03:00:00Z", photos: ["p1", "p2"] };
    const unit = { unit_id: "one", line_id: "bike", ordinal: 1, name: "Giant Escape Disc 2", size: "M", received_at: "2026-12-20T03:00:00Z", serial: "K1234",
      saved_with_order: true, terms: [], requests: [] as object[], can_request: true, can_record_serial: false, next_steps: [] as string[] };
    await page.route(`**/api/orders/${order}`, (route) => route.fulfill({ json: {
      id: order, state: "kept", payment_status: "paid", revision: 4, currency: "VND", total_minor: 100, fee_minor: 0, discount_minor: 0,
      appointment: null, pickup_store_id: null, can_book: false, lines: [], units: [], shipments: [], workshop: [], transfers: [], refunds: [],
      aftercare: { cancel_pickup: false, cancel_shipment_ids: [], return_units: [], return_claims: [] },
    } }));
    await page.route(`**/api/orders/${order}/warranty`, (route) => route.fulfill({ json: [unit] }));
    await page.route(/\/return-photos\/p\d$/, (route) => route.fulfill({ body: pixel, contentType: "image/png" }));
    // The first photo arrives, the second is refused, and the one chosen instead first meets a busy server.
    const answers = [201, 422, 503, 201];
    let arrived = 0;
    let uploads = 0;
    let release = () => {};
    const held = new Promise<void>((resolve) => { release = resolve; });
    await page.route(`**/api/orders/${order}/return-photos`, async (route) => {
      const status = answers[uploads++];
      if (uploads === 1) await held;
      return route.fulfill({ status, json: status === 201 ? { id: `p${++arrived}` } : { detail: { code: "invalid" } } });
    });
    const bodies: object[] = [];
    await page.route(`**/api/orders/${order}/warranty-requests`, (route) => {
      bodies.push(route.request().postDataJSON());
      Object.assign(unit, { requests: [request], can_request: false, next_steps: ["accepted", "refused"] });
      return route.fulfill({ status: 201, json: { request_id: "ask" } });
    });

    await page.goto(`/orders/${order}`);
    await page.getByText(vi ? "Gửi yêu cầu bảo hành" : "Request warranty service").press("Enter");
    const form = page.locator(".order-warranty form");
    const fault = page.getByLabel(vi ? "Mô tả lỗi" : "Describe the fault");
    await fault.fill("The frame is cracked");
    const alert = form.getByRole("alert");
    const choose = form.getByRole("button", { name: vi ? "Chọn ảnh" : "Choose photos" });
    const pick = async (...files: ReturnType<typeof file>[]) => {
      const chooser = page.waitForEvent("filechooser");
      await choose.press("Enter");
      await (await chooser).setFiles(files);
    };

    // Wrong files are named and nothing is sent.
    await pick(file("notes.pdf", "application/pdf"), file("huge.png", "image/png", Buffer.alloc(8 * 1024 * 1024 + 1)));
    await expect(alert).toContainText(vi ? "notes.pdf: không phải ảnh JPEG hay PNG. huge.png: lớn hơn 8 MiB." : "notes.pdf: not a JPEG or PNG photo. huge.png: larger than 8 MiB.");
    await pick(file("a.png"), file("b.png"), file("c.png"), file("d.png"));
    await expect(alert).toContainText(vi ? "d.png: chỉ gửi được tối đa 3 ảnh." : "d.png: you can send 3 photos at most.");
    const chosen = form.getByRole("list", { name: vi ? "Ảnh đã chọn" : "Chosen photos" }).getByRole("listitem");
    await expect(chosen).toHaveCount(3);
    await expect.poll(() => chosen.first().locator("img").evaluate((image: HTMLImageElement) => image.naturalWidth)).toBe(1);
    await form.getByRole("button", { name: vi ? "Bỏ c.png" : "Remove c.png" }).press("Enter");
    await expect(chosen).toHaveCount(2);
    await expect(choose).toBeFocused();
    await expect(form.getByRole("status")).toHaveText(vi ? "Đã bỏ c.png." : "c.png removed.");
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    const axe = async () => (await new AxeBuilder({ page }).include("main").withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze())
      .violations.flatMap(({ id, nodes }) => nodes.map(({ target }) => `${id} ${target}`));
    expect(await axe()).toEqual([]);

    // Two presses at once are one try, and it says how far it is.
    const send = form.getByRole("button", { name: vi ? "Gửi yêu cầu" : "Send request", exact: true });
    await send.evaluate((button: HTMLButtonElement) => { button.click(); button.click(); });
    await expect(form.getByRole("status")).toHaveText(vi ? "Đang tải ảnh 1/2…" : "Uploading photo 1 of 2…");
    await expect(send).toBeDisabled();
    release();
    await expect(alert).toContainText(vi ? /^b\.png: Không đọc được ảnh này.*nội dung bạn viết vẫn còn/ : /^b\.png: This photo cannot be read.*your text is still here/);
    await expect(fault).toHaveValue("The frame is cracked");
    expect(bodies).toEqual([]);

    // The photo that arrived is not sent again.
    await form.getByRole("button", { name: vi ? "Bỏ b.png" : "Remove b.png" }).click();
    await pick(file("e.png"));
    await send.click();
    const status = page.locator(".order-warranty > div > [role=status]");
    await expect(status).toBeFocused();
    await expect(status).toHaveText(vi ? "Đã gửi yêu cầu. Cửa hàng sẽ trả lời ngay tại đây." : "Request sent. The store answers here.");
    expect(uploads).toBe(4);
    expect(bodies).toEqual([{ unit_id: "one", fault: "The frame is cracked", photo_ids: ["p1", "p2"] }]);

    const enlarge = page.getByRole("button", { name: vi ? /^Phóng to: Ảnh lỗi \d$/ : /^Enlarge: Fault photo \d$/ });
    const large = async () => {
      await expect(enlarge).toHaveCount(2);
      await enlarge.nth(1).press("Enter");
      const dialog = page.getByRole("dialog", { name: vi ? "Ảnh lỗi 2" : "Fault photo 2" });
      const picture = dialog.getByRole("img");
      await expect.poll(async () => (await picture.boundingBox())?.width ?? 0).toBeGreaterThan(300);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
      await page.keyboard.press("Escape");
      await expect(dialog).toHaveCount(0);
      await expect(enlarge.nth(1)).toBeFocused();
      expect(await axe()).toEqual([]);
    };
    await large();

    await page.route("**/api/me", (route) => route.fulfill({ json: { email: "staff@example.test", role: "staff" } }));
    await page.route(`**/api/admin/orders/${order}`, (route) => route.fulfill({ json: {
      id: order, state: "kept", payment_reviews: [], operator_store_id: 1, shipments: [], transfers: [], returns: [], pickup: null, units: [],
    } }));
    await page.route(`**/api/admin/orders/${order}/warranty`, (route) => route.fulfill({ json: [unit] }));
    await page.goto(`/admin/orders/${order}`);
    await expect(page.getByText("The frame is cracked")).toBeVisible();
    await expect(enlarge.first().locator("img")).toHaveAttribute("src", `/api/admin/orders/${order}/return-photos/p1`);
    await large();
  });
}

for (const [name, status, said] of [
  ["the limit", 429, /too many photos/], ["lost access", 401, /can no longer open the order/], ["a broken server", 500, /could not be uploaded/],
] as const) test(`a photo stopped by ${name} keeps the text, and the request goes without it`, async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  const unit = { unit_id: "one", line_id: "bike", ordinal: 1, name: "Bell", size: null, received_at: "2026-12-20T03:00:00Z", serial: null,
    saved_with_order: true, terms: [], requests: [], can_request: true };
  await page.route(`**/api/orders/${order}`, (route) => route.fulfill({ json: {
    id: order, state: "kept", payment_status: "paid", revision: 4, currency: "VND", total_minor: 100, fee_minor: 0, discount_minor: 0,
    appointment: null, pickup_store_id: null, can_book: false, lines: [], units: [], shipments: [], workshop: [], transfers: [], refunds: [],
    aftercare: { cancel_pickup: false, cancel_shipment_ids: [], return_units: [], return_claims: [] },
  } }));
  await page.route(`**/api/orders/${order}/warranty`, (route) => route.fulfill({ json: [unit] }));
  await page.route(`**/api/orders/${order}/return-photos`, (route) => route.fulfill({ status, json: {} }));
  let body: object | undefined;
  await page.route(`**/api/orders/${order}/warranty-requests`, (route) => {
    body = route.request().postDataJSON();
    unit.can_request = false;
    return route.fulfill({ status: 201, json: { request_id: "ask" } });
  });
  await page.goto(`/orders/${order}`);
  await page.getByText("Request warranty service").click();
  await page.getByLabel("Describe the fault").fill("It does not ring");
  await page.getByLabel("Photo files of the fault").setInputFiles(file("a.png"));
  const send = page.getByRole("button", { name: "Send request", exact: true });
  await send.click();
  const alert = page.locator(".order-warranty").getByRole("alert");
  await expect(alert).toContainText(said);
  await expect(alert).toContainText("your text is still here");
  await expect(page.getByLabel("Describe the fault")).toHaveValue("It does not ring");
  expect(body).toBeUndefined();
  await page.getByRole("button", { name: "Remove a.png" }).click();
  await send.click();
  await expect(page.getByText("Request sent. The store answers here.")).toBeFocused();
  expect(body).toEqual({ unit_id: "one", fault: "It does not ring" });
});
