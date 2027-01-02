import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

for (const locale of ["vi", "en"] as const) test(`the customer turns the assistant's memory on, saves, empties and deletes it, in ${locale}`, async ({ page, baseURL }, info) => {
  const vi = locale === "vi";
  await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
  await page.emulateMedia({ reducedMotion: "reduce", colorScheme: vi ? "light" : "dark" });
  const login = await page.request.post("/api/auth/login", { headers: { origin: baseURL! }, data: { email: `reviewer-${info.project.name}@example.test`, password: "aftercare-fixture" } });
  expect(login.status(), await login.text()).toBe(200);
  // Both languages use one account: start from off.
  await page.request.put("/api/me/assistant", { headers: { origin: baseURL! }, data: { on: false } });
  await page.goto("/account");
  const preferences = page.getByText(vi ? "Tùy chọn cá nhân" : "Personal preferences", { exact: true });
  await preferences.press("Enter");
  const memory = page.getByRole("region", { name: vi ? "Trợ lý" : "Assistant", exact: true });
  const choice = memory.getByRole("switch", { name: vi ? "Trợ lý nhớ chiều cao và ngân sách của bạn" : "The assistant remembers your height and budget" });
  await expect(choice).not.toBeChecked();
  await expect(memory.getByRole("textbox")).toHaveCount(0);
  await choice.press("Space");
  const height = memory.getByRole("textbox", { name: vi ? /^Chiều cao/ : /^Height/ });
  const budget = memory.getByRole("textbox", { name: vi ? /^Ngân sách/ : /^Budget/ });
  await expect(height).toHaveValue("");
  const save = memory.getByRole("button", { name: vi ? "Lưu" : "Save" });
  await height.fill("17");
  await budget.fill("abc");
  await save.click();
  await expect(memory.getByRole("alert")).toHaveCount(2);
  // The error is not part of the name of the field.
  await expect(memory.getByRole("textbox", { name: vi ? "Chiều cao (cm), có thể để trống" : "Height (cm), optional", exact: true })).toHaveCount(1);
  await memory.screenshot({ path: info.outputPath(`memory-wrong-${locale}.png`) });
  await height.fill("1m72");
  await budget.fill("15tr");
  await budget.press("Enter");
  await expect(memory.getByRole("status")).toHaveText(vi ? "Đã lưu." : "Saved.");
  await page.reload();
  await preferences.press("Enter");
  await expect(height).toHaveValue("172");
  await expect(budget).toHaveValue(vi ? "15.000.000" : "15,000,000");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  expect((await new AxeBuilder({ page }).include("[aria-labelledby=memory-title]").analyze()).violations).toEqual([]);
  await memory.screenshot({ path: info.outputPath(`memory-${locale}.png`) });
  await budget.fill("");
  await save.click();
  await expect(memory.getByRole("status")).toBeVisible();

  // An ended session keeps what was typed and leads to sign-in.
  await page.route("**/api/me/assistant", (route) => route.request().method() === "PUT" ? route.fulfill({ status: 401, json: { detail: { code: "customer_session_required" } } }) : route.fallback());
  await height.fill("180");
  await save.click();
  await expect(memory.getByRole("alert").getByRole("link")).toHaveAttribute("href", "/account/login");
  await expect(height).toHaveValue("180");
  await page.unroute("**/api/me/assistant");

  await choice.press("Space");
  await expect(choice).not.toBeChecked();
  await expect(memory.getByRole("textbox")).toHaveCount(0);
  expect(await (await page.request.get("/api/me/assistant")).json()).toEqual({ on: false, height_cm: null, budget_vnd: null });
});
