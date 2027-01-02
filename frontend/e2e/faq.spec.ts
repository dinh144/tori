import { AxeBuilder } from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

for (const [locale, title, link, words] of [
  ["vi", "Câu hỏi thường gặp", "Câu hỏi thường gặp", ["99.999.999", "hết ngày thứ 7", "đặt cọc 10%", "Trả qua mạng", "Khi cửa hàng bật trả tiền mặt và bạn chọn cách này", "không cần đặt cọc", "30 ngày"]],
  ["en", "Frequently asked questions", "FAQ", ["99,999,999", "end of day 7", "10% deposit", "To pay online", "When the shop accepts cash and you choose it", "without a deposit", "30 days"]],
] as const) test(`the footer leads to the common questions, and each answer to its page (${locale})`, async ({ page }) => {
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/cart");
  await page.getByRole("contentinfo").getByRole("link", { name: link, exact: true }).click();
  await expect(page).toHaveURL(/\/faq$/);
  await expect(page).toHaveTitle(`${title} | Tori`);
  const article = page.locator("main article");
  await expect(article.getByRole("heading", { level: 1, name: title })).toBeVisible();
  const questions = article.getByRole("heading", { level: 3 }).getByRole("button");
  await expect(questions).toHaveCount(9);
  await expect(questions.and(article.getByRole("button", { expanded: true }))).toHaveCount(0);
  const cash = questions.and(article.getByRole("button", { name: locale === "vi" ? "Tôi có thể trả tiền mặt không?" : "Can I pay in cash?", exact: true }));
  const cashBox = await cash.boundingBox();
  expect(cashBox?.height).toBeGreaterThanOrEqual(48);
  expect(cashBox?.width).toBeGreaterThanOrEqual(48);
  const cashRule = article.getByText(locale === "vi" ? /Bạn cần tài khoản đã xác minh email/ : /You need an account with a verified email/);
  await expect(cashRule).toBeHidden();
  await cash.press("Enter");
  await expect(cash).toBeFocused();
  await expect(cash).toHaveAttribute("aria-expanded", "true");
  const cashAnswer = article.getByRole("group", { name: await cash.innerText(), exact: true });
  await expect(cashAnswer).toHaveAttribute("id", (await cash.getAttribute("aria-controls"))!);
  await expect(cashRule).toBeVisible();
  await cash.press("Space");
  await expect(cashRule).toBeHidden();
  for (const question of await questions.all()) await question.click();
  await expect(questions.and(article.getByRole("button", { expanded: true }))).toHaveCount(9);
  for (const word of words) await expect(article).toContainText(word);
  for (const path of ["/shipping", "/returns", "/terms", "/privacy", "/stores", "/test-ride", "/account/trade-in"]) await expect(article.locator(`a[href="${path}"]`).first()).toBeVisible();
  for (const theme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: theme });
    await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    const { violations } = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
    expect(violations.map(({ id, nodes }) => `${id} ${nodes.map(({ target }) => target)}`)).toEqual([]);
  }
  const topicSelect = article.getByRole("combobox", { name: locale === "vi" ? "Chủ đề" : "Topic" });
  const topics = article.getByRole("group", { name: locale === "vi" ? "Chủ đề" : "Topics" });
  const payment = topics.getByRole("button", { name: locale === "vi" ? "Thanh toán" : "Payment" });
  const all = topics.getByRole("button", { name: locale === "vi" ? "Tất cả" : "All" });
  const compact = page.viewportSize()!.width < 1024;
  const topicBox = await (compact ? topicSelect : payment).boundingBox();
  expect(topicBox?.height).toBeGreaterThanOrEqual(48);
  expect(topicBox?.width).toBeGreaterThanOrEqual(48);
  if (compact) {
    await expect(topics).toBeHidden();
    await topicSelect.focus();
    await expect(topicSelect).toHaveValue("");
    await topicSelect.selectOption("payment");
    await expect(topicSelect).toBeFocused();
  } else {
    await expect(topicSelect).toBeHidden();
    await payment.press("Enter");
    await expect(payment).toBeFocused();
    await expect(payment).toHaveAttribute("aria-pressed", "true");
  }
  await expect(page).toHaveURL(/\/faq\?topic=payment$/);
  await expect(questions).toHaveCount(2);
  await expect(article).toContainText(words[2]);
  await expect(article).not.toContainText(words[1]);
  await page.goBack();
  if (compact) {
    await expect(topicSelect).toHaveValue("");
  } else {
    await expect(all).toHaveAttribute("aria-pressed", "true");
  }
  await expect(questions).toHaveCount(9);
  await page.goto("/faq?topic=unknown");
  await expect(questions).toHaveCount(9);
});

test("an empty list offers all products, the common questions and the assistant with the wish filled in", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  let asked = 0;
  await page.route("**/api/chat/stream", (route) => { asked += 1; return route.abort(); });
  await page.goto("/bikes?min_price_vnd=900000000");
  const empty = page.locator("[data-slot=empty]");
  await expect(empty.getByRole("button", { name: "Xóa bộ lọc" })).toBeVisible();
  await expect(empty.getByRole("link", { name: "Câu hỏi thường gặp" })).toHaveAttribute("href", "/faq");
  const ask = empty.getByRole("button", { name: "Hỏi Tori" });
  await ask.press("Enter");
  const question = page.getByRole("dialog").getByRole("textbox", { name: "Câu hỏi cho AI" });
  await expect(question).toHaveValue(/^Xe đạp: Từ 900\.000\.000\s₫\. Tori có sản phẩm nào gần với yêu cầu này không\?$/);
  // Nothing is sent before the visitor does it.
  expect(asked).toBe(0);
  await page.keyboard.press("Escape");
  await expect(ask).toBeFocused();
  // A question of the visitor's own that is not sent yet stays.
  await ask.press("Enter");
  await question.fill("Xe nào hợp với người cao 1m60?");
  await page.keyboard.press("Escape");
  await ask.press("Enter");
  await expect(question).toHaveValue("Xe nào hợp với người cao 1m60?");
});

test("a prepared question changes with the list, a question of the visitor's own stays", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/bikes?min_price_vnd=900000000");
  const ask = page.locator("[data-slot=empty]").getByRole("button", { name: "Hỏi Tori" });
  await ask.press("Enter");
  const question = page.getByRole("dialog").getByRole("textbox", { name: "Câu hỏi cho AI" });
  await expect(question).toHaveValue(/^Xe đạp: /);
  await page.keyboard.press("Escape");
  // Without a reload, which would empty the question.
  const open = (path: string) => page.evaluate((next) => { history.pushState(null, "", next); dispatchEvent(new PopStateEvent("popstate")); }, path);
  await open("/riding-gear?min_price_vnd=900000000");
  await expect(page.getByRole("heading", { level: 1, name: "Đồ đi xe" })).toBeVisible();
  await page.locator("[data-slot=empty]").getByRole("button", { name: "Hỏi trợ lý AI" }).press("Enter");
  await expect(question).toHaveValue(/^Đồ đi xe: /);
  await question.fill("Mũ nào hợp với trẻ em?");
  await page.keyboard.press("Escape");
  await open("/bikes?min_price_vnd=900000000");
  await expect(page.getByRole("heading", { level: 1, name: "Xe đạp" })).toBeVisible();
  await ask.press("Enter");
  await expect(question).toHaveValue("Mũ nào hợp với trẻ em?");
});
