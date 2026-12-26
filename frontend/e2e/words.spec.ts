import { expect, test, type BrowserContext, type Page } from "@playwright/test";

// Every page in both languages: an English page holds no Vietnamese, a Vietnamese page repeats no English words of the shop, and none shows a code.
// Text that is meant to be in the other language says so with `lang`.
test.use({ colorScheme: "light", reducedMotion: "reduce" });

const vietnamese = /[ăâđêôơưàáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵ]/i;
const code = /\b[a-z]+(?:_[a-z]+)+\b/;
// Names, and words that Vietnamese writes the same way.
const same = /^(Tori|Email|SKU|TORI10|brake-tune|[\w.]+\.(com|vn)|Giant [\w ]+ \(\d{4}\))$/;
// The name of the language, and a town, stand in English sentences too.
const names = /Tiếng Việt|Cần Thơ/g;

const shop = ["/", "/bikes", "/bikes/giant-escape-disc-2", "/bikes/trek-marlin-6-gen-3", "/bikes/trek-precaliber-20-7-speed", "/bikes/brompton-c-line-4-speed",
  "/compare?bike=giant-escape-disc-2&bike=trek-marlin-6-gen-3", "/riding-gear", "/parts-tools", "/gear/bell-sidetrack-2", "/fit", "/bench", "/cart", "/checkout",
  "/account/login", "/account/signup", "/account/reset", "/workshop", "/test-ride", "/journal", "/journal/chon-co-xe", "/launch", "/me/bikes", "/assistant", "/support",
  "/terms", "/shipping", "/returns", "/privacy", "/faq", "/stores", "/no-such-page"];
// /admin/users, /admin/journal and the like list what people wrote; their own words are checked all the same.
const desk = ["orders", "returns", "pickup-queue", "pickup-calendar", "support", "workshop/assessments", "workshop-calendar", "trade-ins", "services", "stock", "delivery-areas", "delivery-fees",
  "products", "products/giant-escape-disc-2", "categories", "discounts", "rewards", "journal", "journal/edit", "reviews", "launch", "revenue", "refunds", "users", "account-deletions", "assistant", "audit", "csv"];

/** What a reader sees or hears, piece by piece, without the parts marked as another language. */
async function words(page: Page, path: string, locale: "vi" | "en") {
  await page.evaluate((value) => localStorage.setItem("tori-locale", value), locale);
  await page.goto(path);
  await expect(page.getByRole("heading", { level: 1 }).first()).toBeVisible();
  await expect(page.locator("html")).toHaveAttribute("lang", locale);
  await page.waitForLoadState("networkidle");
  await expect(page.locator("[data-slot=skeleton]")).toHaveCount(0);
  await page.evaluate(() => { for (const more of document.querySelectorAll("details")) more.open = true; });
  return page.evaluate((language) => {
    const found = new Set<string>([document.title]);
    const own = (element: Element | null) => (element?.closest("[lang]")?.getAttribute("lang") ?? language) === language;
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT);
    while (walker.nextNode()) {
      const node = walker.currentNode;
      if (node instanceof Element) {
        if (own(node)) for (const name of ["aria-label", "placeholder", "alt", "title"]) found.add(node.getAttribute(name) ?? "");
      } else if (own(node.parentElement) && !node.parentElement!.closest("script, style")) found.add(node.textContent!);
    }
    return [...found].map((text) => text.replace(/\s+/g, " ").trim()).filter(Boolean);
  }, locale);
}

const plain = (text: string) => text.replace(/\s+/g, " ").trim().toLowerCase();

/** What people wrote themselves keeps their language: other tests leave orders and notes in the same shop. */
const written = /^(customer_name|reason|note|condition|bike|inspection_reason)$/;
function peoplesWords(page: Page) {
  const found = new Set<string>();
  // An order keeps the name of a thing in the language it was placed in, and the change log names a post that has no English title yet by its only one.
  const onlyNames = new Set<string>();
  const only = (en: unknown, vi: unknown) => { if (typeof en === "string" && en === vi) onlyNames.add(en.replace(/\s+/g, " ").trim()); };
  const look = (value: unknown): void => {
    const { item_count, name_en, name_vi, target } = (value ?? {}) as { item_count?: number; name_en?: unknown; name_vi?: unknown; target?: { en?: unknown; vi?: unknown } | null };
    if (item_count !== undefined) only(name_en, name_vi);
    if (target) only(target.en, target.vi);
    if (value && typeof value === "object") for (const [key, part] of Object.entries(value)) {
      if (typeof part === "string" && written.test(key)) found.add(plain(part));
      else look(part);
    }
  };
  const read = reading(page, look);
  return async () => {
    await read();
    return (text: string) => text.split(" · ").some((part) => found.has(plain(part)))
      // Such a name can stand in a sentence: the rest of it must be English.
      || !vietnamese.test([...onlyNames].reduce((rest, name) => rest.replaceAll(name, ""), text).replace(names, ""));
  };
}

/** Hands every answer of the API to `use`; the returned function waits for those still being read. */
function reading(page: Page, use: (json: unknown) => void) {
  const reads: Promise<void>[] = [];
  page.on("response", (response) => {
    if (response.url().includes("/api/") && response.ok()) reads.push(response.json().then(use, () => {}));
  });
  return () => Promise.all(reads);
}

/** The names and values the API sends to a Vietnamese page: products, makers, colours and what makers say of them stay as they are. */
function facts(page: Page) {
  const known = new Set<string>();
  const add = (value: unknown): void => {
    if (typeof value === "string") known.add(plain(value));
    // The English half of a text in both languages is no excuse for showing it.
    else if (value && typeof value === "object") for (const [key, part] of Object.entries(value)) if (!key.endsWith("_en") && key !== "en") add(part);
  };
  const read = reading(page, add);
  return async () => {
    await read();
    const fact = (text: string) => same.test(text) || known.has(plain(text)) || (text.length > 7 && [...known].some((value) => value.includes(plain(text))));
    return (text: string) => fact(text) || text.replace(/ \| Tori$/, "").split(/ · |, /).every((part) => fact(part) || !/[a-z]{3}/i.test(part));
  };
}

async function check(page: Page, path: string) {
  const people = peoplesWords(page);
  const en = await words(page, path, "en");
  const isWritten = await people();
  const read = facts(page);
  const vi = await words(page, path, "vi");
  const isFact = await read();
  expect.soft(en.filter((text) => vietnamese.test(text.replace(names, "")) && !isWritten(text)), "Vietnamese on the English page").toEqual([]);
  expect.soft(vi.filter((text) => en.includes(text) && /[a-z]{3}/i.test(text) && !isFact(text)), "the same words on both pages").toEqual([]);
  expect.soft([...en, ...vi].filter((text) => code.test(text)), "codes").toEqual([]);
}

for (const path of shop) {
  test(`${path} speaks one language at a time`, async ({ page }) => {
    await page.goto("/terms");
    await check(page, path);
  });
}

// One sign-in per worker: every worker has its own API, and sign-ins are limited per minute.
let session: Awaited<ReturnType<BrowserContext["cookies"]>> | undefined;
for (const path of desk) {
  test(`/admin/${path} speaks one language at a time`, async ({ page, baseURL }) => {
    await page.goto("/terms");
    if (session) await page.context().addCookies(session);
    else {
      const login = await page.request.post("/api/auth/login", { headers: { origin: baseURL! }, data: { email: "delivery-admin@example.test", password: "aftercare-fixture" } });
      expect(login.status(), await login.text()).toBe(200);
      session = await page.context().cookies();
    }
    await check(page, `/admin/${path}`);
  });
}
