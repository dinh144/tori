import type { Page } from "@playwright/test";

/** Language and theme stand in the shop header from 1024 px, in its menu below that. */
async function inPreferences(page: Page, change: () => Promise<unknown>) {
  const menu = page.viewportSize()!.width < 1024;
  if (menu) await page.getByRole("button", { name: /^(Mở menu|Open menu)$/ }).click();
  await change();
  if (menu) await page.keyboard.press("Escape");
}

export const setDark = (page: Page, dark: boolean) => inPreferences(page, () => page.getByRole("switch", { name: /^(Giao diện tối|Dark theme)$/ }).setChecked(dark));

export const setLanguage = (page: Page, locale: "vi" | "en") => inPreferences(page, () => page.getByRole("combobox", { name: /^(Ngôn ngữ|Language)$/ }).selectOption(locale));
