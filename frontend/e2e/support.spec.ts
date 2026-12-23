import { expect, test } from "@playwright/test";

for (const colorScheme of ["light", "dark"] as const) {
  test("Support queue, reconnect, claim and hours in " + colorScheme, async ({ page }, info) => {
    const vi = colorScheme === "light";
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    await page.addInitScript(locale => localStorage.setItem("tori-locale", locale), vi ? "vi" : "en");
    const thread = { id: "a12345", assigned: false, closed: false, position: 2, created_at: "2026-12-17T00:00:00Z" };
    let role = "customer";
    let hours = { revision: 0, week: Array(7).fill(null), holidays: {} };
    const messages: { body: string; staff: boolean; seq: number; sent_at: string }[] = [];
    const cursors: number[] = [];
    await page.route("**/api/me", route => route.fulfill({ json: { role, email: "admin@example.test" } }));
    await page.route("**/api/support/**", route => {
      const req = route.request();
      const url = new URL(req.url());
      if (url.pathname.endsWith("/hours")) {
        if (req.method() === "PUT") hours = req.postDataJSON();
        return route.fulfill({ json: hours });
      }
      if (req.method() === "POST") {
        if (url.pathname.endsWith("/claim")) thread.assigned = true;
        else if (url.pathname.endsWith("/close")) thread.closed = true;
        else messages.push({ body: req.postDataJSON().body, staff: role === "admin", seq: messages.length + 1, sent_at: thread.created_at });
        return route.fulfill({ json: thread });
      }
      if (url.pathname.endsWith("/messages")) {
        const after = Number(url.searchParams.get("after"));
        cursors.push(after);
        return route.fulfill({ json: { thread, messages: messages.slice(after) } });
      }
      return route.fulfill({ json: { role, order_id: null, threads: messages.length ? [thread] : [], open: false, next_open: "2026-12-18T02:00:00Z" } });
    });
    async function capture(name: string) {
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
      await expect(page.locator("html")).toHaveAttribute("data-theme", colorScheme);
      await page.screenshot({ path: info.outputPath(name + ".png"), fullPage: true });
    }
    await page.goto("/account/login");
    await page.goto("/support");
    await expect(page).toHaveURL(/\/support$/);
    await expect(page.getByText(/Mở lại|Next opening/)).toBeVisible();
    const message = page.getByRole("textbox", { name: vi ? "Tin nhắn" : "Message" });
    await message.fill("City bike");
    await page.getByRole("button", { name: vi ? "Gửi" : "Send", exact: true }).press("Enter");
    await expect(page.getByRole("log")).toContainText("City bike");
    await expect.poll(() => cursors.includes(1), { timeout: 8000 }).toBeTruthy();
    await capture("queue");
    role = "admin";
    await page.goto("/admin/support");
    await page.getByRole("button", { name: /Vị trí chờ|Queue position/ }).click();
    await expect(message).toHaveCount(0);
    await page.getByRole("button", { name: vi ? "Tiếp nhận" : "Claim chat" }).press("Enter");
    await expect(page.getByRole("log")).toContainText("City bike");
    await message.fill("Hello");
    await page.getByRole("button", { name: vi ? "Gửi" : "Send", exact: true }).click();
    await expect(page.getByRole("log")).toContainText("Hello");
    await page.locator(".support-editor summary").press("Enter");
    await page.getByRole("switch", { name: vi ? "Thứ Hai" : "Monday" }).click();
    const times = page.locator("input[type=time]");
    await times.first().fill("09:00");
    await times.last().fill("17:00");
    await page.locator("input[type=date]").fill("2026-12-25");
    await page.getByRole("button", { name: vi ? "Thêm ngày" : "Add date" }).click();
    await page.getByRole("button", { name: vi ? "Lưu lịch" : "Save hours" }).click();
    await expect(page.getByText(/Đã lưu lịch|Hours saved/)).toBeVisible();
    expect(hours.holidays).toEqual({ "2026-12-25": null });
    expect(hours.week[0]).toEqual({ start: "09:00", end: "17:00" });
    await capture("admin");
    role = "customer";
    await page.goto("/support");
    await page.getByRole("button", { name: /nhân viên|team member/ }).click();
    await expect(page.getByRole("log").getByText("Hello")).toHaveCount(1);
    await capture("assigned");
    await page.getByRole("button", { name: vi ? "Kết thúc" : "End chat" }).click();
    await expect(message).toHaveCount(0);
  });
}
