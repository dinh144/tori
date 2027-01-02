import { expect, test, type Page } from "@playwright/test";

const first = { email: "first@example.test", role: "staff" };
const next = { email: "next@example.test", role: "staff" };
const order = "e0af9251-d199-4575-b2ca-59a20ae39ab2";
const receipt = `/admin/orders/${order}/receipt`;
const stores = "/admin/desk-stores";
const till = "/admin/till/1?v=0";
const shift = { id: order, opened_at: "2026-12-28T09:00:00Z", opened_by: first.email, opening_vnd: 0 };
const sale = { order_id: order, total_minor: 100, received_minor: 100, change_minor: 0 };
const reply = (body: unknown, status = 200) => ({ status, body });
const item = { sku: "TEST", name_vi: "Item", name_en: "Item", options: {}, unit_vnd: 100, available: 1, quantity: 1 };

async function start(page: Page, respond: (path: string, method: string, body: string | null) => unknown, sent = true) {
  await page.exposeFunction("counterReply", respond);
  await page.addInitScript(({ email, cart }) => {
    const bridge = window as unknown as {
      __TAURI__: object;
      counterReply(path: string, method: string, body: string | null): Promise<{ status: number; body: unknown } | "connection">;
    };
    bridge.__TAURI__ = { core: { invoke: async (_command: string, { path, method, body }: { path: string; method: string; body: string | null }) => {
      const result = await bridge.counterReply(path, method, body);
      if (result === "connection") throw result;
      return result;
    } } };
    if (!sessionStorage.getItem("counter-test-seeded")) {
      localStorage.setItem(`tori-counter ${email} 1`, JSON.stringify(cart));
      sessionStorage.setItem("counter-test-seeded", "1");
    }
  }, { email: first.email, cart: { key: order, lines: sent ? [] : [item], codes: [], sent } });
  await page.goto("/");
  await page.getByRole("button", { name: "English" }).click();
}

async function signIn(page: Page) {
  await page.getByLabel("Email").fill(next.email);
  await page.getByLabel("Password").fill("counter-test");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
}

test("installer sign-in fits both themes and viewport sizes with keyboard and reduced motion", async ({ page }) => {
  await start(page, (path) => {
    if (path === "/me") return reply(null, 401);
    throw new Error(`Unexpected request: ${path}`);
  });
  const email = page.getByLabel("Email");
  const password = page.getByLabel("Password");
  const submit = page.getByRole("button", { name: "Sign in", exact: true });
  for (const viewport of [{ width: 390, height: 844 }, { width: 1440, height: 900 }]) {
    await page.setViewportSize(viewport);
    for (const colorScheme of ["light", "dark"] as const) {
      await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
      const theme = page.getByRole("button", { name: colorScheme === "dark" ? "Light theme" : "Dark theme" });
      await expect(theme).toBeVisible();
      const heading = page.getByRole("heading", { name: "Sign in to the counter" });
      await expect(heading).toBeVisible();
      await expect(heading).toHaveCSS("font-family", /Manrope Variable/);
      await expect(email).toHaveCSS("font-family", /Be Vietnam Pro/);
      await expect(submit).toHaveCSS("background-color", colorScheme === "dark" ? "rgb(213, 230, 125)" : "rgb(80, 89, 27)");
      await expect(page.locator(".wordmark svg")).toBeVisible();
      const panel = (await page.locator(".counter-desktop-signin").boundingBox())!;
      expect(Math.abs(panel.x + panel.width / 2 - viewport.width / 2)).toBeLessThan(1);
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(viewport.width);
      await theme.focus();
      for (const field of [email, password, submit]) {
        await page.keyboard.press("Tab");
        await expect(field).toBeFocused();
      }
      await page.screenshot({ path: test.info().outputPath(`sign-in-${viewport.width}-${colorScheme}.png`) });
    }
  }
});

test("a delayed /me cannot overlap sign-out, and a refused login does not restore the desk", async ({ page }) => {
  const retry = Promise.withResolvers<ReturnType<typeof reply>>();
  const logout = Promise.withResolvers<ReturnType<typeof reply>>();
  const login = Promise.withResolvers<ReturnType<typeof reply>>();
  let reads = 0;
  let logouts = 0;
  let logins = 0;
  await start(page, (path) => {
    if (path === "/me") return ++reads === 1 ? reply(first) : retry.promise;
    if (path === "/logout") { logouts++; return logout.promise; }
    if (path === "/auth/login") return ++logins === 1 ? reply(null, 401) : login.promise;
    if (path === stores) return reply([]);
    throw new Error(`Unexpected request: ${path}`);
  });
  const offline = () => page.evaluate(() => { window.dispatchEvent(new Event("counter-offline")); });
  const signOut = page.getByRole("button", { name: "Sign out" });
  const reconnect = page.getByRole("button", { name: "Retry connection" });
  await expect(signOut).toBeEnabled();
  await offline();
  await reconnect.click();
  await expect.poll(() => reads).toBe(2);
  await expect(signOut).toBeDisabled({ timeout: 1_000 });
  expect(logouts).toBe(0);
  retry.resolve(reply(first));
  await signOut.click();
  await offline();
  await expect(reconnect).toBeDisabled();
  logout.resolve(reply(null, 204));
  await expect(page.getByRole("heading", { name: "Sign in to the counter" })).toBeVisible();
  await signIn(page);
  await expect(page.getByRole("alert")).toHaveText("The email or password is incorrect.");
  await expect(page.getByRole("heading", { name: "Counter sales" })).toHaveCount(0);
  await signIn(page);
  await offline();
  await expect(reconnect).toBeDisabled();
  login.resolve(reply(next));
  await expect(page.getByRole("heading", { name: "Counter sales" })).toBeVisible();
  expect(reads).toBe(2);
});

test("password refusal distinguishes credentials, rate limits, network and server failures", async ({ page }) => {
  let outcome: ReturnType<typeof reply> | "connection" = "connection";
  const paths: string[] = [];
  await start(page, (path) => {
    paths.push(path);
    if (path === "/me") return reply(null, 401);
    if (path === "/auth/login") return outcome;
    throw new Error(`Unexpected request: ${path}`);
  });
  for (const [response, en, vi] of [
    ["connection", "Could not reach the shop. Check your connection and try again.", "Không kết nối được với cửa hàng. Kiểm tra mạng rồi thử lại."],
    [reply(null, 503), "The shop server encountered an error. Try again later.", "Máy chủ gặp lỗi. Hãy thử lại sau."],
    [reply(null, 401), "The email or password is incorrect.", "Email hoặc mật khẩu không đúng."],
    [reply(null, 429), "Too many sign-in attempts. Wait a while and try again.", "Bạn đã thử quá nhiều lần. Hãy đợi rồi thử lại."],
  ] as const) {
    outcome = response;
    await signIn(page);
    await expect(page.getByRole("alert")).toHaveText(en);
    await expect(page.getByLabel("Password")).toHaveValue("");
    await page.getByRole("button", { name: "Tiếng Việt" }).click();
    await expect(page.getByRole("alert")).toHaveText(vi);
    await page.getByRole("button", { name: "English" }).click();
  }
  expect(paths).toEqual(["/me", ...Array(4).fill("/auth/login")]);
});

test("the two-step challenge refuses a bad code before opening the counter", async ({ page }) => {
  let attempts = 0;
  const paths: string[] = [];
  await start(page, (path, method, body) => {
    paths.push(path);
    if (path === "/me") return reply(null, 401);
    if (path === "/auth/login") return reply({ two_step_required: true }, 202);
    if (path === "/auth/two-step") {
      expect(method).toBe("POST");
      expect(JSON.parse(body!)).toEqual({ code: ++attempts === 1 ? "000000" : "123456" });
      return attempts === 1 ? reply({ detail: { code: "two_step_invalid" } }, 400) : reply(next);
    }
    if (path === stores) return reply([]);
    throw new Error(`Unexpected request: ${path}`);
  });
  await signIn(page);
  const code = page.getByLabel("Verification or recovery code");
  await expect(code).toBeFocused();
  await code.fill("000000");
  await code.press("Enter");
  await expect(page.getByRole("alert")).toHaveText("That code is invalid or has already been used. Try a new code.");
  await expect(code).toHaveValue("");
  expect(paths).toEqual(["/me", "/auth/login", "/auth/two-step"]);
  await page.getByRole("button", { name: "Tiếng Việt" }).click();
  const vietnameseCode = page.getByLabel("Mã xác minh hoặc mã khôi phục");
  await vietnameseCode.fill("123456");
  await vietnameseCode.press("Enter");
  await expect(page.getByRole("heading", { name: "Bán tại quầy" })).toBeVisible();
  await expect.poll(() => paths).toEqual(["/me", "/auth/login", "/auth/two-step", "/auth/two-step", stores]);
});

test("leaving two-step sign-in sends sign-out and ignores a lost connection", async ({ page }) => {
  const logout = Promise.withResolvers<"connection">();
  const sent: string[] = [];
  await start(page, (path, method) => {
    if (path === "/me") return reply(null, 401);
    if (path === "/auth/login") return reply({ two_step_required: true }, 202);
    if (path === "/logout") {
      sent.push(method);
      return logout.promise;
    }
    throw new Error(`Unexpected request: ${path}`);
  });
  try {
    await signIn(page);
    await page.getByRole("button", { name: "Back to sign-in" }).press("Enter");
    const form = page.getByRole("heading", { name: "Sign in to the counter" });
    await expect(form).toBeVisible();
    await expect.poll(() => sent).toEqual(["POST"]);
    logout.resolve("connection");
    await expect(form).toBeVisible();
  } finally {
    logout.resolve("connection");
  }
});

test("the counter accepts the previous profile response and waits for two-step verification", async ({ page }) => {
  const previousProfile = { email: next.email, role: "staff" };
  let logins = 0;
  let checks = 0;
  await start(page, (path) => {
    if (path === "/me") return reply(null, 401);
    if (path === "/auth/login") return ++logins === 1 ? reply(previousProfile) : reply({ two_step_required: true }, 202);
    if (path === "/logout") return reply(null, 204);
    if (path === "/auth/two-step") return ++checks === 1 ? reply({ detail: { code: "two_step_invalid" } }, 400) : reply(previousProfile);
    if (path === stores) return reply([]);
    throw new Error(`Unexpected request: ${path}`);
  });
  const desk = page.getByRole("heading", { name: "Counter sales" });
  await signIn(page);
  await expect(desk).toBeVisible();
  await page.getByRole("button", { name: "Sign out" }).click();
  await signIn(page);
  const code = page.getByLabel("Verification or recovery code");
  await expect(code).toBeFocused();
  await code.fill("111111");
  await page.getByRole("button", { name: "Verify" }).press("Enter");
  await expect(page.getByRole("alert")).toHaveText(/invalid or has already been used/);
  await expect(desk).toHaveCount(0);
  await code.fill("222222");
  await page.getByRole("button", { name: "Verify" }).press("Enter");
  await expect(desk).toBeVisible();
});

for (const store of [1, 2]) test(`a clerk at store ${store} does not inherit a receipt after login`, async ({ page }) => {
  const logout = Promise.withResolvers<ReturnType<typeof reply>>();
  let currentStore = 1;
  let receiptReads = 0;
  await start(page, (path) => {
    if (path === "/me") return reply(first);
    if (path === "/logout") return logout.promise;
    if (path === "/auth/login") { currentStore = store; return reply(next); }
    if (path === stores) return reply([{ id: currentStore }]);
    if (path.startsWith("/admin/till/")) return reply({ shift, past: [] });
    if (path === `/admin/counter/1/sales/${order}`) return reply(sale);
    if (path === receipt) {
      receiptReads++;
      return reply({ ...sale, sold_at: shift.opened_at, lines: [] });
    }
    throw new Error(`Unexpected request: ${path}`);
  });
  await page.getByRole("button", { name: "Check", exact: true }).click();
  await page.getByRole("link", { name: "Print receipt" }).click();
  await expect(page.getByRole("heading", { name: "Sales receipt" })).toBeVisible();
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("heading", { name: "Sales receipt" })).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Sign in to the counter" })).toHaveCount(0);
  logout.resolve(reply(null, 204));
  await signIn(page);
  await expect(page.getByRole("heading", { name: "Counter sales", exact: true })).toBeVisible({ timeout: 1_000 });
  expect(receiptReads).toBe(1);
});

for (const body of [{ detail: { code: "unavailable" } }, null]) {
  for (const failedPath of [stores, till, receipt]) test(`Retry reloads ${failedPath} after a ${body ? "JSON" : "non-JSON"} 503 without posting`, async ({ page }) => {
    const methods: string[] = [];
    let failed = false;
    await start(page, (path, method) => {
      methods.push(method);
      if (path === failedPath && !failed) { failed = true; return reply(body, 503); }
      if (path === "/me") return reply(first);
      if (path === stores) return reply([{ id: 1 }]);
      if (path.startsWith("/admin/till/")) return reply({ shift, past: [] });
      if (path === `/admin/counter/1/sales/${order}`) return reply(sale);
      if (path === receipt) return reply({ ...sale, sold_at: shift.opened_at, lines: [] });
      throw new Error(`Unexpected request: ${path}`);
    });
    if (failedPath === receipt) {
      await page.getByRole("button", { name: "Check", exact: true }).click();
      await page.getByRole("link", { name: "Print receipt" }).click();
    }
    await page.getByRole("button", { name: "Retry connection" }).click({ timeout: 1_000 });
    if (failedPath === receipt) await expect(page.getByRole("heading", { name: "Sales receipt" })).toBeVisible();
    else await expect(page.getByRole("button", { name: "Check", exact: true })).toBeVisible();
    expect(methods.every((method) => method === "GET")).toBe(true);
  });
}

for (const recorded of [true, false]) test(`Retry does not replay a 503 payment (${recorded ? "recorded" : "not recorded"})`, async ({ page }) => {
  const salePath = "/admin/counter/1/sales";
  const mutations: string[] = [];
  await start(page, (path, method) => {
    if (method !== "GET") mutations.push(path);
    if (path === "/me") return reply(first);
    if (path === stores) return reply([{ id: 1 }]);
    if (path.startsWith("/admin/till/")) return reply({ shift, past: [] });
    if (path.startsWith("/admin/counter/1/quote?")) return reply({ total_minor: 100, units: { TEST: 100 } });
    if (path === salePath) return reply(null, 503);
    if (path === `${salePath}/${order}`) return recorded ? reply(sale) : reply({ detail: { code: "sale_not_found" } }, 404);
    throw new Error(`Unexpected request: ${path}`);
  }, false);
  await page.getByRole("button", { name: "Exact cash" }).click();
  await page.getByText("Customer contact (optional)").press("Enter");
  await page.getByLabel("Email", { exact: true }).fill("first-customer@example.test");
  const pay = async () => {
    await page.getByRole("button", { name: "Take payment" }).press("Enter");
    await page.getByRole("alertdialog").getByRole("button", { name: "Cash received" }).press("Enter");
  };
  await page.evaluate(() => {
    const write = Storage.prototype.setItem;
    Storage.prototype.setItem = function (key, value) {
      if (key.startsWith("tori-counter ")) throw new DOMException("Storage unavailable", "QuotaExceededError");
      write.call(this, key, value);
    };
  });
  await pay();
  await expect(page.getByRole("alert").filter({ hasText: "Cannot save this sale on this device" }).first()).toBeVisible();
  expect(mutations).toEqual([]);
  await page.reload();
  await page.getByRole("button", { name: "English" }).click();
  await page.getByRole("button", { name: "Exact cash" }).click();
  await page.getByText("Customer contact (optional)").press("Enter");
  await expect(page.getByLabel("Email", { exact: true })).toHaveValue("");
  await page.getByLabel("Email", { exact: true }).fill("first-customer@example.test");
  await pay();
  const check = page.getByRole("button", { name: "Check", exact: true });
  await expect(check).toBeVisible();
  await expect(page.getByLabel("Email", { exact: true })).toHaveCount(0);
  const saved = await page.evaluate((email) => localStorage.getItem(`tori-counter ${email} 1`), first.email);
  expect(JSON.parse(saved ?? "null")).toMatchObject({ key: order, sent: true });
  expect(saved).not.toContain("first-customer@example.test");
  await page.getByRole("button", { name: "Retry connection" }).click();
  await expect(page.getByRole("button", { name: "Sign out" })).toBeEnabled();
  await page.reload();
  await page.getByRole("button", { name: "English" }).click();
  await expect(check).toBeVisible();
  await check.click();
  if (recorded) await expect(page.getByRole("heading", { name: "Sale recorded" })).toBeVisible();
  else {
    await expect(page.getByText(/The last sale was not recorded/).first()).toBeVisible();
    await page.getByText("Customer contact (optional)").press("Enter");
    await expect(page.getByLabel("Email", { exact: true })).toHaveValue("");
    await expect(page.getByRole("button", { name: "Take payment" })).toBeDisabled();
  }
  expect(mutations).toEqual([salePath]);
});

test("the counter walk shows sale, receipt, network error and shift in both languages and themes", async ({ page }) => {
  let offline = false;
  const mutations: string[] = [];
  const closePath = `/admin/till/1/${order}/close`;
  const salePath = "/admin/counter/1/sales";
  const currentShift = { ...shift, opening_vnd: 200_000, expected_vnd: 200_100, takings: { counter: 100 } };
  const closedShift = { ...currentShift, closed_at: shift.opened_at, closed_by: first.email, counted_vnd: 200_100, difference_vnd: 0 };
  await start(page, (path, method) => {
    if (method === "POST") mutations.push(path);
    if (path === "/me") return reply(first);
    if (path === stores) return reply([{ id: 1 }]);
    if (path.startsWith("/admin/till/1?")) return reply({ shift: currentShift, past: [] });
    if (path === closePath) return reply({ shift: null, past: [closedShift] });
    if (path.startsWith("/admin/counter/1/quote?")) return reply({ total_minor: 100, units: { TEST: 100 } });
    if (path.startsWith("/admin/counter/1/items?")) return offline ? "connection" : reply([]);
    if (path === salePath) return reply(sale);
    if (path === receipt) return reply({ ...sale, store_name_vi: "Tori Quận 1", store_name_en: "Tori District 1", sold_at: shift.opened_at, lines: [{ name: "Cảm biến Wahoo RPM", sku: item.sku, options: {}, quantity: 1, unit_minor: 100 }] });
    throw new Error(`Unexpected request: ${path}`);
  }, false);

  async function capture(screen: string) {
    for (const [width, height, firstLanguage] of [[390, 844, "vi"], [1024, 768, "vi"], [1440, 900, "en"]] as const) {
      await page.setViewportSize({ width, height });
      for (const colorScheme of ["light", "dark"] as const) {
        const language = colorScheme === "light" ? firstLanguage : firstLanguage === "vi" ? "en" : "vi";
        await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
        const toggle = page.getByRole("button", { name: language === "vi" ? "Tiếng Việt" : "English", exact: true });
        if (await toggle.isVisible()) await toggle.click();
        await expect(page.locator("html")).toHaveAttribute("lang", language);
        await expect(page.locator("html")).toHaveAttribute("data-theme", colorScheme);
        expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
        if (screen === "network-error") {
          await expect(page.getByRole("region", { name: language === "vi" ? "Tìm hàng" : "Find items" }).getByRole("alert"))
            .toContainText(language === "vi" ? "Chưa tìm được “Wahoo”." : "Could not look up “Wahoo”.");
        }
        if (screen === "receipt") {
          const slip = (await page.locator(".counter-receipt").boundingBox())!;
          const actions = (await page.locator(".counter-receipt-actions").boundingBox())!;
          expect(Math.abs(slip.x + slip.width / 2 - width / 2)).toBeLessThan(1);
          expect(actions.x).toBe(slip.x);
        }
        await page.screenshot({ path: test.info().outputPath(`${screen}-${width}-${colorScheme}-${language}.png`), fullPage: true });
      }
    }
    const english = page.getByRole("button", { name: "English", exact: true });
    if (await english.isVisible()) await english.click();
  }

  const search = page.getByRole("searchbox");
  await expect(search).toBeVisible();
  await page.keyboard.press("Control+k");
  await expect(search).toBeFocused();
  await capture("sale");
  await page.getByRole("button", { name: "Exact cash" }).click();
  await page.getByRole("button", { name: "Take payment" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Cash received" }).click();
  await page.getByRole("link", { name: "Print receipt" }).click();
  await expect(page.getByRole("heading", { name: "Sales receipt" })).toBeVisible();
  await capture("receipt");
  await page.getByRole("link", { name: "Counter sales" }).click();

  offline = true;
  await search.fill("Wahoo");
  await search.press("Enter");
  const retry = page.getByRole("button", { name: "Retry connection" });
  await expect(retry).toBeVisible();
  await capture("network-error");
  offline = false;
  await retry.click();
  await expect(retry).toHaveCount(0);

  const close = page.getByRole("button", { name: "Close shift" });
  await expect(close).toBeDisabled();
  await page.getByLabel("Cash counted (₫)").fill("200100");
  await close.click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Close shift" }).click();
  await expect(page.getByRole("heading", { name: "Closed shifts" })).toBeFocused();
  await capture("shift");
  expect(mutations).toEqual([salePath, closePath]);
});
