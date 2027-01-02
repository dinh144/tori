import { expect, test } from "@playwright/test";
import { painted } from "./painted";

const shapes = [
  ["giant-escape-disc-2", 4, "Độ cao khung (stack) (mm, inch)", "Nguồn số đo: giant-bicycles.com"],
  ["liv-devote-2", 5, "Vị trí bánh sau", "Nguồn số đo: liv-cycling.com"],
  ["trek-precaliber-20-7-speed", 2, "Khoảng cách hai trục bánh", "Nguồn số đo: rideplus.vn"],
  ["brompton-c-line-4-speed", 2, "Kích thước khi gập (cao x rộng x sâu)", "Nguồn số đo: brompton.com"],
] as const;

for (const [slug, columns, row, source] of shapes) test(`${slug} shows the maker's measurements`, async ({ page }, info) => {
  await page.addInitScript(() => localStorage.setItem("tori-locale", "vi"));
  if (info.project.name === "phone") await page.setViewportSize({ width: 360, height: 780 });
  await page.goto(`/bikes/${slug}`);
  const table = page.locator(".size-table");
  await table.locator("summary").click();
  await expect(table.getByRole("rowheader", { name: row, exact: true })).toBeVisible();
  await expect(table.getByRole("row").last().locator("th, td")).toHaveCount(columns);
  await expect(table.getByRole("link", { name: source })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  if (!process.env.TORI_SCREEN_DIR) return;
  if (info.project.name === "phone") await page.setViewportSize({ width: 390, height: 844 });
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    await painted(page);
    await table.screenshot({ path: `${process.env.TORI_SCREEN_DIR}/size-${slug}-${info.project.name}-${colorScheme}.png` });
  }
});

test("the size table marks the chosen size", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  await page.goto("/bikes/giant-defy-advanced-2");
  const sizes = page.getByRole("group", { name: "Size", exact: true });
  await sizes.getByRole("radio", { name: "M/L", exact: true }).check();
  await page.locator(".size-table summary").click();
  const marked = page.locator(".size-table thead [data-chosen]");
  await expect(marked).toHaveText("M/Lchosen");
  await sizes.getByRole("radio", { name: "L", exact: true }).check();
  await expect(marked).toHaveText("Lchosen");
});

test("a bike whose measurements are only a picture has no size table", async ({ page }) => {
  await page.goto("/bikes/trek-marlin-6-gen-3");
  await expect(page.getByRole("heading", { name: /^(Inside the bike|Bên trong chiếc xe)\.$/ })).toBeVisible();
  await expect(page.locator(".size-table")).toHaveCount(0);
});

test("Defy keeps the gallery, price, size, stock and buy button in the opening phone view", async ({ page }, info) => {
  test.skip(info.project.name !== "phone");
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/bikes/giant-defy-advanced-2");
  await expect(page.getByText(/Hà Nội còn/)).toBeVisible();
  for (const item of [
    page.locator(".product-photo img.cutout"), page.locator(".product-head .price"),
    page.getByRole("radio", { name: "XS", exact: true }),
    page.getByRole("button", { name: "Thêm vào giỏ", exact: true }),
  ]) await expect(item).toBeInViewport({ ratio: 1 });
  await page.getByRole("heading", { name: "Bảng kích thước" }).click();
  const frame = page.getByRole("region", { name: "Bảng kích thước" });
  await expect(frame).toHaveAccessibleDescription("Cuộn ngang để xem các cỡ khác.");
  const row = frame.getByRole("row").filter({ hasText: "Dài ống yên" }).first();
  await expect(row.getByText("410 mm", { exact: true })).toBeVisible();
  await expect(row.getByText("16.1 inch", { exact: true })).toBeVisible();
  await frame.focus();
  await page.keyboard.press("ArrowRight");
  await expect.poll(() => frame.evaluate((element) => element.scrollLeft)).toBeGreaterThan(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
});

test("a missing dollar conversion falls back to VND but an unverified base price cannot be bought", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("tori-locale", "en"));
  let unpriced = false;
  await page.route(/\/api\/bikes\/giant-defy-advanced-2\?/, async (route) => {
    const response = await route.fetch();
    const product = await response.json();
    product.variants = product.variants.map((variant: { price_vnd: number | null }) => ({
      ...variant, price_vnd: unpriced ? null : variant.price_vnd, price_usd_minor: null,
    }));
    await route.fulfill({ response, json: product });
  });
  await page.goto("/bikes/giant-defy-advanced-2");
  await expect(page.locator(".product-head .price")).toContainText("VND");
  await expect(page.getByText("USD unavailable. Prices shown in VND.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Add to cart", exact: true })).toBeEnabled();
  unpriced = true;
  await page.reload();
  await expect(page.getByText("Price unverified", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Add to cart", exact: true })).toHaveCount(0);
});

test("bike loading keeps a back link and withholds purchase until the request returns", async ({ page }) => {
  let release = () => {};
  const held = new Promise<void>((resolve) => { release = resolve; });
  await page.route(/\/api\/bikes\/giant-defy-advanced-2\?/, async (route) => {
    await held;
    await route.continue();
  });
  await page.goto("/bikes/giant-defy-advanced-2");
  try {
    await expect(page.getByRole("heading", { name: "Đang tải xe…" })).toBeVisible();
    await expect(page.getByRole("link", { name: /Quay lại danh sách xe/ })).toHaveAttribute("href", "/bikes");
    await expect(page.getByRole("button", { name: "Thêm vào giỏ", exact: true })).toHaveCount(0);
  } finally {
    release();
  }
  await expect(page.getByRole("heading", { name: "Giant Defy Advanced 2" })).toBeVisible();
});

test("a confirmed missing bike keeps the direct catalogue exit", async ({ page }) => {
  await page.goto("/bikes/torishots-missing");
  await expect(page.getByRole("heading", { name: "Không tìm thấy xe." })).toBeVisible();
  await expect(page.getByRole("link", { name: "Xem tất cả xe" })).toHaveAttribute("href", "/bikes");
});
