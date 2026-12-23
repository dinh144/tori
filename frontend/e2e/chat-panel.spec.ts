import { expect, test, type Page } from "@playwright/test";

const events = (list: [string, unknown][]) => list.map(([name, data]) => `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`).join("");
const bike = { slug: "giant-escape-disc-2", name: "Giant Escape Disc 2", kind: "bike", category: "city", poster_path: null, from_price_vnd: 14790000, available: 2 };

async function setup(page: Page, locale = "en") {
  await page.addInitScript((language) => localStorage.setItem("tori-locale", language), locale);
  const sent: Record<string, unknown>[] = [];
  await page.route("**/api/chat/stream", (route) => {
    sent.push(route.request().postDataJSON());
    return route.fulfill({ contentType: "text/event-stream", body: events([
      ["cards", { items: [bike], comparison: false }], ["text", `Answer ${sent.length}.`],
      ["actions", [{ kind: "open", bikes: [bike] }, { kind: "filters", filters: { category: "city", max_price_vnd: 16000000 } }]],
      ["done", { mode: "model", product_ids: [bike.slug], turn_id: "t" }],
    ]) });
  });
  return sent;
}

for (const locale of ["vi", "en"] as const) {
  test(`the header names the chat, and closing it returns the focus in ${locale}`, async ({ page }, info) => {
    const vi = locale === "vi";
    const phone = info.project.name === "phone";
    const code: string[] = [];
    page.on("request", (request) => { if (/\/assistant(-[\w-]+\.js|\.tsx)/.test(request.url())) code.push(request.url()); });
    await setup(page, locale);
    await page.goto("/bikes/giant-escape-disc-2");
    const button = page.getByRole("button", { name: vi ? "Hỏi AI" : "Ask AI", exact: true });
    await expect(button).toBeInViewport();
    await expect(button).toHaveAttribute("aria-expanded", "false");
    expect(code).toEqual([]);
    await button.press("Enter");
    const panel = page.locator("#chat-dock");
    await expect(panel).toHaveRole(phone ? "dialog" : "region");
    await expect(panel).toHaveAccessibleName(vi ? "Trợ lý AI Tori" : "Tori AI assistant");
    expect(code.length).toBeGreaterThan(0);
    await expect(phone ? panel.getByRole("heading") : panel.getByRole("textbox")).toBeFocused();
    await expect(page.locator("#main")).toHaveJSProperty("inert", phone);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    const box = (await panel.boundingBox())!;
    expect(box.height).toBeGreaterThan(700);
    await page.keyboard.press("Escape");
    await expect(panel).toBeHidden();
    await expect(button).toBeFocused();
    await expect(page.locator("#main")).toHaveJSProperty("inert", false);
  });
}

test("one conversation follows the visitor, with the bike in view until it is removed", async ({ page }) => {
  const sent = await setup(page);
  await page.goto("/bikes/canyon-grizl-6");
  await page.getByRole("button", { name: "Ask about this bike" }).click();
  const panel = page.locator("#chat-dock");
  const input = panel.getByRole("textbox");
  await input.fill("First");
  await input.press("Shift+Enter");
  await input.pressSequentially("line two");
  await input.press("Enter");
  await expect(panel.getByText("Answer 1.", { exact: true })).toBeVisible();
  expect(sent[0]).toMatchObject({ message: "First\nline two", product_ids: ["canyon-grizl-6"] });
  await panel.getByRole("button", { name: "Remove Canyon Grizl 6 from the question" }).press("Enter");
  await expect(panel.getByText("Asking about")).toHaveCount(0);
  await panel.getByRole("button", { name: "See the list with these filters" }).press("Enter");
  await expect(page).toHaveURL(/\/bikes\?category=city&max_price_vnd=16000000$/);
  if (await panel.isHidden()) await page.getByRole("button", { name: "Ask AI" }).click();
  await expect(panel.getByText("Answer 1.", { exact: true })).toBeVisible();
  await panel.getByRole("button", { name: "Open Giant Escape Disc 2" }).press("Enter");
  await expect(page).toHaveURL(/\/bikes\/giant-escape-disc-2$/);
  expect(await page.evaluate(() => JSON.stringify([{ ...localStorage }, { ...sessionStorage }]))).not.toMatch(/Answer|First/);
});

test("a reload brings the turns back, and a new chat drops them", async ({ page }) => {
  await setup(page);
  let kept = { turns: [{ question: "Old question", answer: "Old answer" }], product_ids: ["canyon-grizl-6"] };
  await page.route("**/api/chat/history", (route) => {
    if (route.request().method() === "DELETE") {
      kept = { turns: [], product_ids: [] };
      return route.fulfill({ status: 204 });
    }
    return route.fulfill({ json: kept });
  });
  await page.goto("/bikes");
  await page.getByRole("button", { name: "Ask AI" }).click();
  const log = page.getByRole("log", { name: "Conversation" });
  await expect(log).toContainText("Old answer");
  await page.getByRole("button", { name: "New chat" }).press("Enter");
  await expect(log).not.toContainText("Old answer");
  expect(kept.turns).toEqual([]);
});

test("staff answer in the same window and the AI stops", async ({ page }) => {
  const sent = await setup(page);
  const thread = { id: "9b046c47-d238-456c-b8bc-bb92fbadd425", created_at: "2026-12-23T03:00:00Z", assigned: false, closed: false, position: 2 };
  let threads: (typeof thread)[] = [];
  const messages = [{ seq: 1, staff: false, body: "Need a person", sent_at: "2026-12-23T03:00:00Z" }];
  await page.route("**/api/support/threads**", (route) => {
    const request = route.request();
    if (request.url().includes("/messages")) return route.fulfill({ json: { thread, messages: messages.slice(Number(new URL(request.url()).searchParams.get("after"))) } });
    if (request.method() === "POST") {
      threads = [thread];
      return route.fulfill({ status: 201, json: thread });
    }
    return route.fulfill({ json: { role: "customer", order_id: null, threads, open: false, next_open: "2026-12-24T02:00:00Z" } });
  });
  await page.goto("/assistant");
  const panel = page.locator("#chat-dock");
  const state = panel.locator(".assistant-state");
  await expect(state).toHaveText("AI");
  await panel.getByRole("button", { name: "Talk to staff" }).click();
  await expect(panel.getByText(/Opens again 24 Dec.*09:00/)).toBeVisible();
  await panel.getByRole("textbox").fill("Need a person");
  await panel.getByRole("textbox").press("Enter");
  await expect(state).toHaveText("Waiting for staff");
  thread.assigned = true;
  messages.push({ seq: 2, staff: true, body: "Hello from the shop", sent_at: "2026-12-23T03:01:00Z" });
  await expect(state).toHaveText("Staff joined", { timeout: 8000 });
  expect((await panel.locator(".assistant-head").boundingBox())!.height).toBeLessThan(50);
  await expect(panel.getByRole("log")).toContainText("Hello from the shop");
  await expect(panel.getByRole("button", { name: /Back to AI|Send question/ })).toHaveCount(0);
  expect(sent).toEqual([]);
});

test("an answer in a closed panel marks the header button, and the reader's place stays", async ({ page, isMobile }) => {
  await setup(page);
  await page.goto("/bikes");
  const button = page.getByRole("button", { name: /^Ask AI/ });
  await button.click();
  const panel = page.locator("#chat-dock");
  const input = panel.getByRole("textbox");
  for (let turn = 1; turn < 5; turn += 1) {
    await input.fill(`Question ${turn}`);
    await input.press("Enter");
    await expect(panel.getByText(`Answer ${turn}.`, { exact: true })).toBeAttached();
  }
  const log = panel.getByRole("log");
  await expect(log.getByText("Answer 4.", { exact: true })).toBeInViewport({ ratio: 1 });
  await page.route("**/api/chat/stream", async (route) => {
    await new Promise((done) => setTimeout(done, 700));
    return route.fulfill({ contentType: "text/event-stream", body: events([["text", "Late."], ["done", { mode: "model", product_ids: [], turn_id: "t" }]]) });
  });
  await input.fill("Slow");
  await input.press("Enter");
  await log.evaluate((box) => { box.scrollTop = 0; });
  await page.keyboard.press("Escape");
  await expect(button).toHaveAccessibleName("Ask AI (new answer)");
  if (isMobile) for (const width of [360, 375, 390]) {
    await page.setViewportSize({ width, height: 844 });
    const menu = (await page.getByRole("button", { name: "Open menu" }).boundingBox())!;
    expect(menu.x + menu.width, `menu at ${width}px with a new answer`).toBeLessThanOrEqual(width);
  }
  await button.click();
  await expect(panel.getByText("Late.", { exact: true })).toBeAttached();
  await expect(button).toHaveAccessibleName("Ask AI");
});

test("checkout has a plain help link", async ({ page }) => {
  await setup(page);
  await page.goto("/checkout");
  await expect(page.getByRole("link", { name: "Need help with this order? Ask staff" })).toHaveAttribute("href", "/support");
});

test("the answer is in view, the title keeps one line and no menu item is cut", async ({ page }) => {
  await setup(page, "vi");
  await page.goto("/bikes/giant-escape-disc-2");
  await page.getByRole("button", { name: "Hỏi về xe này" }).click();
  const panel = page.locator("#chat-dock");
  await panel.getByRole("textbox").fill("Xe này còn không?");
  await panel.getByRole("textbox").press("Enter");
  const log = panel.getByRole("log");
  await expect(log.getByText("Answer 1.", { exact: true })).toBeInViewport({ ratio: 1 });
  await expect(panel.getByRole("button", { name: "Trò chuyện mới" })).toBeVisible();
  expect((await panel.getByRole("heading").boundingBox())!.height).toBeLessThan(32);
  const edge = (await panel.boundingBox())!.x;
  if (edge > 0) for (const item of await page.locator(".site-header :is(a, button):visible").all()) {
    const box = (await item.boundingBox())!;
    expect(box.x + box.width).toBeLessThanOrEqual(edge);
  }
});
