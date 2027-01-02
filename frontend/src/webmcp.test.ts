import { afterEach, expect, it, vi } from "vitest";
import { mountCatalogueTools } from "./webmcp-registration";
import { registerCatalogueTools, type CatalogueTool } from "./webmcp";

const bike = { slug: "city-bike", name: "City Bike", kind: "bike", specs: { frame: "Steel" }, pre_owned: { frame_serial: "private" } };
const trail = { slug: "trail-bike", name: "Trail Bike", specs: { frame: "Aluminium" } };
const gear = { slug: "city-helmet", name: "City Helmet", kind: "helmet" };

function setup() {
  const tools = new Map<string, CatalogueTool>();
  const registerTool = vi.fn((tool: CatalogueTool, { signal }: { signal: AbortSignal }) => {
    tools.set(tool.name, tool);
    signal.addEventListener("abort", () => tools.delete(tool.name), { once: true });
  });
  const fetch = vi.fn(async (address: string, _options: RequestInit) => {
    const url = new URL(address, "https://shop.example");
    switch (url.pathname) {
      case "/api/products": return Response.json([bike, gear]);
      case "/api/products/city-bike":
      case "/api/bikes/city-bike": return Response.json(bike);
      case "/api/bikes/trail-bike": return Response.json(trail);
      case "/api/products/city-helmet": return Response.json(gear);
      default: return new Response(null, { status: 404 });
    }
  });
  vi.stubGlobal("window", {});
  vi.stubGlobal("fetch", fetch);
  vi.stubGlobal("document", { modelContext: { registerTool } });
  return { tools, registerTool, fetch };
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

it("registers from the app only when the build flag is on", async () => {
  const { registerTool } = setup();
  vi.stubEnv("VITE_WEBMCP_ENABLED", "false");
  expect(mountCatalogueTools("/search", "en")).toBeUndefined();
  expect(registerTool).not.toHaveBeenCalled();

  vi.stubEnv("VITE_WEBMCP_ENABLED", "true");
  const dispose = mountCatalogueTools("/search", "en");
  await vi.waitFor(() => expect(registerTool).toHaveBeenCalledTimes(3));
  dispose?.();
  expect(registerTool.mock.calls.every(([, { signal }]) => signal.aborted)).toBe(true);
});

it("requires an explicit deployment opt-in and a supported browser", () => {
  const { registerTool } = setup();
  for (const value of [undefined, "false", "TRUE", "1"]) {
    expect(registerCatalogueTools("/search", "en", value)).toBeUndefined();
  }
  expect(registerTool).not.toHaveBeenCalled();
  vi.stubGlobal("document", {});
  expect(registerCatalogueTools("/search", "en", "true")).toBeUndefined();
});

it("keeps registration out of cart, checkout, account, order and staff pages", () => {
  const { registerTool } = setup();
  for (const path of ["/cart", "/checkout", "/account", "/orders/123", "/me/bikes", "/admin/products"]) {
    expect(registerCatalogueTools(path, "en", "true")).toBeUndefined();
  }
  expect(registerTool).not.toHaveBeenCalled();
});

it("registers exactly three read-only tools backed by the public catalogue", async () => {
  const { tools, fetch } = setup();
  const dispose = registerCatalogueTools("/search", "en", "true");
  expect([...tools.keys()]).toEqual(["search_products", "compare_bikes", "open_product"]);
  expect([...tools.values()].every((tool) => tool.annotations.readOnlyHint)).toBe(true);

  expect(await tools.get("search_products")!.execute({ query: " city & road " })).toEqual({ products: [
    { slug: "city-bike", name: "City Bike", kind: "bike", url: "/bikes/city-bike" },
    { slug: "city-helmet", name: "City Helmet", kind: "helmet", url: "/gear/city-helmet" },
  ] });
  expect(fetch.mock.calls[0][0]).toBe("/api/products?q=city+%26+road&limit=100&locale=en");
  expect(await tools.get("compare_bikes")!.execute({ slugs: ["city-bike", "trail-bike"] })).toEqual({
    bikes: [
      { slug: "city-bike", name: "City Bike", kind: "bike", url: "/bikes/city-bike", specs: { frame: "Steel" } },
      { slug: "trail-bike", name: "Trail Bike", kind: "bike", url: "/bikes/trail-bike", specs: { frame: "Aluminium" } },
    ],
    url: "/compare?bike=city-bike&bike=trail-bike",
  });
  expect(await tools.get("compare_bikes")!.execute({ slugs: ["city-bike", "city-helmet"] }))
    .toEqual({ error: "One or more products are unavailable." });
  expect(await tools.get("open_product")!.execute({ slug: "city-helmet" })).toEqual({
    slug: "city-helmet", name: "City Helmet", kind: "helmet", url: "/gear/city-helmet",
  });
  expect(fetch.mock.calls.every(([, options]) => !options.method || options.method === "GET")).toBe(true);
  dispose?.();
});

it("refuses unsafe or out-of-schema arguments before contacting the catalogue", async () => {
  const { tools, fetch } = setup();
  const dispose = registerCatalogueTools("/search", "vi", "true");
  for (const input of [null, { query: "  " }, { query: "a".repeat(81) }, { query: "city", max_price_vnd: -1 }]) {
    expect(await tools.get("search_products")!.execute(input)).toHaveProperty("error", "Tham số không hợp lệ.");
  }
  for (const input of [{ slug: "../account" }, { slug: "https://shop.example/orders" }, { slug: "city-bike", account: "me" }]) {
    expect(await tools.get("open_product")!.execute(input)).toHaveProperty("error", "Tham số không hợp lệ.");
  }
  for (const slugs of [["city-bike"], ["city-bike", "city-bike"], ["a", "b", "c", "d"], ["a", 1]]) {
    expect(await tools.get("compare_bikes")!.execute({ slugs })).toHaveProperty("error", "Tham số không hợp lệ.");
  }
  expect(fetch).not.toHaveBeenCalled();
  dispose?.();
});

it("unregisters on cleanup, aborts pending reads and refuses stale calls", async () => {
  const { tools, fetch } = setup();
  const dispose = registerCatalogueTools("/search", "en", "true")!;
  const search = tools.get("search_products")!;
  const result = search.execute({ query: "city" });
  const signal = fetch.mock.calls[0][1].signal;
  dispose();
  expect(tools.size).toBe(0);
  expect(registerCatalogueTools("/account", "en", "true")).toBeUndefined();
  expect(signal?.aborted).toBe(true);
  expect(await result).toEqual({ error: "The catalogue request was cancelled." });
  expect(await search.execute({ query: "city" })).toEqual({ error: "The catalogue request was cancelled." });
  expect(fetch).toHaveBeenCalledTimes(1);
});
