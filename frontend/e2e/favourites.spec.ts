import { AxeBuilder } from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const slug = "specialized-sirrus-x-2-0";
const name = /^Yêu thích: /;

/** A signed-in customer whose favourites the test holds. */
async function customer(page: Page, saved: string[]) {
  const sent: string[] = [];
  await page.route("**/api/me/favourites/slugs", (route) => route.fulfill({ json: { customer: true, slugs: saved } }));
  await page.route(`**/api/me/favourites/*`, async (route) => {
    if (route.request().method() === "GET") return route.fallback();
    sent.push(route.request().method());
    await new Promise((done) => setTimeout(done, 200));
    return route.fulfill({ status: 204 });
  });
  return sent;
}

async function clean(page: Page) {
  const { violations } = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
  expect(violations.map(({ id, nodes }) => [id, nodes.map(({ html }) => html)])).toEqual([]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
}

test.beforeEach(({ page }) => page.emulateMedia({ reducedMotion: "reduce" }));

test("a guest who presses the heart is led to sign-in", async ({ page }) => {
  const refused: string[] = [];
  page.on("response", (response) => { if (response.status() === 401) refused.push(response.url()); });
  await page.goto("/bikes");
  const heart = page.getByRole("list").getByRole("button", { name }).first();
  await expect(heart).toHaveAttribute("aria-pressed", "false");
  await expect(page.getByRole("button", { name: /^Thông báo/ })).toHaveCount(0);
  await heart.click();
  await expect(page).toHaveURL(/\/account\/login$/);
  expect(refused).toEqual([]);
});

test("the heart is a toggle, and two quick presses end as it shows", async ({ page }, info) => {
  const sent = await customer(page, []);
  await page.goto("/bikes");
  const heart = page.getByRole("list").getByRole("button", { name }).first();
  await heart.click();
  await heart.click();
  await expect(heart).toHaveAttribute("aria-pressed", "false");
  await expect.poll(() => sent).toEqual(["PUT", "DELETE"]);
  await heart.click();
  await expect(heart).toHaveAttribute("aria-pressed", "true");
  await clean(page);
  await page.screenshot({ path: info.outputPath("list.png") });
  await page.goto(`/bikes/${slug}`);
  const own = page.getByRole("button", { name });
  await expect(own).toHaveAttribute("aria-pressed", "false");
  await own.press("Enter");
  await expect(own).toHaveAttribute("aria-pressed", "true");
  await page.screenshot({ path: info.outputPath("product.png") });
});

test("the guest product heart works by keyboard and does not move the heading", async ({ page }) => {
  let release = () => {};
  const held = new Promise<void>((resolve) => { release = resolve; });
  await page.route("**/api/me/favourites/slugs", async (route) => {
    await held;
    await route.fulfill({ json: null });
  });
  await page.goto(`/bikes/${slug}`);
  const heading = page.getByRole("heading", { level: 1 });
  await expect(heading).toBeVisible();
  await page.evaluate(() => document.fonts.ready);
  const top = () => heading.evaluate((node) => node.getBoundingClientRect().top);
  const before = await top();
  release();
  const heart = page.getByRole("button", { name });
  await expect(heart).toHaveAttribute("aria-pressed", "false");
  expect(await top()).toBeCloseTo(before);
  await heart.focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/account\/login$/);
});

test("the saved products have a page, and can be removed there", async ({ page, request }, info) => {
  const productName = "Giant Escape Disc 2";
  const [first] = await (await request.get(`/api/bikes?q=${encodeURIComponent(productName)}&limit=1`)).json();
  const list = { cards: [{ ...first, kind: "bike" }], gone: [{ slug: "old-frame", name: "Khung cũ" }] };
  await page.route("**/api/me/favourites?*", (route) => route.fulfill({ json: list }));
  await page.route("**/api/me/favourites/*", (route) => route.fulfill({ status: 204 }));
  await page.goto("/favourites");
  await expect(page.getByRole("heading", { level: 1, name: "Sản phẩm yêu thích" })).toBeVisible();
  const product = page.getByRole("heading", { name: productName, exact: true });
  await expect(product).toBeVisible();
  await expect(product).toHaveCSS("letter-spacing", "normal");
  expect(await product.evaluate((node) => parseFloat(getComputedStyle(node).wordSpacing))).toBeGreaterThan(0);
  await clean(page);
  await page.screenshot({ path: info.outputPath("favourites.png"), fullPage: true });
  await page.getByRole("button", { name: "Bỏ lưu: Khung cũ" }).click();
  await expect(page.getByText("Khung cũ")).toHaveCount(0);
  await page.getByRole("button", { name: `Bỏ lưu: ${productName}` }).click();
  await expect(page.getByText("Bạn chưa lưu sản phẩm nào.")).toBeVisible();
});

test("after signing in, the heart that was pressed works at once", async ({ page }) => {
  let signedIn = false;
  const sent: string[] = [];
  await page.route("**/api/me/favourites/slugs", (route) => route.fulfill({ json: signedIn ? { customer: true, slugs: [] } : null }));
  await page.route("**/api/me/favourites/*", (route) => {
    if (route.request().method() === "GET") return route.fallback();
    sent.push(route.request().method());
    return route.fulfill({ status: 204 });
  });
  await page.route("**/api/auth/login", (route) => { signedIn = true; return route.fulfill({ json: {} }); });
  await page.goto("/bikes");
  const heart = page.getByRole("list").getByRole("button", { name }).first();
  await heart.click();
  await expect(page).toHaveURL(/\/account\/login$/);
  await page.locator("input[name=email]").fill("customer@example.test");
  await page.locator("input[name=password]").fill("not-a-real-one");
  await page.locator("form").getByRole("button", { name: "Đăng nhập", exact: true }).click();
  await expect(page).toHaveURL(/\/bikes$/);
  await page.waitForLoadState("networkidle");
  await heart.click();
  await expect(heart).toHaveAttribute("aria-pressed", "true");
  await expect.poll(() => sent).toEqual(["PUT"]);
  await expect(page).toHaveURL(/\/bikes$/);
});

test("two products removed one after the other both stay away", async ({ page }) => {
  const gone = [{ slug: "a", name: "Khung A" }, { slug: "b", name: "Khung B" }, { slug: "c", name: "Khung C" }];
  await page.route("**/api/me/favourites?*", (route) => route.fulfill({ json: { cards: [], gone } }));
  const answers: (() => void)[] = [];
  await page.route("**/api/me/favourites/*", async (route) => {
    await new Promise<void>((answer) => answers.push(answer));
    await route.fulfill({ status: 204 });
  });
  await page.goto("/favourites");
  await page.getByRole("button", { name: "Bỏ lưu: Khung A" }).click();
  await page.getByRole("button", { name: "Bỏ lưu: Khung B" }).click();
  await expect.poll(() => answers.length).toBe(2);
  for (const answer of answers) answer();
  await expect(page.getByText("Khung B")).toHaveCount(0);
  await expect(page.getByText("Khung A")).toHaveCount(0);
  await expect(page.getByText("Khung C")).toBeVisible();
});

test("a guest sees the sign-in action and no saved products", async ({ page }) => {
  await page.route("**/api/me/favourites?*", (route) => route.fulfill({ json: null }));
  await page.goto("/favourites");
  await expect(page.getByText("Đăng nhập để xem sản phẩm đã lưu.")).toBeVisible();
  await expect(page.getByRole("list", { name: "Sản phẩm yêu thích" })).toHaveCount(0);
  await page.locator(".favourites-empty").getByRole("link", { name: "Đăng nhập", exact: true }).click();
  await expect(page).toHaveURL(/\/account\/login$/);
});
