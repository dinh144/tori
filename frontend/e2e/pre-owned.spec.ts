import { expect, test } from "@playwright/test";

test("pages both resale queues and inspects a received trade-in without copying customer text", async ({ page }) => {
  const tradeId = "1b000000-0000-4000-8000-000000000001";
  const received = { id: tradeId, store_id: 1, received_store_id: 1, received_order_id: "order", order_id: "order", status: "quoted", revision: 1, credit_vnd: null, photo_ids: [], bike: "Private customer bike", condition: "Private customer note" };
  const checks = { frame: "good", brakes: "good", drivetrain: "good", wheels: "good", tyres: "good" };
  const stock = { id: "listing", unit_code: "USED-51", slug: "used-51", store_id: 1, name_vi: "Xe đã kiểm tra", name_en: "Inspected bike", condition_vi: "Khung tốt", condition_en: "Sound frame", size: "M", colour: "Black", condition_grade: "good", inspection_checks: checks, warranty_months: 6, lifecycle: "draft", on_hand: 1, available: 1, photo_count: 0, revision: 1, product_revision: 1, sku_revision: 1, price_vnd: null };
  let listing: typeof stock | undefined;
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "inspector@example.test", role: "staff" } }));
  await page.route("**/api/admin/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const secondPage = url.searchParams.get("offset") === "50";
    let json: unknown = [];
    if (url.pathname.endsWith("/desk-stores")) json = [{ id: 1, name_en: "Shop", name_vi: "Cửa hàng" }];
    if (url.pathname.endsWith("/categories")) json = [{ code: "city", name_en: "City", name_vi: "Thành phố" }];
    if (url.pathname.endsWith("/trade-ins") && url.searchParams.get("view") === "received") {
      json = secondPage ? [received] : Array.from({ length: 50 }, (_, index) => ({ ...received, id: `queue-${index}`, bike: `First queue bike ${index}` }));
    }
    if (url.pathname.endsWith("/pre-owned")) {
      if (request.method() === "POST") {
        const body = request.postDataJSON();
        expect(body).toMatchObject({ trade_in_id: tradeId, price_vnd: null, inspection_checks: checks });
        expect(JSON.stringify(body)).not.toContain("Private customer");
        json = listing = { ...stock, ...body, unit_code: stock.unit_code };
      } else {
        json = secondPage ? [{ ...stock, unit_code: "SOLD-51", sold: true, on_hand: 0, available: 0, lifecycle: "active" }]
          : Array.from({ length: 50 }, (_, index) => index === 0 && listing ? listing : { ...stock, id: `stock-${index}`, unit_code: `FIRST-${index}` });
      }
    }
    if (url.pathname.endsWith("/pre-owned/listing") && request.method() === "PATCH") {
      const body = request.postDataJSON();
      expect(body).toMatchObject({ condition_en: "Frame rechecked", revision: 1, product_revision: 1, sku_revision: 1 });
      json = listing = { ...listing, ...body, revision: 2 };
    }
    await route.fulfill({ json });
  });
  await page.goto("/admin/trade-ins");
  await page.getByText("Received bikes", { exact: true }).click();
  await page.getByRole("button", { name: "Next page" }).click();
  const receivedRow = page.locator("article").filter({ hasText: received.bike });
  await expect(receivedRow).toContainText(received.condition);
  await receivedRow.getByRole("button", { name: "List for resale" }).click();
  const save = page.getByRole("button", { name: "Create unique code & save" });
  const form = page.locator("form").filter({ has: save });
  for (const field of ["name_vi", "name_en", "condition_vi", "condition_en"] as const) {
    await expect(form.locator(`[name=${field}]`)).toHaveValue("");
    await form.locator(`[name=${field}]`).fill(stock[field]);
  }
  await form.locator("[name=category]").selectOption("city");
  await form.locator("[name=size]").fill(stock.size);
  await form.locator("[name=colour]").fill(stock.colour);
  for (const part of Object.keys(checks)) {
    const outcome = form.locator(`[name=check_${part}]`);
    await expect(outcome).toHaveValue("");
    await outcome.selectOption("good");
  }
  await save.click();
  const draft = page.locator("article").filter({ hasText: "USED-51" });
  await expect(draft).toContainText("Draft");
  await draft.getByText("Edit details & condition").click();
  await expect(draft.locator("[name=check_frame]")).toHaveValue("good");
  await draft.locator("[name=condition_en]").fill("Frame rechecked");
  await draft.getByRole("button", { name: "Save changes" }).click();
  await expect(draft).toContainText("Frame rechecked");
  await page.getByRole("button", { name: "Next page" }).click();
  await expect(page.locator("article").filter({ hasText: "SOLD-51" })).toContainText("Sold");
  await page.getByRole("button", { name: "Previous page" }).click();
  await expect(draft).toContainText("Draft");
});

test("a held pre-owned bike is unavailable, not sold", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  await page.route((url) => url.pathname === "/api/bikes" && url.searchParams.has("pre_owned"), (route) => route.fulfill({ json: [{
    name: "Held pre-owned bike", slug: "held-bike", available: 0, from_price_vnd: 7500000, brand: null, sizes: [],
    pre_owned: { unit_code: "HELD-1", condition_grade: "good", warranty_months: 6, store_id: 1 },
  }] }));
  await page.goto("/pre-owned");
  const card = page.getByRole("link", { name: /Held pre-owned bike/ });
  await expect(card).toContainText("Currently unavailable");
  await expect(card).not.toContainText("Sold");
});

test("standalone resale retries keep the key until creation succeeds", async ({ page }) => {
  const keys: (string | undefined)[] = [];
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
  await page.route("**/api/admin/**", (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path.endsWith("/desk-stores")) return route.fulfill({ json: [{ id: 1, name_en: "Shop", name_vi: "Cửa hàng" }] });
    if (path.endsWith("/categories")) return route.fulfill({ json: [{ code: "city", name_en: "City", name_vi: "Thành phố" }] });
    if (path.endsWith("/pre-owned") && request.method() === "POST") {
      keys.push(request.headers()["idempotency-key"]);
      expect(request.postDataJSON().unit_code).toBeNull();
      return keys.length === 1 ? route.abort() : route.fulfill({ status: 201, json: { unit_code: `USED-${keys.length}` } });
    }
    return route.fulfill({ json: [] });
  });
  await page.goto("/admin/trade-ins");
  await page.getByText("Pre-owned resale", { exact: true }).click();
  const save = page.getByRole("button", { name: "Create unique code & save" });
  const form = page.locator("form").filter({ has: save });
  const fill = async () => {
    for (const field of ["name_vi", "name_en", "condition_vi", "condition_en", "size", "colour"]) {
      await form.locator(`[name=${field}]`).fill("Test bike");
    }
    await form.locator("[name=category]").selectOption("city");
    for (const part of ["frame", "brakes", "drivetrain", "wheels", "tyres"]) {
      await form.locator(`[name=check_${part}]`).selectOption("good");
    }
  };
  await fill();
  await save.click();
  await expect(form.getByRole("alert")).toBeVisible();
  await expect(form.locator("[name=name_en]")).toHaveValue("Test bike");
  await save.click();
  await expect(page.getByText("Created pre-owned listing USED-2.").first()).toBeVisible();
  await fill();
  await save.click();
  await expect(page.getByText("Created pre-owned listing USED-3.").first()).toBeVisible();
  expect(keys[0]).toBeTruthy();
  expect(keys[1]).toBe(keys[0]);
  expect(keys[2]).toBeTruthy();
  expect(keys[2]).not.toBe(keys[0]);
});

test("no pre-owned stock hides the filters, a filter without a match keeps them", async ({ page }) => {
  let rows: unknown[] = [];
  let fail = true;
  await page.route((url) => url.pathname === "/api/bikes" && url.searchParams.has("pre_owned"), (route) => fail ? route.fulfill({ status: 503 }) : route.fulfill({ json: rows }));
  await page.goto("/pre-owned");
  const main = page.getByRole("main");
  const grade = main.getByRole("combobox", { name: "Tình trạng" });
  await expect(main.getByRole("alert")).toHaveText("Không tải được xe cũ.");
  fail = false;
  await main.getByRole("button", { name: "Thử lại" }).click();
  await expect(main.getByText("Hiện chưa có xe cũ mở bán.")).toBeVisible();
  await expect(grade).toHaveCount(0);
  await expect(main.getByRole("link", { name: "Xem xe đạp" })).toHaveAttribute("href", "/bikes");
  rows = [{ name: "Xe thử", slug: "xe-thu", available: 1, from_price_vnd: 7500000, brand: null, sizes: [],
    pre_owned: { unit_code: "USED-1", condition_grade: "good", warranty_months: 6, store_id: 1 } }];
  await page.reload();
  const bikes = main.getByRole("link", { name: "Xem xe đạp" });
  const tradeIn = main.getByRole("link", { name: "Thu cũ đổi mới" });
  await expect(main.getByRole("link", { name: /^Xem xe: Xe thử/ })).toBeVisible();
  await expect(bikes).toHaveAttribute("href", "/bikes");
  await expect(tradeIn).toHaveAttribute("href", "/account/trade-in");
  await grade.selectOption("fair");
  await expect(main.getByText("Không có xe cũ phù hợp.")).toBeVisible();
  await expect(bikes).toBeVisible();
  await expect(tradeIn).toBeVisible();
  await main.getByRole("button", { name: "Xóa bộ lọc" }).click();
  await expect(main.getByRole("link", { name: /^Xem xe: Xe thử/ })).toBeVisible();
});
