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
