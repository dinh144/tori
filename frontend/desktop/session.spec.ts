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

async function start(page: Page, respond: (path: string, method: string) => unknown, sent = true) {
  await page.exposeFunction("counterReply", respond);
  await page.addInitScript(({ email, cart }) => {
    const bridge = window as unknown as {
      __TAURI__: object;
      counterReply(path: string, method: string): Promise<{ status: number; body: unknown } | "connection">;
    };
    bridge.__TAURI__ = { core: { invoke: async (_command: string, { path, method }: { path: string; method: string }) => {
      const result = await bridge.counterReply(path, method);
      if (result === "connection") throw result;
      return result;
    } } };
    localStorage.setItem(`tori-counter ${email} 1`, JSON.stringify(cart));
  }, { email: first.email, cart: { key: order, lines: sent ? [] : [item], codes: [], sent } });
  await page.goto("/");
  await page.getByRole("button", { name: "English" }).click();
}

async function signIn(page: Page) {
  await page.getByLabel("Email").fill(next.email);
  await page.getByLabel("Password").fill("counter-test");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
}

test("retry and authentication cannot overlap", async ({ page }) => {
  const retry = Promise.withResolvers<ReturnType<typeof reply>>();
  const logout = Promise.withResolvers<ReturnType<typeof reply>>();
  const login = Promise.withResolvers<ReturnType<typeof reply>>();
  let reads = 0;
  await start(page, (path) => {
    if (path === "/me") return ++reads === 1 ? reply(first) : retry.promise;
    if (path === "/logout") return logout.promise;
    if (path === "/auth/login") return login.promise;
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
  retry.resolve(reply(first));
  await signOut.click();
  await offline();
  await expect(reconnect).toBeDisabled();
  logout.resolve(reply(null, 204));
  await expect(page.getByRole("heading", { name: "Sign in to the counter" })).toBeVisible();
  await signIn(page);
  await offline();
  await expect(reconnect).toBeDisabled();
  login.resolve(reply(next));
  await expect(page.getByRole("heading", { name: "Counter sales" })).toBeVisible();
  expect(reads).toBe(2);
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

for (const store of [1, 2]) test(`a clerk at store ${store} does not inherit a receipt after login`, async ({ page }) => {
  let currentStore = 1;
  let receiptReads = 0;
  await start(page, (path) => {
    if (path === "/me") return reply(first);
    if (path === "/logout") return reply(null, 204);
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

test("Retry leaves an unconfirmed sale for Check without replaying payment", async ({ page }) => {
  const salePath = "/admin/counter/1/sales";
  const mutations: string[] = [];
  await start(page, (path, method) => {
    if (method !== "GET") mutations.push(path);
    if (path === "/me") return reply(first);
    if (path === stores) return reply([{ id: 1 }]);
    if (path.startsWith("/admin/till/")) return reply({ shift, past: [] });
    if (path.startsWith("/admin/counter/1/quote?")) return reply({ total_minor: 100, units: { TEST: 100 } });
    if (path === salePath) return reply(null, 503);
    if (path === `${salePath}/${order}`) return reply(sale);
    throw new Error(`Unexpected request: ${path}`);
  }, false);
  await page.getByRole("button", { name: "Exact cash" }).click();
  await page.getByRole("button", { name: "Take payment" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Cash received" }).click();
  const check = page.getByRole("button", { name: "Check", exact: true });
  await expect(check).toBeVisible();
  await page.getByRole("button", { name: "Retry connection" }).click();
  await expect(page.getByRole("button", { name: "Sign out" })).toBeEnabled();
  await expect(check).toBeVisible();
  await check.click();
  await expect(page.getByRole("heading", { name: "Sale recorded" })).toBeVisible();
  expect(mutations).toEqual([salePath]);
});
