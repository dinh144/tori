import { useCallback, useEffect, useId, useRef, useState, useSyncExternalStore } from "react";
import type { FormEvent, ReactNode } from "react";
import { ChevronDown } from "lucide-react";
import { Link } from "react-router";
import { formatPrice, orderCode, type Locale } from "./api";
import { RecallWarning } from "./recall";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle } from "./components/ui/alert-dialog";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { Label } from "./components/ui/label";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { ConfirmButton } from "./confirm-button";
import { ConnectionLost, type Connection } from "./counter-connection";
import { CashInput } from "./cash-input";
import { cashDigits, emptyCart, groupDigits, loadCart, maxLines, maxQuantity, saveCart, withItem, withSaleCart, type CounterCart, type CounterItem } from "./counter-cart";
import { NoNamesHint } from "./no-names-hint";
import { StoreSelect, type Store } from "./staff-desk-controls";
import { request, RequestError, useAdminData } from "./staff-request";
import { saved } from "./staff-saved";
import { ErrorState, Loading, Nothing, PageHeader, show, WaitButton } from "./states";
import { useScans } from "./use-scans";
import { optionText } from "./variant-choices";
import "./counter.css";

type Shift = {
  id: string; opened_at: string; opened_by: string; opening_vnd: number; closed_at: string | null; closed_by: string | null;
  counted_vnd: number | null; expected_vnd: number | null; difference_vnd: number | null; note: string | null;
  takings: { counter: number; pickups: number; deliveries: number; paid_back: number } | null;
};
type Till = { shift: Shift | null; past: Shift[] };
type Sold = { order_id: string; total_minor: number; received_minor: number; change_minor: number };
type Price = { of: string; total_minor?: number; discount_minor?: number; units?: Record<string, number>; problem?: string; /** The try that got no answer. */ lost?: number };

const problems: Record<string, { vi: string; en: string }> = {
  till_closed: { vi: "Ca bán hàng đã đóng. Hãy mở ca trước khi thu tiền.", en: "The shift is closed. Open a shift before you take cash." },
  till_open: { vi: "Một đồng nghiệp vừa mở ca cho cửa hàng này.", en: "A colleague has just opened the shift of this store." },
  stock_unavailable: { vi: "Cửa hàng này không còn đủ hàng cho giỏ. Hãy giảm số lượng hoặc bỏ món đó.", en: "This store no longer has enough stock for the cart. Lower the quantity or remove the item." },
  price_unverified: { vi: "Một món trong giỏ chưa có giá bán.", en: "An item in the cart has no price yet." },
  unknown_sku: { vi: "Không tìm thấy một món trong giỏ. Hãy bỏ món đó.", en: "An item in the cart was not found. Remove it." },
  counter_price_changed: { vi: "Giá vừa thay đổi. Hãy xem lại tổng tiền và nói với khách trước khi thu.", en: "The price has just changed. Check the total and tell the customer before you take the cash." },
  cash_short: { vi: "Khách đưa chưa đủ tiền.", en: "The cash received is less than the total." },
  cash_ineligible: { vi: "Giỏ này không còn khoản nào phải thu, nên không bán tại quầy được.", en: "Nothing is left to pay for this cart, so it cannot be sold at the desk." },
  discount_unavailable: { vi: "Mã giảm giá không dùng được. Hãy bỏ mã đó.", en: "The discount code cannot be used. Remove it." },
  discount_not_stackable: { vi: "Các mã giảm giá này không dùng chung được.", en: "These discount codes cannot be used together." },
  barcode_taken: { vi: "Mã vạch này đã thuộc về một món khác.", en: "This bar code already belongs to another item." },
  staff_access_required: { vi: "Phiên đăng nhập đã hết. Hãy đăng nhập lại; giỏ hàng vẫn được giữ.", en: "Your session has ended. Sign in again; the cart is kept." },
  session_required: { vi: "Phiên đăng nhập đã hết. Hãy đăng nhập lại; giỏ hàng vẫn được giữ.", en: "Your session has ended. Sign in again; the cart is kept." },
};
const other = { vi: "Chưa ghi nhận được. Hãy kiểm tra lại thông tin đã nhập.", en: "This was not recorded. Check what you entered." };
const problemText = (code: string | undefined, locale: Locale) => (problems[code ?? ""] ?? other)[locale];

function watchNetwork(changed: () => void) {
  window.addEventListener("online", changed);
  window.addEventListener("offline", changed);
  return () => { window.removeEventListener("online", changed); window.removeEventListener("offline", changed); };
}
const useOnline = () => useSyncExternalStore(watchNetwork, () => navigator.onLine);

const time = (value: string, locale: Locale) => new Intl.DateTimeFormat(locale === "vi" ? "vi-VN" : "en-US", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(value));
const shiftTime = (value: string, locale: Locale) => new Intl.DateTimeFormat(locale, { timeStyle: "short", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(value));
const itemName = (item: CounterItem, locale: Locale) => (locale === "vi" ? item.name_vi : item.name_en) ?? item.sku;

function CounterHeading({ locale, chrome, store, shift, action }: { locale: Locale; chrome?: ReactNode; store?: ReactNode; shift?: Shift | null; action?: ReactNode }) {
  const vi = locale === "vi";
  return <div className="counter-heading">
    {chrome}
    <PageHeader title={vi ? "Bán tại quầy" : "Counter sales"} />
    {store && <div className="counter-context">
      {store}
      {shift && <p>{vi ? "Ca đang mở" : "Shift open"} · {shiftTime(shift.opened_at, locale)}</p>}
    </div>}
    {action}
  </div>;
}

function CounterLoad({ locale, error, retry }: { locale: Locale; error?: boolean; retry: () => void }) {
  const vi = locale === "vi";
  return error ? <ErrorState title={vi ? "Không tải được quầy." : "Couldn’t load the counter."}
    action={<Button variant="outline" onClick={retry}>{vi ? "Thử lại" : "Retry"}</Button>} />
    : <Loading locale={locale} rows={2} />;
}

export function CounterSales({ locale, email, admin, desktop = false, chrome, connection }: { locale: Locale; email: string; admin: boolean; desktop?: boolean; chrome?: ReactNode; connection?: Connection }) {
  const vi = locale === "vi";
  const { data: stores, error, retry } = useAdminData<Store[]>("/admin/desk-stores");
  const [chosen, setChosen] = useState<number>();
  const store = stores?.find((row) => row.id === chosen) ?? stores?.[0];
  if (!stores || !store) return <div className="counter">
    <CounterHeading locale={locale} chrome={chrome} />
    {connection?.lost ? <ConnectionLost locale={locale} {...connection} /> : stores ? <Nothing>{vi ? "Chưa có cửa hàng cho tài khoản này." : "No store is assigned to this account."}</Nothing>
      : <CounterLoad locale={locale} error={error} retry={retry} />}
  </div>;
  const storeName = vi ? store.name_vi : store.name_en;
  const storeControl = stores.length > 1 ? <StoreSelect stores={stores} value={store.id} setValue={setChosen} locale={locale} />
    : <strong>{storeName}</strong>;
  return <Desk key={`${email} ${store.id}`} locale={locale} store={store.id} storeName={storeName} storeControl={storeControl} chrome={chrome} connection={connection}
    place={`tori-counter ${email} ${store.id}`} admin={admin} desktop={desktop} />;
}

function Desk({ locale, store, storeName, storeControl, chrome, connection, place, admin, desktop }: { locale: Locale; store: number; storeName: string; storeControl: ReactNode; chrome?: ReactNode; connection?: Connection; place: string; admin: boolean; desktop: boolean }) {
  const vi = locale === "vi";
  const shiftPanel = useId();
  const [showShift, setShowShift] = useState(false);
  const [version, setVersion] = useState(0);
  const { data, error, setData } = useAdminData<Till>(`/admin/till/${store}?v=${version}`);
  const reload = useCallback(() => setVersion((value) => value + 1), []);
  const lost = connection?.lost && <ConnectionLost locale={locale} {...connection} />;
  return <div className="counter">
    <CounterHeading locale={locale} chrome={chrome} store={storeControl} shift={data?.shift}
      action={data?.shift && <Button className="counter-shift-toggle" variant="outline" aria-expanded={showShift} aria-controls={shiftPanel}
        onClick={() => setShowShift(!showShift)}>{vi ? "Ca bán hàng" : "Shift"} <ChevronDown aria-hidden="true" /></Button>} />
    {data ? <>
      {!data.shift && lost}
      <div id={shiftPanel} className="counter-till" hidden={!!data.shift && !showShift}>
        <TillCount key={data.shift?.id ?? "closed"} locale={locale} store={store} storeName={storeName} shift={data.shift}
          setTill={(till) => { setShowShift(false); setData(till); }} reload={reload} />
        <PastShifts locale={locale} shifts={data.past} />
      </div>
      {data.shift && <Sale locale={locale} store={store} storeName={storeName} connection={connection} place={place} admin={admin} reload={reload} desktop={desktop} />}
    </> : lost || <CounterLoad locale={locale} error={error} retry={reload} />}
  </div>;
}

const ignoreScan = () => {};

/** The figures of a question. They are drawn as a table; the text below says them once for a screen reader. */
function Amounts({ rows }: { rows: [string, string, boolean?][] }) {
  return <dl className="counter-amounts" aria-hidden="true">{rows.map(([name, value, main]) =>
    <div key={name} data-main={main}><dt>{name}</dt><dd>{value}</dd></div>)}</dl>;
}
const spoken = (rows: [string, string, boolean?][]) => <span className="sr-only">{rows.map(([name, value]) => `${name}: ${value}. `).join("")}</span>;

/** Opens the shift with the cash in the till, or counts it at the end. */
function TillCount({ locale, store, storeName, shift, setTill, reload }: { locale: Locale; store: number; storeName: string; shift: Shift | null; setTill: (till: Till) => void; reload: () => void }) {
  const vi = locale === "vi";
  const [amount, setAmount] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const typed = cashDigits(amount);
  // There is nothing to scan before the shift is open, and a code must not become the cash at the start.
  useScans(shift ? undefined : ignoreScan);

  async function send(path: string, body: object) {
    setBusy(true);
    setProblem("");
    try {
      setTill(await request<Till>(path, { method: "POST", body: JSON.stringify(body) }));
    } catch (failure) {
      // A lost answer or a colleague's count: the page shows what the server holds.
      reload();
      setProblem(failure instanceof RequestError ? problemText(failure.code, locale) : vi ? "Không nhận được trả lời. Hãy xem lại ca trên trang này rồi thử lại." : "No answer. Check the shift on this page, then try again.");
    } finally {
      setBusy(false);
    }
  }

  if (!shift) return <section className="admin-panel" aria-labelledby="till-open">
    <h2 id="till-open">{vi ? "Mở ca bán hàng" : "Open a shift"}</h2>
    <p>{vi ? "Đếm tiền mặt trong két trước khi bán." : "Count the cash in the till before you sell."}</p>
    <form className="counter-open" onSubmit={(event) => { event.preventDefault(); void send(`/admin/till/${store}`, { opening_vnd: Number(typed) }); }}>
      <CashInput locale={locale} name="opening" label={vi ? "Tiền mặt đầu ca (₫)" : "Cash at the start (₫)"} value={amount} setValue={setAmount} />
      <WaitButton type="submit" busy={busy} disabled={!typed} error={problem}>{vi ? "Mở ca" : "Open shift"}</WaitButton>
    </form>
  </section>;
  const money = (value: number) => formatPrice(value, locale, "VND");
  const count: [string, string, boolean?][] = [
    [vi ? "Cửa hàng" : "Store", storeName], [vi ? "Mở lúc" : "Opened", time(shift.opened_at, locale)],
    [vi ? "Đã đếm" : "Counted", money(Number(typed)), true],
  ];
  return <section className="admin-panel" aria-labelledby="till-close">
    <h2 id="till-close">{vi ? "Đếm tiền cuối ca" : "Count the till"}</h2>
    <p>{vi ? "Mở lúc" : "Opened"} {time(shift.opened_at, locale)} · {shift.opened_by} · {vi ? "đầu ca" : "at the start"} {formatPrice(shift.opening_vnd, locale, "VND")}</p>
    {shift.expected_vnd != null && shift.takings && <p>{vi ? "Tiền dự kiến khi tải trang" : "Expected cash when loaded"}: <strong>{money(shift.expected_vnd)}</strong></p>}
    <div className="staff-actions">
      <CashInput locale={locale} name="counted" label={vi ? "Tiền mặt đếm được (₫)" : "Cash counted (₫)"} value={amount} setValue={setAmount} />
      <Label className="grow">{vi ? "Ghi chú" : "Note"}<Input value={note} maxLength={500} aria-describedby="till-note-hint" onChange={(event) => setNote(event.target.value)} /></Label>
      <ConfirmButton locale={locale} disabled={busy || !typed} label={vi ? "Đóng ca" : "Close shift"}
        title={vi ? "Đóng ca bán hàng?" : "Close this shift?"} keep={vi ? "Đếm lại" : "Recount"} details={<Amounts rows={count} />}
        text={<>{spoken(count)}{vi ? "Sau khi đóng ca, mục Ca đã đóng sẽ hiện số tiền chênh lệch. Bạn sẽ không sửa được số tiền đã đếm." : "After closing, Closed shifts shows the difference. You cannot edit the count after closing."}</>}
        onConfirm={() => void send(`/admin/till/${store}/${shift.id}/close`, { counted_vnd: Number(typed), note })} />
    </div>
    <NoNamesHint id="till-note-hint" locale={locale} />
    {problem && <p role="alert">{problem}</p>}
  </section>;
}

function PastShifts({ locale, shifts }: { locale: Locale; shifts: Shift[] }) {
  const vi = locale === "vi";
  const heading = useRef<HTMLHeadingElement>(null);
  const history = useId();
  const [open, setOpen] = useState(false);
  const newest = shifts[0]?.id;
  const seen = useRef(newest);
  // The form that closed the shift is gone, so the reader goes on at its result.
  useEffect(() => {
    if (seen.current === newest) return;
    seen.current = newest;
    setOpen(true);
    requestAnimationFrame(() => heading.current?.focus());
  }, [newest]);
  if (!shifts.length) return null;
  const amount = (value: number | null | undefined) => value == null ? "—" : formatPrice(value, locale, "VND");
  return <section className="admin-panel counter-history" aria-labelledby={`${history}-heading`}>
    <h2 id={`${history}-heading`} ref={heading} tabIndex={-1}>
      <Button className="counter-shift-toggle" variant="ghost" aria-expanded={open} aria-controls={history} onClick={() => setOpen(!open)}>
        {vi ? "Ca đã đóng" : "Closed shifts"} <ChevronDown aria-hidden="true" />
      </Button>
    </h2>
    <ul id={history} className="counter-shifts" hidden={!open}>{shifts.map((row) => <li key={row.id}><details>
      <summary><span>{time(row.opened_at, locale)}</span><span>{vi ? "Chênh lệch" : "Difference"} <strong>{amount(row.difference_vnd)}</strong></span></summary>
      <p>{time(row.opened_at, locale)} – {row.closed_at && time(row.closed_at, locale)}<br />{vi ? "mở" : "opened by"} {row.opened_by} · {vi ? "đóng" : "closed by"} {row.closed_by}</p>
      <dl>{([
        [vi ? "Đầu ca" : "Start", row.opening_vnd], [vi ? "Bán tại quầy" : "Counter sales", row.takings?.counter],
        [vi ? "Khách nhận đơn web" : "Web pickups", row.takings?.pickups], [vi ? "Tiền giao hàng" : "Deliveries", row.takings?.deliveries],
        [vi ? "Đã trả lại khách" : "Paid back", row.takings?.paid_back], [vi ? "Phải có" : "Expected", row.expected_vnd],
        [vi ? "Đếm được" : "Counted", row.counted_vnd],
      ] as [string, number | null | undefined][]).map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{amount(value)}</dd></div>)}</dl>
      {row.note && <p>{row.note}</p>}
    </details></li>)}</ul>
  </section>;
}

function Sale({ locale, store, storeName, connection, place, admin, reload, desktop }: { locale: Locale; store: number; storeName: string; connection?: Connection; place: string; admin: boolean; reload: () => void; desktop: boolean }) {
  const vi = locale === "vi";
  const paymentForm = useId();
  const short = useId();
  const online = useOnline();
  const [{ cart, received, contact }, setDraft] = useState(() => withSaleCart(undefined, loadCart(place)));
  const setCart = useCallback((change: (cart: CounterCart) => CounterCart) => {
    setDraft((draft) => withSaleCart(draft, change(draft.cart)));
  }, []);
  const setReceived = (received: string) => setDraft((draft) => ({ ...draft, received }));
  const setContact = (contact: { name: string; email: string; phone: string }) => setDraft((draft) => ({ ...draft, contact }));
  const [price, setPrice] = useState<Price>();
  const [tries, setTries] = useState(0);
  const [asking, setAsking] = useState(false);
  const [looking, setLooking] = useState(0);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [sold, setSold] = useState<Sold>();
  const search = useRef<HTMLInputElement>(null);
  const done = useRef<HTMLHeadingElement>(null);
  const sending = useRef(false);
  const wanted = String(new URLSearchParams([["locale", locale], ...cart.lines.flatMap(({ sku, quantity }) => [["sku", sku], ["quantity", String(quantity)]]), ...cart.codes.map((code) => ["discount_code", code])]));

  useEffect(() => { saveCart(place, cart); }, [place, cart]);
  // Two tabs show one cart: with a key each kept from before, the sale of the second would count as the first one again.
  useEffect(() => {
    const changed = (event: StorageEvent) => {
      if (event.key !== place && event.key !== null) return;
      const stored = loadCart(place);
      setAsking(false);
      // Cleared browser data must not make the clerk forget a sale whose answer is still unknown.
      setCart((old) => event.key === null && old.sent ? old : stored);
    };
    window.addEventListener("storage", changed);
    return () => window.removeEventListener("storage", changed);
  }, [place, setCart]);
  useEffect(() => { if (sold) done.current?.focus(); }, [sold]);
  // The counter app reached the shop again: ask for the price once more.
  useEffect(() => {
    const again = () => setTries((value) => value + 1);
    window.addEventListener("counter-retry", again);
    return () => window.removeEventListener("counter-retry", again);
  }, []);
  useEffect(() => {
    if (!cart.lines.length || cart.sent || !online) return;
    const controller = new AbortController();
    void request<{ total_minor: number; discount_minor: number; units: Record<string, number> }>(`/admin/counter/${store}/quote?${wanted}`, { signal: controller.signal })
      .then((answer) => setPrice({ of: wanted, ...answer }), (failure: unknown) => {
        if (controller.signal.aborted) return;
        setPrice(failure instanceof RequestError && failure.status < 500 ? { of: wanted, problem: problemText(failure.code, locale) } : { of: wanted, lost: tries });
      });
    return () => controller.abort();
  }, [wanted, store, online, cart.sent, cart.lines.length, tries, locale]);

  const now = price?.of === wanted ? price : undefined;
  const total = now?.total_minor;
  const paid = Number(cashDigits(received));
  const change = total === undefined || !received ? undefined : paid - total;
  const cut = !online || now?.lost !== undefined;
  const canPay = !cut && !busy && !cart.sent && looking === 0 && change !== undefined && change >= 0;
  const money = (value: number) => formatPrice(value, locale, "VND");

  // From the newest cart: a scan may have been added since the page was drawn.
  const edit = (change: (old: CounterCart) => CounterCart) => { setSold(undefined); setProblem(""); setCart((old) => ({ ...change(old), over: undefined })); };
  const add = useCallback((item: CounterItem) => {
    setSold(undefined);
    setProblem("");
    // The sum changes, so the question about the cash is an old one.
    setAsking(false);
    setCart((old) => old.sent ? old : withItem(old, item));
  }, [setCart]);
  /** A scan without an answer yet: a sale now would leave its item unpaid. */
  const look = useCallback((change: 1 | -1) => {
    setLooking((count) => count + change);
    setAsking(false);
  }, []);

  function finish(result: Sold) {
    setSold(result);
    setCart(emptyCart);
    setProblem("");
    reload();
  }

  /** After a lost answer only the server knows whether the sale was recorded. */
  async function check() {
    setBusy(true);
    try {
      finish(await request<Sold>(`/admin/counter/${store}/sales/${cart.key}`));
    } catch (failure) {
      if (failure instanceof RequestError && failure.code === "sale_not_found") {
        setCart((old) => ({ ...old, sent: false }));
        setProblem(vi ? "Lần bán vừa rồi chưa được ghi nhận. Giỏ hàng vẫn còn; hãy thu tiền lại trên trang này." : "The last sale was not recorded. The cart is still here; take the payment again on this page.");
      } else setProblem(failure instanceof RequestError && [401, 403].includes(failure.status) ? problemText(failure.code, locale) : vi ? "Vẫn chưa kết nối được. Hãy thử lại." : "Still no connection. Try again.");
    } finally {
      setBusy(false);
    }
  }

  async function pay() {
    if (sending.current || !canPay || total === undefined) return;
    const sent = { ...cart, sent: true };
    // Before the request: a page closed now must still ask what became of it.
    if (!saveCart(place, sent)) {
      setAsking(false);
      setProblem(vi ? "Không thể lưu giao dịch này trên thiết bị. Hãy khôi phục bộ nhớ trước khi thử lại." : "Cannot save this sale on this device. Restore storage before trying again.");
      return;
    }
    sending.current = true;
    setAsking(false);
    setBusy(true);
    setProblem("");
    setCart(() => sent);
    try {
      finish(await request<Sold>(`/admin/counter/${store}/sales`, {
        method: "POST", headers: { "Idempotency-Key": cart.key },
        body: JSON.stringify({ locale, lines: cart.lines.map(({ sku, quantity }) => ({ sku, quantity })), discount_codes: cart.codes, total_minor: total, received_minor: paid, ...contact }),
      }));
    } catch (failure) {
      if (failure instanceof RequestError && failure.code === "counter_sale_recorded") await check();
      else if (failure instanceof RequestError && failure.status < 500) {
        setCart(() => ({ ...cart, sent: false }));
        setProblem(problemText(failure.code, locale));
        setTries((value) => value + 1);
        if (failure.code === "till_closed") reload();
      }
    } finally {
      sending.current = false;
      setBusy(false);
    }
  }

  const unknown = cart.sent && !busy;
  const units = cart.lines.reduce((sum, line) => sum + line.quantity, 0);
  const handover: [string, string, boolean?][] = [
    [vi ? "Tổng cộng" : "Total", money(total ?? 0)], [vi ? "Khách đưa" : "Cash received", money(paid)], [vi ? "Thối lại" : "Change", money(change ?? 0), true],
  ];
  return <>
    {sold && <section className="admin-panel counter-done" aria-labelledby="counter-done">
      <h2 id="counter-done" ref={done} tabIndex={-1}>{vi ? "Đã bán xong" : "Sale recorded"}</h2>
      <p className="counter-total">{vi ? "Thối lại" : "Change"} <strong>{money(sold.change_minor)}</strong></p>
      <p>{vi ? "Mã đơn hàng" : "Order ID"} {orderCode(sold.order_id)} · {vi ? "tổng" : "total"} {money(sold.total_minor)} · {vi ? "khách đưa" : "received"} {money(sold.received_minor)}</p>
      <div className="staff-actions">
        <Button onClick={() => { setSold(undefined); search.current?.focus(); }}>{vi ? "Khách tiếp theo" : "Next customer"}</Button>
        <Button variant="outline" render={<Link to={`/admin/orders/${sold.order_id}/receipt`} />}>{vi ? "Xem phiếu" : "View receipt"}</Button>
        {!desktop && <Button variant="outline" render={<Link to={`/admin/orders/${sold.order_id}`} />}>{vi ? "Mở đơn hàng" : "Open the order"}</Button>}
      </div>
    </section>}
    {(connection?.lost || cut && !unknown) && <ConnectionLost locale={locale} cart={!!cart.lines.length} busy={!!connection?.busy || online && now?.lost !== undefined && now.lost !== tries}
      retry={connection ? connection.retry : () => setTries((value) => value + 1)} />}
    {unknown && <div role="alert" className="notice"><p>{vi ? "Chưa biết lần bán vừa rồi đã được ghi nhận hay chưa. Đừng bán lại giỏ này trước khi kiểm tra." : "It is not known whether the last sale was recorded. Check before you sell this cart again."}</p>
      <Button disabled={busy} onClick={() => void check()}>{vi ? "Kiểm tra" : "Check"}</Button></div>}
    <div className="counter-desk">
      <ItemSearch locale={locale} store={store} admin={admin} add={add} look={look} looking={looking > 0} input={search}
        locked={cart.sent} quiet={!!sold || !!cart.over} first={!sold && !cart.lines.length} desktop={desktop} />
      <section className="admin-panel counter-basket" aria-labelledby="counter-cart">
        <div className="counter-basket-head">
          <h2 id="counter-cart">{vi ? "Giỏ hàng" : "Cart"}{!!units && ` (${units})`}</h2>
          {!!cart.lines.length && !cart.sent && <ConfirmButton locale={locale} variant="ghost" disabled={busy || looking > 0} label={vi ? "Xóa giỏ" : "Clear cart"}
            title={vi ? "Xóa giỏ hàng?" : "Clear cart?"} keep={vi ? "Giữ giỏ" : "Keep cart"}
            text={<>{vi ? `Sẽ bỏ ${units} món và các mã giảm giá.` : `This removes ${units} ${units === 1 ? "item" : "items"} and any discount codes.`}{total !== undefined && ` ${vi ? "Tổng cộng" : "Total"}: ${money(total)}.`}</>}
            onConfirm={() => { edit(emptyCart); search.current?.focus(); }} />}
        </div>
        {!cart.lines.length ? <Nothing>{vi ? "Giỏ trống. Quét món đầu tiên." : "Cart empty. Scan the first item."}</Nothing> : <>
          <div className="counter-ticket">
            <ul className="counter-lines">{cart.lines.map((line) => {
              const unit = now?.units?.[line.sku] ?? line.unit_vnd;
              return <li key={line.sku}>
                <strong>{itemName(line, locale)}</strong><span className="counter-sum">{money(unit * line.quantity)}</span>
                <RecallWarning slug={line.slug} locale={locale} />
                <small>{[line.sku, optionText(line.options, locale)].filter(Boolean).join(" · ")}</small>
                <div className="counter-quantity"><span>{money(unit)} ×</span>
                  <label><span className="sr-only">{vi ? "Số lượng" : "Quantity"} {line.sku}</span><NativeSelect value={line.quantity} disabled={cart.sent} onChange={(event) => { const quantity = Number(event.target.value); edit((old) => ({ ...old, lines: old.lines.map((row) => row.sku === line.sku ? { ...row, quantity } : row) })); }}>
                    {Array.from({ length: maxQuantity }, (_, index) => <NativeSelectOption key={index} value={index + 1}>{index + 1}</NativeSelectOption>)}
                  </NativeSelect></label>
                  <Button variant="ghost" disabled={cart.sent} aria-label={`${vi ? "Bỏ" : "Remove"} ${line.sku}`} onClick={() => edit((old) => {
                    const lines = old.lines.filter((row) => row.sku !== line.sku);
                    return lines.length ? { ...old, lines } : emptyCart();
                  })}>{vi ? "Bỏ" : "Remove"}</Button></div>
              </li>;
            })}</ul>
            {cart.over && <p role="alert">{vi ? `${cart.over.join(", ")} không được thêm: một đơn có tối đa ${maxLines} món khác nhau, mỗi món ${maxQuantity} cái. Hãy bán phần còn lại ở đơn sau.` : `${cart.over.join(", ")} was not added: one order holds at most ${maxLines} different items and ${maxQuantity} of each. Sell the rest in another order.`}</p>}
            {cart.lines.length === maxLines && <p>{vi ? `Một đơn có tối đa ${maxLines} món khác nhau.` : `One order holds at most ${maxLines} different items.`}</p>}
            <Codes locale={locale} cart={cart} edit={edit} />
            {!cart.sent && <details onInvalidCapture={(event) => { event.currentTarget.open = true; }}>
              <summary>{vi ? "Liên hệ của khách (không bắt buộc)" : "Customer contact (optional)"}</summary>
              <p>{vi ? "Có email thì khách nhận được liên kết để xem đơn, trả hàng và bảo hành. Chỉ ghi khi khách đồng ý." : "With an email the customer gets a link to the order, returns and warranty. Write it only if the customer agrees."}</p>
              <Label>{vi ? "Tên" : "Name"}<Input form={paymentForm} value={contact.name} maxLength={150} autoComplete="off" onChange={(event) => setContact({ ...contact, name: event.target.value })} /></Label>
              <Label>Email<Input form={paymentForm} type="email" value={contact.email} maxLength={254} autoComplete="off" onChange={(event) => setContact({ ...contact, email: event.target.value })} /></Label>
              <Label>{vi ? "Điện thoại" : "Phone"}<Input form={paymentForm} type="tel" value={contact.phone} maxLength={40} autoComplete="off" onChange={(event) => setContact({ ...contact, phone: event.target.value })} /></Label>
            </details>}
          </div>
          {now?.problem && <p role="alert">{now.problem}</p>}
          {cart.sent ? busy && <p role="status">{vi ? "Đang chờ cửa hàng trả lời…" : "Waiting for the shop…"}</p> : <>
            <form id={paymentForm} className="counter-tender" onSubmit={(event) => { event.preventDefault(); if (canPay) setAsking(true); }}>
              {!!now?.discount_minor && <p className="counter-total">{vi ? "Giảm giá" : "Discount"} <span>−{money(now.discount_minor)}</span></p>}
              <p className="counter-total" aria-live="polite">{vi ? "Tổng cộng" : "Total"} {total !== undefined ? <strong>{money(total)}</strong>
                : <span>{cut ? vi ? "Chờ kiểm tra giá" : "Awaiting price check" : now ? "—" : vi ? "Đang tính tổng…" : "Calculating total…"}</span>}</p>
              <div className="counter-field">
                <CashInput locale={locale} name="received" label={vi ? "Khách đưa (₫)" : "Cash received (₫)"} value={received} setValue={setReceived} problem={change !== undefined && change < 0 ? short : undefined} />
                <Button type="button" variant="outline" disabled={total === undefined} onClick={() => setReceived(groupDigits(String(total), locale))}>{vi ? "Đưa đủ" : "Exact cash"}</Button>
              </div>
              <div aria-live="polite">{change !== undefined && change < 0
                ? <p id={short} className="counter-short">{vi ? `Còn thiếu ${money(-change)}. Kiểm tra tiền khách đưa.` : `Short by ${money(-change)}. Check cash received.`}</p>
                : <p className="counter-total">{vi ? "Thối lại" : "Change"} <strong>{change === undefined ? "—" : money(change)}</strong></p>}</div>
            </form>
          </>}
          {problem && !busy && <p role="alert" ref={show}>{problem}</p>}
          {!cart.sent && <div className="counter-review">
            <Button type="submit" form={paymentForm} disabled={!canPay || connection?.lost}>{`${vi ? "Kiểm tra" : "Review"} ${total === undefined ? vi ? "tổng tiền" : "total" : money(total)}`}</Button>
          </div>}
        </>}
      </section>
    </div>
    <AlertDialog open={asking} onOpenChange={setAsking}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{vi ? "Xác nhận thu tiền" : "Confirm cash payment"}</AlertDialogTitle>
          <p className="counter-handover">{storeName} · {units} {vi ? "món" : units === 1 ? "item" : "items"}</p>
          <Amounts rows={handover} />
          <AlertDialogDescription>{spoken(handover)}{vi ? "Đơn sẽ được ghi là đã thanh toán và đã giao hàng." : "This marks the order paid and handed over."}</AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>{vi ? "Sửa số tiền" : "Edit amount"}</AlertDialogCancel>
          <AlertDialogAction type="button" variant="default" disabled={!canPay} onClick={() => void pay()}>{vi ? "Đã nhận tiền" : "Confirm receipt of cash"}</AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  </>;
}

function Codes({ locale, cart, edit }: { locale: Locale; cart: CounterCart; edit: (change: (old: CounterCart) => CounterCart) => void }) {
  const vi = locale === "vi";
  function apply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const code = String(new FormData(event.currentTarget).get("code")).trim().toUpperCase();
    event.currentTarget.reset();
    if (code && !cart.codes.includes(code)) edit((old) => ({ ...old, codes: [...old.codes, code] }));
  }
  return <>
    {cart.codes.length < 3 && !cart.sent && <details>
      <summary>{vi ? "Mã giảm giá" : "Discount code"}</summary>
      <form className="counter-field" onSubmit={apply}>
        <Label>{vi ? "Nhập mã" : "Enter a code"}<Input name="code" maxLength={80} autoComplete="off" /></Label>
        <Button type="submit" variant="outline">{vi ? "Dùng mã" : "Apply"}</Button>
      </form>
    </details>}
    {!!cart.codes.length && <div className="staff-actions">{cart.codes.map((code) => <Button key={code} variant="outline" disabled={cart.sent} onClick={() => edit((old) => ({ ...old, codes: old.codes.filter((row) => row !== code) }))}>{code} · {vi ? "Bỏ mã" : "Remove code"}</Button>)}</div>}
  </>;
}

/** A scanner types a code and presses Enter; a whole code goes straight into the cart. */
function ItemSearch({ locale, store, admin, add, look: count, looking, input, locked, quiet, first, desktop }: { locale: Locale; store: number; admin: boolean; add: (item: CounterItem) => void; look: (change: 1 | -1) => void; looking: boolean; input: React.RefObject<HTMLInputElement | null>; locked: boolean; quiet: boolean; /** Nothing is in the cart yet, so the search is the main action. */ first: boolean; desktop: boolean }) {
  const vi = locale === "vi";
  const label = vi ? "Quét mã hoặc nhập tên hàng" : "Scan a code or enter an item name";
  const [found, setFound] = useState<{ term: string; items: CounterItem[] }>();
  const [message, setMessage] = useState("");
  const [failed, setFailed] = useState("");
  const [busy, setBusy] = useState(false);
  /** Scans that did not reach the cart: they stay on the page until the clerk has read them. */
  const [missed, setMissed] = useState<{ term: string; reason: "pending" | "connection" | "unavailable" }[]>([]);
  const queue = useRef(Promise.resolve());
  const closed = useRef(locked);
  useEffect(() => { closed.current = locked; });

  const miss = (term: string, reason: (typeof missed)[number]["reason"]) => setMissed((old) => [...old, { term, reason }]);
  function put(item: CounterItem, term: string) {
    add(item);
    setMessage(vi ? `Đã thêm ${itemName(item, locale)}` : `Added ${itemName(item, locale)}`);
    setMissed((old) => { const index = old.findIndex((row) => row.term === term); return old.filter((_, place) => place !== index); });
  }
  const late = (term: string) => miss(term, "pending");

  /** Asks at once, but reads the answers in the order of the scans, so a slow one is neither passed nor lost. */
  function look(term: string, scanned = false) {
    setMessage("");
    setFailed("");
    count(1);
    const answer = request<CounterItem[]>(`/admin/counter/${store}/items?q=${encodeURIComponent(term)}`, { signal: AbortSignal.timeout(10_000) }).catch(() => undefined);
    return queue.current = queue.current.then(async () => {
      const items = await answer;
      count(-1);
      if (!items) return miss(term, "connection");
      const [whole, second] = items.filter((item) => item.exact);
      if (whole && !second && whole.available > 0) {
        if (closed.current) return late(term);
        put(whole, term);
        setFound(undefined);
        return;
      }
      setFound({ term, items });
      // A typed name is a search, a code is goods on the desk.
      if (scanned || /\d/.test(term) && (whole || !items.length)) miss(term, "unavailable");
    });
  }

  useScans((code) => {
    if (locked) late(code);
    else void look(code, true);
  });

  async function assign(event: FormEvent<HTMLFormElement>, barcode: string) {
    event.preventDefault();
    const sku = String(new FormData(event.currentTarget).get("sku")).trim();
    setBusy(true);
    setFailed("");
    try {
      await request("/admin/barcodes", { method: "PUT", body: JSON.stringify({ sku, barcode }) });
      saved(vi ? "Đã lưu mã vạch." : "Bar code saved.");
      await look(barcode);
    } catch (failure) {
      setFailed(failure instanceof RequestError && failure.code === "unknown_sku" ? vi ? "Không có món nào mang mã hàng này." : "No item has this item code." : problemText(failure instanceof RequestError ? failure.code : undefined, locale));
    } finally {
      setBusy(false);
    }
  }

  const missedCopy = {
    pending: (term: string) => vi ? `“${term}” chưa được thêm. Hãy quét lại khi lần bán vừa rồi xong.` : `“${term}” was not added. Scan it again when the last sale is done.`,
    connection: (term: string) => vi ? `Chưa tìm được “${term}”. Hãy kiểm tra kết nối rồi tìm lại.` : `Could not look up “${term}”. Check the connection, then try again.`,
    unavailable: (term: string) => vi ? `“${term}” chưa được thêm. Quét lại.` : `“${term}” was not added. Scan again.`,
  };
  return <section className="admin-panel counter-search" aria-label={vi ? "Tìm hàng" : "Find items"}>
    <form className="counter-field" role="search" onSubmit={(event) => {
      event.preventDefault();
      const term = input.current!.value.trim();
      // Emptied at once: the next scan must not be typed behind this one.
      input.current!.value = "";
      input.current!.focus();
      if (term) void look(term);
    }}>
      <div className="counter-scan-label">
        <Label htmlFor="counter-search">{label}</Label>
        {desktop && <kbd aria-hidden="true">{/Mac/.test(navigator.platform) ? "⌘K" : "Ctrl+K"}</kbd>}
      </div>
      <Input id="counter-search" ref={input} type="search" maxLength={128} autoComplete="off" autoFocus disabled={locked} />
      <Button type="submit" variant={first ? "default" : "outline"} disabled={locked}>{vi ? "Tìm" : "Search"}</Button>
    </form>
    <p className="counter-search-status" role="status">{looking ? vi ? "Đang tìm…" : "Searching…" : !quiet && message}</p>
    {failed && <p role="alert">{failed}</p>}
    {!!missed.length && <div className="notice"><div role="alert">{missed.map(({ term, reason }, index) => <p key={index}>{missedCopy[reason](term)}</p>)}</div>
      <Button variant="outline" onClick={() => { setMissed((old) => old.filter((row) => !missed.includes(row))); input.current?.focus(); }}>{vi ? "Đã xem" : "Got it"}</Button></div>}
    {found && (found.items.length ? <ul className="counter-lines">{found.items.map((item) => <li key={item.sku}>
      <div><strong>{itemName(item, locale)}</strong><RecallWarning slug={item.slug} locale={locale} /><small>{[item.sku, optionText(item.options, locale), formatPrice(item.unit_vnd, locale, "VND"), item.available ? `${vi ? "còn" : "in stock"} ${item.available}` : vi ? "hết hàng ở cửa hàng này" : "out of stock at this store"].filter(Boolean).join(" · ")}</small></div>
      <Button variant="outline" disabled={locked || !item.available} aria-label={`${item.available ? vi ? "Thêm" : "Add" : vi ? "Hết hàng" : "Out of stock"} ${item.sku}`} onClick={() => { put(item, found.term); input.current?.focus(); }}>{item.available ? vi ? "Thêm" : "Add" : vi ? "Hết hàng" : "Out of stock"}</Button>
    </li>)}</ul> : <>
      <p role="status">{vi ? `Không tìm thấy “${found.term}”. Thử tên hoặc mã hàng.` : `No match for “${found.term}”. Try a name or SKU.`}</p>
      {/^\d{8,14}$/.test(found.term) && (admin ? <form className="staff-actions" onSubmit={(event) => void assign(event, found.term)}>
        <Label className="grow">{vi ? `Mã hàng của mã vạch ${found.term}` : `Item code for bar code ${found.term}`}<Input name="sku" required maxLength={128} autoComplete="off" /></Label>
        <WaitButton type="submit" busy={busy}>{vi ? "Lưu mã vạch" : "Save bar code"}</WaitButton>
      </form> : <p>{vi ? "Mã vạch này chưa gắn với món nào. Hãy tìm theo tên, và nhờ quản trị viên gắn mã." : "This bar code is not linked to an item yet. Search by name, and ask an admin to link it."}</p>)}
    </>)}
  </section>;
}
