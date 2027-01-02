import { randomUUID } from "node:crypto";
import { expect, test, type Cookie, type Page, type TestInfo } from "@playwright/test";
import { painted } from "./painted";

const admin = "/api/admin/journal/posts";
const unsafeText = '<img src=x onerror="alert(1)">\n[unsafe](javascript:alert(1))';
const content = {
  vi: { title: "Bài viết thử nghiệm", description: "Mô tả thử nghiệm", body: "Nội dung thử nghiệm.\n\nĐoạn thứ hai." },
  en: { title: "Journal test article", description: "Journal test description", body: unsafeText },
};

// One sign-in per worker: the server allows 12 a minute and this file has 10 tests a browser.
let session: Cookie[] | undefined;

async function signIn(page: Page, baseURL: string) {
  if (session) return page.context().addCookies(session);
  const login = await page.request.post("/api/auth/login", {
    headers: { Origin: baseURL }, data: { email: "journal-admin@example.test", password: "aftercare-fixture" },
  });
  expect(login.status()).toBe(200);
  session = await page.context().cookies();
}

async function createPost(page: Page, baseURL: string, publish = false, copy = content) {
  const slug = `journal-test-${randomUUID()}`;
  const headers = { Origin: baseURL };
  const response = await page.request.post(admin, { headers, data: { slug, ...copy } });
  expect(response.status()).toBe(201);
  if (publish) {
    const publication = await page.request.post(`${admin}/${slug}/publish`, { headers, data: { revision: 1 } });
    expect(publication.status()).toBe(200);
  }
  return slug;
}

// A narrow screen shows one language of a draft at a time; a wide one shows both and has no switch.
async function language(page: Page, name: "Tiếng Việt" | "English") {
  const button = page.getByRole("button", { name, exact: true });
  if (await page.evaluate(() => innerWidth < 1024)) await button.click();
}

async function screenshot(page: Page, info: TestInfo, name: string) {
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);
  await painted(page);
  await page.screenshot({ path: info.outputPath(`${name}.png`), fullPage: true, animations: "disabled" });
}

for (const scheme of ["light", "dark"] as const) {
  test.describe(scheme, () => {
    test.use({ colorScheme: scheme, reducedMotion: "reduce" });

    test("reorders both journal bodies and keeps the order after reopening", async ({ page, baseURL, hasTouch }, info) => {
      await signIn(page, baseURL!);
      const slug = await createPost(page, baseURL!, false, {
        vi: { ...content.vi, body: "\nĐoạn đầu\n\n- Một\n- Hai\n\t\n " },
        en: { ...content.en, body: "First\n\nSecond\n" },
      });
      await page.goto(`/admin/journal/edit/${slug}`);
      const vietnamese = page.getByRole("list", { name: "Nội dung", exact: true });
      const english = page.getByRole("list", { name: "Body", exact: true });
      await page.getByRole("button", { name: "Xem các đoạn" }).click();
      const first = vietnamese.getByRole("listitem").first();
      const last = vietnamese.getByRole("listitem").last();
      await expect(first).toContainText("Đoạn đầu");
      await expect(first.getByRole("button", { name: "Chuyển lên đoạn 1" })).toBeDisabled();
      await screenshot(page, info, "journal-paragraphs");
      await first.getByRole("button", { name: "Chuyển xuống đoạn 1" }).press("Enter");
      await expect(first.locator("p")).toHaveJSProperty("textContent", "- Một\n- Hai");
      await expect(last).toBeFocused();
      await expect(page.locator("[aria-live='polite']").filter({ hasText: "Đã chuyển đoạn 1 đến vị trí 2 trên 2." })).toHaveCount(1);

      await language(page, "English");
      await page.getByRole("button", { name: "View paragraphs" }).click();
      await english.scrollIntoViewIfNeeded();
      const handle = await english.locator("[data-journal-handle]").first().boundingBox();
      const destination = await english.getByText("Second", { exact: true }).boundingBox();
      const start = { x: handle!.x + handle!.width / 2, y: handle!.y + handle!.height / 2 };
      const end = { x: destination!.x + destination!.width / 2, y: destination!.y + destination!.height / 2 };
      if (hasTouch) {
        const touch = await page.context().newCDPSession(page);
        await touch.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [start] });
        await touch.send("Input.dispatchTouchEvent", { type: "touchMove", touchPoints: [end] });
        await touch.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
        await touch.detach();
      } else {
        await page.mouse.move(start.x, start.y);
        await page.mouse.down();
        await page.mouse.move(end.x, end.y, { steps: 5 });
        await page.mouse.up();
      }
      await expect(english.getByRole("listitem").first()).toContainText("Second");
      await expect(english.getByRole("listitem").last()).toBeFocused();
      await expect(page.locator("[aria-live='polite']").filter({ hasText: "Moved paragraph 1 to position 2 of 2." })).toHaveCount(1);
      await page.getByRole("button", { name: "Lưu bản nháp" }).click();
      await expect(page.getByRole("status")).toHaveText("Đã lưu bản nháp.");
      const stored = await (await page.request.get(`${admin}/${slug}`)).json();
      expect(stored.vi.body).toBe("\n- Một\n- Hai\n\nĐoạn đầu\n\t\n ");
      expect(stored.en.body).toBe("Second\n\nFirst\n");
      await page.goto("/admin/journal");
      await page.locator(`a[href='/admin/journal/edit/${slug}']`).click();
      await page.getByRole("button", { name: "Xem các đoạn" }).click();
      await expect(vietnamese.getByRole("listitem").last()).toContainText("Đoạn đầu");
      await language(page, "English");
      await page.getByRole("button", { name: "View paragraphs" }).click();
      await expect(english.getByRole("listitem").last()).toContainText("First");
    });

    test("announces two consecutive moves with the same wording", async ({ page, baseURL }) => {
      await signIn(page, baseURL!);
      const slug = await createPost(page, baseURL!, false, {
        vi: { ...content.vi, body: "Đoạn đầu\n\nĐoạn thứ hai\n\nĐoạn thứ ba" },
        en: content.en,
      });
      await page.goto(`/admin/journal/edit/${slug}`);
      await page.getByRole("button", { name: "Xem các đoạn" }).click();
      const paragraphs = page.getByRole("list", { name: "Nội dung", exact: true });
      const moveDown = paragraphs.getByRole("button", { name: "Chuyển xuống đoạn 1" });
      const message = "Đã chuyển đoạn 1 đến vị trí 2 trên 3.";
      const regions = page.locator("fieldset[lang='vi'] [aria-live='polite']");
      await moveDown.press("Enter");
      await expect(paragraphs.getByRole("listitem").nth(1)).toContainText("Đoạn đầu");
      await expect(regions.filter({ hasText: message })).toHaveCount(1);
      const firstRegion = await regions.filter({ hasText: message }).elementHandle();

      await moveDown.press("Enter");
      await expect(paragraphs.getByRole("listitem").nth(1)).toContainText("Đoạn thứ hai");
      await expect.poll(() => firstRegion?.textContent()).toBe("");
      await expect(regions.filter({ hasText: message })).toHaveCount(1);
    });

    test("product guides appear only after publication and open by keyboard", async ({ page, baseURL }, info) => {
      await signIn(page, baseURL!);
      const locale = scheme === "light" ? "vi" : "en";
      await page.addInitScript((language) => localStorage.setItem("tori-locale", language), locale);
      const photos = await (await page.request.get("/api/admin/journal/photos")).json() as
        { product_id: number; product_slug: string; url: string }[];
      const product = "journal-test-product";
      const photo = photos.find((entry) => entry.product_slug === product)!;
      const slug = `journal-guide-${randomUUID()}`;
      const headers = { Origin: baseURL! };
      const draft = await page.request.post(admin, {
        headers, data: { slug, ...content, cover: { product_id: photo.product_id, url: photo.url } },
      });
      expect(draft.status()).toBe(201);

      const heading = locale === "vi" ? "Bài viết liên quan" : "Related guides";
      const section = page.getByRole("region", { name: heading });
      const loaded = page.waitForResponse(`**/api/products/${product}/guides?locale=${locale}`);
      await page.goto(`/gear/${product}`);
      expect(await (await loaded).json()).toEqual([]);
      await expect(section).toHaveCount(0);

      const publication = await page.request.post(`${admin}/${slug}/publish`, { headers, data: { revision: 1 } });
      expect(publication.status()).toBe(200);
      await page.reload();
      const guide = section.getByRole("link", { name: content[locale].title });
      await expect(guide).toHaveAttribute("href", `/journal/${slug}`);
      await screenshot(page, info, "product-guides");
      await guide.focus();
      await guide.press("Enter");
      await expect(page).toHaveURL(`/journal/${slug}`);
      const archived = await page.request.post(`${admin}/${slug}/archive`, { headers, data: { revision: 2 } });
      expect(archived.status()).toBe(200);
      const reloaded = page.waitForResponse(`**/api/products/${product}/guides?locale=${locale}`);
      await page.goto(`/gear/${product}`);
      expect(await (await reloaded).json()).toEqual([]);
      await expect(section).toHaveCount(0);
    });

    test("admin journal list opens from administration", async ({ page, baseURL }, info) => {
      await signIn(page, baseURL!);
      const slug = await createPost(page, baseURL!);
      await page.goto("/admin");
      if (await page.evaluate(() => innerWidth <= 760)) await page.getByRole("button", { name: "Mở menu" }).click();
      await page.getByRole("button", { name: "Hàng bán và nội dung" }).click();
      const link = page.getByRole("navigation", { name: "Quản trị" }).getByRole("link", { name: "Nhật ký", exact: true });
      await link.focus();
      await link.press("Enter");
      await expect(page.getByRole("heading", { name: "Nhật ký" })).toBeVisible();
      await expect(page.locator(`a[href='/admin/journal/edit/${slug}']`)).toContainText("Bản nháp");
      // The primary variant is unreadable on a link: its text colour rule only matches <button>.
      await expect(page.locator("a[href='/admin/journal/edit']")).toHaveAttribute("data-variant", "outline");
      await screenshot(page, info, "admin-list");
    });

    test("editor saves both languages, chooses a cover, and manages publication", async ({ page, baseURL }, info) => {
      await signIn(page, baseURL!);
      await page.goto("/admin/journal/edit");
      await expect(page.getByRole("heading", { name: "Tạo bản nháp" })).toBeVisible();
      await screenshot(page, info, "admin-editor-new");
      const slug = `journal-editor-${randomUUID()}`;
      const address = page.getByRole("textbox", { name: "Đường dẫn", exact: true });
      await page.getByRole("button", { name: "Lưu bản nháp" }).click();
      await expect(address).toBeFocused();
      await expect(page.getByRole("main").getByText("Nhập đường dẫn bài viết.", { exact: true })).toBeVisible();
      await expect(address).toHaveAccessibleDescription(/Nhập đường dẫn bài viết\./);
      await address.fill(slug);
      await page.getByLabel("Tiêu đề", { exact: true }).fill(content.vi.title);
      await page.getByLabel("Mô tả", { exact: true }).fill(content.vi.description);
      await page.getByLabel("Nội dung", { exact: true }).fill(content.vi.body);
      await page.getByLabel("Ảnh bìa sản phẩm").selectOption({ label: "journal-test-product · 1" });
      await page.getByRole("button", { name: "Lưu bản nháp" }).press("Enter");
      await expect(page).toHaveURL(`/admin/journal/edit/${slug}`);
      const publish = page.getByRole("button", { name: "Xuất bản", exact: true });
      await expect(publish).toBeDisabled();
      await language(page, "English");
      await page.getByLabel("Title", { exact: true }).fill(content.en.title);
      await page.getByLabel("Description", { exact: true }).fill(content.en.description);
      await page.getByLabel("Body", { exact: true }).fill(content.en.body);
      await page.getByRole("button", { name: "Lưu bản nháp" }).click();
      await expect(page.getByRole("main").getByRole("status")).toHaveText("Đã lưu bản nháp.");
      await expect(publish).toBeEnabled();
      await screenshot(page, info, "admin-editor");
      await publish.click();
      await expect.poll(async () => (await page.request.get(`/api/journal/${slug}`)).status()).toBe(200);
      await expect(page.getByText("Bài đang công khai. Hãy gỡ xuất bản để sửa, rồi xuất bản lại khi xong.")).toBeVisible();
      await page.getByRole("button", { name: "Gỡ xuất bản" }).click();
      await expect.poll(async () => (await page.request.get(`/api/journal/${slug}`)).status()).toBe(404);
      await page.getByRole("button", { name: "Lưu trữ", exact: true }).click();
      await screenshot(page, info, "admin-editor-archive");
      await page.getByRole("alertdialog").getByRole("button", { name: "Lưu trữ" }).click();
      await expect(page.getByRole("main").getByRole("status")).toHaveText("Đã lưu trữ");
      await expect(page.getByRole("button", { name: "Lưu bản nháp" })).toHaveCount(0);
    });

    test("private preview switches language and keeps draft off the site", async ({ page, baseURL }, info) => {
      await signIn(page, baseURL!);
      const slug = await createPost(page, baseURL!);
      await page.goto(`/admin/journal/edit/${slug}`);
      await page.getByRole("link", { name: "Xem trước" }).click();
      await expect(page.getByRole("heading", { name: content.vi.title })).toBeVisible();
      await page.getByLabel("Ngôn ngữ xem trước").selectOption("en");
      await expect(page.getByRole("heading", { name: content.en.title })).toBeVisible();
      await expect(page.getByRole("article").locator("img, a")).toHaveCount(0);
      await expect(page.getByRole("article")).toContainText("javascript:alert(1)");
      expect((await page.request.get(`/api/journal/${slug}`)).status()).toBe(404);
      await screenshot(page, info, "admin-preview");
    });

    test("public journal is reachable from the footer and lists only published posts", async ({ page, baseURL }, info) => {
      await signIn(page, baseURL!);
      const hidden = await createPost(page, baseURL!);
      const visible = await createPost(page, baseURL!, true);
      await page.context().clearCookies();
      await page.goto("/stores");
      const footerLink = page.getByRole("contentinfo").getByRole("link", { name: "Nhật ký", exact: true });
      await footerLink.focus();
      await footerLink.press("Enter");
      await expect(page.getByRole("heading", { name: "Nhật ký Tori" })).toBeVisible();
      const published = page.locator(`a[href='/journal/${visible}']`);
      await expect(published).toHaveAccessibleName(`Đọc bài ${content.vi.title}`);
      await expect(published).toHaveAccessibleDescription(content.vi.description);
      await expect(published.locator("img")).toHaveCount(0);
      await expect(page.locator(`a[href='/journal/${hidden}']`)).toHaveCount(0);
      await expect(page).toHaveTitle("Nhật ký | Tori");
      await expect(page.locator('head meta[name="description"]')).toHaveCount(1);
      await screenshot(page, info, "public-list");
    });

    test("public article updates metadata and renders untrusted content as text", async ({ page, baseURL, isMobile }, info) => {
      await signIn(page, baseURL!);
      const slug = await createPost(page, baseURL!, true);
      await page.context().clearCookies();
      await page.goto(`/journal/${slug}`);
      await expect(page.getByRole("heading", { name: content.vi.title })).toBeVisible();
      await expect(page).toHaveTitle(`${content.vi.title} | Tori`);
      await expect(page.locator('head meta[name="description"]')).toHaveAttribute("content", content.vi.description);
      if (isMobile) await page.getByRole("button", { name: "Mở menu" }).click();
      await page.getByRole("combobox", { name: "Ngôn ngữ", exact: true }).selectOption("en");
      await expect(page.getByRole("heading", { name: content.en.title })).toBeVisible();
      await expect(page).toHaveTitle(`${content.en.title} | Tori`);
      await expect(page.locator('head meta[name="description"]')).toHaveAttribute("content", content.en.description);
      await expect(page.getByRole("article").locator("img, a, script")).toHaveCount(0);
      await expect(page.getByRole("article")).toContainText("javascript:alert(1)");
      await screenshot(page, info, "public-article");
      await page.getByRole("main").getByRole("link", { name: "← Journal", exact: true }).click();
      await expect(page).toHaveTitle("Journal | Tori");
    });
  });
}

test("the first articles are listed and link to the size finder", async ({ page }) => {
  await page.goto("/journal");
  await page.getByRole("link", { name: "Chọn cỡ xe đạp vừa người" }).click();
  const article = page.getByRole("article");
  await expect(article.getByRole("heading", { level: 2, name: "Nguồn tham khảo" })).toBeVisible();
  await article.getByRole("link", { name: "Tìm cỡ xe" }).click();
  await expect(page).toHaveURL("/fit");
});

test("journal keeps publication order, leads with advice and retries in place", async ({ page }, info) => {
  const posts = [
    { slug: "care", title: "Care for your bike", description: "Check your tyres.", cover_url: "/pilot/city-poster-640.webp" },
    { slug: "fit", title: "Find your size", description: "Measure your height.", cover_url: null },
  ];
  let recovered = false;
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  await page.route("**/api/journal?locale=en", route => recovered ? route.fulfill({ json: posts }) : route.fulfill({ status: 503 }));
  await page.goto("/journal");
  await expect(page.getByRole("alert")).toHaveText("Couldn’t load the journal");
  recovered = true;
  await page.getByRole("button", { name: "Try again" }).press("Enter");
  const main = page.getByRole("main");
  await expect(main.getByRole("heading", { level: 2 })).toHaveText(posts.map(post => post.title));
  const first = main.getByRole("link", { name: "Read Care for your bike", exact: true });
  await expect(first).toHaveAccessibleDescription("Check your tyres.");
  const text = await first.getByRole("heading").boundingBox();
  const cover = await first.locator("img").boundingBox();
  expect(text!.x).toBeLessThan(cover!.x);
  expect(cover!.width).toBe(info.project.name === "phone" ? 88 : 160);
  await expect(main.getByRole("link", { name: "Read Find your size" }).locator("img")).toHaveCount(0);
});

test("a temporary article failure can be retried without opening a missing state", async ({ page }) => {
  const slug = "temporary-article";
  let recovered = false;
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  await page.route(`**/api/journal/${slug}?locale=en`, route => recovered
    ? route.fulfill({ json: { ...content.en, slug, cover_url: null } })
    : route.fulfill({ status: 503 }));
  await page.goto(`/journal/${slug}`);
  await expect(page.getByRole("alert")).toHaveText("Couldn’t load the article");
  await expect(page.getByRole("heading", { name: "Article not found" })).toHaveCount(0);
  recovered = true;
  await page.getByRole("button", { name: "Try again" }).press("Enter");
  await expect(page.getByRole("article").getByRole("heading", { level: 1 })).toHaveText(content.en.title);
});

test("each card is one link with a cover, and dashes become a list", async ({ page }) => {
  await page.goto("/journal");
  const card = page.getByRole("listitem").filter({ has: page.locator("a[href='/journal/chon-mu-bao-hiem']") });
  await expect(card.getByRole("link")).toHaveCount(1);
  await card.locator("img").scrollIntoViewIfNeeded();
  await expect(card.locator("img")).toHaveJSProperty("complete", true);
  await card.locator("img").click();
  const article = page.getByRole("article");
  await expect(article.getByRole("listitem").first()).toBeVisible();
  await expect(article.getByText(/^- /)).toHaveCount(0);
});

test("every internal link in the first articles opens a real page", async ({ page }) => {
  test.slow();
  const links = new Set<string>();
  for (const slug of ["chon-co-xe", "chon-loai-xe", "cham-soc-xe-moi", "chon-mu-bao-hiem"]) {
    for (const locale of ["vi", "en"]) {
      const { body } = await (await page.request.get(`/api/journal/${slug}?locale=${locale}`)).json() as { body: string };
      for (const match of body.matchAll(/\]\((\/[^)]*)\)/g)) links.add(match[1]);
    }
  }
  expect(links.size).toBeGreaterThan(5);
  for (const link of links) {
    await page.goto(link);
    await expect(page.getByRole("heading", { level: 1 }), link).toBeVisible();
    await page.waitForLoadState("networkidle");
    await expect(page.locator("main"), link).not.toContainText(/Không tìm thấy|not found|Không có sản phẩm phù hợp/i);
  }
});
