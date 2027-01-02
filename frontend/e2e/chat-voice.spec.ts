import { expect, test, type Page } from "@playwright/test";
import { chatServer } from "./chat-stream";
import { setLanguage } from "./preferences";

type Fake = { lang: string; stopped: boolean; aborted: boolean; onresult: ((event: unknown) => void) | null; onerror: ((event: unknown) => void) | null; onend: (() => void) | null };
type With = { mics: Fake[] };

/** The browser's recognition, replaced: no test may open a real microphone. */
const fakeSpeech = (page: Page) => page.addInitScript(() => {
  const mics: unknown[] = [];
  Object.assign(window, {
    mics,
    SpeechRecognition: class {
      onend: (() => void) | null = null;
      start() { mics.push(this); }
      stop() { Object.assign(this, { stopped: true }); this.onend?.(); }
      abort() { Object.assign(this, { aborted: true }); }
    },
  });
});

const mic = (page: Page) => page.getByRole("button", { name: "Nói để nhập câu hỏi" });
const heard = (page: Page) => page.locator(".chat [aria-live=polite]");
const field = (page: Page) => page.getByRole("textbox", { name: "Câu hỏi cho AI" });
const opened = (page: Page) => page.evaluate(() => (window as unknown as With).mics.map(({ lang, stopped, aborted }) => ({ lang, stopped: !!stopped, aborted: !!aborted })));
const say = (page: Page, words: string) => page.evaluate((transcript) => (window as unknown as With).mics.at(-1)!.onresult?.({ results: [[{ transcript }]] }), words);
/** Past the sentence that comes before the first opening. */
const listen = async (page: Page) => {
  await mic(page).click();
  if (await mic(page).getAttribute("aria-pressed") === "false") await mic(page).click();
  await expect(mic(page)).toHaveAttribute("aria-pressed", "true");
};

test("spoken words are added to the field and wait to be sent", async ({ page }, info) => {
  await fakeSpeech(page);
  const { asked } = await chatServer(page);
  await page.emulateMedia({ reducedMotion: "reduce" }); // The panel would still be growing when it is measured.
  await page.goto("/gear");
  await page.getByRole("button", { name: "Trò chuyện với Tori" }).click();
  await field(page).fill("Xe đi làm");
  const before = await field(page).boundingBox();

  // The first press only says where the voice goes.
  await mic(page).press("Enter");
  await expect(page.locator(".chat-voice")).toContainText("Google, Apple");
  await expect(heard(page)).toContainText("Google, Apple"); // And read out.
  expect(await opened(page)).toEqual([]);
  await expect(mic(page)).toHaveAttribute("aria-pressed", "false");
  await page.screenshot({ path: info.outputPath("told.png") });

  await mic(page).press("Enter");
  await expect(mic(page)).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator(".chat-voice")).toContainText("Đang nghe");
  await expect(heard(page)).toContainText("Đang nghe");
  expect(await opened(page)).toEqual([{ lang: "vi-VN", stopped: false, aborted: false }]);
  expect(await field(page).boundingBox()).toEqual(before);
  await say(page, "dưới");
  await say(page, "dưới 20 triệu");
  await expect(field(page)).toHaveValue("Xe đi làm dưới 20 triệu");
  await page.screenshot({ path: info.outputPath("listening.png") });

  await mic(page).press("Enter");
  await expect(mic(page)).toHaveAttribute("aria-pressed", "false");
  await expect(mic(page)).toBeFocused();
  expect((await opened(page))[0].stopped).toBe(true);
  await expect(heard(page)).toHaveText("Đã dừng nghe.");
  expect(await asked()).toEqual([]);

  // Told once, and the limit of the field holds.
  await field(page).fill("a".repeat(636));
  await mic(page).click();
  await say(page, "bảy tám chín");
  await expect(field(page)).toHaveValue("a".repeat(636) + " bảy");
});

test("each failure says what to do", async ({ page }, info) => {
  await fakeSpeech(page);
  await page.goto("/assistant");
  for (const [error, says] of [["not-allowed", /cho phép dùng micro/], ["audio-capture", /Không thấy micro/], ["no-speech", /Chưa nghe được/], ["network", /kiểm tra mạng/], ["language-not-supported", /hãy gõ/]] as const) {
    await listen(page);
    await page.evaluate((code) => { const last = (window as unknown as With).mics.at(-1)!; last.onerror?.({ error: code }); last.onend?.(); }, error);
    await expect(page.getByRole("alert")).toHaveText(says);
    await expect(mic(page)).toHaveAttribute("aria-pressed", "false");
  }
  await page.screenshot({ path: info.outputPath("failed.png") });
  // It ends by itself without a word.
  await listen(page);
  await page.evaluate(() => (window as unknown as With).mics.at(-1)!.onend?.());
  await expect(page.getByRole("alert")).toHaveText(/Chưa nghe được/);
  await field(page).fill("gõ vậy");
  await expect(page.getByRole("alert")).toHaveCount(0);
  // It lies over the talk, so it goes away without being asked to.
  await listen(page);
  await page.evaluate(() => (window as unknown as With).mics.at(-1)!.onend?.());
  await expect(page.getByRole("alert")).toHaveText(/Chưa nghe được/);
  await expect(page.getByRole("alert")).toHaveCount(0, { timeout: 10_000 });
});

test("listening stops with typing, sending, another language and leaving", async ({ page }) => {
  await fakeSpeech(page);
  const { asked, hear } = await chatServer(page);
  await page.goto("/assistant");
  const aborted = async () => (await opened(page)).at(-1)!.aborted;

  await listen(page);
  await field(page).fill("Trek");
  await expect.poll(aborted).toBe(true);

  await listen(page);
  await field(page).press("Enter");
  await expect.poll(aborted).toBe(true);
  await page.waitForTimeout(300);
  expect(await heard(page).textContent()).not.toContain("Đã dừng nghe"); // It would talk over the chat.
  await say(page, "muộn"); // Its handlers are gone.
  await expect(field(page)).toHaveValue("");
  await hear("done", { mode: "model", product_ids: [], sources: [] });
  expect(await asked()).toHaveLength(1);

  await listen(page);
  await page.getByRole("button", { name: "Chat mới" }).click();
  await expect.poll(aborted).toBe(true);

  await listen(page);
  await setLanguage(page, "en");
  await expect.poll(aborted).toBe(true);
  await page.getByText("Bike filters", { exact: true }).press("Enter");
  await page.getByRole("button", { name: "Speak your question" }).click();
  expect((await opened(page)).at(-1)).toMatchObject({ lang: "en-US", aborted: false });
  await page.getByRole("link", { name: "Check size charts" }).click();
  await expect.poll(aborted).toBe(true);
});

test("closing the chat stops listening", async ({ page }) => {
  await fakeSpeech(page);
  await page.goto("/gear");
  await page.getByRole("button", { name: "Trò chuyện với Tori" }).click();
  await listen(page);
  await page.keyboard.press("Escape");
  await expect.poll(async () => (await opened(page))[0].aborted).toBe(true);
});

test("a browser without speech recognition has no microphone", async ({ page }) => {
  await page.addInitScript(() => Object.assign(window, { SpeechRecognition: undefined, webkitSpeechRecognition: undefined }));
  await page.goto("/assistant");
  await expect(field(page)).toBeVisible();
  await expect(mic(page)).toHaveCount(0);
});
