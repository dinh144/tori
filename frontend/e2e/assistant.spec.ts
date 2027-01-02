import { AxeBuilder } from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import { chatServer, done } from "./chat-stream";
import { painted } from "./painted";

for (const locale of ["vi", "en"] as const) {
  for (const theme of ["light", "dark"] as const) {
    test(`shopping assistant ${locale} ${theme}`, async ({ page }, info) => {
      const vi = locale === "vi";
      await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
      await page.addInitScript((lang) => localStorage.setItem("tori-locale", lang), locale);
      await page.goto("/assistant");
      await expect(page.getByRole("button", { name: vi ? "Trò chuyện với Tori" : "Chat with Tori" })).toHaveCount(0);
      await page.locator(".assistant-bike-filters summary").click();
      await page.locator("select[name=style]").selectOption("city");
      await page.locator("input[name=size]").fill("M");
      await page.getByLabel(vi ? /Ngân sách/ : /Maximum budget/).fill("14790000");
      await page.getByRole("button", { name: vi ? "Tìm xe" : "Find a bike", exact: true }).press("Enter");
      await page.locator("article").filter({ hasText: "TORI-GIANT-ESCAPE-DISC-2-3" }).getByRole("button", { name: vi ? "Xem lại trước khi thêm" : "Review before adding" }).press("Enter");
      const confirm = page.getByRole("button", { name: vi ? "Xác nhận thêm vào giỏ" : "Confirm add to cart" });
      await expect(confirm).toBeVisible();
      await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
      const cart = async () => page.evaluate(async () => (await (await fetch("/api/cart")).json()).lines);
      expect(await cart()).toEqual([]);
      await page.locator(".cart-trigger").press("Enter");
      await expect(page.getByText(vi ? "Giỏ hàng đang trống." : "Your cart is empty.")).toBeVisible();
      await page.keyboard.press("Escape");
      await expect(page.locator(".cart-trigger")).toHaveAccessibleName(vi ? "Giỏ hàng (0)" : "Cart (0)");
      await painted(page);
      await page.screenshot({ path: info.outputPath("review.png"), fullPage: true });
      await confirm.press("Enter");
      await expect(page.getByRole("status")).toHaveText(vi ? "Đã thêm vào giỏ" : "Added to cart");
      expect(await cart()).toMatchObject([{ sku: "TORI-GIANT-ESCAPE-DISC-2-3", quantity: 1 }]);
      await expect(page.locator(".cart-trigger")).toHaveAccessibleName(vi ? "Giỏ hàng (1)" : "Cart (1)");
      const order = "9b046c47-d238-456c-b8bc-bb92fbadd425";
      await page.route("**/api/chat", (route) => route.fulfill({ json: { status: "kept", eta: "2027-01-11" } }));
      await page.locator(".assistant-order summary").press("Enter");
      await page.locator('[name="order"]').fill(order);
      await page.locator('[name="order"]').press("Enter");
      await expect(page.locator("details [role=status]")).toContainText("2027");
      const consent = page.getByRole("checkbox");
      await expect(consent).not.toBeChecked();
      await consent.press("Space");
      await page.route("**/api/support/threads", (route) => route.fulfill({ json: { role: "customer", order_id: null, threads: [], open: true, next_open: null } }));
      await page.locator('a[href="/support"]').click();
      await expect(page).toHaveURL(/\/support$/);
      const handoff = await page.evaluate(() => history.state.usr);
      expect(handoff.shoppingChat).toHaveLength(3);
      expect(JSON.stringify(handoff)).toContain("TORI-GIANT-ESCAPE-DISC-2-3");
      expect(JSON.stringify(handoff)).toContain("TORI-GIANT-ESCAPE-DISC-2-4");
      expect(JSON.stringify(handoff)).not.toMatch(/9b046c47|2027|kept/);
      await expect(page.getByRole("textbox", { name: vi ? "Tin nhắn" : "Message" })).toHaveValue(handoff.shoppingChat.join("\n"));
    });
  }
}

const bottle = { slug: "camelbak-podium-620", name: "CamelBak Podium", kind: "accessory", category: "bottle", poster_path: null, from_price_vnd: 249000, available: 3 };
const offer = { slug: bottle.slug, id: "fake-proposal", sku: "PODIUM-620", name: "CamelBak Podium", options: { size: "OSFM", finish: "black" }, unit_vnd: 249000, quantity: 1, previous_quantity: 0, expires_at: "2027-01-01T10:30:00Z" };

for (const locale of ["vi", "en"] as const) {
  test(`Tori AI streams, stops, and presents server cards in ${locale}`, async ({ page }, info) => {
    const vi = locale === "vi";
    await page.emulateMedia({ colorScheme: vi ? "dark" : "light", reducedMotion: "reduce" });
    await page.addInitScript((language) => localStorage.setItem("tori-locale", language), locale);
    const { hear } = await chatServer(page);
    let confirmations = 0;
    await page.route("**/api/chat/proposals/fake-proposal/confirm", (route) => {
      expect(route.request().postDataJSON()).toEqual({ confirmed: true });
      confirmations += 1;
      return route.fulfill({ json: { revision: 2 } });
    });
    let rating: unknown;
    await page.route("**/api/chat/turns/turn-1/rating", (route) => {
      rating = route.request().postDataJSON();
      return route.fulfill({ status: 204 });
    });
    await page.goto("/gear/camelbak-podium-620");
    const about = page.getByRole("region", { name: vi ? "Hỏi AI Tori về sản phẩm này" : "Ask Tori AI about this product" });
    await expect(about.getByRole("button")).toHaveText(vi
      ? ["Có những cỡ nào, cỡ nào còn hàng?", "Sản phẩm này nặng bao nhiêu?", "Dung tích của sản phẩm này là bao nhiêu?", "Viết câu hỏi"]
      : ["Which sizes are in stock?", "How much does this weigh?", "What is the capacity of this product?", "Write a question"]);
    await about.getByRole("button", { name: vi ? "Viết câu hỏi" : "Write a question" }).press("Enter");
    const panel = page.getByRole("dialog", { name: vi ? "Trợ lý AI của Tori" : "Tori AI assistant" });
    const input = panel.getByRole("textbox", { name: vi ? "Câu hỏi cho AI" : "Question for AI" });
    const said = vi ? "Đây là gợi ý đã kiểm tra." : "Here is a checked suggestion.";
    await input.fill(vi ? "Hỏi về bình nước" : "Ask about a bottle");
    await input.press("Enter");
    await hear("text", said);
    await hear("cards", { items: [bottle], comparison: false });
    await expect(panel.getByText(said, { exact: true })).toBeVisible();
    await panel.getByRole("button", { name: vi ? "Dừng trả lời" : "Stop answer" }).press("Enter");
    await expect(page.locator("html")).toHaveAttribute("data-ai-aborted", "true");
    await expect(panel.locator("[aria-live=polite]")).toContainText(vi ? "Đã dừng" : "Answer stopped");
    await expect(panel.getByRole("link", { name: "CamelBak Podium" })).toHaveCount(0);
    await expect(input).toBeFocused();
    await input.fill(vi ? "Thêm bình vào giỏ" : "Propose adding the bottle");
    await input.press("Enter");
    await hear("text", said);
    await hear("proposal", offer);
    await hear("notice", { code: "handover", reason: "fit" });
    await hear("cards", { items: [bottle], comparison: false });
    await hear("done", { ...done, mode: "handover", product_ids: [bottle.slug] });
    await expect(panel.getByRole("link", { name: "CamelBak Podium" })).toHaveAttribute("href", "/gear/camelbak-podium-620");
    await expect(panel.locator("[aria-live=polite]")).toContainText(vi ? "AI đã trả lời" : "AI replied");
    const confirm = panel.getByRole("button", { name: vi ? "Xác nhận thêm vào giỏ" : "Confirm add to cart" });
    await expect(confirm).toBeEnabled();
    await expect(panel.getByText(vi ? "CamelBak Podium, Một cỡ, Đen" : "CamelBak Podium, One size, black", { exact: true })).toBeVisible();
    expect(confirmations).toBe(0);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await confirm.press("Enter");
    await expect(panel.getByRole("status")).toHaveText(vi ? "Đã thêm vào giỏ. Xem giỏ hàng" : "Added to cart. View cart");
    expect(confirmations).toBe(1);
    const helpful = panel.getByRole("button", { name: vi ? "Hữu ích" : "Helpful", exact: true });
    await helpful.press("Enter");
    await expect(helpful).toHaveAttribute("aria-pressed", "true");
    expect(rating).toEqual({ helpful: true });
    const summary = panel.getByRole("checkbox");
    await expect(summary).not.toBeChecked();
    const preview = await panel.locator("blockquote p").allTextContents();
    await summary.press("Space");
    await painted(page);
    await page.screenshot({ path: info.outputPath("product-chat.png") });
    await panel.locator(".chat-handover").getByRole("link", { name: vi ? "Trò chuyện với nhân viên" : "Talk to staff" }).press("Enter");
    const handoff = await page.evaluate(() => history.state.usr.shoppingChat);
    expect(handoff).toEqual(preview);
    expect(handoff).toEqual(vi ? [
      "Yêu cầu nhân viên giúp qua trợ lý AI. Cần kiểm tra cỡ xe hoặc độ tương thích.",
      "Sản phẩm đã xem: CamelBak Podium",
      "Khách hỏi: “Hỏi về bình nước” → “Thêm bình vào giỏ”",
      "AI đã trả lời: Đây là gợi ý đã kiểm tra.",
    ] : [
      "Customer requested help from staff via the AI assistant. Help with sizing or compatibility.",
      "Products viewed: CamelBak Podium",
      "Customer asked: “Ask about a bottle” → “Propose adding the bottle”",
      "AI replied: Here is a checked suggestion.",
    ]);
  });
}

test("bike pages suggest questions that the record answers", async ({ page }, info) => {
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  const { asked } = await chatServer(page);
  await page.goto("/bikes/canyon-grizl-6");
  const about = page.getByRole("region", { name: "Ask Tori AI about this product" });
  await about.getByRole("button", { name: "What brakes does this bike have?" }).press("Enter");
  await expect(page.getByRole("dialog").getByText("What brakes does this bike have?")).toBeVisible();
  await expect.poll(asked).toMatchObject([{ message: "What brakes does this bike have?", product_ids: ["canyon-grizl-6"] }]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await painted(page);
  await page.screenshot({ path: info.outputPath("bike-chat.png") });
});

for (const ending of ["error event", "lost connection", "failure notice", "silence"] as const) {
  test(`an answer that ends in ${ending} leaves no card or offer`, async ({ page }) => {
    await page.clock.install();
    await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
    const { hear } = await chatServer(page);
    await page.goto("/gear/camelbak-podium-620");
    await page.getByRole("button", { name: "Chat with Tori" }).click();
    const panel = page.getByRole("dialog");
    await expect(panel.getByText("Do not enter names, phone numbers")).toBeVisible();
    await panel.getByRole("textbox", { name: "Question for AI" }).fill("Add the bottle to my cart");
    await panel.getByRole("button", { name: "Send", exact: true }).click();
    await hear("cards", { items: [bottle], comparison: false });
    await hear("proposal", offer);
    const proposed = panel.getByText("Review before adding to cart");
    const card = panel.getByRole("link", { name: "CamelBak Podium" });
    await expect(proposed).toBeVisible();
    await expect(card).toBeVisible();
    if (ending === "silence") {
      // The fake clock also moves with real time: stop it, so that a slow machine cannot pass the 30 seconds early.
      await page.clock.pauseAt(await page.evaluate(() => Date.now() + 1_000));
      await page.clock.runFor(25_000);
      await expect(proposed).toBeVisible();
      await page.clock.runFor(5_000);
    } else if (ending === "error event") await hear("error", { code: "broken" });
    else if (ending === "lost connection") await hear(null);
    else {
      await hear("notice", { code: "timeout" });
      await hear("done", { mode: "fallback", product_ids: [], sources: [], turn_id: "t" });
    }
    await expect(panel.locator("[aria-live=polite]")).toContainText("AI could not answer");
    await expect(proposed).toHaveCount(0);
    await expect(card).toHaveCount(0);
    await expect(panel.getByRole("button", { name: "Stop answer" })).toHaveCount(0);
  });
}

test("assistant Send meets the shared control height", async ({ page, isMobile }) => {
  await page.goto("/assistant");
  const send = page.getByRole("button", { name: "Gửi câu hỏi", exact: true });
  await expect(send).toBeVisible();
  expect((await send.boundingBox())!.height).toBeGreaterThanOrEqual(isMobile ? 48 : 44);
});

test("a busy minute asks the visitor to wait and needs all three bike filters", async ({ page }) => {
  const filters: unknown[] = [];
  const recommendations: unknown[] = [];
  await page.route("**/api/chat/stream", (route) => {
    filters.push(route.request().postDataJSON().filters);
    return route.fulfill({ status: 429, json: { detail: "Too many questions" } });
  });
  await page.route("**/api/recommendations", (route) => {
    recommendations.push(route.request().postDataJSON());
    return route.continue();
  });
  await page.goto("/assistant");
  const question = page.getByRole("textbox", { name: "Câu hỏi cho AI" });
  const panel = page.locator(".assistant-main");
  const send = panel.getByRole("button", { name: "Gửi câu hỏi", exact: true });
  const ask = async (number: number) => {
    await question.fill(`Tìm xe đi phố ${number}`);
    await send.click();
    await expect(send).toBeVisible();
    await expect(panel.locator("p:not(.sr-only)", { hasText: "Hãy đợi một phút" }).last()).toBeVisible();
  };
  await ask(1);
  expect(filters).toEqual([undefined]);
  expect(recommendations).toEqual([]);
  await page.locator(".assistant-bike-filters summary").click();
  await page.locator("select[name=style]").selectOption("city");
  await page.locator("input[name=size]").fill("M");
  await ask(2);
  expect(filters).toEqual([undefined, undefined]);
  expect(recommendations).toEqual([]);
  await page.locator("input[name=budget]").fill("14790000");
  await ask(3);
  await expect(panel.getByRole("link", { name: /Giant Escape Disc 2/ })).toBeVisible();
  expect(recommendations).toEqual([{ locale: "vi", style: "city", size: "M", budget_vnd: 14790000 }]);
  await expect(panel.getByText("AI chưa thể trả lời")).toHaveCount(0);
});

for (const ending of ["Stop", "the deadline"] as const) {
  test(`${ending} ends the wait for the bikes of a busy minute`, async ({ page }) => {
    await page.clock.install();
    await page.route("**/api/chat/stream", (route) => route.fulfill({ status: 429, json: { detail: "Too many questions" } }));
    await page.route("**/api/recommendations", () => undefined); // Never answers.
    await page.goto("/assistant");
    await page.locator(".assistant-bike-filters summary").click();
    await page.locator("select[name=style]").selectOption("city");
    await page.locator("input[name=size]").fill("M");
    await page.locator("input[name=budget]").fill("14790000");
    const question = page.getByRole("textbox", { name: "Câu hỏi cho AI" });
    await question.fill("Tìm xe đi phố");
    const asked = page.waitForRequest("**/api/recommendations");
    await question.press("Enter");
    await asked;
    const panel = page.locator(".assistant-main");
    const stop = panel.getByRole("button", { name: "Dừng trả lời" });
    await expect(stop).toBeVisible();
    if (ending === "Stop") await stop.click();
    else await page.clock.runFor(31_000);
    await expect(stop).toHaveCount(0);
    await expect(panel.locator("p:not(.sr-only)", { hasText: "Hãy đợi một phút" })).toBeVisible();
  });
}

for (const [code, vi, en] of [
  ["turn_limit", "Hôm nay bạn đã dùng hết lượt hỏi AI", "You have used all your AI questions for today"],
  ["address_limit", "Hôm nay mạng bạn đang dùng đã hết lượt hỏi AI", "The network you are on has used all its AI questions for today"],
  ["budget", "AI đang tạm nghỉ", "The AI is taking a break"],
] as const) {
  for (const locale of ["vi", "en"] as const) {
    test(`the ${code} notice says why and keeps the matching bikes in ${locale}`, async ({ page }) => {
      await page.addInitScript((language) => localStorage.setItem("tori-locale", language), locale);
      const events: [string, unknown][] = [
        ["notice", { code }],
        ["cards", { items: [{ slug: "giant-escape-disc-2", name: "Giant Escape Disc 2", kind: "bike", category: "city", poster_path: null, from_price_vnd: 14790000, available: null }], comparison: false }],
        ["done", { mode: "fallback", product_ids: [], sources: [], turn_id: "t" }],
      ];
      await page.route("**/api/chat/stream", (route) => route.fulfill({
        contentType: "text/event-stream", body: events.map(([name, data]) => `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`).join(""),
      }));
      await page.goto("/assistant");
      const question = page.getByRole("textbox", { name: locale === "vi" ? "Câu hỏi cho AI" : "Question for AI" });
      await question.fill("Giant Escape");
      await question.press("Enter");
      const panel = page.locator(".assistant-main");
      const line = locale === "vi" ? vi : en;
      await expect(panel.locator("p:not(.sr-only)", { hasText: line })).toBeVisible();
      await expect(panel.locator("[aria-live=polite]")).toContainText(line);
      await expect(panel.getByRole("link", { name: "Giant Escape Disc 2" })).toBeVisible();
      await expect(panel.getByRole("button", { name: locale === "vi" ? "Gửi lại" : "Resend" })).toHaveCount(0);

      // The same limit, when the shop has an answer of its own.
      const answer = locale === "vi" ? "Phí giao tính theo cân nặng." : "Delivery is charged by weight.";
      events.splice(1, 0, ["text", answer]);
      await question.fill("Ship?");
      await question.press("Enter");
      await expect(panel.locator(".chat-turn").last().getByText(answer, { exact: true })).toBeVisible();
      await expect(panel.locator(".chat-turn").last().locator("small", { hasText: line })).toBeVisible();
      await expect(panel.locator("[aria-live=polite]")).toContainText(line);
      await expect(panel.locator("[aria-live=polite]")).toContainText(answer);
    });
  }
}

test("the bike filter names size and colour as the shop does", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("tori-locale", "vi"));
  await page.goto("/assistant");
  await page.locator(".assistant-bike-filters summary").click();
  await page.locator("select[name=style]").selectOption("city");
  await page.locator("input[name=size]").fill("M");
  await page.getByLabel(/Ngân sách tối đa/).fill("14790000");
  await page.getByRole("button", { name: "Tìm xe", exact: true }).click();
  await expect(page.getByText("Còn hàng: Cỡ M, Asphalt Green · TORI-GIANT-ESCAPE-DISC-2-3", { exact: true })).toBeVisible();
});

test("no-model chat falls back to the current bike filter", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  await page.goto("/assistant");
  await expect(page.getByText("Do not enter names, phone numbers")).toBeVisible();
  await page.locator(".assistant-bike-filters summary").click();
  await page.locator("select[name=style]").selectOption("city");
  await page.locator("input[name=size]").fill("M");
  await page.getByLabel(/Maximum budget/).fill("14790000");
  const question = page.getByRole("textbox", { name: "Question for AI" });
  await question.fill("Show me a bike");
  await question.press("Enter");
  const panel = page.getByRole("region", { name: "Chat with Tori AI" });
  await expect(panel.locator("[aria-live=polite]")).toContainText("None matches this question yet, so try the bike filter or ask staff.");
  await expect(panel.getByRole("link", { name: /Giant Escape Disc 2/ })).toBeVisible();
  await expect(panel.getByRole("link", { name: /Talk to staff/ })).toHaveAttribute("href", "/support");
  // The bike comes once for each colour in stock; staff read its name once.
  await expect(panel.getByText(/^Products viewed: Giant Escape Disc 2$/)).toBeVisible();
});

test.describe("assistant administration", () => {
  test.describe.configure({ timeout: 60000 });
  const ready = expect.configure({ timeout: 20000 });

  for (const locale of ["vi", "en"] as const) {
    test(`admin sees turns and changes the caps in ${locale}`, async ({ page }, info) => {
      const vi = locale === "vi";
      await page.emulateMedia({ colorScheme: vi ? "light" : "dark", reducedMotion: "reduce" });
      await page.addInitScript((language) => localStorage.setItem("tori-locale", language), locale);
      await page.route("**/api/**", (route) => route.fulfill({ status: 404 }));
      await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@tori.test", role: "admin" } }));
      let setting = { enabled: true, daily_nanodollars: null, monthly_nanodollars: null };
      const changes: unknown[] = [];
      await page.route("**/api/admin/assistant", (route) => {
        if (route.request().method() === "PATCH") {
          const change = route.request().postDataJSON();
          changes.push(change);
          setting = { ...setting, ...change };
        }
        return route.fulfill({ json: setting });
      });
      const turn = { at: "2026-12-22T03:00:00Z", tools: [], stops: [], milliseconds: 1840, nanodollars: 0, helpful: null, reason: null, corrections: [] };
      await page.route("**/api/admin/assistant/turns", (route) => route.fulfill({ json: {
        today_nanodollars: 1.2e6, month_nanodollars: 3.4e7, helpful: 3, unhelpful: 1, corrected: 1,
        turns: [
          { ...turn, id: "a", mode: "model", tools: ["search_products", "get_products"], stops: ["tool_use", "end_turn"], nanodollars: 6e5, helpful: true, corrections: ["offer", "price"] },
          { ...turn, id: "b", mode: "fallback", reason: "unavailable" },
        ],
      } }));
      await page.goto("/admin/assistant");
      const table = page.getByRole("table", { name: vi ? "Lượt trò chuyện gần đây" : "Recent turns" });
      const rows = table.getByRole("row");
      await ready(rows).toHaveCount(3);
      const first = rows.nth(1);
      const disclosure = first.locator("summary");
      const mobile = info.project.name === "phone";
      const turnDetails = first.locator(mobile ? ".assistant-log-compact" : ".assistant-log-wide");
      const toolText = turnDetails.getByText(vi ? "tìm sản phẩm, đọc sản phẩm" : "product search, product details", { exact: true });
      if (mobile) {
        await expect(toolText).toHaveCount(1);
        await expect(toolText).toBeHidden();
        await disclosure.focus();
        await page.keyboard.press("Enter");
        await expect(disclosure).toBeFocused();
      }
      await expect(toolText).toBeVisible();
      await expect(turnDetails.getByText(vi ? "gọi công cụ, trả lời xong" : "used a tool, finished", { exact: true })).toBeVisible();
      await expect(turnDetails.getByText(vi ? "ưu đãi, giá" : "offer, price", { exact: true })).toBeVisible();
      await expect(rows.nth(2)).toContainText(vi ? "Dự phòng · AI không trả lời" : "Fallback · AI unavailable");
      await expect(table).not.toContainText(/[a-z]_[a-z]/);
      await expect(page.getByText(vi ? "Có câu bị thay" : "Corrected answers", { exact: true }).locator("..")).toContainText("1");
      const monthSpend = page.getByText(vi ? "US$0,0340" : "US$0.0340", { exact: true }).filter({ visible: true });
      await expect(monthSpend).toBeVisible();
      const daily = page.getByLabel(vi ? /Mức chi tối đa mỗi ngày/ : /Daily spending cap/);
      const monthly = page.getByLabel(vi ? /Mức chi tối đa mỗi tháng/ : /Monthly spending cap/);
      if (mobile) await expect(monthly.locator("../..").getByText(vi ? "US$0,0340" : "US$0.0340", { exact: true })).toBeVisible();
      const save = page.getByRole("button", { name: vi ? "Lưu mức chi" : "Save caps" });
      await expect(monthly).toHaveValue("");
      if (vi) {
        await page.getByRole("heading", { level: 1 }).evaluate((heading) => {
          (document.activeElement as HTMLElement | null)?.blur();
          heading.scrollIntoView({ block: "start" });
          window.scrollTo(0, 0);
        });
        await painted(page);
        await page.screenshot({ path: info.outputPath("assistant-light.jpg"), fullPage: true });
        await page.emulateMedia({ colorScheme: "dark", reducedMotion: "reduce" });
        await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
        await painted(page);
        await page.screenshot({ path: info.outputPath("assistant-dark.jpg"), fullPage: true });
      }
      await daily.fill("0");
      await monthly.fill("4.5");
      await save.press("Enter");
      await expect.poll(() => changes.at(-1)).toEqual({ daily_nanodollars: 0, monthly_nanodollars: 4.5e9 });
      await expect(page.getByRole("status").filter({ hasText: vi ? /^Đã lưu mức chi\. .*mỗi tháng: US\$4,50\.$/ : /^Caps saved\. .*per month: US\$4\.50\.$/ })).toBeVisible();
      await monthly.fill("");
      await save.press("Enter");
      await expect.poll(() => changes.at(-1)).toEqual({ daily_nanodollars: 0, monthly_nanodollars: null });
      await expect(save).toBeEnabled();
      await monthly.fill("50.001");
      await save.press("Enter");
      expect(await monthly.evaluate((input: HTMLInputElement) => input.validity.valid)).toBe(false);
      expect(changes).toHaveLength(2);
      await monthly.fill("34");
      const toggle = page.getByRole("switch", { name: vi ? "Cho phép trợ lý AI" : "Enable AI assistant" });
      await toggle.press("Space");
      await expect(toggle).toHaveAttribute("aria-checked", "false");
      await expect(toggle).toBeFocused();
      expect(changes.at(-1)).toEqual({ enabled: false });
      await expect(monthly).toHaveValue("34");
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
      expect((await new AxeBuilder({ page }).include(".assistant-admin").withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze()).violations).toEqual([]);
      await page.addStyleTag({ content: "html { font-size: 200% !important; }" });
      for (const width of [390, 768, 1440]) {
        await page.setViewportSize({ width, height: 900 });
        expect(await page.locator(".assistant-admin").evaluate((node) => node.scrollWidth <= node.clientWidth + 1), `assistant content reflows at ${width}px`).toBe(true);
      }
    });
  }

  test("admin assistant recovers the log separately and preserves caps after a refused write", async ({ page }) => {
    await page.route("**/api/**", (route) => route.fulfill({ status: 404 }));
    await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@tori.test", role: "admin" } }));
    let settingsReads = 0;
    let logReads = 0;
    await page.route("**/api/admin/assistant", (route) => {
      if (route.request().method() === "PATCH") return route.fulfill({ status: 403 });
      settingsReads += 1;
      return route.fulfill({ json: { enabled: true, daily_nanodollars: 0, monthly_nanodollars: null } });
    });
    await page.route(/\/api\/admin\/assistant\/turns(?:\?|$)/, (route) => {
      const retried = new URL(route.request().url()).searchParams.has("v");
      if (retried) logReads += 1;
      return !retried ? route.fulfill({ status: 500 }) : route.fulfill({ json: {
        today_nanodollars: 0, month_nanodollars: 0, helpful: 0, unhelpful: 0, corrected: 0, turns: [],
      } });
    });
    await page.goto("/admin/assistant");
    const daily = page.getByLabel(/Mức chi tối đa mỗi ngày/);
    await ready(daily).toHaveValue("0");
    await ready(page.getByRole("alert")).toHaveText("Không tải được nhật ký AI.");
    const readsBeforeRetry = settingsReads;
    await daily.fill("2.34");
    await page.getByRole("button", { name: "Lưu mức chi" }).press("Enter");
    await expect(page.getByRole("alert").filter({ hasText: "Chưa lưu được hạn mức." })).toBeVisible();
    await expect(daily).toHaveValue("2.34");
    await expect(page.getByText(/Đã lưu mức chi/)).toHaveCount(0);
    await page.getByRole("button", { name: "Tải lại nhật ký" }).press("Enter");
    await expect(page.getByText("Chưa có lượt trò chuyện", { exact: true })).toBeVisible();
    await expect(daily).toHaveValue("2.34");
    expect(settingsReads).toBe(readsBeforeRetry);
    expect(logReads).toBe(1);
  });

  test("admin assistant denies staff without requesting caps or private log data", async ({ page }) => {
    await page.route("**/api/**", (route) => route.fulfill({ status: 404 }));
    await page.route("**/api/me", (route) => route.fulfill({ json: { email: "staff@tori.test", role: "staff", stores: [] } }));
    const requests: string[] = [];
    await page.route("**/api/admin/assistant**", (route) => {
      requests.push(route.request().method());
      return route.fulfill({ status: 403 });
    });
    await page.goto("/admin/assistant");
    await ready(page.getByRole("heading", { name: "Bạn không có quyền truy cập" })).toBeVisible();
    await expect(page.getByRole("switch")).toHaveCount(0);
    await expect(page.getByRole("table")).toHaveCount(0);
    expect(requests).toEqual([]);
  });
});

test("Marlin recall in recommendations and chat proposals", async ({ page }, info) => {
  const bike = { ...offer, slug: "trek-marlin-6-gen-3", sku: "TORI-TREK-MARLIN-6-GEN-3-1", name: "Trek Marlin 6 Gen 3", options: { size: "XS", finish: "Lava" }, unit_vnd: 22900000 };
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  const { hear } = await chatServer(page);
  await page.route("**/api/chat", (route) => route.fulfill({ json: [bike] }));
  await page.goto("/assistant");
  await page.locator(".assistant-bike-filters summary").click();
  await page.locator("select[name=style]").selectOption("city");
  await page.locator("input[name=size]").fill("M");
  await page.getByLabel(/Maximum budget/).fill("25000000");
  await page.getByRole("button", { name: "Find a bike" }).click();
  await expect(page.getByRole("article").getByText(/Check the WTU serial number/)).toBeVisible();
  await page.goto("/bikes");
  await page.getByRole("button", { name: "Chat with Tori" }).click();
  const panel = page.getByRole("dialog");
  await panel.getByRole("textbox", { name: "Question for AI" }).fill("Add the Marlin to my cart");
  await panel.getByRole("button", { name: "Send", exact: true }).click();
  await hear("proposal", bike);
  await hear("done", done);
  await expect(panel.getByText(/Check the WTU serial number/)).toBeVisible();
  await expect(panel.getByRole("button", { name: "Confirm add to cart" })).toBeEnabled();
  await page.screenshot({ path: info.outputPath("chat.png") });
});

test("shows blank bike constraints and keeps refused order lookup out of chat", async ({ page }) => {
  await page.route("**/api/chat", (route) => route.fulfill({ status: 401 }));
  await page.goto("/assistant");
  await expect(page.locator(".assistant-main .chat-hello > ul button")).toHaveCount(3);
  await page.locator(".assistant-bike-filters summary").press("Enter");
  await expect(page.locator("[name=style]")).toHaveValue("");
  await expect(page.locator("[name=size]")).toHaveValue("");
  await page.locator(".assistant-order summary").press("Enter");
  await page.locator("[name=order]").fill("private-order");
  await page.getByRole("button", { name: "Xem trạng thái" }).press("Enter");
  await expect(page.locator(".assistant-order").getByRole("alert")).toContainText("Không tìm thấy đơn");
  await expect(page.locator(".assistant-main .chat-turn")).toHaveCount(0);
});
