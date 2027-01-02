import { expect, test } from "@playwright/test";

test.use({ reducedMotion: "reduce" });

test("opens from the menu, switches section by keyboard and changes language", async ({ page, isMobile }) => {
  await page.goto("/fit");
  if (isMobile) {
    await page.getByRole("button", { name: "Mở menu" }).click();
    await page.getByRole("menuitem", { name: "Bình chọn", exact: true }).click();
  } else {
    await page.getByRole("link", { name: "Bình chọn", exact: true }).click();
  }
  await expect(page.getByRole("heading", { name: "Bạn muốn Tori nhập gì?", level: 1 })).toBeVisible();
  await expect(page.getByRole("tab", { name: "Bình chọn", exact: true })).toHaveAttribute("aria-selected", "true");

  await page.getByRole("tab", { name: "Bình chọn", exact: true }).focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("tab", { name: "Xe của khách", exact: true })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("link", { name: "Đăng nhập tài khoản khách hàng để gửi xe của bạn" })).toBeVisible();
  await expect(page.getByRole("list", { name: "Danh sách bình chọn" })).toHaveCount(0);

  if (isMobile) await page.getByRole("button", { name: "Mở menu" }).click();
  await page.getByRole("combobox", { name: "Ngôn ngữ" }).selectOption("en");
  await expect(page.getByRole("heading", { name: "What should Tori stock?", level: 1 })).toBeVisible();
  await expect(page.getByRole("tab", { name: "Customer builds", exact: true })).toHaveAttribute("aria-selected", "true");
  await expect(page.getByRole("link", { name: "Sign in with a customer account to send your bike" })).toBeVisible();
});

test("a failed ballot can be retried and empty sections offer working exits", async ({ page }) => {
  let recovered = false;
  await page.route(/\/api\/launch\/items(?:\?|$)/, route => recovered
    ? route.fulfill({ json: [] }) : route.fulfill({ status: 503 }));
  await page.route("**/api/launch/builds?*", route => route.fulfill({ json: [] }));
  await page.goto("/launch");
  await expect(page.getByRole("alert")).toHaveText("Không tải được bình chọn");
  recovered = true;
  await page.getByRole("button", { name: "Thử lại" }).press("Enter");
  await expect(page.getByText("Chưa có sản phẩm để bình chọn")).toBeVisible();
  await page.getByRole("link", { name: "Xem xe của khách" }).press("Enter");
  await expect(page).toHaveURL("/launch?section=builds");
  await expect(page.getByRole("tab", { name: "Xe của khách" })).toHaveAttribute("aria-selected", "true");
  await expect(page.getByText("Chưa có xe được duyệt")).toBeVisible();
  await expect(page.getByRole("main").getByRole("link", { name: "Ráp thử", exact: true })).toHaveAttribute("href", "/bench");
});

test("a refused vote keeps the previous count", async ({ page }) => {
  await page.route("**/api/me/launch-votes", route => route.fulfill({ json: { verified: true, items: [] } }));
  await page.route("**/api/launch/items", route => route.fulfill({ json: [{
    id: "rain-cape", name_vi: "Áo mưa", name_en: "Rain cape", intro_vi: "Che cả giỏ xe.", intro_en: "Covers the basket.",
    votes: 3, goal: 10, state: "open", closes_at: "2099-01-02T12:00:00Z",
    photo_url: null, reason_vi: null, reason_en: null,
  }] }));
  await page.route("**/api/launch/items/rain-cape/vote", route => route.fulfill({ status: 403 }));
  await page.goto("/launch");
  const ballot = page.getByRole("list", { name: "Danh sách bình chọn" });
  const vote = ballot.getByRole("button", { name: "Bình chọn: Áo mưa" });
  await expect(vote).toBeEnabled();
  await vote.press("Enter");
  await expect(ballot.getByRole("alert")).toHaveText("Chưa lưu được. Hãy thử lại.");
  await expect(ballot).toContainText("3/10 phiếu");
  await expect(vote).toBeEnabled();
});

test("an admin opens an item, a buyer votes and takes it back, and the reason shows after closing", async ({ page, browser, baseURL }, info) => {
  const name = `Áo mưa ${info.project.name} ${info.repeatEachIndex}`;
  const headers = { Origin: baseURL! };
  const enter = (one: typeof page, email: string) => one.request.post("/api/auth/login", { headers, data: { email, password: "aftercare-fixture" } });
  expect((await enter(page, "delivery-admin@example.test")).status()).toBe(200);
  await page.goto("/admin/launch");
  // The form is open at once only while the list is empty.
  const create = page.getByRole("button", { name: "Tạo bản nháp" });
  await expect(create.or(page.getByLabel("Tên tiếng Việt"))).toBeVisible();
  if (await create.isVisible()) await create.click();
  await page.getByLabel("Tên tiếng Việt").fill(name);
  await page.getByLabel("Tên tiếng Anh").fill("Rain cape");
  await page.getByLabel("Giới thiệu tiếng Việt").fill("Che cả người và giỏ xe.");
  await page.getByLabel("Giới thiệu tiếng Anh").fill("Covers the rider and the basket.");
  await page.getByRole("button", { name: "Lưu bản nháp" }).click();
  const managed = page.locator(".directory").getByRole("listitem").filter({ hasText: name });
  await expect(managed.locator(".no-photo")).toHaveCount(0);
  await expect(managed).toContainText("Bản nháp");

  const buyer = await (await browser.newContext({ baseURL })).newPage();
  await buyer.goto("/launch");
  await expect(buyer.getByText(name)).toHaveCount(0);
  // A photo that is refused says so below its own field.
  await page.route("**/photo", (route) => route.fulfill({ status: 413, json: { detail: "Too large" } }));
  await managed.getByLabel(`Ảnh của ${name}`).setInputFiles({ name: "big.jpg", mimeType: "image/jpeg", buffer: Buffer.from("x") });
  await expect(managed.getByRole("alert")).toHaveText("Ảnh vượt quá 8 MB.");
  await page.getByRole("button", { name: `Mở bình chọn: ${name}` }).click();
  await expect(managed).toContainText("Bầu đến");

  await buyer.reload();
  await expect(buyer.getByRole("link", { name: "Đăng nhập tài khoản khách hàng để bầu" })).toBeVisible();
  await expect(buyer.getByRole("button", { name: `Bình chọn: ${name}` })).toBeDisabled();
  expect((await enter(buyer, `voter-${info.project.name}@example.test`)).status()).toBe(200);
  await buyer.reload();
  const card = buyer.getByRole("list", { name: "Danh sách bình chọn" }).getByRole("listitem").filter({ hasText: name });
  await expect(card.locator(".no-photo")).toHaveCount(0);
  await buyer.getByRole("button", { name: `Bình chọn: ${name}` }).press("Enter");
  await expect(card).toContainText("1/10 phiếu");
  await buyer.reload();
  await buyer.getByRole("button", { name: `Rút phiếu: ${name}` }).click();
  await expect(card).toContainText("0/10 phiếu");
  expect(await buyer.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(buyer.viewportSize()!.width);
  await buyer.screenshot({ path: info.outputPath("vote.png"), fullPage: true });

  // Closing cannot be taken back, so it asks first.
  await managed.getByRole("button", { name: "Đóng, Tori sẽ nhập" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Hủy" }).click();
  await expect(managed).toContainText("Bầu đến");
  await managed.getByText("Đóng vì không nhập được").click();
  await managed.getByLabel("Lý do tiếng Việt").fill("Nhà cung cấp ngừng bán.");
  await managed.getByLabel("Lý do tiếng Anh").fill("The supplier stopped selling it.");
  await managed.getByRole("button", { name: "Đóng mục" }).click();
  await expect(managed).toContainText("Tori không nhập được");
  await page.screenshot({ path: info.outputPath("manage.png"), fullPage: true });
  await buyer.reload();
  await expect(card).toContainText("Lý do: Nhà cung cấp ngừng bán.");
  await expect(card.getByRole("button")).toHaveCount(0);
  await buyer.context().close();
});

test("a buyer saves a setup and sends it, staff approve then refuse it, and the buyer removes it", async ({ page, browser, baseURL }, info) => {
  const name = `Xe đi chợ ${info.project.name} ${info.repeatEachIndex}`;
  const headers = { Origin: baseURL! };
  const enter = (one: typeof page, email: string) => one.request.post("/api/auth/login", { headers, data: { email, password: "aftercare-fixture" } });
  expect((await enter(page, `voter-${info.project.name}@example.test`)).status()).toBe(200);
  await page.goto("/launch?section=builds");
  await page.getByRole("combobox", { name: "Xe", exact: true }).selectOption({ index: 1 });
  await expect(page.getByRole("combobox", { name: "Cỡ và màu" })).toBeVisible();
  const extra = page.getByRole("combobox", { name: "Thêm phụ kiện" });
  await extra.selectOption({ index: 1 });
  await page.getByRole("button", { name: /^Bỏ: / }).press("Enter");
  await expect(extra).toBeFocused();
  await extra.selectOption({ index: 1 });
  await expect(page.getByRole("list", { name: "Phụ kiện đã chọn" }).getByRole("listitem")).toHaveCount(1);
  await page.getByRole("button", { name: "Lưu cấu hình" }).press("Enter");
  const said = page.locator("[role=status].notice");
  await expect(said).toHaveText("Đã lưu cấu hình.");
  await expect(said).toBeFocused();
  await page.getByLabel("Đặt tên cho xe").fill(name);
  await page.getByLabel("Mô tả").fill("Giỏ mây phía trước để chở đồ.\nYên da màu nâu.");
  const submittedSetup = await page.getByRole("combobox", { name: "Cấu hình", exact: true }).locator("option:checked").innerText();
  await page.screenshot({ path: info.outputPath("send.png"), fullPage: true });
  await page.getByRole("button", { name: "Gửi để duyệt" }).click();
  const mine = page.getByRole("list", { name: "Xe bạn đã gửi" }).getByRole("listitem").filter({ hasText: name });
  await expect(mine).toContainText("Chờ duyệt");
  await expect(mine).toContainText("Yên da màu nâu.");
  await expect(mine.getByText(`Cấu hình đã gửi: ${submittedSetup}`, { exact: true })).toBeVisible();
  await expect(page.getByText("Muốn gửi xe khác? Hãy lưu cấu hình mới bên dưới.")).toBeVisible();
  await expect(page.getByText("Lưu một cấu hình trước, rồi bạn gửi được ở đây.")).toHaveCount(0);
  await page.screenshot({ path: info.outputPath("submitted-build.png") });
  await expect(said).toHaveText("Đã gửi xe. Nhân viên đọc trước khi xe được hiện.");
  await expect(said).toBeFocused();

  const visitor = await (await browser.newContext({ baseURL })).newPage();
  const shown = visitor.getByRole("list", { name: "Xe của khách" }).locator(":scope > li").filter({ hasText: name });
  await visitor.goto("/launch?section=builds");
  await expect(visitor.getByRole("heading", { name: "Bạn muốn Tori nhập gì?" })).toBeVisible();
  await expect(visitor.getByRole("status").filter({ hasText: "Đang tải" })).toHaveCount(0);
  await expect(shown).toHaveCount(0);
  await expect(visitor.getByRole("link", { name: "Đăng nhập tài khoản khách hàng để gửi xe của bạn" })).toBeVisible();
  await expect(visitor.getByRole("list", { name: "Xe bạn đã gửi" })).toHaveCount(0);

  const staff = await (await browser.newContext({ baseURL })).newPage();
  expect((await enter(staff, "aftercare-staff@example.test")).status()).toBe(200);
  await staff.goto("/admin/builds");
  const waiting = staff.getByRole("list", { name: "Xe khách gửi" }).locator(":scope > li").filter({ hasText: name });
  await expect(waiting).toContainText("Chờ duyệt");
  await staff.screenshot({ path: info.outputPath("review.png"), fullPage: true });
  const old = await staff.context().newPage();  // Loaded before the decision, used after it.
  await old.goto("/admin/builds");
  const stale = old.getByRole("list", { name: "Xe khách gửi" }).locator(":scope > li").filter({ hasText: name });
  await expect(stale).toContainText("Chờ duyệt");
  await waiting.getByRole("button", { name: `Duyệt: ${name}` }).click();
  await expect(waiting).toContainText("Đang hiện");
  await stale.getByRole("button", { name: `Duyệt: ${name}` }).click();
  await expect(stale.getByRole("alert")).toHaveText("Chưa lưu được. Nhân viên khác vừa duyệt hoặc từ chối xe này, hãy tải lại trang.");

  await visitor.reload();
  await expect(shown).toContainText("Giỏ mây phía trước");
  await expect(shown).not.toContainText("example.test");
  expect(await shown.innerText()).toContain("chở đồ.\nYên da");  // The line break of the customer.
  expect(await visitor.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(visitor.viewportSize()!.width);
  await visitor.screenshot({ path: info.outputPath("builds.png"), fullPage: true });
  await expect(shown.getByRole("link")).toHaveCount(2);
  for (const link of await shown.getByRole("link").all()) {
    expect((await visitor.request.get(`/api/products/${(await link.getAttribute("href"))!.split("/").pop()}`)).status()).toBe(200);
  }
  await shown.getByRole("link").first().click();
  await expect(visitor).toHaveURL(/\/bikes\//);
  await expect(visitor.getByRole("heading", { level: 1 })).toBeVisible();

  await waiting.getByText("Từ chối", { exact: true }).click();
  await waiting.getByLabel("Lý do").fill("Mô tả có số nhà.");
  await waiting.getByRole("button", { name: "Từ chối xe" }).click();
  await expect(waiting).toContainText("Không được duyệt");
  await page.reload();
  await expect(mine).toContainText("Lý do: Mô tả có số nhà.");
  await expect(mine).toContainText("Gỡ xe này rồi gửi lại cấu hình với nội dung mới.");
  await page.getByRole("button", { name: `Gỡ xe ${name}` }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Hủy" }).click();
  await expect(mine).toHaveCount(1);
  await page.getByRole("button", { name: `Gỡ xe ${name}` }).press("Enter");
  await page.getByRole("alertdialog").getByRole("button", { name: "Gỡ xe" }).press("Enter");
  await expect(mine).toHaveCount(0);
  await expect(said).toHaveText("Đã gỡ xe.");
  await expect(said).toBeFocused();
  await visitor.context().close();
  await staff.context().close();
});

test("a slow answer never changes the chosen bike, and a saved setup says what it left out", async ({ page, baseURL }, info) => {
  const login = { headers: { Origin: baseURL! }, data: { email: `voter-${info.project.name}@example.test`, password: "aftercare-fixture" } };
  expect((await page.request.post("/api/auth/login", login)).status()).toBe(200);
  await page.goto("/launch?section=builds");
  const choice = page.getByRole("combobox", { name: "Xe", exact: true });
  await expect(choice.getByRole("option").nth(2)).toBeAttached();
  const [first, second] = await choice.getByRole("option").evaluateAll((all) => all.slice(1, 3).map((one) => (one as HTMLOptionElement).value));
  const late = Promise.withResolvers<void>();
  await page.route(`**/api/bikes/${first}?*`, async (route) => { await late.promise; await route.continue().catch(() => {}); });
  await choice.selectOption(first!);
  await choice.selectOption(second!);
  const sizes = page.getByRole("combobox", { name: "Cỡ và màu" });
  await expect(sizes).toBeVisible();
  const shown = await sizes.innerText();
  late.resolve();
  await page.waitForTimeout(500);
  expect(await sizes.innerText()).toBe(shown);

  const extra = page.getByRole("combobox", { name: "Thêm phụ kiện" });
  const name = (await extra.getByRole("option").nth(1).innerText()).trim();
  const slug = await extra.getByRole("option").nth(1).getAttribute("value");
  await page.route(`**/api/products/${slug}?*`, async (route) => {
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...await response.json(), variants: [] } });
  });
  await extra.selectOption(slug!);
  const saving = page.waitForRequest((request) => request.url().endsWith("/api/setups"));
  await page.getByRole("button", { name: "Lưu cấu hình" }).click();
  const { items } = (await saving).postDataJSON() as { items: { sku: string }[] };
  const bike = await (await page.request.get(`/api/bikes/${second}?locale=vi`)).json() as { variants: { sku: string }[] };
  expect(items).toHaveLength(1);
  expect(bike.variants.map(({ sku }) => sku)).toContain(items[0]!.sku);
  await expect(page.getByRole("status").filter({ hasText: "Đã lưu cấu hình." })).toContainText(name);
  await expect(choice).toHaveValue("");
  await expect(page.getByRole("button", { name: "Lưu cấu hình" })).toBeDisabled();
});

test("a failed removal says so beside its own bike, and an ended session leads to the sign-in", async ({ page }) => {
  const parts = [{ slug: "one", on_sale: false, name_vi: "Xe thử", name_en: "Test bike", poster: null, options: {} }];
  const build = (id: string, name: string) => ({ id, name, body: "Mô tả", author: null, parts, state: "pending", reason: null, created_at: "2026-12-26T00:00:00Z" });
  const mine = { verified: true, setups: [{ id: "s", created_at: "2026-12-26T00:00:00Z", parts }], builds: [build("a", "Xe một"), build("b", "Xe hai")] };
  await page.route("**/api/me/launch-builds?*", (route) => route.fulfill({ json: mine }));
  await page.route("**/api/launch/builds/b", (route) => route.fulfill({ status: 500, json: {} }));
  await page.goto("/launch?section=builds");
  const sent = page.getByRole("list", { name: "Xe bạn đã gửi" }).getByRole("listitem");
  await page.getByRole("button", { name: "Gỡ xe Xe hai" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Gỡ xe" }).click();
  await expect(sent.filter({ hasText: "Xe hai" }).getByRole("alert")).toHaveText("Chưa gỡ được. Hãy thử lại.");
  await expect(sent.filter({ hasText: "Xe hai" }).getByRole("alert")).toBeFocused();
  await expect(page.getByRole("alert")).toHaveCount(1);

  await page.route("**/api/launch/builds", (route) => route.fulfill({ status: 401, json: { detail: { code: "session_required" } } }));
  await page.getByLabel("Đặt tên cho xe").fill("Xe ba");
  await page.getByLabel("Mô tả").fill("Giữ lại chữ này.");
  await page.getByRole("button", { name: "Gửi để duyệt" }).click();
  await expect(page.getByText("Phiên đăng nhập đã hết. Hãy đăng nhập lại.")).toBeVisible();
  await expect(page.getByLabel("Mô tả")).toHaveValue("Giữ lại chữ này.");

  await page.route("**/api/me/launch-builds?*", (route) => route.fulfill({ status: 401, json: { detail: { code: "session_required" } } }));
  await page.reload();
  await expect(page.getByRole("link", { name: "Đăng nhập tài khoản khách hàng để gửi xe của bạn" })).toBeVisible();
});

test("two setups of one bike differ by size and colour, and the page says why it does not send", async ({ page }) => {
  const setup = (id: string, finish: string) => ({ id, created_at: "2026-12-26T00:00:00Z", parts: [{ slug: "c-line", on_sale: true, name_vi: "Brompton C Line", name_en: "Brompton C Line", poster: null, options: { size: "Mid handlebar", finish } }] });
  const mine = { verified: true, setups: [setup("a", "Matt Black"), setup("b", "Racing Green")], builds: [] };
  await page.route("**/api/me/launch-builds?*", (route) => route.fulfill({ json: mine }));
  await page.route("**/api/launch/builds", (route) => route.fulfill({ status: 429, json: { detail: { code: "send_limit" } } }));
  await page.goto("/launch?section=builds");
  await expect(page.getByRole("combobox", { name: "Cấu hình" }).getByRole("option")).toHaveText(["Brompton C Line · Tay lái Vừa, Matt Black", "Brompton C Line · Tay lái Vừa, Racing Green"]);
  await page.getByLabel("Đặt tên cho xe").fill("Xe ba");
  await page.getByLabel("Mô tả").fill("Giữ lại chữ này.");
  await page.getByRole("button", { name: "Gửi để duyệt" }).click();
  await expect(page.getByRole("alert")).toHaveText("Bạn đã gửi 20 lần trong nửa giờ. Hãy đợi một lúc rồi gửi lại.");

  mine.verified = false;
  await page.reload();
  await expect(page.getByText("Bạn cần xác minh email trước khi gửi xe.")).toBeVisible();
  await expect(page.getByRole("link", { name: "Nhận thư đặt lại mật khẩu để xác minh" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Gửi để duyệt" })).toBeDisabled();
});
