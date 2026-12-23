import { expect, test } from "@playwright/test";

const orderId = "fc9aa5b0-6da9-4daf-8a83-56dace17bf45";

for (const colorScheme of ["light", "dark"] as const) {
  test(`staff desk navigation and restrictions in ${colorScheme}`, async ({ page, baseURL }) => {
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    await page.route("**/*", async (route) => {
      const url = new URL(route.request().url());
      if (url.origin !== baseURL) return route.abort();
      const path = url.pathname;
      if (path === "/api/me") return route.fulfill({ json: { email: "staff@example.test", role: "staff" } });
      if (path === "/api/admin/orders") return route.fulfill({ json: [{ id: orderId, state: "kept", payment_reviews: ["dispute_open"] }] });
      if (path === `/api/admin/orders/${orderId}`) return route.fulfill({ json: { id: orderId, state: "kept", payment_reviews: ["refund_outcome_unknown"], payment_method: "vnpay", payment_debits: [{ number: "14226112", provider_amount: "110000000", bank_reference: "", reason: "second_payment", final: true, recorded_at: "2026-12-23T02:00:00Z" }], operator_store_id: 1, shipments: [], transfers: [], units: [], pickup: null, returns: [] } });
      if (path === "/api/admin/desk-stores") return route.fulfill({ json: [{ id: 1, name_vi: "Hà Nội", name_en: "Hanoi" }] });
      if (path === "/api/admin/stock-balances/1") return route.fulfill({ json: { low_threshold: 0, items: [] } });
      if (path === "/api/admin/stock/1" || path.startsWith("/api/admin/pickup-calendar/1/")) return route.fulfill({ json: [] });
      if (path.startsWith("/api/admin/workshop-calendar/1/")) {
        const booking = { starts_at: "2030-01-03T03:00:00Z", ends_at: "2030-01-03T03:30:00Z", state: "booked", revision: 1 };
        return route.fulfill({ json: { revision: 1, intervals: [], bookings: [
          { ...booking, id: "assessment", order_id: null, name: "Kiểm tra xe" },
          { ...booking, id: "repair", order_id: null, name: "Sửa xe" },
          { ...booking, id: "paid", order_id: orderId, name: "Bảo dưỡng" },
        ] } });
      }
      return route.continue();
    });
    await page.goto("/admin");
    const fitsViewport = async () => expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(await page.evaluate(() => innerWidth));
    const order = page.getByRole("link", { name: new RegExp(orderId) });
    await expect(order).toContainText("Cần kiểm tra thanh toán: Khách đang khiếu nại khoản thanh toán");
    await order.focus();
    await order.press("Enter");
    await expect(page.getByRole("heading", { name: "Chi tiết đơn hàng" })).toBeVisible();
    await expect(page.getByText(orderId, { exact: false })).toBeVisible();
    await expect(page.getByRole("alert")).toHaveText("Cần kiểm tra thanh toán: Chưa rõ cổng thanh toán đã hoàn tiền hay chưa");
    await expect(page.getByRole("listitem").filter({ hasText: "14226112" })).toHaveText(/^Mã giao dịch 14226112 · 1\.100\.000\s₫ · VNPay báo thêm một giao dịch/);
    await fitsViewport();
    const open = async (name: string) => {
      const menu = page.getByRole("button", { name: "Mở menu" });
      if (await menu.isVisible()) await menu.click();
      await page.getByRole("link", { name }).click();
    };
    await open("Kho hàng");
    await expect(page.getByRole("heading", { name: "Nhập lô mới" })).toBeVisible();
    await fitsViewport();
    await open("Lịch nhận hàng");
    await expect(page.getByText("Không có khung giờ.")).toBeVisible();
    await open("Lịch xưởng");
    await expect(page.getByRole("heading", { name: "Kiểm tra xe" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Sửa xe" })).toBeVisible();
    const orderLink = page.getByRole("link", { name: "Xem đơn hàng" });
    await expect(orderLink).toHaveCount(1);
    await expect(orderLink).toHaveAttribute("href", `/admin/orders/${orderId}`);
    const menu = page.getByRole("button", { name: "Mở menu" });
    if (await menu.isVisible()) await menu.click();
    await expect(page.getByRole("link", { name: "Doanh thu" })).toHaveCount(0);
    await expect(page.getByRole("link", { name: "Người dùng" })).toHaveCount(0);
    await page.goto("/admin/revenue");
    await expect(page.getByRole("heading", { name: "Bạn không có quyền truy cập" })).toBeVisible();
    await fitsViewport();
  });
}

test("searches and filters the order list on the server", async ({ page }) => {
  const asked: string[] = [];
  let stores = [{ id: 1, name_vi: "Hà Nội", name_en: "Hanoi" }, { id: 2, name_vi: "Huế", name_en: "Hue" }];
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
  await page.route("**/api/admin/desk-stores", (route) => route.fulfill({ json: stores }));
  await page.route((url) => url.pathname === "/api/admin/orders", (route) => {
    const query = new URL(route.request().url()).searchParams;
    asked.push(query.toString());
    const rows = query.get("q") ? [orderId] : Array.from({ length: 25 }, (_, index) => orderId.slice(0, -2) + String(index + 10));
    return route.fulfill({ json: query.get("q") === "nobody" ? [] : rows.map((id) => ({ id, state: "kept", payment_reviews: [] })) });
  });
  await page.goto("/admin/orders");
  const rows = page.getByRole("main").getByRole("listitem");
  await expect(rows).toHaveCount(25);
  await page.getByRole("button", { name: "Trang sau" }).click();
  await expect.poll(() => asked.at(-1)).toBe("offset=25");
  const search = page.getByRole("searchbox", { name: "Tìm theo mã đơn, tên, điện thoại hoặc email" });
  await search.fill("  0901 234 567 ");
  await search.press("Enter");
  await expect(rows).toHaveCount(1);
  expect(asked.at(-1)).toBe("offset=0&q=0901+234+567");
  // Contact details stay out of the page address.
  expect(new URL(page.url()).search).toBe("");
  await page.getByRole("combobox", { name: "Trạng thái" }).selectOption({ label: "Đã xác nhận" });
  await expect.poll(() => asked.at(-1)).toBe("offset=0&q=0901+234+567&state=kept");
  await page.getByRole("combobox", { name: "Cửa hàng" }).selectOption({ label: "Huế" });
  await expect.poll(() => asked.at(-1)).toBe("offset=0&q=0901+234+567&state=kept&store_id=2");
  await search.fill("nobody");
  await page.getByRole("button", { name: "Tìm", exact: true }).click();
  await expect(page.getByText("Không có đơn hàng.")).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
  // A member of one store has no store to choose.
  stores = stores.slice(0, 1);
  await page.reload();
  await expect(rows).toHaveCount(25);
  await expect(page.getByRole("combobox", { name: "Trạng thái" })).toBeVisible();
  await expect(page.getByRole("combobox", { name: "Cửa hàng" })).toHaveCount(0);
});

test("admin can open role and currency revenue screens", async ({ page }) => {
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
  await page.route("**/api/admin/desk-stores", (route) => route.fulfill({ json: [{ id: 1, name_vi: "Hà Nội", name_en: "Hanoi" }] }));
  await page.route((url) => url.pathname === "/api/admin/users", (route) => route.fulfill({ json: [{ id: orderId, email: "employee@example.test", role: "staff", store_id: 1, active: true }] }));
  await page.route("**/api/admin/revenue", (route) => route.fulfill({ json: [{ currency: "VND", captured_sales_minor: 120000, settled_sale_refunds_minor: 20000, net_minor: 100000 }] }));
  await page.goto("/admin/users");
  await expect(page.getByRole("button", { name: "Lưu vai trò" })).toBeVisible();
  const menu = page.getByRole("button", { name: "Mở menu" });
  if (await menu.isVisible()) await menu.click();
  await page.getByRole("link", { name: "Doanh thu" }).click();
  await expect(page.getByRole("heading", { name: "VND" })).toBeVisible();
  await expect(page.getByText("Doanh thu ròng")).toBeVisible();
});

for (const [locale, words] of Object.entries({
  vi: { debit: "Đánh dấu đã xử lý", done: "Ghi nhận đã hoàn", retry: "Gửi lại yêu cầu hoàn", close: "Đóng đơn chưa thanh toán", note: "Lý do", transaction: "Mã giao dịch hoàn tiền ở VNPay", saved: "Đã lưu thay đổi.", toasts: "Thông báo", closeToast: "Đóng thông báo" },
  en: { debit: "Mark as dealt with", done: "Record as refunded", retry: "Send the refund again", close: "Close the unpaid order", note: "Reason", transaction: "VNPay refund transaction number", saved: "Change saved.", toasts: "Notifications", closeToast: "Close notification" },
})) {
  test(`an administrator decides about VNPay money on the order page (${locale})`, async ({ page }) => {
    const id = "0198a6d5-0000-7000-8000-000000000001";
    const refund = { refund_id: "0198a6d5-0000-7000-8000-000000000002", status: "needs_review", generation: 1, attempt_status: "failed" };
    const debit = { number: "0", provider_amount: "110000000", bank_reference: "VNP14226112", reason: "settlement_mismatch", final: true };
    const sent: unknown[] = [];
    await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
    await page.route(/\/api\/(me|admin)(\/|$|\?)/, (route) => {
      const path = new URL(route.request().url()).pathname;
      if (path === "/api/me") return route.fulfill({ json: { email: "admin@example.test", role: "admin" } });
      if (path === `/api/admin/orders/${id}/payment-review`) {
        sent.push(route.request().postDataJSON());
        return route.fulfill({ status: 204 });
      }
      if (path === `/api/admin/orders/${id}`) return route.fulfill({ json: {
        id, state: "checking", payment_method: "vnpay", payment_reviews: ["payment_unresolved"], payment_debits: [{ ...debit, recorded_at: "2026-12-23T02:00:00Z" }],
        vnpay_refunds: [{ id: refund.refund_id, amount_minor: 500_000, status: refund.status, review_reason: "refund_rejected", generation: refund.generation, attempt_status: refund.attempt_status }],
        operator_store_id: null, shipments: [], transfers: [], units: [], pickup: null, returns: [],
      } });
      return route.fulfill({ json: [] });
    });
    await page.goto(`/admin/orders/${id}`);
    const decide = async (name: string, transaction?: string) => {
      const form = page.getByRole("form", { name });
      await form.getByRole("button", { name }).click();
      expect(sent, "A reason is required").toHaveLength(0);
      await form.getByRole("textbox", { name: words.note }).fill("Checked in the portal");
      if (transaction) await form.getByRole("textbox", { name: words.transaction }).fill(transaction);
      await form.getByRole("button", { name }).press("Enter");
      await expect.poll(() => sent.length).toBe(1);
      // The save is confirmed by a toast; closing it makes the next decision show its own.
      const toasts = page.getByRole("region", { name: words.toasts });
      await expect(toasts.getByText(words.saved)).toBeVisible();
      await toasts.getByLabel(words.closeToast).click();
      await expect(toasts.getByText(words.saved)).toHaveCount(0);
      return sent.pop();
    };
    const note = "Checked in the portal";
    expect(await decide(words.debit)).toEqual({ action: "debit", ...debit, note });
    expect(await decide(words.done, "24999999")).toEqual({ action: "refund_done", ...refund, transaction: "24999999", note });
    expect(await decide(words.retry)).toEqual({ action: "refund_retry", ...refund, note });
    expect(await decide(words.close)).toEqual({ action: "close", reason: "payment_unresolved", note });
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
  });
}
