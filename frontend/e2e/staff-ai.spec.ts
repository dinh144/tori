import { expect, test, type Page } from "@playwright/test";

const at = "2026-12-17T00:00:00Z";

async function admin(page: Page, locale: string, colorScheme: "light" | "dark") {
  await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  await page.route("**/api/admin/**", (route) => route.fulfill({ json: [] }));
  await page.route("**/api/me", (route) => route.fulfill({ json: { role: "admin", email: "admin@example.test" } }));
}

async function fits(page: Page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
}

test("A reply draft waits in the field until a person sends it", async ({ page }, info) => {
  await admin(page, "vi", "light");
  const thread = { id: "a12345", assigned: true, closed: false, position: null, created_at: at };
  const sent: string[] = [];
  let reason = "";
  await page.route("**/api/support/**", (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/draft")) return route.fulfill(reason
      ? { status: 409, json: { detail: { code: reason } } }
      : { json: { text: "Dạ, bạn cần xe đi phố hay đi xa?", left_out: 2, promises: 1 } });
    if (path.endsWith("/hours")) return route.fulfill({ json: { revision: 0, week: Array(7).fill(null), holidays: {} } });
    if (path.endsWith("/messages")) {
      if (route.request().method() === "GET") return route.fulfill({ json: { thread, messages: [{ seq: 1, staff: false, body: "Tư vấn xe giúp mình", sent_at: at }] } });
      sent.push(route.request().postDataJSON().body);
      return route.fulfill({ json: thread });
    }
    return route.fulfill({ json: { role: "admin", order_id: null, threads: [thread], open: true, next_open: null } });
  });
  await page.goto("/admin/support");
  await page.getByRole("button", { name: /Bạn đang hỗ trợ/ }).click();
  const field = page.getByRole("textbox", { name: "Tin nhắn" });
  await field.fill("Chữ đang viết dở");
  await page.getByRole("button", { name: "Soạn nháp" }).press("Enter");
  await expect(field).toHaveValue("Dạ, bạn cần xe đi phố hay đi xa?");
  await expect(page.getByText("Bản nháp do AI soạn, chưa gửi hay lưu.")).toBeVisible();
  await expect(page.getByText("Đã bỏ 1 câu không khớp dữ liệu. Đã bỏ 1 câu hứa hẹn thay cửa hàng.")).toBeVisible();
  await fits(page);
  await page.screenshot({ path: info.outputPath("reply.png"), fullPage: true });
  await page.getByRole("button", { name: "Bỏ bản nháp" }).click();
  await expect(field).toHaveValue("Chữ đang viết dở");
  expect(sent).toEqual([]);

  for (const [code, words] of [["budget", "Đã hết mức chi cho AI."], ["disabled", "AI đang tắt."], ["promised", "AI chỉ viết câu hứa hẹn thay cửa hàng"]]) {
    reason = code;
    await page.getByRole("button", { name: "Soạn nháp" }).click();
    await expect(page.getByRole("alert").filter({ hasText: words })).toContainText("Bạn vẫn làm bằng tay như thường.");
    await expect(field).toHaveValue("Chữ đang viết dở");
  }
  reason = "";
  await page.getByRole("button", { name: "Soạn nháp" }).click();
  await expect(field).toHaveValue("Dạ, bạn cần xe đi phố hay đi xa?");
  await field.fill("Dạ, bạn đi phố nhiều không?");
  await page.getByRole("button", { name: "Gửi", exact: true }).click();
  await expect.poll(() => sent).toEqual(["Dạ, bạn đi phố nhiều không?"]);
  await expect(page.getByText("Bản nháp do AI soạn")).toHaveCount(0);
});

test("Descriptions are saved by a person, and a summary tells what it rests on", async ({ page }, info) => {
  await admin(page, "en", "dark");
  const product = { slug: "city", kind: "bike", lifecycle: "draft", provenance: {}, category: "city", brand_code: null, tags: [], published: false, revision: 1, stock: [],
    translations: { vi: { name: "Xe phố", description: "Cũ" }, en: { name: "City bike", description: "Old" } } };
  const saves: { vi: { description: string }; en: { description: string } }[] = [];
  let summary = { text: null as string | null, real: 0, used: 0, samples: 6, minimum: 5, left_out: 0 };
  await page.route("**/api/admin/products/city**", (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/description-draft")) return route.fulfill({ json: { vi: "Khung nhôm, phanh đĩa dầu.", en: "Aluminium frame, hydraulic disc brakes.", left_out: 0 } });
    if (path.endsWith("/review-summary")) return route.fulfill({ json: summary });
    if (path.endsWith("/reviews")) return route.fulfill({ json: [] });
    if (path.endsWith("/skus")) return route.fulfill({ json: { skus: [], missing: [] } });
    if (route.request().method() === "PATCH") {
      saves.push(route.request().postDataJSON());
      product.revision += 1;
    }
    return route.fulfill({ json: product });
  });
  await page.goto("/admin/products/city");
  const words = page.locator('textarea[name="en-description"]');
  await page.getByRole("button", { name: "Draft the descriptions" }).click();
  await expect(words).toHaveValue("Aluminium frame, hydraulic disc brakes.");
  await expect(page.locator('textarea[name="vi-description"]')).toHaveValue("Khung nhôm, phanh đĩa dầu.");
  await expect(page.getByText("Draft written by AI, not sent or saved.")).toBeVisible();
  expect(saves).toEqual([]);
  await fits(page);
  await page.screenshot({ path: info.outputPath("description.png"), fullPage: true });
  await words.fill("Aluminium frame.");
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect.poll(() => saves.map((one) => one.en.description)).toEqual(["Aluminium frame."]);
  await expect(page.getByText("Draft written by AI, not sent or saved.")).toHaveCount(0);

  const button = page.getByRole("button", { name: "Summarise reviews" });
  await button.click();
  await expect(page.getByText("There are only sample reviews, no real ones to summarise.")).toBeVisible();
  summary = { ...summary, real: 4 };
  await button.click();
  await expect(page.getByText("A summary needs at least 5 real reviews; there are 4 now.")).toBeVisible();
  summary = { ...summary, real: 7, used: 7, text: "Buyers like the quiet ride. One finds the saddle hard." };
  await button.click();
  await expect(page.getByText("Written by AI from 7 real reviews.")).toBeVisible();
  await expect(page.getByText("Real reviews read: 7, left out: 0. The summary may leave complaints out; the reviews below are what counts.")).toBeVisible();
  await expect(page.getByText("Sample reviews not counted: 6.")).toBeVisible();
  await fits(page);
  await page.screenshot({ path: info.outputPath("summary.png"), fullPage: true });

  summary = { ...summary, real: 130, used: 100 };
  await page.addInitScript(() => localStorage.setItem("tori-locale", "vi"));
  await page.reload();
  await page.getByRole("button", { name: "Tóm tắt đánh giá" }).click();
  await expect(page.getByText("Đã đọc 100 đánh giá thật, chưa đọc 30. Bản tóm tắt có thể thiếu lời chê; hãy dựa vào chính các đánh giá bên dưới.")).toBeVisible();
  await fits(page);
  await page.screenshot({ path: info.outputPath("summary-vi.png"), fullPage: true });
});
