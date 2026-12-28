import { expect, test as base, type Page } from "@playwright/test";
import { expectDrawn } from "./model-drawn";

// vite preview sends the policy of the Caddyfile, see vite.config.ts.
const test = base.extend<{ refused: string[] }>({
  refused: [async ({ page }, use) => {
    const refused: string[] = [];
    const note = (text: string) => { if (/content security policy/i.test(text)) refused.push(text); };
    page.on("console", (message) => note(message.text()));
    // Refused WebAssembly is thrown, not logged.
    page.on("pageerror", (error) => note(error.message));
    await use(refused);
    expect(refused).toEqual([]);
  }, { auto: true }],
});

async function visit(page: Page, path: string) {
  await page.goto(path);
  await expect(page.getByRole("heading", { level: 1 }).first()).toBeVisible();
  await page.waitForLoadState("networkidle");
}

test("the shop runs under the content policy", async ({ page }) => {
  const sent = (await page.request.get("/")).headers();
  expect(sent["permissions-policy"]).toBe("camera=(), microphone=(self), geolocation=(), payment=()");
  expect(sent["cross-origin-opener-policy"]).toBe("same-origin-allow-popups");
  for (const path of ["/", "/bikes", "/gear/fizik-kudo-mips", "/fit", "/stores", "/journal", "/workshop"]) await visit(page, path);

  await page.route("**/sirrus.jpg", (route) => route.fulfill({ path: "e2e/sirrus.jpg" }));
  await page.route("**/sirrus.glb", (route) => route.fulfill({ path: "e2e/sirrus.glb", contentType: "model/gltf-binary" }));
  await page.route("**/api/bikes/specialized-sirrus-x-2-0?*", async (route) => {
    const response = await route.fetch();
    const bike = await response.json();
    const media = { id: 1, version: "v1", glb_path: "/sirrus.glb", poster_path: "/sirrus.jpg", angle_paths: [], reference_size: null };
    await route.fulfill({ response, json: { ...bike, media, variants: bike.variants.map((variant: object) => ({ ...variant, media })) } });
  });
  await visit(page, "/bikes/specialized-sirrus-x-2-0");
  await page.getByRole("button", { name: "Mở mô hình 3D" }).click();
  await expect(page.getByRole("button", { name: "Xoay 45°" })).toBeVisible({ timeout: 12_000 });
  await expectDrawn(page.locator(".model"));

  await visit(page, "/bench");
  await page.getByRole("button", { name: "Mở 3D" }).click();
  await expect(page.getByRole("button", { name: "Xoay xe 30°" })).toBeVisible({ timeout: 12_000 });

  await visit(page, "/assistant");
  expect(await page.evaluate(async () => (await fetch("/api/chat/stream", { method: "POST", headers: { "content-type": "application/json" }, body: "{}" })).status)).toBe(422);
});

test("sign-in, checkout and the workspace run under the content policy", async ({ page }) => {
  await visit(page, "/account/login");
  await visit(page, "/gear/wahoo-rpm-cadence-sensor");
  await page.getByRole("button", { name: "Thêm vào giỏ (không lắp đặt)" }).click();
  await expect(page.getByText("Đã thêm vào giỏ hàng.")).toBeVisible();
  await visit(page, "/checkout");

  // What Stripe.js needs on this page: its script, its frames and its API.
  const stripe = ["https://js.stripe.com/", "https://b.js.stripe.com/", "https://hooks.stripe.com/", "https://checkout.stripe.com/", "https://api.stripe.com/"];
  for (const origin of stripe) {
    await page.route(`${origin}**`, (route) => route.fulfill({ headers: { "access-control-allow-origin": "*" }, contentType: route.request().resourceType() === "script" ? "text/javascript" : "text/html", body: "" }));
  }
  await page.evaluate(async ([script, inner, hooks, checkout, api]) => {
    const add = (name: "script" | "iframe", src: string) => new Promise((done, fail) => {
      const element = Object.assign(document.createElement(name), { src, onload: done, onerror: fail });
      document.body.append(element);
    });
    await add("script", script);
    for (const frame of [script, inner, hooks, checkout]) await add("iframe", frame);
    await fetch(api);
  }, stripe);

  await visit(page, "/admin");
  await page.getByLabel("Email").fill("delivery-admin@example.test");
  await page.getByLabel("Mật khẩu").fill("aftercare-fixture");
  await page.getByRole("button", { name: "Đăng nhập" }).click();
  await expect(page).toHaveURL(/\/admin\/orders$/);
  for (const path of ["/admin/revenue", "/admin/products", "/admin/products/giant-escape-disc-2/photos"]) await visit(page, path);
});

test("the content policy refuses other sites, inline scripts and frames", async ({ page, refused }) => {
  await page.route("https://other.example/**", (route) => route.fulfill({ headers: { "access-control-allow-origin": "*" }, body: "" }));
  await page.goto("/");
  await page.evaluate(async () => {
    await fetch("https://other.example/").catch(() => {});
    const script = Object.assign(document.createElement("script"), { textContent: "window.injected = true" });
    const frame = Object.assign(document.createElement("iframe"), { src: "https://other.example/" });
    const image = Object.assign(document.createElement("img"), { src: "https://other.example/a.png" });
    document.body.append(script, frame, image);
  });
  expect(await page.evaluate(() => "injected" in window)).toBe(false);
  await expect.poll(() => ["connect-src", "script-src", "frame-src", "img-src"].filter((rule) => !refused.some((text) => text.includes(rule)))).toEqual([]);
  refused.length = 0;
});
