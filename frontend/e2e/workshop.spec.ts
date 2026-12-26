import { expect, test } from "@playwright/test";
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
    await expect(page.getByRole("heading", { name: "Workshop", exact: true })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(await page.evaluate(() => innerWidth));
    await painted(page);
    await page.screenshot({ path: testInfo.outputPath("workshop.png") });
    const choose = page.getByRole("button", { name: "Choose Repair Assessment" });
    await choose.focus();
    await page.keyboard.press("Enter");
    await page.getByLabel("Date", { exact: true }).fill("2099-06-01");
    await page.getByLabel("Time (Vietnam)").selectOption(slot);
    await page.getByLabel(/^Phone number or email/).fill("0901234567");
    await page.getByRole("button", { name: "Confirm time" }).click();
    await expect(page).toHaveURL(/\/workshop\/bookings\/assessment$/);
    await expect(page.getByText(/^Jun 1, 2099, 8:00\s?[–-]\s?8:30\sAM · Vietnam time$/)).toBeVisible();
    await expect(page.getByText("Pay at the store")).toBeVisible();
    await expect(page.getByText(/Price change:.*0/)).toBeVisible();
    await expect(page.getByText("Supplier substitution")).toBeVisible();
    // In the scope, the added and the removed parts: name, price and quantity, nothing internal.
    await expect(page.getByRole("listitem").filter({ hasText: /^Brake cable · ₫\s?100,000 · ×1$/ })).toHaveCount(3);
    await expect(page.getByText(/Variant|Lot |CABLE-|[Ff]it evidence/)).toHaveCount(0);
    await page.getByRole("button", { name: "Approve version 3" }).click();
    await expect(page.getByText("You approved this exact version.")).toBeVisible();
    expect(checkoutRequests).toEqual([]);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(await page.evaluate(() => innerWidth));
    await page.screenshot({ path: testInfo.outputPath("consent.png") });
  });
}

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

test("resumed repair reports elapsed work without resubmitting consumed parts", async ({ page, baseURL }) => {
  await page.addInitScript(() => { localStorage.setItem("tori-locale", "en"); });
  const part = { variant_id: 41, lot: "CABLE-A", quantity: 1 };
  const quote = {
    version: 5, reason: "Resume work", starts_at: "2099-06-01T09:00:00+07:00", minutes_remaining: 35, total_vnd: 150000,
    previous_accepted_version: 4, lines: [{ kind: "part", description: "Brake cable", amount_vnd: 50000, part, fit_evidence_id: 101 }],
    added: [], removed: [], complete: true, decision: "accepted", work_state: "booked", held_parts: [], consumed_parts: [part],
  };
  await page.route("**/*", (route) => new URL(route.request().url()).origin === baseURL ? route.fallback() : route.abort());
  await page.route("**/api/**", (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/me") return route.fulfill({ json: { role: "staff", email: "staff@example.test" } });
    if (path === "/api/admin/workshop/assessments") return route.fulfill({ json: [{ id: "assessment", service_code: "repair-assessment", starts_at: quote.starts_at, state: "completed" }] });
    if (path.endsWith("/quote")) return route.fulfill({ json: quote });
    if (path.endsWith("/repair-work")) {
      expect(route.request().postDataJSON()).toEqual({ version: 5, minutes_worked: 15, finished: false, used_parts: [] });
      return route.fulfill({ json: { ...quote, work_state: "paused", minutes_remaining: 20 } });
    }
    return route.fulfill({ status: 404 });
  });
  await page.goto("/admin/workshop/assessments");
  await page.getByRole("button", { name: /Completed/ }).click();
  await expect(page.getByRole("heading", { name: "Parts already consumed" })).toBeVisible();
  await expect(page.getByText("Variant #41 · Lot CABLE-A · ×1", { exact: true })).toBeVisible();
  await expect(page.getByRole("listitem").filter({ hasText: /Brake cable.*×1 · Variant #41 · Lot CABLE-A · Fit evidence #101/ })).toBeVisible();
  await expect(page.getByText("The customer approved this version.")).toBeVisible();
  await expect(page.getByText(/You approved/)).toHaveCount(0);
  await expect(page.getByText("No parts currently held for this work.")).toBeVisible();
  await expect(page.getByLabel(/Used quantity/)).toHaveCount(0);
  await page.getByLabel("Minutes worked").fill("15");
  await page.getByRole("button", { name: "Record work" }).click();
  await expect(page.getByText(/20 min remaining/)).toBeVisible();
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
  for (const answer of answers) {
    await page.getByRole("button", { name: save }).click();
    await expect(page.getByRole("alert").filter({ hasText: answer })).toBeVisible();
  }
});
