import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";

// The other specs block the service worker, see playwright.config.ts.
test.use({ serviceWorkers: "allow" });

const sku = "TORI-WAHOO-RPM-CADENCE-SENSOR-1";
const headers = (page: Page) => ({ Origin: new URL(page.url()).origin });

const worker = (page: Page) => page.evaluate(async () => (await navigator.serviceWorker.getRegistration())?.active?.scriptURL.split("/").pop());

async function signIn(page: Page, locale: string) {
  await page.goto("/");
  await page.evaluate((language) => localStorage.setItem("tori-locale", language), locale);
  const login = await page.request.post("/api/auth/login", { headers: headers(page), data: { email: "aftercare-staff@example.test", password: "aftercare-fixture" } });
  expect(login.ok(), await login.text()).toBe(true);
}

test("the desk pages can be installed as an app that opens the counter, apart from the shop", async ({ page }) => {
  await signIn(page, "vi");
  const link = page.locator("link[rel=manifest]");
  await expect(link).toHaveAttribute("href", "/manifest.webmanifest");
  await page.goto("/admin");
  await expect(link).toHaveAttribute("href", "/counter.webmanifest");
  await expect.poll(() => worker(page)).toBe("counter-sw.js");

  const browser = await page.context().newCDPSession(page);
  const { errors, data } = await browser.send("Page.getAppManifest");
  expect(errors).toEqual([]);
  // Every test runs in a private window, where no site can be installed; the full browser reports that, the headless shell does not.
  const { installabilityErrors } = await browser.send("Page.getInstallabilityErrors");
  expect(installabilityErrors.filter(({ errorId }) => errorId !== "in-incognito")).toEqual([]);
  const manifest = JSON.parse(data!);
  expect(manifest).toMatchObject({ start_url: "/admin/counter", scope: "/admin", display: "standalone" });
  expect(manifest.name_localized.vi).toBeTruthy();
  expect(manifest.shortcuts.length).toBeGreaterThan(0);
  for (const { src } of manifest.icons) expect((await page.request.get(src)).headers()["content-type"]).toBe("image/png");

  // Back in the shop the desk app is gone, and its worker does not answer for a shop page.
  await page.goto("/bikes");
  await expect(link).toHaveAttribute("href", "/manifest.webmanifest");
  await expect.poll(() => worker(page)).toBe("shop-sw.js");
  await page.goto("/admin/counter");
  expect(await page.evaluate(() => navigator.serviceWorker.controller?.scriptURL)).toMatch(/\/counter-sw\.js$/);
});

for (const [locale, install] of [["vi", "Cài ứng dụng"], ["en", "Install app"]]) test(`the install button shows only when the browser offers it, in ${locale}`, async ({ page }) => {
  await signIn(page, locale);
  await page.goto("/admin/counter");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await page.getByRole("button", { name: locale === "vi" ? "Tài khoản" : "Account", exact: true }).click();
  const button = page.getByRole("button", { name: install, exact: true });
  await expect(button).toHaveCount(0);
  await page.evaluate(() => {
    window.dispatchEvent(Object.assign(new Event("beforeinstallprompt", { cancelable: true }), { prompt: async () => { document.documentElement.dataset.asked = "yes"; } }));
  });
  await expect(button).toBeInViewport();
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  await page.screenshot({ path: test.info().outputPath("install.png") });
  await button.click();
  await expect(page.locator("html")).toHaveAttribute("data-asked", "yes");
  // The browser takes one answer per offer.
  await expect(button).toHaveCount(0);
});

for (const [locale, title, again, desk] of [
  ["vi", "Mất kết nối với cửa hàng", "Thử lại", "Bán tại quầy"],
  ["en", "No connection to the shop", "Try again", "Counter sales"],
]) for (const theme of ["light", "dark"]) test(`a desk page opened without a connection says so in ${locale}, ${theme}`, async ({ page, context }) => {
  await signIn(page, locale);
  await page.evaluate((value) => localStorage.setItem("tori-admin-theme", value), theme);
  await page.goto("/admin/counter");
  await expect(page.getByRole("heading", { level: 1, name: desk })).toBeVisible();
  await expect.poll(() => worker(page)).toBe("counter-sw.js");
  await context.setOffline(true);
  await page.reload();
  await expect(page.getByRole("heading", { level: 1, name: title })).toBeVisible();
  await expect(page.locator("html")).toHaveAttribute("lang", locale);
  await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  await page.screenshot({ path: test.info().outputPath("offline.png") });
  // Nothing of the desk is kept on the device: no page, no order, no customer.
  expect(await page.evaluate(() => caches.keys())).toEqual([]);
  // Still cut: the button stays on this page.
  await page.getByRole("button", { name: again }).click();
  await expect(page.getByRole("heading", { level: 1, name: title })).toBeVisible();
  // The page comes back by itself, at the same address.
  await context.setOffline(false);
  await expect(page.getByRole("heading", { level: 1, name: desk })).toBeVisible();
  await expect(page).toHaveURL(/\/admin\/counter$/);
});

test("the receipt fills an 80 mm roll without the browser's own header and margins", async ({ page }) => {
  await signIn(page, "vi");
  await page.route("**/api/admin/orders/*/receipt", (route) => route.fulfill({ json: {
    order_id: "0190a1b2-0000-7000-8000-000000000000", store_name_vi: "Tori Quận 1", store_name_en: "Tori District 1", sold_at: "2026-12-25T03:00:00Z",
    total_minor: 1_290_000, received_minor: 1_300_000, change_minor: 10_000, discount_minor: 0, discount_codes: [],
    lines: [{ name: "Cảm biến guồng chân Wahoo RPM", sku, options: {}, quantity: 1, unit_minor: 1_290_000 }],
  } }));
  await page.goto("/admin/orders/0190a1b2-0000-7000-8000-000000000000/receipt");
  await expect(page.getByRole("heading", { name: "Phiếu bán hàng" })).toBeVisible();
  const margins = await page.evaluate(() => [...document.styleSheets].flatMap((sheet) => [...sheet.cssRules]).flatMap((rule) => rule instanceof CSSMediaRule ? [...rule.cssRules] : [rule])
    .filter((rule) => rule instanceof CSSPageRule).map((rule) => [(rule as CSSPageRule).selectorText, (rule as CSSPageRule).style.margin]));
  expect(margins).toEqual([["receipt", "0px"]]);
  await page.setViewportSize({ width: 302, height: 900 }); // 80 mm.
  await page.emulateMedia({ media: "print" });
  const slip = page.locator(".counter-receipt");
  expect(await slip.evaluate((element) => getComputedStyle(element).page)).toBe("receipt");
  // The print heads of these rolls reach 72 mm: 4 mm stay free on each side.
  const box = await slip.locator("ul").boundingBox();
  expect(box!.x).toBeGreaterThanOrEqual(15);
  expect(box!.x + box!.width).toBeLessThanOrEqual(287.5);
  await page.screenshot({ path: test.info().outputPath("receipt.png"), fullPage: true });
  await page.pdf({ path: test.info().outputPath("receipt.pdf"), width: "80mm", height: "200mm" });
});
