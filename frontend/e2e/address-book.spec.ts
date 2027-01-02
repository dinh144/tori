import { AxeBuilder } from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

interface MockAddress {
  id: string;
  label: string | null;
  recipient_name: string;
  phone: string;
  locality: string;
  ward: string | null;
  street: string;
  is_default: boolean;
  created_at: string;
  updated_at: string;
}

const zones = [
  { locality: "ha-noi", name_vi: "Thành phố Hà Nội", name_en: "Hanoi City" },
  { locality: "ho-chi-minh", name_vi: "Thành phố Hồ Chí Minh", name_en: "Ho Chi Minh City" },
  { locality: "da-nang", name_vi: "Thành phố Đà Nẵng", name_en: "Da Nang City" },
];

const stores = [
  { id: 1, code: "hcm", name_vi: "Thành phố Hồ Chí Minh", name_en: "Ho Chi Minh City" },
];

test("customer manages saved addresses and switches default in Vietnamese and English", async ({ page, isMobile }) => {
  await page.emulateMedia({ colorScheme: isMobile ? "dark" : "light", reducedMotion: "reduce" });
  let store: MockAddress[] = [];
  let seq = 0;

  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "buyer@example.test", role: "customer" } }));
  await page.route("**/api/me/orders", (route) => route.fulfill({ json: [] }));
  await page.route("**/api/me/rewards", (route) => route.fulfill({ status: 404 }));
  await page.route("**/api/zones", (route) => route.fulfill({ json: zones }));
  await page.route("**/api/me/addresses", async (route) => {
    const method = route.request().method();
    if (method === "GET") return route.fulfill({ json: store });
    if (method === "POST") {
      const body = route.request().postDataJSON();
      seq += 1;
      if (body.is_default) store = store.map((item) => ({ ...item, is_default: false }));
      const created: MockAddress = {
        id: `00000000-0000-4000-8000-00000000000${seq}`,
        label: body.label ?? null,
        recipient_name: body.recipient_name,
        phone: body.phone,
        locality: body.locality,
        ward: body.ward ?? null,
        street: body.street,
        is_default: !!body.is_default,
        created_at: "2026-12-25T09:00:00Z",
        updated_at: "2026-12-25T09:00:00Z",
      };
      store = [created, ...store].sort((a, b) => Number(b.is_default) - Number(a.is_default));
      return route.fulfill({ status: 201, json: created });
    }
    return route.fallback();
  });
  await page.route("**/api/me/addresses/*/default", async (route) => {
    const id = route.request().url().split("/").slice(-2)[0];
    store = store.map((item) => ({ ...item, is_default: item.id === id }))
      .sort((a, b) => Number(b.is_default) - Number(a.is_default));
    const updated = store.find((item) => item.id === id)!;
    return route.fulfill({ json: updated });
  });
  await page.route("**/api/me/addresses/*", async (route) => {
    const method = route.request().method();
    const id = route.request().url().split("/").pop()!;
    if (method === "PUT") {
      const body = route.request().postDataJSON();
      if (body.is_default) store = store.map((item) => ({ ...item, is_default: false }));
      store = store.map((item) => (item.id === id ? { ...item, ...body } : item))
        .sort((a, b) => Number(b.is_default) - Number(a.is_default));
      return route.fulfill({ json: store.find((item) => item.id === id)! });
    }
    if (method === "DELETE") {
      store = store.filter((item) => item.id !== id);
      return route.fulfill({ status: 204 });
    }
    return route.fallback();
  });

  await page.addInitScript(() => localStorage.setItem("tori-locale", "vi"));
  await page.goto("/account");
  await page.getByRole("link", { name: "Sổ địa chỉ" }).click();
  await expect(page).toHaveURL(/\/account\/addresses$/);
  await expect(page.getByText("Chưa có địa chỉ.")).toBeVisible();

  await page.getByLabel("Tên gợi nhớ (không bắt buộc)").fill("Nhà riêng");
  await page.getByLabel("Họ và tên người nhận").fill("Nguyễn Minh Tuệ");
  await page.getByLabel("Số điện thoại").fill("0901234567");
  const province = page.getByRole("combobox", { name: "Tỉnh hoặc thành phố" });
  await province.fill("ho chi minh");
  await province.press("Enter");
  const ward = page.getByRole("combobox", { name: "Phường, xã hoặc đặc khu" });
  await ward.fill("sai gon");
  await page.getByRole("option", { name: "Phường Sài Gòn", exact: true }).click();
  await page.getByLabel("Số nhà, tên đường").fill("12 Lê Lợi");
  await expect(page.getByLabel("Đặt làm địa chỉ mặc định")).toBeChecked();
  await page.getByRole("button", { name: "Lưu địa chỉ" }).click();

  await expect(page.getByRole("status")).toContainText("Đã lưu địa chỉ");
  await expect(page.locator(".address-card")).toHaveCount(1);
  await expect(page.locator(".address-card").first()).toContainText("Mặc định");
  await expect(page.locator(".address-card").first()).toContainText("12 Lê Lợi, Phường Sài Gòn, Thành phố Hồ Chí Minh");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);

  await page.getByLabel("Tên gợi nhớ (không bắt buộc)").fill("Công ty");
  await page.getByLabel("Họ và tên người nhận").fill("Nguyễn Minh Tuệ");
  await page.getByLabel("Số điện thoại").fill("0988777666");
  await province.fill("da nang");
  await province.press("Enter");
  await ward.fill("hai chau");
  await page.getByRole("option", { name: "Phường Hải Châu", exact: true }).click();
  await page.getByLabel("Số nhà, tên đường").fill("55 Bạch Đằng");
  await expect(page.getByLabel("Đặt làm địa chỉ mặc định")).not.toBeChecked();
  await page.getByRole("button", { name: "Lưu địa chỉ" }).click();
  await expect(page.locator(".address-card")).toHaveCount(2);

  await page.locator(".address-card").nth(1).getByRole("button", { name: "Đặt làm mặc định" }).click();
  await expect(page.locator(".address-card").first()).toContainText("Công ty");
  await expect(page.locator(".address-card").first()).toContainText("Mặc định");

  // Each button says which address it is for, and a cancelled edit goes back to it.
  for (const name of ["Đặt làm mặc định Nhà riêng", "Sửa Nhà riêng", "Xóa Nhà riêng", "Sửa Công ty"]) await expect(page.getByRole("button", { name, exact: true })).toBeVisible();
  const edit = page.getByRole("button", { name: "Sửa Nhà riêng", exact: true });
  await edit.press("Enter");
  await expect(page.getByRole("heading", { name: "Sửa địa chỉ" })).toBeFocused();
  await page.getByRole("button", { name: "Hủy", exact: true }).press("Enter");
  await expect(edit).toBeFocused();
  // The search field of the province is as wide as the others, with its arrow inside.
  const [field, arrow, phone] = await Promise.all([province, page.locator(".account-panel [data-slot=input-group-button]").first(), page.getByLabel("Số điện thoại")].map((part) => part.boundingBox()));
  expect(Math.abs(field!.width - phone!.width)).toBeLessThanOrEqual(1);
  expect(arrow!.x + arrow!.width).toBeLessThanOrEqual(field!.x + field!.width);

  await page.locator(".address-card").nth(1).getByRole("button", { name: "Sửa" }).click();
  await page.getByLabel("Số nhà, tên đường").fill("24 Nguyễn Huệ");
  await page.getByRole("button", { name: "Lưu thay đổi" }).click();
  await expect(page.locator(".address-card").nth(1)).toContainText("24 Nguyễn Huệ");

  await page.locator(".address-card").nth(1).getByRole("button", { name: "Xóa" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Xóa" }).click();
  await expect(page.locator(".address-card")).toHaveCount(1);

  const menu = page.getByRole("button", { name: "Mở menu" });
  if (await menu.isVisible()) await menu.click();
  await page.getByRole("combobox", { name: "Ngôn ngữ" }).selectOption("en");
  if (await menu.isVisible()) await page.keyboard.press("Escape");
  await expect(page.getByRole("heading", { level: 1, name: "Address book" })).toBeVisible();
  await expect(page.locator(".address-card").first()).toContainText("Default");
  await expect(page.locator(".address-card").first()).toContainText("55 Bạch Đằng, Phường Hải Châu, Da Nang City");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});

test("checkout chooses a saved address, previews it, and lets the buyer review before quoting", async ({ page, isMobile }) => {
  await page.emulateMedia({ colorScheme: isMobile ? "dark" : "light", reducedMotion: "reduce" });
  const saved: MockAddress[] = [
    {
      id: "00000000-0000-4000-8000-000000000011",
      label: "Nhà riêng",
      recipient_name: "Nguyễn An",
      phone: "0901111222",
      locality: "ha-noi",
      ward: "Phường Hoàn Kiếm",
      street: "12 Hàng Đào",
      is_default: true,
      created_at: "2026-12-25T08:00:00Z",
      updated_at: "2026-12-25T08:00:00Z",
    },
    {
      id: "00000000-0000-4000-8000-000000000012",
      label: "Văn phòng",
      recipient_name: "Nguyễn Bình",
      phone: "0912345678",
      locality: "ho-chi-minh",
      ward: "Phường Sài Gòn",
      street: "88 Đồng Khởi",
      is_default: false,
      created_at: "2026-12-25T08:05:00Z",
      updated_at: "2026-12-25T08:05:00Z",
    },
    {
      id: "00000000-0000-4000-8000-000000000013",
      label: "Nhà cũ",
      recipient_name: "Nguyễn Chi",
      phone: "0933333444",
      locality: "da-nang",
      ward: "Phường Hải Châu",
      street: "55 Bạch Đằng",
      is_default: false,
      created_at: "2026-12-25T08:10:00Z",
      updated_at: "2026-12-25T08:10:00Z",
    },
  ];
  let quoteAsked = 0;

  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "buyer@example.test", role: "customer" } }));
  await page.route("**/api/me/addresses", (route) => route.fulfill({ json: saved }));
  await page.route("**/api/me/rewards", (route) => route.fulfill({ status: 404 }));
  await page.route("**/api/checkout/payment-methods", (route) => route.fulfill({ json: { card: true, cash_methods: [], cash_sign_in_required: false } }));
  await page.route("**/api/stores", (route) => route.fulfill({ json: stores }));
  await page.route("**/api/zones", (route) => route.fulfill({ json: zones.filter((zone) => zone.locality !== "da-nang") }));
  await page.route("**/api/cart", (route) => route.fulfill({
    json: {
      checkout_id: "11111111-1111-4111-8111-111111111111",
      revision: 1,
      usd_rate: null,
      lines: [{
        bike_unit_id: null,
        sku: "wahoo-rpm-cadence-sensor",
        product_slug: "wahoo-rpm-cadence-sensor",
        name_vi: "Cảm biến nhịp đạp Wahoo RPM",
        name_en: "Wahoo RPM Cadence Sensor",
        size: null,
        finish: null,
        options: {},
        quantity: 1,
        unit_vnd: 1200000,
        unit_usd_minor: 4800,
        weight_grams: 15,
        includes_bike: false,
        stock: [{ store_id: 1, available: 5 }],
      }],
      services: [],
    },
  }));
  await page.route("**/api/quotes", async (route) => {
    quoteAsked += 1;
    const req = route.request().postDataJSON();
    expect(req.delivery_locality).toBe("ho-chi-minh");
    expect(req.delivery_address).toBe("88 Đồng Khởi, Phường Sài Gòn, Thành phố Hồ Chí Minh");
    return route.fulfill({
      json: {
        checkout_id: "11111111-1111-4111-8111-111111111111",
        cart_revision: 1,
        quote_id: "22222222-2222-4222-8222-222222222222",
        expires_at: "2026-12-25T17:30:00Z",
        currency: "VND",
        fee_minor: 30000,
        discount_minor: 0,
        total_minor: 1230000,
        rate_stale: false,
        transfer_days: null,
        delivery_routes: [{ store_id: 1, promised_on: "2026-12-27" }],
        allocations: [{ sku: "wahoo-rpm-cadence-sensor", store_id: 1, quantity: 1, unit_minor: 1200000 }],
        services: [],
      },
    });
  });

  await page.addInitScript(() => localStorage.setItem("tori-locale", "vi"));
  await page.goto("/checkout");
  await expect(page.getByRole("heading", { name: "Liên hệ" })).toBeVisible();

  const picker = page.getByRole("combobox", { name: "Chọn từ sổ địa chỉ" });
  await expect(picker).toBeVisible();
  await expect(page.locator(".checkout-address-preview")).toContainText("12 Hàng Đào, Phường Hoàn Kiếm, Thành phố Hà Nội");
  await expect(page.getByRole("textbox", { name: "Họ và tên" })).toHaveValue("");

  // Saved while the shop still delivered there: named in full, and never half filled in.
  await picker.selectOption(saved[2].id);
  await expect(page.locator(".checkout-address-preview")).toContainText("55 Bạch Đằng, Phường Hải Châu, Thành phố Đà Nẵng");
  const use = page.getByRole("button", { name: "Dùng địa chỉ này" });
  await expect(use).toBeDisabled();
  await expect(use).toHaveAccessibleDescription("Chúng tôi không còn giao tới khu vực của địa chỉ này. Hãy chọn địa chỉ khác.");
  await expect(page.getByText("Đã điền thông tin từ sổ địa chỉ")).toHaveCount(0);

  await picker.selectOption(saved[1].id);
  await expect(page.locator(".checkout-address-preview")).toContainText("88 Đồng Khởi, Phường Sài Gòn, Thành phố Hồ Chí Minh");
  await page.getByRole("button", { name: "Dùng địa chỉ này" }).click();

  await expect(page.getByRole("status")).toContainText("Đã điền thông tin từ sổ địa chỉ");
  await expect(page.getByRole("textbox", { name: "Họ và tên" })).toHaveValue("Nguyễn Bình");
  await expect(page.getByRole("textbox", { name: "Email" })).toHaveValue("buyer@example.test");
  await expect(page.getByRole("textbox", { name: "Điện thoại" })).toHaveValue("0912345678");
  await expect(page).toHaveURL(/\/checkout$/);
  expect(quoteAsked).toBe(0);

  await page.getByRole("button", { name: "Tiếp tục", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Nhận hàng" })).toBeVisible();
  await expect(page.getByRole("combobox", { name: "Cách nhận hàng" })).toHaveValue("delivery");
  await expect(page.getByRole("combobox", { name: "Tỉnh hoặc thành phố" })).toHaveValue("Thành phố Hồ Chí Minh");
  await expect(page.getByRole("combobox", { name: "Phường, xã hoặc đặc khu" })).toHaveValue("Phường Sài Gòn");
  await expect(page.getByRole("textbox", { name: "Số nhà, tên đường" })).toHaveValue("88 Đồng Khởi");
  expect(quoteAsked).toBe(0);

  await page.getByRole("button", { name: "Kiểm tra đơn", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Kiểm tra đơn" })).toBeVisible();
  expect(quoteAsked).toBe(1);
  await expect(page.getByText("88 Đồng Khởi, Phường Sài Gòn, Thành phố Hồ Chí Minh")).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});

/** The book of a signed-in customer; `answer` plays the shop for everything but reading the list. */
async function openBook(page: Page, locale: "vi" | "en", list: () => MockAddress[], answer: (method: string, body: MockAddress | null) => { status: number; json?: unknown }) {
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "buyer@example.test", role: "customer" } }));
  await page.route("**/api/zones", (route) => route.fulfill({ json: zones }));
  await page.route("**/api/me/addresses", (route) => route.request().method() === "GET"
    ? route.fulfill({ json: list() }) : route.fulfill(answer(route.request().method(), route.request().postDataJSON())));
  await page.route("**/api/me/addresses/*", (route) => route.fulfill(answer(route.request().method(), route.request().postDataJSON())));
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  await page.goto("/account/addresses");
}

const savedAddress = (index: number, values: Partial<MockAddress> = {}): MockAddress => ({
  id: `00000000-0000-4000-8000-0000000001${String(index).padStart(2, "0")}`,
  label: null, recipient_name: "Nguyễn An", phone: "0901234567", locality: "ho-chi-minh", ward: "Phường Sài Gòn",
  street: `${index} Lê Lợi`, is_default: index === 1, created_at: "2026-12-25T09:00:00Z", updated_at: "2026-12-25T09:00:00Z", ...values,
});

for (const locale of ["vi", "en"] as const) {
  const vi = locale === "vi";
  test(`address book leads with the recipient and retries a refused read (${locale})`, async ({ page }) => {
    let reads = 0;
    let refused = true;
    await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
    await page.route("**/api/me", (route) => route.fulfill({ json: { email: "buyer@example.test", role: "customer" } }));
    await page.route("**/api/zones", (route) => route.fulfill({ json: zones }));
    await page.route("**/api/me/addresses", (route) => {
      reads += 1;
      return refused ? route.fulfill({ status: 503 }) : route.fulfill({ json: [] });
    });
    await page.goto("/account/addresses");
    const main = page.getByRole("main");
    const name = main.getByLabel(vi ? "Họ và tên người nhận" : "Recipient full name");
    await expect(main.getByRole("alert")).toHaveText(vi ? "Không tải được sổ địa chỉ." : "Could not load address book.");
    await expect(name).toHaveCount(0);
    const retry = main.getByRole("button", { name: vi ? "Thử lại" : "Try again" });
    const previous = reads;
    refused = false;
    await retry.focus();
    await retry.press("Enter");
    await expect(main.getByText(vi ? "Chưa có địa chỉ." : "No saved addresses.")).toBeVisible();
    await expect(main.locator("form input:visible").first()).toHaveAttribute("name", "recipient_name");
    expect(reads).toBe(previous + 1);
  });

  test(`address errors link to fields and a refused save keeps the draft (${locale})`, async ({ page }) => {
    const draft: MockAddress[] = [];
    await openBook(page, locale, () => [], (method, body) => {
      expect(method).toBe("POST");
      draft.push(body!);
      return { status: 403 };
    });
    const main = page.getByRole("main");
    const save = main.getByRole("button", { name: vi ? "Lưu địa chỉ" : "Save address", exact: true });
    await save.focus();
    await save.press("Enter");
    const summary = main.getByRole("group", { name: vi ? "Kiểm tra địa chỉ" : "Check the address" });
    await expect(summary).toBeFocused();
    await expect(summary.getByRole("link")).toHaveCount(4);
    await page.keyboard.press("Tab");
    const recipient = vi ? "Họ và tên người nhận" : "Recipient full name";
    await expect(summary.getByRole("link", { name: recipient })).toBeFocused();
    await page.keyboard.press("Enter");
    const name = main.getByLabel(recipient);
    await expect(name).toBeFocused();
    await name.fill("Nguyễn An");
    await expect(summary.getByRole("link")).toHaveCount(3);
    const phone = main.getByLabel(vi ? "Số điện thoại" : "Phone number");
    await phone.fill("0901234567");
    const provinceLabel = vi ? "Tỉnh hoặc thành phố" : "Province or city";
    const province = main.getByRole("combobox", { name: provinceLabel });
    await summary.getByRole("link", { name: provinceLabel }).press("Enter");
    await expect(province).toBeFocused();
    await province.fill("ho chi minh");
    await province.press("Enter");
    const ward = main.getByRole("combobox", { name: vi ? "Phường, xã hoặc đặc khu" : "Ward, commune or special zone" });
    await ward.fill("sai gon");
    await page.getByRole("option", { name: "Phường Sài Gòn", exact: true }).click();
    const street = main.getByLabel(vi ? "Số nhà, tên đường" : "House number and street");
    await street.fill("12 Lê Lợi");
    const makeDefault = main.getByRole("checkbox");
    await makeDefault.uncheck();
    expect(draft).toHaveLength(0);
    await street.press("Enter");
    await expect(main.getByRole("alert")).toHaveText(vi ? "Không thể lưu địa chỉ. Hãy thử lại." : "Could not save this address. Try again.");
    await expect(name).toHaveValue("Nguyễn An");
    await expect(street).toHaveValue("12 Lê Lợi");
    await expect(makeDefault).not.toBeChecked();
    expect(draft).toHaveLength(1);
    expect(draft[0]).toMatchObject({ recipient_name: "Nguyễn An", ward: "Phường Sài Gòn", is_default: false });
  });

  test(`an expired session opens login before address fields (${locale})`, async ({ page }) => {
    await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
    await page.route("**/api/zones", (route) => route.fulfill({ json: zones }));
    await page.route("**/api/me/addresses", (route) => route.fulfill({ status: 401 }));
    await page.goto("/account/addresses");
    await expect(page).toHaveURL(/\/account\/login$/);
    await expect(page.getByLabel(vi ? "Họ và tên người nhận" : "Recipient full name")).toHaveCount(0);
  });
}

for (const [locale, words] of Object.entries({
  vi: { edit: "Sửa", save: "Lưu địa chỉ", name: "Họ và tên người nhận", phone: "Số điện thoại", province: "Tỉnh hoặc thành phố", ward: "Phường, xã hoặc đặc khu", street: "Số nhà, tên đường", limit: "Bạn đã lưu tối đa 20 địa chỉ. Hãy xóa bớt địa chỉ cũ trước khi thêm mới." },
  en: { edit: "Edit", save: "Save address", name: "Recipient full name", phone: "Phone number", province: "Province or city", ward: "Ward, commune or special zone", street: "House number and street", limit: "You can save up to 20 addresses. Delete an old one before adding another." },
})) {
  test(`the limit of the address book is told at the button (${locale})`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: "light", reducedMotion: "reduce" });
    const book = Array.from({ length: 20 }, (_, index) => savedAddress(index + 1));
    await openBook(page, locale as "vi" | "en", () => book, () => ({ status: 409, json: { detail: { code: "address_limit_reached" } } }));
    await expect(page.locator(".address-card")).toHaveCount(20);
    await page.getByLabel(words.name).fill("Nguyễn An");
    await page.getByLabel(words.phone).fill("0901234567");
    const province = page.getByRole("combobox", { name: words.province });
    await province.fill("ho chi minh");
    await province.press("Enter");
    const ward = page.getByRole("combobox", { name: words.ward });
    await ward.fill("sai gon");
    await page.getByRole("option", { name: "Phường Sài Gòn", exact: true }).click();
    await page.getByLabel(words.street).fill("21 Lê Lợi");
    const save = page.getByRole("button", { name: words.save });
    await save.click();

    const alert = page.getByRole("alert");
    await expect(alert).toHaveText(words.limit);
    await expect(alert).toBeInViewport({ ratio: 1 });
    await expect(save).toBeInViewport();
    await expect(page.getByLabel(words.street)).toHaveValue("21 Lê Lợi");
    expect((await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze()).violations).toEqual([]);
  });
}

test("the address book refuses the phone that checkout refuses, and an old one can be mended", async ({ page }) => {
  const book = [savedAddress(1, { phone: "abc" })];
  const sent: string[] = [];
  await openBook(page, "vi", () => book, (method, body) => {
    sent.push(`${method} ${body?.phone}`);
    return { status: 200, json: { ...book[0], ...body } };
  });
  await expect(page.locator(".address-card")).toContainText("abc");
  await page.getByRole("button", { name: "Sửa" }).click();
  const phone = page.getByLabel("Số điện thoại");
  await page.getByRole("button", { name: "Lưu thay đổi" }).click();
  await expect(phone).toBeFocused();
  await expect(phone).toHaveAccessibleDescription("Hãy nhập đúng một số điện thoại, ví dụ 0901234567. Số nước ngoài bắt đầu bằng dấu +.");
  expect(sent).toEqual([]);
  await phone.fill("0901 234 567");
  await page.getByRole("button", { name: "Lưu thay đổi" }).click();
  await expect(page.getByRole("status")).toHaveText("Đã cập nhật địa chỉ.");
  await expect(page.locator(".address-card")).toContainText("0901 234 567");
  expect(sent).toEqual(["PUT 0901 234 567"]);
});

for (const [locale, words] of Object.entries({
  vi: { remove: "Xóa", badge: "Mặc định", said: "Đã xóa địa chỉ, “2 Lê Lợi” giờ là địa chỉ mặc định.", plain: "Đã xóa địa chỉ khỏi sổ.", failed: "Không thể lưu địa chỉ. Hãy thử lại." },
  en: { remove: "Delete", badge: "Default", said: "Address removed, “2 Lê Lợi” is now your default address.", plain: "Address removed from your address book.", failed: "Could not save this address. Try again." },
})) {
  test(`deleting the default address names the new one (${locale})`, async ({ page }) => {
    let book = [savedAddress(1), savedAddress(2), savedAddress(3)];
    let broken = true;
    await openBook(page, locale as "vi" | "en", () => book, () => {
      if (broken) return { status: 500 };
      book = book.slice(1).map((item, index) => ({ ...item, is_default: index === 0 }));
      return { status: 204 };
    });
    const cards = page.locator(".address-card");
    const remove = async (card: number) => {
      await cards.nth(card).getByRole("button", { name: words.remove }).click();
      await page.getByRole("alertdialog").getByRole("button", { name: words.remove }).click();
    };
    await remove(0);
    await expect(cards.first().getByRole("alert")).toHaveText(words.failed);
    broken = false;
    await remove(0);
    const status = page.getByRole("status");
    await expect(status).toHaveText(words.said);
    await expect(status).toBeFocused();
    await expect(status).toBeInViewport();
    await expect(cards).toHaveCount(2);
    await expect(cards.first()).toContainText("2 Lê Lợi");
    await expect(cards.first()).toContainText(words.badge);
    // The default stays when another address goes.
    book = [book[1], book[0]];
    await page.reload();
    await remove(0);
    await expect(status).toHaveText(words.plain);
  });
}

for (const [locale, words] of Object.entries({
  vi: { edit: "Sửa", make: "Đặt làm mặc định", tick: "Đặt làm địa chỉ mặc định", save: "Lưu thay đổi", street: "Số nhà, tên đường", badge: "Mặc định", made: "Đã cập nhật địa chỉ mặc định.", saved: "Đã cập nhật địa chỉ." },
  en: { edit: "Edit", make: "Set as default", tick: "Set as default address", save: "Save changes", street: "House number and street", badge: "Default", made: "Default address updated.", saved: "Address updated." },
})) {
  test(`an open edit does not take back a new default (${locale})`, async ({ page }) => {
    let book = [savedAddress(1), savedAddress(2)];
    const sent: (boolean | undefined)[] = [];
    const change = (id: string, values: Partial<MockAddress>) => {
      if (values.is_default) book = book.map((item) => ({ ...item, is_default: false }));
      book = book.map((item) => item.id === id ? { ...item, ...values } : item);
      return book.find((item) => item.id === id)!;
    };
    await openBook(page, locale as "vi" | "en", () => book, () => ({ status: 500 }));
    await page.route("**/api/me/addresses/*", (route) => {
      const body = route.request().postDataJSON() as MockAddress;
      sent.push(body.is_default);
      return route.fulfill({ json: change(route.request().url().split("/").at(-1)!, body) });
    });
    await page.route("**/api/me/addresses/*/default", (route) =>
      route.fulfill({ json: change(route.request().url().split("/").at(-2)!, { is_default: true }) }));
    const card = (street: string) => page.locator(".address-card").filter({ hasText: street });
    const tick = page.getByRole("checkbox", { name: words.tick });
    const status = page.getByRole("status");
    const save = async (street: string) => {
      await page.getByLabel(words.street).fill(street);
      await page.getByRole("button", { name: words.save }).click();
      await expect(status).toHaveText(words.saved);
    };

    // The address in the form becomes the default, also after its box was ticked and unticked.
    await card("2 Lê Lợi").getByRole("button", { name: words.edit }).click();
    await tick.check();
    await tick.uncheck();
    await card("2 Lê Lợi").getByRole("button", { name: words.make }).click();
    await expect(status).toHaveText(words.made);
    await expect(tick).toBeChecked();
    await save("7 Hàng Bài");
    await expect(card("7 Hàng Bài").getByText(words.badge, { exact: true })).toBeVisible();

    // The address in the form was the default until another one became it.
    await card("7 Hàng Bài").getByRole("button", { name: words.edit }).click();
    await expect(tick).toBeChecked();
    await card("1 Lê Lợi").getByRole("button", { name: words.make }).click();
    await expect(status).toHaveText(words.made);
    await expect(tick).not.toBeChecked();
    await save("8 Hàng Bài");
    await expect(card("1 Lê Lợi").getByText(words.badge, { exact: true })).toBeVisible();
    expect(sent).toEqual([undefined, undefined]);

    // Unticked on purpose: no default is left.
    await card("1 Lê Lợi").getByRole("button", { name: words.edit }).click();
    await tick.uncheck();
    await save("9 Hàng Bài");
    await expect(page.locator(".address-badge")).toHaveCount(0);
    expect(sent).toEqual([undefined, undefined, false]);
  });
}
