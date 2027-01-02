import { expect, test, type Locator, type Page } from "@playwright/test";

const signIn = async (page: Page, baseURL: string) => {
  const response = await page.request.post("/api/auth/login", {
    headers: { Origin: baseURL }, data: { email: "delivery-admin@example.test", password: "aftercare-fixture" },
  });
  expect(response.ok()).toBe(true);
};

// The first question is open; the others show their form on request.
const unfold = async (question: Locator) => {
  const answer = question.locator("details").first();
  if (await answer.getAttribute("open") === null) await answer.locator("summary").first().press("Enter");
};

test("staff teach the assistant, and the next visitor is answered", async ({ page, browser, baseURL }, info) => {
  // No model runs here, so this also proves that the shop answers without one.
  // Not "phone": the shop sells a phone holder, so the assistant would show that.
  const word = info.project.name === "phone" ? "mobi" : "desktop";
  const question = `có cho mượn xe chụp ảnh cưới ${word} không shop`;
  const odd = `coi giùm con ngựa sắt gập đôi ${word}`;
  // What staff write in place of the visitor's own sentences.
  const taught = `cho mượn xe chụp ảnh cưới ${word}`;
  const other = `con ngựa sắt gập đôi ${word}`;
  const body = `Tori cho mượn xe chụp ảnh cưới, đợt ${word}.`;
  const visitor = await browser.newPage({ baseURL, viewport: info.project.use.viewport });
  await visitor.goto("/assistant");
  const ask = async (words: string) => {
    const field = visitor.getByRole("textbox", { name: "Câu hỏi cho AI" });
    await field.fill(words);
    await field.press("Enter");
    await expect(visitor.locator(".chat-turn").last().locator(".chat-answer")).toHaveAttribute("aria-busy", "false");
  };
  await ask(question);
  await ask(odd);
  await expect(visitor.getByRole("alert")).toHaveCount(2);

  await signIn(page, baseURL!);
  await page.goto("/admin/knowledge");
  const about = (words: string) => page.getByRole("article").filter({ has: page.getByRole("heading", { name: words }) });
  const gap = about(question);
  await expect(gap).toContainText("Trợ lý không trả lời được");
  await unfold(gap);
  await gap.getByText("Chưa có câu nào hợp, viết câu trả lời mới").click();
  await gap.getByLabel("Tên câu trả lời", { exact: true }).fill(`Mượn xe chụp ảnh ${word}`);
  await gap.getByLabel("Câu trả lời", { exact: true }).fill(body);
  await gap.getByLabel("Khách hay hỏi thế nào").fill(question);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({ path: info.outputPath("desk.png"), fullPage: true });
  await gap.getByRole("button", { name: "Cho trợ lý dùng" }).click();
  await expect(gap.getByRole("alert")).toHaveText("Có chỗ lặp lại câu của khách. Hãy viết tên, câu trả lời và câu hỏi bằng lời của bạn.");
  await gap.getByLabel("Khách hay hỏi thế nào").fill(taught);
  // The name of an answer is no place for the visitor's sentence either.
  await gap.getByLabel("Tên câu trả lời", { exact: true }).fill(question);
  const refused = page.waitForResponse((response) => response.request().method() === "PUT");
  await gap.getByRole("button", { name: "Cho trợ lý dùng" }).click();
  expect((await refused).status()).toBe(422);
  await expect(gap.getByRole("alert")).toBeVisible();
  await gap.getByLabel("Tên câu trả lời", { exact: true }).fill(`Mượn xe chụp ảnh ${word}`);
  await gap.getByRole("button", { name: "Cho trợ lý dùng" }).click();
  await expect(gap).toHaveCount(0);

  const second = about(odd);
  await unfold(second);
  await second.getByLabel("Câu này hỏi về").selectOption({ label: `Mượn xe chụp ảnh ${word}` });
  await second.getByLabel("Viết lại câu hỏi bằng lời của bạn").fill(odd);
  await second.getByRole("button", { name: "Dạy trợ lý" }).press("Enter");
  await expect(second.getByRole("alert")).toHaveText("Có chỗ lặp lại câu của khách. Hãy viết tên, câu trả lời và câu hỏi bằng lời của bạn.");
  await second.getByLabel("Viết lại câu hỏi bằng lời của bạn").fill(other);
  await second.getByRole("button", { name: "Dạy trợ lý" }).press("Enter");
  await expect(second).toHaveCount(0);

  await visitor.getByRole("button", { name: "Chat mới" }).click();
  await ask(question);
  await expect(visitor.getByText(body, { exact: true })).toBeVisible();
  await ask(odd);
  await expect(visitor.getByText(body, { exact: true })).toHaveCount(2);
  await visitor.close();

  // What was written can be found again, changed, and taken out of use.
  await page.getByRole("searchbox", { name: "Tìm câu trả lời" }).fill(`muon xe chup anh ${word}`);
  const entry = page.locator("details").filter({ has: page.locator("summary", { hasText: `Mượn xe chụp ảnh ${word}` }) });
  await entry.locator("summary").press("Enter");
  await expect(entry.getByLabel("Khách hay hỏi thế nào")).toHaveValue(new RegExp(taught));
  await expect(entry.getByLabel("Khách hay hỏi thế nào")).toHaveValue(new RegExp(other));
  await entry.getByRole("button", { name: "Ngừng dùng" }).press("Enter");
  await expect(entry.getByRole("status")).toHaveText("Đã lưu.");
  await expect(entry.locator("summary")).toContainText("Bản nháp");
  // Enter saves a draft as a draft, and a line that is taken out is forgotten.
  await entry.getByLabel("Khách hay hỏi thế nào").fill(taught);
  const saved = page.waitForResponse((response) => response.request().method() === "PUT");
  await entry.getByLabel("Tên câu trả lời", { exact: true }).press("Enter");
  expect(await (await saved).json()).toMatchObject({ published: false, questions: [taught] });
});

test("a change that came first is not overwritten", async ({ page, baseURL }) => {
  await signIn(page, baseURL!);
  await page.goto("/admin/knowledge");
  await page.getByRole("searchbox", { name: "Tìm câu trả lời" }).fill("huy don hang");
  const entry = page.locator("details").filter({ has: page.locator("summary", { hasText: "Hủy đơn hàng" }) });
  await entry.locator("summary").click();
  await expect(entry.getByLabel("Tên câu trả lời", { exact: true })).toHaveValue("Hủy đơn hàng");
  await page.route("**/api/admin/knowledge/answers/*", (route) => route.request().method() === "PUT"
    ? route.fulfill({ status: 409, json: { detail: "Answer changed; reload it first" } }) : route.continue());
  await entry.getByRole("button", { name: "Lưu thay đổi" }).click();
  await expect(entry.getByRole("alert")).toHaveText("Có người vừa sửa câu này. Tải lại trang rồi sửa tiếp.");
});

for (const [locale, copy] of [
  ["vi", { means: "Câu này hỏi về", own: "Viết lại câu hỏi bằng lời của bạn", teach: "Dạy trợ lý", write: "Chưa có câu nào hợp, viết câu trả lời mới",
    name: "Tên câu trả lời", body: "Câu trả lời", asked: "Khách hay hỏi thế nào", draft: "Lưu nháp",
    refused: "Trợ lý chưa được dùng câu trả lời này. Hãy cho trợ lý dùng trước, rồi tải lại trang và nối câu hỏi.",
    waiting: "Đã lưu nháp. Câu hỏi của khách vẫn chờ tới khi trợ lý được dùng câu trả lời." }],
  ["en", { means: "This question is about", own: "Ask it in your own words", teach: "Teach the assistant", write: "Nothing fits, so write a new answer",
    name: "Name of the answer", body: "Answer", asked: "How visitors ask", draft: "Save draft",
    refused: "The assistant may not use this answer yet. Let it use the answer first, then reload the page and link the question.",
    waiting: "Draft saved. The visitor's question waits until the assistant may use the answer." }],
] as const) test(`a question waits until its answer is in use (${locale})`, async ({ page, baseURL }, info) => {
  await signIn(page, baseURL!);
  await page.addInitScript((chosen) => localStorage.setItem("tori-locale", chosen), locale);
  await page.route(/\/api\/admin\/knowledge\/gaps\?/, (route) => route.fulfill({ json: [
    { id: 1, question: "gói quà được ko", before: null, answer: "", reason: "fallback", at: "2026-12-26T02:00:00Z", closest: null },
  ] }));
  await page.route("**/api/admin/knowledge/answers", (route) => route.fulfill({ json: [
    { key: "gift", title_vi: "Gói quà", published: true }, { key: "wrap", title_vi: "Giấy hoa", published: false },
  ] }));
  let sent: unknown;
  await page.route("**/api/admin/knowledge/gaps/1", (route) => {
    sent = route.request().postDataJSON();
    return route.fulfill({ status: 409, json: { detail: { code: "answer_not_published" } } });
  });
  let written: Record<string, unknown> = {};
  await page.route("**/api/admin/knowledge/answers/*", (route) => {
    written = route.request().postDataJSON() as Record<string, unknown>;
    return route.fulfill({ json: { ...written, key: "new", revision: 1 } });
  });
  await page.goto("/admin/knowledge");
  const gap = page.getByRole("article");
  // A draft is not offered. One that a colleague has just taken out of use is refused.
  await expect(gap.getByLabel(copy.means).locator("option:not([disabled])")).toHaveText(["Gói quà"]);
  await gap.getByLabel(copy.means).selectOption("gift");
  await gap.getByLabel(copy.own).fill("có gói quà không");
  await gap.getByRole("button", { name: copy.teach }).click();
  await expect(gap.getByRole("alert")).toHaveText(copy.refused);
  expect(sent).toEqual({ answer: "gift", question: "có gói quà không" });

  await gap.getByText(copy.write).click();
  await gap.getByLabel(copy.name, { exact: true }).fill("Thiệp");
  await gap.getByLabel(copy.body, { exact: true }).fill("Tori ghi thiệp.");
  await gap.getByLabel(copy.asked).fill("có ghi thiệp không");
  await gap.getByRole("button", { name: copy.draft }).click();
  await expect(gap.getByRole("status")).toHaveText(copy.waiting);
  expect(written).toMatchObject({ published: false, gaps: [] });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({ path: info.outputPath("waiting.png"), fullPage: true });
});

for (const [locale, copy] of [
  ["vi", { older: "Xem câu cũ hơn", newest: "Về câu mới nhất", all: "Bỏ qua cả 50 câu đang hiện", drop: "Bỏ qua" }],
  ["en", { older: "Show older questions", newest: "Back to the newest", all: "Dismiss all 50 questions shown", drop: "Dismiss" }],
] as const) test(`a flood of questions hides none (${locale})`, async ({ page, baseURL }, info) => {
  await signIn(page, baseURL!);
  await page.addInitScript((chosen) => localStorage.setItem("tori-locale", chosen), locale);
  let waiting = Array.from({ length: 51 }, (_, at) => ({ id: 51 - at, question: `câu số ${51 - at}`, before: null, answer: "", reason: "fallback", at: "2026-12-26T02:00:00Z", closest: null }));
  await page.route(/\/api\/admin\/knowledge\/gaps(\?|$)/, (route) => {
    if (route.request().method() === "POST") {
      const { dismiss } = route.request().postDataJSON() as { dismiss: number[] };
      waiting = waiting.filter(({ id }) => !dismiss.includes(id));
      return route.fulfill({ status: 204 });
    }
    const before = Number(new URL(route.request().url()).searchParams.get("before") ?? 99);
    return route.fulfill({ json: waiting.filter(({ id }) => id < before).slice(0, 50) });
  });
  await page.goto("/admin/knowledge");
  const shown = page.getByRole("article");
  await expect(shown).toHaveCount(50);
  await page.getByRole("button", { name: copy.older }).click();
  await expect(shown).toHaveCount(1);
  await expect(shown).toContainText("câu số 1");
  await page.getByRole("button", { name: copy.newest }).click();
  await expect(shown).toHaveCount(50);
  // Two steps, for the questions do not come back.
  const all = page.locator("details").filter({ has: page.locator("summary", { hasText: copy.all }) });
  await all.locator("summary").press("Enter");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await all.scrollIntoViewIfNeeded();
  await page.screenshot({ path: info.outputPath("flood.png") });
  await all.getByRole("button", { name: copy.drop }).press("Enter");
  await expect(shown).toHaveCount(1);
  await expect(shown).toContainText("câu số 1");
});
