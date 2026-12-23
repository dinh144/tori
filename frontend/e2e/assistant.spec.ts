import { expect, test } from "@playwright/test";

for (const locale of ["vi", "en"] as const) {
  for (const theme of ["light", "dark"] as const) {
    test(`shopping assistant ${locale} ${theme}`, async ({ page }, info) => {
      const vi = locale === "vi";
      await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
      await page.addInitScript((lang) => localStorage.setItem("tori-locale", lang), locale);
      await page.goto("/assistant");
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
      await page.screenshot({ path: info.outputPath("review.png"), fullPage: true });
      await confirm.press("Enter");
      await expect(page.getByRole("status")).toHaveText(vi ? "Đã thêm vào giỏ" : "Added to cart");
      expect(await cart()).toMatchObject([{ sku: "TORI-GIANT-ESCAPE-DISC-2-3", quantity: 1 }]);
      await expect(page.locator(".cart-trigger")).toHaveAccessibleName(vi ? "Giỏ hàng (1)" : "Cart (1)");
      const order = "9b046c47-d238-456c-b8bc-bb92fbadd425";
      await page.route("**/api/chat", (route) => route.fulfill({ json: { status: "kept", eta: "2027-01-11" } }));
      await page.locator(".assistant summary").press("Enter");
      await page.locator('[name="order"]').fill(order);
      await page.locator('[name="order"]').press("Enter");
      await expect(page.locator("details [role=status]")).toContainText("2027");
      let sent = "";
      await page.route("**/api/support/threads", (route) => {
        if (route.request().method() === "POST") sent = route.request().postDataJSON().body;
        return route.fulfill({ json: { role: "customer", order_id: null, threads: [], open: true, next_open: null } });
      });
      const panel = page.locator(".assistant-chat");
      await panel.getByRole("button", { name: vi ? "Nói với nhân viên" : "Talk to staff" }).press("Enter");
      const consent = panel.getByRole("checkbox");
      await expect(consent).not.toBeChecked();
      await consent.press("Space");
      await panel.getByRole("textbox").fill("Help");
      await panel.getByRole("textbox").press("Enter");
      await expect.poll(() => sent).toMatch(/Help$/);
      expect(sent).toContain("TORI-GIANT-ESCAPE-DISC-2-3");
      expect(sent).toContain("TORI-GIANT-ESCAPE-DISC-2-4");
      expect(sent).not.toMatch(/9b046c47|2027|kept/);
    });
  }
}

for (const locale of ["vi", "en"] as const) {
  test(`Tori AI streams, stops, and presents server cards in ${locale}`, async ({ page }, info) => {
    const vi = locale === "vi";
    await page.emulateMedia({ colorScheme: vi ? "dark" : "light", reducedMotion: "reduce" });
    await page.addInitScript((language) => {
      localStorage.setItem("tori-locale", language);
      const original = window.fetch.bind(window);
      let count = 0;
      window.fetch = (resource, init) => {
        if (resource !== "/api/chat/stream") return original(resource, init);
        count += 1;
        const event = (name: string, data: unknown) => new TextEncoder().encode(`event: ${name}\r\ndata: ${JSON.stringify(data)}\r\n\r\n`);
        const stream = new ReadableStream({ start(controller) {
          const sentence = language === "vi" ? "Đây là gợi ý đã kiểm tra." : "Here is a checked suggestion.";
          const bytes = event("text", sentence);
          const middle = Math.floor(bytes.length / 2);
          controller.enqueue(event("status", { stage: "thinking" }));
          controller.enqueue(event("status", { step: 1, tool: "get_store_stock" }));
          if (count === 2) {
            controller.enqueue(event("status", { step: 1, tool: "get_store_stock", state: "done", names: ["CamelBak Podium"], options: { size: "620 ml", finish: "Black" }, stores: { hcmc: 3, hanoi: 0 }, at: "2026-12-23T03:15:00Z" }));
            controller.enqueue(event("status", { step: 2, tool: "find_size" }));
            controller.enqueue(event("status", { step: 2, tool: "find_size", state: "empty", sizes: [] }));
          }
          controller.enqueue(bytes.slice(0, middle));
          controller.enqueue(bytes.slice(middle));
          if (count === 1) {
            init?.signal?.addEventListener("abort", () => {
              document.documentElement.dataset.aiAborted = "true";
              controller.error(new DOMException("Stopped", "AbortError"));
            }, { once: true });
            return;
          }
          const product = { slug: "camelbak-podium-620", name: "CamelBak Podium", kind: "accessory", category: "bottle", poster_path: null, from_price_vnd: 249000, available: 3 };
          controller.enqueue(event("cards", { items: [product], comparison: false }));
          controller.enqueue(event("proposal", { id: "fake-proposal", sku: "PODIUM-620", options: { finish: "black" }, unit_vnd: 249000, quantity: 1, previous_quantity: 0, expires_at: "2027-01-01T10:30:00Z" }));
          controller.enqueue(event("notice", { code: "handover", reason: "fit" }));
          controller.enqueue(event("done", { mode: "handover", product_ids: [product.slug], turn_id: "fake-turn" }));
          controller.close();
        }});
        return Promise.resolve(new Response(stream, { headers: { "content-type": "text/event-stream" } }));
      };
    }, locale);
    let confirmations = 0;
    await page.route("**/api/chat/proposals/fake-proposal/confirm", (route) => {
      expect(route.request().postDataJSON()).toEqual({ confirmed: true });
      confirmations += 1;
      return route.fulfill({ json: { revision: 2 } });
    });
    let rating: unknown;
    await page.route("**/api/chat/turns/fake-turn/rating", (route) => {
      rating = route.request().postDataJSON();
      return route.fulfill({ status: 204 });
    });
    await page.goto("/gear/camelbak-podium-620");
    const opener = page.getByRole("button", { name: vi ? "Hỏi về sản phẩm này" : "Ask about this product" });
    await opener.press("Enter");
    const panel = page.locator("#chat-dock");
    await expect(panel.getByText(vi ? "Đang hỏi về CamelBak Podium" : "Asking about CamelBak Podium")).toBeVisible();
    await expect(panel.locator(".assistant-suggestions").first().getByRole("button")).toHaveText(vi
      ? ["Có những cỡ nào, cỡ nào còn hàng?", "Sản phẩm này nặng bao nhiêu?", "Dung tích của sản phẩm này là bao nhiêu?"]
      : ["Which sizes are in stock?", "How much does this weigh?", "What is the capacity of this product?"]);
    const input = panel.getByRole("textbox", { name: vi ? "Câu hỏi cho AI" : "Question for AI" });
    await input.fill(vi ? "Hỏi về bình nước" : "Ask about a bottle");
    await input.press("Enter");
    await expect(panel.getByText(vi ? "Đây là gợi ý đã kiểm tra." : "Here is a checked suggestion.", { exact: true })).toBeVisible();
    const steps = panel.getByRole("listitem").and(panel.locator("[data-slot=trace-line]"));
    await expect(steps).toHaveText([vi ? "Xem tồn kho từng cửa hàng…" : "Check stock in each store…"]);
    await expect(steps).toHaveAttribute("data-state", "running");
    await expect(panel.locator("[aria-live=polite]")).toHaveText(vi ? "Xem tồn kho từng cửa hàng…" : "Check stock in each store…");
    await panel.getByRole("button", { name: vi ? "Dừng trả lời" : "Stop answer" }).press("Enter");
    await expect(page.locator("html")).toHaveAttribute("data-ai-aborted", "true");
    await expect(panel.locator("[aria-live=polite]")).toContainText(vi ? "Đã dừng câu trả lời. Câu trả lời ở trên bị ngắt" : "Answer stopped. The answer above was cut short");
    await expect(input).toBeFocused();
    const stopped = panel.getByRole("button", { name: vi ? "Đã tra 0 bước · đã dừng giữa chừng" : "Looked up 0 steps · stopped part-way" });
    await stopped.press("Enter");
    await expect(steps).toHaveText([vi ? /Bị ngắt trước khi có kết quả/ : /Interrupted before a result/]);
    await stopped.press("Enter");
    await input.fill(vi ? "Thêm bình vào giỏ" : "Propose adding the bottle");
    await input.press("Enter");
    await expect(panel.getByRole("link", { name: "CamelBak Podium" })).toHaveAttribute("href", "/gear/camelbak-podium-620");
    await expect(steps).toHaveCount(0);
    const closed = panel.getByRole("button", { name: vi ? "Đã tra 2 bước" : "Looked up 2 steps", exact: true });
    await closed.click();
    await expect(steps).toHaveText(vi
      ? ["Xem tồn kho từng cửa hàngCamelBak Podium · Cỡ 620 ml, Black · TP.HCM: 3, Hà Nội: hết hàng · đọc lúc 10:15", "Tra bảng cỡ xeKhông cỡ nào khớp"]
      : [/CamelBak Podium · Size 620 ml, Black · Ho Chi Minh City: 3, Hanoi: out of stock · read at 10:15/, /No size matches/]);
    await closed.press("Enter");
    await expect(steps).toHaveCount(0);
    await expect(panel.locator("[aria-live=polite]")).toContainText(vi ? "AI đã trả lời" : "AI replied");
    const confirm = panel.getByRole("button", { name: vi ? "Xác nhận thêm vào giỏ" : "Confirm add to cart" });
    await expect(confirm).toBeEnabled();
    expect(confirmations).toBe(0);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await confirm.press("Enter");
    await expect(panel.getByRole("status")).toHaveText(vi ? "Đã thêm vào giỏ." : "Added to cart.");
    expect(confirmations).toBe(1);
    const helpful = panel.getByRole("button", { name: vi ? "Hữu ích" : "Helpful", exact: true });
    await helpful.press("Enter");
    await expect(helpful).toHaveAttribute("aria-pressed", "true");
    expect(rating).toEqual({ helpful: true });
    await page.screenshot({ path: info.outputPath("product-chat.png"), fullPage: true });
    let sent = "";
    await page.route("**/api/support/threads", (route) => {
      if (route.request().method() === "POST") sent = route.request().postDataJSON().body;
      return route.fulfill({ json: { role: "customer", order_id: null, threads: [], open: true, next_open: null } });
    });
    await panel.getByRole("button", { name: vi ? "Nói với nhân viên" : "Talk to staff" }).press("Enter");
    const summary = panel.getByRole("checkbox");
    await expect(summary).not.toBeChecked();
    await summary.press("Space");
    await panel.getByRole("textbox").fill("OK");
    await panel.getByRole("textbox").press("Enter");
    await expect.poll(() => sent.split("\n\n").at(-1)).toBe("OK");
    const handoff = sent.split("\n\n")[0].split("\n");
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
  let sent: unknown;
  await page.route("**/api/chat/stream", (route) => {
    sent = route.request().postDataJSON();
    return route.fulfill({ contentType: "text/event-stream", body: 'event: done\ndata: {"mode":"model","product_ids":[],"turn_id":"t"}\n\n' });
  });
  await page.goto("/bikes/canyon-grizl-6");
  await page.getByRole("button", { name: "Ask about this bike" }).press("Enter");
  const panel = page.locator("#chat-dock");
  await expect(panel.getByRole("textbox", { name: "Question for AI" })).toBeVisible();
  await panel.getByRole("button", { name: "What brakes does this bike have?" }).press("Enter");
  await expect.poll(() => sent).toMatchObject({ message: "What brakes does this bike have?", product_ids: ["canyon-grizl-6"] });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({ path: info.outputPath("bike-chat.png"), fullPage: true });
});

for (const ending of ["error event", "lost connection", "failure notice", "silence"] as const) {
  test(`an answer that ends in ${ending} leaves no card or offer`, async ({ page }) => {
    await page.clock.install();
    await page.addInitScript((kind) => {
      localStorage.setItem("tori-locale", "en");
      const original = window.fetch.bind(window);
      window.fetch = (resource, init) => {
        if (resource !== "/api/chat/stream") return original(resource, init);
        const stream = new ReadableStream({ start(controller) {
          const send = (name: string, data: unknown) => controller.enqueue(new TextEncoder().encode(`event: ${name}\ndata: ${JSON.stringify(data)}\n\n`));
          init?.signal?.addEventListener("abort", () => controller.error(init.signal?.reason), { once: true });
          send("cards", { items: [{ slug: "camelbak-podium-620", name: "CamelBak Podium", kind: "accessory", category: "bottle", poster_path: null, from_price_vnd: 249000, available: 3 }], comparison: false });
          send("proposal", { id: "late", sku: "PODIUM-620", options: {}, unit_vnd: 249000, quantity: 1, previous_quantity: 0, expires_at: "2027-01-01T10:30:00Z" });
          window.addEventListener("finish", () => {
            if (kind === "error event") send("error", { code: "broken" });
            if (kind === "lost connection") controller.close();
            if (kind === "failure notice") {
              send("notice", { code: "timeout" });
              send("done", { mode: "fallback", product_ids: [], turn_id: "t" });
            }
          });
        } });
        return Promise.resolve(new Response(stream, { headers: { "content-type": "text/event-stream" } }));
      };
    }, ending);
    await page.goto("/gear/camelbak-podium-620");
    await page.getByRole("button", { name: "Ask about this product" }).click();
    const panel = page.locator("#chat-dock");
    await expect(panel.getByText("Do not enter names, phone numbers")).toBeVisible();
    await panel.getByRole("textbox", { name: "Question for AI" }).fill("Add the bottle to my cart");
    await panel.getByRole("button", { name: "Send question" }).click();
    const offer = panel.getByText("Review before adding to cart");
    const card = panel.getByRole("link", { name: "CamelBak Podium" });
    await expect(offer).toBeVisible();
    await expect(card).toBeVisible();
    if (ending === "silence") {
      await page.clock.runFor(29_000);
      await expect(offer).toBeVisible();
      await page.clock.runFor(2_000);
    } else await page.evaluate(() => window.dispatchEvent(new Event("finish")));
    await expect(panel.locator("[aria-live=polite]")).toContainText("AI could not answer");
    await expect(offer).toHaveCount(0);
    await expect(card).toHaveCount(0);
    await expect(panel.getByRole("button", { name: "Stop answer" })).toHaveCount(0);
  });
}

for (const locale of ["vi", "en"] as const) {
  test(`an answer that breaks off after a correction leaves an honest trace in ${locale}`, async ({ page }) => {
    const vi = locale === "vi";
    await page.addInitScript((language) => localStorage.setItem("tori-locale", language), locale);
    const body = (events: [string, unknown][]) => events.map(([name, data]) => `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`).join("");
    const answers = [
      body([["status", { step: 1, tool: "search_products" }], ["status", { step: 1, tool: "search_products", state: "done", found: 8, more: true }],
        ["status", { step: 2, tool: "get_my_orders" }], ["status", { step: 2, tool: "get_my_orders", state: "empty", sign_in: true }],
        ["text", "9.000.000 ₫."], ["status", { corrected: 1 }], ["status", { step: 3, tool: "get_products" }],
        ["notice", { code: "timeout" }], ["done", { mode: "fallback", product_ids: [], turn_id: "t" }]]),
      body([["notice", { code: "turn_limit" }], ["done", { mode: "fallback", product_ids: [], turn_id: "t" }]]),
    ];
    await page.route("**/api/chat/stream", (route) => route.fulfill({ contentType: "text/event-stream", body: answers.shift()! }));
    await page.goto("/assistant");
    const panel = page.locator(".assistant-chat");
    const question = panel.getByRole("textbox");
    await question.fill("A");
    await question.press("Enter");
    const trace = panel.getByRole("button", { name: vi
      ? "Đã tra 2 bước · AI chưa trả lời được · Tori đã sửa câu này theo dữ liệu cửa hàng"
      : "Looked up 2 steps · AI could not answer · Tori corrected this answer from shop records" });
    await expect(trace).toHaveAttribute("aria-expanded", "false");
    await trace.press("Space");
    await expect(panel.getByRole("listitem").and(panel.locator("[data-slot=trace-line]"))).toHaveText(vi
      ? [/Tìm thấy ít nhất 8 sản phẩm/, /Bạn cần đăng nhập/, /Bị ngắt trước khi có kết quả/, /Tori đã sửa câu này/]
      : [/Found at least 8 products/, /Sign in to see your orders/, /Interrupted before a result/, /Tori corrected this answer/]);
    await expect(panel.getByText(vi ? "Câu trả lời ở trên bị ngắt giữa chừng nên có thể thiếu." : "The answer above was cut short and may be incomplete.", { exact: true })).toBeVisible();
    await question.fill("B");
    await question.press("Enter");
    await expect(panel.locator("p:not(.sr-only)", { hasText: vi ? "AI mở lại lúc 0 giờ" : "AI opens again at midnight" })).toBeVisible();
    await expect(panel.locator("[data-slot=trace-collapsible]")).toHaveCount(1);
  });
}

test("a busy minute asks the visitor to wait", async ({ page }) => {
  await page.route("**/api/chat/stream", (route) => route.fulfill({ status: 429, json: { detail: "Too many questions" } }));
  await page.goto("/assistant");
  const question = page.getByRole("textbox", { name: "Câu hỏi cho AI" });
  await question.fill("Tìm xe đi phố");
  await question.press("Enter");
  const panel = page.locator(".assistant-chat");
  await expect(panel.locator("p:not(.sr-only)", { hasText: "Hãy đợi một phút" })).toBeVisible();
  await expect(panel.getByText("AI chưa thể trả lời")).toHaveCount(0);
});

test("no-model chat falls back to the current bike filter", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  await page.goto("/assistant");
  await expect(page.getByText("Do not enter names, phone numbers")).toBeVisible();
  await page.getByLabel(/Maximum budget/).fill("14790000");
  const question = page.getByRole("textbox", { name: "Question for AI" });
  await question.fill("Show me a bike");
  await question.press("Enter");
  const panel = page.getByRole("region", { name: "Tori AI assistant" });
  await expect(panel.locator("[aria-live=polite]")).toContainText("AI is taking a break. Try the bike filter or ask staff");
  await panel.getByRole("button", { name: "Looked up 1 step · AI could not answer" }).press("Enter");
  await expect(panel.getByRole("listitem").filter({ hasText: "Search with your bike filter" })).toHaveText(/Found \d products?$/);
  await expect(panel.getByRole("link", { name: /Giant Escape Disc 2/ })).toBeVisible();
  await expect(panel.getByRole("button", { name: "Talk to staff" })).toBeVisible();
});

for (const locale of ["vi", "en"] as const) {
  test(`admin sees turns and changes the caps in ${locale}`, async ({ page }, info) => {
    const vi = locale === "vi";
    await page.addInitScript((language) => localStorage.setItem("tori-locale", language), locale);
    await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@tori.test", role: "admin" } }));
    let setting: Record<string, unknown> = { enabled: true, daily_nanodollars: null, monthly_nanodollars: null };
    await page.route("**/api/admin/assistant", (route) => {
      if (route.request().method() === "PATCH") setting = { ...setting, ...route.request().postDataJSON() };
      return route.fulfill({ json: setting });
    });
    const turn = { at: "2026-12-22T03:00:00Z", tools: [], stops: [], milliseconds: 1840, nanodollars: 0, helpful: null, reason: null, corrections: [] };
    await page.route("**/api/admin/assistant/turns*", (route) => route.fulfill({ json: {
      today_nanodollars: 1.2e6, month_nanodollars: 3.4e7, helpful: 3, unhelpful: 1, corrected: 1,
      turns: route.request().url().endsWith("?only=unhelpful") ? [] : [
        { ...turn, id: "a", mode: "model", tools: ["search_products", "get_products"], stops: ["tool_use", "end_turn"], nanodollars: 6e5, helpful: true, corrections: ["offer", "price"] },
        { ...turn, id: "b", mode: "fallback", reason: "unavailable" },
      ],
    } }));
    await page.goto("/admin/assistant");
    await expect(page.getByRole("row")).toHaveCount(3);
    await expect(page.getByRole("row").nth(1)).toContainText(vi ? "Tìm sản phẩmXem thông số và giá" : "Find productsRead specs and prices");
    await expect(page.getByRole("row").nth(2)).toContainText(vi ? "Dự phòng (AI lỗi hoặc câu trả lời hỏng)" : "Fallback (AI error or unusable answer)");
    await expect(page.getByRole("row").nth(1)).toContainText(vi ? "ưu đãi, giá" : "offer, price");
    await expect(page.getByText(vi ? /Có câu bị thay 1/ : /Corrected answers 1/)).toBeVisible();
    await expect(page.getByText("US$0.0340")).toBeVisible();
    const filter = page.getByLabel(vi ? "Lọc lượt" : "Filter turns");
    await filter.selectOption("unhelpful");
    await expect(page.getByText(vi ? "Không có lượt nào." : "No turns.")).toBeVisible();
    await filter.selectOption("");
    await expect(page.getByRole("row")).toHaveCount(3);
    const monthly = page.getByLabel(vi ? /mỗi tháng/ : /Monthly/);
    const save = page.getByRole("button", { name: vi ? "Lưu mức chi" : "Save caps" });
    await expect(monthly).toHaveValue("");
    await monthly.fill("4.5");
    await save.press("Enter");
    await expect.poll(() => setting).toEqual({ enabled: true, daily_nanodollars: null, monthly_nanodollars: 4.5e9 });
    await expect(save).toBeEnabled();
    await monthly.fill("");
    await save.press("Enter");
    await expect.poll(() => setting).toEqual({ enabled: true, daily_nanodollars: null, monthly_nanodollars: null });
    await expect(save).toBeEnabled();
    await page.getByRole("switch").press("Enter");
    await expect(page.getByRole("switch")).toHaveAttribute("aria-checked", "false");
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await page.screenshot({ path: info.outputPath("admin-assistant.png"), fullPage: true });
  });
}
