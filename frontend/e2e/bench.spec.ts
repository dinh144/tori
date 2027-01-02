import { expect, test, type Page } from "@playwright/test";
import { painted } from "./painted";
test.use({ launchOptions: { args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"] } });

const mount = (page: Page, name: string) => page.locator(".bench-controls").getByRole("button", { name, exact: true });
const openExplanation = (page: Page) => page.locator(".bench-explain summary").click();

async function changeLanguage(page: Page, language: string) {
  const menu = page.locator("#phone-menu-trigger");
  const compact = await menu.isVisible();
  if (compact) await menu.click();
  await page.getByRole("combobox", { name: /^(Ngôn ngữ|Language)$/ }).selectOption(language);
  if (compact) await page.getByRole("menuitem", { name: /^(Đóng|Close)$/ }).click();
}

const benchPath = "**/api/bench/trek-fx-2-gen-4";
const blackRack = "TORI-JETT-ALLOY-REAR-RACK-1";
const silverRack = "TORI-JETT-ALLOY-REAR-RACK-2";
const rack = {
  slug: "jett-alloy-rear-rack",
  sku: blackRack,
  name: "Jett Alloy Rear Rack",
  finish: "Black",
  price_vnd: 499_000,
  poster_path: null,
  place: "rack",
  visible: true,
  fit: { result: "fits_by_specification", reason: "specifications_match", host_spec: null, attachment_spec: null },
};

for (const colorScheme of ["light", "dark"] as const) {
  test.describe(colorScheme, () => {
    test.use({ colorScheme });

    test("updates the shop summary, riding tip and rounded price with the selection", async ({ page }) => {
      await page.emulateMedia({ reducedMotion: "reduce" });
      await page.route(`${benchPath}?*`, (route) => route.fulfill({ json: [rack] }));
      await page.route("**/api/bikes?*", (route) => route.fulfill({
        json: [{
          slug: "trek-fx-2-gen-4", name: "Trek FX 2 Gen 4", from_price_vnd: 19_900_000,
          usd_rate: { source: "Test", effective_on: "2026-12-25", vnd_per_usd: "26000" },
        }],
      }));
      await page.route(`${benchPath}/explanation`, async (route) => {
        const body = route.request().postDataJSON() as { items: unknown[]; locale: "vi" | "en" };
        const hasItems = body.items.length > 0;
        if (hasItems) expect(body.items).toEqual([{ slug: rack.slug, sku: blackRack }]);
        const vi = body.locale === "vi";
        const price = hasItems ? "20,399,000" : "19,900,000";
        const weight = hasItems ? "12.49" : "11.81";
        await route.fulfill({
          json: {
            text: vi
              ? `Tổng giá bộ xe là ${price.replaceAll(",", ".")} ₫. Tổng cân nặng khoảng ${weight.replace(".", ",")} kg.`
              : `Total build price is ${price} VND. Total weight is about ${weight} kg.`,
            tip: hasItems
              ? (vi
                ? "Baga sau tiện để chở túi đồ khi đạp xe đi làm."
                : "A rear rack is useful for carrying a bag on the ride to work.")
              : null,
            source: hasItems ? "model" : "fallback",
            answered: hasItems,
            summary: {
              bike_slug: "trek-fx-2-gen-4",
              bike_name: "Trek FX 2 Gen 4",
              bike_price_vnd: 19_900_000,
              bike_price_varies: false,
              bike_weight_grams: 11_810,
              bike_weight_note: null,
              total_price_vnd: hasItems ? 20_399_000 : 19_900_000,
              total_weight_grams: hasItems ? 12_490 : 11_810,
              known_weight_grams: null,
              weight_approximate: true,
              missing_price_items: [],
              missing_weight_items: [],
              fit_status: hasItems ? "check_at_store" : "no_items",
              items: hasItems ? [{
                slug: rack.slug, name: rack.name, price_vnd: rack.price_vnd, weight_grams: 680,
                in_stock: true, weight_note: null, fit: rack.fit,
              }] : [],
            },
          },
        });
      });
      await page.goto("/bench");
      const rackButton = page.getByRole("button", { name: /^Jett Alloy Rear Rack/ });
      await openExplanation(page);
      const explain = page.getByTestId("bench-explain-button");
      const explanation = page.getByTestId("bench-explanation");
      const prose = explanation.locator(":scope > p").first();
      const facts = explanation.locator("dd");
      const tip = page.getByTestId("bench-explanation-tip");
      const total = page.getByTestId("bench-total");

      await rackButton.press("Enter");
      await explain.press("Enter");
      await expect(explanation).toContainText("Tóm tắt từ dữ liệu cửa hàng");
      await expect(prose).toContainText("20.399.000 ₫");
      await expect(prose).toContainText("12,49 kg");
      await expect(tip).toContainText("Gợi ý từ cửa hàng");
      await expect(tip).toContainText("Baga sau tiện để chở túi đồ");

      await changeLanguage(page, "en");
      await expect(rackButton).toHaveAttribute("aria-pressed", "true");
      await explain.press("Enter");
      await expect(explanation).toContainText("Summary from shop records");
      await expect(prose).toContainText("20,399,000 VND");
      await expect(prose).toContainText("12.49 kg");
      await expect(total).toHaveText("$784.57");
      await expect(page.getByTestId("bench-subtotal")).toHaveText("$19.19");
      await expect(facts.nth(0)).toHaveText("$784.57");
      await expect(facts.nth(1)).toContainText("12.49 kg");
      await expect(tip).toContainText("Shop riding tip");
      await expect(tip).toContainText("A rear rack is useful");

      await rackButton.press("Enter");
      await explain.press("Enter");
      await expect(prose).toContainText("19,900,000 VND");
      await expect(prose).toContainText("11.81 kg");
      await expect(total).toHaveText("$765.38");
      await expect(facts.nth(0)).toHaveText("$765.38");
      await expect(facts.nth(1)).toContainText("11.81 kg");
      await expect(tip).toHaveCount(0);
      await page.route("**/api/bikes?*", (route) => route.fulfill({ status: 503 }));
      await page.reload({ waitUntil: "commit" });
      await openExplanation(page);
      await changeLanguage(page, "vi");
      await rackButton.press("Enter");
      await explain.press("Enter");
      await expect(prose).toContainText("20.399.000 ₫");
      await expect(total).toHaveText("Chưa biết");
      await changeLanguage(page, "en");
      await expect(total).toHaveText("Unknown");
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
    });

    test("requires a refresh and reselection when a language change shows a replacement SKU", async ({ page }) => {
      await page.emulateMedia({ reducedMotion: "reduce" });
      let soldOut = false;
      const submitted: string[] = [];
      await page.route(`${benchPath}?*`, (route) => route.fulfill({
        json: [soldOut ? { ...rack, sku: silverRack, finish: "Silver" } : rack],
      }));
      await page.route(`${benchPath}/explanation`, (route) => {
        const { items } = route.request().postDataJSON() as { items: { sku: string }[] };
        submitted.push(...items.map(({ sku }) => sku));
        soldOut = true;
        return route.fulfill({ status: 409 });
      });
      await page.goto("/bench");
      const rackButton = page.getByRole("button", { name: /^Jett Alloy Rear Rack · Đen/ });
      await openExplanation(page);
      const explain = page.getByTestId("bench-explain-button");
      await rackButton.press("Enter");
      await explain.press("Enter");
      await expect(explain).toHaveText("Tải lại bàn lắp ráp");
      await expect(page.getByRole("alert").filter({ hasText: "không còn khả dụng" })).toBeVisible();
      await expect(page.getByRole("button", { name: "Thêm phụ kiện vào giỏ" })).toBeDisabled();

      await changeLanguage(page, "en");
      const silver = page.getByRole("button", { name: /^Jett Alloy Rear Rack · Silver/ });
      const buy = page.getByRole("button", { name: "Add accessories to cart", exact: true });
      await expect(silver).not.toHaveAttribute("aria-pressed");
      await expect(page.getByRole("alert").filter({ hasText: "no longer available" })).toBeVisible();
      await expect(buy).toBeDisabled();
      await expect(page.getByTestId("bench-subtotal")).toHaveText(/0/);

      await explain.press("Enter");
      await expect(explain).toHaveText("Explain this build");
      await expect(silver).toHaveAttribute("aria-pressed", "false");
      await expect(buy).toBeDisabled();
      expect(submitted).toEqual([blackRack]);
      await silver.press("Enter");
      await expect(buy).toBeEnabled();
      await explain.press("Enter");
      await expect(explain).toHaveText("Refresh Ride Bench");
      expect(submitted).toEqual([blackRack, silverRack]);
    });

    test("announces a failed refresh only after it fails and allows retry", async ({ page }) => {
      await page.emulateMedia({ reducedMotion: "reduce" });
      let failRefresh = false;
      let release = () => {};
      const pending = new Promise<void>((resolve) => { release = resolve; });
      await page.route(`${benchPath}?*`, async (route) => {
        if (failRefresh) {
          failRefresh = false;
          await pending;
          return route.fulfill({ status: 503 });
        }
        return route.fulfill({ json: [rack] });
      });
      await page.route(`${benchPath}/explanation`, (route) => route.fulfill({ status: 409 }));
      await page.goto("/bench");
      const rackButton = page.getByRole("button", { name: /^Jett Alloy Rear Rack/ });
      await openExplanation(page);
      const explain = page.getByTestId("bench-explain-button");
      const loadError = page.getByRole("alert").filter({ hasText: "Chưa tải được phụ kiện" });
      await rackButton.press("Enter");
      await explain.press("Enter");
      await expect(explain).toHaveText("Tải lại bàn lắp ráp");
      failRefresh = true;
      await explain.press("Enter");
      try {
        await expect(loadError).toHaveCount(0);
        await expect(explain).toHaveAttribute("aria-busy", "true");
        await expect(explain).toBeDisabled();
      } finally {
        release();
      }
      await expect(loadError).toBeVisible();
      await expect(explain).toBeEnabled();

      await explain.press("Enter");
      await expect(explain).toHaveText("Giải thích xe vừa ráp");
      await expect(loadError).toHaveCount(0);
      await expect(rackButton).toHaveAttribute("aria-pressed", "false");
    });

    test("checks catalogue items against the chosen bike and adds them to the cart", async ({ page, isMobile }) => {
      await page.goto("/bench");
      await expect(page.getByRole("heading", { name: "Ráp thử phụ kiện" })).toBeVisible();
      if (isMobile) {
        expect((await page.locator(".site-header").boundingBox())?.height).toBeLessThanOrEqual(60);
        await expect(page.locator(".bench-canvas canvas")).toHaveCount(0);
      }
      await page.getByLabel("Xe của bạn").selectOption({ label: "Giant Escape Disc 2" });
      await expect(page.getByLabel("Xe của bạn")).toHaveValue("giant-escape-disc-2");
      const verdict = page.getByTestId("bench-verdict");
      const total = await page.getByTestId("bench-total").innerText();
      await mount(page, "Chắn bùn").focus();
      const fender = page.getByRole("button", { name: /^Giant Escape Fender Set/ });
      await fender.focus();
      await page.keyboard.press("Enter");
      await expect(fender).toHaveAttribute("aria-pressed", "true");
      await expect(verdict).toContainText("Hợp theo thông số, cần kiểm tra tại cửa hàng · Giant Escape Fender Set");
      await expect(page.getByTestId("bench-total")).not.toHaveText(total);
      await mount(page, "Chân chống").focus();
      await page.getByRole("button", { name: /^Jett Alloy Rear Kickstand/ }).click();
      await expect(verdict).toContainText("Hợp theo thông số, cần kiểm tra tại cửa hàng · Jett Alloy Rear Kickstand");
      // The rack is not stated on this frame, so its button is no toggle.
      await mount(page, "Baga sau").focus();
      const rack = page.getByRole("button", { name: /^Jett Alloy Rear Rack/ });
      await rack.click();
      await expect(verdict).toContainText("Chưa rõ");
      await expect(rack).not.toHaveAttribute("aria-pressed");
      await page.locator(".bench-parts summary").filter({ hasText: "Phanh" }).click();
      const pads = page.locator(".bench-parts").getByRole("button", { name: /^Jett Triple Compound 72 mm Rim Brake Pads/ });
      await pads.click();
      await expect(pads).not.toHaveAttribute("aria-pressed");
      await expect(verdict).toContainText("Không vừa");
      await page.getByRole("button", { name: "Thêm phụ kiện vào giỏ" }).click();
      await expect(page.getByRole("status").filter({ hasText: "Đã thêm vào giỏ hàng." })).toBeVisible();
      await page.goto("/cart");
      const lines = page.getByRole("listitem");
      await expect(lines.filter({ hasText: "Giant Escape Fender Set" })).toBeVisible();
      await expect(lines.filter({ hasText: /Jett Alloy Rear Kickstand/ })).toBeVisible();
      await expect(lines.filter({ hasText: "Rim Brake Pads" })).toHaveCount(0);
    });

    test("reports a partial cart add and does not double items on retry", async ({ page }) => {
      let puts = 0;
      await page.route("**/api/cart/lines/*", (route) => {
        if (route.request().method() !== "PUT") return route.continue();
        // The second item of the first attempt sells out in between.
        if (++puts === 2) return route.fulfill({ status: 409, json: { detail: { code: "stock_unavailable" } } });
        return route.continue();
      });
      await page.goto("/bench");
      await page.getByLabel("Xe của bạn").selectOption({ label: "Giant Escape Disc 2" });
      await mount(page, "Chắn bùn").focus();
      await page.getByRole("button", { name: /^Giant Escape Fender Set/ }).click();
      await mount(page, "Chân chống").focus();
      await page.getByRole("button", { name: /^Jett Alloy Rear Kickstand/ }).click();
      await page.getByRole("button", { name: "Thêm phụ kiện vào giỏ" }).click();
      await expect(page.getByRole("alert").filter({ hasText: "1/2 món đã có trong giỏ; các món còn lại chưa thêm được." })).toBeVisible();
      await expect(page.locator(".cart-trigger")).toHaveAccessibleName("Giỏ hàng (1)");
      await page.getByRole("button", { name: "Thêm phụ kiện vào giỏ" }).click();
      await expect(page.getByRole("status").filter({ hasText: "Đã thêm vào giỏ hàng." })).toBeVisible();
      // Only the missing item was sent again.
      expect(puts).toBe(3);
      await expect(page.locator(".cart-trigger")).toHaveAccessibleName("Giỏ hàng (2)");
    });

    for (const language of ["vi", "en"]) {
      test(`keeps the phone locale and menu inside the viewport in ${language}`, async ({ page, isMobile }) => {
        await page.goto("/bench");
        if (!isMobile) await expect(page.locator(".chat-open")).toBeVisible();
        await page.setViewportSize({ width: 360, height: 844 });
        await page.evaluate(() => document.fonts.ready);
        await changeLanguage(page, language);
        const menu = page.getByRole("button", { name: language === "vi" ? "Mở menu" : "Open menu" });
        for (let width = 360; width <= 430; width++) {
          await page.setViewportSize({ width, height: 844 });
          const box = await menu.boundingBox();
          expect(box, `menu at ${width}px`).not.toBeNull();
          expect(box!.x).toBeGreaterThanOrEqual(0);
          expect(box!.y).toBeGreaterThanOrEqual(0);
          expect(box!.x + box!.width).toBeLessThanOrEqual(width);
          expect(box!.y + box!.height).toBeLessThanOrEqual(60);
        }
        await expect(page.locator(".site-header .chat-open")).toBeVisible();
        await page.setViewportSize({ width: 360, height: 844 });
        await menu.click();
        const locale = page.getByRole("combobox", { name: language === "vi" ? "Ngôn ngữ" : "Language" });
        await expect(locale).toHaveValue(language);
        const touch = (await locale.boundingBox())!;
        expect(touch.width).toBeGreaterThanOrEqual(44);
        expect(touch.height).toBeGreaterThanOrEqual(44);
        // Ten pages and the close button.
        await expect(page.getByRole("menuitem")).toHaveCount(11);
        await expect(page.getByRole("menuitem").last()).toHaveText(language === "vi" ? "Đóng" : "Close");
        await expect(page.getByRole("menuitem", { name: language === "vi" ? "Tài khoản" : "Account" })).toHaveAttribute("href", "/account");
        const popup = await page.getByRole("menu").boundingBox();
        expect(popup!.x).toBeGreaterThanOrEqual(0);
        expect(popup!.x + popup!.width).toBeLessThanOrEqual(360);
        await page.keyboard.press("Escape");
      });
    }

    test("keeps the headline clear during live accessory reveals", async ({ page }) => {
      const models: string[] = [];
      page.on("request", (request) => {
        if (/\/(?:bench|models)\/[^/]+\.glb$/.test(request.url())) models.push(request.url());
      });
      let releaseFonts: () => void = () => {};
      const fontsReady = new Promise<void>((resolve) => { releaseFonts = resolve; });
      await page.route("**/manrope-*.woff2", async (route) => {
        await fontsReady;
        await route.continue();
      });
      try {
        await page.goto("/bench", { waitUntil: "domcontentloaded" });
        await expect(page.getByRole("heading", { name: "Ráp thử phụ kiện" })).toHaveCSS("opacity", "0");
      } finally {
        releaseFonts();
      }
      await expect(page.getByRole("heading", { name: "Ráp thử phụ kiện" })).toHaveCSS("opacity", "1");
      const open = page.getByRole("button", { name: "Mở 3D" });
      const rotate = page.getByRole("button", { name: "Xoay xe 30°" });
      await expect(open).toBeVisible();
      await expect(page.locator(".bench-canvas canvas")).toHaveCount(0);
      expect(models).toEqual([]);
      await open.click();
      await expect(rotate).toBeVisible({ timeout: 12_000 });
      await expect(page.locator('.bench-stage[data-mode="live"] .bench-canvas')).toHaveAttribute("data-opening", "false");
      for (const language of ["vi", "en"]) {
        await changeLanguage(page, language);
        await expect(page.locator("#bench-heading")).toHaveCSS("opacity", "1");
        const clearance = await page.evaluate(async () => {
          const heading = document.querySelector("#bench-heading")!;
          const points = Array.from(document.querySelectorAll<HTMLButtonElement>(".bench-point button"));
          const items = Array.from(document.querySelectorAll<HTMLButtonElement>(".bench-items button[aria-pressed]"));
          const minGap = () => {
            const bottom = heading.getBoundingClientRect().bottom;
            return Math.min(...points.map((point) => point.getBoundingClientRect().top - bottom));
          };
          let gap = minGap();
          for (const item of items) {
            item.click();
            await new Promise<void>((resolve) => {
              const start = performance.now();
              const frame = () => {
                gap = Math.min(gap, minGap());
                if (performance.now() - start < 1300) requestAnimationFrame(frame);
                else resolve();
              };
              requestAnimationFrame(frame);
            });
            item.click();
          }
          return gap;
        });
        expect(clearance, language).toBeGreaterThanOrEqual(8);
      }
    });

    test("preserves the bench with reduced motion and unavailable WebGL", async ({ page }) => {
      await page.emulateMedia({ reducedMotion: "reduce" });
      await page.addInitScript(() => {
        const getContext = HTMLCanvasElement.prototype.getContext;
        HTMLCanvasElement.prototype.getContext = function (type: string, ...args: unknown[]) {
          return type.startsWith("webgl") ? null : Reflect.apply(getContext, this, [type, ...args]);
        } as typeof getContext;
      });
      await page.goto("/bench");
      await expect(page.getByRole("img", { name: "Trek FX 2 Gen 4" })).toBeVisible();
      await expect(page.locator(".bench-canvas canvas")).toHaveCount(0);
      await page.getByRole("button", { name: "Mở 3D" }).click();
      await expect(page.getByText("Không mở được 3D. Bạn vẫn có thể chọn phụ kiện.")).toBeVisible();
      await page.getByRole("button", { name: "Đèn sau", exact: true }).click();
      await expect(page.locator("#bench-cue")).toContainText("Chưa có vị trí lắp để xem trên xe này.");
      await page.keyboard.press("Escape");
      await page.getByRole("button", { name: "Baga sau", exact: true }).click();
      await expect(page.getByTestId("bench-verdict")).toContainText("Hợp theo thông số");
      await expect(page.getByRole("img", { name: "Trek FX 2 Gen 4" })).toBeVisible();
      for (const language of ["vi", "en"]) {
        await changeLanguage(page, language);
        await expect(page.locator("#bench-heading")).toHaveCSS("opacity", "1");
        const gap = await page.evaluate(() => {
          const bottom = document.querySelector("#bench-heading")!.getBoundingClientRect().bottom;
          return Math.min(...Array.from(document.querySelectorAll(".bench-point button"),
            (point) => point.getBoundingClientRect().top - bottom));
        });
        expect(gap, language).toBeGreaterThanOrEqual(8);
      }
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(await page.evaluate(() => innerWidth));
    });
  });
}

test.describe("manual WebGL opening", () => {
  test.use({ deviceScaleFactor: 2, reducedMotion: "reduce" });

  for (const scenario of ["accepted hardware identity", "genuine software", "refused probe"] as const) {
    test(scenario, async ({ page }) => {
      await page.addInitScript((scenario) => {
        const getContext = HTMLCanvasElement.prototype.getContext;
        const canvases = new WeakMap<HTMLCanvasElement, number>();
        const attempts: object[] = [];
        Object.assign(window, { benchWebGLAttempts: attempts });
        let nextCanvas = 0;
        let probe: WebGL2RenderingContext | null = null;
        HTMLCanvasElement.prototype.getContext = function (type: string, options?: WebGLContextAttributes) {
          if (type !== "webgl2") return Reflect.apply(getContext, this, [type, options]);
          if (!canvases.has(this)) canvases.set(this, ++nextCanvas);
          const context = scenario === "refused probe" && options?.failIfMajorPerformanceCaveat
            ? null : Reflect.apply(getContext, this, [type, options]) as WebGL2RenderingContext | null;
          if (options?.failIfMajorPerformanceCaveat) probe = context;
          const debug = context?.getExtension("WEBGL_debug_renderer_info");
          const renderer = context?.getParameter(debug?.UNMASKED_RENDERER_WEBGL ?? context.RENDERER);
          if (scenario === "accepted hardware identity" && context && debug) {
            const getParameter = context.getParameter.bind(context);
            context.getParameter = (name) => name === debug.UNMASKED_RENDERER_WEBGL ? "Test hardware" : getParameter(name);
          }
          attempts.push({
            canvas: canvases.get(this), antialias: options?.antialias,
            caveat: options?.failIfMajorPerformanceCaveat, accepted: context !== null,
            renderer, probeLost: probe?.isContextLost() ?? null,
          });
          return context;
        } as typeof getContext;
      }, scenario);
      await page.goto("/bench");
      await page.getByRole("button", { name: "Mở 3D" }).click();
      await expect(page.getByRole("button", { name: "Xoay xe 30°" })).toBeVisible({ timeout: 12_000 });
      const result = await page.locator(".bench-canvas canvas").evaluate((canvas: HTMLCanvasElement) => {
        const attempts = Reflect.get(window, "benchWebGLAttempts").slice();
        const context = canvas.getContext("webgl2")!;
        return {
          attempts, antialias: context.getContextAttributes()?.antialias,
          samples: context.getParameter(context.SAMPLES),
          width: canvas.width, hostWidth: canvas.parentElement!.clientWidth,
        };
      });
      const hardware = scenario === "accepted hardware identity";
      expect(result.attempts).toHaveLength(hardware ? 1 : 2);
      expect(result.attempts[0]).toMatchObject({ canvas: 1, antialias: true, caveat: true });
      if (hardware) {
        expect(result.attempts[0].accepted).toBe(true);
      } else {
        const probeAccepted = result.attempts[0].accepted;
        if (scenario === "refused probe") expect(probeAccepted).toBe(false);
        if (probeAccepted) expect(result.attempts[0].renderer).toMatch(/SwiftShader/i);
        expect(result.attempts[1]).toMatchObject({
          canvas: 2, antialias: false, caveat: false, accepted: true, probeLost: probeAccepted ? true : null,
        });
        expect(result.attempts[1].renderer).toMatch(/SwiftShader/i);
      }
      expect(result.antialias).toBe(hardware);
      if (hardware) expect(result.samples).toBeGreaterThan(0);
      else expect(result.samples).toBe(0);
      expect(result.width).toBe(Math.floor(result.hostWidth * (hardware ? 1.5 : 1)));
    });
  }
});

test("a bench model that never arrives ends in a message beside the selected photo", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.clock.install();
  await page.route("**/models/trek-fx-2-gen-4.glb", () => {});
  const asked = page.waitForRequest("**/models/trek-fx-2-gen-4.glb");
  await page.goto("/bench");
  await page.getByRole("button", { name: "Mở 3D" }).click();
  await asked;
  await expect(page.getByText("Đang tải mô hình 3D…")).toBeVisible();
  await page.clock.fastForward(31_000);
  await expect(page.getByText("Không mở được 3D. Bạn vẫn có thể chọn phụ kiện.")).toBeVisible();
  await expect(page.getByRole("img", { name: "Trek FX 2 Gen 4" })).toBeVisible();
});

test("the bench gives its 3D memory back when the visitor leaves", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.addInitScript(() => {
    const contexts: WebGL2RenderingContext[] = Object.assign(window, { contexts: [] }).contexts;
    const getContext = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function (type: string, ...args: unknown[]) {
      const context = Reflect.apply(getContext, this, [type, ...args]);
      if (type === "webgl2" && context) contexts.push(context);
      return context;
    } as typeof getContext;
  });
  const live = () => page.evaluate(() => (Reflect.get(window, "contexts") as WebGL2RenderingContext[]).filter((context) => !context.isContextLost()).length);
  await page.goto("/bench");
  await page.getByRole("button", { name: "Mở 3D" }).click();
  await expect(page.getByRole("button", { name: "Xoay xe 30°" })).toBeVisible({ timeout: 12_000 });
  expect(await live()).toBeGreaterThan(0);
  await page.getByRole("link", { name: "Chọn cỡ xe" }).click();
  await expect(page).toHaveURL(/\/bikes\/trek-fx-2-gen-4$/);
  await expect.poll(live).toBe(0);
});

test("keeps the mount buttons available when the opening misses its next frame", async ({ page, isMobile }) => {
  test.skip(isMobile, "Phones start on the still without the opening animation");
  test.setTimeout(60_000);
  await page.addInitScript(() => {
    Object.defineProperty(window, "devicePixelRatio", { value: 0.5 });
    const getContext = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function (type: string, options?: WebGLContextAttributes) {
      if (type !== "webgl2" || !options?.failIfMajorPerformanceCaveat) {
        return Reflect.apply(getContext, this, [type, options]);
      }
      const context = Reflect.apply(getContext, this, [type, { ...options, antialias: false }]) as WebGL2RenderingContext | null;
      const renderer = context?.getExtension("WEBGL_debug_renderer_info");
      const getParameter = context?.getParameter.bind(context);
      if (context && renderer && getParameter) {
        context.getParameter = (name) => name === renderer.UNMASKED_RENDERER_WEBGL ? "Test hardware" : getParameter(name);
      }
      return context;
    } as typeof getContext;
    const setTimer = window.setTimeout.bind(window);
    window.setTimeout = (callback, delay, ...args) =>
      setTimer(callback, delay === 2450 ? 30_000 : delay, ...args);
    const requestFrame = window.requestAnimationFrame.bind(window);
    window.requestAnimationFrame = (callback) => requestFrame(function waitForOpening(timestamp) {
      if (document.querySelector('.bench-canvas[data-opening="true"]')) {
        Reflect.set(window, "benchTestOpeningFrameHeld", true);
        requestFrame(waitForOpening);
      } else callback(timestamp);
    });
  });
  await page.goto("/bench", { waitUntil: "domcontentloaded" });
  await expect(page.getByRole("button", { name: "Xoay xe 30°" })).toBeVisible({ timeout: 12_000 });
  const rack = page.getByRole("button", { name: "Baga sau", exact: true });
  await expect(rack).toBeVisible();
  await expect.poll(() => page.evaluate(() => Reflect.get(window, "benchTestOpeningFrameHeld"))).toBe(true);
  await rack.focus();
  await page.keyboard.press("Enter");
  await expect(rack).toHaveAttribute("aria-pressed", "true");
});

test("keeps the light opening headline at 3:1 in rendered frames", async ({ page, isMobile }, testInfo) => {
  test.skip(isMobile, "Phones start on the still without the opening animation");
  test.setTimeout(90_000);
  await page.emulateMedia({ colorScheme: "light" });
  // Keep the poster visible while the test controls the CSS timeline.
  await page.route("**/bench-scene-*.js", (route) => route.abort());
  await page.clock.install();
  await page.clock.pauseAt(Date.now() + 1000);
  await page.goto("/bench");
  const heading = page.locator("#bench-heading");
  // React holds a lazy page back with a timer, and the clock stands still.
  await expect.poll(async () => { await page.clock.runFor(100); return heading.count(); }).toBe(1);
  await expect(heading).toHaveAttribute("data-ready", "true");
  await expect(page.locator(".bench-stage")).toHaveAttribute("data-intro", "true");

  const bounds = (await heading.boundingBox())!;
  const clip = { x: 0, y: Math.floor(bounds.y), width: 1440, height: Math.ceil(bounds.height) + 1 };
  const screenshot = async () => (await page.screenshot({ clip })).toString("base64");
  const frames = [0, 250, 500, 750, 1000, 1250, 1287, 1288, 1300, 1350, 1400, 1500, 1600,
    1700, 1800, 1900, 2000, 2100, 2200, 2299, 2300];
  await painted(page);

  for (const time of frames) {
    await page.evaluate((time) => {
      for (const animation of document.querySelector(".bench-stage")!.getAnimations({ subtree: true })) {
        if (animation instanceof CSSAnimation && animation.animationName.startsWith("bench-")) {
          animation.pause();
          animation.currentTime = time;
        }
      }
    }, time);
    if ([0, 1287, 1288, 1800, 2100, 2300].includes(time)) {
      await page.screenshot({ path: testInfo.outputPath("opening-" + time + "ms.png") });
    }
    const foreground = await screenshot();
    await heading.evaluate((element) => { element.style.visibility = "hidden"; });
    const background = await screenshot();
    await heading.evaluate((element) => { element.style.removeProperty("visibility"); });

    const ratio = await page.evaluate(async ({ foreground, background, clip }) => {
      async function pixels(base64: string) {
        const image = new Image();
        image.src = "data:image/png;base64," + base64;
        await image.decode();
        const canvas = new OffscreenCanvas(clip.width, clip.height);
        const context = canvas.getContext("2d")!;
        context.drawImage(image, 0, 0);
        return context.getImageData(0, 0, clip.width, clip.height).data;
      }
      function luminance(pixels: Uint8ClampedArray, index: number) {
        const linear = (channel: number) => channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
        return 0.2126 * linear(pixels[index] / 255) + 0.7152 * linear(pixels[index + 1] / 255)
          + 0.0722 * linear(pixels[index + 2] / 255);
      }
      const [ink, stage] = await Promise.all([pixels(foreground), pixels(background)]);
      const color = new OffscreenCanvas(1, 1).getContext("2d")!;
      color.fillStyle = getComputedStyle(document.querySelector("#bench-heading")!).color;
      color.fillRect(0, 0, 1, 1);
      const glyph = color.getImageData(0, 0, 1, 1).data;
      let minimum = Number.POSITIVE_INFINITY;
      let samples = 0;
      for (let i = 0; i < ink.length; i += 4) {
        // Use solid glyph interiors and ignore unchanged pixels and antialiasing.
        if (ink[i] !== glyph[0] || ink[i + 1] !== glyph[1] || ink[i + 2] !== glyph[2]) continue;
        const text = luminance(ink, i);
        const backdrop = luminance(stage, i);
        if (text === backdrop) continue;
        samples++;
        minimum = Math.min(minimum, (Math.max(text, backdrop) + 0.05) / (Math.min(text, backdrop) + 0.05));
      }
      return samples > 100 ? minimum : 0;
    }, { foreground, background, clip });
    expect(ratio, "Rendered headline contrast at " + time + " ms").toBeGreaterThanOrEqual(3);
  }
});

for (const vi of [true, false]) test(`shows the chosen photo and no model in Data Saver (${vi ? "vi" : "en"})`, async ({ page }) => {
  await page.addInitScript((locale) => {
    localStorage.setItem("tori-locale", locale);
    Object.defineProperty(navigator, "connection", { value: { saveData: true } });
  }, vi ? "vi" : "en");
  const models: string[] = [];
  page.on("request", (request) => { if (request.url().endsWith(".glb")) models.push(request.url()); });
  await page.goto("/bench");
  const bikes = page.getByLabel(vi ? "Xe của bạn" : "Your bike");
  for (const [slug, name] of [["trek-fx-2-gen-4", /^Trek FX 2 Gen 4/], ["brompton-g-line-8-speed", /^Brompton G Line/], ["canyon-strive-on-cfr", /^Canyon Strive:ON CFR/]] as const) {
    await bikes.selectOption(slug);
    const photo = page.locator(".bench-stage").getByRole("img", { name });
    await expect(photo).toBeVisible();
    await expect.poll(() => photo.evaluate((image: HTMLImageElement) => image.complete && image.naturalWidth > 0)).toBe(true);
    await expect(page.locator(".bench-stage-note button")).toHaveCount(0);
  }
  await expect(page.getByText(vi ? "Xe này chưa có mô hình 3D." : "This bike has no 3D model yet.")).toBeVisible();
  expect(models).toEqual([]);
});

test("swaps five selected bike models and releases their WebGL contexts", async ({ page, isMobile }) => {
  test.skip(!isMobile, "exercise consecutive swaps on the phone profile");
  await page.addInitScript(() => {
    const contexts: WebGL2RenderingContext[] = Object.assign(window, { contexts: [] }).contexts;
    const getContext = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function (type: string, ...args: unknown[]) {
      const context = Reflect.apply(getContext, this, [type, ...args]);
      if (type === "webgl2" && context) contexts.push(context);
      return context;
    } as typeof getContext;
  });
  const requested: string[] = [];
  page.on("request", (request) => { if (request.url().endsWith(".glb")) requested.push(new URL(request.url()).pathname); });
  await page.goto("/bench");
  await page.getByRole("button", { name: "Mở 3D" }).click();
  const bikes = page.getByLabel("Xe của bạn");
  const stage = page.locator(".bench-stage");
  const sequence = ["trek-fx-2-gen-4", "trek-domane-al-2-gen-4", "brompton-g-line-8-speed", "giant-escape-disc-2", "canyon-neuron-5", "specialized-sirrus-x-2-0"];
  for (const slug of sequence) {
    if (slug !== sequence[0]) await bikes.selectOption(slug);
    await expect(stage).toHaveAttribute("data-mode", "live");
    await expect(stage.locator("canvas")).toHaveCount(1);
    await expect.poll(() => page.evaluate(() => Reflect.get(window, "contexts").filter((context: WebGL2RenderingContext) => !context.isContextLost()).length)).toBe(1);
  }
  expect(requested).toEqual(sequence.map((slug) => `/models/${slug}.glb`));
  await bikes.selectOption("canyon-strive-on-cfr");
  await expect(stage.getByRole("img", { name: /^Canyon Strive:ON CFR/ })).toBeVisible();
  await expect(stage.locator("canvas, .bench-stage-note button")).toHaveCount(0);
  await expect.poll(() => page.evaluate(() => Reflect.get(window, "contexts").every((context: WebGL2RenderingContext) => context.isContextLost()))).toBe(true);
  expect(requested).toHaveLength(sequence.length);
});

test("previews both shop lights without purchasing either", async ({ page }) => {
  const models: string[] = [];
  page.on("request", (request) => { if (request.url().endsWith(".glb")) models.push(new URL(request.url()).pathname); });
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/bench");
  await expect(page.getByTestId("bench-verdict")).toBeVisible();
  const total = await page.getByTestId("bench-total").innerText();
  const rear = page.getByRole("button", { name: "Đèn sau", exact: true });
  const light = page.getByRole("button", { name: "Đèn trước", exact: true });
  const cue = page.locator("#bench-cue");
  const back = page.getByRole("button", { name: "Toàn xe", exact: true });
  await rear.press("Space");
  await expect(back).toBeFocused();
  await expect(back).toHaveAccessibleDescription(/Recon TL 100.*Chưa rõ.*cọc yên/);
  await expect(page.locator('.bench-canvas[data-detail="true"] canvas')).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(rear).toBeFocused();
  await light.press("Enter");
  await expect(page.locator('.bench-canvas[data-detail="true"] canvas')).toBeVisible();
  await expect(back).toBeFocused();
  await expect(cue).toContainText(/Recon HL 900.*ghi đông/);
  await expect.poll(() => models).toEqual(["/models/trek-fx-2-gen-4.glb", "/models/giant-recon-tl-100.glb", "/models/giant-recon-hl-900.glb"]);
  await expect(page.getByTestId("bench-total")).toHaveText(total);
  await expect(page.locator(".bench-items [aria-pressed=true]")).toHaveCount(0);
  await page.keyboard.press("Escape");
  await expect(light).toBeFocused();
  await expect(light).toHaveAttribute("aria-pressed", "true");
  await expect(cue).toBeEmpty();
  await expect(page.locator(".bench-canvas")).toHaveAttribute("data-detail", "false");
  await expect(page.locator(".bench-light-glow:not([hidden])")).toHaveCount(2);
  await page.setViewportSize({ width: 768, height: 900 });
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    for (const language of ["vi", "en"]) {
      await changeLanguage(page, language);
      for (const mount of ["rear_light", "lamp"]) {
        const trigger = page.locator(`.bench-point[data-mount="${mount}"] button`).first();
        await trigger.click();
        await expect(trigger).toHaveAttribute("aria-expanded", "true");
        await expect(cue).toContainText(mount === "rear_light" ? /seatpost|cọc yên/ : /handlebar|ghi đông/);
        const boxes = await page.locator(".bench-stage button:visible, #bench-cue").evaluateAll((nodes) =>
          nodes.map((node) => node.getBoundingClientRect().toJSON()));
        for (const [index, a] of boxes.entries()) {
          expect(a.right).toBeLessThanOrEqual(768);
          for (const b of boxes.slice(index + 1)) {
            expect(a.right <= b.left || b.right <= a.left || a.bottom <= b.top || b.bottom <= a.top).toBeTruthy();
          }
        }
        await trigger.click();
        await expect(trigger).toHaveAttribute("aria-pressed", "true");
      }
    }
  }
  const trigger = page.getByRole("button", { name: "Front light", exact: true });
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await trigger.click();
  const canvas = page.locator(".bench-canvas");
  await expect(canvas).toHaveAttribute("data-detail", "true");
  await page.locator(".bench-remove").press("Enter");
  await expect(trigger).toBeFocused();
  await expect(trigger).toHaveAttribute("aria-pressed", "false");
  expect(await page.evaluate(() => getComputedStyle(document.activeElement!).visibility)).toBe("visible");
  await page.keyboard.press("Tab");
  expect(await page.evaluate(() => getComputedStyle(document.activeElement!).visibility)).toBe("visible");
  await expect(canvas).toHaveAttribute("data-detail", "false");
  await expect(page.locator(".bench-light-glow:not([hidden])")).toHaveCount(1);
  await expect(page.locator(".bench-items [aria-pressed=true]")).toHaveCount(0);
  expect(models).toHaveLength(3);
});

test("keeps the flight clear of the headline and loads only the verified Escape handlebar previews", async ({ page, isMobile }) => {
  await page.route("**/api/bench/giant-escape-disc-2?*", async (route) => {
    const response = await route.fetch();
    const items = await response.json();
    await route.fulfill({ response, json: items.map((item: { slug: string }) =>
      item.slug === "topeak-cagemount" ? { ...item, sku: null, price_vnd: null } : item) });
  });
  await page.goto("/bench?bike=giant-escape-disc-2");
  const canvas = page.locator(".bench-canvas");
  const controls = page.locator(".bench-controls");
  await expect(controls.locator(".bench-point > button")).toHaveCount(8);
  if (isMobile) {
    const bounds = (await canvas.boundingBox())!;
    for (const chip of await controls.locator("button").all()) {
      const box = (await chip.boundingBox())!;
      expect(box.y).toBeGreaterThanOrEqual(bounds.y + bounds.height);
      expect(box.height).toBeGreaterThanOrEqual(44);
    }
  }
  await page.getByRole("button", { name: "Mở 3D" }).click();
  await expect(canvas.locator("canvas")).toBeVisible({ timeout: 12_000 });
  const models: string[] = [];
  page.on("request", (request) => {
    const path = new URL(request.url()).pathname;
    if (path.endsWith(".glb")) models.push(path);
  });
  const verdict = page.getByTestId("bench-verdict");
  await page.getByRole("button", { name: /^Bontrager Handlebar Water Bottle Cage Clamp/ }).click();
  await expect(verdict).toContainText("Hợp theo thông số");
  await expect.poll(() => models).toEqual(["/models/bontrager-handlebar-water-bottle-cage-clamp.glb"]);
  const total = await page.getByTestId("bench-total").innerText();
  const topeak = page.getByRole("button", { name: /^Topeak CAGEMOUNT/ });
  await topeak.click();
  await expect(topeak).not.toHaveAttribute("aria-pressed");
  await expect(topeak).toContainText("Chưa có giá");
  await expect(page.getByTestId("bench-total")).toHaveText(total);
  await expect.poll(() => models).toEqual(["/models/bontrager-handlebar-water-bottle-cage-clamp.glb", "/models/topeak-cagemount.glb"]);
  await page.getByRole("button", { name: "Đèn trước", exact: true }).click();
  await expect(canvas).toHaveAttribute("data-detail", "true");
  await expect(canvas).toHaveCSS("mask-image", "linear-gradient(rgba(0, 0, 0, 0), rgb(0, 0, 0) 10%, rgb(0, 0, 0) 87%, rgba(0, 0, 0, 0))");
  await expect(page.locator("#bench-heading")).toBeVisible();
  const camera = (await canvas.boundingBox())!;
  expect((await page.locator("#bench-cue").boundingBox())!.y).toBeGreaterThanOrEqual(camera.y + camera.height);
  await page.keyboard.press("Escape");
  await expect(canvas).toHaveAttribute("data-detail", "false");
  await expect(canvas).toHaveCSS("mask-image", "none");
  await expect(page.locator("#bench-heading")).toHaveCSS("opacity", "1");
  await page.getByLabel("Xe của bạn").selectOption("trek-fx-2-gen-4");
  await expect(canvas.locator("canvas")).toBeVisible();
  await mount(page, "Ghi đông").focus();
  await topeak.click();
  await expect(verdict).toContainText("Chưa rõ");
  expect(models.filter((path) => path.endsWith("topeak-cagemount.glb"))).toHaveLength(1);
});

test("scopes the list to the focused mount and excludes incompatible items from its cart subtotal", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  const conflict = { ...rack, slug: "test-mudguard", name: "Test mudguard", place: "fender",
    fit: { ...rack.fit, result: "does_not_fit", reason: "outside_listed_bike_range" } };
  await page.route(`${benchPath}?*`, (route) => route.fulfill({ json: [rack, conflict] }));
  await page.goto("/bench");
  const buy = page.getByRole("button", { name: "Thêm phụ kiện vào giỏ" });
  const subtotal = page.getByTestId("bench-subtotal");
  const verdict = page.getByTestId("bench-verdict");
  await expect(buy).toBeDisabled();
  await expect(page.getByRole("button", { name: /^Test mudguard/ })).toHaveCount(0);
  await mount(page, "Chắn bùn").focus();
  await expect(verdict).toContainText("Không vừa");
  await page.getByRole("button", { name: /^Test mudguard/ }).press("Enter");
  await expect(subtotal).toHaveText(/^0/);
  await expect(buy).toBeDisabled();
  await mount(page, "Baga sau").press("Enter");
  await expect(page.getByRole("button", { name: /^Jett Alloy Rear Rack/ })).toHaveAttribute("aria-pressed", "true");
  await expect(subtotal).toHaveText("499.000 ₫");
  await expect(buy).toBeEnabled();
  await expect(page.getByTestId("bench-total")).not.toHaveText("499.000 ₫");
});

test("scrolls a single row of mount buttons and puts the note below the inspected accessory", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/bench");
  const rail = page.locator(".bench-mounts");
  const buttons = rail.getByRole("button");
  await expect(buttons).toHaveCount(8);
  await page.evaluate(() => document.fonts.ready);
  await expect(rail).toHaveCSS("scroll-snap-type", "x mandatory");
  const layout = await rail.evaluate((element) => {
    const edge = element.getBoundingClientRect().right;
    const bounds = Array.from(element.querySelectorAll("button"), (button) => button.getBoundingClientRect());
    return {
      rows: new Set(bounds.map(({ top }) => top)).size,
      cutOff: bounds.some(({ left, right }) => left < edge && right > edge),
      start: element.scrollLeft,
      minHeight: Math.min(...bounds.map(({ height }) => height)),
      pageWidth: document.documentElement.scrollWidth,
    };
  });
  expect(layout).toEqual({ rows: 1, cutOff: true, start: 0, minHeight: 44, pageWidth: 390 });
  await expect(buttons.first()).toHaveCSS("white-space", "nowrap");
  await expect(buttons.first()).toHaveCSS("background-color", "rgb(80, 89, 27)");
  const unknown = page.getByRole("button", { name: /^Topeak CAGEMOUNT/ });
  await unknown.focus();
  const verdict = page.getByTestId("bench-verdict");
  await expect(verdict).toContainText("Chưa rõ · Topeak CAGEMOUNT");
  await expect(page.locator(".bench-items button[data-current=true] + .bench-verdict")).toHaveCount(1);
  await buttons.last().focus();
  await expect(buttons.last()).toBeInViewport();
  await expect(buttons.last()).toHaveAttribute("data-current", "true");
  expect(await rail.evaluate((element) => element.scrollLeft)).toBeGreaterThan(0);
});
