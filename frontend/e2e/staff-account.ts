import type { Page } from "@playwright/test";

export async function openStaffAccount(page: Page) {
  const bar = page.locator(".desk-bar");
  await bar.getByRole("button", { name: /^(Tài khoản|Account|Mở menu|Open menu)$/ }).click();
}
