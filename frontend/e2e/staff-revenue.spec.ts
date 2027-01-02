import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

type Sums = [taken: number, refunded: number];
const takings = ([taken, refunded]: Sums, orders = 1) => ({ captured_sales_minor: taken, settled_sale_refunds_minor: refunded, net_minor: taken - refunded, orders });
const day = (offset: number) => new Date(Date.UTC(2026, 10, 26 + offset)).toISOString().slice(0, 10);

function report(period: string, demo: boolean, sums: Sums[]) {
  const step = period === "30d" ? 1 : 7;
  const total = sums.reduce<Sums>(([taken, refunded], sum) => [taken + sum[0], refunded + sum[1]], [0, 0]);
  return {
    first_day: day(0), last_day: day(sums.length * step - 1), previous_first_day: day(-sums.length * step), previous_last_day: day(-1), step_days: step, has_demo: true,
    currencies: demo ? [{
      currency: "VND",
      current: { ...takings(total, 4), average_order_minor: Math.floor(total[0] / 4) },
      previous: { ...takings([total[0] / 2, 0], 0), average_order_minor: null },
      points: sums.map((sum, index) => ({ first_day: day(index * step), last_day: day(index * step + step - 1), ...takings(sum) })),
      stores: [{ store_id: 1, kind: null, name_vi: "Hà Nội", name_en: "Hanoi", ...takings([total[0] - 57_000, total[1]]) }, ...["delivery", "unexplained"].map((kind, index) => ({ store_id: null, kind, name_vi: null, name_en: null, ...takings([[50_000, 7_000][index], 0]) }))],
      kinds: [{ kind: "bike", ...takings([total[0] - 57_000, total[1]]) }, { kind: "delivery", ...takings([50_000, 0]) }, { kind: "unexplained", ...takings([7_000, 0]) }],
    }] : [],
  };
}

const month: Sums[] = Array.from({ length: 30 }, (_, index) => [index % 3 ? 0 : (index + 1) * 12_345_000, index === 7 ? 2_500_000 : 0]);
const weeks: Sums[] = Array.from({ length: 12 }, (_, index) => [(index + 1) * 98_765_000, index % 5 ? 0 : 1_000_000]);

async function open(page: Page, days = month, currencies = ["VND"]) {
  const asked: string[] = [];
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
  await page.route("**/api/admin/revenue**", (route) => {
    asked.push(route.request().url());
    const demo = !route.request().url().includes("demo=false");
    return route.fulfill({ json: demo ? [{ currency: "VND", ...takings([9_000_000_000, 5_000_000]) }] : [] });
  });
  await page.route("**/api/admin/revenue/report**", (route) => {
    const query = new URL(route.request().url()).searchParams;
    asked.push(route.request().url());
    const found = report(query.get("period")!, query.get("demo") === "true", query.get("period") === "30d" ? days : weeks);
    return route.fulfill({ json: { ...found, currencies: found.currencies.flatMap((row) => currencies.map((currency) => ({ ...row, currency }))) } });
  });
  await page.goto("/admin/revenue");
  return asked;
}

const chart = (page: Page) => page.getByRole("application", { name: /Biểu đồ/ });
const digits = (text: string | null) => (text ?? "").replace(/\D/g, "");
const noSidewaysScroll = async (page: Page) => expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);

/** What the chart says of each bar, read with the arrow keys. */
async function bars(page: Page, count: number) {
  // A pointer that rests on the chart decides which bar shows, before the keys do.
  await chart(page).scrollIntoViewIfNeeded();
  await page.mouse.move(0, 0);
  await chart(page).focus();
  const read: string[][] = [];
  for (let index = 0; index < count; index++) {
    if (index) await page.keyboard.press("ArrowRight");
    const tip = page.locator(".revenue-tip");
    if (index) await expect(tip).not.toContainText(read[index - 1][0] + "Đã");
    read.push([await tip.locator(".font-medium").first().innerText(), ...(await tip.locator("b").allInnerTexts()).map(digits)]);
  }
  return read;
}
const rows = (page: Page, name: string) => page.getByRole("table", { name }).locator("tbody tr")
  .evaluateAll((list) => list.map((row) => [...row.children].map((cell, index) => index ? cell.textContent!.replace(/\D/g, "") : cell.textContent!)));

test("the table holds what the chart shows, for each period", async ({ page }) => {
  await open(page);
  const lifetime = page.locator("section.admin-panel").filter({ has: page.getByRole("heading", { name: "VND", exact: true }) });
  const figures = lifetime.locator(".revenue-figures > div");
  await expect(figures).toHaveCount(3);
  expect((await figures.allTextContents()).map(digits)).toEqual(["8995000000", "9000000000", "5000000"]);
  await expect(chart(page)).toBeVisible();
  const days = await rows(page, "Từng ngày");
  expect(days).toHaveLength(30);
  expect(days.map((row) => row.slice(1).map(Number))).toEqual(month);
  expect(await chart(page).locator(".recharts-bar-rectangle path").evaluateAll((list) => list.filter((bar) => (bar as SVGPathElement).getBBox().height >= 2.9).length)).toBe(10);
  expect(await page.getByRole("table").evaluateAll((list) => list.filter((table) => table.scrollWidth > table.parentElement!.clientWidth).length)).toBe(0);
  expect(await bars(page, 30)).toEqual(days);
  await noSidewaysScroll(page);

  await page.getByRole("tab", { name: "12 tuần" }).click();
  await expect(page.getByRole("table", { name: "Từng tuần" })).toBeVisible();
  const table = await rows(page, "Từng tuần");
  expect(table.map((row) => row.slice(1).map(Number))).toEqual(weeks);
  expect(await bars(page, 12)).toEqual(table);
  await noSidewaysScroll(page);
  await expect(page.getByRole("tabpanel")).toContainText("+100% · kỳ trước");
});

test("the chart draws money taken only and tells refunds in its tooltip", async ({ page }) => {
  await open(page);
  await expect(chart(page).locator(".recharts-bar")).toHaveCount(1);
  await expect(page.locator(".recharts-legend-wrapper")).toHaveText("Đã thu");
  const axis = page.locator(".recharts-yAxis-tick-labels .recharts-cartesian-axis-tick-value");
  await expect(axis.first()).toHaveText("0");
  expect((await axis.allTextContents()).join()).not.toMatch(/[-\u2212]/);
  await chart(page).focus();
  for (let index = 0; index < 7; index++) await page.keyboard.press("ArrowRight");
  // A day with a refund and nothing taken, announced to screen readers as well.
  await expect(page.getByRole("status").filter({ hasText: "Đã hoàn" })).toHaveText(/Đã thu0.₫Đã hoàn2\.500\.000.₫$/);
  await noSidewaysScroll(page);
});

test("money that nothing explains has its own row beside the delivery fees", async ({ page }) => {
  await open(page);
  for (const name of ["Theo cửa hàng", "Theo loại hàng"]) {
    await expect(page.getByRole("table", { name })).toBeVisible();
    const last = (await rows(page, name)).slice(1);
    expect(last.map(([label, taken]) => [label.replace(/ \d+%$/, ""), taken])).toEqual([["Phí giao hàng", "50000"], ["Chưa rõ nguồn", "7000"]]);
  }
});

test("the screen says that the period runs until now and the one before is of full days", async ({ page }) => {
  await open(page);
  await expect(page.getByRole("tabpanel")).toContainText("Tính đến lúc này, hôm nay chưa hết ngày. So với kỳ trước, đủ ngày:");
});

test("two currencies on one screen keep their ids apart", async ({ page }) => {
  await open(page, month, ["VND", "USD"]);
  await expect(chart(page)).toHaveCount(2);
  await expect(page.getByRole("region", { name: "USD" }).getByRole("table", { name: "Theo cửa hàng" })).toContainText("US$");
  const ids = await page.locator("[id]").evaluateAll((list) => list.map((element) => element.id));
  expect(ids.filter((id, index) => ids.indexOf(id) !== index)).toEqual([]);
});

test("the charts measure their labels without a new restyle of the whole page for each one", async ({ page }) => {
  // A node that comes into the page restyles all of it, some milliseconds each time; new text in the same node does not.
  await page.addInitScript(() => new MutationObserver((changes) => {
    const added = changes.filter(({ target, addedNodes }) => (target as Element).id === "recharts_measurement_span" && addedNodes.length).length;
    Reflect.set(window, "measuredNodes", (Reflect.get(window, "measuredNodes") ?? 0) + added);
  }).observe(document, { childList: true, subtree: true }));
  await open(page, month, ["VND", "USD"]);
  await expect(chart(page)).toHaveCount(2);
  await expect(page.locator("#recharts_measurement_span")).not.toBeEmpty();
  expect(await page.evaluate(() => Reflect.get(window, "measuredNodes"))).toBe(0);
});

test("the switch leaves demo orders out of all figures", async ({ page }) => {
  const asked = await open(page);
  await expect(page.getByText("Có dữ liệu mẫu")).toBeVisible();
  const demo = page.getByRole("switch", { name: "Tính cả đơn mẫu" });
  await expect(demo).toBeChecked();
  await demo.press("Space");
  await expect(page.getByText("Kỳ này chưa có khoản thu.")).toBeVisible();
  await expect(page.getByText("Chưa có khoản thu.", { exact: true })).toBeVisible();
  await expect(page.getByText("Có dữ liệu mẫu")).toHaveCount(0);
  await expect(chart(page)).toHaveCount(0);
  await expect(demo).not.toBeChecked();
  await expect(demo).toBeFocused();
  expect(asked.slice(-2).every((url) => url.includes("demo=false"))).toBe(true);
});

for (const [locale, width, colorScheme] of [["en", 1440, "light"], ["vi", 390, "dark"]] as const) {
  test(`revenue questions use the report settings and localized money at ${width}px`, async ({ page }) => {
    const vi = locale === "vi";
    await page.addInitScript((value) => localStorage.setItem("tori-locale", value), locale);
    await page.setViewportSize({ width, height: width === 390 ? 844 : 900 });
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    await open(page, month, ["USD"]);
    const requests: unknown[] = [];
    const supported = vi ? "Doanh thu ròng trong 30 ngày qua?" : "Net revenue in the last 30 days?";
    const unsupported = vi ? "Doanh thu tuần này?" : "Revenue this week?";
    await page.route("**/api/admin/revenue/ask", (route) => {
      const body = route.request().postDataJSON();
      requests.push(body);
      return route.fulfill({ json: body.question === supported ? { understood: true, answer: {
        metric: "net_revenue", first_day: day(0), last_day: day(29), currencies: [{ currency: "USD", value: 1234 }],
      } } : { understood: false, answer: null, message: "Invented sales: $999" } });
    });
    const form = page.locator("form.revenue-question");
    await expect(page.locator(".revenue-chart").first()).toBeVisible();
    expect(await form.evaluate((element) => !!(element.compareDocumentPosition(document.querySelector(".revenue-chart")!) & Node.DOCUMENT_POSITION_PRECEDING))).toBe(true);
    const input = page.getByRole("textbox", { name: vi ? "Hỏi về doanh thu" : "Ask about revenue" });
    const status = form.getByRole("status");
    await input.fill(supported);
    await input.press("Enter");
    await expect(status).toContainText(new Intl.NumberFormat(locale, { style: "currency", currency: "USD" }).format(12.34));
    await page.getByRole("switch", { name: vi ? "Tính cả đơn mẫu" : "Include demo orders" }).press("Space");
    await expect(status).toBeEmpty();
    await input.fill(unsupported);
    await input.press("Enter");
    await expect(status).toContainText(vi ? "Không thể trả lời" : "This question can’t be answered");
    await expect(status).not.toContainText("$999");
    expect(requests).toEqual([{ question: supported, demo: true }, { question: unsupported, demo: false }]);
    await noSidewaysScroll(page);
  });
}

test("a period of one day still has its bar", async ({ page }) => {
  await open(page, [[4_000_000, 0]]);
  await expect(chart(page).locator(".recharts-bar-rectangle path").first()).toBeVisible();
  expect(await bars(page, 1)).toEqual(await rows(page, "Từng ngày"));
});

test("revenue that does not load says so and can be asked for again", async ({ page }) => {
  let broken = true;
  await open(page);
  await page.route("**/api/admin/revenue/report**", (route) => broken ? route.fulfill({ status: 503, json: { detail: "down" } }) : route.fallback());
  await page.reload();
  await expect(page.getByRole("alert")).toHaveText("Không thể tải dữ liệu.");
  broken = false;
  await page.getByRole("button", { name: "Thử lại" }).click();
  await expect(chart(page)).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("store staff get neither the screen nor the figures", async ({ page }) => {
  const asked = await open(page);
  await expect(chart(page)).toBeVisible();
  asked.length = 0;
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "staff@example.test", role: "staff" } }));
  await page.reload();
  await expect(page.getByRole("heading", { name: "Bạn không có quyền truy cập" })).toBeVisible();
  await expect(page.getByRole("table")).toHaveCount(0);
  await expect(page.getByRole("textbox", { name: "Hỏi về doanh thu" })).toHaveCount(0);
  expect(asked).toEqual([]);
});

for (const colorScheme of ["light", "dark"] as const) {
  test(`the revenue screen passes the accessibility rules in ${colorScheme}`, async ({ page }) => {
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    await open(page);
    await expect(chart(page)).toBeVisible();
    const found = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
    expect(found.violations.map((rule) => [rule.id, rule.nodes.map((node) => node.target)])).toEqual([]);
  });
}

test("the report and chart code load for the revenue screen only", async ({ page }) => {
  const files: string[] = [];
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
  await page.route("**/api/admin/**", (route) => route.fulfill({ json: [] }));
  page.on("request", (request) => {
    const path = new URL(request.url()).pathname;
    const chunk = /^\/assets\/(staff-revenue|revenue-chart)-[^/]+\.js$/.exec(path);
    if (chunk) files.push(chunk[1]);
  });
  for (const path of ["/", "/bikes", "/cart"]) {
    await page.goto(path);
    await expect(page.getByRole("main")).toBeVisible();
    await page.waitForLoadState("load");
  }
  await page.goto("/admin/orders");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await page.waitForLoadState("networkidle");
  expect(files).toEqual([]);
  await open(page);
  await expect(chart(page)).toBeVisible();
  expect(files).toEqual(["staff-revenue", "revenue-chart"]);
});


test("revenue records keep the same values in a table and in labelled phone cards", async ({ page }) => {
  await open(page);
  const table = page.getByRole("table", { name: "Theo cửa hàng" });
  const label = table.locator(".record-label").first();
  await page.setViewportSize({ width: 1024, height: 900 });
  await expect(table).toHaveCSS("display", "table");
  await expect(label).toBeHidden();
  const desktop = await rows(page, "Theo cửa hàng");
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(label).toBeVisible();
  await expect(label).toHaveText("Đã thu");
  expect(await rows(page, "Theo cửa hàng")).toEqual(desktop);
});
