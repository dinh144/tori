import { expect, test, type Page } from "@playwright/test";
import { chatServer, done } from "./chat-stream";
import { underBird, underBirdToTheEnd } from "./under-bird";

const escape = { slug: "giant-escape-disc-2", kind: "bike", category: "city", name: "Giant Escape Disc 2", poster_path: null, from_price_vnd: 14790000, available: 4 };
const open = (page: Page) => page.getByRole("button", { name: "Trò chuyện với Tori" });
const panelOf = (page: Page) => page.getByRole("dialog", { name: "Trợ lý AI của Tori" });
const field = (page: Page) => page.getByRole("textbox", { name: "Câu hỏi cho AI" });

for (const colorScheme of ["light", "dark"] as const) {
  test("asks about the bike on screen and adds it to the cart " + colorScheme, async ({ page }, info) => {
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    const { hear, asked } = await chatServer(page);
    let confirmed: unknown;
    await page.route("**/api/chat/proposals/offer-1/confirm", (route) => { confirmed = route.request().postDataJSON(); return route.fulfill({ json: { revision: 2 } }); });
    let vote: unknown;
    await page.route("**/api/chat/turns/turn-1/rating", (route) => { vote = route.request().postDataJSON(); return route.fulfill({ status: 204 }); });
    await page.goto("/bikes/giant-escape-disc-2");
    await open(page).press("Enter");
    const panel = panelOf(page);
    if (info.project.name === "desktop") await expect(field(page)).toBeFocused();
    await expect(panel.getByRole("button", { name: "Có những cỡ nào, cỡ nào còn hàng?" })).toBeVisible();
    await field(page).fill("Còn cỡ M không, thêm vào giỏ giúp mình");
    await field(page).press("Enter");
    expect(await asked()).toMatchObject([{ message: "Còn cỡ M không, thêm vào giỏ giúp mình", product_ids: ["giant-escape-disc-2"], viewing: "giant-escape-disc-2", locale: "vi" }]);

    // What it reads stands there before the answer does.
    await hear("status", { stage: "reading", sources: ["Giant Escape Disc 2", "Phí và thời gian giao hàng"] });
    await expect(panel.getByText("Đang xem: Giant Escape Disc 2, Phí và thời gian giao hàng")).toBeVisible();
    await hear("text", "Cỡ M còn 3 chiếc.");
    await expect(panel.getByText("Đang xem:")).toHaveCount(0);
    await hear("status", { tool: "propose_cart_item" });
    await hear("proposal", { id: "offer-1", sku: "TORI-1", name: "Giant Escape Disc 2", options: { size: "M", finish: "Asphalt Green" }, unit_vnd: 14790000, quantity: 1, previous_quantity: 0, expires_at: "2027-01-01T10:30:00Z" });
    await hear("cards", { items: [escape], comparison: false });
    const confirm = panel.getByRole("button", { name: "Xác nhận thêm vào giỏ" });
    await expect(confirm).toBeDisabled();
    // In the end only what the answer has really drawn on.
    await hear("done", { ...done, product_ids: ["giant-escape-disc-2"], sources: ["Giant Escape Disc 2"] });
    await expect(panel.locator("[aria-live=polite]")).toHaveText("AI đã trả lời. Cỡ M còn 3 chiếc.");
    await expect(panel.getByText("Đã xem: Giant Escape Disc 2", { exact: true })).toBeVisible();
    await expect(panel.getByText("Giant Escape Disc 2, Cỡ M, Asphalt Green")).toBeVisible();
    await page.screenshot({ path: info.outputPath("panel.png") });
    expect(confirmed).toBeUndefined();
    await confirm.press("Enter");
    await expect(panel.getByText("Đã thêm vào giỏ.")).toBeVisible();
    expect(confirmed).toEqual({ confirmed: true });
    await panel.getByRole("button", { name: "Chưa hữu ích" }).press("Enter");
    await expect(panel.getByText("Cảm ơn bạn đã đánh giá.")).toBeVisible();
    expect(vote).toEqual({ helpful: false });

    // The talk goes on over the next page, and an answer does not stop for it.
    await field(page).fill("Thế cỡ L?");
    await field(page).press("Enter");
    await hear("text", "Cỡ L cũng còn.");
    await panel.getByRole("list", { name: "Sản phẩm đã xem" }).getByRole("link", { name: "Giant Escape Disc 2" }).press("Enter");
    await expect(page).toHaveURL(/\/bikes\/giant-escape-disc-2$/);
    if (info.project.name === "phone") await open(page).click(); // There it would cover the page.
    await hear("text", "Bạn cao bao nhiêu?");
    await hear("done", done);
    await expect(panel.getByText("Cỡ L cũng còn. Bạn cao bao nhiêu?", { exact: true })).toBeVisible();
    await page.reload();
    await open(page).press("Enter");
    await expect(panel.getByText("Thế cỡ L?")).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await page.keyboard.press("Escape");
    await expect(panel).toBeHidden();
    await expect(open(page)).toBeFocused();
  });
}

test("shows the Marlin recall on a chat cart proposal", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  const { hear } = await chatServer(page);
  await page.goto("/bikes/giant-escape-disc-2");
  await open(page).click();
  await field(page).fill("Thêm Trek Marlin 6 vào giỏ");
  await field(page).press("Enter");
  await hear("proposal", { id: "marlin-offer", sku: "TORI-2", slug: "trek-marlin-6-gen-3", name: "Trek Marlin 6 Gen 3", options: {}, unit_vnd: 15000000, quantity: 1, previous_quantity: 0, expires_at: "2027-01-01T10:30:00Z" });
  await hear("done", done);
  await expect(panelOf(page).getByText("Thu hồi một số xe Trek Marlin · Kiểm tra số sê-ri WTU với Trek trước khi đi xe")).toBeVisible();
});

for (const reducedMotion of ["no-preference", "reduce"] as const) {
  test("an answer runs in like water, motion " + reducedMotion, async ({ page }) => {
    await page.emulateMedia({ reducedMotion });
    const { hear } = await chatServer(page);
    await page.goto("/assistant");
    await field(page).fill("Trek có bền không?");
    await field(page).press("Enter");
    const long = Array.from({ length: 60 }, (_, at) => "từ" + at).join(" ") + ".";
    for (const sentence of ["Có 2 loại:\n", "- Xe phố.\n", "- Xe gấp.\n", long, long]) await hear("text", sentence);
    await expect(page.getByRole("log").getByRole("listitem")).toHaveText(["Xe phố.", "Xe gấp."]);
    const starts = await page.locator(".chat-text span").evaluateAll((all) => all.map((word) => {
      const { animationName, animationDelay } = getComputedStyle(word);
      return animationName === "none" ? null : parseFloat(animationDelay);
    }));
    if (reducedMotion === "reduce") expect(new Set(starts)).toEqual(new Set([null]));
    else {
      // Every word a little after the one before it, over the ends of sentences too. The first
      // waits for nothing, and nobody waits long for the last of a long answer.
      expect(starts.length).toBeGreaterThan(125);
      expect(starts[0]).toBe(0);
      expect(Math.max(...starts as number[])).toBeLessThan(2.5);
    }
    // What stands there stays as it is when the next sentence comes.
    await page.locator(".chat-text span").first().evaluate((word) => { (word as HTMLElement).dataset.seen = "yes"; });
    await hear("text", "Hết.");
    await expect(page.locator(".chat-text")).toContainText("Hết.");
    await expect(page.locator(".chat-text [data-seen]")).toHaveText("Có ");
    await hear("done", done);
    await expect.poll(() => page.locator(".chat-answer *").evaluateAll((all) =>
      all.every((item) => getComputedStyle(item).opacity === "1"))).toBe(true);
    await expect(page.getByRole("log").getByRole("link", { name: "Trò chuyện với nhân viên" })).toHaveAttribute("href", "/support");
    // Reading it again later, nothing moves.
    await page.reload();
    await expect(page.locator(".chat-text")).toContainText("Hết.");
    await expect(page.locator(".chat-text span")).toHaveCount(0);
  });
}

test("a failed question can be asked again", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.route("**/api/chat/stream", (route) => route.fulfill({ status: 429, json: { detail: "Too many questions" } }));
  await page.goto("/bikes");
  await open(page).click();
  const panel = panelOf(page);
  await panel.getByRole("button", { name: "Bé 7 tuổi nên đi xe nào?" }).click();
  await expect(panel.getByRole("alert")).toHaveText("Đang có nhiều người hỏi cùng lúc. Hãy đợi một phút rồi hỏi lại.");
  await page.unroute("**/api/chat/stream");
  await page.route("**/api/chat/stream", (route) => route.abort());
  await panel.getByRole("button", { name: "Gửi lại" }).click();
  await expect(panel.getByRole("alert")).toHaveText(/AI chưa thể trả lời/);
  await expect(panel.getByRole("link", { name: "Mở bộ lọc xe" })).toHaveAttribute("href", "/assistant");
  await page.unroute("**/api/chat/stream");
  let sent = 0;
  await page.route("**/api/chat/stream", (route) => {
    sent += 1;
    return route.fulfill({
      contentType: "text/event-stream", body: `event: text\ndata: "Trek Precaliber 20."\n\nevent: done\ndata: ${JSON.stringify(done)}\n\n`,
    });
  });
  await panel.getByRole("button", { name: "Gửi lại" }).click();
  await expect(panel.getByText("Trek Precaliber 20.", { exact: true })).toBeVisible();
  await expect(panel.getByText("Bé 7 tuổi nên đi xe nào?")).toHaveCount(1);
  await expect(panel.getByRole("log")).toBeFocused();

  let finishDeletion = () => {};
  const delayed = new Promise<void>((resolve) => { finishDeletion = resolve; });
  let deletions = 0;
  await page.route("**/api/chat/history", async (route) => {
    expect(route.request().method()).toBe("DELETE");
    if (++deletions > 1) return route.fulfill({ status: 204 });
    await delayed;
    return route.fulfill({ status: 503 });
  });
  await panel.getByRole("button", { name: "Chat mới" }).press("Enter");
  await expect(panel.getByRole("status")).toHaveText("Đang xóa lịch sử trò chuyện…");
  await expect(panel.getByText("Trek Precaliber 20.", { exact: true })).toBeVisible();
  await field(page).fill("Một câu hỏi mới");
  const send = panel.getByRole("button", { name: "Gửi", exact: true });
  await expect(send).toBeDisabled();
  await field(page).press("Enter");
  finishDeletion();
  await expect(panel.getByRole("alert")).toContainText("Không thể xóa lịch sử trò chuyện.");
  await expect(send).toBeDisabled();
  await field(page).press("Enter");
  expect(sent).toBe(1);

  await page.route("**/api/chat/turns/turn-1", (route) => route.fulfill({ status: 204 }));
  await page.reload();
  await open(page).press("Enter");
  await field(page).fill("Một câu hỏi mới");
  await expect(send).toBeDisabled();
  await panel.getByRole("button", { name: "Thử xóa lại" }).press("Enter");
  await expect(panel.getByRole("button", { name: "Bé 7 tuổi nên đi xe nào?" })).toBeVisible();
  await expect(panel.getByText("Trek Precaliber 20.", { exact: true })).toHaveCount(0);
  await field(page).fill("Một câu hỏi mới");
  await field(page).press("Enter");
  await expect.poll(() => sent).toBe(2);
});

test("does not send while a Vietnamese keyboard is composing", async ({ page }) => {
  const { asked } = await chatServer(page);
  await page.goto("/assistant");
  await field(page).fill("Xe đạp");
  await field(page).dispatchEvent("keydown", { key: "Enter", isComposing: true });
  await expect(field(page)).toHaveValue("Xe đạp");
  expect(await asked()).toEqual([]);
  await field(page).press("Enter");
  await expect.poll(async () => (await asked()).length).toBe(1);
});

test("signing out takes the conversation away", async ({ page }) => {
  const { hear } = await chatServer(page);
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "khach@example.test", role: "customer" } }));
  await page.route("**/api/me/orders", (route) => route.fulfill({ json: [] }));
  await page.route("**/api/logout", (route) => route.fulfill({ status: 204 }));
  await page.goto("/account");
  await open(page).press("Enter");
  await field(page).fill("đơn của mình sao rồi");
  await field(page).press("Enter");
  await hear("text", "Đơn gần nhất của bạn đang chờ.");
  await hear("done", done);
  await expect(page.getByText("Đơn gần nhất của bạn đang chờ.")).toHaveCount(2); // On the page, and read aloud.
  // A deletion that failed must not block the next person.
  await page.route("**/api/chat/history", (route) => route.fulfill({ status: 503 }));
  await page.getByRole("button", { name: "Chat mới" }).press("Enter");
  await expect(page.getByText("Không thể xóa lịch sử trò chuyện.")).toBeVisible();
  await page.getByRole("button", { name: "Đóng khung chat" }).press("Enter");
  await page.unroute("**/api/me");
  await page.getByRole("button", { name: "Đăng xuất" }).press("Enter");
  await expect(page).toHaveURL(/\/account\/login$/);
  await open(page).press("Enter");
  await expect(page.getByText("Đơn gần nhất của bạn đang chờ.")).toHaveCount(0);
  await expect(page.getByText("Không thể xóa lịch sử trò chuyện.")).toHaveCount(0);
  await field(page).fill("Xe đạp");
  await expect(panelOf(page).getByRole("button", { name: "Gửi", exact: true })).toBeEnabled();
});

test("a comparison lists the parts that buyers compare, once the words are there", async ({ page }, info) => {
  const { hear } = await chatServer(page);
  await page.goto("/bikes/giant-escape-disc-2");
  await open(page).click();
  const panel = panelOf(page);
  await field(page).fill("so với Trek FX 2 thì hơn gì");
  await field(page).press("Enter");
  await hear("cards", { comparison: true, items: [
    { ...escape, specs: { "Căm/Spokes": "14g", "Phanh/Brakes": "Tektro HD-R280", "Khung/Frame": "ALUXX-Grade Aluminum" } },
    { ...escape, slug: "trek-fx-2-gen-4", name: "Trek FX 2 Gen 4", from_price_vnd: 19900000, specs: { Brakes: "Tektro HD-R290", Frame: "Alpha Gold Aluminum", Saddle: "Bontrager" } },
  ] });
  await hear("text", "Escape rẻ hơn.");
  const table = panel.getByRole("region", { name: "So sánh sản phẩm" });
  await expect(panel.getByText("Escape rẻ hơn.", { exact: true })).toBeVisible();
  await expect(table).toHaveCount(0);
  await hear("done", { ...done, product_ids: ["giant-escape-disc-2", "trek-fx-2-gen-4"] });
  await expect(table.getByRole("rowheader")).toHaveText(["Giá", "Tồn kho", "Khung", "Phanh", "Yên"]);
  await expect(table.getByRole("row", { name: "Phanh" }).getByRole("cell")).toHaveText(["Tektro HD-R280", "Tektro HD-R290"]);
  await expect(table.getByRole("row", { name: "Yên" }).getByRole("cell")).toHaveText(["—", "Bontrager"]);
  const scrolling = table.getByRole("group", { name: "So sánh sản phẩm" });
  expect(await scrolling.evaluate((clip) => {
    const transcript = clip.closest(".chat-log")!.getBoundingClientRect();
    const frame = clip.getBoundingClientRect();
    clip.scrollLeft = clip.scrollWidth;
    const right = clip.querySelector("thead th:last-child")!.getBoundingClientRect().right;
    clip.scrollLeft = 0;
    return { insideTranscript: frame.left >= transcript.left && frame.right <= transcript.right, lastColumnReachable: right <= frame.right + 1 };
  })).toEqual({ insideTranscript: true, lastColumnReachable: true });
  await page.screenshot({ path: info.outputPath("comparison.png") });
  await table.getByRole("link", { name: "Xem bảng so sánh đầy đủ" }).click();
  await expect(page).toHaveURL(/\/compare\?bike=giant-escape-disc-2&bike=trek-fx-2-gen-4$/);
  await expect(page.getByRole("heading", { name: "So sánh xe đạp." })).toBeVisible();
});

test("the bird lies on no button of a page that opens", async ({ page }) => {
  // The bike stays a photo here: drawing its 3D model in software blocks the page past the wait for the cart.
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/bikes/giant-escape-disc-2");
  await page.getByRole("button", { name: "Thêm vào giỏ" }).click();
  await expect(page.getByText("Đã thêm vào giỏ hàng.")).toBeVisible();
  for (const path of ["/", "/bikes/giant-escape-disc-2", "/gear", "/cart"]) {
    await page.emulateMedia({ reducedMotion: path.startsWith("/bikes/") ? "reduce" : null });
    await page.goto(path);
    await expect(page.getByRole("heading").first()).toBeVisible();
    await page.waitForLoadState("networkidle");
    expect(await underBird(page), path).toEqual([]);
  }
  for (const [path, ready] of [["/test-ride", page.getByRole("combobox", { name: "Xe và cỡ" })], ["/checkout", page.getByRole("button", { name: "Tiếp tục", exact: true })]] as const) {
    await page.goto(path);
    await expect(ready).toBeVisible();
    await page.waitForLoadState("networkidle");
    expect(await underBirdToTheEnd(page), path).toEqual([]);
  }
  // It is there as soon as somebody reads on.
  await page.goto("/");
  await page.mouse.wheel(0, 900);
  await expect(open(page)).toBeVisible();
});

test("an answer that breaks off says so and can be asked again", async ({ page }) => {
  const { hear } = await chatServer(page);
  await page.goto("/gear");
  await open(page).click();
  const panel = panelOf(page);
  await field(page).fill("Phí giao thế nào?");
  await field(page).press("Enter");
  await hear("text", "Phí giao tính theo cân nặng.");
  await hear("notice", { code: "unavailable" });
  await hear("done", { ...done, mode: "fallback" });
  await expect(panel.getByRole("alert")).toHaveText(/Câu trả lời bị ngắt giữa chừng/);
  await expect(panel.getByText("Phí giao tính theo cân nặng.", { exact: true })).toBeVisible();
  await expect(panel.getByText(/câu trả lời có sẵn gần nhất/)).toHaveCount(0);
  await expect(panel.getByRole("link", { name: "Trò chuyện với nhân viên" }).last()).toBeVisible();
  await panel.getByRole("button", { name: "Gửi lại" }).click();
  await hear("text", "Phí từ 20.000 ₫.");
  await hear("notice", { code: "bot_paused" });
  await hear("done", { ...done, mode: "fallback" });
  await expect(panel.getByRole("alert")).toHaveText(/Nhân viên đang trả lời/);
  await expect(panel.getByRole("button", { name: "Gửi lại" })).toHaveCount(0);
});

test("the next person in this tab does not see the talk", async ({ page }) => {
  const talk = (proof?: string) => page.evaluate((id) => sessionStorage.setItem("tori-talk", JSON.stringify({ recent: [], turns: [
    { key: 1, question: "Đơn của tôi đâu?", text: ["Đơn đang giao."], sources: [], cards: [], comparison: [], proof: id, state: "done" }] })), proof);
  await page.goto("/gear");
  await talk("6f0a7a52-7a3e-4d0e-9d7c-3a1f6a1c2b11"); // A turn of a session that has ended.
  await page.reload();
  await open(page).click();
  await expect(panelOf(page).getByText("Bạn cần tìm gì?", { exact: true })).toBeVisible();
  await expect(panelOf(page).getByText("Đơn đang giao.", { exact: true })).toHaveCount(0);

  await talk();
  await page.goto("/account/login");
  await page.getByLabel("Địa chỉ email").fill("delivery-admin@example.test");
  await page.getByLabel("Mật khẩu").fill("aftercare-fixture");
  await page.getByRole("button", { name: "Đăng nhập", exact: true }).click();
  await expect(page).toHaveURL(/\/admin$/); // Staff land at the desk.
  await expect.poll(() => page.evaluate(() => sessionStorage.getItem("tori-talk"))).not.toContain("Đơn của tôi");
});

test("the panel that covers a phone keeps the keyboard inside", async ({ page, isMobile }) => {
  test.skip(!isMobile, "Beside the panel the page stays in use.");
  await page.goto("/gear");
  await open(page).click();
  await expect(panelOf(page)).toBeVisible();
  for (let step = 0; step < 14; step++) await page.keyboard.press("Tab");
  const outside = await page.evaluate(() => !document.activeElement?.closest(".chat-panel, [data-base-ui-focus-guard]") && document.activeElement !== document.body);
  expect(outside).toBe(false);
});

test("the chat button leaves the pay button of the cart free on a tablet", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/bikes/giant-escape-disc-2");
  await page.getByRole("button", { name: "Thêm vào giỏ" }).click();
  await expect(page.getByText("Đã thêm vào giỏ hàng.")).toBeVisible();
  await page.setViewportSize({ width: 800, height: 900 });
  await page.goto("/cart");
  const pay = page.getByRole("link", { name: "Tiếp tục thanh toán" });
  await pay.click({ trial: true }); // Scrolls to it and fails when something lies over it.
  const button = (await pay.boundingBox())!;
  const chat = (await open(page).boundingBox())!;
  expect(chat.y + chat.height).toBeLessThanOrEqual(button.y);
});

test("scrolls to the newest question also in a long talk", async ({ page }) => {
  const { hear } = await chatServer(page);
  await page.goto("/gear");
  await page.evaluate(() => sessionStorage.setItem("tori-talk", JSON.stringify({ recent: [], turns: Array.from({ length: 21 }, (_, at) => (
    { key: at + 1, question: `Câu ${at + 1}`, text: ["Trả lời."], sources: [], cards: [], comparison: [], state: "done" })) })));
  await page.reload();
  await open(page).click();
  await field(page).fill("Câu mới nhất");
  await field(page).press("Enter");
  await hear("text", "Đây.");
  await hear("done", done);
  await expect(panelOf(page).getByText("Câu mới nhất")).toBeInViewport();
});

for (const [code, vi] of [["no_model", true], ["disabled", false]] as const) {
  test(`a shop whose AI is off says so in place of busy (${code})`, async ({ page }) => {
    await page.addInitScript((locale) => localStorage.setItem("tori-locale", locale), vi ? "vi" : "en");
    const { hear } = await chatServer(page);
    await page.goto("/gear");
    await page.getByRole("button", { name: vi ? "Trò chuyện với Tori" : "Chat with Tori" }).click();
    const panel = page.getByRole("dialog");
    const question = panel.getByRole("textbox");
    const off = vi ? "Trợ lý AI đang tắt, cửa hàng trả lời bằng các câu có sẵn." : "The AI assistant is off, so the shop shows its stored answers.";
    await question.fill("?");
    await question.press("Enter");
    await hear("notice", { code });
    await hear("text", "7.");
    await hear("done", { ...done, mode: "fallback" });
    await expect(panel.getByText(`${off} ${vi ? "Đây là câu trả lời có sẵn gần nhất của cửa hàng." : "This is the closest answer that the shop has ready."}`, { exact: true })).toBeVisible();
    await question.fill("??");
    await question.press("Enter");
    await hear("notice", { code });
    await hear("done", { ...done, mode: "fallback" });
    await expect(panel.getByRole("alert")).toHaveText(`${off} ${vi ? "Chưa có câu nào khớp với câu hỏi này, bạn hãy dùng bộ lọc xe hoặc hỏi nhân viên." : "None matches this question yet, so try the bike filter or ask staff."}`);
    await expect(panel.getByRole("button", { name: vi ? "Gửi lại" : "Resend" })).toHaveCount(0);
  });
}

test("shows two questions and staff access before opening the rest", async ({ page }) => {
  await page.route("**/api/chat/capabilities", (route) => route.fulfill({ json: { shop_tools: false } }));
  await page.goto("/bench");
  const opener = page.locator(".chat-open");
  await opener.press("Enter");
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByText("Nhân viên", { exact: true })).toBeVisible();
  await expect(dialog.locator(".chat-hello > ul button")).toHaveCount(2);
  await dialog.getByText("Xem thêm", { exact: true }).press("Enter");
  await expect(dialog.getByRole("button", { name: "Mình cao 1m70 thì đi cỡ nào?" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(opener).toBeFocused();
});
