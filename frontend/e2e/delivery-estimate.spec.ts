import { expect, test, type Page } from "@playwright/test";
import { painted } from "./painted";

const sku = "TORI-WAHOO-RPM-CADENCE-SENSOR-1";

test("shows a receipt estimate before adding an item stocked by only one store", async ({ page }) => {
  await page.clock.setFixedTime(new Date("2027-01-02T20:00:00+07:00"));
  await page.addInitScript(() => localStorage.setItem("tori-locale", "vi"));
  await page.goto("/gear/sahoo-12-in-1-multi-tool");

  const area = page.getByLabel("Khu vực giao");
  await expect(page.getByRole("button", { name: /^Thêm vào giỏ/ })).toBeEnabled();
  await expect(area).toHaveValue("ho-chi-minh");
  const estimate = page.getByText(/^Dự kiến nhận: \d/);
  await expect(estimate).toBeVisible();
  const defaultEstimate = await estimate.innerText();
  await expect(page.getByText("Đây là ước tính, không phải cam kết.")).toBeVisible();
  expect((await (await page.request.get("/api/cart")).json()).lines).toEqual([]);

  await area.selectOption("ha-noi");
  await expect(estimate).toBeVisible();
  await expect(estimate).not.toHaveText(defaultEstimate);
  await page.reload();
  await expect(area).toHaveValue("ha-noi");
  await expect(estimate).toBeVisible();
  await expect(estimate).not.toHaveText(defaultEstimate);
});

async function check(page: Page, name: string, size: string) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  if (process.env.TORI_SCREEN_DIR) {
    for (const colorScheme of ["light", "dark"] as const) {
      await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
      await painted(page);
      await page.screenshot({ path: `${process.env.TORI_SCREEN_DIR}/${name}-${size}-${colorScheme}.png`, fullPage: true });
    }
  }
}

test("the delivery range is on the product, at checkout and on the order, as an estimate", async ({ page, baseURL }, info) => {
  const origin = { origin: baseURL! };
  const size = info.project.name;
  await page.addInitScript(() => { if (!localStorage.getItem("tori-locale")) localStorage.setItem("tori-locale", "vi"); });
  await page.emulateMedia({ reducedMotion: "reduce" });
  const open = (locale: string, path: string) => page.evaluate((value) => localStorage.setItem("tori-locale", value), locale).then(() => page.goto(path));
  const range = (locale: string) => page.evaluate(async ([language, item, area]) => {
    const { estimate: { earliest, latest } } = await (await fetch(`/api/delivery-estimate?${new URLSearchParams({ sku: item, locality: area })}`)).json();
    return new Intl.DateTimeFormat(language === "vi" ? "vi-VN" : "en-US", { day: "numeric", month: language === "vi" ? "numeric" : "short", timeZone: "UTC" }).formatRange(new Date(earliest), new Date(latest));
  }, [locale, sku, "da-nang"]);

  await page.goto("/gear");
  const cart = await (await page.request.get("/api/cart")).json();
  const line = await page.request.put(`/api/cart/lines/${sku}`, { headers: origin, data: { checkout_id: cart.checkout_id, revision: cart.revision, quantity: 1 } });
  expect(line.ok(), await line.text()).toBe(true);
  const slug = (await line.json()).lines[0].product_slug;
  await page.goto(`/gear/${slug}`);
  const area = page.getByLabel("Khu vực giao");
  // A range is there at once, for the area that the list names.
  await expect(page.getByText(/^Dự kiến nhận: \d/)).toBeVisible();
  await area.focus();
  await expect(area).toBeFocused();
  await area.selectOption("da-nang");
  await expect(page.getByText(`Dự kiến nhận: ${await range("vi")}`)).toBeVisible();
  const fee = (await page.getByText(/^Phí giao 1 sản phẩm: /).innerText()).replace(/^.*: /, "");
  expect(fee).toMatch(/^\d+\.000\s₫$/);
  await expect(page.getByText("Đây là ước tính, không phải cam kết.")).toBeVisible();
  await expect(page.getByText("Cửa hàng còn ít lần giao đến khu vực này nên khoảng ngày rộng.")).toBeVisible();
  await area.scrollIntoViewIfNeeded();
  await check(page, "estimate-product-vi", size);
  // The area stays for the next product.
  await open("en", `/gear/${slug}`);
  await expect(page.getByLabel("Delivery area")).toHaveValue("da-nang");
  await expect(page.getByText(`Expected: ${await range("en")}`)).toBeVisible();
  await expect(page.getByText("This is an estimate, not a promise.")).toBeVisible();
  await expect(page.getByText(/^Delivery fee for 1 item: (\$\d+\.\d\d|USD pricing is unavailable\.)$/)).toBeVisible();
  await check(page, "estimate-product-en", size);

  await open("vi", "/checkout");
  await page.getByRole("textbox", { name: "Họ và tên" }).fill("Estimate Buyer");
  await page.getByRole("textbox", { name: "Email" }).fill("buyer@example.test");
  await page.getByRole("textbox", { name: "Điện thoại" }).fill("0900000000");
  await page.getByRole("button", { name: "Tiếp tục", exact: true }).click();
  await page.getByRole("combobox", { name: "Cách nhận hàng" }).selectOption("delivery");
  await page.getByRole("combobox", { name: "Tỉnh hoặc thành phố" }).fill("Đà Nẵng");
  await page.getByRole("option", { name: /Đà Nẵng/ }).click();
  const ward = page.getByRole("combobox", { name: "Phường, xã hoặc đặc khu" });
  await ward.click();
  await page.getByRole("option").first().click();
  await page.getByRole("textbox", { name: "Số nhà, tên đường" }).fill("1 Test");
  const quoted = page.waitForResponse((response) => response.url().endsWith("/api/quotes"));
  await page.getByRole("button", { name: "Kiểm tra đơn", exact: true }).click();
  const quote = await (await quoted).json();
  await expect(page.getByText(`Dự kiến nhận: ${await range("vi")}`)).toBeVisible();
  await expect(page.getByText("Đây là ước tính, không phải cam kết.")).toBeVisible();
  // The product page named the fee that checkout takes.
  expect(new Intl.NumberFormat("vi-VN", { style: "currency", currency: "VND" }).format(quote.fee_minor)).toBe(fee);
  await expect(page.locator("main").getByText(fee, { exact: true }).first()).toBeVisible();
  await check(page, "estimate-checkout-vi", size);

  const placed = await page.request.post("/api/orders", {
    headers: { ...origin, "Idempotency-Key": `estimate-${size}` },
    data: { checkout_id: quote.checkout_id, revision: quote.cart_revision, quote_id: quote.quote_id, name: "Estimate Buyer", email: "buyer@example.test", phone: "0900000000" },
  });
  expect(placed.status(), await placed.text()).toBe(201);
  const order = (await placed.json()).order_id;
  expect((await page.request.post(`/api/e2e/orders/${order}/capture`, { headers: origin })).ok()).toBe(true);
  await open("en", `/orders/${order}`);
  await expect(page.getByText(`Expected: ${await range("en")}`)).toBeVisible();
  await expect(page.getByText("This is an estimate, not a promise.")).toBeVisible();
  await check(page, "estimate-order-en", size);
});

for (const [refusal, vi, en] of [
  ["delivery_weight_unserved", "Món này nặng hơn mức cửa hàng giao đến khu vực này. Bạn có thể nhận tại cửa hàng.", "This item is heavier than what we deliver to this area. You can collect it at a store."],
  ["stock_unavailable", "Cửa hàng còn món này không giao đến khu vực này. Bạn có thể nhận tại cửa hàng.", "The store that has this item does not deliver to this area. You can collect it at a store."],
]) test(`an area without delivery says why and points to pickup: ${refusal}`, async ({ page }) => {
  await page.route("**/api/delivery-estimate?*", (route) => route.fulfill({ json: { estimate: null, fee_vnd: null, fee_usd_minor: null, refusal } }));
  for (const [locale, text] of [["vi", vi], ["en", en]]) {
    await page.goto("/");
    await page.evaluate((value) => localStorage.setItem("tori-locale", value), locale);
    await page.goto("/gear/wahoo-rpm-cadence-sensor");
    await expect(page.getByText(text, { exact: true })).toBeVisible();
    await expect(page.getByText(/Phí giao 1 sản phẩm|Delivery fee for 1 item/)).toHaveCount(0);
  }
});
