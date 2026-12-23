import { Check, CircleSlash, PencilLine, SearchX, TriangleAlert } from "lucide-react";
import type { Locale } from "./api";
import type { AssistantStep } from "./assistant-stream";
import { optionText } from "./variant-choices";
import { Spinner } from "./components/ui/spinner";
import {
  Trace, TraceCollapsible, TraceCollapsibleContent, TraceCollapsibleTrigger, TraceDescription, TraceIcon, TraceLine, TraceTitle,
} from "./components/ui/trace";

export type AnswerTrace = { steps: AssistantStep[]; corrected: number; ended?: "done" | "stopped" | "fallback" };

/** Each look-up in plain words, for the visitor and for the admin's list of turns. */
export const stepNames: Record<Locale, Record<string, string>> = {
  vi: {
    search_products: "Tìm sản phẩm", get_products: "Xem thông số và giá", recent_products: "Xem lại sản phẩm đang nói tới",
    get_store_stock: "Xem tồn kho từng cửa hàng", find_size: "Tra bảng cỡ xe", check_part_fit: "Kiểm tra phụ kiện có lắp vừa",
    get_my_orders: "Xem đơn hàng của bạn", get_shop_facts: "Xem thông tin cửa hàng", propose_cart_item: "Chuẩn bị món cho giỏ hàng",
    handover_to_staff: "Chuyển sang nhân viên", bike_filter: "Tìm theo bộ lọc xe của bạn",
  },
  en: {
    search_products: "Find products", get_products: "Read specs and prices", recent_products: "Read the products you are asking about",
    get_store_stock: "Check stock in each store", find_size: "Read the size chart", check_part_fit: "Check whether the part fits",
    get_my_orders: "Read your orders", get_shop_facts: "Read shop information", propose_cart_item: "Prepare an item for the cart",
    handover_to_staff: "Hand over to staff", bike_filter: "Search with your bike filter",
  },
};

const words = {
  vi: {
    reading: "AI đang đọc câu hỏi…", writing: "AI đang soạn câu trả lời…",
    closed: (count: number) => `Đã tra ${count} bước`, stopped: "đã dừng giữa chừng", fallback: "AI chưa trả lời được",
    corrected: (count: number) => count === 1 ? "Tori đã sửa câu này theo dữ liệu cửa hàng" : `Tori đã sửa ${count} câu theo dữ liệu cửa hàng`,
    interrupted: "Bị ngắt trước khi có kết quả", failed: "Lượt tra này không thành công", notFound: "Không tìm thấy",
    found: (count: number, more?: boolean) => more ? `Tìm thấy ít nhất ${count} sản phẩm` : `Tìm thấy ${count} sản phẩm`,
    noProducts: "Không có sản phẩm phù hợp", at: (time: string) => `đọc lúc ${time}`, soldOut: "hết hàng",
    stores: { hcmc: "TP.HCM", hanoi: "Hà Nội" } as Record<string, string>,
    sizes: (sizes: string, chart?: string) => `Cỡ ${sizes}${chart ? ` theo bảng cỡ ${chart}` : ""}`,
    noSize: (chart?: string) => `Không cỡ nào khớp${chart ? ` trong bảng cỡ ${chart}` : ""}`,
    fit: { fits: "Lắp vừa", does_not_fit: "Không lắp vừa", unknown: "Chưa đủ dữ liệu để chắc chắn" } as Record<string, string>,
    orders: (count: number) => `Có ${count} đơn gần đây`, noOrders: "Tài khoản này chưa có đơn", signIn: "Bạn cần đăng nhập để xem đơn",
    prepared: "Đang chờ bạn xác nhận, chưa thêm vào giỏ", notPrepared: "Chưa có gì được thêm vào giỏ", handedOver: "Đã mở đường dẫn tới nhân viên",
  },
  en: {
    reading: "AI is reading your question…", writing: "AI is preparing the answer…",
    closed: (count: number) => `Looked up ${count} ${count === 1 ? "step" : "steps"}`, stopped: "stopped part-way", fallback: "AI could not answer",
    corrected: (count: number) => count === 1 ? "Tori corrected this answer from shop records" : `Tori corrected ${count} sentences from shop records`,
    interrupted: "Interrupted before a result came back", failed: "This look-up did not work", notFound: "Not found",
    found: (count: number, more?: boolean) => `Found ${more ? "at least " : ""}${count} ${count === 1 ? "product" : "products"}`,
    noProducts: "No matching products", at: (time: string) => `read at ${time}`, soldOut: "out of stock",
    stores: { hcmc: "Ho Chi Minh City", hanoi: "Hanoi" } as Record<string, string>,
    sizes: (sizes: string, chart?: string) => `Size ${sizes}${chart ? ` from the ${chart} chart` : ""}`,
    noSize: (chart?: string) => `No size matches${chart ? ` in the ${chart} chart` : ""}`,
    fit: { fits: "It fits", does_not_fit: "It does not fit", unknown: "Not enough data to be sure" } as Record<string, string>,
    orders: (count: number) => `${count} recent ${count === 1 ? "order" : "orders"}`, noOrders: "This account has no orders", signIn: "Sign in to see your orders",
    prepared: "Waiting for you to confirm, not in the cart yet", notPrepared: "Nothing was added to the cart", handedOver: "The link to staff is open",
  },
};

export const readingQuestion = (locale: Locale) => words[locale].reading;
export const correctedNote = (locale: Locale, count: number) => words[locale].corrected(count);

function result(step: AssistantStep, locale: Locale) {
  const copy = words[locale];
  const names = step.names?.join(", ");
  if (step.state === "failed") return step.tool === "propose_cart_item" ? copy.notPrepared : copy.failed;
  switch (step.tool) {
    case "search_products":
    case "bike_filter":
      return step.found ? copy.found(step.found, step.more) : copy.noProducts;
    case "get_store_stock":
      if (!step.stores) return copy.notFound;
      return [names, step.options && optionText(step.options, locale),
        Object.entries(step.stores).map(([store, count]) => `${copy.stores[store] ?? store}: ${count || copy.soldOut}`).join(", ")].filter(Boolean).join(" · ");
    case "find_size":
      return step.sizes?.length ? copy.sizes(step.sizes.join(", "), names) : copy.noSize(names);
    case "check_part_fit":
      return copy.fit[step.fit ?? "unknown"];
    case "get_my_orders":
      return step.sign_in ? copy.signIn : step.found ? copy.orders(step.found) : copy.noOrders;
    case "propose_cart_item":
      return copy.prepared;
    case "handover_to_staff":
      return copy.handedOver;
    default:
      return names || copy.notFound;
  }
}

function Steps({ steps, corrected, ended, locale }: AnswerTrace & { locale: Locale }) {
  const copy = words[locale];
  const waiting = !ended && steps.every((step) => step.state);
  return <Trace role="list">
    {steps.map((step) => {
      const running = !step.state && !ended;
      const time = step.at && new Date(step.at).toLocaleTimeString(locale, { timeZone: "Asia/Ho_Chi_Minh", hour: "2-digit", minute: "2-digit" });
      return <TraceLine key={step.step} role="listitem" className="items-start" data-state={step.state ?? (running ? "running" : "interrupted")}
        status={running ? "running" : step.state === "failed" ? "error" : undefined}>
        <TraceIcon className="mt-0.5">{running ? <Spinner aria-label={undefined} role={undefined} className="motion-reduce:animate-none" />
          : step.state === "done" ? <Check /> : step.state === "empty" ? <SearchX /> : step.state === "failed" ? <TriangleAlert /> : <CircleSlash />}</TraceIcon>
        <TraceTitle className="whitespace-normal">
          {stepNames[locale][step.tool]}{running ? "…" : <TraceDescription className="block text-foreground">
            {step.state ? [result(step, locale), time && copy.at(time)].filter(Boolean).join(" · ") : copy.interrupted}
          </TraceDescription>}
        </TraceTitle>
      </TraceLine>;
    })}
    {waiting && <TraceLine role="listitem" status="running">
      <TraceIcon><Spinner aria-label={undefined} role={undefined} className="motion-reduce:animate-none" /></TraceIcon>
      <TraceTitle className="whitespace-normal">{steps.length ? copy.writing : copy.reading}</TraceTitle>
    </TraceLine>}
    {corrected > 0 && <TraceLine role="listitem" className="items-start">
      <TraceIcon className="mt-0.5"><PencilLine /></TraceIcon>
      <TraceTitle className="whitespace-normal text-foreground">{copy.corrected(corrected)}</TraceTitle>
    </TraceLine>}
  </Trace>;
}

/** Open while the answer is being made, then one line that opens again. */
export function AssistantTrace(props: AnswerTrace & { locale: Locale }) {
  const { steps, corrected, ended, locale } = props;
  const copy = words[locale];
  if (!ended) return <Steps {...props} />;
  if (!steps.length && !corrected) return null;
  const looked = steps.filter((step) => step.state).length;
  return <TraceCollapsible>
    <TraceCollapsibleTrigger>
      <TraceLine><TraceTitle className="whitespace-normal">
        {[copy.closed(looked), ended !== "done" && copy[ended], corrected > 0 && copy.corrected(corrected)].filter(Boolean).join(" · ")}
      </TraceTitle></TraceLine>
    </TraceCollapsibleTrigger>
    <TraceCollapsibleContent><Steps {...props} /></TraceCollapsibleContent>
  </TraceCollapsible>;
}
