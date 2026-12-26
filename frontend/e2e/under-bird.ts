import type { Page } from "@playwright/test";

/** What the visitor cannot press because the chat button of the corner lies on it. */
export const underBird = (page: Page) => page.locator(".chat-open").evaluate((bird) => {
  const seen = (one: Element) => one.checkVisibility({ visibilityProperty: true, opacityProperty: true });
  const at = bird.getBoundingClientRect();
  return seen(bird) ? [...document.querySelectorAll("a, button, input, select, textarea, summary, [role=button], [role=combobox]")].filter((other) => {
    const box = other.getBoundingClientRect();
    return other !== bird && seen(other) && box.left < at.right && box.right > at.left && box.top < at.bottom && box.bottom > at.top;
  }).map((other) => other.textContent) : [];
});

/** On the page as it stands now, and at its end. */
export async function underBirdToTheEnd(page: Page) {
  const now = await underBird(page);
  await page.evaluate(() => scrollTo({ top: document.documentElement.scrollHeight, behavior: "instant" }));
  const end = await underBird(page);
  await page.evaluate(() => scrollTo({ top: 0, behavior: "instant" }));
  return [...now, ...end];
}
