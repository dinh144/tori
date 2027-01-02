import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import type { Browser, Page } from "@playwright/test";
import { underBirdToTheEnd } from "./under-bird";

const password = "aftercare-fixture";
const origin = (page: Page) => ({ Origin: new URL(page.url()).origin });

async function signIn(page: Page, email: string) {
  await page.goto("/");
  const login = await page.request.post("/api/auth/login", { headers: origin(page), data: { email, password } });
  expect(login.ok(), await login.text()).toBe(true);
}

async function accessible(page: Page, name: string) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  await page.screenshot({ path: test.info().outputPath(`${name}.png`), fullPage: true });
}

/** The language choice is in the menu on a phone. */
async function inEnglish(page: Page, isMobile: boolean) {
  const language = page.getByRole("combobox", { name: /^(Ngôn ngữ|Language)$/ });
  if (isMobile) await page.getByRole("button", { name: "Mở menu" }).click();
  await language.selectOption({ label: "English · USD" });
  if (!isMobile) return;
  await page.keyboard.press("Escape");
  await expect(language).toBeHidden();
}

/** A signed-in colleague in a browser of their own. */
const desk = async (browser: Browser, page: Page, email: string) => {
  const own = await browser.newContext({ baseURL: new URL(page.url()).origin, viewport: page.viewportSize(), colorScheme: test.info().project.name === "phone" ? "dark" : "light", reducedMotion: "reduce" });
  const screen = await own.newPage();
  await signIn(screen, email);
  return screen;
};

/** Up to the review step with a sensor of the Ho Chi Minh City store, collected at the counter. */
async function review(page: Page, sku = "TORI-WAHOO-RPM-CADENCE-SENSOR-1", delivered = false) {
  const cart = await (await page.request.get("/api/cart")).json();
  const line = await page.request.put(`/api/cart/lines/${sku}`, {
    headers: origin(page), data: { checkout_id: cart.checkout_id, revision: cart.revision, quantity: 1 },
  });
  expect(line.ok(), await line.text()).toBe(true);
  await page.goto("/checkout");
  await page.getByRole("textbox", { name: "Họ và tên" }).fill("Cash Buyer");
  await page.getByRole("textbox", { name: "Email" }).fill("cash-buyer@example.test");
  await page.getByRole("textbox", { name: "Điện thoại" }).fill(`09000000${delivered ? 3 : 2}${test.info().project.name === "phone" ? 1 : 2}`);
  await page.getByRole("button", { name: "Tiếp tục", exact: true }).click();
  if (delivered) {
    await page.getByRole("combobox", { name: "Cách nhận hàng" }).selectOption("delivery");
    const province = page.getByRole("combobox", { name: "Tỉnh hoặc thành phố" });
    await province.fill("ho chi minh");
    await province.press("Enter");
    const ward = page.getByRole("combobox", { name: "Phường, xã hoặc đặc khu" });
    await ward.fill("sai gon");
    await page.getByRole("option", { name: "Phường Sài Gòn", exact: true }).click();
    await page.getByRole("textbox", { name: "Số nhà, tên đường" }).fill("12 Lê Lợi");
    await page.getByRole("button", { name: "Kiểm tra đơn", exact: true }).click();
    return;
  }
  await page.getByRole("combobox", { name: "Cửa hàng", exact: true }).selectOption({ label: "Thành phố Hồ Chí Minh" });
  await page.getByRole("button", { name: "Kiểm tra đơn", exact: true }).click();
  await page.getByRole("combobox", { name: "Giờ nhận hàng" }).selectOption({ index: 1 });
  await page.getByRole("button", { name: "Kiểm tra đơn", exact: true }).click();
}

test("a customer chooses to pay on receipt and the order says what is due", async ({ page, isMobile }) => {
  await page.emulateMedia({ reducedMotion: "reduce", colorScheme: isMobile ? "dark" : "light" });
  await signIn(page, `cash-${isMobile ? "phone" : "desktop"}@example.test`);
  await review(page);
  const cash = page.getByRole("radio", { name: /Trả tiền mặt tại quầy khi nhận hàng/ });
  await expect(page.getByRole("radio", { name: "Trả bằng thẻ ngay bây giờ" })).toBeChecked();
  await cash.focus();
  await page.keyboard.press("Space");
  await expect(cash).toBeChecked();
  await accessible(page, "checkout-cash");
  await page.getByRole("button", { name: "Đặt hàng, trả tiền khi nhận" }).click();
  await expect(page).toHaveURL(/\/orders\/[^/]+\/result$/);
  await expect(page.getByText(/Chưa thanh toán\. Hãy trả .* tiền mặt khi nhận hàng\./)).toContainText(/Trả tại quầy của cửa hàng nhận hàng, chậm nhất .*Sau giờ này đơn bị hủy\./);
  await accessible(page, "order-cash");
});

for (const locale of ["vi", "en"] as const) test(`with cards off a guest is asked to sign in first and comes back to the checkout in ${locale}`, async ({ page, isMobile }) => {
  const vi = locale === "vi";
  await page.emulateMedia({ reducedMotion: "reduce", colorScheme: isMobile ? "dark" : "light" });
  await page.goto("/");
  if (!vi) await inEnglish(page, isMobile);
  await page.route("**/api/checkout/payment-methods", async (route) => {
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...await response.json(), card: false, bank_transfer: false } });
  });
  const cart = await (await page.request.get("/api/cart")).json();
  await page.request.put("/api/cart/lines/TORI-WAHOO-RPM-CADENCE-SENSOR-1", { headers: origin(page), data: { checkout_id: cart.checkout_id, revision: cart.revision, quantity: 1 } });
  const said = page.getByText(vi ? "Đăng nhập để trả tiền mặt khi nhận hàng." : "Sign in to pay cash on receipt.");
  await page.goto("/cart");
  await expect(said).toBeVisible();
  await accessible(page, "cart-card-off");
  await page.goto("/checkout");
  const reason = page.getByText(vi ? "Thanh toán tiền mặt cần tài khoản." : "You need an account to pay cash on receipt.", { exact: true });
  await expect(reason).toBeVisible();
  await accessible(page, "checkout-card-off");
  await expect(page.getByRole("textbox", { name: vi ? "Họ và tên" : "Full name" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: vi ? "Tiếp tục" : "Continue", exact: true })).toHaveCount(0);
  await page.locator(".checkout-page").getByRole("link", { name: vi ? "Đăng nhập để tiếp tục" : "Sign in to continue" }).click();
  const login = page.locator(".account-panel");
  await login.getByLabel("Email").fill(`cash-${isMobile ? "phone" : "desktop"}@example.test`);
  await login.getByLabel(vi ? "Mật khẩu" : "Password").fill(password);
  await login.locator("form").getByRole("button", { name: vi ? "Đăng nhập" : "Sign in" }).click();
  await expect(page).toHaveURL(/\/checkout$/);
  await expect(page.getByRole("textbox", { name: vi ? "Họ và tên" : "Full name" })).toBeVisible();
  await expect(reason).toHaveCount(0);
  expect((await (await page.request.get("/api/cart")).json()).lines).toHaveLength(1);
});

for (const locale of ["vi", "en"] as const) test(`the card button is back once the shop takes cards again in ${locale}`, async ({ page, isMobile }) => {
  const vi = locale === "vi";
  await signIn(page, `cash-${isMobile ? "phone" : "desktop"}@example.test`);
  let card = false;
  await page.route("**/api/checkout/payment-methods", async (route) => {
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...await response.json(), card } });
  });
  await page.route("**/api/orders", (route) => route.fulfill({ status: 409, json: { detail: { code: "cash_phone_limit" } } }));
  await review(page);
  await expect(page.getByText("Cửa hàng hiện chưa nhận thẻ.")).toBeVisible();
  await page.getByRole("radio", { name: /Trả tiền mặt tại quầy/ }).click();
  card = true;
  // The refused cash order asks the shop again how it can be paid.
  await page.getByRole("button", { name: "Đặt hàng, trả tiền khi nhận" }).click();
  const byCard = page.getByRole("radio", { name: /^(Trả bằng thẻ ngay bây giờ|Pay by card now)$/ });
  await byCard.click();
  await expect(byCard).toBeChecked();
  // The test database has no dollar rate, so the order itself is made in dong.
  if (!vi) await inEnglish(page, isMobile);
  await expect(page.getByRole("button", { name: vi ? "Quay lại" : "Back", exact: true })).toBeVisible();
  await expect(page.getByText(vi ? "Cửa hàng hiện chưa nhận thẻ." : "The shop does not take cards at the moment.")).toHaveCount(0);
});

test("a guest reads why cash is not offered", async ({ page }) => {
  await page.goto("/");
  await review(page);
  await expect(page.getByText("Hãy đăng nhập nếu bạn muốn trả tiền khi nhận hàng.")).toBeVisible();
  await expect(page.getByRole("radio")).toHaveCount(0);
  await accessible(page, "checkout-guest");
});

for (const [reason, sentence] of [
  ["delivery_total", "Khi giao tận nơi, chỉ đơn dưới 1.000.000 ₫ mới được trả khi nhận."],
  ["transfer", "Hàng phải chuyển từ cửa hàng khác tới nên đơn này phải trả bằng thẻ."],
]) test(`the server's reason ${reason} replaces the choice`, async ({ page }) => {
  await page.goto("/");
  await page.route("**/api/checkout/payment-methods", (route) => route.fulfill({ json: { cash_methods: ["cash_pickup", "cash_delivery"], cash_sign_in_required: false } }));
  await page.route("**/api/quotes/preview", (route) => route.request().postDataJSON().payment_method
    ? route.fulfill({ status: 409, json: { detail: { code: "cash_ineligible", reason, revision: 1 } } }) : route.continue());
  await review(page);
  await expect(page.getByText(sentence)).toBeVisible();
  await expect(page.getByRole("radio")).toHaveCount(0);
});

test("a fourth unpaid cash order is refused in the choice", async ({ page, isMobile }) => {
  await signIn(page, `cash-${isMobile ? "phone" : "desktop"}@example.test`);
  await page.route("**/api/orders", (route) => route.fulfill({ status: 409, json: { detail: { code: "cash_phone_limit" } } }));
  await review(page);
  await page.getByRole("radio", { name: /Trả tiền mặt tại quầy khi nhận hàng/ }).click();
  await expect(page.getByRole("radio", { name: /Trả tiền mặt/ })).toBeChecked();
  await page.getByRole("button", { name: "Đặt hàng, trả tiền khi nhận" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "Số điện thoại này đang có 3 đơn chưa trả đủ tiền." })).toBeVisible();
  await expect(page.getByRole("radio", { name: "Trả bằng thẻ ngay bây giờ" })).toBeEnabled();
  await accessible(page, "checkout-phone-limit");
  // The account's own limit is known before the order is sent.
  await page.route("**/api/quotes/preview", (route) => route.request().postDataJSON().payment_method
    ? route.fulfill({ status: 409, json: { detail: { code: "cash_order_limit" } } }) : route.continue());
  await page.getByRole("button", { name: "Đặt hàng, trả tiền khi nhận" }).click();
  await expect(page.getByText("Bạn đang có 3 đơn chưa trả đủ tiền.")).toBeVisible();
  await page.getByRole("radio", { name: "Trả bằng thẻ ngay bây giờ" }).click();
  await expect(page.getByRole("button", { name: "Đặt hàng, trả tiền khi nhận" })).toHaveCount(0);
});

for (const locale of ["vi", "en"] as const) test(`a third unit of one item is refused in the choice in ${locale}`, async ({ page, isMobile }) => {
  const vi = locale === "vi";
  await signIn(page, `cash-${isMobile ? "phone" : "desktop"}@example.test`);
  let refused = false;
  const limit = { status: 409, json: { detail: { code: "cash_item_limit" } } };
  await page.route("**/api/quotes/preview", (route) => refused && route.request().postDataJSON().payment_method ? route.fulfill(limit) : route.continue());
  await page.route("**/api/orders", (route) => route.fulfill(limit));
  await review(page);
  await page.getByRole("radio", { name: /Trả tiền mặt tại quầy/ }).click();
  await expect(page.getByRole("radio", { name: /Trả tiền mặt tại quầy/ })).toBeChecked();
  if (!vi) await inEnglish(page, isMobile);
  refused = true;
  await page.getByRole("button", { name: vi ? "Đặt hàng, trả tiền khi nhận" : "Place order, pay on receipt" }).click();
  const sentence = vi ? "Khi trả tiền mặt, bạn được mua tối đa 2 cái cho mỗi cỡ hoặc màu của một sản phẩm, tính cả các đơn chưa trả đủ tiền. Muốn mua nhiều hơn, hãy trả bằng thẻ." : "With cash you can buy at most 2 of one size or colour of a product, counting your orders that are not fully paid. To buy more, pay online by card.";
  await expect(page.getByRole("alert").filter({ hasText: sentence })).toBeVisible();
  // Once above the button and once in the choice.
  await expect(page.getByText(sentence)).toHaveCount(2);
  await accessible(page, `checkout-item-limit-${locale}`);
});

for (const locale of ["vi", "en"] as const) test(`a cash order asks for one phone number at the field in ${locale}`, async ({ page, isMobile }) => {
  const vi = locale === "vi";
  await signIn(page, `cash-${isMobile ? "phone" : "desktop"}@example.test`);
  // The first step refuses such a number itself, so it is put into the request: the server's own answer is tested here.
  await page.route("**/api/orders", (route) => route.continue({ postData: JSON.stringify({ ...route.request().postDataJSON(), phone: "0901234567 #2" }) }));
  await review(page);
  await page.getByRole("radio", { name: /Trả tiền mặt tại quầy/ }).click();
  await expect(page.getByRole("radio", { name: /Trả tiền mặt tại quầy/ })).toBeChecked();
  if (!vi) await inEnglish(page, isMobile);
  const phone = page.getByRole("textbox", { name: vi ? "Điện thoại" : "Phone" });
  const place = page.getByRole("button", { name: vi ? "Đặt hàng, trả tiền khi nhận" : "Place order, pay on receipt" });
  await place.click();
  const summary = page.getByRole("alert").filter({ has: page.locator('a[href="#checkout-phone"]') });
  await expect(summary).toBeFocused();
  await summary.getByRole("link").press("Enter");
  await expect(phone).toBeFocused();
  await expect(phone).toHaveAccessibleDescription(vi ? "Hãy nhập đúng một số điện thoại, ví dụ 0901234567. Số nước ngoài bắt đầu bằng dấu +." : "Enter exactly one phone number, for example 0901234567. Start a number from abroad with +.");
  await accessible(page, `checkout-phone-field-${locale}`);
  await phone.fill("+84 901 234 567");
  await page.getByRole("button", { name: vi ? "Tiếp tục" : "Continue", exact: true }).click();
  await expect(page.getByRole("button", { name: vi ? "Kiểm tra đơn" : "Review order", exact: true })).toBeVisible();
});

async function order(page: Page, delivered: boolean) {
  // Only accessories under 1,000,000 ₫ can be paid at the door.
  await review(page, delivered ? "TORI-BONTRAGER-HANDLEBAR-WATER-BOTTLE-CAGE-CLAMP-1" : undefined, delivered);
  await page.getByRole("radio", { name: delivered ? /Trả tiền mặt cho người giao/ : /Trả tiền mặt tại quầy/ }).click();
  await page.getByRole("button", { name: "Đặt hàng, trả tiền khi nhận" }).click();
  await expect(page).toHaveURL(/\/orders\/[^/]+\/result$/);
  return new URL(page.url()).pathname.split("/")[2];
}

test("the bird lies on no button of a cash order, and stays out of the desk", async ({ page, browser, isMobile }) => {
  test.slow(); // A whole order with two people signed in.
  await page.emulateMedia({ reducedMotion: "reduce" });
  await signIn(page, `cash-door-${isMobile ? "phone" : "desktop"}@example.test`);
  await review(page, "TORI-BONTRAGER-HANDLEBAR-WATER-BOTTLE-CAGE-CLAMP-1", true);
  await page.getByRole("radio", { name: /Trả tiền mặt cho người giao/ }).click();
  await expect(page.getByRole("radio", { name: /Trả tiền mặt cho người giao/ })).toBeChecked();
  expect(await underBirdToTheEnd(page), "review").toEqual([]);
  await page.getByRole("button", { name: "Đặt hàng, trả tiền khi nhận" }).click();
  await expect(page).toHaveURL(/\/orders\/[^/]+\/result$/);
  const id = new URL(page.url()).pathname.split("/")[2];
  for (const path of [`/orders/${id}/result`, `/orders/${id}`]) {
    await page.goto(path);
    await expect(page.getByText(/Chưa thanh toán\. Hãy trả/)).toBeVisible();
    await page.waitForLoadState("networkidle");
    expect(await underBirdToTheEnd(page), path).toEqual([]);
  }
  const staff = await desk(browser, page, "aftercare-staff@example.test");
  await staff.goto(`/admin/orders/${id}`);
  await expect(staff.getByRole("region", { name: "Tiền mặt" })).toBeVisible();
  await expect(staff.locator(".chat-open")).toHaveCount(0);
});

test("the desk takes the cash of a pickup once, and only at its own store", async ({ page, browser, isMobile }) => {
  test.slow(); // A whole order with two or three people signed in.
  await signIn(page, `cash-${isMobile ? "phone" : "desktop"}@example.test`);
  const id = await order(page, false);
  const other = await desk(browser, page, "cash-other-store@example.test");
  await other.goto(`/admin/orders/${id}`);
  await expect(other.getByRole("heading", { name: "Không mở được đơn hàng" })).toBeVisible();

  const staff = await desk(browser, page, "aftercare-staff@example.test");
  await staff.goto(`/admin/orders/${id}`);
  const panel = staff.getByRole("region", { name: "Tiền mặt" });
  const amount = (await panel.getByText(/Chưa thanh toán · Cần thu/).textContent())!.match(/[\d.]+\s₫/)![0];
  const take = panel.getByRole("button", { name: `Thu ${amount} tiền mặt` });
  const sent: string[] = [];
  await staff.route("**/cash/pickup", async (route) => {
    sent.push(route.request().headers()["idempotency-key"]);
    // The first answer is lost on its way back; the money is recorded.
    const answer = await route.fetch();
    return sent.length === 1 ? route.abort() : route.fulfill({ response: answer });
  });
  await accessible(staff, "desk-cash-due");
  // The keyboard alone: the question opens, Escape records nothing.
  await take.focus();
  await staff.keyboard.press("Enter");
  const question = staff.getByRole("alertdialog", { name: `Đã nhận đủ ${amount} tiền mặt?` });
  await expect(question).toBeVisible();
  await accessible(staff, "desk-cash-question");
  await staff.keyboard.press("Escape");
  await expect(question).toHaveCount(0);
  await expect(take).toBeFocused();
  expect(sent).toEqual([]);
  await take.click();
  await question.getByRole("button", { name: `Đã thu ${amount}` }).dblclick();
  await expect(panel.getByRole("alert")).toHaveText("Chưa biết đã ghi nhận hay chưa. Hãy ghi lại lần nữa: tiền không bị ghi hai lần.");
  await expect(panel.getByRole("alert")).toBeFocused();
  expect(sent).toHaveLength(1);
  await take.click();
  await question.getByRole("button", { name: `Đã thu ${amount}` }).click();
  const done = panel.getByText(`Đã thu ${amount} tiền mặt.`);
  await expect(done).toBeFocused();
  expect(new Set(sent).size).toBe(1);
  await expect(panel.getByRole("button")).toHaveCount(0);
  await expect(staff.locator("section", { has: staff.getByRole("heading", { name: "Nhận tại cửa hàng" }) }).getByText("Đã nhận hàng", { exact: true })).toBeVisible();
  await accessible(staff, "desk-cash-received");
  await page.reload();
  await expect(page.getByText(/Chưa thanh toán/)).toHaveCount(0);
});

test("a delivered cash order is paid at the door", async ({ page, browser, isMobile }) => {
  test.slow(); // A whole order with two or three people signed in.
  await signIn(page, `cash-door-${isMobile ? "phone" : "desktop"}@example.test`);
  const id = await order(page, true);
  await accessible(page, "order-cash-delivery");
  const staff = await desk(browser, page, "aftercare-staff@example.test");
  await staff.goto(`/admin/orders/${id}`);
  const panel = staff.getByRole("region", { name: "Tiền mặt" });
  await expect(panel.getByText("Hãy xác nhận gửi kiện hàng trước.")).toBeVisible();
  await expect(panel.getByRole("button")).toHaveCount(0);
  await staff.getByRole("textbox", { name: "Mã vận đơn" }).fill("CASH-1");
  await staff.getByRole("button", { name: "Xác nhận gửi" }).click();
  await panel.getByRole("textbox", { name: "Lý do" }).fill("Gọi hai lần không ai nghe máy");
  await panel.getByRole("button", { name: "Không gặp khách" }).click();
  const missed = staff.getByRole("alertdialog", { name: "Ghi nhận không gặp khách?" });
  await expect(missed).toContainText("Kiện hàng sẽ được giao thêm một lần nữa.");
  await missed.getByRole("button", { name: "Không gặp khách" }).click();
  await expect(staff.getByText(/Còn giao thêm một lần nữa/)).toBeVisible();
  await accessible(staff, "desk-cash-missed");
  await panel.getByRole("button", { name: /^Thu / }).click();
  const question = staff.getByRole("alertdialog", { name: /Đã nhận đủ .* tiền mặt\?/ });
  await expect(question).toContainText("kiện hàng được ghi là đã giao");
  await question.getByRole("button", { name: /^Đã thu/ }).click();
  await expect(panel.getByText(/^Đã thu .* tiền mặt\.$/)).toBeFocused();
  await accessible(staff, "desk-cash-delivered");
  await page.goto(`/orders/${id}`);
  await expect(page.getByRole("listitem").filter({ hasText: "Đã giao" }).first()).toBeVisible();
  await expect(page.getByText(/Chưa thanh toán/)).toHaveCount(0);
  await accessible(page, "order-cash-paid");
});

test("a simulated ride of a cash order ends with the cash at the door", async ({ page, browser, isMobile }) => {
  test.slow(); // A whole order with two people signed in.
  await page.emulateMedia({ reducedMotion: "reduce", colorScheme: isMobile ? "dark" : "light" });
  await signIn(page, `cash-door-${isMobile ? "phone" : "desktop"}@example.test`);
  const id = await order(page, true);
  const staff = await desk(browser, page, "aftercare-staff@example.test");
  await staff.goto(`/admin/orders/${id}`);
  const panel = staff.getByRole("region", { name: "Tiền mặt" });
  const amount = (await panel.getByText(/Chưa thanh toán · Cần thu/).textContent())!.match(/[\d.]+\s₫/)![0];
  const deskRide = staff.getByRole("region", { name: "Giao hàng mô phỏng" });
  const ride = page.getByRole("region", { name: "Giao hàng mô phỏng" });
  const toTheDoor = async () => {
    for (const step of ["Đang tới", "Sắp đến nơi", "Đã tới nơi"]) {
      await staff.getByRole("button", { name: "Sang bước tiếp theo" }).click();
      await expect(deskRide.getByRole("heading")).toContainText(step);
    }
  };
  await staff.getByRole("button", { name: "Bắt đầu giao (mô phỏng)" }).click();
  await expect(deskRide.getByText(`Cần thu ${amount} tiền mặt`)).toBeVisible();
  await page.goto(`/orders/${id}`);
  await expect(ride.getByText(`Trả ${amount} tiền mặt khi nhận hàng.`)).toBeVisible();
  await accessible(page, "ride-cash-customer");
  await toTheDoor();
  await expect(staff.getByRole("button", { name: "Xác nhận đã giao" })).toHaveCount(0);
  await accessible(staff, "ride-cash-door");

  // Nobody at home: the cash panel ends this ride, and the next start is the second attempt.
  await panel.getByRole("textbox", { name: "Lý do" }).fill("Gọi hai lần không ai nghe máy");
  await panel.getByRole("button", { name: "Không gặp khách" }).click();
  await staff.getByRole("alertdialog").getByRole("button", { name: "Không gặp khách" }).click();
  await expect(deskRide.getByRole("heading")).toHaveText("Lần giao này chưa thành công");
  // The same visit cannot be reported twice: a second miss needs a second ride.
  await expect(panel.getByText("Muốn ghi nhận thêm một lần không gặp khách, hãy bắt đầu giao lại trước.")).toBeVisible();
  await expect(panel.getByRole("button", { name: "Không gặp khách" })).toHaveCount(0);
  await expect(panel.getByRole("button", { name: "Khách từ chối" })).toBeVisible();
  await accessible(staff, "ride-cash-missed-desk");
  await page.reload();
  await expect(ride.getByText("Lý do: Gọi hai lần không ai nghe máy")).toBeVisible();
  await expect(ride.getByText(`Trả ${amount} tiền mặt khi nhận hàng.`)).toBeVisible();
  await accessible(page, "ride-cash-missed");
  await staff.getByRole("button", { name: "Giao lại (mô phỏng)" }).click();
  await expect(deskRide.getByText("Lần giao thứ 2")).toBeVisible();
  await toTheDoor();

  await panel.getByRole("button", { name: `Thu ${amount} tiền mặt` }).click();
  await staff.getByRole("alertdialog").getByRole("button", { name: `Đã thu ${amount}` }).click();
  await expect(panel.getByText(`Đã thu ${amount} tiền mặt.`)).toBeFocused();
  await expect(deskRide.getByText(/Cần thu/)).toHaveCount(0);
  await accessible(staff, "ride-cash-paid");
  await page.reload();
  await expect(ride.getByRole("listitem").filter({ hasText: "Đã giao" })).toHaveAttribute("aria-current", "step");
  await expect(page.getByText(/Chưa thanh toán|tiền mặt khi nhận hàng/)).toHaveCount(0);
  await accessible(page, "ride-cash-delivered");
});

test("an administrator pays a cash refund back once", async ({ page, browser, isMobile }) => {
  test.slow(); // A whole order with two or three people signed in.
  await signIn(page, `cash-${isMobile ? "phone" : "desktop"}@example.test`);
  const id = await order(page, false);
  const staff = await desk(browser, page, "aftercare-staff@example.test");
  const admin = await desk(browser, page, "delivery-admin@example.test");
  const post = async (screen: Page, path: string, data: object) => {
    const answer = await screen.request.post(`/api${path}`, { headers: { ...origin(screen), "Idempotency-Key": crypto.randomUUID() }, data });
    expect(answer.ok(), await answer.text()).toBe(true);
    return answer.json();
  };
  const { cash } = await (await staff.request.get(`/api/admin/orders/${id}`)).json();
  await post(staff, `/admin/orders/${id}/cash/pickup`, { action: "collect", amount_minor: cash.amount_minor });
  const { units, revision } = await (await page.request.get(`/api/orders/${id}`)).json();
  const { claim_ids: [claim] } = await post(page, `/orders/${id}/returns`, { unit_ids: [units[0].id], reason: "Unused", revision });
  for (const action of ["approve", "receive", "settle"])
    await post(admin, `/admin/orders/${id}/returns/${claim}`, { action, condition: "saleable", verified_issue: "unused", reason: "Unused" });

  // The store sees the debt and who pays it, and has no button.
  await staff.goto(`/admin/orders/${id}`);
  const closed = staff.getByRole("region", { name: "Tiền mặt" });
  await expect(closed.getByText("Còn khoản tiền mặt phải trả lại khách. Hãy báo cho quản trị viên. Đừng tự trả tiền cho khách.")).toBeVisible();
  await expect(closed.getByRole("button")).toHaveCount(0);

  await admin.goto(`/admin/orders/${id}`);
  const panel = admin.getByRole("region", { name: "Tiền mặt" });
  const amount = "1.100.000 ₫";
  await expect(panel.getByText(`Cần trả lại khách ${amount}`)).toBeVisible();
  const sent: string[] = [];
  await admin.route("**/cash/refunds/*/pay", async (route) => {
    sent.push(route.request().headers()["idempotency-key"]);
    const answer = await route.fetch();
    return sent.length === 1 ? route.abort() : route.fulfill({ response: answer });
  });
  await accessible(admin, "desk-refund-due");
  const pay = panel.getByRole("button", { name: `Xác nhận đã trả lại ${amount}` });
  const question = admin.getByRole("alertdialog", { name: `Đã trả lại khách đủ ${amount} tiền mặt?` });
  await pay.click();
  await question.getByRole("button", { name: `Xác nhận đã trả lại ${amount}` }).dblclick();
  await expect(panel.getByRole("alert")).toHaveText("Chưa biết đã ghi nhận hay chưa. Hãy ghi lại lần nữa: tiền không bị ghi hai lần.");
  expect(sent).toHaveLength(1);
  await pay.focus();
  await admin.keyboard.press("Enter");
  await accessible(admin, "desk-refund-question");
  await question.getByRole("button", { name: `Xác nhận đã trả lại ${amount}` }).click();
  await expect(panel.getByText(`Đã trả lại khách ${amount} tiền mặt.`)).toBeFocused();
  expect(new Set(sent).size).toBe(1);
  await expect(panel.getByRole("button")).toHaveCount(0);
  await expect(admin.getByText(`${amount} · Đã hoàn tiền`)).toBeVisible();
  await accessible(admin, "desk-refund-paid");
});

const deskOrder = { id: "cash-order", state: "kept", payment_reviews: [], operator_store_id: 1, pickup: null, shipments: [], transfers: [], units: [], returns: [], currency: "VND", cash_refunds: [] };
const due = { method: "cash_delivery", state: "cash_due", amount_minor: 850000, currency: "VND" };
const parcel = { id: "parcel", store_id: 1, status: "shipped", promised_on: "2026-12-26", tracking: "VN1", cash_delivery_attempts: 0 };
const pickup = { store_id: 1, starts_at: "2026-12-26T02:00:00Z", state: "booked" };

async function openDesk(page: Page, locale: "vi" | "en", json: object, role = "staff") {
  // A question fades in; in its first frame it is still invisible, and axe then finds the hidden page and no window.
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "staff@example.test", role } }));
  await page.route("**/api/**/warranty", (route) => route.fulfill({ json: [] }));
  await page.route("**/api/admin/orders/cash-order", (route) => route.fulfill({ json }));
  await page.goto("/admin/orders/cash-order");
}

for (const locale of ["vi", "en"] as const) {
  const vi = locale === "vi";
  const amount = vi ? "850.000 ₫" : "₫850,000";
  test(`each refusal of a cash record has its own sentence in ${locale}`, async ({ page }) => {
    let answer = { status: 409, code: "" };
    await page.route("**/cash/pickup", (route) => route.fulfill({ status: answer.status, json: { detail: { code: answer.code } } }));
    await openDesk(page, locale, { ...deskOrder, cash: { ...due, method: "cash_pickup" }, cash_deadline: "2026-12-27T03:00:00Z", pickup });
    const panel = page.getByRole("region", { name: vi ? "Tiền mặt" : "Cash" });
    await expect(panel.getByText(vi ? "Khách nhận hàng chậm nhất" : "The customer must collect by")).toBeVisible();
    const said = new Set<string>();
    for (const [status, code] of [[409, "cash_deadline_passed"], [409, "cash_amount_mismatch"], [409, "pickup_not_ready"], [409, "cash_method_mismatch"], [409, "goods_needed_by_booking"],
      [409, "fit_withdrawal_unresolved"], [409, "idempotency_conflict"], [404, "fulfilment_not_found"], [401, "session_required"], [503, "database_unavailable"]] as const) {
      answer = { status, code };
      await panel.getByRole("button", { name: vi ? `Thu ${amount} tiền mặt` : `Collect ${amount} in cash` }).click();
      await page.getByRole("alertdialog").getByRole("button", { name: vi ? /^Đã thu/ : /^Received/ }).click();
      const alert = panel.getByRole("alert");
      await expect(alert).toBeFocused();
      said.add((await alert.textContent())!);
    }
    expect(said.size).toBe(10);
    await accessible(page, `desk-refused-${locale}`);
  });

  test(`a second miss without a new ride is refused in ${locale}`, async ({ page }) => {
    await page.route("**/shipments/parcel/cash", (route) => route.fulfill({ status: 409, json: { detail: { code: "new_trip_required" } } }));
    await openDesk(page, locale, { ...deskOrder, cash: due, shipments: [{ ...parcel, tracking: null, cash_delivery_attempts: 1 }] });
    const panel = page.getByRole("region", { name: vi ? "Tiền mặt" : "Cash" });
    await panel.getByRole("textbox", { name: vi ? "Lý do" : "Reason" }).fill("Vắng");
    const missed = vi ? "Không gặp khách" : "Customer missed";
    await panel.getByRole("button", { name: missed }).click();
    await page.getByRole("alertdialog").getByRole("button", { name: missed }).click();
    await expect(panel.getByRole("alert")).toHaveText(vi ? "Lần giao này đã được ghi nhận rồi. Hãy bắt đầu giao lại trước khi ghi nhận thêm một lần không gặp khách." : "This visit has already been recorded. Start the delivery again before you record another missed visit.");
  });

  test(`a parcel that nobody took comes back into stock in ${locale}`, async ({ page }) => {
    const bodies: unknown[] = [];
    await page.route("**/shipments/parcel/cash", (route) => { bodies.push(route.request().postDataJSON()); return route.fulfill({ json: {} }); });
    await openDesk(page, locale, { ...deskOrder, cash: due, shipments: [{ ...parcel, cash_delivery_attempts: 1 }] });
    const panel = page.getByRole("region", { name: vi ? "Tiền mặt" : "Cash" });
    const reason = panel.getByRole("textbox", { name: vi ? "Lý do" : "Reason" });
    const refused = panel.getByRole("button", { name: vi ? "Khách từ chối" : "Customer refused" });
    await reason.fill("   ");
    await refused.click();
    await expect(page.getByRole("alertdialog")).toHaveCount(0);
    await reason.fill("Đổi ý");
    await panel.getByRole("button", { name: vi ? "Không gặp khách" : "Customer missed" }).click();
    await expect(page.getByRole("alertdialog")).toContainText(vi ? "Đây là lần thứ hai: đơn bị hủy" : "This is the second time: the order is cancelled");
    await page.getByRole("alertdialog").getByRole("button", { name: vi ? "Hủy" : "Cancel" }).click();
    await refused.click();
    await page.getByRole("alertdialog").getByRole("button", { name: vi ? "Khách từ chối" : "Customer refused" }).click();
    await expect.poll(() => bodies).toEqual([{ action: "refuse", reason: "Đổi ý" }]);
    await openDesk(page, locale, { ...deskOrder, cash: { ...due, state: "void" }, shipments: [{ ...parcel, status: "returning", cash_delivery_attempts: 2 }] });
    await panel.getByRole("combobox", { name: vi ? "Tình trạng hàng" : "Condition of the items" }).selectOption("quarantine");
    await reason.fill("Hộp móp");
    await panel.getByRole("button", { name: vi ? "Đã nhận lại kiện hàng" : "Parcel is back" }).click();
    await expect(page.getByRole("alertdialog")).toBeVisible();
    await accessible(page, `desk-return-${locale}`);
    await page.getByRole("alertdialog").getByRole("button", { name: vi ? "Đã nhận lại kiện hàng" : "Parcel is back" }).click();
    await expect.poll(() => bodies[1]).toEqual({ action: "return", condition: "quarantine", reason: "Hộp móp" });
  });
}

for (const locale of ["vi", "en"] as const) test(`each refusal of a cash payout has its own sentence in ${locale}`, async ({ page }) => {
  const vi = locale === "vi";
  const amount = vi ? "400.000 ₫" : "₫400,000";
  let answer = { status: 409, code: "" };
  await page.route("**/cash/refunds/second/pay", (route) => {
    expect(route.request().postDataJSON()).toEqual({ amount_minor: 400000 });
    return route.fulfill({ status: answer.status, json: { detail: { code: answer.code } } });
  });
  const refund = { status: "cash_due", includes_delivery_fee: false };
  await openDesk(page, locale, { ...deskOrder, cash: { ...due, state: "cash_received" }, shipments: [{ ...parcel, status: "delivered" }],
    cash_refunds: [{ ...refund, id: "first", amount_minor: 100000, status: "succeeded" }, { ...refund, id: "second", amount_minor: 400000 }] }, "admin");
  const panel = page.getByRole("region", { name: vi ? "Tiền mặt" : "Cash" });
  const pay = panel.getByRole("button", { name: vi ? `Xác nhận đã trả lại ${amount}` : `Confirm ${amount} paid back` });
  await expect(panel.getByRole("button")).toHaveCount(1);
  const said = new Set<string>();
  for (const [status, code] of [[404, "cash_refund_not_found"], [409, "cash_refund_not_due"], [409, "cash_amount_mismatch"], [403, "staff_access_required"], [500, ""]] as const) {
    answer = { status, code };
    await pay.click();
    await page.getByRole("alertdialog").getByRole("button", { name: vi ? /^Xác nhận đã trả lại/ : /^Confirm .* paid back/ }).click();
    await expect(panel.getByRole("alert")).toBeFocused();
    said.add((await panel.getByRole("alert").textContent())!);
  }
  expect(said.size).toBe(5);
  await accessible(page, `desk-refund-refused-${locale}`);
});
