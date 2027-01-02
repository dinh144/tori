import { expect, test, type Page } from "@playwright/test";
import { join } from "node:path";
import { painted } from "./painted";

const refund = (id: string, order: string, amount: number, reason: string, can_settle: boolean) =>
  ({ id: `${id}0000000-0000-4000-8000-000000000001`, order_id: `${order}0000000-0000-4000-8000-000000000002`, amount_minor: amount, currency: "VND", reason, can_settle, can_retry: can_settle });
const refused = refund("a", "b", 14_790_000, "refund_refused", true);
const disputed = refund("c", "d", 350_000, "dispute_open", false);

async function open(page: Page, { locale = "vi", role = "admin", rows = [refused, disputed] } = {}) {
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role } }));
  await page.route((url) => url.pathname === "/api/admin/refunds", (route) => route.fulfill({ json: rows }));
  await page.goto("/admin/refunds");
}

for (const [locale, words] of [
  ["vi", { title: "Khoản hoàn tiền bị giữ", amount: "14.790.000\u00a0₫", how: "Trả bằng cách nào, vì sao", close: "Đóng khoản này để tự trả", sure: "Bạn sẽ tự trả 14.790.000\u00a0₫ cho khách?", done: "Đã đóng. Hãy trả khách 14.790.000\u00a0₫ ngay, đúng một lần.", waits: "Đừng tự trả tiền cho khách.", none: "Không có khoản nào bị giữ." }],
  ["en", { title: "Held refunds", amount: "₫14,790,000", how: "How you will pay, and why", close: "Close it and pay by hand", sure: "Will you pay the customer ₫14,790,000 yourself?", done: "Closed. Pay the customer ₫14,790,000 now, once.", waits: "Do not pay the customer yourself.", none: "No refund is held." }],
] as const) test(`an administrator closes a held refund with the keyboard (${locale})`, async ({ page }, info) => {
  await page.emulateMedia({ colorScheme: "light", reducedMotion: "reduce" });
  const rows = [refused, disputed];
  await open(page, { locale, rows });
  await expect(page.getByRole("heading", { level: 1, name: words.title })).toBeVisible();
  const card = page.getByRole("region", { name: words.amount });
  const waiting = page.getByRole("region").nth(1);
  await expect(waiting).toContainText(words.waits);
  await expect(waiting.getByRole("button")).toHaveCount(0);
  await expect(waiting.locator("summary")).toHaveCount(0);
  await expect(card.locator("details[open]")).toHaveCount(1);

  const sent: unknown[] = [];
  await page.route("**/api/admin/refunds/*/paid-by-hand", async (route) => {
    sent.push([route.request().headers()["idempotency-key"], route.request().postDataJSON()]);
    if (sent.length === 1) return route.abort();
    rows.splice(0);
    return route.fulfill({ json: { amount_minor: refused.amount_minor, currency: "VND" } });
  });
  const close = card.getByRole("button", { name: words.close });
  await close.press("Enter");
  await expect(page.getByRole("alertdialog")).toHaveCount(0); // a reason is required
  await card.getByLabel(words.how).fill("Bank transfer, ref 42");
  await page.keyboard.press("Enter");
  const dialog = page.getByRole("alertdialog", { name: words.sure });
  await expect(dialog).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  expect(sent).toEqual([]);

  const directory = process.env.TORI_ADMIN_SCREENSHOTS;
  const picture = async (name: string) => {
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
    const file = `refunds-${name}-${locale}-${info.project.name}.png`;
    await painted(page);
    await page.screenshot({ path: directory ? join(directory, file) : info.outputPath(file), fullPage: true });
  };
  for (const theme of ["light", "dark"]) {
    if (theme === "dark") {
      const account = page.getByRole("button", { name: /^(Tài khoản|Account)$/ });
      await account.click();
      await page.getByRole("button", { name: /Giao diện tối|Dark theme/ }).click();
      await page.keyboard.press("Escape");
    }
    await picture(theme);
  }

  await close.press("Enter");
  await picture("question");
  await dialog.getByRole("button", { name: words.close }).press("Enter");
  // The answer was lost: the same click is sent again, unchanged, and nobody may pay yet.
  await expect(page.getByRole("status")).toBeFocused();
  await expect(page.getByRole("status")).not.toContainText(words.done);
  await expect(page.getByRole("status")).not.toHaveAttribute("data-tone", "success");
  await close.press("Enter");
  await dialog.getByRole("button", { name: words.close }).press("Enter");
  await expect(page.getByRole("status")).toContainText(words.done);
  await expect(page.getByRole("status")).toHaveAttribute("data-tone", "success");
  await expect(page.getByRole("status")).toBeFocused();
  await expect(page.getByText(words.none)).toBeVisible();
  expect(sent).toHaveLength(2);
  expect(sent[1]).toEqual(sent[0]);
  expect(sent[0]).toEqual([expect.stringMatching(/.{36}/), { amount_minor: 14_790_000, reason: "Bank transfer, ref 42" }]);
  await picture("closed");
});

test("a retry is asked for once, and a refund someone else handled must not be paid", async ({ page }) => {
  await open(page);
  const codes = ["refund_check_failed", "refund_not_held"];
  await page.route("**/api/admin/refunds/*/paid-by-hand", (route) => { const code = codes.shift(); return route.fulfill({ status: code === "refund_check_failed" ? 503 : 409, json: { detail: { code } } }); });
  const card = page.getByRole("region").first();
  for (const text of ["Chưa hỏi được Stripe nên chưa thay đổi gì. Đừng trả tiền cho khách.", "Khoản này không còn chờ xử lý"]) {
    await card.getByLabel("Trả bằng cách nào, vì sao").fill("Chuyển khoản");
    await card.getByRole("button", { name: "Đóng khoản này để tự trả" }).click();
    await page.getByRole("alertdialog").getByRole("button", { name: "Đóng khoản này để tự trả" }).click();
    await expect(page.getByRole("status")).toContainText(text);
  }
  let retries = 0;
  await page.route("**/api/admin/refunds/*/retry", (route) => { retries += 1; return route.fulfill({ status: 204 }); });
  await card.getByRole("button", { name: "Gửi lại qua Stripe" }).click();
  await page.getByRole("alertdialog", { name: "Gửi lại 14.790.000\u00a0₫ qua Stripe?" }).getByRole("button", { name: "Gửi lại qua Stripe" }).click();
  await expect(page.getByRole("status")).toContainText("Sẽ gửi lại trong ít phút.");
  expect(retries).toBe(1);
});

for (const [locale, words] of [
  ["vi", { close: "Đóng khoản này để tự trả", how: "Trả bằng cách nào, vì sao", unknown: "Chưa biết lần bấm trước đã có hiệu lực chưa. Đừng trả tiền cho khách.", nothing: "Chưa thay đổi gì", log: "Nhật ký thay đổi" }],
  ["en", { close: "Close it and pay by hand", how: "How you will pay, and why", unknown: "It is not known if your earlier click worked. Do not pay the customer.", nothing: "Nothing changed", log: "Change log" }],
] as const) test(`a refusal after a lost answer does not say that nothing changed (${locale})`, async ({ page }) => {
  await open(page, { locale });
  const keys: (string | undefined)[] = [];
  const answers = ["lost", { status: 401, code: "sign_in" }, { status: 503, code: "refund_check_failed" }] as const;
  await page.route("**/api/admin/refunds/*/paid-by-hand", (route) => {
    const answer = answers[keys.length];
    keys.push(route.request().headers()["idempotency-key"]);
    if (answer === "lost") return route.abort();
    return route.fulfill(answer ? { status: answer.status, json: { detail: { code: answer.code } } } : { json: { amount_minor: refused.amount_minor, currency: "VND" } });
  });
  const card = page.getByRole("region").first();
  const status = page.getByRole("status");
  await card.getByLabel(words.how).fill("Bank transfer");
  const click = async () => {
    const answered = keys.length + 1;
    await card.getByRole("button", { name: words.close }).click();
    await page.getByRole("alertdialog").getByRole("button", { name: words.close }).click();
    await expect.poll(() => keys.length).toBe(answered);
    await expect(status).toBeFocused();
  };
  await click();
  for (let refusal = 0; refusal < 2; refusal += 1) {
    await click();
    await expect(status).toContainText(words.unknown);
    await expect(status).not.toContainText(words.nothing);
    await expect(status.getByRole("link", { name: words.log })).toHaveAttribute("href", "/admin/audit");
  }
  await click();
  await expect(status).toHaveAttribute("data-tone", "success");
  expect(keys).toHaveLength(4);
  expect(new Set(keys).size).toBe(1);
});

test("store staff see neither the page nor its link", async ({ page }) => {
  let asked = false;
  await open(page, { role: "staff" });
  page.on("request", (request) => { asked ||= request.url().includes("/api/admin/refunds"); });
  await expect(page.getByRole("heading", { name: "Bạn không có quyền truy cập" })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("heading", { name: "Bạn không có quyền truy cập" })).toBeVisible();
  await expect(page.locator('a[href="/admin/refunds"]')).toHaveCount(0);
  expect(asked).toBe(false);
});

test("two held refunds of one amount are told apart by their order", async ({ page }) => {
  await open(page, { rows: [refused, refund("e", "f", 14_790_000, "refund_refused", true)] });
  for (const order of ["B0000000", "F0000000"]) {
    const card = page.getByRole("region", { name: new RegExp(`14\\.790\\.000.*${order}`) });
    await expect(card).toHaveCount(1);
    await expect(card.getByRole("link", { name: order })).toBeVisible();
  }
});
