import { expect, test, type Browser, type Page } from "@playwright/test";

const password = "aftercare-fixture";

async function signIn(page: Page, email: string) {
  await page.goto("/");
  const login = await page.request.post("/api/auth/login", { headers: { origin: new URL(page.url()).origin }, data: { email, password } });
  expect(login.ok(), await login.text()).toBe(true);
}

async function customer(browser: Browser, page: Page) {
  const own = await browser.newContext({ baseURL: new URL(page.url()).origin, viewport: page.viewportSize(), reducedMotion: "reduce" });
  const shop = await own.newPage();
  await signIn(shop, `cash-${test.info().project.name}@example.test`);
  return shop;
}

/** The page as it is now in both themes, and nothing that needs scrolling sideways. */
async function shot(page: Page, name: string) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), name).toBe(true);
  for (const colorScheme of ["dark", "light"] as const) {
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    await expect(page.locator("html")).toHaveAttribute("data-theme", colorScheme);
    await page.screenshot({ path: test.info().outputPath(`${name}-${colorScheme}.png`), fullPage: true });
  }
}


/** A draft without SKUs, made straight through the API. */
async function draft(page: Page) {
  const headers = { origin: new URL(page.url()).origin };
  const slug = `p-${crypto.randomUUID()}`;
  const made = await page.request.post("/api/admin/products", { headers, data: { slug, kind: "accessory", category: "front-light", vi: { name: "Đèn thử", description: "" }, en: { name: "Test light", description: "" } } });
  expect(made.status(), await made.text()).toBe(201);
  return { slug, headers, path: `/api/admin/products/${slug}/skus` };
}

for (const [locale, name, group, category, address, save, missing, descriptions] of [
  ["vi", "Tên", "Nhóm sản phẩm", "Danh mục", "Địa chỉ trang", "Lưu bản nháp", "Nhập tên tiếng Anh.", "Mô tả (không bắt buộc)"],
  ["en", "Name", "Product group", "Category", "Page address", "Save draft", "Enter the English name.", "Descriptions (optional)"],
] as const) test(`the product draft keeps both names together and refuses a missing translation in ${locale}`, async ({ page }) => {
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  await signIn(page, "delivery-admin@example.test");
  const longTag = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789";
  await page.route("**/api/admin/tags", (route) => route.fulfill({ json: [
    { code: "long-tag", name_vi: longTag, name_en: longTag, retired: false, revision: 1, product_count: 0 },
  ] }));
  let writes = 0;
  page.on("request", (request) => {
    if (request.method() === "POST" && new URL(request.url()).pathname === "/api/admin/products") writes++;
  });
  await page.goto("/admin/products/new");
  const viName = page.getByRole("group", { name: "Tiếng Việt" }).getByLabel(name, { exact: true });
  const enName = page.getByRole("group", { name: "English" }).getByLabel(name, { exact: true });
  const optional = page.locator("summary").filter({ hasText: descriptions });
  const vietnameseDescription = page.locator('textarea[name="vi-description"]');
  const submit = page.getByRole("button", { name: save });
  await expect(vietnameseDescription).toBeHidden();
  await optional.focus();
  await page.keyboard.press("Enter");
  await expect(vietnameseDescription).toBeVisible();
  await vietnameseDescription.fill("Đèn nhỏ.");
  await optional.press("Enter");
  await expect(vietnameseDescription).toBeHidden();
  await page.getByRole("combobox", { name: group, exact: true }).selectOption("accessory");
  await page.getByRole("combobox", { name: category, exact: true }).selectOption("front-light");
  await viName.fill("Đèn trước");
  await enName.fill("   ");
  await submit.press("Enter");
  await expect(enName).toBeFocused();
  await expect(enName).toHaveAccessibleDescription(missing);
  await expect(viName).toHaveValue("Đèn trước");
  await expect(page.getByLabel(address)).toHaveValue("den-truoc");
  expect(writes).toBe(0);

  await expect(page.getByRole("checkbox", { name: longTag })).toBeVisible();
  await page.setViewportSize({ width: 768, height: 900 });
  await page.emulateMedia({ reducedMotion: "reduce", colorScheme: "dark" });
  await page.addStyleTag({ content: "html { font-size: 200% !important; }" });
  await expect(submit).toBeVisible();
  const layout = await submit.locator("xpath=ancestor::form").evaluate((form) => ({
    internalOverflow: form.scrollWidth - form.clientWidth,
    right: form.getBoundingClientRect().right,
  }));
  expect(layout.internalOverflow).toBeLessThanOrEqual(1);
  expect(layout.right).toBeLessThanOrEqual(768);
});

test("a product draft can retry a category read", async ({ page }) => {
  await signIn(page, "delivery-admin@example.test");
  await page.route("**/api/admin/categories?v=0", (route) => route.fulfill({ status: 503 }));
  await page.goto("/admin/products/new");
  await expect(page.getByRole("alert")).toContainText("Không tải được danh mục.");
  await expect(page.getByRole("button", { name: "Lưu bản nháp" })).toHaveCount(0);
  await page.getByRole("button", { name: "Thử lại" }).click();
  await page.getByLabel("Nhóm sản phẩm").selectOption("accessory");
  await page.getByLabel("Danh mục").selectOption("front-light");
});

test("staff cannot open or create a private product draft", async ({ page }) => {
  await signIn(page, "aftercare-staff@example.test");
  await page.goto("/admin/products/new");
  await expect(page.getByRole("heading", { name: "Bạn không có quyền truy cập" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Lưu bản nháp" })).toHaveCount(0);
  const response = await page.request.post("/api/admin/products", {
    headers: { origin: new URL(page.url()).origin },
    data: { slug: "refused-draft", kind: "accessory", category: "front-light", vi: { name: "Đèn", description: "" }, en: { name: "Light", description: "" } },
  });
  expect(response.status()).toBe(403);
});

test("a product goes from a draft to an order, a new price and the archive", async ({ page, browser, isMobile }) => {
  test.setTimeout(120_000);
  const tag = `${isMobile ? "phone" : "desk"}-${Date.now()}`;
  const name = `Đèn trước ${tag}`;
  const slug = `den-truoc-${tag}`;
  const sku = `DEN-${tag}`.toUpperCase();
  await page.emulateMedia({ reducedMotion: "reduce" });
  await signIn(page, "delivery-admin@example.test");
  const headers = { origin: new URL(page.url()).origin };
  const brand = await page.request.post("/api/admin/brands", { headers, data: { code: `b-${tag}`, name: `Tori Test ${tag}` } });
  expect(brand.status(), await brand.text()).toBe(201);
  const label = await page.request.post("/api/admin/tags", { headers, data: { code: `t-${tag}`, name_vi: `Đi đêm ${tag}`, name_en: `Night ${tag}` } });
  expect(label.status(), await label.text()).toBe(201);

  await page.goto("/admin/products");
  await page.getByRole("link", { name: "Thêm sản phẩm" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Thêm sản phẩm" })).toBeVisible();
  await page.getByRole("group", { name: "Tiếng Việt" }).getByLabel("Tên").fill(name);
  await expect(page.getByLabel("Địa chỉ trang")).toHaveValue(slug);
  await page.getByRole("group", { name: "English" }).getByLabel("Tên").fill(`Front light ${tag}`);
  await page.getByLabel("Nhóm sản phẩm").selectOption({ label: "Phụ kiện" });
  await expect(page.getByLabel("Danh mục").locator('option[value="adult"]')).toHaveCount(0);
  await page.getByLabel("Danh mục").selectOption("front-light");
  await page.getByLabel("Nhóm sản phẩm").selectOption("bike");
  await expect(page.getByLabel("Danh mục")).toHaveValue("");
  await page.getByLabel("Nhóm sản phẩm").selectOption("accessory");
  await page.getByLabel("Danh mục").selectOption("front-light");
  await page.getByLabel("Thương hiệu").selectOption({ label: `Tori Test ${tag}` });
  await page.getByLabel(`Đi đêm ${tag}`).check();
  await shot(page, "new");
  await page.getByRole("button", { name: "Lưu bản nháp" }).click();

  // What is missing is named and leads to its place; there is no way to publish yet.
  await expect(page).toHaveURL(`/admin/products/${slug}`);
  await expect(page.getByLabel("Thương hiệu")).toHaveValue(`b-${tag}`);
  await expect(page.getByLabel(`Đi đêm ${tag}`)).toBeChecked();
  const sale = page.getByRole("region", { name: "Đăng bán" });
  await expect(sale.getByText("Bản nháp: khách chưa thấy sản phẩm này.")).toBeVisible();
  await expect(sale.getByRole("button", { name: "Đăng bán" })).toHaveCount(0);
  await expect(sale.getByRole("link", { name: "Thêm ảnh" })).toHaveAttribute("href", `/admin/products/${slug}/photos`);
  await shot(page, "draft");
  await sale.getByRole("link", { name: "Thêm mã hàng" }).click();
  await expect(page).toHaveURL(/#sku-new$/);
  const skus = page.getByRole("region", { name: "Mã hàng và giá" });
  await skus.getByLabel("Mã hàng", { exact: true }).fill(sku.toLowerCase());
  await skus.getByLabel("Màu").fill("Titan");
  await skus.getByLabel("Giá (₫)").fill("500k");
  await expect(skus.getByText(/= 500\.000\s₫/)).toBeVisible();
  await skus.getByLabel("Khối lượng (gam)").fill("250");
  await skus.getByRole("button", { name: "Thêm mã hàng" }).click();
  await expect(skus.getByRole("strong").filter({ hasText: sku })).toBeVisible();

  // Without a photo it can be published, after an honest question. What was typed in the page form goes with it.
  await page.getByRole("group", { name: "Tiếng Việt" }).getByLabel("Mô tả").fill("Sáng 200 lumen.");
  await sale.getByRole("button", { name: "Đăng bán" }).click();
  const question = page.getByRole("alertdialog", { name: "Đăng bán khi chưa có ảnh?" });
  await shot(page, "no-photo");
  await question.getByRole("button", { name: "Chưa đăng" }).click();
  await expect(sale.getByRole("alert")).toHaveText("Chưa đăng bán: sản phẩm chưa có ảnh.");
  await sale.getByRole("button", { name: "Đăng bán" }).click();
  await question.getByRole("button", { name: "Đăng, ghi chưa có ảnh" }).click();
  const live = page.getByRole("region", { name: "Đang bán" });
  await expect(live.getByText("Chưa có ảnh. Trang của khách cũng ghi như vậy.")).toBeVisible();
  await expect(page.getByRole("group", { name: "Tiếng Việt" }).getByLabel("Mô tả")).toHaveValue("Sáng 200 lumen.");

  await live.getByRole("link", { name: "Nhập kho" }).click();
  await page.getByLabel("Cửa hàng").selectOption({ label: "Thành phố Hồ Chí Minh" });
  await page.getByRole("button", { name: "Nhập lô mới" }).click();
  const receive = page.locator("form").filter({ has: page.getByLabel("Lô hàng") });
  await receive.getByLabel("SKU").fill(sku);
  await receive.getByLabel("Lô hàng").fill("L1");
  await receive.getByLabel("Thay đổi số lượng").fill("5");
  await receive.getByLabel("Lý do").fill("Nhập lần đầu");
  await receive.getByRole("button", { name: "Ghi nhận" }).click();
  await expect(receive.getByLabel("Lô hàng")).toBeEnabled();

  const shop = await customer(browser, page);
  await shop.goto(`/gear/${slug}`);
  await expect(shop.getByRole("heading", { level: 1, name })).toBeVisible();
  await expect(shop.getByText("Chưa có ảnh").first()).toBeVisible();
  await shot(shop, "shop");
  await shop.getByRole("button", { name: /^Thêm vào giỏ/ }).first().click();
  await expect(shop.getByText("Đã thêm vào giỏ hàng.")).toBeVisible();
  await shop.goto("/checkout");
  await shop.getByRole("textbox", { name: "Họ và tên" }).fill("Price Buyer");
  await shop.getByRole("textbox", { name: "Email" }).fill("price-buyer@example.test");
  await shop.getByRole("textbox", { name: "Điện thoại" }).fill(isMobile ? "0900000071" : "0900000072");
  await shop.getByRole("button", { name: "Tiếp tục", exact: true }).click();
  await shop.getByRole("combobox", { name: "Cửa hàng", exact: true }).selectOption({ label: "Thành phố Hồ Chí Minh" });
  await shop.getByRole("button", { name: "Kiểm tra đơn", exact: true }).click();
  await shop.getByRole("combobox", { name: "Giờ nhận hàng" }).selectOption({ index: 1 });
  await shop.getByRole("button", { name: "Kiểm tra đơn", exact: true }).click();
  const cash = shop.getByRole("radio", { name: /Trả tiền mặt tại quầy khi nhận hàng/ });
  await cash.focus();
  await shop.keyboard.press("Space");
  await expect(cash).toBeChecked();
  await shop.getByRole("button", { name: "Đặt hàng, trả tiền khi nhận" }).click();
  await expect(shop).toHaveURL(/\/orders\/[^/]+\/result$/);
  const order = `/api/orders/${new URL(shop.url()).pathname.split("/")[2]}`;
  const { total_minor, lines } = await (await shop.request.get(order)).json();
  expect(total_minor).toBe(500_000);

  // Sold: the code is locked with its reason, the price is not, and a big step is asked about.
  await page.goto(`/admin/products/${slug}`);
  await skus.getByRole("button", { name: `Sửa ${sku}` }).click();
  const edit = page.getByRole("form", { name: `Sửa ${sku}` });
  await expect(edit.getByLabel("Mã hàng", { exact: true })).toHaveJSProperty("readOnly", true);
  await expect(edit.getByText(/đã khóa vì mã hàng này đã bán/)).toBeVisible();
  await edit.getByLabel("Giá (₫)").fill("1,5tr");
  await edit.getByLabel("Giá (₫)").press("Enter");
  const big = page.getByRole("alertdialog", { name: `Đổi giá ${sku}?` });
  await expect(big).toContainText(/Giá cũ: 500\.000\s₫/);
  await expect(big).toContainText(/Giá mới: 1\.500\.000\s₫/);
  await shot(page, "big-change");
  await big.getByRole("button", { name: "Sửa lại giá" }).click();
  await expect(edit.getByLabel("Giá (₫)")).toHaveValue("1,5tr");
  await shot(page, "edit");
  await edit.getByRole("button", { name: "Lưu" }).click();
  await big.getByRole("button", { name: "Đổi giá" }).click();
  await expect(edit).toHaveCount(0);
  await expect(skus.getByText(/1\.500\.000\s₫/)).toBeVisible();
  await expect(skus.getByRole("button", { name: `Sửa ${sku}` })).toBeFocused();

  const after = await (await shop.request.get(order)).json();
  expect([after.total_minor, after.lines]).toEqual([total_minor, lines]);
  await shop.goto(`/gear/${slug}`);
  await expect(shop.getByText(/1\.500\.000\s₫/).first()).toBeVisible();

  await page.getByLabel("Trạng thái").selectOption({ label: "Đã lưu trữ" });
  await page.getByRole("button", { name: "Lưu thay đổi" }).click();
  await expect(page.getByText("Đã lưu trữ: khách không còn thấy sản phẩm này. Đơn cũ giữ nguyên.")).toBeVisible();
  await shot(page, "archived");
  expect((await shop.request.get(`/api/products/${slug}`)).status()).toBe(404);
  await shop.goto(`/gear/${slug}`);
  await expect(shop.getByRole("heading", { level: 1, name })).toHaveCount(0);
  expect((await shop.request.get(order)).status()).toBe(200);
  await page.goto(`/admin/products?`);
  await page.getByLabel("Tìm theo tên hoặc mã").fill(slug);
  await expect(page.getByRole("link", { name: new RegExp(name) })).toContainText("Đã lưu trữ");
  await shop.context().close();
});

test("mistakes are shown beside their field and nobody overwrites a colleague unseen", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await signIn(page, "delivery-admin@example.test");
  const { slug, headers, path } = await draft(page);
  await page.goto(`/admin/products/${slug}`);
  const skus = page.getByRole("region", { name: "Mã hàng và giá" });
  const code = `T-${crypto.randomUUID()}`.toUpperCase();

  await skus.getByLabel("Mã hàng", { exact: true }).fill(code);
  await skus.getByLabel("Giá (₫)").fill("1 tỷ rưỡi");
  await skus.getByLabel("Giá (₫)").press("Enter");
  await expect(skus.getByLabel("Giá (₫)")).toBeFocused();
  await expect(skus.getByLabel("Giá (₫)")).toHaveAccessibleDescription(/Không đọc được giá này/);
  await shot(page, "wrong-price");
  await skus.getByLabel("Giá (₫)").fill("200k");
  await skus.getByLabel("Giá (₫)").press("Enter");
  await expect(skus.getByRole("strong").filter({ hasText: code })).toBeVisible();
  await skus.getByLabel("Mã hàng", { exact: true }).fill(code);
  await skus.getByLabel("Cỡ").fill("M");
  await skus.getByRole("button", { name: "Thêm mã hàng" }).click();
  await expect(skus.getByLabel("Mã hàng", { exact: true })).toHaveAccessibleDescription("Mã này đã có mã hàng khác dùng.");
  await expect(skus.getByLabel("Mã hàng", { exact: true })).toBeFocused();

  // A colleague saves the colour and the price while this form is open.
  await skus.getByRole("button", { name: `Sửa ${code}` }).click();
  const edit = page.getByRole("form", { name: `Sửa ${code}` });
  await edit.getByLabel("Giá (₫)").fill("260k");
  const [row] = (await (await page.request.get(path)).json()).skus;
  const other = await page.request.patch(`${path}/${row.id}`, { headers, data: { revision: row.revision, price_vnd: 250_000, colour: "Bronze" } });
  expect(other.status(), await other.text()).toBe(200);
  await edit.getByRole("button", { name: "Lưu" }).click();
  await expect(edit.getByRole("alert")).toContainText("Người khác vừa lưu mã hàng này trước bạn. Đang lưu là: Màu: Bronze, Giá (₫): 250.000.");
  await expect(edit.getByLabel("Giá (₫)")).toHaveValue("260k");
  await expect(edit.getByLabel("Màu")).toHaveValue("Bronze");
  await shot(page, "conflict");
  await edit.getByRole("button", { name: "Lưu" }).click();
  await expect(edit).toHaveCount(0);
  expect((await (await page.request.get(path)).json()).skus[0]).toMatchObject({ price_vnd: 260_000, colour: "Bronze" });

  await skus.getByRole("button", { name: `Lưu trữ ${code}`, exact: true }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Lưu trữ" }).click();
  await expect(skus.getByText("Đã lưu trữ", { exact: false }).first()).toBeVisible();
  await expect(page.getByRole("region", { name: "Đăng bán" }).getByRole("link", { name: "Nhập giá" })).toBeVisible();
  await skus.getByRole("button", { name: `Bán lại ${code}` }).click();
  await expect(skus.getByRole("button", { name: `Lưu trữ ${code}`, exact: true })).toBeVisible();

  // An address that is in use, also the one of the form itself.
  await page.goto("/admin/products/new");
  for (const language of ["Tiếng Việt", "English"]) await page.getByRole("group", { name: language }).getByLabel("Tên").fill("Đèn");
  await page.getByLabel("Nhóm sản phẩm").selectOption("accessory");
  await expect(page.getByLabel("Danh mục").locator('option[value="adult"]')).toHaveCount(0);
  await page.getByLabel("Danh mục").selectOption("front-light");
  await page.getByLabel("Nhóm sản phẩm").selectOption("bike");
  await expect(page.getByLabel("Danh mục")).toHaveValue("");
  await page.getByLabel("Danh mục").selectOption("city");
  await page.getByLabel("Địa chỉ trang").fill(slug);
  await page.getByRole("button", { name: "Lưu bản nháp" }).click();
  await expect(page.getByLabel("Địa chỉ trang")).toBeFocused();
  await expect(page.getByLabel("Địa chỉ trang")).toHaveAccessibleDescription(/Địa chỉ này đã có sản phẩm khác dùng/);
});

for (const [locale, field, save, words] of [
  ["vi", "Thương hiệu", "Lưu thay đổi", (name: string) => `Thương hiệu ${name} vừa ngừng dùng. Hãy chọn thương hiệu khác.`],
  ["en", "Brand", "Save changes", (name: string) => `The brand ${name} was just retired. Choose another one.`],
] as const) test(`the edit form names a brand that was retired while it was open, in ${locale}`, async ({ page }) => {
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  await signIn(page, "delivery-admin@example.test");
  const { slug, headers } = await draft(page);
  const code = `b-${crypto.randomUUID()}`;
  const name = `Tori ${code.slice(2, 10)}`;
  const made = await page.request.post("/api/admin/brands", { headers, data: { code, name } });
  expect(made.status(), await made.text()).toBe(201);
  await page.goto(`/admin/products/${slug}`);
  const brand = page.getByLabel(field);
  await brand.selectOption({ label: name });
  const retired = await page.request.post(`/api/admin/brands/${code}/retire`, { headers });
  expect(retired.ok(), await retired.text()).toBe(true);
  const button = page.getByRole("button", { name: save });
  await button.click();
  await expect(page.locator("#product-details").getByRole("alert")).toHaveText(words(name));
  // Nothing else is lost: another choice can be saved at once.
  await brand.selectOption("");
  await button.click();
  await expect(page.locator("#product-details").getByRole("status")).toBeVisible();
});


test("shows saved product copy after a stale edit and keeps typed changes", async ({ page }) => {
  await signIn(page, "delivery-admin@example.test");
  const { slug, headers } = await draft(page);
  const path = `/api/admin/products/${slug}`;
  await page.goto(`/admin/products/${slug}`);
  const vi = page.getByRole("group", { name: "Tiếng Việt" }).getByLabel("Mô tả");
  const en = page.getByRole("group", { name: "English" }).getByLabel("Mô tả");
  await vi.fill("Mô tả đang gõ");
  const saved = await (await page.request.get(path)).json();
  const changed = await page.request.patch(path, { headers, data: {
    revision: saved.revision, vi: saved.translations.vi,
    en: { ...saved.translations.en, description: "Saved in the other tab" },
  } });
  expect(changed.status(), await changed.text()).toBe(200);
  await page.getByRole("button", { name: "Lưu thay đổi" }).click();
  await expect(vi).toHaveValue("Mô tả đang gõ");
  await expect(page.getByText("Saved in the other tab", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Dùng bản mới và giữ phần tôi sửa" }).click();
  await expect(vi).toHaveValue("Mô tả đang gõ");
  await expect(en).toHaveValue("Saved in the other tab");
  await page.getByRole("button", { name: "Lưu thay đổi" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Đã lưu." })).toBeVisible();
});
