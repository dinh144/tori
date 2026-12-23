import { expect, test } from "@playwright/test";

test("the bird says what a click does, and the dot is where the mouse is", async ({ page, isMobile }) => {
  test.skip(isMobile, "Touch has no pointer");
  await page.addInitScript(() => localStorage.setItem("tori-locale", "vi"));
  await page.goto("/bikes/giant-escape-disc-2");
  const label = page.locator(".pointer-label");
  const photo = page.locator(".product-still img");
  await expect(photo).toBeVisible();
  const box = (await photo.boundingBox())!;
  await expect(page.locator(".pointer-layer")).toBeAttached();
  await expect.poll(async () => {
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
    await page.mouse.move(box.x + box.width / 2 + 3, box.y + box.height / 2);
    return label.textContent();
  }).toBe("Phóng to");
  await expect(page.getByRole("button", { name: "Phóng to ảnh" })).toBeVisible();
  // The dot moves with the event itself, before the next frame.
  expect(await page.evaluate(() => {
    document.body.dispatchEvent(new PointerEvent("pointermove", { bubbles: true, pointerType: "mouse", clientX: 321, clientY: 234 }));
    return document.querySelector<HTMLElement>(".pointer-dot")!.style.transform;
  })).toBe("translate(321px, 234px)");
  await page.goto("/bikes");
  const card = page.locator("main a[href^='/bikes/']").first();
  await card.hover();
  await expect.poll(async () => { await page.mouse.move((await card.boundingBox())!.x + 8, (await card.boundingBox())!.y + 8); return label.textContent(); }).toBe("Xem");
  await page.getByRole("button", { name: "Hỏi AI" }).hover();
  await expect(label).toHaveText("Hỏi AI");
});

test("the bird points at the chat button when an answer waits", async ({ page, isMobile }) => {
  test.skip(isMobile, "Touch has no pointer");
  await page.addInitScript(() => localStorage.setItem("tori-locale", "vi"));
  await page.route("**/api/chat/stream", async (route) => {
    await new Promise((done) => setTimeout(done, 600));
    return route.fulfill({ contentType: "text/event-stream", body: 'event: text\ndata: "Xong."\n\nevent: done\ndata: {"mode":"model","product_ids":[],"turn_id":"t"}\n\n' });
  });
  await page.goto("/bikes");
  const button = page.getByRole("button", { name: /^Hỏi AI/ });
  await button.click();
  const input = page.locator("#chat-dock").getByRole("textbox");
  await input.fill("Chào");
  await input.press("Enter");
  await page.keyboard.press("Escape");
  await expect(button).toHaveAccessibleName("Hỏi AI (có câu trả lời mới)");
  await page.mouse.move(300, 600);
  await expect(page.locator(".pointer-label")).toHaveText("Có câu trả lời");
  const target = (await button.boundingBox())!;
  await expect.poll(async () => {
    const bird = (await page.locator(".pointer-bird .bird-mark").boundingBox())!;
    return Math.hypot(bird.x + bird.width / 2 - (target.x + target.width / 2), bird.y + bird.height / 2 - (target.y + target.height + 34));
  }).toBeLessThan(12);
});

test("text fields keep the I-beam and the pointer can be switched off", async ({ page, isMobile }) => {
  test.skip(isMobile, "Touch has no pointer");
  await page.addInitScript(() => localStorage.setItem("tori-locale", "vi"));
  await page.goto("/assistant");
  await page.locator("#chat-dock").getByRole("textbox").hover();
  await expect(page.locator(".pointer-layer[data-active]")).toHaveCount(0);
  await page.locator(".site-footer .bird-toggle").click();
  await page.mouse.move(200, 200);
  await expect(page.locator(".pointer-layer[data-active]")).toHaveCount(0);
});
