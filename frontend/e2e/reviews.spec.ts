import { AxeBuilder } from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import { painted } from "./painted";

for (const locale of ["vi", "en"]) {
  for (const colorScheme of ["light", "dark"] as const) {
    test("verified reviews " + locale + " " + colorScheme, async ({ page, baseURL }, info) => {
      const vi = locale === "vi";
      const line = "059edcfe-2220-4bec-929a-ff6dccca2ea0";
      const body = "<b>Test</b> " + "x".repeat(80);
      const review = { rating: 5, body, display_name: "Lan" };
      const shown = { ...review, id: "test", sample: false, created_at: "2026-12-20T03:00:00Z" };
      const sample = { ...shown, id: "sample", rating: 3, body: "Mẫu", display_name: "Khách mẫu 07", sample: true };
      const managed = () => [{ ...shown, hidden }, { ...sample, hidden: false }]
        .map(row => ({ ...row, slug: "giant-escape-disc-2", product: "Giant Escape Disc 2" }));
      let saved = false;
      let hidden = false;
      await page.addInitScript(lang => localStorage.setItem("tori-locale", lang), locale);
      await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
      await page.route("**/*", route => {
        const req = route.request();
        const url = new URL(req.url());
        if (url.origin !== baseURL) return route.abort();
        const path = url.pathname;
        if (path === "/api/me/products/giant-escape-disc-2/review-lines") {
          return route.fulfill({ json: saved ? [] : [{ line_id: line, sku: "TORI-GIANT-ESCAPE-DISC-2-3" }] });
        }
        if (path === "/api/me/products/giant-escape-disc-2/reviews") {
          return route.fulfill({ json: saved ? [{ ...review, id: "test", hidden }] : [] });
        }
        if (path === "/api/products/giant-escape-disc-2/reviews") {
          if (req.method() === "POST") {
            expect(req.postDataJSON()).toEqual({ line_id: line, ...review });
            saved = true;
            return route.fulfill({ status: 201, json: shown });
          }
          const real = saved && !hidden;
          return route.fulfill({ json: {
            real: { count: real ? 1 : 0, average: real ? 5 : null }, samples: saved ? 1 : 0,
            items: [...(real ? [shown] : []), ...(saved ? [sample] : [])],
          } });
        }
        if (path === "/api/me") return route.fulfill({ json: { role: "admin", email: "test@example.test" } });
        if (path === "/api/admin/products/giant-escape-disc-2") return route.fulfill({ json: {
          slug: "giant-escape-disc-2", translations: {}, lifecycle: "active", stock: [], provenance: {}, category: "city", revision: 1,
        } });
        if (path === "/api/admin/products/giant-escape-disc-2/reviews") return route.fulfill({ json: managed() });
        if (path === "/api/admin/reviews") return route.fulfill({ json: { items: managed(), more: false } });
        if (path === "/api/admin/reviews/test") {
          expect(req.method()).toBe("PATCH");
          expect(req.postDataJSON()).toEqual({ reason: "Test", hidden: !hidden });
          hidden = !hidden;
          return route.fulfill({ status: 204 });
        }
        return route.fallback();
      });
      const section = page.locator(".reviews");
      const check = async (name: string) => {
        await expect(page.locator("html")).toHaveAttribute("data-theme", colorScheme);
        await expect(section).toBeVisible();
        await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
        await painted(page);
        await section.screenshot({ path: info.outputPath(name + ".png") });
      };
      await page.goto("/bikes/giant-escape-disc-2");
      const empty = section.getByText(vi ? "Chưa có đánh giá nào cho sản phẩm này." : "No reviews for this product yet.");
      await expect(empty).toBeVisible();
      // The list can hold samples, so the heading must not say that buyers wrote it all.
      await expect(section.getByRole("heading", { level: 2, name: vi ? "Đánh giá" : "Reviews", exact: true })).toBeVisible();
      const rating = section.getByRole("combobox", { name: vi ? "Số sao" : "Rating" });
      await rating.focus();
      await page.keyboard.press("ArrowDown");
      await expect(rating).toHaveValue("5");
      await page.keyboard.press("Tab");
      const words = section.getByRole("textbox", { name: vi ? "Nhận xét của bạn" : "Your review" });
      await expect(words).toBeFocused();
      await check("write");
      await words.fill(body);
      await page.keyboard.press("Tab");
      await page.keyboard.type("Lan");
      // The photos come between the name and the button that publishes.
      await page.keyboard.press("Tab");
      await expect(section.getByRole("button", { name: vi ? "Chọn ảnh" : "Choose photos" })).toBeFocused();
      await page.keyboard.press("Tab");
      await page.keyboard.press("Enter");
      const entries = section.locator("article");
      await expect(entries.filter({ hasText: body })).toBeVisible();
      await expect(entries.filter({ hasText: "Mẫu" }).getByText(vi ? "Đánh giá mẫu" : "Sample review", { exact: true })).toBeVisible();
      await expect(entries.getByText(vi ? "Đã mua hàng" : "Verified buyer")).toHaveCount(1);
      // Search engines get no rating at all, so no sample can reach them.
      await expect(page.locator('script[type="application/ld+json"], [itemprop*="ating"], meta[content*="ating"]')).toHaveCount(0);
      await expect(section.locator("b")).toHaveCount(0);
      await expect(section.locator(".review-score")).toContainText("5 / 5");
      await expect(rating).toHaveCount(0);
      await check("read");
      // The sample label must be readable, not only there.
      expect((await new AxeBuilder({ page }).include(".reviews").analyze()).violations).toEqual([]);
      // Staff must see which reviews are samples, on the page of a product and in the list of all.
      for (const path of ["/admin/products/giant-escape-disc-2", "/admin/reviews"]) {
        await page.goto(path);
        const label = vi ? "Đánh giá mẫu" : "Sample review";
        await expect(entries.filter({ hasText: "Khách mẫu 07" }).getByText(label, { exact: true })).toBeVisible();
        await expect(entries.filter({ hasText: body })).toBeVisible();
        await expect(entries.getByText(label, { exact: true })).toHaveCount(1);
        if (path === "/admin/reviews") {
          const row = page.locator(".review-moderation-row").filter({ hasText: body });
          const reason = row.getByRole("textbox", { name: vi ? "Lý do thay đổi" : "Reason for change" });
          await expect(reason).toBeHidden();
          await row.locator("summary").press("Enter");
          await expect(reason).toBeVisible();
          await page.locator(".review-moderation-row").filter({ hasText: "Khách mẫu 07" }).locator("summary").press("Enter");
          await expect(reason).toBeHidden();
        }
      }
      for (const hide of [true, false]) {
        await page.goto("/admin/products/giant-escape-disc-2", { waitUntil: "domcontentloaded" });
        const row = section.locator(".review-moderation-row").filter({ hasText: body });
        await row.locator("summary").press("Enter");
        const form = row.locator("form");
        const reason = form.getByRole("textbox", { name: vi ? "Lý do thay đổi" : "Reason for change" });
        await reason.fill("Test");
        await check(hide ? "hide" : "restore");
        const action = form.getByRole("button", { name: hide ? (vi ? "Ẩn đánh giá" : "Hide review") : (vi ? "Hiện lại đánh giá" : "Restore review") });
        await action.press("Enter");
        await expect(action).toHaveCount(0);
        await page.goto("/bikes/giant-escape-disc-2", { waitUntil: "domcontentloaded" });
        if (hide) {
          await expect(section.getByText(vi ? "Chưa có đánh giá thật." : "No real reviews yet.")).toBeVisible();
          await expect(section.locator(".review-score")).toHaveCount(0);
          await check("samples");
        } else await expect(entries.filter({ hasText: body })).toBeVisible();
      }
    });
  }
}

// After a rollback an open page still asks the older API, which answers with a bare list.
for (const answer of [[], [{ rating: 5, body: "Cũ" }]]) {
  test(`the product page survives the older review list of ${answer.length}`, async ({ page }) => {
    await page.route("**/api/products/giant-escape-disc-2/reviews?*", route => route.fulfill({ json: answer }));
    await page.goto("/bikes/giant-escape-disc-2");
    await expect(page.locator(".reviews").getByText("Không tải được đánh giá.")).toBeVisible();
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  });
}

test("a buyer reviews a received accessory and a visitor sees it", async ({ page, browser, baseURL }, info) => {
  const headers = { Origin: baseURL! };
  const email = `reviewer-${info.project.name}@example.test`;
  const login = await page.request.post("/api/auth/login", { headers, data: { email, password: "aftercare-fixture" } });
  expect(login.status(), await login.text()).toBe(200);
  const accessory = await (await page.request.get("/api/products/camelbak-podium-620?locale=vi")).json();
  const stores = await (await page.request.get("/api/stores")).json() as { id: number; code: string }[];
  const store = stores.find((item) => item.code === "hcmc")!.id;
  const slots = await (await page.request.get(`/api/pickup-slots?store_id=${store}`)).json() as { id: number; available: number }[];
  const cart = await (await page.request.get("/api/cart")).json();
  const added = await page.request.put(`/api/cart/lines/${accessory.variants[0].sku}`, {
    headers, data: { checkout_id: cart.checkout_id, revision: cart.revision, quantity: 1 },
  });
  expect(added.status(), await added.text()).toBe(200);
  // The empty cart is not stored: its first item gives it its id.
  const { checkout_id, revision } = await added.json();
  const quote = await page.request.post("/api/quotes", {
    headers,
    data: {
      checkout_id, revision, locale: "vi", pickup_store_id: store,
      pickup_slot_id: slots.find((slot) => slot.available > 0)!.id, discount_codes: ["E2E-FREE"],
    },
  });
  expect(quote.status(), await quote.text()).toBe(201);
  const placed = await page.request.post("/api/orders", {
    headers: { ...headers, "Idempotency-Key": `review-${info.project.name}-${info.retry}` },
    data: { checkout_id, revision, quote_id: (await quote.json()).quote_id, email, name: "Buyer", phone: "000123" },
  });
  expect(placed.status(), await placed.text()).toBe(201);
  const staff = await browser.newContext({ baseURL });
  try {
    await staff.request.post("/api/auth/login", { headers, data: { email: "aftercare-staff@example.test", password: "aftercare-fixture" } });
    const collected = await staff.request.post(`/api/admin/orders/${(await placed.json()).order_id}/collect`, { headers });
    expect(collected.status(), await collected.text()).toBe(200);
  } finally {
    await staff.close();
  }

  const body = `Bình không rò (${info.project.name}, ${info.retry})`;
  await page.goto("/gear/camelbak-podium-620");
  const section = page.locator(".reviews");
  await section.getByRole("combobox", { name: "Số sao" }).selectOption("4");
  await section.getByRole("textbox", { name: "Nhận xét của bạn" }).fill(body);
  await section.getByRole("button", { name: "Đăng đánh giá" }).click();
  await expect(section.getByText("Đã đăng đánh giá.")).toBeVisible();
  await expect(section.locator("article").getByText(body)).toBeVisible();
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);

  const visitor = await browser.newContext({ baseURL });
  try {
    const other = await visitor.newPage();
    await other.goto("/gear/camelbak-podium-620");
    await expect(other.locator(".reviews").getByText(body)).toBeVisible();
    await expect(other.locator(".reviews").getByRole("link", { name: "Đăng nhập để đánh giá sau khi nhận hàng" })).toBeVisible();
    await expect(other.locator(".reviews form")).toHaveCount(0);
  } finally {
    await visitor.close();
  }

  const own = section.locator(".review-own").filter({ hasText: body });
  const edit = own.getByRole("button", { name: "Sửa đánh giá" });
  await edit.click();
  // The button that was pressed is gone, so the keyboard goes on in the form, and back when it closes.
  await expect(section.locator(".review-own").getByRole("combobox", { name: "Số sao" })).toBeFocused();
  await section.getByRole("button", { name: "Hủy" }).click();
  await expect(edit).toBeFocused();
  await edit.click();
  await section.locator(".review-own").getByRole("textbox", { name: "Nhận xét của bạn" }).fill(body + " đã sửa");
  await section.getByRole("button", { name: "Lưu đánh giá" }).click();
  await expect(section.getByText("Đã lưu đánh giá.")).toBeVisible();
  await expect(section.locator("article").getByText(body + " đã sửa")).toBeVisible();
  await own.getByRole("button", { name: "Xóa đánh giá" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Xóa đánh giá" }).click();
  await expect(section.getByText("Đã xóa đánh giá.")).toBeVisible();
  await expect(section.locator("article").getByText(body)).toHaveCount(0);
});

test("store staff cannot read or moderate the review queue", async ({ page }) => {
  await page.route("**/api/me", (route) => route.fulfill({ json: { role: "staff", email: "staff@example.test" } }));
  const requests: string[] = [];
  await page.route("**/api/admin/reviews**", (route) => {
    requests.push(route.request().method());
    return route.fulfill({ status: 403 });
  });
  await page.goto("/admin/reviews");
  await expect(page.getByRole("heading", { name: "Bạn không có quyền truy cập" })).toBeVisible();
  await expect(page.getByRole("textbox", { name: "Lý do thay đổi" })).toHaveCount(0);
  expect(requests).toEqual([]);
});
