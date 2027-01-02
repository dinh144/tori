import { AxeBuilder } from "@axe-core/playwright";
import { expect, test, type Route } from "@playwright/test";
import { painted } from "./painted";

for (const dark of [false, true]) {
  test(`free assessment and exact-version repair consent (${dark ? "dark" : "light"})`, async ({ page, baseURL }, testInfo) => {
    await page.emulateMedia({ colorScheme: dark ? "dark" : "light", reducedMotion: "reduce" });
    await page.addInitScript(() => { localStorage.setItem("tori-locale", "en"); });
    const slot = "2099-06-01T08:00:00+07:00";
    const booking = { id: "assessment", state: "booked", service_code: "repair-assessment", revision: 1, store_id: 1, starts_at: slot, ends_at: "2099-06-01T08:30:00+07:00" };
    const line = { kind: "labour", description: "Brake adjustment", amount_vnd: 75000, minutes: 30 };
    const removed = { kind: "part", description: "Brake cable", amount_vnd: 100000, minutes: 0, part: { variant_id: 41, lot: "CABLE-A", quantity: 1 }, fit_evidence_id: 101 };
    const added = { ...removed, part: { variant_id: 42, lot: "CABLE-B", quantity: 1 }, fit_evidence_id: 102 };
    const quote = { version: 3, reason: "Supplier substitution", starts_at: "2099-06-01T09:00:00+07:00", minutes_remaining: 30, lines: [line, added], added: [added], removed: [removed], total_vnd: 175000, old_total_vnd: 175000, delta_vnd: 0, previous_accepted_version: 1, decision: null, complete: true };
    const checkoutRequests: string[] = [];
    await page.route("**/*", (route) => new URL(route.request().url()).origin === baseURL ? route.fallback() : route.abort());
    await page.route("**/api/**", async (route) => {
      const path = new URL(route.request().url()).pathname;
      if (path === "/api/services") return route.fulfill({ json: { stores: [{ id: 1, name_vi: "Tori Hà Nội", name_en: "Tori Hanoi" }], services: [{ code: "repair-assessment", name_en: "Repair Assessment", name_vi: "Kiểm tra trước khi sửa", assessment: true, price_vnd: 0, minutes: 30 }] } });
      if (path === "/api/workshop/availability") return route.fulfill({ json: { starts_at: [slot], service_revision: 1 } });
      if (path === "/api/bookings/assessment-session") return route.fulfill({ status: 204 });
      if (path === "/api/bookings/assessments") {
        expect(route.request().headers()["idempotency-key"]).toBeTruthy();
        expect(route.request().postDataJSON()).toEqual({ store_id: 1, starts_at: slot, service_revision: 1, contact: "0901234567" });
        return route.fulfill({ status: 201, json: booking });
      }
      if (path === "/api/bookings/assessment") return route.fulfill({ json: booking });
      if (path.endsWith("/quote")) return route.fulfill({ json: quote });
      if (path.endsWith("/consent")) {
        expect(route.request().postDataJSON()).toEqual({ version: 3, decision: "accepted" });
        return route.fulfill({ json: { ...quote, decision: "accepted", work_state: "booked" } });
      }
      if (/\/api\/(cart|orders)/.test(path)) checkoutRequests.push(path);
      return route.fulfill({ status: 404 });
    });
    await page.goto("/workshop");
    await expect(page.getByRole("heading", { name: "Book a workshop visit", exact: true })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(await page.evaluate(() => innerWidth));
    await painted(page);
    await page.screenshot({ path: testInfo.outputPath("workshop.png") });
    const choose = page.getByRole("button", { name: /^Repair Assessment/ });
    await choose.focus();
    await page.keyboard.press("Enter");
    await page.getByLabel("Date", { exact: true }).fill("2099-06-01");
    await page.getByLabel("Time (Vietnam)").selectOption(slot);
    await page.getByLabel(/^Phone number or email/).fill("0901234567");
    await page.getByRole("button", { name: "Book free assessment" }).click();
    await expect(page).toHaveURL(/\/workshop\/bookings\/assessment$/);
    await expect(page.getByText(/^Jun 1, 2099, 8:00\s?[–-]\s?8:30\sAM$/)).toBeVisible();
    await expect(page.getByText("Vietnam time", { exact: true })).toBeVisible();
    await expect(page.getByText("Pay at the store")).toBeVisible();
    await expect(page.getByText(/Price change:.*0/)).toBeVisible();
    await expect(page.getByText("Supplier substitution")).toBeVisible();
    await expect(page.getByRole("listitem").filter({ hasText: /Brake cable.*×1/ })).toHaveCount(3);
    await expect(page.getByText(/Variant #|CABLE-[AB]|Fit evidence #/)).toHaveCount(0);
    await page.getByRole("button", { name: "Approve version 3" }).click();
    await expect(page.getByText("You approved this exact version.")).toBeVisible();
    expect(checkoutRequests).toEqual([]);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(await page.evaluate(() => innerWidth));
    await page.screenshot({ path: testInfo.outputPath("consent.png") });
    await page.route("**/api/bookings/assessment/quote", (route) => route.fulfill({
      json: { ...quote, decision: "accepted", work_state: "finished", minutes_remaining: 0, payment: "paid" },
    }));
    await page.reload();
    await expect(page.getByText("Repair finished.")).toBeVisible();
    await expect(page.getByText(/Proposed start|0 min remaining/)).toHaveCount(0);
  });
}

for (const [locale, copy] of [
  ["vi", { field: "Xe bị gì?", fault: "phanh khong an", fine: "Phanh vẫn tốt, xích bị khô", chain: "xich bi kho", warning: "Đừng đạp xe này. Hãy mang xe đến xưởng.", note: /không lưu nội dung này.*kể lại với cửa hàng/, take: "Chọn dịch vụ này", first: "Đánh giá sửa chữa", second: "Kiểm tra nhanh", other: /^Kiểm tra nhanh/, change: "Đổi dịch vụ", helper: "Chưa biết chọn gì?", times: "Chọn lịch hẹn", always: /phanh, tay lái, bánh xe, phuộc hoặc khung.*không chắc, đừng đạp xe/ }],
  ["en", { field: "What is wrong with the bike?", fault: "The brakes slip", fine: "The brakes are fine, the chain is dry", chain: "the chain is dry", warning: "Do not ride it. Bring it in.", note: /do not keep these words.*tell the store/, take: "Choose this service", first: "Repair Assessment", second: "Quick Check", other: /^Quick Check/, change: "Change service", helper: "Unsure which service?", times: "Select an appointment", always: /brakes, steering, wheels, fork or frame.*not sure, do not ride/ }],
] as const) test(`a described brake fault warns and suggests a service without sending the words (${locale})`, async ({ page }, testInfo) => {
  await page.emulateMedia({ colorScheme: "light", reducedMotion: "reduce" });
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  await page.route("**/api/services", (route) => route.fulfill({ json: { stores: [{ id: 1, name_vi: "Tori Hà Nội", name_en: "Tori Hanoi" }], services: [
    { code: "quick-check", name_en: "Quick Check", name_vi: "Kiểm tra nhanh", assessment: false, price_vnd: 150000, minutes: 30 },
    { code: "repair-assessment", name_en: "Repair Assessment", name_vi: "Đánh giá sửa chữa", assessment: true, price_vnd: 0, minutes: 30 },
  ] } }));
  await page.route("**/api/workshop/availability?*", (route) => route.fulfill({ json: { starts_at: ["2099-06-01T08:00:00+07:00"], service_revision: 1 } }));
  await page.goto("/workshop");
  await expect(page.getByRole("article")).toHaveCount(2);
  await expect(page.getByRole("article").first()).toContainText(copy.first);
  const first = page.getByRole("button", { name: new RegExp(`^${copy.first}`) });
  const other = page.getByRole("button", { name: copy.other });
  const change = page.getByRole("button", { name: copy.change });
  await expect(first).toHaveAttribute("aria-pressed", "false");
  await expect(first.locator("svg[aria-hidden=true]")).toBeVisible();
  const helper = page.getByText(copy.helper, { exact: true });
  const field = page.getByLabel(copy.field);
  await expect(field).toBeHidden();
  await helper.press("Enter");
  const warning = page.getByRole("alert").filter({ hasText: copy.warning });
  const suggestion = page.locator(".workshop-page").getByRole("status");
  await expect(field).toHaveAccessibleDescription(copy.note);
  await expect(page.getByText(copy.always)).toBeVisible();
  await expect(warning).toHaveCount(0);

  const sent: string[] = [];
  page.on("request", (request) => sent.push(decodeURIComponent(request.url()) + (request.postData() ?? "")));
  await field.fill(copy.fine);
  await expect(suggestion).toContainText(copy.second);
  await expect(warning).toHaveCount(0);
  await field.fill(copy.chain);
  await expect(suggestion).toContainText(copy.second);
  await field.fill(copy.fault);
  await expect(warning).toBeVisible();
  await expect(suggestion).toContainText(copy.first);
  for (const theme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: theme });
    await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
    const { violations } = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
    expect.soft(violations.map(({ id, nodes }) => `${theme} ${id} ${nodes.map(({ target }) => target)}`)).toEqual([]);
    await painted(page);
    await page.screenshot({ path: testInfo.outputPath(`fault-${theme}.png`) });
  }
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(await page.evaluate(() => innerWidth));

  // The suggestion opens the times; the customer may still take another service.
  await page.getByRole("button", { name: copy.take }).click();
  const times = page.getByRole("region", { name: copy.times });
  await expect(times.getByRole("heading", { name: copy.first })).toBeInViewport();
  await expect(times.getByRole("heading", { name: copy.first })).toBeFocused();
  await helper.click();
  await expect(field).toBeHidden();
  await expect(warning).toBeVisible();
  if (testInfo.project.name === "phone") {
    await expect(other).toBeHidden();
    await change.click();
    await expect(first).toBeFocused();
  } else {
    await expect(change).toBeHidden();
    await expect(first).toHaveAttribute("aria-pressed", "true");
    await expect(other).toHaveAttribute("aria-pressed", "false");
    expect((await first.boundingBox())!.x).toBeLessThan((await times.boundingBox())!.x);
  }
  await other.locator(".workshop-service-scope").click();
  await expect(times.getByRole("heading", { name: copy.second })).toBeInViewport();
  if (testInfo.project.name !== "phone") await expect(other).toHaveAttribute("aria-pressed", "true");
  await expect(times.getByRole("button", { name: /Add service to cart|Thêm dịch vụ vào giỏ/ })).toBeDisabled();
  await expect(times.getByLabel(/Phone number or email|Số điện thoại hoặc email/)).toHaveCount(0);
  await expect(warning).toHaveCount(1);
  expect(sent.length).toBeGreaterThan(0);
  expect(sent.filter((request) => request.includes(copy.fault))).toEqual([]);
  expect(await page.evaluate(() => JSON.stringify([{ ...localStorage }, { ...sessionStorage }]))).not.toContain(copy.fault);
});

test("the warning waits for a pause, stays until the fault is gone and comes before the booking", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  await page.route("**/api/services", (route) => route.fulfill({ json: { stores: [{ id: 1, name_vi: "Tori Hà Nội", name_en: "Tori Hanoi" }], services: [
    { code: "repair-assessment", name_en: "Repair Assessment", name_vi: "Đánh giá sửa chữa", assessment: true, price_vnd: 0, minutes: 30 },
  ] } }));
  await page.route("**/api/workshop/availability?*", (route) => route.fulfill({ json: { starts_at: ["2099-06-01T08:00:00+07:00"], service_revision: 1 } }));
  await page.route("**/api/bookings/assessment-session", (route) => route.fulfill({ status: 204 }));
  let booked = 0;
  await page.route("**/api/bookings/assessments", (route) => { booked++; return route.fulfill({ status: 409, json: {} }); });
  // A fixed morning: an hour more at night is the next day, and the day in the form would then be past.
  const start = Date.parse("2026-12-26T10:00:00+07:00");
  await page.clock.install({ time: start });
  await page.goto("/workshop");
  await page.getByRole("button", { name: /^Repair Assessment/ }).click();
  await page.getByLabel("Time (Vietnam)").selectOption({ index: 1 });
  await page.getByLabel(/Phone number or email/).fill("0900000000");
  await page.getByText("Unsure which service?", { exact: true }).click();
  const field = page.getByLabel("What is wrong with the bike?");
  const warning = page.getByRole("alert").filter({ hasText: "Do not ride it. Bring it in." });
  const confirm = page.getByRole("button", { name: "Book free assessment" });
  await page.clock.pauseAt(start + 3_600_000);

  // "The brakes" alone would warn: it must not while the sentence is still being typed.
  await field.pressSequentially("The brakes are fine, the chain is dry");
  await expect(field).toHaveValue(/dry$/);
  await expect(warning).toHaveCount(0);
  await page.clock.runFor(1000);
  await expect(warning).toHaveCount(0);

  await field.fill("the handlebars are loose");
  await page.clock.runFor(600);
  await expect(warning).toHaveCount(0);
  await page.clock.runFor(300);
  await expect(warning).toBeVisible();
  // The same element stays, so a screen reader says it once.
  const shown = await warning.elementHandle();
  await field.fill("the handlebars are loose and turn");
  await page.clock.runFor(1000);
  expect(await shown!.evaluate((node) => node.isConnected)).toBe(true);
  await field.fill("the chain is dry");
  await expect(warning).toBeVisible();
  await page.clock.runFor(1000);
  await expect(warning).toHaveCount(0);

  await field.fill("the brakes slip");
  await page.getByLabel(/Phone number or email/).focus();
  await expect(warning).toBeVisible();
  await field.fill("the chain is dry");
  await page.clock.runFor(1000);
  await expect(warning).toHaveCount(0);

  // Some phones leave the field focused when a button is pressed.
  await field.fill("the brakes slip");
  await confirm.dispatchEvent("click");
  await page.clock.runFor(100);
  await expect(warning).toBeInViewport();
  expect(booked).toBe(0);
  await page.clock.runFor(1500);
  await confirm.click();
  await expect.poll(() => booked).toBe(1);
});

test("a time chosen before midnight is booked after it, and a day that is over is refused aloud", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  await page.route("**/api/services", (route) => route.fulfill({ json: { stores: [{ id: 1, name_vi: "Tori Hà Nội", name_en: "Tori Hanoi" }], services: [
    { code: "repair-assessment", name_en: "Repair Assessment", name_vi: "Đánh giá sửa chữa", assessment: true, price_vnd: 0, minutes: 30 },
  ] } }));
  // At 23:30 the shop has no time left that day.
  await page.route("**/api/workshop/availability?*", (route) => {
    const day = new URL(route.request().url()).searchParams.get("day");
    return route.fulfill({ json: { starts_at: day === "2026-12-26" ? [] : [`${day}T09:00:00+07:00`], service_revision: 1 } });
  });
  await page.route("**/api/bookings/assessment-session", (route) => route.fulfill({ status: 204 }));
  const booked: string[] = [];
  await page.route("**/api/bookings/assessments", (route) => { booked.push(route.request().postDataJSON().starts_at); return route.fulfill({ status: 409, json: {} }); });
  const start = Date.parse("2026-12-26T23:30:00+07:00");
  await page.clock.install({ time: start });
  await page.goto("/workshop");
  await page.getByRole("button", { name: /^Repair Assessment/ }).click();
  await page.getByLabel("Time (Vietnam)").selectOption({ index: 1 });
  const contact = page.getByLabel(/Phone number or email/);
  const confirm = page.getByRole("button", { name: "Book free assessment" });
  await contact.fill("0900000000");
  await page.clock.pauseAt(start + 3_600_000);
  await contact.fill("0900000001");
  await confirm.click();
  await expect.poll(() => booked).toEqual(["2026-12-27T09:00:00+07:00"]);

  // A page left open for a day: the browser names the earliest day and nothing is sent.
  await page.clock.pauseAt(start + 90_000_000);
  await contact.fill("0900000002");
  await confirm.click();
  const day = page.getByLabel("Date", { exact: true });
  await expect(day).toBeFocused();
  expect(await day.evaluate((input: HTMLInputElement) => [input.min, input.validity.rangeUnderflow])).toEqual(["2026-12-28", true]);
  expect(booked).toHaveLength(1);
});

for (const [locale, copy] of [
  ["vi", { choose: /^Đánh giá sửa chữa/, helper: "Chưa biết chọn gì?", time: "Giờ Việt Nam", contact: /Số điện thoại hoặc email/, field: "Xe bị gì?", confirm: "Đặt lịch đánh giá miễn phí", fault: "phanh khong an", fine: "xich bi kho", warning: "Đừng đạp xe này.", held: "Giờ hẹn của bạn chưa được đặt." }],
  ["en", { choose: /^Repair Assessment/, helper: "Unsure which service?", time: "Time (Vietnam)", contact: /Phone number or email/, field: "What is wrong with the bike?", confirm: "Book free assessment", fault: "the brakes slip", fine: "the chain is dry", warning: "Do not ride it.", held: "Your time is not booked yet." }],
] as const) test(`a press that shows the warning says that nothing is booked (${locale})`, async ({ page }) => {
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  await page.route("**/api/services", (route) => route.fulfill({ json: { stores: [{ id: 1, name_vi: "Tori Hà Nội", name_en: "Tori Hanoi" }], services: [
    { code: "repair-assessment", name_en: "Repair Assessment", name_vi: "Đánh giá sửa chữa", assessment: true, price_vnd: 0, minutes: 30 },
  ] } }));
  await page.route("**/api/workshop/availability?*", (route) => route.fulfill({ json: { starts_at: ["2099-06-01T08:00:00+07:00"], service_revision: 1 } }));
  await page.route("**/api/bookings/assessment-session", (route) => route.fulfill({ status: 204 }));
  let booked = 0;
  await page.route("**/api/bookings/assessments", (route) => { booked++; return route.fulfill({ status: 409, json: {} }); });
  const start = Date.parse("2026-12-26T10:00:00+07:00");
  await page.clock.install({ time: start });
  await page.goto("/workshop");
  await page.getByRole("button", { name: copy.choose }).click();
  await page.getByLabel(copy.time).selectOption({ index: 1 });
  await page.getByLabel(copy.contact).fill("0900000000");
  await page.clock.pauseAt(start + 60_000);
  await page.getByText(copy.helper, { exact: true }).click();
  const field = page.getByLabel(copy.field);
  const confirm = page.getByRole("button", { name: copy.confirm });
  // Part of the alert, so a screen reader hears it with the warning and again when it is added later.
  const warning = page.getByRole("alert").filter({ hasText: copy.warning });
  const held = warning.getByText(copy.held);

  // The press itself brings the warning.
  await field.fill(copy.fault);
  await confirm.dispatchEvent("click");
  await page.clock.runFor(100);
  await expect(held).toBeInViewport();
  await field.fill(copy.fine);
  await page.clock.runFor(1000);
  await expect(warning).toHaveCount(0);

  // The warning came a moment before the press.
  await field.fill(copy.fault);
  await page.getByLabel(copy.contact).focus();
  await expect(warning).toBeVisible();
  await expect(held).toHaveCount(0);
  await confirm.click();
  await page.clock.runFor(100);
  await expect(held).toBeInViewport();
  expect(booked).toBe(0);

  await page.clock.runFor(1500);
  await confirm.click();
  await expect.poll(() => booked).toBe(1);
  await expect(held).toHaveCount(0);
});

test("the assistant may refine the suggestion, never the warning", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  await page.route("**/api/services", (route) => route.fulfill({ json: { stores: [{ id: 1, name_vi: "Tori Hà Nội", name_en: "Tori Hanoi" }], services: [
    { code: "fit-basics", name_en: "Fit Basics", name_vi: "Chỉnh tư thế", assessment: false, price_vnd: 150000, minutes: 30 },
    { code: "quick-check", name_en: "Quick Check", name_vi: "Kiểm tra nhanh", assessment: false, price_vnd: 150000, minutes: 30 },
  ] } }));
  const answers = [{ json: { service: "fit-basics", answered: true } }, { json: { service: "free-bike", answered: true } }, { json: { service: null, answered: true } }];
  const asked: unknown[] = [];
  await page.route("**/api/workshop/suggestion", (route) => { asked.push(route.request().postDataJSON()); return route.fulfill(answers[asked.length - 1]); });
  await page.goto("/workshop");
  await expect(page.getByRole("article")).toHaveCount(2);
  await page.getByText("Unsure which service?", { exact: true }).click();
  const field = page.getByLabel("What is wrong with the bike?");
  const suggestion = page.locator(".workshop-page").getByRole("status");
  const ask = page.getByRole("button", { name: "Ask the assistant" });
  await expect(ask).toHaveCount(0);
  await field.fill("the chain is dry");
  await expect(suggestion).toContainText("Quick Check");
  await ask.click();
  await expect(suggestion).toContainText("Fit Basics");
  // New words drop the old answer; an unknown service or none leaves the plain suggestion.
  for (const words of ["the chain is loose", "the chain is rough"]) {
    await field.fill(words);
    await expect(suggestion).toHaveText(/^Suggested service: Quick Check\. You can choose another service\.$/);
    await ask.click();
    await expect(suggestion).toContainText("The assistant has no other suggestion.");
    await expect(suggestion).toContainText("Quick Check");
  }
  expect(asked).toEqual([{ problem: "the chain is dry" }, { problem: "the chain is loose" }, { problem: "the chain is rough" }]);
  await field.fill("the brakes slip");
  await expect(page.getByRole("alert").filter({ hasText: "Do not ride it. Bring it in." })).toBeVisible();
  await expect(ask).toHaveCount(0);
});

for (const [locale, copy] of [
  ["vi", { field: "Xe bị gì?", chain: "xich bi kho", helper: "Chưa biết chọn gì?", ask: "Hỏi trợ lý", sends: "Khi bạn hỏi trợ lý, nội dung này được gửi đến Anthropic.", silent: "Trợ lý hiện chưa trả lời được.", none: "Trợ lý không có gợi ý khác." }],
  ["en", { field: "What is wrong with the bike?", chain: "the chain is dry", helper: "Unsure which service?", ask: "Ask the assistant", sends: "If you ask the assistant, these words are sent to Anthropic.", silent: "The assistant cannot answer right now.", none: "The assistant has no other suggestion." }],
] as const) test(`the assistant says where the words go and does not pass a failure off as an answer (${locale})`, async ({ page }) => {
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  await page.route("**/api/services", (route) => route.fulfill({ json: { stores: [{ id: 1, name_vi: "Tori Hà Nội", name_en: "Tori Hanoi" }], services: [
    { code: "quick-check", name_en: "Quick Check", name_vi: "Kiểm tra nhanh", assessment: false, price_vnd: 150000, minutes: 30 },
  ] } }));
  const answers: [Parameters<Route["fulfill"]>[0], string][] = [
    [{ json: { service: null, answered: false } }, copy.silent], [{ status: 429, json: {} }, copy.silent], [{ json: { service: null, answered: true } }, copy.none],
  ];
  let asked = 0;
  await page.route("**/api/workshop/suggestion", (route) => route.fulfill(answers[asked++][0]));
  await page.goto("/workshop");
  await expect(page.getByRole("article")).toHaveCount(1);
  await page.getByText(copy.helper, { exact: true }).click();
  const suggestion = page.locator(".workshop-page").getByRole("status");
  const ask = page.getByRole("button", { name: copy.ask });
  await expect(page.getByText(copy.sends)).toHaveCount(0);
  for (const [at, [, sentence]] of answers.entries()) {
    await page.getByLabel(copy.field).fill(copy.chain + "!".repeat(at));
    await expect(page.getByText(copy.sends)).toBeVisible();
    await expect(ask).toHaveAccessibleDescription(copy.sends);
    await ask.click();
    await expect(suggestion).toContainText(sentence);
    await expect(suggestion.getByText(sentence === copy.none ? copy.silent : copy.none)).toHaveCount(0);
  }
  expect(asked).toBe(3);
});

test("store staff creates a new repair quote version", async ({ page, baseURL }) => {
  await page.addInitScript(() => { localStorage.setItem("tori-locale", "en"); });
  const line = { kind: "labour", description: "Adjust rear brake", amount_vnd: 150000, minutes: 15 };
  await page.route("**/*", (route) => new URL(route.request().url()).origin === baseURL ? route.fallback() : route.abort());
  await page.route("**/api/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/me") return route.fulfill({ json: { role: "staff", email: "staff@example.test" } });
    if (path === "/api/admin/workshop/assessments") return route.fulfill({ json: [{ id: "assessment", service_code: "repair-assessment", starts_at: "2099-06-01T08:00:00+07:00", state: "completed" }] });
    if (path.endsWith("/quote")) return route.fulfill({ json: null });
    if (path.endsWith("/quotes")) {
      expect(route.request().postDataJSON()).toEqual({ previous_version: 0, reason: "Inspection complete", starts_at: "2099-06-01T09:00:00+07:00", lines: [line] });
      return route.fulfill({ status: 201, json: { version: 1, reason: "Inspection complete", starts_at: "2099-06-01T09:00:00+07:00", minutes_remaining: 15, total_vnd: 150000, previous_accepted_version: null, lines: [line], added: [line], removed: [], complete: true, decision: null, held_parts: [], consumed_parts: [] } });
    }
    return route.fulfill({ status: 404 });
  });
  await page.goto("/admin/workshop/assessments");
  const listed = page.waitForRequest((request) => request.url().includes("assessments?view=completed&offset=0"));
  await page.getByRole("tab", { name: "Inspected" }).click();
  await listed;
  await page.getByRole("button", { name: /Completed/ }).click();
  await page.getByLabel("Reason for scope or changes").fill("Inspection complete");
  await page.getByLabel("Proposed repair start (Vietnam)").fill("2099-06-01T09:00");
  await page.getByRole("button", { name: "Add labour" }).click();
  await expect(page.getByLabel("Description")).toHaveAccessibleDescription("Do not write the customer's name or phone number.");
  await page.getByLabel("Description").fill(line.description);
  await page.getByLabel("Line total (VND)").fill("150000");
  await page.getByRole("button", { name: "Send new version" }).click();
  await expect(page.getByText("Awaiting a decision for this version.")).toBeVisible();
  await expect(page.getByText(/Adjust rear brake/)).toBeVisible();
});

for (const finished of [true, false]) test(`resumed repair records work with finished=${finished}`, async ({ page, baseURL }) => {
  await page.addInitScript(() => { localStorage.setItem("tori-locale", "en"); });
  const part = { variant_id: 41, lot: "CABLE-A", quantity: 1 };
  const quote = {
    version: 5, reason: "Resume work", starts_at: "2099-06-01T09:00:00+07:00", minutes_remaining: 35, total_vnd: 150000,
    previous_accepted_version: 4, lines: [{ kind: "part", description: "Brake cable", amount_vnd: 50000, part, fit_evidence_id: 101 }],
    added: [], removed: [], complete: true, decision: "accepted", work_state: "booked", held_parts: finished ? [part] : [], consumed_parts: [part],
  };
  await page.route("**/*", (route) => new URL(route.request().url()).origin === baseURL ? route.fallback() : route.abort());
  let writes = 0;
  await page.route("**/api/**", (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/me") return route.fulfill({ json: { role: "staff", email: "staff@example.test" } });
    if (path === "/api/admin/workshop/assessments") return route.fulfill({ json: [{ id: "assessment", service_code: "repair-assessment", starts_at: quote.starts_at, state: "completed" }] });
    if (path.endsWith("/quote")) return route.fulfill({ json: quote });
    if (path.endsWith("/repair-work")) {
      writes++;
      expect(route.request().postDataJSON()).toEqual({ version: 5, minutes_worked: 15, finished, used_parts: finished ? [part] : [] });
      return route.fulfill({ json: { ...quote, work_state: "paused", minutes_remaining: 20 } });
    }
    return route.fulfill({ status: 404 });
  });
  await page.goto("/admin/workshop/assessments");
  const open = page.getByRole("button", { name: /Completed/ });
  await open.press("Enter");
  const heading = page.getByRole("heading", { name: "Repair assessment assessme" });
  await expect(heading).toBeFocused();
  await expect(heading).toBeInViewport();
  await expect(page.getByText("The customer approved this version.")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Parts already consumed" })).toBeVisible();
  await expect(page.getByText("Variant #41 · Lot CABLE-A · ×1", { exact: true })).toBeVisible();
  await expect(page.getByText("No parts currently held for this work.")).toHaveCount(finished ? 0 : 1);
  await expect(page.getByLabel(/Used quantity/)).toHaveCount(finished ? 1 : 0);
  await page.getByLabel("Minutes worked").fill("15");
  const save = page.getByRole("button", { name: "Record work" });
  const checkbox = page.getByRole("checkbox", { name: /Repair finished/ });
  await expect(checkbox).not.toBeChecked();
  if (finished) await checkbox.check();
  page.once("dialog", async (dialog) => {
    expect(dialog.message()).toContain(finished ? "Finish this repair?" : "Pause this repair?");
    if (finished) expect(dialog.message()).toContain("Variant #41 · Lot CABLE-A: used 0/1");
    await dialog.dismiss();
  });
  await save.click();
  expect(writes).toBe(0);
  if (finished) await page.getByLabel(/Used quantity/).fill("1");
  page.once("dialog", (dialog) => dialog.accept());
  await save.click();
  await expect(page.getByText(/20 min remaining/)).toBeVisible();
  expect(writes).toBe(1);
});

for (const [locale, save, answers] of [
  ["vi", "Lưu công việc", [/Mới qua 5 phút kể từ lúc được phép làm \(.*09:00.*\).*09:26/, /0 phút thì chưa có việc nào.*14:00/, /Khách đã duyệt 35 phút/, /nhiều hơn số đang giữ/, /Hãy nhập số phút đã làm, vì/]],
  ["en", "Record work", [/Only 5 min have passed.*9:00 AM.*9:26 AM/, /there is no work to save yet.*2:00 PM/, /approved 35 min/, /More parts were entered/, /Enter the minutes worked: parts/]],
] as const) test(`refused repair work names its reason and the allowed time in ${locale}`, async ({ page }) => {
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  const booking = { id: "booking", service_code: "repair-assessment", name: "Repair Assessment", store_id: 1, starts_at: "2099-06-01T02:00:00Z", state: "completed", revision: 3, contact: "0901234567" };
  const quote = {
    version: 1, reason: "Fix", starts_at: "2099-06-01T07:00:00Z", minutes_remaining: 35, total_vnd: 150000, previous_accepted_version: null,
    lines: [{ kind: "labour", description: "Brake", amount_vnd: 150000, minutes: 35 }], added: [], removed: [], complete: true, decision: "accepted", work_state: "booked", held_parts: [], consumed_parts: [],
  };
  const details = [
    { code: "repair_work_over_clock", minutes: 5, since: "2099-06-01T02:00:20Z", allowed_from: "2099-06-01T02:25:20Z" },
    { code: "repair_work_not_begun", allowed_from: "2099-06-01T07:00:00Z" },
    { code: "repair_work_over_quote", minutes: 35 }, { code: "repair_work_parts_not_held" }, { code: "repair_work_minutes_missing" },
  ];
  let sent = 0;
  await page.route("**/api/**", (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/me") return route.fulfill({ json: { email: "staff@example.test", role: "staff" } });
    if (path === "/api/admin/workshop/assessments") return route.fulfill({ json: [booking] });
    if (path.endsWith("/quote")) return route.fulfill({ json: quote });
    if (path.endsWith("/repair-work")) return route.fulfill({ status: 409, json: { detail: details[sent++] } });
    return route.fulfill({ json: [] });
  });
  await page.goto("/admin/workshop/assessments");
  await page.getByRole("button", { name: /0901234567/ }).click();
  page.on("dialog", (dialog) => dialog.accept());
  for (const answer of answers) {
    await page.getByRole("button", { name: save }).click();
    await expect(page.getByRole("alert").filter({ hasText: answer })).toBeVisible();
  }
});

test("a paid visit leaves the cart unchanged when the server refuses to add it", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  const slot = "2099-06-01T08:00:00+07:00";
  const writes: unknown[] = [];
  await page.route("**/api/services", (route) => route.fulfill({ json: {
    services: [{ code: "quick-check", name_en: "Quick Check", name_vi: "Kiểm tra nhanh", minutes: 30, assessment: false, price_vnd: 190000 }],
    stores: [{ id: 1, name_en: "Tori Hanoi", name_vi: "Tori Hà Nội" }],
  } }));
  await page.route("**/api/workshop/availability?*", (route) => route.fulfill({ json: { starts_at: [slot], service_revision: 1 } }));
  await page.route("**/api/cart", (route) => route.fulfill({ json: { checkout_id: "checkout", revision: 3 } }));
  await page.route("**/api/cart/services", (route) => {
    writes.push(route.request().postDataJSON());
    return route.fulfill({ status: 409, json: { detail: { code: "workshop_unavailable" } } });
  });
  await page.goto("/workshop");
  await page.getByRole("button", { name: /^Quick Check/ }).click();
  const submit = page.getByRole("button", { name: "Add service to cart" });
  await expect(submit).toBeDisabled();
  expect(writes).toEqual([]);
  await page.getByLabel("Time (Vietnam)").selectOption(slot);
  await submit.click();
  await expect(page.getByRole("alert")).toContainText("That time is no longer available");
  await expect(page).toHaveURL(/\/workshop$/);
  expect(writes).toEqual([{ checkout_id: "checkout", revision: 3, store_id: 1, starts_at: slot, service: "quick-check" }]);
});

test("a completed workshop visit leads with the service and status and has one exit", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  await page.route("**/api/bookings/complete", (route) => route.fulfill({ json: {
    id: "complete", service_code: "assembly", name: "Bike assembly", state: "completed", store_name_en: "Tori Hanoi",
    starts_at: "2099-06-01T08:00:00+07:00", ends_at: "2099-06-01T08:30:00+07:00",
  } }));
  await page.goto("/workshop/bookings/complete");
  const appointment = page.getByRole("region", { name: "Workshop booking" });
  const record = appointment.getByRole("article");
  await expect(record).toHaveText(/Bike assembly\s*Completed.*Vietnam time\s*Tori Hanoi/);
  await expect(appointment.getByRole("link", { name: "Back to workshop" })).toHaveCount(1);
  await expect(appointment.getByRole("button", { name: "Reschedule" })).toHaveCount(0);
});

test("a refused reschedule keeps the current visit and refreshes times only on request", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  const slot = "2099-06-01T09:00:00+07:00";
  let reads = 0;
  let writes = 0;
  await page.route("**/api/bookings/visit", (route) => route.fulfill({ json: {
    id: "visit", service_code: "assembly", name: "Bike assembly", state: "booked", store_name_en: "Tori Hanoi", store_id: 1, revision: 1,
    starts_at: "2099-06-01T08:00:00+07:00", ends_at: "2099-06-01T08:30:00+07:00",
  } }));
  await page.route("**/api/workshop/availability?*", (route) => {
    reads++;
    return route.fulfill({ json: { starts_at: [slot], service_revision: 1 } });
  });
  await page.route("**/api/bookings/visit/reschedule", (route) => {
    writes++;
    return route.fulfill({ status: 409, json: { detail: { code: "workshop_unavailable" } } });
  });
  await page.goto("/workshop/bookings/visit");
  await page.getByRole("button", { name: "Reschedule" }).press("Enter");
  await page.getByLabel("Time (Vietnam)").selectOption(slot);
  await page.getByRole("button", { name: "Confirm time" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "Could not update booking." })).toContainText("That time is no longer available.");
  await expect(page.getByText(/8:00\s?[–-]\s?8:30/)).toBeVisible();
  await page.getByRole("button", { name: "Refresh times" }).press("Enter");
  await expect.poll(() => reads).toBe(2);
  expect(writes).toBe(1);
  await expect(page.getByRole("button", { name: "Confirm time" })).toBeDisabled();
});

for (const locale of ["vi", "en"]) {
  const vi = locale === "vi";
  const path = "/admin/workshop/assessments";
  const visit = {
    id: "a2b3c4d5-6da9-4daf-8a83-56dace17bf45", name: "Repair assessment", name_en: "Repair assessment", name_vi: "Đánh giá sửa chữa",
    service_code: "repair-assessment", state: "completed", store_id: 1, revision: 3, contact: "visit@example.test",
    starts_at: "2030-01-04T17:15:00Z", ends_at: "2030-01-04T17:45:00Z", payment: "due",
  };

  test(`staff assessments groups Vietnam dates and restores selection in ${locale}`, async ({ page }) => {
    const first = { ...visit, id: "a-first", contact: null, starts_at: "2030-01-04T16:30:00Z" };
    const sameDay = { ...visit, id: "b-same", contact: null, starts_at: "2030-01-05T06:00:00Z" };
    await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.route("**/api/**", async (route) => {
      const url = new URL(route.request().url());
      if (url.pathname === "/api/me") return route.fulfill({ json: { role: "staff", email: "staff@example.test" } });
      if (url.pathname === `/api${path}`) return route.fulfill({ json: url.searchParams.get("offset") === "50" ? [first, visit, sameDay] : Array.from({ length: 50 }, (_, index) => ({ ...visit, id: `previous-${index}`, contact: null })) });
      if (url.pathname.endsWith("/quote")) return route.fulfill({ json: null });
      return route.fulfill({ json: [] });
    });
    await page.goto(path);
    const main = page.getByRole("main");
    const tab = main.getByRole("tab", { name: vi ? "Đã kiểm tra" : "Inspected" });
    await tab.press("Enter");
    const next = main.getByRole("button", { name: vi ? "Trang sau" : "Next page" });
    await expect(next).toBeEnabled();
    await next.press("Enter");
    const row = main.getByRole("button", { name: /visit@example.test/ });
    await expect(row).toHaveAccessibleName(vi ? /Mở lịch hẹn.*visit@example.test.*Chưa thu/ : /Open booking.*visit@example.test.*Not paid/);
    await expect(main.locator('.staff-assessment-day:has(time[datetime="2030-01-04"]) li')).toHaveCount(1);
    await expect(main.locator('.staff-assessment-day:has(time[datetime="2030-01-05"]) li')).toHaveCount(2);
    await row.press("Enter");
    const heading = main.getByRole("heading", { name: /a2b3c4d5/ });
    await expect(heading).toBeFocused();
    const compact = page.viewportSize()!.width < 1024;
    if (compact) await expect(tab).toBeHidden();
    else await expect(row).toHaveAttribute("aria-pressed", "true");
    await expect(main.locator(`article time[datetime="${visit.starts_at}"]`)).toBeVisible();
    await main.getByRole("button", { name: vi ? "Về danh sách lịch hẹn" : "Back to visits" }).press("Enter");
    await expect(row).toBeFocused();
    await expect(tab).toHaveAttribute("aria-selected", "true");
    await expect(main.getByRole("button", { name: vi ? "Trang trước" : "Previous page" })).toBeEnabled();
  });

  test(`staff assessments retries scoped reads and keeps refusals private in ${locale}`, async ({ page }) => {
    await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
    const linked = "0389c140-6da9-4daf-8a83-56dace17bf45";
    const leaked = "private-contact@example.test";
    let linkRestored = false;
    let listRestored = false;
    let writes = 0;
    await page.route("**/api/**", async (route) => {
      const url = new URL(route.request().url());
      if (route.request().method() !== "GET") writes++;
      if (url.pathname === "/api/me") return route.fulfill({ json: { role: "staff", email: "staff@example.test" } });
      if (url.pathname !== `/api${path}`) return route.fulfill({ json: [] });
      if (url.searchParams.has("visit")) {
        expect(url.searchParams.get("visit")).toBe(linked);
        return linkRestored ? route.fulfill({ json: [] }) : route.fulfill({ status: 403, json: { detail: leaked } });
      }
      expect(url.searchParams.get("view")).toBe("completed");
      expect(url.searchParams.get("offset")).toBe("0");
      return listRestored ? route.fulfill({ json: [visit] }) : route.fulfill({ status: 503, json: {} });
    });
    await page.goto(`${path}?visit=${linked}`);
    const main = page.getByRole("main");
    const pane = main.locator(".staff-assessment-detail");
    const retry = vi ? "Thử lại" : "Retry";
    await expect(pane.getByRole("alert")).toContainText(vi ? "Bạn không có quyền" : "You don’t have access");
    await expect(main.getByText(leaked)).toHaveCount(0);
    await expect(pane.getByRole("link", { name: vi ? "Liên kết lịch hẹn cho khách" : "Customer booking link" })).toHaveCount(0);
    linkRestored = true;
    await pane.getByRole("button", { name: retry }).press("Enter");
    await expect(pane.getByText(vi ? "Không tìm thấy lịch hẹn" : "Booking unavailable")).toBeVisible();
    await pane.getByRole("button", { name: vi ? "Về danh sách lịch hẹn" : "Back to visits" }).press("Enter");
    await expect(main.getByRole("alert")).toContainText(vi ? "Không tải được lịch hẹn" : "Could not load visits");
    listRestored = true;
    await main.getByRole("button", { name: retry }).press("Enter");
    await expect(main.getByRole("button", { name: /visit@example.test/ })).toBeVisible();
    expect(writes).toBe(0);
  });

  test(`staff assessments opens an off-page visit and keeps quote input on refusal in ${locale}`, async ({ page }) => {
    await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
    let quoteRestored = false;
    let writes = 0;
    await page.route("**/api/**", async (route) => {
      const url = new URL(route.request().url());
      if (url.pathname === "/api/me") return route.fulfill({ json: { role: "staff", email: "staff@example.test" } });
      if (url.pathname === `/api${path}`) return route.fulfill({ json: url.searchParams.get("visit") === visit.id ? [visit] : [] });
      if (url.pathname.endsWith("/quote")) return quoteRestored ? route.fulfill({ json: null }) : route.fulfill({ status: 503, json: {} });
      if (url.pathname.endsWith("/quotes")) {
        writes++;
        return route.fulfill({ status: 422, json: {} });
      }
      return route.fulfill({ json: [] });
    });
    await page.goto(`${path}?visit=${visit.id}`);
    const pane = page.locator(".staff-assessment-detail");
    await expect(pane.getByRole("heading", { name: /a2b3c4d5/ })).toBeFocused();
    await expect(pane.getByRole("alert")).toContainText(vi ? "Không tải được báo giá" : "Could not load the quote");
    quoteRestored = true;
    await pane.getByRole("button", { name: vi ? "Thử lại" : "Retry" }).press("Enter");
    const reason = pane.getByLabel(vi ? "Lý do cho phạm vi hoặc thay đổi" : "Reason for scope or changes");
    await reason.fill("Brake check");
    await pane.getByRole("button", { name: vi ? "Gửi phiên bản mới" : "Send new version" }).press("Enter");
    await expect(pane.getByRole("alert")).toContainText(vi ? "Hãy kiểm tra số tiền" : "Check the amounts");
    await expect(reason).toHaveValue("Brake check");
    expect(writes).toBe(1);
  });
}
