import { CopilotKitContext, CopilotKitCoreReact } from "@copilotkit/react-core/v2/context";
import { useFrontendTool } from "@copilotkit/react-core/v2/headless";
import { Camera, Check, RotateCcw, X } from "lucide-react";
import { useEffect, useRef, useState, type Ref } from "react";
import { useNavigate } from "react-router";
import { formatPrice, getBikes, type Locale } from "./api";
import { useChat } from "./chat";
import { Talk } from "./chat-talk";
import { Button } from "./components/ui/button";
import "./chat-shop-tools.css";

const words = {
  en: { title: "Find your next ride.", tag: "TORI / SHOP GUIDE", intro: "Show me a bike or part, or ask me to filter the shop and compare bikes for you.", photo: "Add a bike photo", preview: "Photo to send", sent: "Sent photo", remove: "Remove photo", invalid: "Choose a JPEG or PNG up to 4 MB.", privacy: "Photos are sent to our AI provider for this answer. Tori does not save them. Avoid faces and identifying details.", question: "What can you tell me about this bike or part?", undo: "Undo", steps: "Shop actions", undone: "Undone" },
  vi: { title: "Tìm chiếc xe hợp với bạn.", tag: "TORI / TRỢ LÝ MUA XE", intro: "Gửi ảnh xe hoặc phụ tùng, hoặc nhờ mình lọc và so sánh xe trong cửa hàng.", photo: "Thêm ảnh xe", preview: "Ảnh sắp gửi", sent: "Ảnh đã gửi", remove: "Bỏ ảnh", invalid: "Chọn ảnh JPEG hoặc PNG tối đa 4 MB.", privacy: "Ảnh được gửi đến nhà cung cấp AI để trả lời câu hỏi này. Tori không lưu ảnh. Đừng gửi ảnh có khuôn mặt hoặc thông tin nhận dạng.", question: "Bạn thấy gì về xe hoặc phụ tùng trong ảnh?", undo: "Hoàn tác", steps: "Thao tác trong cửa hàng", undone: "Đã hoàn tác" },
};

type ActionName = "filter_bikes" | "compare_bikes" | "open_bike";
type Step = { id: string; turn: number; label: string; from: string; to: string; undone?: boolean };
const record = (value: unknown): value is Record<string, unknown> => !!value && typeof value === "object" && !Array.isArray(value);
const slug = (value: unknown): value is string => typeof value === "string" && /^[a-z0-9-]{1,100}$/.test(value);
const nameOf = (name: unknown): name is ActionName => name === "filter_bikes" || name === "compare_bikes" || name === "open_bike";

async function destination(name: ActionName, args: Record<string, unknown>, locale: Locale, signal: AbortSignal) {
  if (name === "filter_bikes") {
    const { max_price_vnd: max, in_stock: stock } = args;
    if (!Object.keys(args).length || Object.keys(args).some((key) => key !== "max_price_vnd" && key !== "in_stock")) return;
    if (max !== undefined && (typeof max !== "number" || !Number.isInteger(max) || max < 100_000 || max > 200_000_000)) return;
    if (stock !== undefined && stock !== true) return;
    const params = new URLSearchParams();
    if (typeof max === "number") params.set("max_price_vnd", String(max));
    if (stock) params.set("in_stock", "true");
    if (!params.size) return;
    const count = (await getBikes(locale, signal, Object.fromEntries(params))).length;
    const price = typeof max === "number" ? formatPrice(max, locale, "VND") : "";
    const label = locale === "vi"
      ? `Tìm thấy ${count} mẫu xe${stock ? " còn hàng" : ""}${price ? `, giá tối đa ${price}` : ""}.`
      : `Found ${count} bike ${count === 1 ? "model" : "models"}${stock ? " in stock" : ""}${price ? ` up to ${price}` : ""}.`;
    return { to: `/bikes?${params}`, label };
  }
  if (Object.keys(args).length !== 1) return;
  const bikes: unknown[] = name === "compare_bikes" && Array.isArray(args.bikes) ? args.bikes : [args.bike];
  if (!bikes.every(slug) || (name === "compare_bikes" && (bikes.length < 2 || bikes.length > 3 || new Set(bikes).size !== bikes.length))) return;
  const known = new Map((await getBikes(locale, signal)).map((bike) => [bike.slug, bike.name]));
  if (bikes.some((bike) => !known.has(bike))) return;
  if (name === "open_bike") return { to: `/bikes/${bikes[0]}`, label: `${locale === "vi" ? "Đã mở trang xe" : "Opened bike page"}: ${known.get(bikes[0])}.` };
  const names = bikes.map((bike) => known.get(bike)).join(" · ");
  return { to: `/compare?${new URLSearchParams(bikes.map((bike) => ["bike", bike]))}`, label: `${locale === "vi" ? `Đã mở so sánh ${bikes.length} mẫu xe` : `Opened comparison of ${bikes.length} bike models`}: ${names}.` };
}

export type ShopToolsProps = { locale: Locale; input: Ref<HTMLTextAreaElement>; compact: (value: boolean) => void };

export function ShopTools(props: ShopToolsProps) {
  const [core] = useState(() => new CopilotKitCoreReact({ defaultWebMCPTools: false }));
  const [executingToolCallIds] = useState(() => new Set<string>());
  return <CopilotKitContext.Provider value={{ copilotkit: core, showIntelligenceIndicator: false, executingToolCallIds }}>
    <ShopPanel {...props} core={core} />
  </CopilotKitContext.Provider>;
}

function ShopPanel({ locale, input, compact, core }: ShopToolsProps & { core: CopilotKitCoreReact }) {
  const copy = words[locale];
  const navigate = useNavigate();
  const { confirming, busy, turns } = useChat();
  const [picked, pick] = useState<{ file: File; url: string }>();
  const [invalid, setInvalid] = useState(false);
  const [steps, setSteps] = useState<Step[]>([]);
  const seen = useRef(new Map<string, number>());
  const lifetime = useRef<AbortController | undefined>(undefined);
  const queue = useRef(Promise.resolve());
  const picker = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const controller = new AbortController();
    lifetime.current = controller;
    return () => { controller.abort(); compact(false); };
  }, [compact]);
  useEffect(() => () => { if (picked) URL.revokeObjectURL(picked.url); }, [picked]);
  useEffect(() => {
    if (!turns.length) { pick(undefined); setSteps([]); compact(false); }
  }, [turns.length, compact]);
  useEffect(() => {
    const keys = new Set(turns.map((turn) => turn.key));
    setSteps((old) => old.some((step) => !keys.has(step.turn)) ? old.filter((step) => keys.has(step.turn)) : old);
    for (const [id, turn] of seen.current) if (!keys.has(turn)) seen.current.delete(id);
  }, [turns]);

  const register = (name: ActionName) => ({ name, handler: async (args: Record<string, unknown>, { toolCall, signal }: { toolCall: { id: string }; signal?: AbortSignal }) => {
    if (!signal || signal.aborted) return;
    const result = await destination(name, args, locale, signal);
    const turn = seen.current.get(toolCall.id);
    if (!result || turn === undefined || signal.aborted) return;
    const { to, label } = result;
    const from = location.pathname + location.search + location.hash;
    if (from !== to) await navigate(to);
    if (signal.aborted) return;
    setSteps((old) => [...old, { id: toolCall.id, turn, label, from, to }]);
    compact(true);
  } });
  useFrontendTool(register("filter_bikes"), [locale, navigate]);
  useFrontendTool(register("compare_bikes"), [locale, navigate]);
  useFrontendTool(register("open_bike"), [locale, navigate]);

  function action(event: unknown, turnSignal: AbortSignal, turn: number) {
    if (!record(event) || typeof event.id !== "string" || !/^[\da-f-]{36}:\d:\d$/.test(event.id) || !nameOf(event.name) || !record(event.args) || seen.current.has(event.id)) return;
    const { id, name, args } = event;
    if (!lifetime.current) return;
    const signal = AbortSignal.any([turnSignal, lifetime.current.signal]);
    seen.current.set(id, turn);
    queue.current = queue.current.then(async () => {
      if (signal.aborted) return;
      const tool = core.getTool({ toolName: name });
      await tool?.handler?.(args, { toolCall: { id, type: "function", function: { name, arguments: JSON.stringify(args) } }, signal });
    }).catch(() => undefined);
  }

  function undo(step: Step) {
    if (location.pathname + location.search + location.hash !== step.to || !/^\/(?![/\\])/.test(step.from)) return;
    void navigate(step.from, { replace: true });
    setSteps((old) => old.map((item) => item.id === step.id ? { ...item, undone: true } : item));
  }

  return <Talk locale={locale} input={input} shop={{
    photo: picked?.file, clearPhoto: () => pick(undefined), action, privacy: copy.privacy, photoQuestion: copy.question, sentPhoto: copy.sent,
    intro: <div className="shop-chat-intro"><span>{copy.tag}</span><strong>{copy.title}</strong><p>{copy.intro}</p></div>,
    picker: <><input ref={picker} hidden type="file" accept="image/jpeg,image/png" aria-label={copy.photo} onChange={(event) => {
      const file = event.currentTarget.files?.[0];
      event.currentTarget.value = "";
      if (!file) return;
      const rejected = !["image/jpeg", "image/png"].includes(file.type) || !file.size || file.size > 4 * 1024 * 1024;
      setInvalid(rejected);
      pick(rejected ? undefined : { file, url: URL.createObjectURL(file) });
    }} /><Button type="button" variant="outline" className="shop-chat-camera" aria-label={copy.photo} title={copy.photo} disabled={busy || confirming} onClick={() => picker.current?.click()}><Camera aria-hidden="true" /></Button></>,
    preview: <>{invalid && <small role="alert">{copy.invalid}</small>}{picked && <div className="shop-chat-preview"><img src={picked.url} alt={copy.preview} /><strong>{copy.preview}</strong><Button type="button" variant="ghost" title={copy.remove} aria-label={copy.remove} onClick={() => pick(undefined)}><X aria-hidden="true" /></Button></div>}</>,
    steps: (turn) => {
      const rows = steps.filter((step) => step.turn === turn);
      return !!rows.length && <ol className="shop-chat-steps" aria-label={copy.steps} aria-live="polite">{rows.map((step) => <li key={step.id}><Check aria-hidden="true" /><span>{step.label}</span>{step.undone ? <small>{copy.undone}</small> : step.from !== step.to && <Button size="sm" variant="ghost" onClick={() => undo(step)} disabled={location.pathname + location.search + location.hash !== step.to}><RotateCcw aria-hidden="true" />{copy.undo}</Button>}</li>)}</ol>;
    },
  }} />;
}
