import { resolve } from "node:path";
import { expect, test, type Page } from "@playwright/test";
import { build, preview, type InlineConfig } from "vite";
import { painted } from "./painted";
import { watchCues } from "./sound";
import { setLanguage } from "./preferences";

/** The shop built with `config`, as customers get it. A development server compiles the page while the test's time runs. */
const builtTest = (name: string, config: InlineConfig) => test.extend<object, { outDir: string }>({
  outDir: [async ({}, use, info) => {
    const outDir = `node_modules/.e2e-${name}-${info.parallelIndex}`;
    await build({ ...config, logLevel: "error", build: { outDir, reportCompressedSize: false } });
    await use(outDir);
  }, { scope: "worker" }],
  baseURL: async ({ baseURL, outDir }, use) => {
    if (!baseURL || new URL(baseURL).hostname !== "127.0.0.1") throw new Error("Expected the loopback Playwright preview URL");
    const server = await preview({
      logLevel: "error",
      build: { outDir },
      preview: { host: "127.0.0.1", port: 0, proxy: { "/api": { target: baseURL, headers: { origin: baseURL } } } },
    });
    try {
      await use(server.resolvedUrls!.local[0]);
    } finally {
      await server.close();
    }
  },
});

const paymentTest = builtTest("payment", { resolve: { alias: { "./card-confirmation": resolve("e2e/payment-confirmation.fixture.tsx") } } });
const stripeTest = builtTest("stripe", { define: { "import.meta.env.VITE_STRIPE_PUBLISHABLE_KEY": JSON.stringify("pk_test_browser_fixture") } });

async function addPickupItem(page: Page) {
  await page.goto("/gear/wahoo-rpm-cadence-sensor");
  await page.getByRole("button", { name: "Thêm vào giỏ (không lắp đặt)" }).click();
  await expect(page.getByText("Đã thêm vào giỏ hàng.")).toBeVisible();
}

test("Android checkout shows the basket and policies without the shop chrome", async ({ page, isMobile }) => {
  await page.addInitScript(() => {
    localStorage.setItem("tori-locale", "vi");
    sessionStorage.setItem("tori-embedded", "android");
  });
  await page.route("**/api/cart", (route) => route.fulfill({ json: {
    checkout_id: "fixture", revision: 1, usd_rate: null, card_limit_vnd: 100_000_000, services: [],
    lines: [{
      sku: "FIXTURE", name_vi: "Giỏ xe", quantity: 1, options: {}, unit_vnd: 150_000,
      unit_usd_minor: null, weight_grams: null, stock: [{ store_id: 1, available: 1 }],
    }],
  } }));
  await page.goto("/checkout");
  const main = page.getByRole("main");
  await expect(page.locator(".site-header, .site-footer, .chat-open")).toHaveCount(0);
  await expect(main.getByRole("heading", { name: "Thanh toán", exact: true })).toHaveCount(0);
  const basket = main.getByRole("complementary");
  await expect(basket).toBeVisible();
  const panel = basket.locator(isMobile ? "details" : ".checkout-basket-wide");
  if (isMobile) await panel.locator("summary").click();
  await expect(main.getByText("Chỉ nhận tại cửa hàng: Giỏ xe")).toBeVisible();
  await expect(panel.getByText("1 × Giỏ xe")).toBeVisible();
  await expect(main.getByText("Chế độ thử: không trừ tiền thật.")).toBeVisible();
  await expect(main.getByRole("link", { name: "Quyền riêng tư" })).toHaveAttribute("href", "/privacy");
  await main.getByRole("button", { name: "Tiếp tục", exact: true }).click();
  const summary = main.getByRole("alert");
  await expect(summary).toContainText("Kiểm tra thông tin liên hệ");
  await expect(summary).toBeFocused();
  await summary.locator('a[href="#checkout-name"]').press("Enter");
  await expect(main.getByRole("textbox", { name: "Họ và tên" })).toBeFocused();
});

test("Android checkout refuses to resend an unconfirmed order after reload", async ({ page }) => {
  await page.addInitScript(() => {
    localStorage.setItem("tori-locale", "en");
    sessionStorage.setItem("tori-embedded", "android");
    sessionStorage.setItem("tori-checkout", JSON.stringify({ checkout_id: "fixture", draft: { submitted: { checkout_id: "fixture" } } }));
  });
  await page.route("**/api/cart", (route) => route.fulfill({ json: {
    checkout_id: "new-cart", revision: 1, usd_rate: null, lines: [], services: [],
  } }));
  let writes = 0;
  let lookups = 0;
  await page.route("**/api/orders", (route) => {
    if (route.request().method() === "POST") writes++;
    return route.abort();
  });
  await page.route("**/api/checkout/fixture/order", (route) => {
    expect(route.request().method()).toBe("GET");
    const found = ++lookups > 1;
    return route.fulfill({ status: found ? 200 : 503, json: found ? { id: "existing-order", state: "kept" } : {} });
  });
  await page.route("**/api/orders/existing-order", (route) => route.fulfill({ status: 401, json: {} }));
  await page.goto("/checkout");
  await expect.poll(() => lookups).toBe(1);
  await expect(page.getByRole("alert")).toHaveText("Payment unconfirmed. Don’t pay again.");
  await page.getByRole("button", { name: "Check order" }).click();
  await expect(page).toHaveURL(/\/orders\/existing-order\/result$/);
  expect(lookups).toBe(2);
  expect(writes).toBe(0);
});

test("empty Android checkout has a direct cart link and no steps", async ({ page }) => {
  await page.addInitScript(() => {
    localStorage.setItem("tori-locale", "en");
    sessionStorage.setItem("tori-embedded", "android");
  });
  await page.route("**/api/cart", (route) => route.fulfill({ json: {
    checkout_id: "fixture", revision: 1, usd_rate: null, lines: [], services: [],
  } }));
  await page.goto("/checkout");
  await expect(page.getByText("Your cart is empty.")).toBeVisible();
  await expect(page.getByRole("link", { name: "Back to cart" })).toHaveAttribute("href", "/cart");
  await expect(page.locator(".checkout-steps")).toHaveCount(0);
});

test("web checkout warns against paying again while payment is checked", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  await page.route("**/api/cart", (route) => route.fulfill({ json: {
    checkout_id: "fixture", revision: 1, usd_rate: null, lines: [], services: [], pending_order_id: "checking-order",
  } }));
  await page.route("**/api/orders/checking-order", (route) => route.fulfill({ json: {
    state: "checking", currency: "USD", total_minor: 10000,
  } }));
  await page.goto("/checkout");
  const status = page.getByRole("main").getByRole("status");
  await expect(status).toContainText("We’re checking your payment. Don’t pay again.");
  await expect(status).not.toContainText("awaiting payment");
  await expect(page.getByRole("link", { name: "View order status" })).toBeVisible();
});

test("Android checkout keeps the recovered checking state when order details fail", async ({ page }) => {
  await page.addInitScript(() => {
    localStorage.setItem("tori-locale", "en");
    sessionStorage.setItem("tori-embedded", "android");
    sessionStorage.setItem("tori-checkout", JSON.stringify({ checkout_id: "fixture", draft: { submitted: { checkout_id: "fixture" } } }));
  });
  await page.route("**/api/cart", (route) => route.fulfill({ json: {
    checkout_id: "new-cart", revision: 1, usd_rate: null, lines: [], services: [],
  } }));
  await page.route("**/api/checkout/fixture/order", (route) => route.fulfill({ json: { id: "checking-order", state: "checking" } }));
  await page.route("**/api/orders/checking-order", (route) => route.fulfill({ status: 503, json: {} }));
  await page.goto("/checkout");
  const status = page.getByRole("main").getByRole("status");
  await expect(status).toContainText("Could not open this order.");
  await expect(status).toContainText("We’re checking your payment. Don’t pay again.");
  await expect(status).not.toContainText("awaiting payment");
  await expect(page.getByRole("link", { name: "Check order" })).toHaveAttribute("href", "/orders/checking-order/result");
});

for (const outcome of ["available", "ineligible", "continue"] as const) {
  test(`saved reward points wait for the wallet before review (${outcome})`, async ({ page }) => {
    const vi = outcome !== "available";
    await page.addInitScript((vi) => {
      localStorage.setItem("tori-locale", vi ? "vi" : "en");
      sessionStorage.setItem("tori-checkout", JSON.stringify({ checkout_id: "fixture", draft: {
        contact: { name: "Hà Nguyễn", phone: "0901234567", email: "buyer@example.test" },
        ready: true, method: "pickup", store: "1", points: "10",
      } }));
    }, vi);
    await page.route("**/api/cart", (route) => route.fulfill({ json: {
      checkout_id: "fixture", revision: 1, usd_rate: null, services: [],
      lines: [{ sku: "FIXTURE", name_en: "Bike stand", quantity: 1, options: {}, unit_vnd: 150_000,
        unit_usd_minor: 600, stock: [{ store_id: 1, available: 1 }] }],
    } }));
    await page.route("**/api/stores", (route) => route.fulfill({ json: [{ id: 1, name_en: "Tori", name_vi: "Tori" }] }));
    await page.route("**/api/checkout/payment-methods", (route) => route.fulfill({ json: { cash_methods: [], cash_sign_in_required: false } }));
    let release = () => {};
    const arrived = new Promise<void>((resolve) => { release = resolve; });
    let reads = 0;
    await page.route("**/api/me/rewards", async (route) => {
      if (++reads === 1) {
        await arrived;
        if (outcome !== "ineligible") return route.fulfill({ status: 503, json: {} });
      }
      return route.fulfill({ json: { balance: outcome === "ineligible" ? 5 : 100, waiting: [], next_expiry: null, entries: [],
        terms: { earn_vnd: 10000, redeem_vnd: 1000, min_points: 1, max_percent: 50, max_vnd: 1000000, expires_days: 365 },
      } });
    });
    const quotes: object[] = [];
    await page.route("**/api/quotes/preview", (route) => {
      quotes.push(route.request().postDataJSON());
      return route.fulfill({ status: 503, json: {} });
    });
    await page.goto("/checkout?step=2");
    const review = page.getByRole("button", { name: vi ? "Kiểm tra đơn" : "Review order", exact: true });
    try {
      await expect(review).toHaveAttribute("aria-busy", "true");
      await expect(review).toBeDisabled();
      expect(quotes).toHaveLength(0);
    } finally {
      release();
    }
    if (outcome === "ineligible") {
      await expect(page.getByText("Điểm đã lưu không dùng được cho đơn này nên đã được bỏ.")).toBeVisible();
      await expect(page.getByRole("spinbutton", { name: "Điểm muốn dùng" })).toHaveValue("");
    } else {
      await expect(page.getByRole("alert")).toHaveText(vi ? "Không tải được điểm thưởng của bạn." : "Could not load your reward points.");
      await expect(review).toBeDisabled();
      if (outcome === "available") {
        await page.getByRole("button", { name: "Try again" }).click();
        await expect(page.getByRole("spinbutton", { name: "Points to use" })).toHaveValue("10");
      } else {
        await page.getByRole("button", { name: "Tiếp tục không dùng điểm" }).click();
      }
    }
    await review.click();
    await expect.poll(() => quotes.length).toBe(1);
    if (outcome === "available") expect(quotes[0]).toHaveProperty("reward_points", 10);
    else expect(quotes[0]).not.toHaveProperty("reward_points");
  });
}

const rewardDraft = {
  contact: { name: "Ha Nguyen", phone: "0901234567", email: "buyer@example.test" },
  ready: true, method: "pickup", store: "1", codes: [], points: "10", tradeIn: "", slots: [], slot: "",
};
const stand = { sku: "FIXTURE", name_en: "Bike stand", quantity: 1, options: {}, unit_vnd: 150_000,
  unit_usd_minor: 600, stock: [{ store_id: 1, available: 1 }] };
const rewardCart = { checkout_id: "fixture", revision: 1, usd_rate: null, services: [], lines: [stand] };
const rewardWallet = { balance: 100, waiting: [], next_expiry: null, entries: [],
  terms: { earn_vnd: 10000, redeem_vnd: 1000, min_points: 5, max_percent: 50, max_vnd: 1000000, expires_days: 365 },
};

async function rewardCheckout(page: Page, draft: object, cart = rewardCart) {
  await page.addInitScript((draft) => {
    localStorage.setItem("tori-locale", "en");
    sessionStorage.setItem("tori-checkout", JSON.stringify({ checkout_id: "fixture", draft }));
  }, draft);
  await page.route("**/api/cart", (route) => route.fulfill({ json: cart }));
  await page.route("**/api/stores", (route) => route.fulfill({ json: [{ id: 1, name_en: "Tori", name_vi: "Tori" }] }));
  await page.route("**/api/checkout/payment-methods", (route) => route.fulfill({ json: { cash_methods: [], cash_sign_in_required: false } }));
  await page.route("**/api/me/rewards", (route) => route.fulfill({ json: rewardWallet }));
}

for (const [difference, choices] of [
  ["points", { points: "10" }],
  ["codes", { points: "", codes: ["NEWCODE"] }],
  ["trade-in", { points: "", tradeIn: "new-credit" }],
] as const) {
  test(`drops a restored quote with different ${difference}`, async ({ page }) => {
    const quote = { cart: rewardCart, checkout_id: "fixture", cart_revision: 1, reward_points: 0,
      discounts: [], trade_in_id: null, quote_id: "old-quote", expires_at: "2100-01-01T00:00:00Z",
      currency: "USD", fee_minor: 0, discount_minor: 0, total_minor: 0, allocations: [], services: [], delivery_routes: [] };
    await rewardCheckout(page, { ...rewardDraft, ...choices, quote });
    await page.goto("/checkout?step=3");
    await expect(page).toHaveURL(/checkout\?step=2$/);
    await expect(page.getByText("Your cart or quote changed. Review fulfilment again.")).toBeVisible();
    await expect(page.getByRole("button", { name: "Review order", exact: true })).toBeVisible();
    await expect(page.getByRole("button", { name: "Place order without payment" })).toHaveCount(0);
    await expect.poll(() => page.evaluate(() => JSON.parse(sessionStorage.getItem("tori-checkout")!).draft.quote)).toBeUndefined();
  });
}

test("a wallet read that never answers offers retry and continuing without points", async ({ page }) => {
  await page.clock.install();
  await rewardCheckout(page, rewardDraft);
  await page.route("**/api/me/rewards", () => {});
  const read = page.waitForRequest("**/api/me/rewards");
  await page.goto("/checkout?step=2");
  await read;
  await expect(page.getByRole("button", { name: "Review order", exact: true })).toBeDisabled();
  await page.clock.fastForward(15_100);
  await expect(page.getByText("Could not load your reward points.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Try again", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Continue without points" }).click();
  await expect(page.getByRole("button", { name: "Review order", exact: true })).toBeEnabled();
});

test("a saved code disables the points field and clears conflicting saved points with notice", async ({ page }) => {
  await rewardCheckout(page, { ...rewardDraft, codes: ["SAVEDCODE"] });
  await page.goto("/checkout?step=2");
  const points = page.getByRole("spinbutton", { name: "Points to use" });
  await expect(page.getByText("Your saved points could not be used on this order and were removed.")).toBeVisible();
  await expect(page.getByText("Use either points or discount codes. Leave one of them empty.")).toBeVisible();
  await expect(points).toBeDisabled();
  await expect(points).toHaveValue("");
  await expect(page.getByRole("button", { name: "Review order", exact: true })).toBeEnabled();
});

test("clears selected points when removing an item drops the cap below the minimum", async ({ page }) => {
  const cheap = { ...stand, sku: "CHEAP", name_en: "Spoke", unit_vnd: 8_000, unit_usd_minor: 30 };
  const cart = { ...rewardCart, lines: [stand, cheap] };
  await rewardCheckout(page, rewardDraft, cart);
  await page.route("**/api/cart/lines/FIXTURE?*", (route) => route.fulfill({ json: { ...cart, revision: 2, lines: [cheap] } }));
  let quoted: object | undefined;
  await page.route("**/api/quotes/preview", (route) => {
    quoted = route.request().postDataJSON();
    return route.fulfill({ status: 503, json: {} });
  });
  await page.goto("/checkout?step=2");
  const points = page.getByRole("spinbutton", { name: "Points to use" });
  await expect(points).toHaveValue("10");
  await points.fill("999");
  await page.getByRole("button", { name: "Review order", exact: true }).click();
  await expect(points).toHaveAttribute("aria-invalid", "true");
  await expect(points).toHaveValue("999");
  await expect(page.getByText("Enter points within the limits for this order, or leave this empty.")).toBeVisible();
  await points.fill("10");
  await page.locator(".cart-trigger").click();
  await page.getByRole("button", { name: "Remove: Bike stand" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Close", exact: true }).click();
  await expect(page.getByText("Your saved points could not be used on this order and were removed.")).toBeVisible();
  await page.getByRole("button", { name: "Review order", exact: true }).click();
  await expect.poll(() => quoted).toBeDefined();
  expect(quoted).not.toHaveProperty("reward_points");
});

const paymentOrder = { id: "review-order", revision: 1, currency: "USD", total_minor: 10_000, fee_minor: 0, discount_minor: 0,
  lines: [], units: [], shipments: [], transfers: [], workshop: [], refunds: [], appointment: null,
  aftercare: { cancel_pickup: false, cancel_shipment_ids: [], return_units: [], return_claims: [] },
};

test("payment recovery warns during review and resumes only an unpaid card order", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  let order: object = paymentOrder;
  await page.route("**/api/orders/review-order", (route) => route.fulfill({ json: order }));
  const cases = [
    // An open card hold is unpaid; bank holds go to transfer details.
    { state: "pending", payment_status: "unpaid", opens: true },
    { state: "pending", payment_status: "unpaid", bank: { state: "pending", received: [] }, opens: false },
    // Review reasons or missing payment data can coexist with a pending order.
    { state: "pending", payment_status: "checking", warns: true },
    { state: "checking", payment_status: "checking", warns: true },
    { state: "checking", payment_status: "refunded", warns: true },
    { state: "kept", payment_status: "checking", warns: true },
    { state: "kept", payment_status: "deposit_paid" },
    { state: "kept", payment_status: "unpaid" }, // Cash due
    { state: "kept", payment_status: "paid" },
    { state: "kept", payment_status: "no_charge" },
    { state: "kept", payment_status: "partly_refunded" },
    { state: "kept", payment_status: "refunded" },
    { state: "closed", payment_status: "refunded" },
    { state: "closed", payment_status: "unpaid" },
    { state: "closed", payment_status: "checking", warns: true },
    { state: "pending" }, // An incomplete response must never open payment.
  ];
  for (const { opens, warns, ...state } of cases) {
    order = { ...paymentOrder, ...state };
    await page.goto("/checkout?payment=review-order");
    if (opens || warns || state.state === "pending" && !("bank" in state)) {
      await expect(page.getByText("Order total", { exact: false })).toBeVisible();
      await expect(page.getByRole("button", { name: "Open payment session" })).toHaveCount(opens ? 1 : 0);
      await expect(page.getByText("We’re checking your payment. Don’t pay again.")).toHaveCount(warns ? 1 : 0);
    } else {
      await expect(page).toHaveURL(/orders\/review-order\/result$/);
      await expect(page.getByRole("button", { name: "Open payment session" })).toHaveCount(0);
    }
  }
});

test("checkout refreshes an order after a failed read and stops when it settles", async ({ page }) => {
  await page.clock.install();
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  await page.route("**/api/cart", (route) => route.fulfill({ json: { ...rewardCart, pending_order_id: paymentOrder.id } }));
  let reads = 0;
  await page.route("**/api/orders/review-order", (route) => {
    reads++;
    if (reads === 2) return route.fulfill({ status: 503, json: {} });
    return route.fulfill({ json: { ...paymentOrder, ...(reads < 3 ? { state: "checking", payment_status: "checking" } : { state: "kept", payment_status: "paid" }) } });
  });
  await page.goto("/checkout");
  const warning = page.getByText("We’re checking your payment. Don’t pay again.");
  await expect(warning).toBeVisible();
  await page.evaluate(() => {
    Object.defineProperty(document, "hidden", { configurable: true, value: true });
    document.dispatchEvent(new Event("visibilitychange"));
  });
  await page.clock.fastForward(60_000);
  expect(reads).toBe(1);
  const failure = page.waitForResponse((response) => new URL(response.url()).pathname === "/api/orders/review-order" && response.status() === 503);
  await page.evaluate(() => {
    Object.defineProperty(document, "hidden", { configurable: true, value: false });
    document.dispatchEvent(new Event("visibilitychange"));
  });
  await failure;
  await expect(warning).toBeVisible();
  await page.clock.fastForward(15_100);
  await expect(page.getByText("Order confirmed", { exact: true })).toBeVisible();
  await expect(warning).toHaveCount(0);
  await page.clock.fastForward(60_000);
  expect(reads).toBe(3);
});

test("fills contact from the account and preserves a checkout draft", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("tori-locale", "vi"));
  let profile = { name: "Nguyễn Hà", phone: "0901234567" };
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "buyer@example.test", role: "customer", ...profile } }));
  await page.route("**/api/checkout/payment-methods", (route) => route.fulfill({
    json: { card: false, cash_methods: [], cash_sign_in_required: false, bank_transfer: false },
  }));
  await addPickupItem(page);
  await page.goto("/checkout");
  const name = page.getByRole("textbox", { name: "Họ và tên" });
  const phone = page.getByRole("textbox", { name: "Điện thoại" });
  await expect(name).toHaveValue(profile.name);
  await expect(phone).toHaveValue(profile.phone);
  await name.fill("Lê Minh");
  profile = { name: "Nguyễn An", phone: "0912345678" };
  await page.reload();
  await expect(name).toHaveValue("Lê Minh");
  await expect(phone).toHaveValue("0901234567");
});

async function enterContact(page: Page, checkWhitespace = false) {
  await page.goto("/cart");
  await page.getByRole("link", { name: "Tiếp tục thanh toán" }).click();
  await expect(page.getByRole("heading", { name: "Liên hệ", exact: true })).toBeVisible();
  const name = page.getByRole("textbox", { name: "Họ và tên" });
  await page.getByRole("textbox", { name: "Email" }).fill("buyer@example.test");
  await page.getByRole("textbox", { name: "Điện thoại" }).fill("0900000000");
  const next = page.getByRole("button", { name: "Tiếp tục", exact: true });
  if (checkWhitespace) {
    await name.fill("   ");
    await next.click();
    await expect(page.getByRole("alert")).toContainText("Kiểm tra thông tin liên hệ");
  }
  await name.fill(" Browser Buyer ");
  await next.click();
}

async function reviewPickup(page: Page, free = false) {
  const before = await page.request.get("/api/products/wahoo-rpm-cadence-sensor");
  const stock = (await before.json()).variants[0].available;
  await addPickupItem(page);
  await enterContact(page, free);
  await selectPickup(page, free);
  return stock;
}

async function selectPickup(page: Page, free: boolean) {
  await expect(page.getByRole("heading", { name: "Nhận hàng" })).toBeFocused();
  await expect(page.getByText("Mã giảm giá chỉ áp dụng cho sản phẩm, không áp dụng cho dịch vụ xưởng.")).toBeVisible();
  await page.getByRole("combobox", { name: "Cửa hàng", exact: true }).selectOption({ label: "Thành phố Hồ Chí Minh" });
  if (free) {
    const promo = page.getByRole("button", { name: "Có mã giảm giá?" });
    // A code stays after a return to this step.
    if (await promo.isVisible()) {
      await promo.click();
      await page.getByRole("textbox", { name: "Mã giảm giá" }).fill("E2E-FREE");
    } else await expect(page.getByText("E2E-FREE", { exact: true })).toBeVisible();
  }
  const review = page.getByRole("button", { name: "Kiểm tra đơn", exact: true });
  await review.click();
  await page.getByRole("combobox", { name: "Giờ nhận hàng" }).selectOption({ index: 1 });
  await review.click();
  await expect(page.getByRole("heading", { name: "Kiểm tra đơn" })).toBeFocused();
  await expect(page.getByText("Tổng thanh toán", { exact: true })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
}

for (const [status, code] of [[404, "bike_not_found"], [409, "bike_unavailable"]] as const) {
  test(`explains how to continue checkout when the linked bike returns ${code}`, async ({ page }) => {
    await addPickupItem(page);
    await enterContact(page);
    await page.getByRole("combobox", { name: "Cửa hàng", exact: true }).selectOption({ label: "Thành phố Hồ Chí Minh" });
    await page.route("**/api/quotes/preview", (route) => route.fulfill({ status, json: { detail: { code } } }));
    await page.getByRole("button", { name: "Kiểm tra đơn", exact: true }).click();
    await expect(page.getByRole("alert")).toHaveText("Xe đạp liên kết không còn khả dụng. Hãy xóa phụ tùng liên kết đó khỏi giỏ hàng rồi thử lại.");
  });
}

test("reviews pickup then retries a lost zero-payment response without duplicating the sale", async ({ page, isMobile, browser }) => {
  await page.emulateMedia({ reducedMotion: "reduce", colorScheme: isMobile ? "dark" : "light" });
  const cues = await watchCues(page);
  await page.addInitScript(() => localStorage.setItem("tori-sound", "on"));
  const stock = await reviewPickup(page, true);
  const attempts: string[] = [];
  let firstOrder = "";
  await page.route("**/api/orders", async (route) => {
    attempts.push(route.request().headers()["idempotency-key"]);
    if (attempts.length === 1) {
      const response = await route.fetch({ postData: { ...route.request().postDataJSON(), name: "" } });
      expect(response.status()).toBe(422);
      return route.fulfill({ response });
    }
    expect(route.request().postDataJSON().name).toBe("Corrected Buyer");
    if (attempts.length > 2) return route.continue();
    const response = await route.fetch();
    expect(response.status()).toBe(201);
    firstOrder = (await response.json()).order_id;
    await route.abort();
  });
  const place = page.getByRole("button", { name: "Đặt đơn không cần thanh toán" });
  await place.click();
  await expect(page.getByRole("heading", { name: "Liên hệ" })).toBeVisible();
  await expect(page.getByRole("alert")).toContainText("Kiểm tra thông tin liên hệ");
  expect(await cues()).toBe(0);
  await page.getByRole("textbox", { name: "Họ và tên" }).fill(" Corrected Buyer ");
  await page.getByRole("button", { name: "Tiếp tục", exact: true }).click();
  await selectPickup(page, true);
  await place.click();
  await expect(page.getByRole("alert")).toHaveText("Không thể hoàn tất yêu cầu. Hãy thử lại.");
  expect(await cues()).toBe(0);
  await expect(page.getByRole("button", { name: "Quay lại", exact: true })).toBeDisabled();
  await page.getByRole("button", { name: "Giỏ hàng (1)", exact: true }).click();
  await expect(page.getByRole("dialog").getByText("Giỏ hàng đang trống.")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(place).toBeEnabled();
  await place.click();
  await expect(page.getByRole("heading", { name: "Đơn hàng đã được xác nhận" })).toBeVisible();
  await expect(page.getByText(firstOrder.slice(0, 8).toUpperCase(), { exact: true })).toBeVisible();
  // The order lookup of a guest takes only the whole ID.
  await expect(page.getByText(firstOrder, { exact: true })).toBeVisible();
  await expect(page).toHaveURL(`/orders/${firstOrder}/result`);
  await expect.poll(cues).toBe(1);
  await page.reload();
  await expect(page.getByRole("heading", { name: "Đơn hàng đã được xác nhận" })).toBeVisible();
  expect(await cues()).toBe(0);
  await page.getByRole("link", { name: "Xem đơn hàng" }).focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(`/orders/${firstOrder}`);
  await expect(page.getByRole("heading", { name: /^Đơn hàng [A-Z0-9]{8}$/ })).toBeFocused();
  await expect(page.getByText(/Đã đặt lịch/)).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
  const stranger = await browser.newPage();
  try {
    const url = page.url();
    const orderURL = new URL(`/api/orders/${firstOrder}`, url).href;
    expect((await stranger.request.get(orderURL)).status()).toBe(401);
    // Looking at a cart starts no guest session any more, so ask for one.
    expect((await stranger.request.post(new URL("/api/bookings/assessment-session", url).href, { headers: { Origin: new URL(url).origin } })).status()).toBe(204);
    expect((await stranger.request.get(orderURL)).status()).toBe(404);
    await stranger.goto(url);
    await expect(stranger.getByRole("heading", { name: "Không thể mở đơn hàng." })).toBeVisible();
    await expect(stranger.getByText(firstOrder)).toHaveCount(0);
  } finally {
    await stranger.close();
  }
  expect(attempts).toHaveLength(3);
  expect(attempts[0]).not.toBe(attempts[1]);
  expect(attempts[1]).toBe(attempts[2]);
  const order = await page.request.get(`/api/orders/${firstOrder}`);
  expect(await order.json()).toMatchObject({ id: firstOrder, state: "kept", total_minor: 0 });
  const after = await page.request.get("/api/products/wahoo-rpm-cadence-sensor");
  expect((await after.json()).variants[0].available).toBe(stock - 1);
  await page.unroute("**/api/orders");
  await reviewPickup(page, true);
  const placement = page.waitForResponse((response) => new URL(response.url()).pathname === "/api/orders" && response.request().method() === "POST");
  await place.click();
  const second = await placement;
  expect(second.status()).toBe(201);
  const secondOrder = (await second.json()).order_id;
  expect(secondOrder).not.toBe(firstOrder);
  await expect(page).toHaveURL(`/orders/${secondOrder}/result`);
  await expect(page.getByText(secondOrder.slice(0, 8).toUpperCase(), { exact: true })).toBeVisible();
  await expect(page.getByText(secondOrder, { exact: true })).toBeVisible();
  expect((await page.request.get(`/api/orders/${firstOrder}`)).status()).toBe(200);
});

async function placePositiveOrder(page: Page) {
  const placement = page.waitForResponse((response) => new URL(response.url()).pathname === "/api/orders" && response.request().method() === "POST");
  await page.getByRole("button", { name: "Tiếp tục thanh toán bằng thẻ" }).click();
  const response = await placement;
  expect(response.status()).toBe(201);
  const { order_id: id } = await response.json();
  await expect(page.getByRole("heading", { name: "Xác nhận thanh toán bằng thẻ" })).toBeFocused();
  return `/orders/${id}`;
}

paymentTest("shows the existing order before reopening a pending checkout", async ({ page, browser }) => {
  await reviewPickup(page);
  const path = await placePositiveOrder(page);
  const { total_minor, lines } = await (await page.request.get(`/api${path}`)).json();
  const amount = new Intl.NumberFormat("vi-VN", { style: "currency", currency: "VND" }).format(total_minor);
  await expect(page.getByText(amount, { exact: true })).toBeVisible();
  await expect(page.getByText(`1 × ${lines[0].name}`, { exact: true })).toBeVisible();
  await page.goto("/checkout");
  await expect(page.getByText("Bạn có đơn đang chờ thanh toán")).toBeVisible();
  await expect(page.getByText(amount, { exact: true })).toBeVisible();
  await expect(page.getByLabel("Họ và tên")).toHaveCount(0);
  const stranger = await browser.newPage();
  try {
    expect((await stranger.request.get(new URL(`/api${path}`, page.url()).href)).status()).toBe(401);
    await stranger.goto(new URL(page.url()).origin + "/checkout?payment=" + path.split("/").at(-1));
    await expect(stranger.getByRole("alert")).toContainText("Không thể mở đơn hàng");
    await expect(stranger.getByRole("button", { name: "Mở phiên thanh toán" })).toHaveCount(0);
  } finally {
    await stranger.close();
  }
});

test("shows a refused discount beside the code and lets the customer remove it", async ({ page }) => {
  await addPickupItem(page);
  await enterContact(page);
  await page.getByRole("combobox", { name: "Cửa hàng", exact: true }).selectOption({ label: "Thành phố Hồ Chí Minh" });
  await page.getByRole("button", { name: "Có mã giảm giá?" }).click();
  await page.getByRole("textbox", { name: "Mã giảm giá" }).fill("KHONG-CO");
  const review = page.getByRole("button", { name: "Kiểm tra đơn", exact: true });
  const refused = page.waitForResponse((response) => response.url().includes("/api/quotes") && response.status() === 409);
  await review.click();
  expect((await (await refused).json()).detail).toMatchObject({ code: "discount_unavailable", discount_codes: ["KHONG-CO"] });
  await expect(page.getByRole("alert")).toHaveText("Mã sau không dùng được: KHONG-CO. Hãy xóa mã để tiếp tục.");
  await expect(page.getByRole("heading", { name: "Kiểm tra đơn" })).toHaveCount(0);
  await page.getByRole("button", { name: "Xóa mã KHONG-CO" }).click();
  await expect(page.getByRole("alert")).toHaveCount(0);
});

paymentTest("resumes a pending payment in the mounted shop and recovers from decline and a lost response", async ({ page, isMobile }) => {
  await page.emulateMedia({ reducedMotion: "reduce", colorScheme: isMobile ? "dark" : "light" });
  const stock = await reviewPickup(page);
  const header = await page.getByRole("banner").elementHandle();
  const orderPath = await placePositiveOrder(page);
  await page.getByRole("link", { name: "Xem trạng thái đơn hàng" }).click();
  await expect(page.getByRole("heading", { name: "Đơn hàng đang chờ xác nhận" })).toBeVisible();
  await page.getByRole("link", { name: "Xem đơn hàng" }).click();
  await expect(page).toHaveURL(orderPath);
  const pending = await page.request.get(`/api${orderPath}`);
  expect(await pending.json()).toMatchObject({ state: "pending", appointment: { state: "held" } });
  const resume = page.getByRole("link", { name: "Tiếp tục thanh toán bằng thẻ" });
  await resume.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "Xác nhận thanh toán bằng thẻ" })).toBeFocused();
  await page.route(`**/api${orderPath}/session`, (route) => route.abort(), { times: 1 });
  let confirmations = 0;
  await page.route(`**/api/e2e${orderPath}/capture`, async (route) => {
    if (++confirmations === 1) return route.fulfill({ status: 402 });
    if (confirmations === 2) return route.abort();
    const capture = await route.fetch();
    expect(await capture.json()).toEqual({ state: "kept" });
    await route.abort();
  });
  const open = page.getByRole("button", { name: "Mở phiên thanh toán" });
  await open.click();
  await expect(page.getByRole("status")).toHaveText(/Chưa thể mở thanh toán/);
  await page.getByRole("button", { name: "Kiểm tra lại phiên thanh toán" }).click();
  const confirm = page.getByRole("button", { name: "Confirm test card" });
  await confirm.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("alert")).toHaveText("Test card declined. Try again.");
  expect((await (await page.request.get(`/api${orderPath}`)).json()).state).toBe("pending");
  await confirm.click();
  await expect(page.getByRole("heading", { name: "Đơn hàng đang chờ xác nhận" })).toBeVisible();
  await resume.click();
  await open.click();
  await confirm.click();
  await expect(page).toHaveURL(`${orderPath}/result`);
  await expect(page.getByRole("heading", { name: "Đơn hàng đã được xác nhận" })).toBeVisible();
  expect(await header.evaluate((element) => element.isConnected)).toBe(true);
  expect(confirmations).toBe(3);
  await expect(page.getByRole("button", { name: "Giỏ hàng (0)", exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("heading", { name: "Đơn hàng đã được xác nhận" })).toBeVisible();
  expect((await (await page.request.get(`/api${orderPath}`)).json()).appointment.state).toBe("booked");
  expect((await (await page.request.get("/api/products/wahoo-rpm-cadence-sensor")).json()).variants[0].available).toBe(stock - 1);
});

const stripeScript = `
    window.Stripe = (key, { locale }) => {
      if (key !== "pk_test_browser_fixture") throw new Error("Unexpected publishable key");
      return {
        elements() {}, createToken() {}, createPaymentMethod() {}, confirmCardPayment() {},
        initCheckoutElementsSdk({ clientSecret, elementsOptions }) {
          let attempts = 0;
          const frame = document.createElement("iframe");
          frame.title = "Test Stripe payment element";
          frame.dataset.theme = elementsOptions.appearance.theme;
          frame.dataset.locale = locale;
          frame.srcdoc = '<label>Test card <input autocomplete="off"></label>';
          return {
            on() {},
            changeAppearance(appearance) { frame.dataset.theme = appearance.theme; },
            createPaymentElement() {
              return {
                mount(node) { node.append(frame); }, destroy() { frame.remove(); },
                on(event, handler) { if (event === "ready") queueMicrotask(handler); }, off() {},
              };
            },
            async loadActions() {
              return { type: "success", actions: {
                getSession: () => ({ canConfirm: true, total: { total: { amount: "₫100,000" } } }),
                async confirm({ redirect }) {
                  if (redirect !== "if_required") throw new Error("Unexpected redirect mode");
                  if (++attempts <= 2) return { type: "error", error: {
                    code: "paymentFailed", message: "Raw provider text",
                    paymentFailed: { declineCode: attempts === 1 ? "insufficient_funds" : "stolen_card" },
                  } };
                  await new Promise((resolve) => {
                    const dialog = document.createElement("dialog");
                    const approve = document.createElement("button");
                    approve.textContent = "Approve test authentication";
                    approve.onclick = () => { dialog.remove(); resolve(); };
                    dialog.append(approve);
                    document.body.append(dialog);
                    dialog.showModal();
                  });
                  const response = await fetch("/api/e2e/orders/" + encodeURIComponent(clientSecret) + "/capture", { method: "POST" });
                  if (!response.ok) throw new Error("Test capture failed");
                  return { type: "success" };
                },
              }};
            },
          };
        },
      };
    };
`;

stripeTest("confirms through Stripe Elements, including decline and authentication", async ({ page, isMobile }) => {
  await page.emulateMedia({ colorScheme: isMobile ? "dark" : "light" });
  await page.route("https://js.stripe.com/**", (route) => route.fulfill({ contentType: "text/javascript", body: stripeScript }));
  await reviewPickup(page);
  const orderPath = await placePositiveOrder(page);
  if (!isMobile) await setLanguage(page, "en");
  await page.getByRole("button", { name: isMobile ? "Mở phiên thanh toán" : "Open payment session" }).click();
  const frame = page.locator('iframe[title="Test Stripe payment element"]');
  await expect(frame).toHaveAttribute("data-theme", isMobile ? "night" : "stripe");
  await expect(frame).toHaveAttribute("data-locale", isMobile ? "vi" : "en");
  await frame.contentFrame().getByRole("textbox", { name: "Test card" }).fill("fixture");
  const pay = page.getByRole("button", { name: isMobile ? "Thanh toán ₫100,000" : "Pay ₫100,000" });
  await pay.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("alert")).toHaveText(isMobile ? "Thẻ không đủ số dư. Hãy dùng thẻ khác." : "Your card has insufficient funds. Use another card.");
  await expect(pay).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("alert")).toHaveText(isMobile ? "Thẻ bị từ chối. Hãy dùng thẻ khác hoặc liên hệ ngân hàng phát hành thẻ." : "Your card was declined. Use another card or contact your card issuer.");
  await pay.click();
  const approve = page.getByRole("button", { name: "Approve test authentication" });
  await expect(approve).toBeFocused();
  await expect(page.getByRole("button", { name: isMobile ? "Đang xác nhận thanh toán…" : "Confirming payment…", includeHidden: true })).toBeDisabled();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(`${orderPath}/result`);
  await expect(page.getByRole("heading", { name: isMobile ? "Đơn hàng đã được xác nhận" : "Order confirmed" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
});

stripeTest("loads Stripe.js again when the customer returns after a failed load", async ({ page }) => {
  let blocked = true;
  await page.route("https://js.stripe.com/**", (route) => blocked ? route.abort() : route.fulfill({ contentType: "text/javascript", body: stripeScript }));
  await reviewPickup(page);
  await placePositiveOrder(page);
  const open = page.getByRole("button", { name: "Mở phiên thanh toán" });
  await open.click();
  await expect(page.getByRole("alert")).toHaveText("Không thể mở biểu mẫu thanh toán. Hãy xem trạng thái đơn hàng.");
  blocked = false;
  await page.getByRole("link", { name: "Xem trạng thái đơn hàng" }).click();
  await page.getByRole("link", { name: "Tiếp tục thanh toán bằng thẻ" }).click();
  await open.click();
  await expect(page.locator('iframe[title="Test Stripe payment element"]')).toBeVisible();
});

test("a build without a card key cannot place a card order but still places a free one", async ({ page }) => {
  let placements = 0;
  page.on("request", (request) => { if (request.method() === "POST" && new URL(request.url()).pathname === "/api/orders") placements += 1; });
  await reviewPickup(page);
  await expect(page.getByRole("alert")).toHaveText(/Thanh toán bằng thẻ hiện chưa sẵn sàng/);
  await expect(page.getByRole("button", { name: "Tiếp tục thanh toán bằng thẻ" })).toBeDisabled();
  expect(placements).toBe(0);
  await page.getByRole("button", { name: "Quay lại", exact: true }).click();
  await selectPickup(page, true);
  await expect(page.getByRole("alert")).toHaveCount(0);
  await page.getByRole("button", { name: "Đặt đơn không cần thanh toán" }).click();
  await expect(page.getByRole("heading", { name: "Đơn hàng đã được xác nhận" })).toBeVisible();
});

test("Android checkout keeps the test-mode notice when reviewing and confirming a free order", async ({ page }) => {
  await page.addInitScript(() => {
    localStorage.setItem("tori-locale", "vi");
    sessionStorage.setItem("tori-embedded", "android");
  });
  await reviewPickup(page, true);
  const disclosure = page.getByRole("main").getByText("Chế độ thử: không trừ tiền thật.", { exact: true });
  await expect(disclosure).toBeVisible();
  await page.getByRole("button", { name: "Đặt đơn không cần thanh toán" }).click();
  await expect(page.getByRole("heading", { name: "Đơn hàng đã được xác nhận" })).toBeVisible();
  await expect(disclosure).toBeVisible();
});

paymentTest("a server without a card key refuses the order and lets the customer go back", async ({ page }) => {
  await reviewPickup(page);
  await page.route("**/api/orders", (route) => route.fulfill({ status: 503, json: { detail: { code: "payment_unavailable" } } }));
  await page.getByRole("button", { name: "Tiếp tục thanh toán bằng thẻ" }).click();
  await expect(page.getByRole("alert")).toHaveText(/Đơn chưa được đặt và hàng chưa được giữ/);
  await expect(page.getByRole("button", { name: "Quay lại", exact: true })).toBeEnabled();
});

paymentTest("a placement replay already under review goes to the result instead of card confirmation", async ({ page }) => {
  await reviewPickup(page);
  const orderId = crypto.randomUUID();
  const keys: string[] = [];
  await page.route("**/api/orders", (route) => {
    keys.push(route.request().headers()["idempotency-key"]);
    if (keys.length === 1) return route.abort();
    return route.fulfill({ status: 201, json: { order_id: orderId, state: "checking" } });
  });
  const pay = page.getByRole("button", { name: "Tiếp tục thanh toán bằng thẻ" });
  await pay.click();
  await expect(page.getByRole("alert")).toHaveText("Không thể hoàn tất yêu cầu. Hãy thử lại.");
  await pay.click();
  await expect(page).toHaveURL(`/orders/${orderId}/result`);
  expect(keys).toEqual([keys[0], keys[0]]);
  await expect(page.getByRole("button", { name: "Mở phiên thanh toán" })).toHaveCount(0);
});

paymentTest("duplicate capture does not consume stock twice", async ({ page, baseURL, isMobile }) => {
  const stock = await reviewPickup(page);
  const orderPath = await placePositiveOrder(page);
  await page.getByRole("link", { name: "Xem trạng thái đơn hàng" }).click();
  await page.getByRole("link", { name: "Xem đơn hàng" }).click();
  await page.evaluate(() => history.replaceState(history.state, "", "?status=paid"));
  await expect(page.getByRole("status")).toHaveText("Đơn hàng đang chờ xác nhận");
  await expect(page.getByText("Chưa trả", { exact: true })).toBeVisible();
  const resume = page.getByRole("link", { name: "Tiếp tục thanh toán bằng thẻ" });
  await expect(resume).toBeVisible();
  await page.route(`**/api${orderPath}`, async (route) => {
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...(await response.json()), state: "checking" } });
  }, { times: 1 });
  const refresh = page.getByRole("button", { name: "Cập nhật trạng thái" });
  await refresh.click();
  await expect(page.getByRole("status")).toHaveText("Đang kiểm tra thanh toán");
  await expect(resume).toHaveCount(0);
  for (let attempt = 0; attempt < 2; attempt += 1) {
    const captured = await page.request.post(`/api/e2e${orderPath}/capture`, { headers: { Origin: baseURL! } });
    expect(await captured.json()).toEqual({ state: "kept" });
  }
  await refresh.click();
  await expect(page.getByRole("status")).toHaveText("Đơn hàng đã được xác nhận");
  await expect(page.getByText(/Đã đặt lịch/)).toBeVisible();
  await expect(resume).toHaveCount(0);
  expect((await (await page.request.get("/api/products/wahoo-rpm-cadence-sensor")).json()).variants[0].available).toBe(stock - 1);
  await expect(page.getByRole("button", { name: "Giỏ hàng (0)", exact: true })).toBeVisible();
  if (isMobile) {
    await page.getByRole("button", { name: "Mở menu" }).click();
    await page.getByRole("menuitem", { name: "Xe đạp", exact: true }).click();
  } else {
    await page.getByRole("link", { name: "Xe đạp", exact: true }).click();
  }
  await page.getByRole("link", { name: /Giant Defy Advanced 2/ }).click();
  await page.getByRole("button", { name: "Thêm vào giỏ", exact: true }).click();
  await expect(page.getByRole("button", { name: "Giỏ hàng (1)", exact: true })).toBeVisible();
});

for (const mixed of [false, true]) {
  paymentTest(`discloses Quick Check no-show terms before Pay ${mixed ? "with goods" : "without promo fields"}`, async ({ page, baseURL }) => {
    if (mixed) await addPickupItem(page);
    const stores = await page.request.get("/api/stores");
    const store = (await stores.json()).find((row: { code: string }) => row.code === "hcmc");
    const day = new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Ho_Chi_Minh" }).format(Date.now() + 2 * 86_400_000);
    const availability = await page.request.get(`/api/workshop/availability?store_id=${store.id}&day=${day}&service=quick-check`);
    expect(availability.ok()).toBe(true);
    const { starts_at: starts } = await availability.json();
    expect(starts.length).toBeGreaterThan(0);
    const cart = await page.request.get("/api/cart");
    const currentCart = await cart.json();
    const added = await page.request.post("/api/cart/services", {
      headers: { Origin: baseURL! },
      data: { checkout_id: currentCart.checkout_id, revision: currentCart.revision, service: "quick-check", store_id: store.id, starts_at: starts[0] },
    });
    expect(added.status()).toBe(201);
    await enterContact(page);
    const promo = page.getByRole("button", { name: "Có mã giảm giá?" });
    if (mixed) {
      await expect(promo).toBeVisible();
      await selectPickup(page, false);
    } else {
      await expect(page.getByText("Đơn này chỉ gồm dịch vụ xưởng.")).toBeVisible();
      await expect(promo).toHaveCount(0);
      await page.getByRole("button", { name: "Kiểm tra đơn", exact: true }).click();
    }
    await expect(page.getByRole("button", { name: "Tiếp tục thanh toán bằng thẻ" })).toBeEnabled();
    const quickCheck = page.getByRole("listitem").filter({ hasText: "Kiểm tra nhanh" });
    await expect(quickCheck).toContainText(/30 phút.*190\.000.*Phí vắng hẹn: 57\.000.*Số tiền hoàn lại nếu vắng hẹn: 133\.000/);
    await expect(page.getByText(/tự đổi lịch đến 24 giờ.*Hủy trước giờ hẹn được hoàn toàn bộ tiền dịch vụ/)).toBeVisible();
    await expect(page.getByText(/nhân viên ghi nhận lý do từ 15 phút sau giờ hẹn/)).toBeVisible();
    await expect(page.getByText(/xác nhận hủy hoặc ghi nhận vắng hẹn.*tiền về thẻ tùy thuộc vào ngân hàng.*xưởng có lỗi.*hoàn đủ tiền dịch vụ/)).toBeVisible();
    await expect(page.getByText(/liên hệ xưởng đã đặt và cung cấp mã đơn hàng/)).toBeVisible();
    await expect(page.getByText(/Mã giảm giá chỉ áp dụng cho sản phẩm/)).toBeVisible();
    await expect(promo).toHaveCount(0);
    if (!mixed) {
      await page.route("**/api/orders", (route) => route.fulfill({ status: 409, json: { detail: { code: "workshop_unavailable" } } }));
      await page.getByRole("button", { name: "Tiếp tục thanh toán bằng thẻ" }).click();
      await expect(page.getByRole("link", { name: "Quay lại giỏ hàng" })).toHaveAttribute("href", "/cart");
      await expect(page.getByRole("button", { name: "Quay lại", exact: true })).toBeEnabled();
    }
  });
}

paymentTest("cancels a captured pickup order and safely retries a lost response", async ({ page, baseURL }) => {
  const stock = await reviewPickup(page);
  const placement = page.waitForResponse((response) => new URL(response.url()).pathname === "/api/orders" && response.request().method() === "POST");
  await page.getByRole("button", { name: "Tiếp tục thanh toán bằng thẻ" }).click();
  const { order_id: id } = await (await placement).json();
  const path = `/orders/${id}`;
  expect((await page.request.post(`/api/e2e${path}/capture`, { headers: { Origin: baseURL! } })).ok()).toBe(true);
  await page.goto(path);
  const cancel = page.getByRole("button", { name: "Hủy toàn bộ hàng nhận tại cửa hàng" });
  await expect(cancel).toBeDisabled();
  const attempts: { key: string; body: unknown }[] = [];
  await page.route(`**/api${path}/cancel`, async (route) => {
    attempts.push({ key: route.request().headers()["idempotency-key"], body: route.request().postDataJSON() });
    if (attempts.length > 1) return route.continue();
    expect((await route.fetch()).ok()).toBe(true);
    await route.abort();
  });
  await page.getByRole("checkbox", { name: "Tôi muốn hủy các món hàng này" }).check();
  await cancel.click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Hủy toàn bộ hàng nhận tại cửa hàng" }).click();
  await page.getByRole("button", { name: "Gửi lại cùng yêu cầu" }).click();
  await expect(page.getByText("Đã hủy hàng nhận tại cửa hàng", { exact: true })).toBeVisible();
  await expect(page.getByText(/Chờ hoàn tiền — chưa hoàn/)).toBeVisible();
  expect(attempts).toHaveLength(2);
  expect(attempts[0].key).toBeTruthy();
  expect(attempts[1]).toEqual(attempts[0]);
  expect(attempts[0].body).toMatchObject({ shipment_ids: [] });
  const detail = await (await page.request.get(`/api${path}`)).json();
  expect(detail.refunds).toEqual([{ amount_minor: detail.total_minor, status: "due", includes_delivery_fee: false }]);
  expect((await (await page.request.get("/api/products/wahoo-rpm-cadence-sensor")).json()).variants[0].available).toBe(stock);
});

stripeTest("says before a card payment what happens to a parcel nobody takes, and only for a delivery", async ({ page }) => {
  // Two ways through checkout on a development server that may have just started.
  test.setTimeout(60_000);
  await reviewPickup(page);
  const notes = {
    vi: "Mỗi kiện được giao tối đa 2 lần. Nếu không gặp bạn cả 2 lần hoặc bạn từ chối nhận, kiện về cửa hàng. Khi hàng về, số tiền bạn đã trả cho các món trong kiện được hoàn vào thẻ, còn phí giao hàng không được hoàn.",
    en: "Each shipment gets at most 2 delivery attempts. If we miss you both times, or you refuse it, it goes back to the store. Once it is back, what you paid for its items is refunded to your card, but the delivery fee is not.",
  };
  await expect(page.getByRole("button", { name: "Tiếp tục thanh toán bằng thẻ" })).toBeVisible();
  await expect(page.getByText(notes.vi)).toHaveCount(0);
  await page.getByRole("button", { name: "Quay lại" }).click();
  await page.getByRole("combobox", { name: "Cách nhận hàng" }).selectOption("delivery");
  await page.getByRole("combobox", { name: "Tỉnh hoặc thành phố" }).fill("ho chi minh");
  await page.getByRole("combobox", { name: "Tỉnh hoặc thành phố" }).press("Enter");
  await page.getByRole("combobox", { name: "Phường, xã hoặc đặc khu" }).fill("sai gon");
  await page.getByRole("option", { name: "Phường Sài Gòn", exact: true }).click();
  await page.getByRole("textbox", { name: "Số nhà, tên đường" }).fill("12 Lê Lợi");
  await page.getByRole("button", { name: "Kiểm tra đơn", exact: true }).click();
  await expect(page.getByText(notes.vi)).toBeVisible();
  await setLanguage(page, "en");
  await expect(page.getByText(notes.en)).toBeVisible();
});

test("picks a province, then one of its wards, and quotes that delivery area", async ({ page, isMobile }, testInfo) => {
  await page.emulateMedia({ reducedMotion: "reduce", colorScheme: isMobile ? "dark" : "light" });
  await addPickupItem(page);
  await enterContact(page);
  await page.getByRole("combobox", { name: "Cách nhận hàng" }).selectOption("delivery");
  const province = page.getByRole("combobox", { name: "Tỉnh hoặc thành phố" });
  const ward = page.getByRole("combobox", { name: "Phường, xã hoặc đặc khu" });
  const review = page.getByRole("button", { name: "Kiểm tra đơn", exact: true });
  await expect(ward).toHaveCount(0);
  await province.click();
  await expect(page.getByRole("option")).toHaveCount(34);
  // Typed without accents, chosen with the keyboard.
  await province.fill("da nang");
  await expect(page.getByRole("option")).toHaveText(["Thành phố Đà Nẵng"]);
  await province.press("Enter");
  await expect(province).toHaveValue("Thành phố Đà Nẵng");
  await ward.fill("hai chau");
  await page.getByRole("option", { name: "Phường Hải Châu", exact: true }).click();
  // Typed after a tap, as a customer does: the text replaces the chosen place.
  await province.click();
  await page.keyboard.type("ho chi minh");
  await expect(province).toHaveValue("ho chi minh");
  await province.press("Enter");
  await expect(province).toHaveValue("Thành phố Hồ Chí Minh");
  await expect(ward).toHaveValue("");
  await page.getByRole("textbox", { name: "Số nhà, tên đường" }).fill(" 12 Lê Lợi ");
  await review.click();
  await expect(ward).toBeFocused();
  await ward.fill("sai gon");
  await expect(page.getByRole("option", { name: "Phường Sài Gòn", exact: true })).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath("place-picker.png"), animations: "disabled" });
  await page.getByRole("option", { name: "Phường Sài Gòn", exact: true }).click();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
  const quoted = page.waitForRequest((request) => request.method() === "POST" && request.url().endsWith("/api/quotes"));
  await review.click();
  expect((await quoted).postDataJSON()).toMatchObject({
    delivery_locality: "ho-chi-minh", delivery_address: "12 Lê Lợi, Phường Sài Gòn, Thành phố Hồ Chí Minh",
  });
  await expect(page.getByText("Giao hàng · 12 Lê Lợi, Phường Sài Gòn, Thành phố Hồ Chí Minh")).toBeVisible();
  await expect(page.getByText("20.000", { exact: false }).first()).toBeVisible();
  // The store sends the parcel; it is not where the parcel goes.
  await expect(page.getByText(/^Giao từ Thành phố Hồ Chí Minh\s*Dự kiến nhận: \d{1,2}\D+\d{1,2}/)).toBeVisible();
});

test("delivers to an area the shop added itself, which has no list of wards", async ({ page }) => {
  await page.route("**/api/zones", async (route) => {
    const zones = await (await route.fetch()).json();
    await route.fulfill({ json: [...zones, { ...zones[0], locality: "new-area", name_vi: "Khu vực mới", name_en: "New area" }] });
  });
  await addPickupItem(page);
  await enterContact(page);
  await page.getByRole("combobox", { name: "Cách nhận hàng" }).selectOption("delivery");
  const area = page.getByRole("combobox", { name: "Tỉnh hoặc thành phố" });
  await area.fill("khu vuc moi");
  // The routed list arrives a moment later; Enter on an empty list picks nothing.
  await expect(page.getByRole("option")).toHaveText(["Khu vực mới"]);
  await area.press("Enter");
  await expect(area).toHaveValue("Khu vực mới");
  await expect(page.getByRole("combobox", { name: "Phường, xã hoặc đặc khu" })).toHaveCount(0);
  await page.getByRole("textbox", { name: "Số nhà, tên đường và phường, xã hoặc đặc khu" }).fill("12 Lê Lợi, Phường 1");
  const quoted = page.waitForRequest((request) => request.method() === "POST" && request.url().endsWith("/api/quotes"));
  await page.getByRole("button", { name: "Kiểm tra đơn", exact: true }).click();
  expect((await quoted).postDataJSON()).toMatchObject({ delivery_locality: "new-area", delivery_address: "12 Lê Lợi, Phường 1, Khu vực mới" });
});

const savedDraft = (page: Page) => page.evaluate(() => sessionStorage.getItem("tori-checkout"));

test("Back, Forward and reload keep the typed details until the order is placed", async ({ page }) => {
  await addPickupItem(page);
  await enterContact(page);
  await expect(page).toHaveURL(/\/checkout\?step=2$/);
  const store = page.getByRole("combobox", { name: "Cửa hàng", exact: true });
  await store.selectOption({ label: "Thành phố Hồ Chí Minh" });
  const chosen = await store.inputValue();
  await page.goBack();
  await expect(page.getByRole("heading", { name: "Liên hệ" })).toBeFocused();
  await expect(page.getByRole("textbox", { name: "Họ và tên" })).toHaveValue("Browser Buyer");
  await expect(page.getByRole("textbox", { name: "Điện thoại" })).toHaveValue("0900000000");
  await page.goForward();
  await expect(store).toHaveValue(chosen);
  await selectPickup(page, true);
  await expect(page).toHaveURL(/\/checkout\?step=3$/);

  await page.reload();
  await expect(page.getByRole("heading", { name: "Kiểm tra đơn" })).toBeVisible();
  await expect(page.getByText("Browser Buyer · buyer@example.test · 0900000000")).toBeVisible();
  await page.goBack();
  const slot = page.getByRole("combobox", { name: "Giờ nhận hàng" });
  await expect(slot).not.toHaveValue("");
  await expect(page.getByText("E2E-FREE", { exact: true })).toBeVisible();
  await page.reload();
  await expect(store).toHaveValue(chosen);
  await expect(slot).not.toHaveValue("");
  await page.goForward();
  const place = page.getByRole("button", { name: "Đặt đơn không cần thanh toán" });
  await expect(place).toBeEnabled();
  await page.getByRole("button", { name: "Quay lại", exact: true }).click();
  await expect(page).toHaveURL(/\/checkout\?step=2$/);
  await page.getByRole("button", { name: "Quay lại", exact: true }).click();
  await expect(page).toHaveURL(/\/checkout$/);
  await page.goForward();
  await page.goForward();

  expect(await savedDraft(page)).toContain("buyer@example.test");
  expect(await savedDraft(page)).not.toMatch(/token|secret|idempotency/i);
  await place.click();
  await expect(page.getByRole("heading", { name: "Đơn hàng đã được xác nhận" })).toBeVisible();
  expect(await savedDraft(page)).toBeNull();
  await page.goBack();
  await expect(page.getByRole("heading", { name: "Chưa có gì để thanh toán" })).toBeVisible();
  expect(await savedDraft(page)).not.toContain("buyer@example.test");
});

test("a reload after a lost response leads to the free order that was placed", async ({ page }) => {
  await reviewPickup(page, true);
  const place = page.getByRole("button", { name: "Đặt đơn không cần thanh toán" });
  const failed = page.getByRole("alert").filter({ hasText: "Không thể hoàn tất yêu cầu. Hãy thử lại." });
  // The request never arrived, so nothing was placed: the reload shows the same review again.
  await page.route("**/api/orders", (route) => route.abort());
  await place.click();
  await expect(failed).toBeVisible();
  await page.reload();
  await expect(place).toBeEnabled();
  await page.unroute("**/api/orders");

  let order = "";
  await page.route("**/api/orders", async (route) => {
    if (!order) order = (await (await route.fetch()).json()).order_id;
    await route.abort();
  });
  await place.click();
  await expect(failed).toBeVisible();
  expect(order).toMatch(/^[0-9a-f-]{36}$/);
  // Still offline: the order is not forgotten.
  await page.reload();
  await expect(failed).toBeVisible();
  await page.unroute("**/api/orders");
  await page.getByRole("button", { name: "Thử lại", exact: true }).click();
  await expect(page).toHaveURL(`/orders/${order}/result`);
  await expect(page.getByRole("heading", { name: "Đơn hàng đã được xác nhận" })).toBeVisible();
  expect(await savedDraft(page)).toBeNull();
});

test("points that ran out before payment lead back to fulfilment with the reason", async ({ page }) => {
  await reviewPickup(page, true);
  await page.route("**/api/orders", (route) => route.fulfill({ status: 409, json: { detail: { code: "reward_balance_changed" } } }));
  await page.getByRole("button", { name: "Đặt đơn không cần thanh toán" }).click();
  await expect(page.getByRole("alert")).toHaveText("Không thể dùng số điểm này. Hãy xem số dư và điều kiện dùng điểm rồi thử lại.");
  await expect(page.getByRole("heading", { name: "Nhận hàng" })).toBeVisible();
  await expect(page.getByRole("combobox", { name: "Cửa hàng", exact: true })).toBeEnabled();
  await expect(page.getByRole("link", { name: "← Quay lại giỏ hàng" })).toBeVisible();
});

for (const leave of ["back", "cart"] as const) {
  test(`a slow quote does not pull the customer forward after leaving with ${leave}`, async ({ page }) => {
    await addPickupItem(page);
    await enterContact(page);
    await page.getByRole("combobox", { name: "Cửa hàng", exact: true }).selectOption({ label: "Thành phố Hồ Chí Minh" });
    const review = page.getByRole("button", { name: "Kiểm tra đơn", exact: true });
    await review.click();
    const slot = page.getByRole("combobox", { name: "Giờ nhận hàng" });
    await slot.selectOption({ index: 1 });
    let release = () => {};
    const held = new Promise<void>((resolve) => { release = resolve; });
    await page.route("**/api/quotes", async (route) => { await held; await route.continue(); });
    const asked = page.waitForRequest("**/api/quotes");
    await review.click();
    await asked;
    if (leave === "back") await page.goBack();
    else await page.getByRole("link", { name: "← Quay lại giỏ hàng" }).click();
    const heading = page.getByRole("heading", { name: leave === "back" ? "Liên hệ" : "Giỏ hàng", exact: true });
    await expect(heading).toBeVisible();
    const answered = page.waitForResponse("**/api/quotes");
    release();
    await (await answered).finished();
    await page.waitForTimeout(300);
    await expect(heading).toBeVisible();
    await expect(page).toHaveURL(leave === "back" ? /\/checkout$/ : /\/cart$/);
    if (leave === "back") {
      await page.goForward();
      await expect(review).toBeEnabled();
      await expect(slot).not.toHaveValue("");
    }
  });
}

test("hidden goods choices stay out of workshop-only quotes and payment changes", async ({ page }) => {
  const services = [{ id: "fixture", service: "Tune-up", service_revision: 1, store_id: 1, starts_at: "2099-01-01T02:00:00Z", ends_at: "2099-01-01T03:00:00Z", net_vnd: 200000 }];
  await page.addInitScript(() => localStorage.setItem("tori-locale", "vi"));
  await page.route("**/api/cart", (route) => route.fulfill({ json: { checkout_id: "fixture", revision: 3, usd_rate: null, lines: [], services } }));
  await page.route("**/api/checkout/payment-methods", (route) => route.fulfill({ json: {
    card: false, bank_transfer: true, cash_sign_in_required: false, cash_methods: [],
  } }));
  await page.route("**/api/quotes/preview", (route) => route.fulfill({ json: { total_minor: 200000 } }));
  await page.route("**/api/quotes", (route) => route.fulfill({ json: {
    checkout_id: "fixture", cart_revision: 3, quote_id: "quote", currency: "VND", expires_at: "2099-01-01T01:00:00Z",
    total_minor: 200000, fee_minor: 0, discount_minor: 0, services: [], allocations: [], delivery_routes: [],
    payment_method: route.request().postDataJSON().payment_method,
  } }));
  await page.goto("/");
  await page.evaluate(() => sessionStorage.setItem("tori-checkout", JSON.stringify({ checkout_id: "fixture", draft: {
    contact: { name: "Buyer", email: "buyer@example.test", phone: "0900000000" }, ready: true, method: "pickup",
    store: "1", province: "79", ward: null, address: "123 Main Street", codes: ["NOT-A-CODE"], points: "100", slots: [], slot: "7",
  } })));
  await page.goto("/checkout?step=2");
  await expect(page.getByText("NOT-A-CODE")).toHaveCount(0);
  const asked = page.waitForRequest("**/api/quotes");
  const preview = page.waitForRequest("**/api/quotes/preview");
  await page.getByRole("button", { name: "Kiểm tra đơn", exact: true }).click();
  const base = { checkout_id: "fixture", revision: 3, locale: "vi", discount_codes: [] };
  expect((await asked).postDataJSON()).toEqual(base);
  const bank = { ...base, payment_method: "bank_transfer" };
  expect((await preview).postDataJSON()).toEqual(bank);
  const payment = page.waitForRequest("**/api/quotes");
  await page.getByRole("radio", { name: /Chuyển khoản bằng mã VietQR/ }).click();
  expect((await payment).postDataJSON()).toEqual(bank);
});

test("a checkout opened before a release needs no other file to list the provinces", async ({ page }) => {
  await page.route("**/assets/provinces-*.js", (route) => route.fulfill({ status: 404, body: "" }));
  await addPickupItem(page);
  await enterContact(page);
  await page.getByRole("combobox", { name: "Cách nhận hàng" }).selectOption("delivery");
  await page.getByRole("combobox", { name: "Tỉnh hoặc thành phố" }).click();
  await expect(page.getByRole("option")).toHaveCount(34);
});

test("a checkout whose file is gone after a release offers a reload", async ({ page }) => {
  await addPickupItem(page);
  await page.goto("/cart");
  await page.route("**/assets/checkout-*.js", (route) => route.fulfill({ status: 404, body: "" }));
  await page.getByRole("link", { name: "Tiếp tục thanh toán" }).click();
  await expect(page.getByRole("button", { name: "Tải lại trang" })).toBeVisible();
});

test("a step opened without its details falls back to the first one", async ({ page }) => {
  await addPickupItem(page);
  await page.goto("/checkout?step=3");
  await expect(page.getByRole("heading", { name: "Liên hệ" })).toBeVisible();
  // Typing alone must not jump to the next step.
  await page.getByRole("textbox", { name: "Họ và tên" }).fill("Buyer");
  await page.getByRole("textbox", { name: "Email" }).fill("buyer@example.test");
  await page.getByRole("textbox", { name: "Điện thoại" }).fill("0900000000");
  await expect(page.getByRole("heading", { name: "Liên hệ" })).toBeVisible();
  await page.getByRole("button", { name: "Tiếp tục", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Nhận hàng" })).toBeFocused();
});

paymentTest("Back and reload after a lost card response let the customer resume the first order", async ({ page }) => {
  await reviewPickup(page);
  const keys: string[] = [];
  let first = "";
  await page.route("**/api/orders", async (route) => {
    keys.push(route.request().headers()["idempotency-key"]);
    if (keys.length > 1) return route.continue();
    const response = await route.fetch();
    expect(response.status()).toBe(201);
    first = (await response.json()).order_id;
    await route.abort();
  });
  const pay = page.getByRole("button", { name: "Tiếp tục thanh toán bằng thẻ" });
  await expect(page.getByText("Chế độ thử: không trừ tiền thật.")).toBeVisible();
  await pay.click();
  await expect(page.getByRole("alert")).toHaveText("Không thể hoàn tất yêu cầu. Hãy thử lại.");
  await page.goBack();
  await expect(page).toHaveURL(/\/checkout\?step=2$/);
  await expect(page.getByRole("heading", { name: "Kiểm tra đơn" })).toBeVisible();
  await page.goForward();
  await page.reload();
  await expect(page.getByRole("status")).toContainText("Bạn có đơn đang chờ thanh toán");
  await expect(pay).toHaveCount(0);
  const resume = page.getByRole("link", { name: "Mở phiên thanh toán" });
  await expect(resume).toHaveAttribute("href", `/checkout?payment=${first}`);
  expect(await savedDraft(page)).toBeNull();
  await resume.press("Enter");
  await expect(page).toHaveURL(`/checkout?payment=${first}`);
  expect(keys).toHaveLength(1);
});

for (const locale of ["vi", "en"] as const) {
  test(`marks each wrong contact and address field and goes to the first one in ${locale}`, async ({ page }, testInfo) => {
    const vi = locale === "vi";
    await addPickupItem(page);
    await page.evaluate((value) => localStorage.setItem("tori-locale", value), locale);
    await page.goto("/checkout");
    const field = (label: string) => page.getByRole("textbox", { name: label });
    const [name, email, phone] = vi ? ["Họ và tên", "Email", "Điện thoại"].map(field) : ["Full name", "Email", "Phone"].map(field);
    const next = page.getByRole("button", { name: vi ? "Tiếp tục" : "Continue", exact: true });
    await next.click();
    const summary = page.getByRole("alert");
    await expect(summary).toBeFocused();
    await expect(summary.getByRole("link")).toHaveCount(3);
    await summary.locator('a[href="#checkout-name"]').press("Enter");
    await expect(name).toBeFocused();
    await expect(name).toHaveAccessibleDescription(vi ? "Hãy nhập họ và tên." : "Enter your full name.");
    for (const input of [name, email, phone]) await expect(input).toHaveAttribute("aria-invalid", "true");
    await page.screenshot({ path: testInfo.outputPath("contact-errors.png"), fullPage: true, animations: "disabled" });
    await name.fill("Buyer");
    await expect(name).not.toHaveAttribute("aria-invalid", "true");
    await phone.fill("123");
    await email.fill("buyer@example.test");
    await next.click();
    await expect(summary).toBeFocused();
    await expect(summary.getByRole("link")).toHaveCount(1);
    await summary.locator('a[href="#checkout-phone"]').press("Enter");
    await expect(phone).toBeFocused();
    await expect(phone).toHaveAccessibleDescription(vi ? "Hãy nhập đúng một số điện thoại, ví dụ 0901234567. Số nước ngoài bắt đầu bằng dấu +." : "Enter exactly one phone number, for example 0901234567. Start a number from abroad with +.");
    await phone.fill("0900000000");
    await email.fill("buyer@example");
    await next.click();
    await expect(summary).toBeFocused();
    await summary.locator('a[href="#checkout-email"]').press("Enter");
    await expect(email).toBeFocused();
    await expect(email).toHaveAccessibleDescription(vi ? "Hãy nhập đúng email, ví dụ ten@example.com." : "Enter a valid email, for example name@example.com.");
    await expect(phone).not.toHaveAttribute("aria-invalid", "true");
    await email.fill("buyer@example.test");
    await next.click();

    const review = page.getByRole("button", { name: vi ? "Kiểm tra đơn" : "Review order", exact: true });
    await review.click();
    const store = page.getByRole("combobox", { name: vi ? "Cửa hàng" : "Store", exact: true });
    await expect(store).toBeFocused();
    await expect(store).toHaveAccessibleDescription(vi ? "Hãy chọn cửa hàng." : "Choose a store.");
    await page.getByRole("combobox", { name: vi ? "Cách nhận hàng" : "Fulfilment method" }).selectOption("delivery");
    await expect(page.getByRole("alert")).toHaveCount(0);
    await review.click();
    const province = page.getByRole("combobox", { name: vi ? "Tỉnh hoặc thành phố" : "Province or city" });
    await expect(province).toBeFocused();
    await expect(province).toHaveAttribute("aria-invalid", "true");
    await expect(province).toHaveAccessibleDescription(vi ? "Hãy chọn tỉnh hoặc thành phố trong danh sách." : "Choose a province or city from the list.");
    await expect(field(vi ? "Số nhà, tên đường" : "House number and street")).toHaveAttribute("aria-invalid", "true");
    await page.keyboard.press("Escape");
    await page.screenshot({ path: testInfo.outputPath("address-errors.png"), fullPage: true, animations: "disabled" });
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
  });
}

test("names a sold-out item in the cart and in checkout, and does not offer checkout with it", async ({ page }, testInfo) => {
  await addPickupItem(page);
  let soldOut = true;
  await page.route("**/api/cart", async (route) => {
    if (!soldOut) return route.continue();
    // A page change drops a read that is still under way.
    const cart = await route.fetch().then((response) => response.json()).catch(() => undefined);
    if (!cart) return;
    cart.lines[0].stock = [];
    await route.fulfill({ json: cart });
  });
  await page.goto("/cart");
  await expect(page.getByText(/Wahoo RPM.* đã hết hàng\./)).toBeVisible();
  await expect(page.getByRole("link", { name: "Tiếp tục thanh toán" })).toHaveCount(0);
  await painted(page);
  await page.screenshot({ path: testInfo.outputPath("cart-sold-out.png"), fullPage: true, animations: "disabled" });
  await page.goto("/checkout");
  await expect(page.getByRole("alert")).toHaveText(/Wahoo RPM.* đã hết hàng\. Hãy sửa giỏ hàng rồi tiếp tục\./);
  await expect(page.getByRole("button", { name: "Tiếp tục", exact: true })).toBeDisabled();

  soldOut = false;
  await enterContact(page);
  await page.getByRole("combobox", { name: "Cửa hàng", exact: true }).selectOption({ label: "Thành phố Hồ Chí Minh" });
  await page.route("**/api/quotes/preview", (route) => route.fulfill({
    status: 409, json: { detail: { code: "stock_unavailable", sku: "TORI-WAHOO-RPM-CADENCE-SENSOR-1", revision: 1 } },
  }));
  await page.getByRole("button", { name: "Kiểm tra đơn", exact: true }).click();
  await expect(page.getByRole("alert")).toHaveText(/Wahoo RPM.*: Lựa chọn này không còn hàng/);
});

test("says that a bike without an official weight is pickup only before the delivery step", async ({ page }, testInfo) => {
  // The bike stays a photo: drawing its 3D model in software blocks the page past the wait for the cart.
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/bikes/giant-escape-disc-2");
  const note = page.getByText("Chưa có cân nặng chính thức để tính phí giao hàng.");
  await expect(note).toBeVisible();
  await painted(page);
  await page.screenshot({ path: testInfo.outputPath("pickup-only-product.png"), animations: "disabled" });
  await page.getByRole("button", { name: "Thêm vào giỏ", exact: true }).click();
  await expect(page.getByText("Đã thêm vào giỏ hàng.")).toBeVisible();
  await page.goto("/cart");
  await expect(note).toBeVisible();
  await page.goto("/checkout");
  await expect(page.getByText("Chỉ nhận tại cửa hàng: Giant Escape Disc 2.")).toBeVisible();
  await enterContact(page);
  await expect(page.getByText("Chỉ nhận tại cửa hàng: Giant Escape Disc 2.")).toBeVisible();
  await expect(page.getByRole("option", { name: "Giao hàng", exact: true })).toBeDisabled();
});

test("a province typed before the delivery areas have loaded is chosen when they arrive", async ({ page }) => {
  let answer = () => {};
  const held = new Promise<void>((resolve) => { answer = resolve; });
  await page.route("**/api/zones", async (route) => { await held; await route.continue(); });
  await addPickupItem(page);
  await enterContact(page);
  await page.getByRole("combobox", { name: "Cách nhận hàng" }).selectOption("delivery");
  const province = page.getByRole("combobox", { name: "Tỉnh hoặc thành phố" });
  await province.fill("da nang");
  await expect(page.getByText("Đang tải…", { exact: true })).toBeVisible();
  await expect(page.getByText("Không tìm thấy", { exact: true })).toHaveCount(0);
  await province.press("Enter");
  await expect(page.getByRole("alert")).toHaveCount(0);
  await expect(province).toHaveValue("da nang");
  answer();
  await expect(province).toHaveValue("Thành phố Đà Nẵng");
  await expect(page.getByRole("combobox", { name: "Phường, xã hoặc đặc khu" })).toBeVisible();
  await expect(page.getByRole("listbox")).toHaveCount(0);
  await expect(province).toBeFocused();
});

test("text changed after Enter is not chosen when the delivery areas arrive", async ({ page }) => {
  let answer = () => {};
  const held = new Promise<void>((resolve) => { answer = resolve; });
  await page.route("**/api/zones", async (route) => { await held; await route.continue(); });
  await addPickupItem(page);
  await enterContact(page);
  await page.getByRole("combobox", { name: "Cách nhận hàng" }).selectOption("delivery");
  const province = page.getByRole("combobox", { name: "Tỉnh hoặc thành phố" });
  await province.fill("da nang");
  await province.press("Enter");
  await province.fill("ho chi minh");
  answer();
  await expect(page.getByRole("option", { name: "Thành phố Hồ Chí Minh", exact: true })).toBeVisible();
  await expect(province).toHaveValue("ho chi minh");
});

test("delivers a bike on the maker's weight for the model", async ({ page }) => {
  // The bike stays a photo: drawing its 3D model in software blocks the page past the wait for the cart.
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/bikes/giant-talon-1");
  await page.getByRole("button", { name: "Thêm vào giỏ", exact: true }).click();
  await expect(page.getByText("Đã thêm vào giỏ hàng.")).toBeVisible();
  await expect(page.getByText("Chỉ nhận tại cửa hàng", { exact: false })).toHaveCount(0);
  await enterContact(page);
  await page.getByRole("combobox", { name: "Cách nhận hàng" }).selectOption("delivery");
  await page.getByRole("combobox", { name: "Tỉnh hoặc thành phố" }).fill("da nang");
  await page.getByRole("combobox", { name: "Tỉnh hoặc thành phố" }).press("Enter");
  await page.getByRole("combobox", { name: "Phường, xã hoặc đặc khu" }).fill("hai chau");
  await page.getByRole("option", { name: "Phường Hải Châu", exact: true }).click();
  await page.getByRole("textbox", { name: "Số nhà, tên đường" }).fill("12 Lê Lợi");
  await page.getByRole("button", { name: "Kiểm tra đơn", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Kiểm tra đơn" })).toBeFocused();
  await expect(page.getByText(/350\.000/)).toBeVisible();
  await expect(page.getByText(/^Dự kiến nhận: \d{1,2}\/\d{1,2}[^:]* – \d{1,2}\/\d{1,2}[^:]*$/)).toBeVisible();
  await page.goBack();
  await page.reload();
  await expect(page.getByRole("combobox", { name: "Tỉnh hoặc thành phố" })).toHaveValue("Thành phố Đà Nẵng");
  await expect(page.getByRole("combobox", { name: "Phường, xã hoặc đặc khu" })).toHaveValue("Phường Hải Châu");
  await expect(page.getByRole("textbox", { name: "Số nhà, tên đường" })).toHaveValue("12 Lê Lợi");
});

test("adds up to three discount codes from one field", async ({ page }, testInfo) => {
  await addPickupItem(page);
  await enterContact(page);
  await page.getByRole("combobox", { name: "Cửa hàng", exact: true }).selectOption({ label: "Thành phố Hồ Chí Minh" });
  const code = page.getByRole("textbox", { name: "Mã giảm giá" });
  await expect(code).toHaveCount(0);
  await page.getByRole("button", { name: "Có mã giảm giá?" }).click();
  await expect(code).toBeFocused();
  await code.fill("one");
  await code.press("Enter");
  await expect(page.getByText("one", { exact: true })).toBeVisible();
  await code.fill("ONE");
  await page.getByRole("button", { name: "Thêm mã" }).click();
  await expect(code).toBeFocused();
  await expect(code).toHaveAccessibleDescription("Mã này không dùng được hoặc đã có trong danh sách.");
  await code.fill("two");
  await code.press("Enter");
  await page.screenshot({ path: testInfo.outputPath("discount-codes.png"), fullPage: true, animations: "disabled" });
  await code.fill("three");
  await code.press("Enter");
  await expect(code).toHaveCount(0);
  await page.getByRole("button", { name: "Xóa mã two" }).click();
  // A code still in the field counts when the order is reviewed.
  await code.fill("four");
  await page.route("**/api/quotes/preview", (route) => route.fulfill({ status: 409, json: {
    detail: { code: "discount_unavailable", discount_codes: ["ONE"] },
  } }));
  const quoted = page.waitForRequest("**/api/quotes/preview");
  await page.getByRole("button", { name: "Kiểm tra đơn", exact: true }).click();
  expect((await quoted).postDataJSON().discount_codes).toEqual(["one", "three", "four"]);
  await expect(page.getByRole("alert")).toHaveText("Mã sau không dùng được: ONE. Hãy xóa mã để tiếp tục.");
  await page.getByRole("button", { name: "Xóa mã one" }).click();
  await expect(page.getByRole("button", { name: "Xóa mã three" })).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("a wrong field that is not on the page does not take the focus when it shows up later", async ({ page }) => {
  let release = () => {};
  const arrived = new Promise<void>((resolve) => { release = resolve; });
  const wallet = { balance: 100, waiting: [], next_expiry: null, entries: [],
    terms: { earn_vnd: 10000, redeem_vnd: 1000, min_points: 1, max_percent: 50, max_vnd: 1000000, expires_days: 365 } };
  await page.route("**/api/checkout/payment-methods", (route) => route.fulfill({ json: { cash_methods: [], cash_sign_in_required: false } }));
  await page.route("**/api/me/rewards", async (route) => { await arrived; await route.fulfill({ json: wallet }); });
  await page.route("**/api/quotes/preview", (route) => route.fulfill({ status: 422, json: { detail: [{ loc: ["body", "reward_points"] }] } }));
  await addPickupItem(page);
  await enterContact(page);
  const store = page.getByRole("combobox", { name: "Cửa hàng", exact: true });
  await store.selectOption({ label: "Thành phố Hồ Chí Minh" });
  await page.getByRole("button", { name: "Kiểm tra đơn", exact: true }).click();
  await expect(page.getByRole("alert")).toHaveText("Hãy kiểm tra lại các thông tin đã nhập.");
  await store.focus();
  release();
  await expect(page.locator('input[aria-invalid="true"]')).toBeVisible();
  await expect(store).toBeFocused();
});

for (const locale of ["vi", "en"] as const) {
  test(`says that the total is above one card payment, not that the item is sold out, in ${locale}`, async ({ page }, testInfo) => {
    const vi = locale === "vi";
    await addPickupItem(page);
    await enterContact(page);
    if (!vi) {
      await page.evaluate(() => localStorage.setItem("tori-locale", "en"));
      await page.reload();
    }
    await page.getByRole("combobox", { name: vi ? "Cửa hàng" : "Store", exact: true }).selectOption({ index: 1 });
    const review = page.getByRole("button", { name: vi ? "Kiểm tra đơn" : "Review order", exact: true });
    const alert = page.getByRole("alert");
    let detail: object = {};
    await page.route("**/api/quotes/preview", (route) => route.fulfill({ status: 409, json: { detail } }));
    for (const [answer, message] of [
      [{ code: "charge_above_maximum", limit: 99_999_999, currency: vi ? "VND" : "USD" }, vi ? /^Tổng thanh toán vượt quá mức tối đa của một lần thanh toán bằng thẻ: 99\.999\.999\s₫\. Để đặt cọc 10% và trả phần còn lại tại cửa hàng, hãy chọn nhận tại cửa hàng đang có đủ hàng và bỏ dịch vụ sửa xe khỏi giỏ\.$/ : /^The total is above the most that one card payment allows: \$999,999\.99\.$/],
      [{ code: "charge_below_minimum", limit: vi ? 10_000 : 50, currency: vi ? "VND" : "USD" }, vi ? /^Tổng thanh toán thấp hơn mức tối thiểu của một lần thanh toán bằng thẻ: 10\.000\s₫\.$/ : /^The total is below the least that one card payment allows: \$0\.50\.$/],
      [{ code: "charge_too_many_lines", limit: 100 }, vi ? /vượt quá mức tối đa của một lần thanh toán bằng thẻ: 100\.$/ : /than one card payment allows: 100\.$/],
      [{ code: "workshop_goods_unavailable" }, vi ? /và được nhận tại đó hoặc giao từ đó\./ : /and collected there or delivered from it\./],
      [{ code: "workshop_fit_unavailable" }, vi ? /^Lịch xưởng trong giỏ hàng không còn hiệu lực\./ : /^The workshop booking in your cart is no longer valid\./],
      [{ code: "service_unavailable" }, vi ? /^Lịch xưởng trong giỏ hàng không còn hiệu lực\./ : /^The workshop booking in your cart is no longer valid\./],
      [{ code: "cart_empty" }, vi ? /^Giỏ hàng hoặc báo giá đã thay đổi\./ : /^Your cart or quote changed\./],
      [{ code: "idempotency_conflict" }, vi ? /^Không thể hoàn tất yêu cầu\./ : /^Could not complete your request\./],
    ] as const) {
      detail = answer;
      await review.click();
      await expect(alert).toHaveText(message);
      if (answer.code === "charge_above_maximum") await page.screenshot({ path: testInfo.outputPath(`above-card-limit-${locale}.png`), fullPage: true, animations: "disabled" });
    }
  });
}

test("a price that changed during the review is named with the old and the new one", async ({ page }) => {
  await reviewPickup(page, true);
  let raised = false;
  await page.route("**/api/cart", async (route) => {
    const answer = await route.fetch();
    const cart = await answer.json();
    if (raised) cart.lines[0].unit_vnd = 700_000;
    await route.fulfill({ response: answer, json: cart });
  });
  await page.route("**/api/orders", (route) => {
    raised = true;
    return route.fulfill({ status: 409, json: { detail: { code: "quote_changed" } } });
  });
  const { lines: [{ name_vi, unit_vnd }] } = await (await page.request.get("/api/cart")).json();
  await page.getByRole("button", { name: "Đặt đơn không cần thanh toán" }).click();
  const old = new Intl.NumberFormat("vi-VN").format(unit_vnd);
  await expect(page.getByRole("alert")).toHaveText(new RegExp(`^Giá đã thay đổi\\. ${name_vi}: giá cũ ${old}\\s₫, giá mới 700\\.000\\s₫\\. Đơn chưa được đặt\\. Hãy kiểm tra lại đơn trước khi đặt\\.$`));
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);
});

test("a pickup time that the stock no longer allows is not sent again", async ({ page }) => {
  await addPickupItem(page);
  await enterContact(page);
  await page.getByRole("combobox", { name: "Cửa hàng", exact: true }).selectOption({ label: "Thành phố Hồ Chí Minh" });
  const review = page.getByRole("button", { name: "Kiểm tra đơn", exact: true });
  await review.click();
  const slot = page.getByRole("combobox", { name: "Giờ nhận hàng" });
  await slot.selectOption({ index: 1 });
  await page.route("**/api/quotes", (route) => route.fulfill({ status: 409, json: { detail: { code: "transfer_slot_unavailable" } } }));
  await review.click();
  await expect(page.getByRole("alert")).toBeVisible();
  await expect(slot).toHaveCount(0);
  await expect(page.getByRole("alert")).toHaveText("Giỏ hàng hoặc báo giá đã thay đổi. Hãy kiểm tra lại cách nhận hàng.");
});

test("the server names the card limit for a bike above it", async ({ page }, testInfo) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/bikes/brompton-t-line-explore-12-speed");
  await page.getByRole("button", { name: "Thêm vào giỏ", exact: true }).click();
  await expect(page.getByText("Đã thêm vào giỏ hàng.")).toBeVisible();
  // A store takes a deposit for what it has. Each one has two of this bike, so the third has to come from the other.
  const cart = await (await page.request.get("/api/cart")).json();
  const more = await page.request.put(`/api/cart/lines/${cart.lines[0].sku}`, { headers: { Origin: new URL(page.url()).origin }, data: { checkout_id: cart.checkout_id, revision: cart.revision, quantity: 3 } });
  expect(more.ok(), await more.text()).toBe(true);
  await enterContact(page);
  await page.getByRole("combobox", { name: "Cửa hàng", exact: true }).selectOption({ label: "Thành phố Hồ Chí Minh" });
  await page.getByRole("button", { name: "Kiểm tra đơn", exact: true }).click();
  await expect(page.getByRole("alert")).toHaveText(/một lần thanh toán bằng thẻ: 99\.999\.999\s₫\. Để đặt cọc 10% và trả phần còn lại tại cửa hàng, hãy chọn nhận tại cửa hàng đang có đủ hàng và bỏ dịch vụ sửa xe khỏi giỏ\.$/);
  await page.screenshot({ path: testInfo.outputPath("above-card-limit-real.png"), fullPage: true, animations: "disabled" });
});

test("a quoted trade-in credit goes with the quote and shows on the review", async ({ page }, testInfo) => {
  const credit = { id: "00000000-0000-4000-8000-000000000001", store_id: 1, bike: "Trek cũ", condition: "Trầy", status: "quoted", credit_vnd: 50000, note: null, order_id: null, requested_at: "2099-01-01T00:00:00Z", updated_at: "2099-01-01T00:00:00Z", revision: 2, photo_ids: [], usable: true };
  // Trade-in credit is for members: the checkout asks for it once the points wallet answers.
  await page.route("**/api/checkout/payment-methods", (route) => route.fulfill({ json: { cash_methods: [], cash_sign_in_required: false } }));
  await page.route("**/api/me/rewards", (route) => route.fulfill({ json: { balance: 0, terms: null, waiting: [], next_expiry: null, entries: [] } }));
  await page.route("**/api/me/trade-ins", (route) => route.fulfill({ json: [credit] }));
  const sent: unknown[] = [];
  // The fixture cart holds no bike, so the real API would refuse the credit: it answers without it and the credit is added back.
  for (const path of ["**/api/quotes/preview", "**/api/quotes"]) await page.route(path, async (route) => {
    const { trade_in_id, ...body } = route.request().postDataJSON();
    sent.push(trade_in_id);
    const response = await route.fetch({ postData: JSON.stringify(body) });
    const offer = await response.json();
    await route.fulfill({ response, json: response.ok() ? { ...offer, trade_in_minor: 50000, total_minor: offer.total_minor - 50000 } : offer });
  });
  // Two bikes on the page: the customer reads what a return of one of them gives back.
  await page.route("**/api/cart", async (route) => {
    const response = await route.fetch();
    const cart = await response.json();
    await route.fulfill({ response, json: { ...cart, lines: cart.lines?.map((line: object) => ({ ...line, includes_bike: true, quantity: 2 })) } });
  });
  await addPickupItem(page);
  await enterContact(page);
  await page.getByRole("combobox", { name: "Cửa hàng", exact: true }).selectOption({ label: "Thành phố Hồ Chí Minh" });
  await page.getByRole("combobox", { name: "Khoản thu cũ" }).selectOption(credit.id);
  await expect(page.getByText(/Nếu bạn trả lại một xe, bạn được hoàn số tiền đã trả cho xe đó, không gồm phần thu cũ, và khoản thu cũ vẫn tính là đã dùng/)).toBeVisible();
  await expect(page.getByText(/^Mang xe cũ khi đến nhận xe mới\. /)).toBeVisible();
  // Nobody checks the old bike at the customer's door: no credit there, and the page says why.
  const method = page.getByRole("combobox", { name: "Cách nhận hàng" });
  await method.selectOption("delivery");
  await expect(page.getByText(/^Khoản thu cũ chỉ dùng cho đơn nhận tại cửa hàng, vì nhân viên phải kiểm tra xe cũ/)).toBeVisible();
  await expect(page.getByRole("combobox", { name: "Khoản thu cũ" })).toHaveCount(0);
  await method.selectOption("pickup");
  await expect(page.getByText(/^Mang xe cũ khi đến nhận xe mới\. /)).toBeVisible();
  await expect(page.getByRole("button", { name: "Có mã giảm giá?" })).toBeDisabled();
  const review = page.getByRole("button", { name: "Kiểm tra đơn", exact: true });
  await review.click();
  await page.getByRole("combobox", { name: "Giờ nhận hàng" }).selectOption({ index: 1 });
  await review.click();
  await expect(page.getByRole("heading", { name: "Kiểm tra đơn" })).toBeFocused();
  await expect(page.getByText("Trừ khoản thu cũ")).toBeVisible();
  expect(sent).toEqual([credit.id, credit.id]);
  await page.screenshot({ path: testInfo.outputPath("trade-in-checkout.png"), fullPage: true });
});


test("a refused cash quote clears the old total and code removal keeps an eligible slot", async ({ page }) => {
  await page.route("**/api/checkout/payment-methods", (route) => route.fulfill({ json: {
    card: false, bank_transfer: false, cash_sign_in_required: false, cash_methods: ["cash_pickup"],
  } }));
  await page.route("**/api/quotes/preview", (route) => route.request().postDataJSON().payment_method
    ? route.fulfill({ json: { total_minor: 125000 } }) : route.fallback());
  await page.route("**/api/quotes", async (route) => {
    const body = route.request().postDataJSON();
    if (body.payment_method && body.discount_codes.length) return route.fulfill({ status: 409, json: {
      detail: { code: "discount_unavailable", discount_codes: ["E2E-FREE"] },
    } });
    if (!body.discount_codes.length) return route.fallback();
    const response = await route.fetch({ postData: { ...body, discount_codes: [] } });
    const offer = await response.json();
    await route.fulfill({ response, json: { ...offer, discount_minor: 12500, total_minor: offer.total_minor - 12500 } });
  });
  await addPickupItem(page);
  await enterContact(page);
  await page.getByRole("combobox", { name: "Cửa hàng", exact: true }).selectOption({ label: "Thành phố Hồ Chí Minh" });
  await page.getByRole("button", { name: "Có mã giảm giá?" }).click();
  await page.getByRole("textbox", { name: "Mã giảm giá" }).fill("E2E-FREE");
  const review = page.getByRole("button", { name: "Kiểm tra đơn", exact: true });
  await review.click();
  const slot = page.getByRole("combobox", { name: "Giờ nhận hàng" });
  await slot.selectOption({ index: 1 });
  const selection = await slot.inputValue();
  await review.click();
  await expect(page.getByText("Tổng thanh toán", { exact: true })).toBeVisible();
  await page.getByRole("radio", { name: /Trả tiền mặt tại quầy/ }).press("Space");
  await expect(page.getByText("Mã sau không dùng được: E2E-FREE. Hãy xóa mã để tiếp tục.")).toBeVisible();
  await expect(page.getByText("Tổng thanh toán", { exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Xóa mã E2E-FREE" }).press("Enter");
  const frozen = page.waitForRequest("**/api/quotes");
  await review.click();
  expect((await frozen).postDataJSON()).toMatchObject({ discount_codes: [], pickup_slot_id: Number(selection) });
  await expect(page.getByText("Tổng thanh toán", { exact: true })).toBeVisible();
});

test("checkout withholds contact while checking or after a failed eligibility check", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("tori-locale", "vi"));
  const cart = { checkout_id: "checkout-layout-fixture", revision: 1, card_limit_vnd: 100_000_000, usd_rate: null, services: [],
    lines: [{ sku: "TEST-SENSOR", name_vi: "Cảm biến thử", name_en: "Test sensor", options: {}, quantity: 1,
      unit_vnd: 999000, unit_usd_minor: null, includes_bike: false, weight_grams: 15, stock: [{ store_id: 1, available: 3 }] }] };
  await page.route("**/api/cart", (route) => route.fulfill({ json: cart }));
  let answer = () => {};
  const wait = new Promise<void>((resolve) => { answer = resolve; });
  let failed = true;
  await page.route("**/api/checkout/payment-methods", async (route) => {
    await wait;
    if (failed) return route.fulfill({ status: 503, json: {} });
    return route.fulfill({ json: { card: false, bank_transfer: true, cash_methods: ["cash_pickup"], cash_sign_in_required: true } });
  });
  await page.goto("/checkout");
  await expect(page.getByText("Đang kiểm tra cách thanh toán…")).toBeVisible();
  await expect(page.getByRole("textbox", { name: "Họ và tên" })).toHaveCount(0);
  answer();
  await expect(page.getByRole("alert")).toContainText("Chưa kiểm tra được cách thanh toán.");
  await expect(page.getByRole("textbox", { name: "Họ và tên" })).toHaveCount(0);
  failed = false;
  await page.getByRole("button", { name: "Thử lại" }).click();
  await expect(page.getByRole("form", { name: "Mua không cần tài khoản" })).toBeVisible();
  await page.getByRole("button", { name: "Tiếp tục", exact: true }).click();
  const summary = page.getByRole("alert");
  await expect(summary).toBeFocused();
  await expect(summary.getByRole("link")).toHaveCount(3);
  await summary.locator('a[href="#checkout-name"]').press("Enter");
  await expect(page.getByRole("textbox", { name: "Họ và tên" })).toBeFocused();
});

test("settled checkout without goods or services links directly to shopping", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("tori-locale", "vi"));
  await page.route("**/api/cart", (route) => route.fulfill({ json: { checkout_id: "empty-layout", revision: 1, lines: [], services: [] } }));
  await page.goto("/checkout");
  await expect(page.getByRole("heading", { name: "Chưa có gì để thanh toán" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Xem xe đạp", exact: true })).toHaveAttribute("href", "/bikes");
  await expect(page.getByRole("link", { name: "Xem đồ đi xe", exact: true })).toHaveAttribute("href", "/riding-gear");
  await expect(page.getByRole("link", { name: "Quay lại giỏ hàng" })).toHaveCount(0);
});

test("cash-only guests must sign in while service carts keep contact available", async ({ page }) => {
  test.setTimeout(60_000);
  await page.addInitScript(() => localStorage.setItem("tori-locale", "vi"));
  const cart = { checkout_id: "cash-gate-fixture", revision: 1, card_limit_vnd: 100_000_000, usd_rate: null,
    lines: [{ sku: "TEST-SENSOR", name_vi: "Cảm biến thử", name_en: "Test sensor", options: {}, quantity: 1, unit_vnd: 999000,
      unit_usd_minor: null, includes_bike: false, weight_grams: 15, stock: [{ store_id: 1, available: 3 }] }] };
  let services: object[] = [];
  await page.route("**/api/cart", (route) => route.fulfill({ json: { ...cart, services } }));
  await page.route("**/api/checkout/payment-methods", (route) => route.fulfill({
    json: { card: false, bank_transfer: false, cash_methods: ["cash_pickup"], cash_sign_in_required: true },
  }));
  await page.goto("/checkout");
  await expect(page.getByRole("link", { name: "Đăng nhập để tiếp tục" })).toHaveAttribute("href", "/account/login", { timeout: 15_000 });
  await expect(page.locator(".checkout-sign-in p")).toHaveText("Thanh toán tiền mặt cần tài khoản.");
  await expect(page.getByText("Trong giỏ (1)", { exact: true }).filter({ visible: true })).toBeVisible();
  const gap = await page.locator(".checkout-flow").evaluate((flow) => {
    const back = flow.querySelector("a[href='/cart']")!.getBoundingClientRect();
    return flow.querySelector("h1")!.getBoundingClientRect().top - back.bottom;
  });
  expect(gap).toBeGreaterThanOrEqual(12);
  await expect(page.getByRole("textbox", { name: "Họ và tên" })).toHaveCount(0);
  const viewport = page.viewportSize()!;
  await page.setViewportSize({ ...viewport, width: 390 });
  const zoom = await page.addStyleTag({ content: ":root { font-size: 200% !important; }" });
  expect(await page.locator(".checkout-basket summary").evaluate((summary) =>
    summary.scrollWidth <= summary.clientWidth)).toBe(true);
  await zoom.evaluate((style) => style.remove());
  await page.setViewportSize(viewport);
  services = [{ id: "service", service: "tune-up", store_id: 1, starts_at: "2099-01-01T02:00:00Z" }];
  await page.reload();
  await expect(page.getByRole("textbox", { name: "Họ và tên" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Đăng nhập để tiếp tục" })).toHaveCount(0);
});
