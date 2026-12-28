import { expect, test, type Page } from "@playwright/test";
// @ts-expect-error The project has no Node types.
import { brotliCompressSync } from "node:zlib";

// One browser is enough: both sizes get the same code.
test.skip(({ isMobile }) => !isMobile, "bytes are counted once, on the phone");

const order = "e0af9251-d199-4575-b2ca-59a20ae39ab2";
const staff = { email: "staff@example.test", role: "staff" };

async function signedIn(page: Page) {
  await page.route("**/api/me", (route) => route.fulfill({ json: staff }));
  await page.route("**/api/admin/**", (route) => route.fulfill({ json: [] }));
}

async function ordered(page: Page) {
  await page.route(`**/api/orders/${order}`, (route) => route.fulfill({ json: {
    id: order, state: "kept", revision: 1, currency: "VND", total_minor: 850000, fee_minor: 0, discount_minor: 0,
    appointment: null, pickup_store_id: null, pickup_earliest_at: null, can_book: false, workshop_management: false,
    lines: [], units: [], shipments: [], transfers: [], refunds: [], workshop: [],
    aftercare: { cancel_pickup: false, cancel_shipment_ids: [], return_units: [], return_claims: [] },
  } }));
  await page.route("**/api/**/warranty", (route) => route.fulfill({ json: [] }));
}

// Kilobytes after Brotli, as Caddy sends them, a few above today's size. A page over its number carries code it did not
// carry before: load that code where it is used, or raise the number in the same change and say why.
const budgets: [path: string, script: number, prepare?: (page: Page) => Promise<void>][] = [
  ["/", 340],
  ["/bikes", 295],
  ["/bikes/specialized-sirrus-x-2-0", 484],
  ["/checkout", 361],
  // The notification bell of the header: 1 KB over 339.
  [`/orders/${order}`, 340, ordered],
  ["/admin/orders", 420, signedIn],
];
const styles = 56;

for (const [path, script, prepare] of budgets) test(`${path} loads at most ${script} KB of script and ${styles} KB of styles`, async ({ page }) => {
  await prepare?.(page);
  const loaded = new Map<string, Promise<number>>();
  page.on("response", (response) => {
    const { pathname } = new URL(response.url());
    if (!/\.(js|css)$/.test(pathname)) return;
    const size = response.body().then((body) => brotliCompressSync(body).length);
    size.catch(() => {}); // A file that arrives after the count may still be unread when the test ends.
    loaded.set(pathname, size);
  });
  await page.goto(path);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  if (path.includes("sirrus")) await expect.poll(() => [...loaded.keys()].some((name) => name.includes("/model-scene-"))).toBe(true);
  await page.waitForLoadState("networkidle");
  const files = await Promise.all([...loaded].map(async ([name, size]) => ({ name, size: await size })));
  const sum = (type: string) => Math.ceil(files.filter(({ name }) => name.endsWith(type)).reduce((total, { size }) => total + size, 0) / 1024);
  const list = files.sort((a, b) => b.size - a.size).slice(0, 12).map(({ name, size }) => `${name} ${Math.ceil(size / 1024)}`).join("\n");
  if (path.includes("sirrus")) expect(files.filter(({ name }) => /\/assets\/(?:favourites|notices)-.*\.js$/.test(name))).toEqual([]);
  expect(sum(".js"), list).toBeLessThanOrEqual(script);
  expect(sum(".css"), list).toBeLessThanOrEqual(styles);
});

for (const [path, prepare] of [["/"], ["/bikes"], ["/riding-gear"], ["/checkout"], [`/orders/${order}`, ordered], ["/admin/orders", signedIn]] as [string, ((page: Page) => Promise<void>)?][])
  test(`${path} asks for nothing twice`, async ({ page }) => {
    await prepare?.(page);
    const asked: string[] = [];
    page.on("request", (request) => { const { pathname, search } = new URL(request.url()); if (pathname.startsWith("/api/")) asked.push(pathname + search); });
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await page.waitForLoadState("networkidle");
    expect(asked.length).toBeGreaterThan(0);
    expect(asked.filter((address, index) => asked.indexOf(address) !== index)).toEqual([]);
    // The list already holds the sizes; only the bike in 3D is read in full.
    if (path === "/") expect(asked.filter((address) => address.startsWith("/api/bikes/"))).toHaveLength(1);
  });

for (const [path, answer, file, prepare] of [
  ["/checkout", "/api/cart", "checkout"], [`/orders/${order}`, `/api/orders/${order}`, "customer-order", ordered], ["/admin/orders", "/api/me", "admin", signedIn],
] as [string, string, string, ((page: Page) => Promise<void>)?][])
  test(`${path} asks for its code and its first answer while the application still loads`, async ({ page }) => {
    await prepare?.(page);
    let release = () => {};
    const held = new Promise<void>((resolve) => { release = resolve; });
    await page.route(/\/assets\/index-[^/]+\.js$/, async (route) => { await held; await route.continue(); });
    const early = Promise.all([
      page.waitForRequest((request) => new URL(request.url()).pathname === answer),
      page.waitForRequest((request) => new URL(request.url()).pathname.startsWith(`/assets/${file}-`)),
    ]);
    const opened = page.goto(path);
    await early.finally(release);
    await opened;
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  });
