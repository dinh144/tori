import { useRef, useState } from "react";
import { Link, useLocation } from "react-router";
import { formatPrice, shopTime, type Locale } from "./api";
import { RecallWarning } from "./recall";
import { BirdMark } from "./bird-mark";
import { useCart } from "./cart";
import { NewChat, type Filters } from "./chat";
import { Handover, Talk } from "./chat-talk";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { Poster } from "./media";
import { optionText } from "./variant-choices";
import { day } from "./warranty";

const styles = {
  city: ["Thành phố", "City"], road: ["Đường trường", "Road"],
  mtb: ["Địa hình", "Trail"], gravel: ["Đường sỏi", "Gravel"],
  "e-bike": ["Xe điện", "E-bike"], kids: ["Trẻ em", "Kids"], folding: ["Xe gấp", "Folding"],
};
type Choice = { sku: string; slug: string; name: string; options: Record<string, string>; unit_vnd: number; poster_path: string | null };
type Proposal = Pick<Choice, "sku" | "options" | "unit_vnd"> & { id: string; expires_at: string; quantity: number; previous_quantity: number };
const states = {
  pending: ["Đang chờ thanh toán", "Awaiting payment"], checking: ["Đang kiểm tra", "Checking payment"],
  kept: ["Đã xác nhận", "Confirmed"], closed: ["Đã đóng", "Closed"],
};
type Status = { status: keyof typeof states; eta: string | null };

async function send<T>(body: object, path = "/api/chat"): Promise<T> {
  const response = await fetch(path, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  if (response.status === 409 && (await response.json()).detail === "bot_paused") throw "bot_paused";
  if (!response.ok) throw response.status;
  return response.json();
}

export function Assistant({ locale }: { locale: Locale }) {
  const { invalidate } = useCart();
  const { state } = useLocation();
  const threadId = typeof state?.threadId === "string" ? state.threadId : undefined;
  const filter = useRef<HTMLFormElement>(null);
  const vi = locale === "vi";
  const language = vi ? 0 : 1;
  const money = (value: number) => formatPrice(value, locale, "VND");
  const [busy, setBusy] = useState(false);
  const [choices, setChoices] = useState<Choice[]>();
  const [proposal, setProposal] = useState<Proposal>();
  const [added, setAdded] = useState("");
  const [error, setError] = useState("");
  const [order, setOrder] = useState<Status>();
  const [shoppingChat, setShoppingChat] = useState<string[]>([]);

  function getFilters(): Filters | undefined {
    if (!filter.current) return;
    const values = new FormData(filter.current);
    const style = String(values.get("style") || "city");
    const size = String(values.get("size") || "M").trim();
    const budget_vnd = Number(values.get("budget") || Number.MAX_SAFE_INTEGER);
    if (size && Number.isSafeInteger(budget_vnd) && budget_vnd > 0) return { locale, style, size, budget_vnd };
  }

  function reset() {
    setChoices(undefined);
    setProposal(undefined);
    setAdded("");
    setError("");
    setShoppingChat([]);
  }

  async function run(action: () => Promise<void>, checkingOrder = false) {
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (code) {
      if (checkingOrder) {
        setError(vi ? "Không tìm thấy đơn trong tài khoản này. Hãy kiểm tra mã đơn và đăng nhập." : "No matching order in this account. Check the order ID and sign in.");
      } else if (code === "bot_paused") {
        reset();
        setError(vi ? "Trợ lý đã dừng trong cuộc trò chuyện này. Hãy quay lại trang hỗ trợ." : "The assistant is paused for this conversation. Return to support.");
      } else if (code === 409 || code === 404 || code === 401) {
        reset();
        setError(vi ? "Lựa chọn không còn hiệu lực. Tìm lại xe và xác nhận thông tin mới." : "This selection is no longer valid. Find a bike again and confirm the updated details.");
      } else {
        setError(vi ? "Chưa nhận được phản hồi. Vui lòng thử lại." : "No response yet. Please try again.");
      }
    } finally {
      setBusy(false);
    }
  }

  return <section className="assistant">
    <section className="assistant-main" aria-labelledby="assistant-chat-heading">
      <header><h2 id="assistant-chat-heading">{vi ? "Trò chuyện với AI Tori" : "Chat with Tori AI"}</h2><NewChat locale={locale} /></header>
      <Talk locale={locale} threadId={threadId} getFilters={getFilters} chosen={shoppingChat} />
    </section>
    <div className="assistant-filter">
      <div className="guide-label"><BirdMark />{vi ? "Trợ lý Tori" : "Tori assistant"}</div>
      <h1>{vi ? "Bạn thích đạp xe ở đâu?" : "Where do you ride?"}</h1>
      <form ref={filter} onChange={reset} onSubmit={(event) => {
        event.preventDefault();
        const values = new FormData(event.currentTarget);
        const style = String(values.get("style")) as keyof typeof styles;
        const size = String(values.get("size")).trim();
        const budget_vnd = Number(values.get("budget"));
        void run(async () => {
          const bikes = await send<Choice[]>({ intent: "recommend", locale, style, size, budget_vnd, thread_id: threadId });
          reset();
          setChoices(bikes);
          setShoppingChat([
            [styles[style][language], size, money(budget_vnd)].join(" · "),
            ...bikes.map((bike) => [bike.name, bike.sku, money(bike.unit_vnd)].join(" · ")),
          ]);
        });
      }}>
        <label>{vi ? "Kiểu xe" : "Ride style"}
          <NativeSelect name="style" disabled={busy}>{Object.entries(styles).map(([key, names]) =>
            <NativeSelectOption key={key} value={key}>{names[language]}</NativeSelectOption>)}</NativeSelect>
        </label>
        <label>{vi ? "Cỡ khung" : "Frame size"}<Input required maxLength={100} name="size" defaultValue="M" disabled={busy} /></label>
        <label>{vi ? "Ngân sách tối đa (VND)" : "Maximum budget (VND)"}
          <Input name="budget" required type="number" min="1" max={Number.MAX_SAFE_INTEGER} inputMode="numeric" disabled={busy} />
        </label>
        <small>{vi ? "Tori chỉ đối chiếu nhãn cỡ xe. " : "Tori matches size labels only. "}<Link to="/fit">{vi ? "Tra bảng cỡ xe" : "Check size charts"}</Link></small>
        <Button type="submit" disabled={busy}>{vi ? "Tìm xe" : "Find a bike"}</Button>
      </form>
      <details>
        <summary>{vi ? "Theo dõi đơn của tôi" : "Track my order"}</summary>
        <form onChange={() => setOrder(undefined)} onSubmit={(event) => {
          event.preventDefault();
          const order_id = new FormData(event.currentTarget).get("order");
          setOrder(undefined);
          void run(async () => setOrder(await send<Status>({ intent: "status", order_id })), true);
        }}>
          <Link to="/account">{vi ? "Đăng nhập để xem mã đơn" : "Sign in to find your order ID"}</Link>
          <label>{vi ? "Mã đơn" : "Order ID"}<Input name="order" required disabled={busy} /></label>
          <Button type="submit" variant="outline" disabled={busy}>{vi ? "Xem trạng thái" : "Check status"}</Button>
          {order && <p role="status">{states[order.status][language]} · {order.eta
            ? (vi ? "Dự kiến " : "Expected ") + day(order.eta, locale)
            : (vi ? "Chưa có ngày dự kiến" : "No ETA available")}</p>}
        </form>
      </details>
      {!!shoppingChat.length && <Handover summary={shoppingChat} locale={locale} threadId={threadId} />}
      {error && <p role="alert">{error}</p>}
    </div>
    {choices && <div className="bike-answers" aria-live="polite" aria-busy={busy}>
      {choices?.length === 0 && <p>{vi ? "Không có xe phù hợp đang còn hàng. Thử kiểu xe hoặc ngân sách khác." : "No matching bikes in stock. Try another ride style or budget."}</p>}
      {choices?.map((bike) => {
        const review = proposal?.sku === bike.sku ? proposal : undefined;
        const item = review ?? bike;
        return <article key={bike.sku}>
          <Poster name={bike.name} locale={locale} path={bike.poster_path ?? undefined} />
          <div className="bike-answer">
            <h2><Link to={"/bikes/" + bike.slug}>{bike.name}</Link></h2>
            <p>{vi ? "Còn hàng" : "In stock"}: {optionText(item.options, locale)} · {bike.sku}</p>
            <strong>{money(item.unit_vnd)}</strong>
            <RecallWarning slug={bike.slug} locale={locale} />
            {review ? <>
              <p>{vi ? "Thêm 1 xe · Tổng số xe này trong giỏ" : "Add 1 · New quantity in cart"} {review.previous_quantity + review.quantity}</p>
              <small>{vi ? "Xác nhận trước " : "Confirm before "}{shopTime(review.expires_at, locale)}</small>
              <Button disabled={busy} onClick={() => void run(async () => {
                await send({ confirmed: true }, "/api/chat/proposals/" + review.id + "/confirm");
                invalidate();
                setAdded(bike.sku);
                setProposal(undefined);
              })}>{vi ? "Xác nhận thêm vào giỏ" : "Confirm add to cart"}</Button>
              <Button variant="outline" disabled={busy} onClick={() => setProposal(undefined)}>{vi ? "Bỏ qua" : "Dismiss"}</Button>
            </> : added === bike.sku ? <p role="status">{vi ? "Đã thêm vào giỏ" : "Added to cart"}</p>
              : <Button disabled={busy} onClick={() => void run(async () => {
                setProposal(await send<Proposal>({ intent: "propose", sku: bike.sku, quantity: 1, thread_id: threadId }));
              })}>{vi ? "Xem lại trước khi thêm" : "Review before adding"}</Button>}
          </div>
        </article>;
      })}
    </div>}
  </section>;
}
