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
    await expect(toggle).toHaveAttribute(state, "false");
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

test("opening the phone menu does not refocus a later keyboard choice", async ({ page, isMobile }) => {
  test.skip(!isMobile, "the sound menu item is only on phones");
  await page.emulateMedia({ colorScheme: "dark", reducedMotion: "reduce" });
  await page.goto("/faq");
  await expect(page.locator(".phone-sound")).toBeAttached();
  const menu = page.getByRole("menu");
  const sound = page.getByRole("menuitemcheckbox", { name: "Âm thanh" });
  const initiallyFocused = await page.getByRole("button", { name: "Mở menu" }).evaluate(async (trigger: HTMLButtonElement) => {
    const popup = trigger.popoverTargetElement!;
    const opened = new Promise((resolve) => popup.addEventListener("toggle", resolve, { once: true }));
    trigger.click();
    const first = document.activeElement?.textContent;
    // Navigate in the opening task, before the browser delivers its deferred toggle event.
    popup.dispatchEvent(new KeyboardEvent("keydown", { key: "End", bubbles: true }));
    document.activeElement?.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowUp", bubbles: true }));
    await opened;
    return first;
  });
  await expect(sound).toBeFocused();
  expect(initiallyFocused).toBe(await menu.getByRole("menuitem", { name: "Xe đạp" }).textContent());
  await page.keyboard.press("Space");
  await expect(sound).toHaveAttribute("aria-checked", "true");
});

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

for (const [role, email, colorScheme, locale, label, bird] of [
  ["staff", "aftercare-staff@example.test", "light", "en", "Sound", "Chat with Tori"],
  ["admin", "delivery-admin@example.test", "dark", "vi", "Âm thanh", "Trò chuyện với Tori"],
] as const) {
  test(`signing in as ${role} silences sound in the same tab`, async ({ page, isMobile }) => {
    await page.emulateMedia({ colorScheme, reducedMotion: "no-preference" });
    await page.addInitScript((language) => {
      localStorage.setItem("tori-locale", language);
      localStorage.setItem("tori-sound", "on");
    }, locale);
    await page.route("**/api/chat/capabilities", (route) => route.fulfill({ json: { shop_tools: false } }));
    const cues = await watchCues(page);
    await page.goto("/account/login");
    const chat = page.getByRole("button", { name: bird, exact: true });
    const menu = page.getByRole("button", { name: locale === "vi" ? "Mở menu" : "Open menu" });
    const toggle = page.getByRole(isMobile ? "menuitemcheckbox" : "button", { name: label, exact: true });
    if (isMobile) await menu.click();
    await expect(toggle).toHaveAttribute(isMobile ? "aria-checked" : "aria-pressed", "true");
    if (isMobile) await page.keyboard.press("Escape");
    await chat.focus();
    await page.keyboard.press("Enter");
    await expect(page.getByRole("dialog")).toBeVisible();
    await expect.poll(cues).toBe(1);
    await page.keyboard.press("Escape");
    const form = page.locator("main form");
    await form.getByLabel(locale === "vi" ? "Địa chỉ email" : "Email address", { exact: true }).fill(email);
    const password = form.getByLabel(locale === "vi" ? "Mật khẩu" : "Password", { exact: true });
    await password.fill("aftercare-fixture");
    let resume = () => {};
    const held = new Promise<void>((resolve) => { resume = resolve; });
    // Keep the storefront mounted while the successful sign-in rechecks sound.
    await page.route("**/api/me", async (route) => { await held; await route.continue(); });
    const recheck = page.waitForResponse((response) => response.url().endsWith("/api/me/notices"));
    try {
      await password.press("Enter");
      const response = await recheck;
      expect(response.ok()).toBe(true);
      expect(await response.headerValue("X-Tori-Shop-Sound")).toBeNull();
      expect(await response.json()).toBeNull();
      await expect(page).toHaveURL(/\/account\/login$/);
      if (isMobile) await menu.click();
      await expect(toggle).toHaveCount(0);
      if (isMobile) await page.keyboard.press("Escape");
      await chat.press("Enter");
      await expect(page.getByRole("dialog")).toBeVisible();
      expect(await cues()).toBe(1);
    } finally {
      resume();
    }
    await expect(page).toHaveURL(/\/admin(?:\/|$)/);
  });
}

test("a 503 silences the shop and focus checks permission again", async ({ page, isMobile }) => {
  await page.emulateMedia({ reducedMotion: "no-preference" });
  const notices = "**/api/me/notices";
  await page.route(notices, (route) => route.fulfill({ json: null, headers: { "X-Tori-Shop-Sound": "on" } }));
  await page.route("**/api/chat/capabilities", (route) => route.fulfill({ json: { shop_tools: false } }));
  const cues = await watchCues(page);
  await page.goto("/faq");
  const state = isMobile ? "aria-checked" : "aria-pressed";
  const toggle = page.getByRole(isMobile ? "menuitemcheckbox" : "button", { name: "Âm thanh", exact: true });
  const menu = page.getByRole("button", { name: "Mở menu" });
  const chat = page.getByRole("button", { name: "Trò chuyện với Tori", exact: true });
  const openMenu = async () => { if (isMobile) await menu.click(); };
  const closeMenu = async () => { if (isMobile) await page.keyboard.press("Escape"); };
  await openMenu();
  await expect(toggle).toHaveAttribute(state, "true");
  await closeMenu();
  await chat.press("Enter");
  await expect.poll(cues).toBe(1);
  await page.keyboard.press("Escape");

  await page.route(notices, (route) => route.fulfill({ status: 503 }), { times: 1 });
  const failure = page.waitForResponse((response) => response.url().endsWith("/api/me/notices") && response.status() === 503);
  await page.getByRole("contentinfo").getByRole("link", { name: "Điều khoản", exact: true }).click();
  await failure;
  await openMenu();
  await expect(toggle).toHaveCount(0);
  await closeMenu();
  await chat.press("Enter");
  await expect(page.getByRole("dialog")).toBeVisible();
  expect(await cues()).toBe(1);
  await page.keyboard.press("Escape");

  const retry = page.waitForResponse((response) => response.url().endsWith("/api/me/notices") && response.ok());
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await retry;
  await openMenu();
  await expect(toggle).toHaveAttribute(state, "true");
  await closeMenu();
  await chat.press("Enter");
  await expect.poll(cues).toBe(2);
});

test("arrows skip the hidden sound control at 900 px", async ({ page, isMobile }) => {
  test.skip(isMobile, "the intermediate header is tested on the desktop viewport");
  await page.setViewportSize({ width: 900, height: 900 });
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/faq");
  await expect(page.getByRole("button", { name: "Âm thanh", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Mở menu" }).press("Enter");
  const menu = page.getByRole("menu");
  const account = menu.getByRole("menuitem", { name: "Tài khoản" });
  const close = menu.getByRole("menuitem", { name: "Đóng" });
  await expect(menu.getByRole("menuitem", { name: "Xe đạp" })).toBeFocused();
  await page.keyboard.press("End");
  await expect(close).toBeFocused();
  await page.keyboard.press("ArrowUp");
  await expect(account).toBeFocused();
  await page.keyboard.press("ArrowDown");
  await expect(close).toBeFocused();
});
