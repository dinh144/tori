import { expect, test, type Page } from "@playwright/test";

test.use({ reducedMotion: "reduce" });

const enter = async (page: Page, baseURL: string, email: string) =>
  expect((await page.request.post("/api/auth/login", { headers: { Origin: baseURL }, data: { email, password: "aftercare-fixture" } })).status()).toBe(200);
const fits = async (page: Page) => expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);

test("a buyer asks, the shop answers, and a reported question is hidden and restored", async ({ page, browser, baseURL }, info) => {
  const question = `Baga gắn được không? ${info.project.name} ${info.repeatEachIndex} <b>www.example.test</b>`;
  await enter(page, baseURL!, `voter-${info.project.name}@example.test`);
  await page.goto("/bikes/giant-escape-disc-2");
  const talk = page.getByRole("region", { name: "Hỏi đáp" });
  await talk.getByLabel("Câu hỏi của bạn", { exact: true }).fill(question);
  await talk.getByLabel("Tên hiện cùng câu hỏi").fill("Minh");
  await talk.getByRole("button", { name: "Gửi câu hỏi" }).press("Enter");
  const said = talk.getByRole("status").filter({ hasText: "Đã gửi câu hỏi." });
  await expect(said).toBeFocused();
  const mine = talk.getByRole("list", { name: "Hỏi đáp" }).getByRole("listitem").filter({ hasText: question });
  await expect(mine).toContainText("Đang chờ Tori trả lời.");
  await expect(mine.getByRole("link")).toHaveCount(0);  // Text stays text.

  const staff = await (await browser.newContext({ baseURL })).newPage();
  await enter(staff, baseURL!, "aftercare-staff@example.test");
  await staff.goto("/admin/community");
  const waiting = staff.getByRole("list", { name: "Câu hỏi chờ trả lời" }).locator(":scope > li").filter({ hasText: question });
  await expect(waiting).toBeVisible();
  await fits(staff);
  await staff.screenshot({ path: info.outputPath("waiting.png"), fullPage: true });
  await waiting.getByLabel("Câu trả lời", { exact: true }).fill("Được, cửa hàng gắn giúp bạn.");
  await waiting.getByRole("button", { name: "Gửi câu trả lời" }).click();
  await expect(waiting).toHaveCount(0);
  await expect(staff.getByRole("list", { name: "Câu hỏi khác" }).locator(":scope > li").filter({ hasText: question })).toContainText("Đã trả lời: Được");

  const other = await (await browser.newContext({ baseURL })).newPage();
  await other.goto("/bikes/giant-escape-disc-2");
  const seen = other.getByRole("list", { name: "Hỏi đáp" }).getByRole("listitem").filter({ hasText: question });
  await expect(seen).toContainText("Tori trả lời");
  await expect(seen).toContainText("Minh");
  await seen.locator("summary").click();
  await seen.getByLabel("Lý do").selectOption("personal");
  await seen.getByRole("button", { name: "Gửi báo cáo" }).click();
  // Signed out: the form says so and keeps what was chosen.
  await expect(seen.getByRole("alert")).toContainText("Bạn chưa đăng nhập");
  await enter(other, baseURL!, "aftercare-staff@example.test");
  await seen.getByRole("button", { name: "Gửi báo cáo" }).click();
  await expect(seen.getByRole("status")).toHaveText("Đã gửi báo cáo. Nhân viên sẽ xem.");
  await fits(other);
  await other.getByRole("region", { name: "Hỏi đáp" }).screenshot({ path: info.outputPath("public.png") });

  await staff.reload();
  const reported = staff.getByRole("list", { name: "Nội dung bị báo cáo" }).locator(":scope > li").filter({ hasText: question });
  await expect(reported).toContainText("Lộ thông tin cá nhân");
  await fits(staff);
  await staff.screenshot({ path: info.outputPath("queue.png"), fullPage: true });
  await reported.locator("summary").filter({ hasText: "Ẩn nội dung" }).click();
  await reported.getByLabel("Lý do").filter({ visible: true }).fill("Có địa chỉ web.");
  await reported.getByRole("button", { name: "Ẩn nội dung" }).click();
  await expect(reported).toContainText("Đang ẩn");

  await page.reload();
  await expect(mine).toContainText("Cửa hàng đã ẩn nội dung này, chỉ bạn còn thấy. Lý do: Có địa chỉ web.");
  await fits(page);
  await talk.screenshot({ path: info.outputPath("author.png") });
  await other.context().clearCookies();
  await other.reload();
  await expect(other.getByRole("region", { name: "Hỏi đáp" })).toContainText(/Chưa có câu hỏi nào|Khách của Tori|Minh/);
  await expect(seen).toHaveCount(0);

  await reported.locator("summary").filter({ hasText: "Hiện lại" }).click();
  await reported.getByLabel("Lý do").filter({ visible: true }).fill("Địa chỉ mẫu.");
  await reported.getByRole("button", { name: "Hiện lại" }).click();
  await expect(reported.getByText("Đang ẩn")).toHaveCount(0);
  await other.reload();
  await expect(seen).toHaveCount(1);

  await page.reload();
  await mine.getByRole("button", { name: /^Xóa/ }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Xóa" }).click();
  await expect(mine).toHaveCount(0);
  await staff.context().close();
  await other.context().close();
});

test("a reader comments under an article in English", async ({ page, baseURL, isMobile }, info) => {
  const comment = `Very useful ${info.project.name} ${info.repeatEachIndex}`;
  await enter(page, baseURL!, `voter-${info.project.name}@example.test`);
  await page.goto("/journal/chon-mu-bao-hiem");
  if (isMobile) await page.getByRole("button", { name: "Mở menu" }).click();
  await page.getByRole("combobox", { name: "Ngôn ngữ" }).selectOption("en");
  if (isMobile) await page.keyboard.press("Escape");
  const talk = page.getByRole("region", { name: "Comments" });
  await talk.getByLabel("Your comment", { exact: true }).fill(comment);
  await talk.getByRole("button", { name: "Post comment" }).click();
  await expect(talk.getByRole("list", { name: "Comments" })).toContainText(comment);
  await expect(talk.getByRole("list", { name: "Comments" })).toContainText("Tori customer");
  await expect(talk.getByLabel("Your comment", { exact: true })).toHaveValue("");
  await fits(page);
  await talk.screenshot({ path: info.outputPath("comments.png") });
});

test("a customer's bike takes comments and reports from its card", async ({ page }, info) => {
  const build = { id: "11111111-1111-4111-8111-111111111111", name: "Xe đi chợ", body: "Giỏ mây phía trước.", author: null, parts: [{ slug: "x", on_sale: false, name_vi: "Xe A", name_en: "Bike A", poster: null, options: {} }] };
  await page.route(/\/api\/launch\/builds(\?.*)?$/, (route) => route.fulfill({ json: [build] }));
  const asked: string[] = [];
  await page.route("**/api/discussions/**", (route) => { asked.push(route.request().url()); return route.fulfill({ json: { viewer: "guest", more: false, items: [{ id: "22222222-2222-4222-8222-222222222222", body: "Đẹp quá", author: null, created_at: "2026-12-27T03:00:00Z", answer: null, mine: false, hidden: false, reason: null }] } }); });
  await page.goto("/launch?section=builds");
  const card = page.getByRole("list", { name: "Xe của khách" }).locator(":scope > li");
  await expect(card).toContainText("Xe đi chợ");
  expect(asked).toEqual([]);  // Loaded only when opened.
  await card.locator("summary").filter({ hasText: "Bình luận" }).press("Enter");
  await expect(card.getByRole("list", { name: "Bình luận" })).toContainText("Khách của Tori");
  await card.locator("summary").filter({ hasText: "Báo cáo xe này" }).press("Enter");
  await expect(card.getByRole("button", { name: "Gửi báo cáo" })).toBeVisible();
  await fits(page);
  await card.screenshot({ path: info.outputPath("build.png") });
});

test("a failure of the server is not blamed on the name, and the text stays", async ({ page }) => {
  await page.route("**/api/discussions/**", (route) => route.request().method() === "POST"
    ? route.fulfill({ status: 500, json: { detail: "x" } })
    : route.fulfill({ json: { viewer: "customer", more: false, items: [] } }));
  await page.goto("/bikes/specialized-sirrus-x-2-0");
  const talk = page.getByRole("region", { name: "Hỏi đáp" });
  await talk.getByLabel("Câu hỏi của bạn").fill("Xe có baga không?");
  await talk.getByRole("button", { name: "Gửi câu hỏi" }).click();
  await expect(talk.getByRole("alert")).toHaveText("Chưa gửi được. Hãy thử lại.");
  await expect(talk.getByLabel("Câu hỏi của bạn")).toHaveValue("Xe có baga không?");
});
