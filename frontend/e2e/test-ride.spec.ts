import { expect, test } from "@playwright/test";

function vietnamDay(offsetDays: number) {
  const date = new Date(Date.now() + offsetDays * 86_400_000);
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Ho_Chi_Minh",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(date);
}

test("books, reschedules, and cancels a test ride on live stack without guest 401s", async ({ page, request }, testInfo) => {
  const isPhone = testInfo.project.name === "phone";
  const locale = isPhone ? "vi" : "en";
  const vi = locale === "vi";
  const unauthorized: string[] = [];
  const consoleErrors: string[] = [];

  page.on("response", (response) => {
    if (response.status() === 401) unauthorized.push(response.url());
  });
  page.on("console", (message) => {
    if (message.type() === "error") consoleErrors.push(message.text());
  });

  await page.emulateMedia({ colorScheme: isPhone ? "dark" : "light", reducedMotion: "reduce" });
  await page.addInitScript((value) => { localStorage.setItem("tori-locale", value); }, locale);

  const day = vietnamDay(isPhone ? 4 : 3);
  await page.goto("/test-ride?store=hcmc");
  await expect(page.getByRole("heading", { name: vi ? "Đặt lịch thử xe" : "Book a test ride" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);

  const dateInput = page.getByLabel(vi ? "Ngày hẹn" : "Date", { exact: true });
  await dateInput.fill(day);

  const timeSelect = page.getByLabel(vi ? "Giờ Việt Nam" : "Time (Vietnam)");
  await expect(timeSelect).toBeEnabled();
  const slotValues = await timeSelect.locator("option").evaluateAll((options) =>
    options.map((option) => (option as HTMLOptionElement).value).filter(Boolean),
  );
  expect(slotValues.length).toBeGreaterThanOrEqual(4);
  const firstSlot = slotValues[0];
  const secondSlot = slotValues[3];

  const storeId = await page.getByRole("combobox", { name: vi ? "Cửa hàng" : "Store", exact: true }).inputValue();
  await timeSelect.selectOption(firstSlot);
  await page.getByLabel(vi ? /^Số điện thoại hoặc email/ : /^Phone number or email/).fill(
    isPhone ? "phone-rider@example.test" : "desktop-rider@example.test",
  );
  // Confirm zero 401s or console errors on the public /test-ride page before booking.
  expect(unauthorized).toEqual([]);
  expect(consoleErrors).toEqual([]);
  await page.getByRole("button", { name: vi ? "Xác nhận giờ hẹn" : "Confirm time" }).click();

  await expect(page).toHaveURL(/\/workshop\/bookings\/[0-9a-f-]+$/);
  await expect(page.getByText(vi ? "Miễn phí." : "Free.", { exact: true })).toBeVisible();
  await expect(
    page.getByText(vi ? /Thư nhắc lịch hẹn sẽ gửi vào/ : /A reminder email is scheduled for/),
  ).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);

  // GuestDone probes /api/me on the private booking page to decide whether to show "Done on this computer".
  expect(unauthorized.filter((url) => !url.endsWith("/api/me"))).toEqual([]);
  const back = page.getByRole("link", { name: vi ? "Quay lại đặt lịch thử xe" : "Back to test rides" });
  await expect(back).toHaveAttribute("href", "/test-ride?store=hcmc");
  await page.screenshot({ path: testInfo.outputPath("booking.png") });
  await back.press("Enter");
  await expect(page).toHaveURL(/\/test-ride\?store=hcmc$/);
  await page.goBack();

  // Reschedule to a later slot and confirm the old slot reopens immediately.
  await page.getByRole("button", { name: vi ? "Đổi lịch" : "Reschedule" }).click();
  const moveForm = page.locator("form.workshop-form");
  await moveForm.getByLabel(vi ? "Ngày hẹn" : "Date", { exact: true }).fill(day);
  const moveTime = moveForm.getByLabel(vi ? "Giờ Việt Nam" : "Time (Vietnam)");
  await expect(moveTime).toBeEnabled();
  await moveTime.selectOption(secondSlot);
  await moveForm.getByRole("button", { name: vi ? "Xác nhận giờ hẹn" : "Confirm time" }).click();

  await expect(moveForm).toHaveCount(0);
  await expect(
    page.getByText(vi ? /Thư nhắc lịch hẹn sẽ gửi vào/ : /A reminder email is scheduled for/),
  ).toBeVisible();
  const afterMove = await (
    await request.get(`/api/workshop/availability?store_id=${storeId}&day=${day}&service=test-ride`)
  ).json();
  expect(afterMove.starts_at).toContain(firstSlot);
  expect(afterMove.starts_at).not.toContain(secondSlot);

  // Cancel the booking and confirm reminder cancellation notice + slot reopened.
  await page.getByRole("button", { name: vi ? "Hủy lịch hẹn" : "Cancel booking" }).click();
  const dialog = page.getByRole("alertdialog");
  await dialog.getByRole("button", { name: vi ? "Hủy lịch hẹn" : "Cancel booking" }).click();

  await expect(page.getByRole("status").getByText(vi ? "Đã hủy" : "Cancelled", { exact: true })).toBeVisible();
  await expect(
    page.getByText(
      vi
        ? "Thư nhắc cho lịch thử xe đã hủy này sẽ không được gửi."
        : "No reminder email will be sent for this cancelled ride.",
    ),
  ).toBeVisible();
  const afterCancel = await (
    await request.get(`/api/workshop/availability?store_id=${storeId}&day=${day}&service=test-ride`)
  ).json();
  expect(afterCancel.starts_at).toContain(secondSlot);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});

test("account page lists test rides with the localized handlebar and a booking link", async ({ page, request, baseURL, isMobile }, info) => {
  expect((await request.get("/api/me/test-rides")).status()).toBe(401);
  const locale = isMobile ? "vi" : "en";
  await page.emulateMedia({ colorScheme: isMobile ? "dark" : "light", reducedMotion: "reduce" });
  await page.addInitScript((value) => { localStorage.setItem("tori-locale", value); }, locale);
  await page.route("**/*", (route) => new URL(route.request().url()).origin === baseURL ? route.fallback() : route.abort());
  await page.route("**/api/**", (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/me") return route.fulfill({ json: { email: "rider@example.test", role: "customer" } });
    if (path === "/api/me/orders") return route.fulfill({ json: [] });
    if (path === "/api/me/rewards") return route.fulfill({ json: { balance: 0, terms: null, waiting: [], next_expiry: null, entries: [] } });
    if (path === "/api/me/trade-ins") return route.fulfill({ json: [] });
    if (path === "/api/stores") return route.fulfill({ json: [{ id: 1, code: "hcmc", name_vi: "Tori TP. HCM", name_en: "Tori HCMC" }] });
    if (path === "/api/me/test-rides") {
      return route.fulfill({
        json: [
          {
            id: "ride-1",
            store_name_en: "Tori HCMC",
            store_name_vi: "Tori TP. HCM",
            starts_at: "2099-06-01T08:00:00+07:00",
            ends_at: "2099-06-01T08:30:00+07:00",
            state: "booked",
            visit: { name_en: "Brompton C Line", name_vi: "Brompton C Line", size: "High handlebar", finish: "Matt Black" },
          },
        ],
      });
    }
    return route.fulfill({ status: 404, json: { detail: { code: "not_found" } } });
  });

  await page.goto("/account");
  await expect(page.getByRole("heading", { name: isMobile ? "Lịch thử xe của bạn" : "Your test rides" })).toBeVisible();
  const ride = page.getByRole("link", { name: isMobile ? "Brompton C Line · Tay lái Cao, Matt Black" : "Brompton C Line · Handlebar High, Matt Black", exact: true });
  await expect(ride).toHaveAttribute("href", "/workshop/bookings/ride-1");
  await expect(page.getByText(isMobile ? "Đã đặt" : "Booked", { exact: true })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await ride.scrollIntoViewIfNeeded();
  await page.screenshot({ path: info.outputPath("account-ride.png") });
});
