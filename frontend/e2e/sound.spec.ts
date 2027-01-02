import { expect, test } from "@playwright/test";
import { watchCues } from "./sound";

for (const [colorScheme, locale, label, bird] of [
  ["light", "en", "Sound", "Chat with Tori"],
  ["dark", "vi", "Âm thanh", "Trò chuyện với Tori"],
] as const) {
  test(`the sound control remembers the keyboard choice in ${colorScheme}`, async ({ page, viewport, isMobile }) => {
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    await page.addInitScript((language) => localStorage.setItem("tori-locale", language), locale);
    await page.route("**/api/chat/capabilities", (route) => route.fulfill({ json: { shop_tools: false } }));
    const cues = await watchCues(page);
    await page.goto("/faq");
    const menu = page.getByRole("button", { name: locale === "vi" ? "Mở menu" : "Open menu" });
    const toggle = page.getByRole(isMobile ? "menuitemcheckbox" : "button", { name: label, exact: true });
    const state = isMobile ? "aria-checked" : "aria-pressed";
    const openMenu = async () => {
      if (!isMobile) return;
      await menu.focus();
      await page.keyboard.press("Enter");
    };
    const closeMenu = async () => { if (isMobile) await page.keyboard.press("Escape"); };
    const chat = page.getByRole("button", { name: bird, exact: true });
    await openMenu();
    await expect(toggle).toBeVisible();
    await expect(toggle).toHaveAttribute(state, "false");
    const box = (await toggle.boundingBox())!;
    expect(Math.min(box.width, box.height)).toBeGreaterThanOrEqual(44);
    await closeMenu();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(viewport!.width);

    await chat.click();
    expect(await cues()).toBe(0);
    await page.keyboard.press("Escape");
    await expect(chat).toBeVisible();
    await openMenu();
    await toggle.focus();
    await page.keyboard.press("Space");
    await expect(toggle).toHaveAttribute(state, "true");
    await page.reload();
    await openMenu();
    await expect(toggle).toHaveAttribute(state, "true");
    await closeMenu();
    expect(await cues()).toBe(0);
    await chat.focus();
    await page.keyboard.press("Enter");
    await expect.poll(cues).toBe(1);

    await page.keyboard.press("Escape");
    await expect(chat).toBeVisible();
    await openMenu();
    await toggle.focus();
    await page.keyboard.press("Space");
    await page.reload();
    await openMenu();
    await expect(toggle).toHaveAttribute(state, "false");
    await closeMenu();
    await chat.click();
    expect(await cues()).toBe(0);

    await page.goto("/admin");
    await expect(toggle).toHaveCount(0);
    await page.keyboard.press("Tab");
    expect(await cues()).toBe(0);
  });
}

test("a refused cart edit stays silent and the confirmed add plays once", async ({ page, isMobile }) => {
  await page.emulateMedia({ reducedMotion: "no-preference" });
  const cues = await watchCues(page);
  await page.route("**/api/cart/lines/*", (route) => route.fulfill({
    status: 401, json: { detail: { code: "customer_session_required" } },
  }), { times: 1 });
  await page.goto("/gear/fizik-kudo-mips");
  if (isMobile) await page.getByRole("button", { name: "Mở menu" }).click();
  await expect(page.getByRole(isMobile ? "menuitemcheckbox" : "button", { name: "Âm thanh", exact: true }))
    .toHaveAttribute(isMobile ? "aria-checked" : "aria-pressed", "true");
  if (isMobile) await page.keyboard.press("Escape");
  expect(await cues()).toBe(0);
  const add = page.getByRole("button", { name: "Thêm vào giỏ (không lắp đặt)" });
  await add.click();
  await expect(page.getByRole("alert")).toBeVisible();
  expect(await cues()).toBe(0);
  await add.click();
  await expect(page.getByText("Đã thêm vào giỏ hàng.")).toBeVisible();
  await expect.poll(cues).toBe(1);
});

for (const [role, colorScheme, locale, label, bird] of [
  ["staff", "light", "en", "Sound", "Chat with Tori"],
  ["admin", "dark", "vi", "Âm thanh", "Trò chuyện với Tori"],
] as const) {
  test(`a signed-in ${role} stays silent when opening chat on the storefront`, async ({ page, isMobile }) => {
    await page.emulateMedia({ colorScheme, reducedMotion: "no-preference" });
    await page.addInitScript((language) => {
      localStorage.setItem("tori-locale", language);
      localStorage.setItem("tori-sound", "on");
    }, locale);
    await page.route("**/api/me/notices", (route) => route.fulfill({ json: null }));
    await page.route("**/api/chat/capabilities", (route) => route.fulfill({ json: { shop_tools: false } }));
    const cues = await watchCues(page);
    await page.goto("/faq");
    const chat = page.getByRole("button", { name: bird, exact: true });
    await chat.focus();
    await page.keyboard.press("Enter");
    await expect(page.getByRole("dialog")).toBeVisible();
    expect(await cues()).toBe(0);
    await page.keyboard.press("Escape");
    if (isMobile) await page.getByRole("button", { name: locale === "vi" ? "Mở menu" : "Open menu" }).click();
    await expect(page.getByRole(isMobile ? "menuitemcheckbox" : "button", { name: label, exact: true })).toHaveCount(0);
  });
}
