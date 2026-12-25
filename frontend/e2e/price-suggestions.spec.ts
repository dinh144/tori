import { expect, test, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { painted } from "./painted";

const title = "Gợi ý giá";

async function signIn(page: Page, baseURL: string, email: string) {
  const login = await page.request.post("/api/auth/login", { headers: { origin: baseURL }, data: { email, password: "aftercare-fixture" } });
  expect(login.ok(), await login.text()).toBe(true);
}

async function check(page: Page, name: string) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  const { violations } = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  expect(violations.map(({ id, nodes }) => [id, nodes.map((node) => node.target)])).toEqual([]);
  if (process.env.TORI_SCREEN_DIR) {
    await painted(page);
    await page.screenshot({ path: `${process.env.TORI_SCREEN_DIR}/${name}.png`, fullPage: true });
  }
}

const priceOf = async (page: Page, slug: string) =>
  (await (await page.request.get(`/api/products/${slug}`)).json()).variants[0].price_vnd as number;

test("an administrator sets limits, then accepts one suggestion and dismisses another", async ({ page, baseURL }, info) => {
  const phone = info.project.name === "phone";
  // Goods of its own for each size: both can run in one shop, and what is left out stays out.
  const [lower, keep, leave] = phone
    ? ["castelli-entrata-2-bibshort", "giant-transfer-long-sleeve-jersey", "Giant Rev Pro"]
    : ["rapha-womens-core-bib-shorts", "giant-ultra-light-pedals", "Giant Recon TL 100"];
  await page.addInitScript(() => { if (!localStorage.getItem("tori-locale")) localStorage.setItem("tori-locale", "vi"); });
  await page.emulateMedia({ reducedMotion: "reduce", colorScheme: phone ? "dark" : "light" });
  await signIn(page, baseURL!, "delivery-admin@example.test");
  const names = Object.fromEntries(await Promise.all([lower, keep].map(async (slug) => [slug, (await (await page.request.get(`/api/products/${slug}`)).json()).name as string])));
  const [before, kept] = [await priceOf(page, lower), await priceOf(page, keep)];
  await page.goto("/admin/price-suggestions");
  await expect(page.getByRole("heading", { name: title, exact: true, level: 1 })).toBeVisible();

  // Nothing is suggested until the limits are saved; the keyboard alone does all of it.
  const most = page.getByLabel("Giảm nhiều nhất (%)");
  await most.fill("20");
  await page.getByLabel("Giá thấp nhất (đồng)").fill("50000");
  const picker = page.getByRole("combobox", { name: "Hàng không gợi ý" });
  await picker.focus();
  await page.keyboard.type(leave);
  await expect(page.getByRole("option", { name: leave })).toBeVisible();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("button", { name: `Bỏ ${leave} khỏi danh sách` })).toBeVisible();
  await expect(picker).toHaveValue("");
  await page.getByRole("button", { name: /^(Bật gợi ý giá|Lưu giới hạn)$/ }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("region", { name: "Thông báo" }).getByText("Đã lưu giới hạn.")).toBeVisible();

  const card = page.getByRole("region", { name: names[lower] });
  await expect(card).toContainText("Dữ liệu demo");
  await expect(card).toContainText("Đề xuất giảm 20%");
  await expect(card).toContainText("Hàng đã ở kho 200 ngày, còn 4 chiếc, 90 ngày qua bán 0 chiếc.");
  await expect(card).toContainText("0–4 chiếc");
  await expect(card).toContainText("Dữ liệu còn ít");
  await check(page, `price-suggestions-vi-${info.project.name}`);
  expect(await priceOf(page, lower)).toBe(before);

  await page.evaluate(() => localStorage.setItem("tori-locale", "en"));
  await page.reload();
  await expect(page.getByRole("heading", { name: "Price suggestions", exact: true, level: 1 })).toBeVisible();
  await expect(page.getByRole("button", { name: `Remove ${leave} from the list` })).toBeVisible();
  await expect(page.getByText("Suggested discount: 20%").first()).toBeVisible();
  await expect(page.getByText("Demo data").first()).toBeVisible();
  await check(page, `price-suggestions-en-${info.project.name}`);
  await page.evaluate(() => localStorage.setItem("tori-locale", "vi"));
  await page.reload();

  // Accepting asks once more, and cancelling changes nothing.
  await card.getByRole("button", { name: "Áp dụng giá mới" }).focus();
  await page.keyboard.press("Enter");
  const dialog = page.getByRole("alertdialog");
  await expect(dialog).toContainText("mọi khách hàng");
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  expect(await priceOf(page, lower)).toBe(before);
  await card.getByRole("button", { name: "Áp dụng giá mới" }).click();
  await dialog.getByRole("button", { name: "Áp dụng giá mới" }).click();
  await expect(card).toHaveCount(0);
  // The card is gone, so the focus goes to the list it was in.
  await expect(page.getByRole("heading", { name: /^Đề xuất \(\d+\)$/ })).toBeFocused();
  expect(await priceOf(page, lower)).toBe(Math.ceil(before * 0.8 / 1000) * 1000);

  const other = page.getByRole("region", { name: names[keep] });
  await other.getByRole("button", { name: "Bỏ qua" }).click();
  await expect(other).toHaveCount(0);
  expect(await priceOf(page, keep)).toBe(kept);

  await page.goto("/admin/audit");
  await expect(page.getByRole("listitem").filter({ hasText: "Áp dụng giá đề xuất" }).first()).toContainText(/Giá: .+₫ → .+₫/);
  await expect(page.getByRole("listitem").filter({ hasText: "Bỏ qua đề xuất giá" }).first()).toBeVisible();
});

test("staff cannot open price suggestions", async ({ page, baseURL }) => {
  await signIn(page, baseURL!, "aftercare-staff@example.test");
  await page.goto("/admin/price-suggestions");
  await expect(page.getByRole("heading", { name: "Bạn không có quyền truy cập" })).toBeVisible();
  await expect(page.getByRole("link", { name: title })).toHaveCount(0);
});

test("a suggestion that changed elsewhere is loaded again, and no price is taken for granted", async ({ page }) => {
  const suggestion = (percent: number) => ({
    slug: "bike", name: "Xe thử", percent, age_days: 70, age_exact: false, stock: 3, sold: 1, demo: false, thin: ["few_sales", "undated_stock", "short_history"],
    kept: { units: [0, 3], revenue_vnd: [0, 30_000_000] }, lowered: { units: [0, 3], revenue_vnd: [0, 27_000_000] }, fingerprint: String(percent).padEnd(64, "0"),
    lines: [
      { sku: "bike-m", options: { size: "Mid handlebar", finish: "standard" }, stock: 3, sold: 1, age_days: 70, regular_vnd: 10_000_000, price_vnd: 10_000_000, new_vnd: 9_000_000 },
      { sku: "bike-l", options: { size: "L" }, stock: 2, sold: 0, age_days: null, regular_vnd: 10_000_000, price_vnd: 10_000_000, new_vnd: null },
    ],
  });
  let percent = 10;
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
  await page.route("**/api/admin/price-suggestions?*", (route) => route.fulfill({ json: {
    limits: { max_percent: 20, lowest_vnd: 50_000, left_out: [], revision: 1 }, goods: [], suggestions: [suggestion(percent)], unknown_age: [{ slug: "old", name: "Hàng chưa rõ" }] } }));
  await page.route("**/api/admin/price-suggestions/bike?*", (route) => {
    percent = 15;
    return route.fulfill({ status: 409, json: { detail: { code: "suggestion_changed" } } });
  });
  await page.goto("/admin/price-suggestions");
  const card = page.getByRole("region", { name: "Xe thử" });
  await expect(card).toContainText("Hàng đã ở kho ít nhất 70 ngày");
  await expect(card).not.toContainText("Dữ liệu demo");
  // Sizes read as in the shop.
  await expect(card).toContainText("Tay lái Vừa: còn 3");
  await card.getByText("1 cỡ, màu khác giữ giá").click();
  await expect(card).toContainText("Cỡ L: còn 2, 90 ngày qua bán 0, chưa rõ ngày nhập");
  await expect(page.getByText("Hàng chưa rõ", { exact: true })).toBeAttached();
  await card.getByRole("button", { name: "Bỏ qua" }).click();
  await expect(page.getByRole("alert")).toContainText("Đề xuất này đã thay đổi, lần bấm này không sửa giá nào.");
  await expect(card).toContainText("Đề xuất giảm 15%");
});
