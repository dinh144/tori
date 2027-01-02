import { randomUUID } from "node:crypto";
import { expect, test, type Page } from "@playwright/test";

const line = [[106.69435, 10.7707], [106.6921, 10.7742], [106.6885, 10.7801], [106.6803, 10.7873], [106.6771, 10.7952]];
const path = "/orders/trip-browser-fixture";

type Trip = Record<string, unknown>;
function ride(over: Trip = {}): Trip {
  return {
    id: "trip", attempt: 1, pace: "demo", state: "moving", step: "on_way", fraction: .4, rate: 1 / 120, remaining_seconds: 72, position: line[2], speed: 1, failed_at: null, failed_reason: null, revision: 1,
    steps: [{ step: "left", at: "2027-01-12T02:00:00Z" }, { step: "on_way", at: "2027-01-12T02:00:10Z" }, { step: "near", at: null }, { step: "arrived", at: null }], ...over,
  };
}

type Parcel = { id: string; status: string; place: string | null; delivered_at: string | null; trip: Trip | null; down?: boolean };
const parcel = (over: Partial<Parcel> = {}): Parcel => ({ id: "parcel", status: "shipped", place: "Phường Phú Nhuận", delivered_at: null, trip: ride(), ...over });

/** An order page whose parcels the test moves by hand; everything else comes from the real build. */
async function openOrder(page: Page, first: Partial<Parcel> = {}, order: object = {}, ...others: Parcel[]) {
  const now = parcel(first);
  const parcels = [now, ...others];
  await page.route(`**/api${path}`, (route) => route.fulfill({ json: {
    id: "trip-browser-fixture", state: "kept", payment_status: "paid", revision: 1, currency: "VND", total_minor: 480_000, fee_minor: 30_000, discount_minor: 0, appointment: null, pickup_store_id: null, can_book: false,
    lines: [{ id: "line", name: "Wahoo RPM Cadence Sensor", quantity: 1, size: null, finish: null, options: {} }], units: [],
    shipments: parcels.map(({ id, status, delivered_at }) => ({ id, status, delivered_at, promised_on: "2027-01-12", tracking: null })), workshop: [], transfers: [], refunds: [],
    aftercare: { cancel_pickup: false, cancel_shipment_ids: [], return_units: [], return_claims: [] }, ...order,
  } }));
  await page.route(`**/api${path}/trips`, (route) => now.down ? route.fulfill({ status: 503, json: {} }) : route.fulfill({ json: {
    server_time: "2027-01-12T02:00:48Z",
    deliveries: parcels.filter(({ trip }) => trip).map(({ id, ...row }) => ({ ...row, shipment_id: id, store_id: 1, promised_on: "2027-01-12" })),
  } }));
  await page.route(`**/api${path}/trips/trip/road`, (route) => route.fulfill({ json: { store: "hcmc", bounds: [106.52, 10.62, 106.9, 10.96], line } }));
  await page.goto(path);
  return now;
}

const card = (page: Page) => page.getByRole("region", { name: "Giao hàng mô phỏng", exact: true });
const honest = /Đây là mô phỏng cho bài học/;
/** The map opens only when somebody asks for it. */
async function openMap(page: Page) {
  await card(page).getByRole("button", { name: "Xem bản đồ" }).click();
  await expect(card(page).locator(".trip-map[data-ready]")).toBeVisible({ timeout: 20_000 });
}
test("a parcel on the road shows one time of arrival, not a range beside it", async ({ page }) => {
  const estimate = { earliest: "2027-01-12", latest: "2027-01-15", basis: "history", demo: false, overdue: false };
  const shipments = ["shipped", "preparing"].map((status, index) => ({ id: index ? "packed" : "parcel", status, promised_on: "2027-01-12", tracking: null, estimate }));
  await openOrder(page, {}, { shipments });
  await expect(page.getByRole("region", { name: "Giao hàng mô phỏng, kiện hàng 1" })).toContainText("Dự kiến tới lúc");
  await expect(page.getByText(/^Dự kiến nhận: /)).toHaveCount(1);
  await expect(page.getByRole("listitem").filter({ hasText: "Kiện hàng 2" })).toContainText("Dự kiến nhận: ");
  await expect(page.getByRole("listitem").filter({ hasText: "Kiện hàng 1" })).not.toContainText("Dự kiến nhận: ");
});

const width = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth - innerWidth);

test("draws the city from our own host, under the strict policy, and rides along in 3D", async ({ page, baseURL }) => {
  const outside: string[] = [];
  const refused: string[] = [];
  // vite preview sends the Caddyfile policy (vite.config.ts), so the map is checked under the real one.
  page.on("request", (request) => { if (!/^(data|blob):/.test(request.url()) && !request.url().startsWith(baseURL!)) outside.push(request.url()); });
  page.on("console", (message) => { if (/Content Security Policy/i.test(message.text())) refused.push(message.text()); });
  const files: string[] = [];
  page.on("request", (request) => { const file = /\.pmtiles|trip-map|maplibre|\/road$/.exec(request.url()); if (file) files.push(file[0]); });
  const tiles = page.waitForResponse((response) => response.url().endsWith(".pmtiles") && response.status() === 206);
  await openOrder(page);
  await expect(card(page).getByRole("img", { name: /Hình vẽ chim Tori/ })).toBeVisible();
  await page.waitForLoadState("networkidle");
  // The map is several times as large as the page: nothing of it loads before somebody asks.
  expect(files).toEqual([]);
  await openMap(page);
  await tiles;
  expect([...new Set(files)].sort()).toEqual([".pmtiles", "/road", "maplibre", "trip-map"]);
  await expect(card(page).getByRole("link", { name: "© OpenStreetMap" })).toBeVisible();
  await expect(card(page)).toContainText("không phải địa chỉ của bạn");
  const rider = card(page).getByRole("img", { name: "Chim Tori đang giao hàng" });
  const before = await rider.boundingBox();
  await expect.poll(async () => JSON.stringify(await rider.boundingBox())).not.toBe(JSON.stringify(before));
  const tilt = card(page).getByRole("button", { name: "Xem 3D" });
  await tilt.focus();
  await page.keyboard.press("Enter");
  await expect(card(page).getByRole("button", { name: "Xem từ trên xuống" })).toBeFocused();
  // The view rides with the bird, so the bird stays in the middle.
  const frame = (await card(page).locator(".trip-map").boundingBox())!;
  await expect.poll(async () => { const at = (await rider.boundingBox())!; return Math.abs(at.x + at.width / 2 - frame.x - frame.width / 2); }).toBeLessThan(6);
  expect(outside).toEqual([]);
  expect(refused).toEqual([]);
  expect(await width(page)).toBeLessThanOrEqual(0);
});

test("says every step in words and never delivers by itself", async ({ page }) => {
  await page.clock.install();
  const now = await openOrder(page, { status: "preparing", trip: null });
  await expect(page.getByRole("listitem").filter({ hasText: "Đang chuẩn bị" })).toBeVisible();
  await expect(card(page)).toHaveCount(0);
  await expect(page.getByText(honest)).toHaveCount(0);
  Object.assign(now, { status: "shipped", trip: ride({ remaining_seconds: 79 }) });
  await page.getByRole("button", { name: "Cập nhật trạng thái" }).click();
  await expect(card(page).getByRole("heading")).toHaveText(/Đang tới, còn khoảng [78]0 giây/);
  await expect(card(page)).toContainText("Dự kiến tới lúc 09:02");
  await expect(card(page).getByRole("listitem").filter({ hasText: "Đã rời cửa hàng" })).toContainText("09:00");
  await expect(card(page).getByRole("listitem").filter({ hasText: "Đang giao" })).toHaveAttribute("aria-current", "step");
  await expect(page.getByText(honest)).toHaveCount(1);
  now.trip = ride({ state: "arrived", step: "arrived", fraction: 1, rate: 0, remaining_seconds: 0, position: line[4] });
  await page.clock.fastForward(15_000);
  await expect(card(page).getByRole("heading")).toHaveText("Đã tới nơi");
  await expect(card(page)).toContainText("Nhân viên xác nhận sau khi bạn nhận hàng");
  await expect(card(page).locator("[aria-current]")).toHaveCount(0);
  Object.assign(now, { status: "delivered", delivered_at: "2027-01-12T02:03:00Z", trip: ride({ state: "delivered", step: "arrived", fraction: 1, rate: 0, remaining_seconds: 0, position: line[4] }) });
  await page.clock.fastForward(15_000);
  await expect(card(page).getByRole("status")).toHaveText("Đã giao");
  await expect(card(page).getByRole("listitem").filter({ hasText: "Đã giao" })).toHaveAttribute("aria-current", "step");
  // The line of the parcel says it, so the card has no heading of its own.
  await expect(card(page).getByRole("heading")).toHaveCount(0);
  const parcel = page.getByRole("listitem").filter({ has: card(page) }).filter({ hasText: /^Đã giao/ });
  await expect(parcel.locator(':scope > time[datetime="2027-01-12T02:03:00Z"]')).toBeVisible();
  await expect(parcel).not.toContainText("Dự kiến");
});

test("asks every 15 seconds, every minute after a missed visit, and only while the tab is in view", async ({ page }) => {
  await page.clock.install();
  await page.addInitScript(() => Object.defineProperty(document, "hidden", { get: () => !!(window as { away?: boolean }).away }));
  const away = (value: boolean) => page.evaluate((next) => { (window as { away?: boolean }).away = next; document.dispatchEvent(new Event("visibilitychange")); }, value);
  let asked = 0, answered = 0, total = 0;
  page.on("requestfinished", (request) => { if (request.url().endsWith("/trips")) answered += 1; });
  page.on("request", (request) => { if (request.url().endsWith("/trips")) { asked += 1; total += 1; } });
  // Steps of one second, so that every timer on the way runs when it is due.
  const wait = async (seconds: number) => { for (let second = 0; second < seconds; second++) await page.clock.runFor(1000); };
  const now = await openOrder(page);
  await expect(card(page)).toBeVisible();
  await page.clock.pauseAt(Date.now() + 60_000);
  await page.waitForLoadState("networkidle");
  const next = async (what: () => Promise<unknown>) => { const answer = page.waitForResponse((response) => response.url().endsWith("/trips")); await what(); await (await answer).finished(); await page.waitForLoadState("networkidle"); };
  await next(() => away(false));
  asked = 0;
  await wait(14);
  expect(asked).toBe(0);
  await next(() => wait(2));
  expect(asked).toBe(1);
  await next(() => wait(16));
  expect(asked).toBe(2);
  await away(true);
  await wait(60);
  expect(asked).toBe(2);
  // Back in view: at once, not after the rest of the 15 seconds.
  await next(() => away(false));
  expect(asked).toBe(3);
  // A missed visit moves nothing until staff start again, so the page asks slowly and then shows the new attempt.
  now.trip = ride({ state: "failed", step: "arrived", fraction: 1, rate: 0, remaining_seconds: 0, failed_at: "2027-01-12T02:03:00Z", failed_reason: "Không có người nhận" });
  await expect.poll(() => answered).toBe(total);
  asked = answered = 0;
  await next(() => wait(16));
  await expect(card(page).getByRole("heading")).toHaveText("Lần giao này chưa thành công");
  // The page around the card loads again with the new outcome and asks once more: that one is not part of the wait below.
  await expect.poll(() => answered).toBe(2);
  expect(asked).toBe(2);
  asked = 0;
  await wait(40);
  expect(asked).toBe(0);
  now.trip = ride({ id: "second", attempt: 2 });
  await wait(25);
  // Once by the clock, and once more because the page around the card loads again with every new outcome.
  await expect.poll(() => asked).toBe(2);
  await expect(card(page).getByRole("heading")).toContainText("Đang tới");
  await expect(card(page).getByText("Lần giao thứ 2")).toBeVisible();
  // Under way again, so every 15 seconds again; a delivered parcel has nothing left to ask.
  now.status = "delivered";
  now.delivered_at = "2027-01-12T02:05:00Z";
  now.trip = ride({ id: "second", attempt: 2, state: "delivered", step: "arrived", fraction: 1, rate: 0, remaining_seconds: 0 });
  asked = 0;
  await wait(16);
  await expect.poll(() => asked).toBe(2);
  await expect(card(page).getByRole("status")).toHaveText("Đã giao");
  await page.waitForLoadState("networkidle");
  asked = 0;
  await wait(70);
  expect(asked).toBe(0);
});

test("shows each of two parcels in its own card and says once that it is a simulation", async ({ page }) => {
  await openOrder(page, {}, {}, parcel({ id: "second", place: null, trip: ride({ id: "far", position: null }) }));
  const [one, two] = [1, 2].map((number) => page.getByRole("region", { name: `Giao hàng mô phỏng, kiện hàng ${number}` }));
  await expect(one.getByRole("button", { name: "Xem bản đồ" })).toBeVisible();
  await expect(two.getByRole("heading")).toContainText("Đang tới");
  await expect(two.getByRole("button", { name: "Xem bản đồ" })).toHaveCount(0);
  await expect(page.getByText(honest)).toHaveCount(1);
  expect(await width(page)).toBeLessThanOrEqual(0);
});

test("shows only the reason once a missed parcel goes back", async ({ page }) => {
  await openOrder(page, { status: "returning", trip: ride({ state: "returning", rate: 0, failed_at: "2027-01-12T02:03:00Z", failed_reason: "Không có người nhận" }) }, { cancelled: true });
  await expect(card(page)).toHaveText("Giao hàng mô phỏngLý do: Không có người nhận");
  await expect(page.getByText("Đang chuyển về cửa hàng")).toHaveCount(1);
  await expect(page.getByText("Đã hủy", { exact: true })).toBeVisible();
});

test("still says that a refused parcel was a simulation, on its way back and at the store", async ({ page }) => {
  const order = { cancelled: true, state: "kept" };
  const now = await openOrder(page, { status: "returning", trip: ride({ state: "returning", rate: 0 }) }, order);
  await expect(card(page)).toHaveText("Giao hàng mô phỏng");
  await expect(page.getByText(honest)).toHaveCount(1);
  now.status = "returned";
  order.state = "closed";
  await page.reload();
  await expect(page.getByText("Đã về cửa hàng")).toBeVisible();
  await expect(card(page)).toHaveText("Giao hàng mô phỏng");
});

const unknown = "Chưa tải được trạng thái giao hàng mô phỏng. Đang thử lại.";
test("says that a ride is simulated also when its state cannot be loaded, and asks again", async ({ page }) => {
  await page.clock.install();
  const sent = { status: "shipped", promised_on: "2027-01-12" };
  const now = await openOrder(page, { down: true }, { shipments: [{ ...sent, id: "parcel", tracking: null }, { ...sent, id: "carried", tracking: "VN1" }] });
  const simulated = page.getByRole("region", { name: /^Giao hàng mô phỏng/ });
  await expect(simulated.getByRole("alert")).toHaveText(unknown);
  // The parcel with a number really is on the road.
  await expect(simulated).toHaveCount(1);
  await expect(page.getByRole("listitem").filter({ hasText: "VN1" })).not.toContainText("mô phỏng");
  now.down = false;
  await page.clock.fastForward(15_000);
  await expect(simulated.getByRole("heading")).toContainText("Đang tới");
  await expect(page.getByText(unknown)).toHaveCount(0);
});

/** No trip given: the test answers for the trips itself. */
const desk = async (page: Page, over: object, trip: Trip | null | undefined) => {
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "staff@example.test", role: "staff" } }));
  await page.route(`**/api/admin${path}`, (route) => route.fulfill({ json: {
    id: "trip-browser-fixture", state: "kept", payment_reviews: [], operator_store_id: 1, pickup: null, transfers: [], units: [], returns: [],
    shipments: [{ id: "parcel", store_id: 1, status: "shipped", promised_on: "2027-01-12", tracking: null, cash_delivery_attempts: 0 }], ...over,
  } }));
  if (trip !== undefined) await page.route(`**/api/admin${path}/trips`, (route) => route.fulfill({ json: {
    server_time: "2027-01-12T02:00:48Z", deliveries: trip ? [{ shipment_id: "parcel", store_id: 1, status: "shipped", promised_on: "2027-01-12", delivered_at: null, place: null, trip }] : [],
  } }));
  await page.goto(`/admin${path}`);
};

for (const locale of ["vi", "en"] as const) test(`the ride of a cash order says what to pay and ends only with the cash in ${locale}`, async ({ page, isMobile }) => {
  const vi = locale === "vi";
  await page.emulateMedia({ reducedMotion: "reduce", colorScheme: isMobile ? "dark" : "light" });
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  const cash = { method: "cash_delivery", state: "cash_due", amount_minor: 480_000, currency: "VND" };
  const amount = vi ? "480.000 ₫" : "₫480,000";
  const arrived = ride({ state: "arrived", step: "arrived", fraction: 1, rate: 0, remaining_seconds: 0, position: null });
  const simulated = page.getByRole("region", { name: vi ? "Giao hàng mô phỏng" : "Simulated delivery" });
  await desk(page, { cash }, arrived);
  await expect(simulated.getByRole("heading")).toHaveText(vi ? "Đã tới nơi" : "At the destination");
  await expect(simulated.getByText(vi ? `Cần thu ${amount} tiền mặt` : `Collect ${amount} in cash`)).toBeVisible();
  await expect(page.getByText(vi ? "Hãy xác nhận sau khi khách nhận hàng" : "Confirm once the customer has received it")).toHaveCount(0);
  await expect(page.getByRole("button", { name: vi ? "Xác nhận đã giao" : "Mark delivered" })).toHaveCount(0);
  // One place records a missed visit, and it says who reads the reason.
  await expect(page.getByRole("button", { name: vi ? "Ghi nhận giao hụt" : "Record failed attempt" })).toHaveCount(0);
  await expect(page.getByText(vi ? "Nếu không gặp khách, khách sẽ thấy lý do này." : "If the customer was missed, they see this reason.")).toBeVisible();
  await simulated.getByRole("link", { name: vi ? "Ghi nhận ở phần Tiền mặt" : "Record it under Cash" }).press("Enter");
  await expect(page.getByRole("heading", { name: vi ? "Tiền mặt" : "Cash", exact: true })).toBeFocused();
  await expect(page.getByRole("heading", { name: vi ? "Tiền mặt" : "Cash", exact: true })).toBeInViewport();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({ path: test.info().outputPath(`desk-ride-cash-${locale}.png`), fullPage: true });
});

for (const locale of ["vi", "en"] as const) test(`the desk records a card parcel that nobody took in ${locale}`, async ({ page }) => {
  const vi = locale === "vi";
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  const sent: { body: unknown; key: string }[] = [];
  let code = "delivery_attempt_recorded";
  await page.route(`**/api/admin${path}/shipments/parcel/attempt`, (route) => {
    sent.push({ body: route.request().postDataJSON(), key: route.request().headers()["idempotency-key"] });
    return code ? route.fulfill({ status: 409, json: { detail: { code } } }) : route.fulfill({ json: {} });
  });
  const parcel = { id: "parcel", store_id: 1, status: "shipped", promised_on: "2027-01-12", tracking: "VN1", cash_delivery_attempts: 0 };
  const reason = page.getByRole("textbox", { name: vi ? "Lý do không giao được" : "Reason it was not delivered" });
  const missed = page.getByRole("button", { name: vi ? "Không gặp khách" : "Customer missed" });
  const refused = page.getByRole("button", { name: vi ? "Khách từ chối" : "Customer refused" });
  const question = page.getByRole("alertdialog");
  const cancel = question.getByRole("button", { name: vi ? "Hủy" : "Cancel" });
  await desk(page, { shipments: [parcel] }, null);
  await reason.fill("   ");
  await refused.click();
  await expect(question).toHaveCount(0);
  await reason.fill(" Đi vắng ");
  await missed.click();
  await expect(page.getByRole("alert")).toHaveText(vi ? "Lần giao này đã được ghi nhận rồi. Hãy tải lại đơn để xem số lần giao." : "This visit has already been recorded. Reload the order to see the number of visits.");
  code = "new_trip_required";
  await missed.click();
  await expect(page.getByRole("alert")).toHaveText(vi ? "Lần giao này đã được ghi nhận rồi. Hãy bắt đầu giao lại trước." : "This visit has already been recorded. Start the delivery again first.");
  // A refusal ends the delivery, so it is asked for twice.
  await refused.click();
  await expect(question).toContainText(vi ? "Ghi nhận khách từ chối?" : "Record that the customer refused?");
  await expect(question).toContainText(vi ? "Tiền hàng chỉ được hoàn khi hàng đã về." : "Its items are refunded only once they are back.");
  await cancel.click();
  await expect(question).toHaveCount(0);
  expect(sent).toHaveLength(2);
  code = "";
  await refused.click();
  await question.getByRole("button", { name: vi ? "Khách từ chối" : "Customer refused" }).click();
  await expect.poll(() => sent.map(({ body }) => body)).toEqual([
    { action: "absent", failed_attempts: 0, reason: "Đi vắng" }, { action: "absent", failed_attempts: 0, reason: "Đi vắng" }, { action: "refuse", reason: "Đi vắng" },
  ]);
  // The repeated record keeps its key, another one gets its own.
  expect(sent[0].key).toBeTruthy();
  expect(sent[1].key).toBe(sent[0].key);
  expect(sent[2].key).not.toBe(sent[0].key);

  code = "parcel_return_unavailable";
  await desk(page, { shipments: [{ ...parcel, status: "returning", cash_delivery_attempts: 2 }] }, null);
  await expect(missed.or(refused)).toHaveCount(0);
  const condition = page.getByRole("combobox", { name: vi ? "Tình trạng hàng" : "Condition of the items" });
  const back = page.getByRole("button", { name: vi ? "Đã nhận lại, hoàn tiền hàng" : "Parcel is back, refund its items" });
  await page.getByRole("textbox", { name: vi ? "Ghi chú khi nhận lại" : "Note on the returned items" }).fill("Hộp móp");
  await back.click();
  await expect(question).toHaveCount(0);
  await condition.selectOption("saleable");
  await back.click();
  await expect(question).toContainText(vi ? "Hàng được nhập lại kho để bán. Tiền hàng được hoàn cho khách, không gồm phí giao hàng." : "The items go back into stock for sale. The customer is refunded for them, without the delivery fee.");
  await cancel.click();
  await condition.selectOption("quarantine");
  await back.click();
  await expect(question).toContainText(vi ? "Hàng được để riêng, không bán." : "The items are set aside and not sold.");
  expect(sent).toHaveLength(3);
  await question.getByRole("button", { name: vi ? "Đã nhận lại, hoàn tiền hàng" : "Parcel is back, refund its items" }).click();
  await expect(page.getByRole("alert")).toHaveText(vi ? "Kiện hàng này không đang trên đường về cửa hàng. Có thể một đồng nghiệp đã nhận lại rồi." : "This parcel is not on its way back to the store. A colleague may have taken it back already.");
  expect(sent[3].body).toEqual({ action: "return", condition: "quarantine", reason: "Hộp móp" });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});

for (const locale of ["vi", "en"] as const) test(`the second miss of a card parcel is asked for twice in ${locale}`, async ({ page }) => {
  const vi = locale === "vi";
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  const sent: Record<string, unknown>[] = [];
  await page.route(new RegExp(`/api/admin${path}/shipments/parcel/(attempt|trip)$`), (route) => {
    sent.push(route.request().postDataJSON());
    return route.fulfill({ json: {} });
  });
  const parcel = (tracking: string | null, attempts: number) => ({ shipments: [{ id: "parcel", store_id: 1, status: "shipped", promised_on: "2027-01-12", tracking, cash_delivery_attempts: attempts }] });
  const question = page.getByRole("alertdialog");
  // By a carrier, then on a simulated ride: each has its own form.
  for (const [tracking, field, button] of [
    ["VN1", vi ? "Lý do không giao được" : "Reason it was not delivered", vi ? "Không gặp khách" : "Customer missed"],
    [null, vi ? "Lý do giao hụt" : "Reason for the failed attempt", vi ? "Ghi nhận giao hụt" : "Record failed attempt"],
  ] as const) {
    sent.length = 0;
    for (const attempts of [0, 1]) {
      await desk(page, parcel(tracking, attempts), tracking ? null : ride());
      await page.getByRole("textbox", { name: field }).fill("Đi vắng");
      await page.getByRole("button", { name: button }).click();
      if (attempts) {
        await expect(question).toContainText(vi ? "Ghi nhận lần giao hụt thứ hai?" : "Record the second missed visit?");
        await expect(question).toContainText(vi ? "Kiện hàng sẽ không được giao lại và phải về cửa hàng." : "The parcel will not be sent again and must come back to the store.");
        await question.getByRole("button", { name: vi ? "Hủy" : "Cancel" }).click();
        await expect(question).toHaveCount(0);
        expect(sent).toHaveLength(1);
        await page.getByRole("button", { name: button }).click();
        await question.getByRole("button", { name: button }).click();
      }
      await expect.poll(() => sent.length).toBe(attempts + 1);
      await expect(question).toHaveCount(0);
    }
    expect(sent.map(({ action, reason }) => [action, reason])).toEqual(Array(2).fill([tracking ? "absent" : "fail", "Đi vắng"]));
  }
});

test("a ride of a card parcel records its own miss, and only an uncounted one is left to the form", async ({ page }) => {
  const missed = page.getByRole("button", { name: "Không gặp khách" });
  const refused = page.getByRole("button", { name: "Khách từ chối" });
  const sent = (attempts: number) => ({ shipments: [{ id: "parcel", store_id: 1, status: "shipped", promised_on: "2027-01-12", tracking: null, cash_delivery_attempts: attempts }] });
  const failed = ride({ state: "failed", rate: 0, failed_at: "2027-01-12T02:03:00Z", failed_reason: "Đi vắng" });
  for (const [attempts, trip, shown] of [[0, ride(), 0], [1, failed, 0], [0, failed, 1]] as const) {
    await desk(page, sent(attempts), trip);
    // Shown once the state of the ride is known, so the count below is not of an unfinished page.
    await expect(page.getByRole("button", { name: trip === failed ? "Giao lại (mô phỏng)" : "Ghi nhận giao hụt" })).toBeVisible();
    await expect(refused).toBeVisible();
    await expect(missed).toHaveCount(shown);
  }
});

test("the desk starts no simulation for a parcel with a tracking number", async ({ page }) => {
  await desk(page, { shipments: [{ id: "parcel", store_id: 1, status: "shipped", promised_on: "2027-01-12", tracking: "VN1", cash_delivery_attempts: 0 }] }, null);
  await expect(page.getByText("Kiện hàng đã có mã vận đơn nên không giao mô phỏng được.")).toBeVisible();
  await expect(page.getByRole("button", { name: /mô phỏng/ })).toHaveCount(0);
  await expect(card(page)).toHaveCount(0);
});

test("the desk says when the state of a ride cannot be loaded", async ({ page }) => {
  await page.route(`**/api/admin${path}/trips`, (route) => route.fulfill({ status: 503, json: {} }));
  await desk(page, {}, undefined);
  await expect(card(page).getByRole("alert")).toHaveText(unknown);
});

test("a finger on the map still moves the page", async ({ page, isMobile }) => {
  test.skip(!isMobile, "touch only");
  await openOrder(page);
  await openMap(page);
  await card(page).locator(".trip-map").evaluate((element) => element.scrollIntoView({ block: "center", behavior: "instant" }));
  const box = (await card(page).locator(".trip-map").boundingBox())!;
  const [x, y] = [Math.round(box.x + box.width / 2), Math.round(box.y + box.height * .75)];
  const before = await page.evaluate(() => scrollY);
  const touch = await page.context().newCDPSession(page);
  await touch.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x, y }] });
  for (let step = 1; step <= 10; step++) await touch.send("Input.dispatchTouchEvent", { type: "touchMove", touchPoints: [{ x, y: y - step * 12 }] });
  await touch.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
  await expect.poll(() => page.evaluate(() => scrollY)).toBeGreaterThan(before + 50);
});

test("keeps the bird and both names inside the drawn picture", async ({ page }) => {
  const now = await openOrder(page, { trip: ride({ state: "paused", step: "left", fraction: 0, rate: 0, position: line[0] }) });
  const inside = async () => {
    const parts = [card(page).locator(".trip-drawn"), card(page).locator(".trip-bird"), card(page).getByText("Cửa hàng Tori"), card(page).getByText("Khoảng Phường Phú Nhuận")];
    // All measured in one step: the answer about the warranty can arrive in between and move the picture down.
    const [frame, ...boxes] = await page.evaluate((all) => all.map((part) => (part as Element).getBoundingClientRect().toJSON() as DOMRect), await Promise.all(parts.map((part) => part.elementHandle())));
    for (const box of boxes) {
      expect(box.x).toBeGreaterThanOrEqual(frame.x);
      expect(box.x + box.width).toBeLessThanOrEqual(frame.x + frame.width);
      expect(box.y + box.height).toBeLessThanOrEqual(frame.y + frame.height);
    }
  };
  await expect(card(page).getByRole("heading")).toHaveText("Đang tạm dừng");
  await inside();
  now.trip = ride({ state: "arrived", step: "arrived", fraction: 1, rate: 0, remaining_seconds: 0, position: line[4] });
  await page.reload();
  await expect(card(page).getByRole("heading")).toHaveText("Đã tới nơi");
  await inside();
});

test("shows the drawn road when the map cannot open", async ({ page }) => {
  await page.addInitScript(() => {
    const real = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function (this: HTMLCanvasElement, kind: string, ...rest: unknown[]) {
      return /webgl/.test(kind) ? null : (real as (...all: unknown[]) => unknown).call(this, kind, ...rest);
    } as typeof real;
  });
  await openOrder(page);
  await card(page).getByRole("button", { name: "Xem bản đồ" }).click();
  await expect(card(page)).toContainText("Không mở được bản đồ", { timeout: 20_000 });
  await expect(card(page).getByRole("img", { name: /Hình vẽ chim Tori/ })).toBeVisible();
  await expect(card(page).getByRole("heading")).toContainText("Đang tới");
  await expect(card(page).getByRole("button", { name: "Xem 3D" })).toHaveCount(0);
});

test("shows the drawn road when the map file is missing or the parcel leaves the city", async ({ page }) => {
  await page.route("**/*.pmtiles", (route) => route.fulfill({ status: 404 }));
  const now = await openOrder(page);
  await card(page).getByRole("button", { name: "Xem bản đồ" }).click();
  await expect(card(page)).toContainText("Không mở được bản đồ", { timeout: 20_000 });
  Object.assign(now, { place: null, trip: ride({ position: null }) });
  await page.reload();
  await expect(page.getByText("Bản đồ chỉ có cho nội thành")).toBeVisible();
  await expect(card(page).getByRole("heading")).toContainText("Đang tới");
  await expect(card(page).getByRole("button", { name: "Xem bản đồ" })).toHaveCount(0);
});

test("keeps still for reduced motion until asked", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await openOrder(page);
  await expect(card(page).getByRole("img", { name: /Hình vẽ chim Tori/ })).toBeVisible();
  const bird = card(page).locator(".trip-bird");
  await expect(bird).not.toHaveAttribute("data-moving");
  await openMap(page);
  const rider = card(page).getByRole("img", { name: "Chim Tori đang giao hàng" });
  const place = await rider.boundingBox();
  await page.waitForTimeout(1500);
  expect(await rider.boundingBox()).toEqual(place);
  await card(page).getByRole("button", { name: "Cho chuyển động" }).click();
  await expect.poll(async () => JSON.stringify(await rider.boundingBox())).not.toBe(JSON.stringify(place));
});

for (const [name, state] of [["with reduced motion", "moving"], ["on a paused trip", "paused"]] as const) {
  test(`moves the marker on the open map to the next step ${name}`, async ({ page }) => {
    if (state === "moving") await page.emulateMedia({ reducedMotion: "reduce" });
    const still = state === "paused" ? { state, rate: 0 } : {};
    const now = await openOrder(page, { trip: ride(still) });
    await openMap(page);
    const rider = card(page).getByRole("img", { name: "Chim Tori đang giao hàng" });
    const target = card(page).getByRole("img", { name: /Phú Nhuận/ });
    const gap = async () => { const [a, b] = [(await rider.boundingBox())!, (await target.boundingBox())!]; return Math.hypot(a.x + a.width / 2 - b.x - b.width / 2, a.y + a.height / 2 - b.y - b.height / 2); };
    const before = await gap();
    now.trip = ride({ ...still, step: "near", fraction: .85, remaining_seconds: 18, position: line[3], revision: 2 });
    await page.getByRole("button", { name: "Cập nhật trạng thái" }).click();
    await expect(card(page).getByRole("listitem").filter({ hasText: "Sắp đến nơi" })).toHaveAttribute("aria-current", "step");
    await expect.poll(gap).toBeLessThan(before - 40);
  });
}

test("keeps the names of both ends clear of the bird", async ({ page }) => {
  type Box = { x: number; y: number; width: number; height: number };
  const apart = (a: Box, b: Box) => a.x + a.width <= b.x || b.x + b.width <= a.x || a.y + a.height <= b.y || b.y + b.height <= a.y;
  const now = await openOrder(page, { trip: ride({ state: "paused", step: "left", fraction: 0, rate: 0, position: line[0] }) });
  const rider = card(page).getByRole("img", { name: "Chim Tori đang giao hàng" });
  await openMap(page);
  expect(apart((await rider.boundingBox())!, (await card(page).getByRole("img", { name: "Cửa hàng Tori" }).boundingBox())!)).toBe(true);
  now.trip = ride({ state: "arrived", step: "arrived", fraction: 1, rate: 0, remaining_seconds: 0, position: line[4] });
  await page.reload();
  await openMap(page);
  await expect(card(page).getByRole("heading")).toHaveText("Đã tới nơi");
  expect(apart((await rider.boundingBox())!, (await card(page).getByRole("img", { name: /Phú Nhuận/ }).boundingBox())!)).toBe(true);
});

test("staff send a real order on its way and the buyer follows it", async ({ page, browser, baseURL, isMobile }) => {
  test.setTimeout(120_000);
  const headers = { Origin: baseURL! };
  const cart = await (await page.request.get("/api/cart")).json();
  const { checkout_id, revision } = await (await page.request.put("/api/cart/lines/TORI-WAHOO-RPM-CADENCE-SENSOR-1", { headers, data: { checkout_id: cart.checkout_id, revision: cart.revision, quantity: 1 } })).json();
  const quote = await page.request.post("/api/quotes", { headers, data: { checkout_id, revision, locale: "vi", delivery_locality: "ho-chi-minh", delivery_address: "1 Đường Thử, Phường Phú Nhuận, Thành phố Hồ Chí Minh" } });
  expect(quote.status(), await quote.text()).toBe(201);
  const placed = await page.request.post("/api/orders", { headers: { ...headers, "Idempotency-Key": randomUUID() }, data: { checkout_id, revision, quote_id: (await quote.json()).quote_id, name: "Trip Buyer", email: "trip-buyer@example.test", phone: "0900000000" } });
  const order = `/orders/${(await placed.json()).order_id}`;
  await page.request.post(`/api/e2e${order}/capture`, { headers });
  const context = await browser.newContext({ baseURL, viewport: page.viewportSize(), isMobile });
  try {
    const desk = await context.newPage();
    await desk.request.post("/api/auth/login", { headers, data: { email: "aftercare-staff@example.test", password: "aftercare-fixture" } });
    await desk.goto(`/admin${order}`);
    await desk.getByRole("button", { name: "Bắt đầu giao (mô phỏng)" }).click();
    await expect(card(desk).getByRole("heading")).toContainText(/Vừa rời cửa hàng|Đang tới/);
    expect(await width(desk)).toBeLessThanOrEqual(0);
    await page.goto(order);
    await openMap(page);
    // Staff stop, hurry and skip with the keyboard; the buyer's page follows.
    const controls = desk.getByRole("group", { name: "Điều khiển mô phỏng" });
    await controls.getByRole("button", { name: "Tạm dừng" }).focus();
    await desk.keyboard.press("Enter");
    await expect(card(desk).getByRole("heading")).toHaveText("Đang tạm dừng");
    await expect(card(page).getByRole("heading")).toHaveText("Đang tạm dừng", { timeout: 20_000 });
    await controls.getByRole("button", { name: "Đi tiếp" }).click();
    await controls.getByRole("combobox", { name: "Tốc độ đi" }).selectOption("30");
    await expect(card(desk).getByRole("heading")).toHaveText("Đã tới nơi", { timeout: 20_000 });
    await expect(controls).toHaveCount(0);
    // Nobody was home: the reason reaches the buyer, and a new start is attempt 2.
    const reason = desk.getByRole("textbox", { name: "Lý do giao hụt" });
    await expect(reason).toHaveAccessibleDescription("Khách sẽ thấy lý do này.");
    await reason.fill("Không có người nhận");
    await desk.getByRole("button", { name: "Ghi nhận giao hụt" }).click();
    await expect(card(page).getByRole("heading")).toHaveText("Lần giao này chưa thành công", { timeout: 20_000 });
    await expect(card(page)).toContainText("Không có người nhận");
    await desk.getByRole("button", { name: "Giao lại (mô phỏng)" }).click();
    await expect(card(desk)).toContainText("Lần giao thứ 2");
    await controls.getByRole("button", { name: "Sang bước tiếp theo" }).click();
    await expect(card(desk).getByRole("heading")).toContainText("Đang tới");
    // The exact address stays on the server.
    expect(await (await page.request.get(`/api${order}/trips`)).text()).not.toContain("Đường Thử");
    // The page stopped asking at the missed visit; the buyer's own button finds the new attempt.
    await page.getByRole("button", { name: "Cập nhật trạng thái" }).click();
    await expect(card(page)).toContainText("Lần giao thứ 2");
    await desk.getByRole("button", { name: "Xác nhận đã giao" }).click();
    await expect(card(page).getByRole("status")).toHaveText("Đã giao", { timeout: 20_000 });
  } finally {
    await context.close();
  }
});
