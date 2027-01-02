import { expect, test } from "@playwright/test";

const pixel = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M/wHwAF/gL+XKoDxAAAAABJRU5ErkJggg==", "base64");
const file = (name: string) => ({ name, mimeType: "image/png", buffer: pixel });
const fits = () => document.documentElement.scrollWidth <= innerWidth;

test("a buyer adds photos to a review, keeps them when sending fails, and enlarges them", async ({ page }, info) => {
  const line = "059edcfe-2220-4bec-929a-ff6dccca2ea0";
  const bodies: unknown[] = [];
  let uploads = 0;
  let saved = false;
  const review = { id: "r", rating: 5, body: "Xe đẹp", display_name: "Lan", sample: false, created_at: "2026-12-20T03:00:00Z", photo_ids: ["p1"] };
  await page.addInitScript(() => localStorage.setItem("tori-locale", "vi"));
  await page.route("**/api/me/products/*/review-lines", (route) => route.fulfill({ json: saved ? [] : [{ line_id: line, sku: "SKU" }] }));
  await page.route("**/api/me/products/*/reviews", (route) => route.fulfill({ json: saved ? [{ ...review, hidden: false }] : [] }));
  await page.route("**/api/products/*/reviews**", (route) => {
    if (route.request().method() === "POST") {
      bodies.push(route.request().postDataJSON());
      saved = true;
      return route.fulfill({ status: 201, json: review });
    }
    return route.fulfill({ json: { real: { count: saved ? 1 : 0, average: saved ? 5 : null }, samples: 0, items: saved ? [review] : [] } });
  });
  await page.route("**/api/review-photos", (route) => (uploads += 1) === 1 ? route.fulfill({ status: 500, json: {} }) : route.fulfill({ status: 201, json: { id: "p1" } }));
  await page.route(/\/review-photos\/p1$/, (route) => route.fulfill({ body: pixel, contentType: "image/png" }));
  await page.goto("/bikes/giant-escape-disc-2");
  const section = page.locator(".reviews");
  await section.getByRole("combobox", { name: "Số sao" }).selectOption("5");
  const words = section.getByRole("textbox", { name: "Nhận xét của bạn" });
  await words.fill("Xe đẹp");
  await section.getByLabel("Tệp ảnh cho đánh giá").setInputFiles([file("a.png"), { name: "b.pdf", mimeType: "application/pdf", buffer: pixel }]);
  await expect(section.getByRole("alert")).toContainText("b.pdf: không phải ảnh JPEG hay PNG.");
  const chosen = section.getByRole("list", { name: "Ảnh đã chọn" }).getByRole("listitem");
  await expect(chosen).toHaveCount(1);
  const publish = section.getByRole("button", { name: "Đăng đánh giá" });
  await publish.click();
  await expect(section.getByRole("alert")).toContainText("a.png: Chưa tải được ảnh lên.");
  await expect(words).toHaveValue("Xe đẹp");
  await expect(chosen).toHaveCount(1);
  await section.screenshot({ path: info.outputPath("failed.png") });
  expect(await page.evaluate(fits)).toBe(true);
  await publish.click();
  await expect(section.getByText("Đã đăng đánh giá.")).toBeVisible();
  expect(bodies).toEqual([{ line_id: line, rating: 5, body: "Xe đẹp", display_name: null, photo_ids: ["p1"] }]);
  const enlarge = section.getByRole("region", { name: "Danh sách đánh giá" }).getByRole("button", { name: "Phóng to: Ảnh 1 trong đánh giá của Lan" });
  await enlarge.press("Enter");
  await expect(page.getByRole("dialog", { name: "Ảnh 1 trong đánh giá của Lan" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(enlarge).toBeFocused();
  await section.screenshot({ path: info.outputPath("shown.png") });
  // Editing offers the photo that is there, and can take it away.
  await section.getByRole("button", { name: "Sửa đánh giá" }).click();
  await expect(chosen).toHaveCount(1);
  await section.getByRole("button", { name: "Bỏ Ảnh 1" }).click();
  await expect(chosen).toHaveCount(0);
});

for (const [code, says] of [["photos_unavailable", "Hãy bấm gửi lại"], ["already_reviewed", "Hãy tải lại trang"]]) test(`a review refused with ${code} says what helps`, async ({ page }) => {
  const sent: unknown[] = [];
  let uploads = 0;
  await page.addInitScript(() => localStorage.setItem("tori-locale", "vi"));
  await page.route("**/api/me/products/*/review-lines", (route) => route.fulfill({ json: [{ line_id: "059edcfe-2220-4bec-929a-ff6dccca2ea0", sku: "SKU" }] }));
  await page.route("**/api/me/products/*/reviews", (route) => route.fulfill({ json: [] }));
  await page.route("**/api/products/*/reviews**", (route) => {
    if (route.request().method() !== "POST") return route.fulfill({ json: { real: { count: 0, average: null }, samples: 0, items: [] } });
    sent.push(route.request().postDataJSON().photo_ids);
    return route.fulfill({ status: 409, json: { detail: { code } } });
  });
  await page.route("**/api/review-photos", (route) => route.fulfill({ status: 201, json: { id: `p${uploads += 1}` } }));
  await page.goto("/bikes/giant-escape-disc-2");
  const section = page.locator(".reviews");
  await section.getByRole("combobox", { name: "Số sao" }).selectOption("5");
  await section.getByRole("textbox", { name: "Nhận xét của bạn" }).fill("Xe đẹp");
  await section.getByLabel("Tệp ảnh cho đánh giá").setInputFiles(file("a.png"));
  const publish = section.getByRole("button", { name: "Đăng đánh giá" });
  await publish.click();
  await expect(section.getByRole("alert")).toContainText(says);
  if (code === "already_reviewed") return expect(publish).toBeDisabled();
  await publish.click();
  await expect.poll(() => sent).toEqual([["p1"], ["p2"]]);
});

test("a chat message can be photos alone, and a failed send keeps text and photos", async ({ page }, info) => {
  const thread = { id: "a12345", assigned: false, closed: false, position: 1, created_at: "2026-12-17T00:00:00Z" };
  const sent: { body: string; photo_ids: string[]; client_id: string }[] = [];
  let fail = true;
  let uploads = 0;
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  await page.route("**/api/me", (route) => route.fulfill({ json: { role: "customer", email: "a@example.test" } }));
  await page.route("**/api/support/**", (route) => {
    const request = route.request();
    const { pathname } = new URL(request.url());
    if (pathname.endsWith("/support/photos")) return route.fulfill({ status: 201, json: { id: `p${++uploads}` } });
    if (/\/photos\/p\d$/.test(pathname)) return route.fulfill({ body: pixel, contentType: "image/png" });
    if (request.method() === "POST") {
      sent.push(request.postDataJSON());
      if (fail) return route.fulfill({ status: 500, json: {} });
      return route.fulfill({ json: thread });
    }
    const delivered = !fail && sent.length > 0;
    if (pathname.endsWith("/messages")) return route.fulfill({ json: { thread, messages: delivered ? [{ seq: 1, staff: false, body: "", sent_at: thread.created_at, photo_ids: ["p1", "p2"] }] : [] } });
    return route.fulfill({ json: { role: "customer", order_id: null, threads: delivered ? [thread] : [], open: true, next_open: null } });
  });
  await page.goto("/support");
  const send = page.getByRole("button", { name: "Send", exact: true });
  await expect(send).toBeDisabled();
  await page.getByLabel("Photo files to attach").setInputFiles([file("a.png"), file("b.png")]);
  await send.click();
  await expect(page.getByRole("alert")).toHaveText("Message unconfirmed. Check the conversation before you send again; your draft stays here.");
  const chosen = page.getByRole("list", { name: "Chosen photos" }).getByRole("listitem");
  await expect(chosen).toHaveCount(2);
  await page.screenshot({ path: info.outputPath("chosen.png"), fullPage: true });
  expect(await page.evaluate(fits)).toBe(true);
  fail = false;
  await send.click();
  await expect(chosen).toHaveCount(0);
  // The same message both times, and the photos that arrived were not sent again.
  expect(sent[1]).toEqual(sent[0]);
  expect(sent[0]).toMatchObject({ body: "", photo_ids: ["p1", "p2"] });
  expect(uploads).toBe(2);
  await expect(page.getByRole("log").getByRole("button", { name: /^Enlarge: Photo 1 of the message/ })).toBeVisible();
  await page.screenshot({ path: info.outputPath("sent.png"), fullPage: true });
});
