import { expect, test, type Page } from "@playwright/test";

const signIn = async (page: Page, baseURL: string) => {
  const response = await page.request.post("/api/auth/login", {
    headers: { Origin: baseURL }, data: { email: "delivery-admin@example.test", password: "aftercare-fixture" },
  });
  expect(response.ok()).toBe(true);
};

test("staff teach the assistant, and the next visitor is answered", async ({ page, browser, baseURL }, info) => {
  // No model runs here, so this also proves that the shop answers without one.
  // Not "phone": the shop sells a phone holder, so the assistant would show that.
  const word = info.project.name === "phone" ? "mobi" : "desktop";
  const question = `có cho mượn xe chụp ảnh cưới ${word} không shop`;
  const odd = `coi giùm con ngựa sắt gập đôi ${word}`;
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
  await gap.getByText("Chưa có câu nào hợp, viết câu trả lời mới").click();
  await gap.getByLabel("Tên câu trả lời", { exact: true }).fill(`Mượn xe chụp ảnh ${word}`);
  await gap.getByLabel("Câu trả lời", { exact: true }).fill(body);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({ path: info.outputPath("desk.png"), fullPage: true });
  await gap.getByRole("button", { name: "Cho trợ lý dùng" }).click();
  await expect(gap).toHaveCount(0);

  const second = about(odd);
  await second.getByLabel("Câu này hỏi về").selectOption({ label: `Mượn xe chụp ảnh ${word}` });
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
  await expect(entry.getByLabel("Khách hay hỏi thế nào")).toHaveValue(new RegExp(question));
  await expect(entry.getByLabel("Khách hay hỏi thế nào")).toHaveValue(new RegExp(odd));
  await entry.getByRole("button", { name: "Ngừng dùng" }).press("Enter");
  await expect(entry.getByRole("status")).toHaveText("Đã lưu.");
  await expect(entry.locator("summary")).toContainText("Bản nháp");
  // Enter saves a draft as a draft, and a line that is taken out is forgotten.
  await entry.getByLabel("Khách hay hỏi thế nào").fill(question);
  const saved = page.waitForResponse((response) => response.request().method() === "PUT");
  await entry.getByLabel("Tên câu trả lời", { exact: true }).press("Enter");
  expect(await (await saved).json()).toMatchObject({ published: false, questions: [question] });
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
