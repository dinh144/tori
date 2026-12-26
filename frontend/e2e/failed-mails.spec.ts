import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { join } from "node:path";
import { painted } from "./painted";

const id = (letter: string) => `${letter}0000000-0000-4000-8000-000000000001`;
const mail = (key: string, change = {}) => ({
  key, name_vi: "Báo đã gửi hàng", name_en: "Parcel sent", state: "failed", at: "2026-12-25T18:30:00Z", tries: 5, reason: "unreachable",
  recipient: "b•••@example.test", order_id: id("a"), booking_id: null, trade_in_id: null, can_retry: true, ...change,
});
const failed = mail(`notify_shipped:${id("a")}`);
const missed = mail(`notify_missed:${id("b")}`, { name_vi: "Báo chưa giao được", name_en: "Delivery missed", reason: "rejected", tries: 1, order_id: id("b"), can_retry: false });
const waiting = mail(`remind_test_ride:${id("c")}:1`, { name_vi: "Nhắc lịch thử xe", name_en: "Test ride reminder", state: "waiting", reason: null, tries: 0, order_id: null, booking_id: id("c"), can_retry: false });

async function open(page: Page, { locale = "vi", role = "admin", rows = [failed, missed, waiting] } = {}) {
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role } }));
  await page.route((url) => url.pathname === "/api/admin/mails", (route) => route.fulfill({ json: rows }));
  await page.goto("/admin/mails");
}

for (const [locale, words] of [
  ["vi", { title: "Mail lỗi", again: "Thử lại", time: "01:30 26 thg 12, 2026", tries: "đã thử 5 lần", why: "Không liên lạc được với dịch vụ gửi mail.", never: "khách sẽ tưởng", done: "Mail sẽ được gửi lại", none: "Không có mail nào" }],
  ["en", { title: "Failed mails", again: "Try again", time: "Dec 26, 2026, 1:30 AM", tries: "5 tries", why: "The mail service could not be reached.", never: "would think it happened a second time", done: "The mail will be sent", none: "No mail failed or waits." }],
] as const) test(`an administrator sends a failed mail again with the keyboard (${locale})`, async ({ page }, info) => {
  await page.emulateMedia({ colorScheme: "light", reducedMotion: "reduce" });
  const rows = [failed, missed, waiting];
  await open(page, { locale, rows });
  await expect(page.getByRole("heading", { level: 1, name: words.title })).toBeVisible();
  const cards = page.locator(".staff-panels").getByRole("region");
  await expect(cards).toHaveCount(3);
  const first = cards.first();
  const plain = (await first.innerText()).replace(/[\u00a0\u202f]/g, " ");
  for (const text of [words.time, words.tries, words.why, "b•••@example.test"]) expect(plain).toContain(text);
  await expect(first.getByRole("link", { name: "A0000000" })).toHaveAttribute("href", `/admin/orders/${id("a")}`);
  await expect(cards.nth(1)).toContainText(words.never);
  await expect(cards.nth(1).getByRole("button")).toHaveCount(0);
  await expect(cards.nth(2).getByRole("button")).toHaveCount(0);
  await expect(cards.nth(2).getByRole("link")).toHaveAttribute("href", "/admin/workshop/assessments");

  const directory = process.env.TORI_ADMIN_SCREENSHOTS;
  for (const theme of ["light", "dark"]) {
    if (theme === "dark") await page.getByRole("button", { name: /Giao diện tối|Dark theme/ }).click();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
    const found = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
    expect(found.violations.map((rule) => [rule.id, rule.nodes.map((node) => node.target)])).toEqual([]);
    const file = `mails-${theme}-${locale}-${info.project.name}.png`;
    await painted(page);
    await page.screenshot({ path: directory ? join(directory, file) : info.outputPath(file), fullPage: true });
  }

  const sent: unknown[] = [];
  await page.route("**/api/admin/mails/*/retry", (route) => {
    sent.push([decodeURIComponent(new URL(route.request().url()).pathname), route.request().postDataJSON()]);
    rows.splice(0);
    return route.fulfill({ status: 204 });
  });
  await first.getByRole("button", { name: words.again }).press("Enter");
  await expect(page.getByRole("status").filter({ hasText: words.done })).toBeFocused();
  await expect(page.getByText(words.none)).toBeVisible();
  expect(sent).toEqual([[`/api/admin/mails/${failed.key}/retry`, { tries: 5 }]]);
});

test("each refusal says why nothing was sent", async ({ page }) => {
  await open(page);
  let code = "";
  await page.route("**/api/admin/mails/*/retry", (route) => code ? route.fulfill({ status: 409, json: { detail: { code } } }) : route.abort());
  for (const [refusal, words] of [
    ["mail_not_failed", "đang chờ gửi hoặc đã gửi rồi"], ["mail_changed", "vừa được thử gửi lại"], ["mail_expired", "đã hết hạn"], ["mail_limit", "Hãy thử lại sau nửa giờ"],
    ["mail_visit_passed", "lịch hẹn đã qua"], ["mail_outdated", "tin trong mail đã cũ"], ["", "Bấm lại không gửi hai lần."],
  ]) {
    code = refusal;
    await page.getByRole("button", { name: "Thử lại" }).click();
    const notice = page.locator(".notice[role=status]");
    await expect(notice).toContainText(words);
    await expect(notice).not.toHaveAttribute("data-tone", "success");
  }
});

test("store staff get neither the page nor its link", async ({ page }) => {
  let asked = false;
  page.on("request", (request) => { asked ||= request.url().includes("/api/admin/mails"); });
  await open(page, { role: "staff" });
  await expect(page.getByRole("heading", { name: "Bạn không có quyền truy cập" })).toBeVisible();
  await expect(page.locator('a[href="/admin/mails"]')).toHaveCount(0);
  expect(asked).toBe(false);
});
