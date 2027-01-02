import { expect, test } from "@playwright/test";

const bikePath = "/bikes/giant-escape-disc-2";
const sku = "TORI-GIANT-ESCAPE-DISC-2-4";

for (const theme of ["light", "dark"] as const) {
  test(`copying by keyboard keeps the bike variant and strips personal data in ${theme} mode`, async ({ page }) => {
    const vi = theme === "light";
    await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
    await page.addInitScript((locale) => {
      localStorage.setItem("tori-locale", locale);
      Object.defineProperty(navigator, "share", { value: undefined });
      Object.defineProperty(navigator, "clipboard", {
        value: { writeText: async (url: string) => { document.body.dataset.copiedUrl = url; } },
      });
    }, vi ? "vi" : "en");

    await page.goto(`${bikePath}?sku=${sku}&email=buyer%40example.test&token=private#private`);
    await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
    await expect(page.getByRole("radio", { name: "Dried Matcha", exact: true })).toBeChecked();
    const share = page.getByRole("button", { name: vi ? "Chia sẻ" : "Share", exact: true });
    await share.focus();
    await share.press("Enter");
    const copied = page.getByRole("status").filter({ hasText: vi ? "Đã sao chép liên kết." : "Link copied." });
    await expect(copied).toBeVisible();
    await expect(share).toBeFocused();
    const expected = new URL(`${bikePath}?sku=${sku}`, page.url()).href;
    await expect(page.locator("body")).toHaveAttribute("data-copied-url", expected);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);

    const finish = page.getByRole("radio", { name: "Asphalt Green", exact: true });
    await finish.focus();
    await finish.press("Space");
    await expect(finish).toBeChecked();
    await expect(copied).toHaveCount(0);
    await expect(page.locator("body")).toHaveAttribute("data-copied-url", expected);
    await share.press("Enter");
    const updated = new URL(`${bikePath}?sku=TORI-GIANT-ESCAPE-DISC-2-3`, page.url()).href;
    await expect(page.locator("body")).toHaveAttribute("data-copied-url", updated);
    await expect(copied).toBeVisible();

    await page.goto(expected);
    await expect(page.getByRole("radio", { name: "Dried Matcha", exact: true })).toBeChecked();
    await expect(page.getByRole("radio", { name: /^M(?:,|$)/ })).toBeChecked();
  });
}

test("native share uses a public gear link and leaves the clipboard untouched on success or cancellation", async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(navigator, "share", {
      value: async ({ url }: ShareData) => {
        document.body.dataset.sharedUrl = url;
        if (document.body.dataset.cancelShare) throw new DOMException("Cancelled", "AbortError");
      },
    });
    Object.defineProperty(navigator, "canShare", { value: () => true });
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText: async () => { document.body.dataset.copied = "true"; } },
    });
  });

  const path = "/gear/camelbak-podium-620";
  await page.goto(`${path}?sku=private&token=private#private`);
  const share = page.getByRole("button", { name: "Chia sẻ", exact: true });
  await share.click();
  await expect(page.locator("body")).toHaveAttribute("data-shared-url", new URL(path, page.url()).href);
  await expect(page.locator("body")).not.toHaveAttribute("data-copied", "true");
  await page.evaluate(() => {
    document.body.dataset.cancelShare = "true";
    delete document.body.dataset.sharedUrl;
  });
  await share.click();
  await expect(page.locator("body")).toHaveAttribute("data-shared-url", new URL(path, page.url()).href);
  await expect(page.locator("body")).not.toHaveAttribute("data-copied", "true");
  await expect(page.getByText("Đã sao chép liên kết.", { exact: true })).toHaveCount(0);
});

test("a denied clipboard request gives visible feedback without claiming a copy", async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(navigator, "share", { value: undefined });
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText: async () => { throw new DOMException("Denied", "NotAllowedError"); } },
    });
  });

  await page.goto(bikePath);
  await page.getByRole("button", { name: "Chia sẻ", exact: true }).click();
  await expect(page.getByRole("status").filter({ hasText: "Không thể sao chép liên kết." })).toBeVisible();
  await expect(page.getByText("Đã sao chép liên kết.", { exact: true })).toHaveCount(0);
});
