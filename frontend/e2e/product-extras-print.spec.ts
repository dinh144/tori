import { expect, test, type ConsoleMessage, type Page } from "@playwright/test";

function trackErrors(page: Page) {
  const errors: string[] = [];
  const badResponses: string[] = [];
  page.on("console", (msg: ConsoleMessage) => {
    if (msg.type() === "error") errors.push(msg.text());
  });
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("response", (response) => {
    if (response.status() === 401 || response.status() >= 500) {
      badResponses.push(`${response.status()} ${response.url()}`);
    }
  });
  return { errors, badResponses };
}

const fits = (page: Page) =>
  page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);

const sampleOrder = {
  id: "e0af9251-d199-4575-b2ca-59a20ae39ab2",
  state: "kept",
  revision: 1,
  placed_at: "2026-12-20T03:00:00Z",
  currency: "VND",
  total_minor: 14_790_000,
  payment_status: "paid",
  fee_minor: 0,
  discount_minor: 0,
  appointment: null,
  pickup_store_id: null,
  pickup_earliest_at: null,
  can_book: false,
  workshop_management: false,
  lines: [
    {
      id: "line-1",
      sku: "TORI-GIANT-ESCAPE-DISC-2-3",
      unit_minor: 14_790_000,
      name: "Giant Escape Disc 2",
      options: { size: "M" },
      quantity: 1,
    },
  ],
  units: [],
  shipments: [],
  transfers: [],
  refunds: [],
  workshop: [],
  aftercare: { cancel_pickup: false, cancel_shipment_ids: [], return_units: [], return_claims: [] },
};

test("out-of-stock product shows in-stock similar models, hides when empty, and skips call when in-stock", async ({ page }) => {
  const { errors, badResponses } = trackErrors(page);
  let similarCalls = 0;
  let emptySimilar = false;

  await page.route("**/api/products/*/similar*", async (route) => {
    similarCalls += 1;
    await route.fulfill({
      json: emptySimilar ? [] : [
        {
          kind: "bike",
          slug: "trek-fx-2-gen-4",
          category: "city",
          category_name: "Thành phố",
          name: "Trek FX 2 Gen 4",
          brand: "Trek",
          demo: false,
          revision: 1,
          poster_path: "/cutouts/trek-fx-2-gen-4.webp",
          from_price_vnd: 13_500_000,
          from_price_usd_minor: null,
          price_converted: false,
          sizes: ["M", "L"],
          usd_rate: null,
          available: 3,
        },
      ],
    });
  });

  // First check in-stock bike: must not fetch /similar
  await page.goto("/bikes/giant-escape-disc-2");
  await expect(page.getByRole("heading", { name: "Giant Escape Disc 2", level: 1 })).toBeVisible();
  await page.waitForLoadState("networkidle");
  expect(similarCalls).toBe(0);

  // Second visit: mutate the real bike's variants to out-of-stock so sibling endpoints stay 200.
  await page.route("**/api/bikes/giant-escape-disc-2*", async (route) => {
    const response = await route.fetch();
    const json = await response.json();
    await route.fulfill({
      response,
      json: {
        ...json,
        variants: (json.variants as Record<string, unknown>[]).map((variant) => ({
          ...variant,
          available: 0,
          purchasable: false,
        })),
      },
    });
  });

  await page.reload();
  const section = page.getByRole("region", { name: "Mẫu tương tự đang còn hàng" });
  await expect(section).toBeVisible();
  await expect(section.getByRole("heading", { name: "Trek FX 2 Gen 4" })).toBeVisible();
  await expect(section).toContainText("Còn 3 sản phẩm");
  expect(similarCalls).toBe(1);
  expect(await fits(page)).toBe(true);

  // When no similar models are in stock, hide the entire section.
  emptySimilar = true;
  await page.reload();
  await expect(page.getByRole("heading", { name: "Giant Escape Disc 2", level: 1 })).toBeVisible();
  await expect.poll(() => similarCalls).toBe(2);
  await expect(section).toHaveCount(0);
  expect(errors).toEqual([]);
  expect(badResponses).toEqual([]);
});

test("recently viewed records visits without stale price or stock, keeps focus on keyboard remove, and survives blocked localStorage", async ({ page }) => {
  const { errors, badResponses } = trackErrors(page);

  await page.goto("/bikes/giant-escape-disc-2");
  await expect(page.getByRole("heading", { name: "Giant Escape Disc 2", level: 1 })).toBeVisible();
  await page.goto("/bikes/giant-defy-advanced-2");
  await expect(page.getByRole("heading", { name: "Giant Defy Advanced 2", level: 1 })).toBeVisible();

  const recentOnProduct = page.getByRole("region", { name: "Vừa xem" });
  await expect(recentOnProduct).toBeVisible();
  await expect(recentOnProduct.getByRole("heading", { name: "Giant Escape Disc 2" })).toBeVisible();
  await expect(recentOnProduct).not.toContainText("₫");
  await expect(recentOnProduct).not.toContainText("Còn ");
  await expect(recentOnProduct).not.toContainText("Hết hàng");

  await page.goto("/bikes");
  const recentOnList = page.getByRole("region", { name: "Vừa xem" });
  await expect(recentOnList.getByRole("heading", { name: "Giant Escape Disc 2" })).toBeVisible();
  await expect(recentOnList.getByRole("heading", { name: "Giant Defy Advanced 2" })).toBeVisible();

  // Removing newest item with keyboard moves focus to the next remove button; removing last moves focus to #main.
  const removeDefy = recentOnList.getByRole("button", { name: "Xóa Giant Defy Advanced 2 khỏi vừa xem" });
  const removeEscape = recentOnList.getByRole("button", { name: "Xóa Giant Escape Disc 2 khỏi vừa xem" });
  await removeDefy.focus();
  await page.keyboard.press("Enter");
  await expect(recentOnList.getByRole("heading", { name: "Giant Defy Advanced 2" })).toHaveCount(0);
  await expect(removeEscape).toBeFocused();

  await page.reload();
  const afterReload = page.getByRole("region", { name: "Vừa xem" });
  const removeEscapeAfterReload = afterReload.getByRole("button", { name: "Xóa Giant Escape Disc 2 khỏi vừa xem" });
  await expect(removeEscapeAfterReload).toBeVisible();
  await removeEscapeAfterReload.focus();
  await page.keyboard.press("Enter");
  await expect(afterReload).toHaveCount(0);
  await expect(page.locator("#main")).toBeFocused();

  // Visit again and verify Clear all removes everything.
  await page.goto("/bikes/giant-escape-disc-2");
  await expect(page.getByRole("heading", { name: "Giant Escape Disc 2", level: 1 })).toBeVisible();
  await page.goto("/bikes");
  await page.getByRole("region", { name: "Vừa xem" }).getByRole("button", { name: "Xóa tất cả" }).click();
  await expect(page.getByRole("region", { name: "Vừa xem" })).toHaveCount(0);
  expect(await fits(page)).toBe(true);
  expect(errors).toEqual([]);
  expect(badResponses).toEqual([]);

  // Block only the recently-viewed storage key so App() locale init still runs cleanly.
  const blockedPage = await page.context().newPage();
  const blockedErrors = trackErrors(blockedPage);
  await blockedPage.addInitScript(() => {
    const get = Storage.prototype.getItem;
    const set = Storage.prototype.setItem;
    const remove = Storage.prototype.removeItem;
    Storage.prototype.getItem = function (key: string) {
      if (key === "tori-recently-viewed") throw new DOMException("Blocked", "SecurityError");
      return get.call(this, key);
    };
    Storage.prototype.setItem = function (key: string, value: string) {
      if (key === "tori-recently-viewed") throw new DOMException("Blocked", "SecurityError");
      return set.call(this, key, value);
    };
    Storage.prototype.removeItem = function (key: string) {
      if (key === "tori-recently-viewed") throw new DOMException("Blocked", "SecurityError");
      return remove.call(this, key);
    };
  });
  await blockedPage.goto("/bikes/giant-escape-disc-2");
  await expect(blockedPage.getByRole("heading", { name: "Giant Escape Disc 2", level: 1 })).toBeVisible();
  expect(blockedErrors.errors).toEqual([]);
  expect(blockedErrors.badResponses).toEqual([]);
  await blockedPage.close();
});

test("recently viewed clears on sign-out and account deletion request", async ({ page }) => {
  const { errors, badResponses } = trackErrors(page);
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "buyer@example.test", role: "customer" } }));
  await page.route("**/api/me/orders", (route) => route.fulfill({ json: [] }));
  await page.route("**/api/me/rewards", (route) => route.fulfill({ json: { balance: 0, terms: null, waiting: [], next_expiry: null, entries: [] } }));
  await page.route("**/api/me/trade-ins", (route) => route.fulfill({ json: [] }));
  await page.route("**/api/me/home", (route) => route.fulfill({ json: { on: false } }));
  await page.route("**/api/me/offers", (route) => route.fulfill({ json: { enabled: false, available: false, offer: null } }));
  await page.route("**/api/me/test-rides", (route) => route.fulfill({ json: [] }));
  await page.route("**/api/me/assistant", (route) => route.fulfill({ json: { on: false, height_cm: null, budget_vnd: null } }));
  await page.route("**/api/logout", (route) => route.fulfill({ status: 204 }));
  await page.route("**/api/me/password", (route) => route.fulfill({ json: { set: true } }));
  await page.route("**/api/me/sessions", (route) => route.fulfill({ json: [] }));
  await page.route("**/api/me/deletion", (route) => route.request().method() === "POST"
    ? route.fulfill({ json: { requested_at: "2026-12-25T10:00:00Z" } })
    : route.fulfill({ json: { requested_at: null } }));

  // Clear on sign-out
  await page.goto("/bikes/giant-escape-disc-2");
  await expect(page.getByRole("heading", { name: "Giant Escape Disc 2", level: 1 })).toBeVisible();
  expect(await page.evaluate(() => localStorage.getItem("tori-recently-viewed"))).not.toBeNull();
  await page.goto("/account");
  await page.getByRole("button", { name: "Đăng xuất" }).click();
  await expect(page).toHaveURL(/\/account\/login$/);
  expect(await page.evaluate(() => localStorage.getItem("tori-recently-viewed"))).toBeNull();

  // Clear on account deletion request
  await page.goto("/bikes/giant-defy-advanced-2");
  await expect(page.getByRole("heading", { name: "Giant Defy Advanced 2", level: 1 })).toBeVisible();
  expect(await page.evaluate(() => localStorage.getItem("tori-recently-viewed"))).not.toBeNull();
  await page.goto("/account/security?section=deletion");
  await page.getByRole("button", { name: "Yêu cầu xóa tài khoản" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Gửi yêu cầu xóa" }).click();
  await expect(page.getByRole("status").getByText("Đã gửi yêu cầu.")).toBeVisible();
  expect(await page.evaluate(() => localStorage.getItem("tori-recently-viewed"))).toBeNull();

  expect(errors).toEqual([]);
  expect(badResponses).toEqual([]);
});

for (const locale of ["vi", "en"] as const) {
  test(`order slip prints cleanly with bilingual non-tax-invoice notice (${locale})`, async ({ page }) => {
    const { errors, badResponses } = trackErrors(page);
    await page.addInitScript((value) => {
      try { localStorage.setItem("tori-locale", value); } catch { /* ignore */ }
      Object.assign(window, { __printed: 0 });
      window.print = () => { (window as unknown as { __printed: number }).__printed += 1; };
    }, locale);
    await page.route("**/api/me", (route) => route.fulfill({ json: { email: "buyer@example.test", role: "customer" } }));
    const warrantyCondition = { vi: "Áp dụng cho lỗi sản xuất.", en: "Covers manufacturing defects." };
    await page.route("**/api/orders/*/warranty", (route) => route.fulfill({ json: [{
      unit_id: "unit-1", line_id: "line-1", ordinal: 1, name: sampleOrder.lines[0].name, size: "M",
      received_at: null, serial: null, saved_with_order: true, requests: [], can_request: false,
      terms: [{
        part: { vi: "Khung xe", en: "Frame" }, term: 12, condition: warrantyCondition,
        source_url: "https://example.test/warranty", source_kind: "shop", read_on: sampleOrder.placed_at,
      }],
    }] }));
    await page.route("**/api/orders/*/first-service", (route) => route.fulfill({ json: [] }));
    await page.route(`**/api/orders/${sampleOrder.id}`, (route) => route.fulfill({ json: sampleOrder }));

    await page.goto(`/orders/${sampleOrder.id}`);
    const notice = page.locator("[data-order-slip-notice]");
    await expect(notice).toBeVisible();
    await expect(notice).toContainText("không phải hóa đơn thuế / hóa đơn giá trị gia tăng (GTGT)");
    await expect(notice).toContainText("not a tax or VAT invoice");
    const lineItem = page.getByRole("listitem").filter({ has: page.getByRole("link", { name: "Giant Escape Disc 2", exact: true }) });
    await expect(lineItem.getByText(locale === "vi" ? "Cỡ M" : "Size M", { exact: true })).toBeVisible();
    await expect(lineItem.getByText(locale === "vi" ? "Số lượng 1" : "Quantity 1", { exact: true })).toBeVisible();
    const terms = page.locator(".order-warranty details");
    await expect(terms.locator("summary")).toBeVisible();
    await expect(terms).not.toHaveAttribute("open", "");

    const printBtn = page.getByRole("button", { name: locale === "vi" ? "In phiếu đơn hàng" : "Print order slip" });
    await printBtn.click();
    expect(await page.evaluate(() => (window as unknown as { __printed: number }).__printed)).toBe(1);

    await page.emulateMedia({ media: "print" });
    await expect(page.locator(".order-print-head")).toBeVisible();
    await expect(page.locator(".site-header")).toBeHidden();
    await expect(page.locator(".site-footer")).toBeHidden();
    await expect(printBtn).toBeHidden();
    await expect(notice).toBeVisible();
    await expect(terms.getByText(warrantyCondition[locale])).toBeVisible();
    const printMeta = await lineItem.evaluate((el) => getComputedStyle(el, "::after").content);
    expect(printMeta).toContain("TORI-GIANT-ESCAPE-DISC-2-3");
    await expect(lineItem.getByText(locale === "vi" ? "14.790.000" : "14,790,000")).toBeVisible();
    expect(await fits(page)).toBe(true);
    expect(errors).toEqual([]);
    expect(badResponses).toEqual([]);
  });
}

test("multi-item order slip prints in dark mode with the notice below goods and totals", async ({ page }) => {
  const { errors, badResponses } = trackErrors(page);
  const lines = Array.from({ length: 12 }, (_, idx) => ({
    id: `line-${idx + 1}`,
    sku: `TORI-ITEM-${String(idx + 1).padStart(2, "0")}`,
    unit_minor: 500_000,
    name: `Tori Accessory ${idx + 1}`,
    options: { size: "M" },
    quantity: 1,
  }));
  const bigOrder = {
    ...sampleOrder,
    id: "f1af9251-d199-4575-b2ca-59a20ae39ab9",
    total_minor: 6_000_000,
    payment_status: "unpaid",
    cash: { method: "cash_delivery", state: "cash_due", amount_minor: 6_000_000 },
    lines,
    aftercare: { cancel_pickup: true, cancel_shipment_ids: [], return_units: [], return_claims: [] },
  };
  await page.emulateMedia({ colorScheme: "dark" });
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "buyer@example.test", role: "customer" } }));
  await page.route("**/api/orders/*/warranty", (route) => route.fulfill({ json: [] }));
  await page.route("**/api/orders/*/first-service", (route) => route.fulfill({ json: [] }));
  await page.route(`**/api/orders/${bigOrder.id}`, (route) => route.fulfill({ json: bigOrder }));

  await page.goto(`/orders/${bigOrder.id}`);
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await expect(page.locator(".chat-open")).toBeVisible();
  const cancelHeading = page.getByRole("heading", { name: "Hủy hàng" });
  await expect(cancelHeading).toBeVisible();

  await page.emulateMedia({ media: "print", colorScheme: "dark" });
  await expect(page.locator(".chat-open")).toBeHidden();
  await expect(cancelHeading).toBeHidden();
  await expect(page.getByRole("button", { name: "Hủy toàn bộ hàng nhận tại cửa hàng" })).toBeHidden();

  const notice = page.locator("[data-order-slip-notice]");
  await expect(notice).toBeVisible();
  const firstLine = page.getByRole("listitem").filter({ has: page.getByRole("link", { name: "Tori Accessory 1", exact: true }) });
  const noticeBox = await notice.boundingBox();
  const firstLineBox = await firstLine.boundingBox();
  const referenceBox = await page.getByText("F1AF9251", { exact: true }).boundingBox();
  const stateBox = await page.locator(".order-status").boundingBox();
  expect(referenceBox!.y).toBeLessThan(stateBox!.y);
  expect(noticeBox).not.toBeNull();
  expect(firstLineBox).not.toBeNull();
  const totalsBox = await page.locator(".checkout-totals").boundingBox();
  expect(totalsBox).not.toBeNull();
  expect(firstLineBox!.y).toBeLessThan(totalsBox!.y);
  expect(totalsBox!.y).toBeLessThan(noticeBox!.y);

  const colors = await page.evaluate(() => {
    const strong = document.querySelector("[data-order-slip-notice] strong")!;
    const sub = document.querySelector("[data-order-slip-notice] p + p")!;
    const info = document.querySelector(".order-sheet .notice")!;
    const box = document.querySelector("[data-order-slip-notice]")!;
    return {
      strong: getComputedStyle(strong).color,
      sub: getComputedStyle(sub).color,
      boxBg: getComputedStyle(box).backgroundColor,
      infoColor: getComputedStyle(info).color,
      infoBg: getComputedStyle(info).backgroundColor,
    };
  });
  expect(colors.strong).toBe("rgb(17, 17, 17)");
  expect(colors.sub).toBe("rgb(51, 51, 51)");
  expect(colors.boxBg).toBe("rgb(255, 255, 255)");
  expect(colors.infoColor).toBe("rgb(17, 17, 17)");
  expect(colors.infoBg).toBe("rgb(255, 255, 255)");

  for (let i = 1; i <= 12; i += 1) {
    const item = page.getByRole("listitem").filter({ has: page.getByRole("link", { name: `Tori Accessory ${i}`, exact: true }) });
    await expect(item).toContainText("Cỡ M");
    await expect(item).toContainText("Số lượng 1");
    await expect(item.getByText("500.000")).toBeVisible();
    const meta = await item.evaluate((el) => getComputedStyle(el, "::after").content);
    expect(meta).toContain(`TORI-ITEM-${String(i).padStart(2, "0")}`);
    await expect(item).toHaveCSS("display", "grid");
  }
  expect(await fits(page)).toBe(true);
  expect(errors).toEqual([]);
  expect(badResponses).toEqual([]);
});

test("a booked pickup prints with its heading and a refused order has no slip", async ({ page }) => {
  await page.emulateMedia({ colorScheme: "dark", reducedMotion: "reduce" });
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "buyer@example.test", role: "customer" } }));
  await page.route("**/api/orders/*/warranty", (route) => route.fulfill({ json: [] }));
  await page.route("**/api/orders/*/first-service", (route) => route.fulfill({ json: [] }));
  let allowed = false;
  await page.route(`**/api/orders/${sampleOrder.id}`, (route) => allowed
    ? route.fulfill({ json: {
      ...sampleOrder, appointment: { state: "booked", starts_at: "2027-01-04T02:00:00Z" },
    } })
    : route.fulfill({ status: 404, json: { detail: "Order unavailable" } }));

  const print = page.getByRole("button", { name: "In phiếu đơn hàng" });
  await page.goto(`/orders/${sampleOrder.id}`);
  await expect(page.getByRole("alert")).toContainText("Không thể mở đơn hàng.");
  await expect(print).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Nhận tại cửa hàng" })).toHaveCount(0);
  await page.emulateMedia({ media: "print" });
  await expect(page.locator(".order-screen")).toBeHidden();
  await page.emulateMedia({ media: "screen" });

  allowed = true;
  await page.reload();
  await expect(print).toBeVisible();
  await page.emulateMedia({ media: "print" });
  const pickup = page.locator(".order-pickup");
  await expect(pickup.getByRole("heading", { name: "Nhận tại cửa hàng" })).toBeVisible();
  await expect(pickup.getByText(/Đã đặt lịch · 09:00/)).toBeVisible();
  await expect(pickup).toHaveCSS("break-inside", "avoid");
});

test("print media skips the order sheet while the order is loading", async ({ page }) => {
  let release: () => void = () => {};
  const pending = new Promise<void>((resolve) => { release = resolve; });
  await page.route(`**/api/orders/${sampleOrder.id}`, async (route) => {
    await pending;
    await route.fulfill({ json: sampleOrder });
  });
  try {
    await page.goto(`/orders/${sampleOrder.id}`);
    const sheet = page.locator(".order-screen");
    await expect(sheet.locator(".loading-rows")).toBeVisible();
    await expect(page.getByRole("button", { name: "In phiếu đơn hàng" })).toHaveCount(0);
    await page.emulateMedia({ media: "print" });
    await expect(sheet).toBeHidden();
  } finally {
    release();
  }
  await expect(page.locator(".order-print-head")).toBeVisible();
});

test("the order slip waits for the bank transfer section", async ({ page }) => {
  let release: () => void = () => {};
  const pending = new Promise<void>((resolve) => { release = resolve; });
  await page.route(/\/(?:src\/bank-pay\.tsx|assets\/bank-pay-[\w-]+\.js)(?:\?.*)?$/, async (route) => {
    await pending;
    await route.continue();
  });
  await page.route("**/api/orders/*/warranty", (route) => route.fulfill({ json: [] }));
  await page.route("**/api/orders/*/first-service", (route) => route.fulfill({ json: [] }));
  await page.route(`**/api/orders/${sampleOrder.id}`, (route) => route.fulfill({ json: {
    ...sampleOrder,
    bank: { state: "captured", amount_minor: sampleOrder.total_minor, content: "test", account: null, received: [] },
  } }));
  const print = page.getByRole("button", { name: /In phiếu đơn hàng|Print order slip/ });
  const sheet = page.locator(".order-sheet");
  try {
    await page.goto(`/orders/${sampleOrder.id}`, { waitUntil: "domcontentloaded" });
    await expect(sheet.locator(".order-payment > .loading-rows")).toBeVisible();
    await expect(sheet.locator(".order-print-head")).toHaveCount(1);
    await expect(print).toBeHidden();
    await page.emulateMedia({ media: "print" });
    await expect(sheet).toBeHidden();
  } finally {
    release();
  }
  await expect(sheet.locator("#bank-pay")).toBeVisible();
  const bank = await sheet.locator("#bank-pay").boundingBox();
  const goods = await sheet.getByRole("heading", { name: /^(Sản phẩm|Items)$/ }).boundingBox();
  expect(bank!.y).toBeLessThan(goods!.y);
  await page.emulateMedia({ media: "screen" });
  await expect(print).toBeVisible();
});

test("the order slip cannot print when the bank transfer section fails", async ({ page }) => {
  await page.route(/\/(?:src\/bank-pay\.tsx|assets\/bank-pay-[\w-]+\.js)(?:\?.*)?$/, (route) => route.abort());
  await page.route("**/api/orders/*/warranty", (route) => route.fulfill({ json: [] }));
  await page.route("**/api/orders/*/first-service", (route) => route.fulfill({ json: [] }));
  await page.route(`**/api/orders/${sampleOrder.id}`, (route) => route.fulfill({ json: {
    ...sampleOrder,
    bank: { state: "captured", amount_minor: sampleOrder.total_minor, content: "test", account: null, received: [] },
  } }));
  await page.goto(`/orders/${sampleOrder.id}`);
  const sheet = page.locator(".order-sheet");
  await expect(sheet.getByRole("alert")).toContainText(/Không tải được phần chuyển khoản|bank transfer details could not load/);
  await expect(sheet.getByRole("button", { name: /Cập nhật trạng thái|Refresh status/ })).toBeVisible();
  await expect(sheet.getByRole("button", { name: /In phiếu đơn hàng|Print order slip/ })).toBeHidden();
  await page.emulateMedia({ media: "print" });
  await expect(sheet).toBeHidden();
});

test("official product video only loads after click and respects reduced motion", async ({ page }) => {
  const { errors, badResponses } = trackErrors(page);
  const videoRequests: string[] = [];
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.route("**/*", async (route) => {
    const url = new URL(route.request().url());
    if (url.hostname.includes("youtube-nocookie.com")) {
      videoRequests.push(url.toString());
      return route.fulfill({ contentType: "text/html", body: "<!doctype html><title>Video</title><body>Mock video</body>" });
    }
    if (url.pathname === "/api/bikes/giant-escape-disc-2") {
      const response = await route.fetch();
      const json = await response.json();
      return route.fulfill({
        response,
        json: {
          ...json,
          video: {
            provider: "youtube",
            embed_url: "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ?rel=0",
            source_url: "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            title: "Giant Escape official overview",
            poster_path: null,
            rights_record: "Giant Bicycles official channel",
          },
        },
      });
    }
    return route.continue();
  });

  await page.goto("/bikes/giant-escape-disc-2");
  await expect(page.getByRole("heading", { name: "Giant Escape Disc 2", level: 1 })).toBeVisible();
  const trigger = page.getByRole("button", { name: /Video hãng/ });
  await expect(trigger).toBeVisible();
  // Before clicking: zero video/iframe elements and zero requests to YouTube.
  await expect(page.locator("iframe, video")).toHaveCount(0);
  expect(videoRequests).toEqual([]);

  await trigger.click();
  const iframe = page.locator("iframe");
  await expect(iframe).toBeVisible();
  const src = await iframe.getAttribute("src");
  expect(src).toContain("https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ?rel=0");
  expect(src).not.toContain("autoplay=1");
  expect(videoRequests.length).toBe(1);
  expect(await fits(page)).toBe(true);

  await page.getByRole("button", { name: "Quay lại ảnh" }).click();
  await expect(page.locator("iframe, video")).toHaveCount(0);
  expect(errors).toEqual([]);
  expect(badResponses).toEqual([]);
});

test("self-hosted official product video mounts only after click and unmounts cleanly", async ({ page }) => {
  const { errors, badResponses } = trackErrors(page);
  const selfVideoRequests: string[] = [];
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.route("**/*", async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname === "/videos/mock-escape.mp4") {
      selfVideoRequests.push(url.pathname);
      return route.fulfill({ status: 200, contentType: "video/mp4", path: "src/film/film-phone.mp4" });
    }
    if (url.pathname === "/api/bikes/giant-escape-disc-2") {
      const response = await route.fetch();
      const json = await response.json();
      return route.fulfill({
        response,
        json: {
          ...json,
          video: {
            provider: "self",
            embed_url: "/videos/mock-escape.mp4",
            source_url: "/videos/mock-escape.mp4",
            title: "Escape maker clip",
            poster_path: null,
            rights_record: "Maker press kit",
          },
        },
      });
    }
    return route.continue();
  });

  await page.goto("/bikes/giant-escape-disc-2");
  await expect(page.getByRole("heading", { name: "Giant Escape Disc 2", level: 1 })).toBeVisible();
  await expect(page.locator("video, iframe")).toHaveCount(0);
  expect(selfVideoRequests).toEqual([]);

  await page.getByRole("button", { name: /Video hãng/ }).click();
  const videoEl = page.locator(".product-video video");
  await expect(videoEl).toBeVisible();
  await expect(videoEl.locator("source")).toHaveAttribute("src", "/videos/mock-escape.mp4");
  expect(await fits(page)).toBe(true);

  await page.getByRole("button", { name: "Quay lại ảnh" }).click();
  await expect(page.locator("video, iframe")).toHaveCount(0);
  expect(errors).toEqual([]);
  expect(badResponses).toEqual([]);
});

for (const [locale, label] of [["vi", "Mã đơn hàng đầy đủ"], ["en", "Full order ID"]] as const) test(`the order page and its slip show the full order ID once (${locale})`, async ({ page }) => {
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  await page.route("**/api/orders/*/warranty", (route) => route.fulfill({ json: [] }));
  await page.route("**/api/orders/*/first-service", (route) => route.fulfill({ json: [] }));
  await page.route(`**/api/orders/${sampleOrder.id}`, (route) => route.fulfill({ json: sampleOrder }));
  await page.goto(`/orders/${sampleOrder.id}`);
  const id = page.getByText(`${label}: ${sampleOrder.id}`, { exact: true });
  await expect(id).toBeVisible();
  await expect(page.getByText(sampleOrder.id)).toHaveCount(1);
  await page.emulateMedia({ media: "print" });
  await expect(id).toBeVisible();
});
