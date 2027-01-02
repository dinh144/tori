import { expect, test } from "@playwright/test";
import { Buffer } from "node:buffer";
import { chatServer, done } from "./chat-stream";

test("shop tools stay lazy and use only the approved actions", async ({ page, isMobile }) => {
  const { hear } = await chatServer(page);
  let capabilityChecks = 0;
  await page.route("**/api/chat/capabilities", (route) => {
    capabilityChecks++;
    return route.fulfill({ json: { shop_tools: true } });
  });
  // The bike stays a photo here: drawing its 3D model in software blocks the page.
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/bikes/giant-escape-disc-2");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  expect(capabilityChecks).toBe(0);
  await page.getByRole("button", { name: "Trò chuyện với Tori" }).click();
  const panel = page.getByRole("dialog");
  await expect(panel.getByText("Bạn cần tìm gì?", { exact: true })).toBeVisible();
  const question = panel.getByRole("textbox", { name: "Câu hỏi cho AI" });
  await question.fill("Lọc xe còn hàng dưới 20 triệu giúp mình.");
  await question.press("Enter");
  const id = "c90633ea-9191-4724-b03b-0dd8d4dcb7fb:0:";
  await hear("action", { id: id + "0", name: "open_bike", args: { bike: "https://other.test" } });
  await hear("action", { id: id + "1", name: "open_bike", args: { bike: "not-in-the-catalogue" } });
  await hear("action", { id: id + "2", name: "pay", args: {} });
  const count = await page.request.get("/api/bikes?locale=vi&in_stock=true&max_price_vnd=20000000&limit=500").then(async (response) => (await response.json()).length);
  await hear("action", { id: id + "3", name: "filter_bikes", args: { in_stock: true, max_price_vnd: 20_000_000 } });
  await hear("action", { id: id + "3", name: "filter_bikes", args: { max_price_vnd: 20_000_000 } });
  await hear("text", "Mình đã lọc xe còn hàng.");
  await hear("done", done);
  await expect(page).toHaveURL(/\/bikes\?max_price_vnd=20000000&in_stock=true$/);
  const log = panel.getByRole("log");
  const first = log.locator(".chat-turn").first();
  const rows = first.getByRole("list", { name: "Thao tác trong cửa hàng" });
  await expect(rows.getByRole("listitem")).toHaveCount(1);
  await expect(rows).toContainText(`Tìm thấy ${count} mẫu xe còn hàng, giá tối đa 20.000.000`);
  await expect(first.locator(".chat-text")).toBeInViewport();
  await expect(rows).toBeInViewport();
  if (isMobile) await expect(panel).toHaveAttribute("data-shop-peek", "true");
  await panel.getByRole("button", { name: "Hoàn tác" }).click();
  await expect(page).toHaveURL(/\/bikes\/giant-escape-disc-2$/);
  await expect(panel.getByText("Đã hoàn tác", { exact: true })).toBeVisible();
  await question.fill("Mở Giant Escape Disc 2 giúp mình.");
  await question.press("Enter");
  await hear("action", { id: id + "4", name: "open_bike", args: { bike: "giant-escape-disc-2" } });
  await hear("text", "Bạn có thể xem thông tin chi tiết trên trang xe.");
  await hear("done", done);
  const second = log.locator(".chat-turn").last();
  await expect(second.locator(".chat-text")).toBeInViewport();
  await expect(second.getByRole("list", { name: "Thao tác trong cửa hàng" })).toContainText("Đã mở trang xe: Giant Escape Disc 2.");
  await expect(first.getByRole("list", { name: "Thao tác trong cửa hàng" })).not.toContainText("Đã mở trang xe");
});

test("the enabled dock loads without rendering the old intro", async ({ page }) => {
  let resume!: () => void;
  const waiting = new Promise<void>((resolve) => { resume = resolve; });
  await page.route("**/api/chat/capabilities", (route) => route.fulfill({ json: { shop_tools: true } }));
  await page.route(/\/chat-shop-tools(?:-[\w-]+\.js|\.tsx)(?:\?.*)?$/, async (route) => {
    await waiting;
    await route.continue();
  });
  await page.goto("/bikes");
  const chunk = page.waitForRequest(/\/chat-shop-tools(?:-[\w-]+\.js|\.tsx)(?:\?.*)?$/);
  await page.getByRole("button", { name: "Trò chuyện với Tori" }).press("Enter");
  await chunk;
  const panel = page.getByRole("dialog");
  try {
    await expect(panel.getByText("Đang mở trợ lý…")).toBeVisible();
    await expect(panel.getByText(/Bạn cần tìm xe, chọn cỡ/)).toHaveCount(0);
  } finally {
    resume();
  }
  await expect(panel.getByText("Bạn cần tìm gì?", { exact: true })).toBeVisible();
  await expect(panel.getByRole("textbox", { name: "Câu hỏi cho AI" })).toBeFocused();
});

test("a sent photo lives only in its visitor bubble and rejected replacements detach", async ({ page }) => {
  await page.route("**/api/chat/capabilities", (route) => route.fulfill({ json: { shop_tools: true } }));
  await page.route("**/api/chat/photo", (route) => route.fulfill({
    contentType: "text/event-stream",
    body: `event: text\ndata: "Ảnh có một mắt xích."\n\nevent: done\ndata: ${JSON.stringify({ ...done, turn_id: "" })}\n\n`,
  }));
  await page.goto("/bikes");
  await page.getByRole("button", { name: "Trò chuyện với Tori" }).click();
  const panel = page.getByRole("dialog");
  const picker = panel.locator('input[type="file"]');
  const photo = { name: "bike.png", mimeType: "image/png", buffer: await page.request.get("/apple-touch-icon.png").then((response) => response.body()) };
  await picker.setInputFiles(photo);
  await expect(panel.getByRole("img", { name: "Ảnh sắp gửi" })).toBeVisible();
  await picker.setInputFiles({ name: "wrong.txt", mimeType: "text/plain", buffer: Buffer.from("wrong") });
  await expect(panel.getByRole("alert")).toContainText("Chọn ảnh JPEG hoặc PNG");
  await expect(panel.getByRole("img", { name: "Ảnh sắp gửi" })).toHaveCount(0);
  await expect(panel.getByRole("button", { name: "Gửi", exact: true })).toBeDisabled();
  await picker.setInputFiles(photo);
  await panel.getByRole("button", { name: "Gửi", exact: true }).click();
  const sent = panel.locator(".chat-question").getByRole("img", { name: "Ảnh đã gửi" });
  await expect(sent).toBeVisible();
  await expect.poll(() => sent.evaluate((image: HTMLImageElement) => image.naturalWidth)).toBeGreaterThan(0);
  await expect(panel.getByText("Ảnh có một mắt xích.", { exact: true })).toBeVisible();
  expect(await page.evaluate(() => JSON.parse(sessionStorage.getItem("tori-talk") ?? "{}").turns)).toEqual([]);
  await page.reload();
  await page.getByRole("button", { name: "Trò chuyện với Tori" }).click();
  await expect(panel.getByText("Bạn cần tìm gì?", { exact: true })).toBeVisible();
  await expect(sent).toHaveCount(0);
});

test("the legacy dock stays available when the shop tools are off", async ({ page }) => {
  await page.route("**/api/chat/capabilities", (route) => route.fulfill({ json: { shop_tools: false } }));
  await page.goto("/bikes");
  await page.getByRole("button", { name: "Trò chuyện với Tori" }).press("Enter");
  const panel = page.getByRole("dialog");
  await expect(panel.getByRole("textbox", { name: "Câu hỏi cho AI" })).toBeFocused();
  await expect(panel.getByRole("button", { name: "Thêm ảnh xe" })).toHaveCount(0);
});
