import { AxeBuilder } from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const fits = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth);

async function open(page: Page, locale: "vi" | "en", colorScheme: "light" | "dark") {
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
}

for (const [locale, scheme] of [["vi", "light"], ["en", "dark"]] as const) {
  const vi = locale === "vi";

  test(`a customer changes their name and phone with the keyboard (${locale}, ${scheme})`, async ({ page }) => {
    await open(page, locale, scheme);
    await page.route("**/api/me", (route) => route.fulfill({ json: { email: "lan@example.test", role: "customer" } }));
    await page.route("**/api/me/orders", (route) => route.fulfill({ json: [] }));
    const sent: unknown[] = [];
    await page.route("**/api/me/profile", (route) => {
      if (route.request().method() === "GET") return route.fulfill({ json: { display_name: "Lan", phone: null } });
      sent.push(route.request().postDataJSON());
      return sent.length === 1 ? route.fulfill({ status: 500, json: {} }) : route.fulfill({ json: route.request().postDataJSON() });
    });
    await page.goto("/account");
    await page.getByRole("link", { name: vi ? "Tên và số điện thoại" : "Name and phone" }).press("Enter");
    await expect(page.getByRole("heading", { level: 1, name: vi ? "Tên và số điện thoại" : "Name and phone" })).toBeVisible();
    const name = page.getByLabel(vi ? "Tên hiển thị" : "Display name");
    const phone = page.getByRole("textbox", { name: vi ? "Số điện thoại" : "Phone number" });
    await expect(name).toHaveValue("Lan");
    await expect(page.getByText(vi ? /Đơn hàng và hóa đơn đã có giữ nguyên/ : /Past orders and invoices keep/)).toBeVisible();

    await name.fill("Lan Anh");
    await name.press("Tab");
    await expect(phone).toBeFocused();
    await phone.fill("12345");
    await phone.press("Enter");
    await expect(phone).toBeFocused();
    await expect(phone).toHaveAccessibleDescription(vi ? /đúng một số điện thoại/ : /exactly one phone number/);
    expect(sent).toEqual([]);

    await phone.fill("0901 234 567");
    await phone.press("Enter");
    await expect(page.getByRole("alert")).toBeVisible();
    await expect(name).toHaveValue("Lan Anh");
    await phone.press("Enter");
    await expect(page.getByRole("status").getByText(vi ? "Đã lưu." : "Saved.")).toBeVisible();
    await expect(page.getByRole("alert")).toHaveCount(0);
    expect(sent.at(-1)).toEqual({ display_name: "Lan Anh", phone: "0901 234 567" });

    // Both may be left empty.
    await name.fill(" ");
    await phone.fill("");
    await phone.press("Enter");
    await expect.poll(() => sent.at(-1)).toEqual({ display_name: null, phone: null });
    expect(await fits(page)).toBe(true);
    expect((await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze()).violations).toEqual([]);
  });

  test(`my bikes tells what the workshop did for each bike (${locale}, ${scheme})`, async ({ page }) => {
    await open(page, locale, scheme);
    const visit = { starts_at: "2026-12-20T03:00:00Z", store_vi: "Tori Quận 1", store_en: "Tori District 1", accepted_quote_vnd: null };
    const bike = {
      order_id: "e0af9251-d199-4575-b2ca-59a20ae39ab2", sku: "TORI-GIANT-ESCAPE-DISC-2-3", ordinal: 1, active: true, size: "M", finish: "Asphalt Green",
      revision: 2, lot: "B12", received_at: "2026-12-01", media: null, events: [], notices: [], returns: [],
    };
    await page.route("**/api/me/bikes/*/parts?*", (route) => route.fulfill({ json: [] }));
    await page.route("**/api/me/bikes", (route) => route.fulfill({ json: [
      { ...bike, bike_unit_id: "c72ab860-582c-44a0-a838-62ca74cc8fec", name: "Giant Escape Disc 2", visits: [
        { ...visit, id: "11111111-1111-4111-8111-111111111111", name_vi: "Bảo dưỡng năm đầu", name_en: "First-year service" },
        { ...visit, id: "22222222-2222-4222-8222-222222222222", starts_at: "2026-12-05T03:00:00Z", name_vi: "Kiểm tra nhanh", name_en: "Quick check" },
      ] },
      { ...bike, bike_unit_id: "d72ab860-582c-44a0-a838-62ca74cc8fec", name: "Giant Talon 1", visits: [] },
    ] }));
    await page.route("**/api/me/repairs", (route) => route.fulfill({ json: [
      { ...visit, id: "33333333-3333-4333-8333-333333333333", name_vi: "Kiểm tra sửa chữa", name_en: "Repair assessment", accepted_quote_vnd: 190_000 },
      { ...visit, id: "44444444-4444-4444-8444-444444444444", name_vi: "Kiểm tra nhanh", name_en: "Quick check", starts_at: "2026-12-04T03:00:00Z" },
    ] }));
    await page.goto("/me/bikes");
    const history = (name: string) => page.getByRole("article").filter({ has: page.getByRole("heading", { name }) }).getByRole("list", { name: vi ? "Lịch sử bảo dưỡng" : "Service history" }).getByRole("listitem");
    await expect(history("Giant Escape Disc 2")).toHaveText(vi
      ? [/20 thg 12, 2026.*Bảo dưỡng năm đầu · Tori Quận 1$/, /5 thg 12, 2026.*Kiểm tra nhanh · Tori Quận 1$/]
      : [/Dec 20, 2026.*First-year service · Tori District 1$/, /Dec 5, 2026.*Quick check · Tori District 1$/]);
    await expect(history("Giant Talon 1")).toHaveCount(0);
    await expect(page.getByText(vi ? "Chưa ghi nhận lần bảo dưỡng nào cho xe này." : "No workshop visits recorded for this bike.")).toHaveCount(1);
    const repairs = page.getByRole("region", { name: vi ? "Các lần đến xưởng không ghi xe" : "Visits without a bike" });
    await expect(repairs.getByText(vi ? /không ghi là xe nào/ : /do not record which bike/)).toBeVisible();
    await expect(repairs.getByRole("listitem")).toHaveText([vi ? /Kiểm tra sửa chữa · Tori Quận 1 · Báo giá đã đồng ý: 190\.000\s₫$/ : /Repair assessment · Tori District 1 · Accepted quote: ₫190,000$/, vi ? /Kiểm tra nhanh · Tori Quận 1$/ : /Quick check · Tori District 1$/]);
    // The page of the visit says what is due or paid.
    await expect(page.getByRole("main")).not.toContainText(/unpaid|not paid|owed|chưa trả|chưa thanh toán|còn nợ/i);
    await expect(repairs.getByRole("link").first()).toHaveAttribute("href", "/workshop/bookings/33333333-3333-4333-8333-333333333333");
    expect(await fits(page)).toBe(true);
    expect((await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze()).violations).toEqual([]);
  });

  test(`checkout starts with the saved name and phone and keeps what was typed (${locale}, ${scheme})`, async ({ page }) => {
    await open(page, locale, scheme);
    await page.route("**/api/me", (route) => route.fulfill({ json: { email: "lan@example.test", role: "customer" } }));
    await page.route("**/api/me/addresses", (route) => route.fulfill({ json: [] }));
    await page.route("**/api/checkout/payment-methods", (route) => route.fulfill({ json: { card: true, cash_methods: [], cash_sign_in_required: false } }));
    await page.route("**/api/cart", (route) => route.fulfill({ json: {
      checkout_id: "11111111-1111-4111-8111-111111111111", revision: 1, usd_rate: null, services: [],
      lines: [{ bike_unit_id: null, sku: "wahoo-rpm-cadence-sensor", product_slug: "wahoo-rpm-cadence-sensor", name_vi: "Cảm biến Wahoo RPM", name_en: "Wahoo RPM Sensor", size: null, finish: null, options: {}, quantity: 1, unit_vnd: 1_200_000, unit_usd_minor: 4800, weight_grams: 15, includes_bike: false, stock: [{ store_id: 1, available: 5 }] }],
    } }));
    let answer = () => {};
    const typed = new Promise<void>((resolve) => { answer = resolve; });
    let saved = { display_name: "Lan Anh", phone: "0901 234 567" };
    await page.route("**/api/me/profile", async (route) => { if (saved.display_name === "Minh") await typed; return route.fulfill({ json: saved }); });
    await page.goto("/checkout");
    const name = page.getByRole("textbox", { name: vi ? "Họ và tên" : "Full name" });
    const phone = page.getByRole("textbox", { name: vi ? "Điện thoại" : "Phone" });
    await expect(name).toHaveValue("Lan Anh");
    await expect(phone).toHaveValue("0901 234 567");
    expect(await fits(page)).toBe(true);

    // A slow answer never replaces what the customer has typed.
    saved = { display_name: "Minh", phone: "0987654321" };
    await page.evaluate(() => sessionStorage.clear());
    await page.goto("about:blank");
    await page.goto("/checkout");
    await name.fill("Chị Hoa");
    answer();
    await expect(phone).toHaveValue("0987654321");
    await expect(name).toHaveValue("Chị Hoa");
  });

  test(`a shared link names the product and its option only (${locale}, ${scheme})`, async ({ page, baseURL }) => {
    await open(page, locale, scheme);
    await page.addInitScript(() => {
      const shared: { url: string }[] = [];
      Object.assign(window, { shared });
      Object.defineProperty(navigator, "share", { configurable: true, value: async (data: { url: string }) => { shared.push(data); } });
    });
    await page.goto("/bikes/giant-escape-disc-2?sku=TORI-1&fbclid=of-one-person&order=1#token=2");
    await page.getByRole("button", { name: vi ? "Chia sẻ" : "Share", exact: true }).press("Enter");
    await expect.poll(() => page.evaluate(() => (window as unknown as { shared: { url: string }[] }).shared.map(({ url }) => url))).toEqual([`${baseURL}/bikes/giant-escape-disc-2?sku=TORI-1`]);
  });

  for (const path of ["/bikes/giant-escape-disc-2", "/gear/bell-sidetrack-2"]) {
    test(`${path} opens the share sheet of the device (${locale}, ${scheme})`, async ({ page }) => {
      await open(page, locale, scheme);
      await page.addInitScript(() => {
        const shared: unknown[] = [];
        Object.assign(window, { shared });
        Object.defineProperty(navigator, "share", { configurable: true, value: async (data: unknown) => { shared.push(data); if (shared.length > 1) throw new DOMException("closed", "AbortError"); } });
      });
      await page.goto(path);
      const button = page.getByRole("button", { name: vi ? "Chia sẻ" : "Share", exact: true });
      const name = await page.getByRole("heading", { level: 1 }).textContent();
      await button.press("Enter");
      await button.press("Enter");
      await expect.poll(() => page.evaluate(() => (window as unknown as { shared: unknown[] }).shared)).toEqual(Array(2).fill({ title: name, url: page.url() }));
      // A closed sheet is an answer, not a fault.
      await expect(page.getByText(vi ? /sao chép/i : /cop(y|ied)/i)).toHaveCount(0);
      expect(await fits(page)).toBe(true);
    });

    test(`${path} copies its link where there is no share sheet (${locale}, ${scheme})`, async ({ page, baseURL }) => {
      await open(page, locale, scheme);
      const foreign: string[] = [];
      page.on("request", (request) => { if (/^http/.test(request.url()) && !request.url().startsWith(baseURL!)) foreign.push(request.url()); });
      await page.addInitScript(() => {
        delete (Navigator.prototype as { share?: unknown }).share;
        const copied: string[] = [];
        Object.assign(window, { copied });
        Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText: async (text: string) => { if (copied.length) throw new Error("refused"); copied.push(text); } } });
      });
      await page.goto(path);
      const button = page.getByRole("button", { name: vi ? "Sao chép liên kết" : "Copy link" });
      await button.press("Enter");
      await expect(page.locator("[aria-live=polite]").getByText(vi ? "Đã sao chép liên kết." : "Link copied.")).toBeVisible();
      expect(await page.evaluate(() => (window as unknown as { copied: string[] }).copied)).toEqual([page.url()]);
      await button.press("Enter");
      await expect(page.locator("[aria-live=polite]").getByText(vi ? /Không sao chép được/ : /Could not copy/)).toBeVisible();
      expect(foreign).toEqual([]);
      expect(await fits(page)).toBe(true);
    });
  }
}
