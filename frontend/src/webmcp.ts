import { getBike, getGearDetail, getProducts } from "./api";
import type { Locale, ProductCard } from "./api";

export type CatalogueTool = {
  name: string;
  description: string;
  inputSchema: object;
  annotations: { readOnlyHint: true };
  execute: (input: unknown, options?: { signal: AbortSignal }) => Promise<unknown>;
};

type ModelContext = {
  registerTool: (tool: CatalogueTool, options: { signal: AbortSignal }) => void | Promise<void>;
};

const slugPattern = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;
const slugSchema = { type: "string", pattern: slugPattern.source, maxLength: 120 };
const isSlug = (value: unknown): value is string =>
  typeof value === "string" && value.length <= slugSchema.maxLength && slugPattern.test(value) && value.trim() === value;

function argument(input: unknown, key: string): unknown {
  if (typeof input !== "object" || input === null || Array.isArray(input)) return;
  const keys = Object.keys(input);
  if (keys.length === 1 && keys[0] === key) return (input as Record<string, unknown>)[key];
}

function productLink({ slug, name, kind }: Pick<ProductCard, "slug" | "name" | "kind">) {
  return { slug, name, kind, url: `/${kind === "bike" ? "bikes" : "gear"}/${encodeURIComponent(slug)}` };
}

const cataloguePath = /^\/(?:bench|pre-owned|search|compare|riding-gear|parts-tools|bikes(?:\/[^/]+)?|gear\/[^/]+)?\/?$/;

export function registerCatalogueTools(pathname: string, locale: Locale, enabled: unknown) {
  if (enabled !== "true" || !cataloguePath.test(pathname)) return;
  const context = (document as Document & { modelContext?: ModelContext }).modelContext;
  if (typeof context?.registerTool !== "function") return;

  const lifetime = new AbortController();
  const dispose = () => lifetime.abort();
  const vi = locale === "vi";
  const invalid = { error: vi ? "Tham số không hợp lệ." : "Invalid arguments." };
  const cancelled = { error: vi ? "Yêu cầu danh mục đã bị hủy." : "The catalogue request was cancelled." };
  const missing = { error: vi ? "Một hoặc nhiều sản phẩm không có sẵn." : "One or more products are unavailable." };
  const unavailable = { error: vi ? "Hiện không thể tải danh mục." : "The catalogue could not be loaded." };

  function tool(
    name: string,
    description: string,
    key: string,
    property: object,
    read: (value: unknown, signal: AbortSignal) => Promise<unknown>,
  ): CatalogueTool {
    return {
      name,
      description,
      inputSchema: { type: "object", properties: { [key]: property }, required: [key], additionalProperties: false },
      annotations: { readOnlyHint: true },
      async execute(input, options) {
        const signal = options?.signal ? AbortSignal.any([lifetime.signal, options.signal]) : lifetime.signal;
        if (signal.aborted) return cancelled;
        try {
          const result = await read(argument(input, key), signal);
          return signal.aborted ? cancelled : result;
        } catch (error) {
          if (signal.aborted) return cancelled;
          return error instanceof Response && error.status === 404 ? missing : unavailable;
        }
      },
    };
  }

  const tools = [
    tool("search_products", vi ? "Tìm xe đạp và phụ kiện trong danh mục công khai." : "Search the public catalogue for bikes and gear.",
      "query", { type: "string", minLength: 1, maxLength: 80 }, async (value, signal) => {
        if (typeof value !== "string" || !value.trim() || value.length > 80 || /[\u0000-\u001f\u007f]/u.test(value)) return invalid;
        const products = await getProducts(locale, signal, { q: value.trim() });
        return { products: products.slice(0, 12).map(productLink) };
      }),
    tool("compare_bikes", vi ? "So sánh thông số công khai của hai hoặc ba xe đạp." : "Compare public specifications for two or three bikes.",
      "slugs", { type: "array", items: slugSchema, minItems: 2, maxItems: 3, uniqueItems: true }, async (value, signal) => {
        if (!Array.isArray(value) || value.length < 2 || value.length > 3) return invalid;
        const slugs: unknown[] = Array.from(value);
        if (!slugs.every(isSlug) || new Set(slugs).size !== slugs.length) return invalid;
        const bikes = await Promise.all(slugs.map(async (slug) => {
          const { name, specs } = await getBike(slug, locale, signal);
          return { ...productLink({ slug, name, kind: "bike" }), specs };
        }));
        return { bikes, url: `/compare?${new URLSearchParams(slugs.map((slug) => ["bike", slug]))}` };
      }),
    tool("open_product", vi ? "Lấy liên kết để mở trang sản phẩm công khai." : "Get the link to open a public product page.",
      "slug", slugSchema, async (value, signal) => {
        if (!isSlug(value)) return invalid;
        const { name, kind } = await getGearDetail(value, locale, signal);
        return productLink({ slug: value, name, kind });
      }),
  ];

  try {
    for (const item of tools) {
      void Promise.resolve(context.registerTool(item, { signal: lifetime.signal })).catch(dispose);
    }
  } catch {
    dispose();
  }
  return dispose;
}
