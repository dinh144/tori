import { lazy, Suspense, useCallback, useEffect, useId, useRef, useState, useSyncExternalStore } from "react";
import type { FormEvent } from "react";
import { Link, useSearchParams } from "react-router";
import type { Locale } from "./api";
import { Badge } from "./components/ui/badge";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "./components/ui/table";
import { MapBoundary, onTheme } from "./delivery-trip";
import { entries } from "./shop-menu";
import { PageButtons } from "./staff-desk-controls";
import { ErrorState, Loading, Nothing, PageHeader } from "./states";
import { dayHours, dayName, openText, type StoreDay } from "./store-hours";
import type { Point, Road } from "./trip-road";
import { filterSizes, isRealSize, sizeName, sortSizes } from "./variant-choices";
import "./stores.css";

const TripMap = lazy(() => import("./trip-map"));

type Store = { code: Road["store"]; name: string; workshop_path: string; pickup_path: string; place: Point; bounds: Road["bounds"]; area: string; address: string | null; map_url: string | null; days: StoreDay[] };
type Level = "in_stock" | "few" | "none";
type Found = { slug: string; kind: string; name: string; finish: string | null; sizes: { size: string; stores: Record<string, Level> }[] };
type Answer = { total: number; sizes: string[]; products: Found[] };

async function readJson<Data>(path: string, signal: AbortSignal): Promise<Data> {
  const response = await fetch(path, { signal, cache: "no-store" });
  if (!response.ok) throw new Error(`Stock request failed (${response.status})`);
  return response.json() as Promise<Data>;
}

const pageSize = 10;
const levels = {
  in_stock: { look: "success", vi: "Còn hàng", en: "In stock" },
  few: { look: "warning", vi: "Sắp hết", en: "Few left" },
  none: { look: "secondary", vi: "Không có", en: "Not here" },
} as const;
const shelves = entries.filter(([path]) => ["bikes", "riding-gear", "parts-tools"].includes(path));
const noShare = () => 0;

function StoreCard({ store, locale }: { store: Store; locale: Locale }) {
  const vi = locale === "vi";
  const title = useId();
  const [map, setMap] = useState(false);
  const [broken, setBroken] = useState(false);
  const theme = useSyncExternalStore(onTheme, () => document.documentElement.dataset.theme);
  const fail = useCallback(() => { setMap(false); setBroken(true); }, []);
  const today = store.days[0];
  // One point: the map of the simulated delivery without a ride.
  const [road] = useState<Road>({ store: store.code, bounds: store.bounds, line: [store.place, store.place] });
  const [lng, lat] = store.place;
  return <article className="store-card" aria-labelledby={title}>
    <h2 id={title}>{store.name}</h2>
    <div className="store-detail-grid">
      <section>
        <h3>{vi ? "Giờ mở cửa" : "Opening hours"}</h3>
        <p>{vi ? "Hôm nay" : "Today"} <strong>{today ? dayHours(today, locale) : vi ? "Chưa có lịch" : "Hours not posted"}</strong></p>
        {store.days.length > 0 && <details>
          <summary>{vi ? "Xem giờ cả tuần" : "View weekly hours"}</summary>
          <dl className="store-hours">{store.days.map((day) => <div key={day.day}><dt>{dayName(day.day, locale)}</dt><dd>{dayHours(day, locale)}</dd></div>)}</dl>
        </details>}
      </section>
      <div>
        <h3>{vi ? "Khu vực" : "Area"}</h3>
        <p>{store.address ?? <span lang="vi">{store.area}</span>}</p>
        {map && <div className="trip"><div className="trip-view" data-map><MapBoundary onFail={fail}><Suspense fallback={<p role="status">{vi ? "Đang mở bản đồ…" : "Opening the map…"}</p>}>
          <TripMap key={`${locale}:${theme}`} locale={locale} road={road} share={noShare} stand={0} tilted={false} store={store.name} onFail={fail} />
        </Suspense></MapBoundary></div></div>}
        {broken && <p role="status">{vi ? "Không mở được bản đồ." : "The map could not open."}</p>}
        <div className="toolbar">
          <Button variant="outline" aria-expanded={map} onClick={() => { setBroken(false); setMap(!map); }}>{map ? (vi ? "Đóng bản đồ" : "Close map") : vi ? "Xem bản đồ" : "View map"}</Button>
          <Button variant="outline" render={<a href={store.map_url ?? `https://www.google.com/maps/dir/?api=1&destination=${lat},${lng}`} target="_blank" rel="noreferrer" />}>{store.map_url ? vi ? "Chỉ đường tới cửa hàng" : "Directions to the store" : vi ? "Chỉ đường tới khu vực này" : "Directions to this area"}</Button>
        </div>
        <h3>{vi ? "Bạn làm được gì ở đây" : "What you can do here"}</h3>
        <ul className="store-links">
          <li><Link to={`/test-ride?store=${store.code}`}>{vi ? "Đặt lịch thử xe" : "Book a test ride"}</Link></li>
          <li><Link to="/rides">{vi ? "Đăng ký chuyến đạp chung" : "Join a group ride"}</Link></li>
          {store.code === "hcmc" && <li><Link to="/routes">{vi ? "Cung đường đạp thử" : "Sample rides"}</Link></li>}
          <li><Link to={store.workshop_path}>{vi ? "Đặt lịch xưởng" : "Workshop appointments"}</Link></li>
        </ul>
        <h3>{vi ? "Hàng còn ở đây" : "In stock here"}</h3>
        <ul className="store-links">{shelves.map(([path, name]) => <li key={path}><Link to={`/${path}?store=${store.code}`}>{name[locale]}</Link></li>)}</ul>
      </div>
    </div>
  </article>;
}

function StockSearch({ stores, locale }: { stores: Store[]; locale: Locale }) {
  const vi = locale === "vi";
  const [params, setParams] = useSearchParams();
  const q = (params.get("q") ?? "").trim().slice(0, 80);
  const sku = q ? "" : params.get("sku") ?? "";
  const size = params.get("size") ?? "";
  const [text, setText] = useState(q);
  const [offset, setOffset] = useState(0);
  const [retry, setRetry] = useState(0);
  // null when the last question failed
  const [result, setResult] = useState<{ key: string; answer: Answer | null }>();
  const [known, setKnown] = useState<{ of: string; sizes: string[] }>();
  const heading = useRef<HTMLHeadingElement>(null);
  const options = filterSizes(known?.of === q ? known.sizes : [], locale);
  const chosen = options.find(({ values }) => values.includes(size));
  const query = new URLSearchParams({ locale, offset: String(offset), ...(q ? { q } : { sku }) });
  for (const value of chosen?.values ?? (size && q ? [size] : [])) query.append("size", value);
  const key = query.toString();
  const asked = !!q || !!sku;

  useEffect(() => { setText(q); }, [q]);
  useEffect(() => { setOffset(0); }, [q, size, sku]);
  useEffect(() => {
    if (!asked) return;
    const controller = new AbortController();
    const ask = () => {
      if (document.hidden) return;
      void readJson<Answer>(`/api/stock/search?${key}`, controller.signal).then((answer) => {
        if (controller.signal.aborted) return;
        setResult({ key, answer });
        setKnown((old) => old?.of === q && old.sizes.join() === answer.sizes.join() ? old : { of: q, sizes: answer.sizes });
      }, () => { if (!controller.signal.aborted) setResult({ key, answer: null }); });
    };
    ask();
    // Stock moves while somebody reads.
    const timer = window.setInterval(ask, 10_000);
    return () => { controller.abort(); window.clearInterval(timer); };
  }, [asked, key, q, retry]);

  const go = (next: Record<string, string>) => setParams((current) => {
    const store = current.get("store");
    return { ...(store ? { store } : {}), ...Object.fromEntries(Object.entries(next).filter(([, value]) => value)) };
  });
  const submit = (event: FormEvent) => { event.preventDefault(); go({ q: text.trim() }); };
  const answer = asked && result?.key === key ? result.answer : undefined;
  return <section className="store-stock" aria-labelledby="stock-heading">
    <h2 id="stock-heading" ref={heading} tabIndex={-1}>{vi ? "Tìm hàng tại cửa hàng" : "Check store stock"}</h2>
    <form role="search" className="store-search" onSubmit={submit}>
      <label>{vi ? "Tên xe hoặc phụ kiện" : "Bike or gear name"}<Input type="search" value={text} maxLength={80} placeholder={vi ? "Ví dụ: Giant Talon, mũ bảo hiểm" : "For example: Giant Talon, helmet"} onChange={(event) => setText(event.target.value)} /></label>
      {options.length > 0 && !sku && <label>{vi ? "Cỡ" : "Size"}<NativeSelect value={chosen?.values[0] ?? ""} onChange={(event) => go({ q, size: event.target.value })}>
        <NativeSelectOption value="">{vi ? "Mọi cỡ" : "Any size"}</NativeSelectOption>
        {options.map(({ label, values }) => <NativeSelectOption key={label} value={values[0]}>{label}</NativeSelectOption>)}
      </NativeSelect></label>}
      <Button type="submit">{vi ? "Kiểm tra tồn kho" : "Check stock"}</Button>
    </form>
    {answer === null ? <ErrorState title={vi ? "Chưa xác nhận được tồn kho" : "Stock unconfirmed"} action={<Button variant="outline" onClick={() => { setResult(undefined); setRetry((value) => value + 1); }}>{vi ? "Thử lại" : "Try again"}</Button>} />
      : asked && <p role="status">{answer === undefined ? (vi ? "Đang tìm…" : "Searching…")
      : vi ? `Tìm thấy ${answer.total} sản phẩm.` : `${answer.total} ${answer.total === 1 ? "product" : "products"} found.`}</p>}
    {answer?.total === 0 && <Nothing next={vi ? "Thử tên ngắn hơn." : "Try a shorter name."}>{vi ? "Không có sản phẩm phù hợp" : "No matching products"}</Nothing>}
    {answer?.products.map((product) => <article key={product.slug} className="store-found">
      <h3><Link to={`/${product.kind === "bike" ? "bikes" : "gear"}/${product.slug}`}>{product.name}</Link></h3>
      {product.finish && <p>{product.finish}</p>}
      <Table>
        <TableHeader><TableRow><TableHead>{vi ? "Cỡ" : "Size"}</TableHead>{stores.map((store) => <TableHead key={store.code}>{store.name.replace(/^Thành phố /, "TP. ")}</TableHead>)}</TableRow></TableHeader>
        <TableBody>{sortSizes(product.sizes.map((row) => row.size)).map((value) => <TableRow key={value}>
          <TableCell>{isRealSize(value) ? sizeName(value, locale) : vi ? "Một cỡ" : "One size"}</TableCell>
          {stores.map(({ code }) => { const level = levels[product.sizes.find((row) => row.size === value)?.stores[code] ?? "none"]; return <TableCell key={code}><Badge variant={level.look}>{level[locale]}</Badge></TableCell>; })}
        </TableRow>)}</TableBody>
      </Table>
    </article>)}
    {!!answer?.products.length && <p>{sku ? null : vi ? "Tính chung mọi màu. Chọn màu ở trang sản phẩm. " : "All colours together. Choose a colour on the product page. "}{vi ? "Giờ nhận hàng được xác nhận khi thanh toán." : "Pickup times are confirmed at checkout."}</p>}
    {answer && answer.total > pageSize && <PageButtons locale={locale} offset={offset} size={pageSize} more={answer.total > offset + pageSize} go={(next) => { setOffset(next); heading.current?.focus(); }} />}
  </section>;
}

export function Stores({ locale }: { locale: Locale }) {
  const [params] = useSearchParams();
  const [selected, setSelected] = useState<{ linked: string | null; code: Store["code"] }>();
  const [storeList, setStoreList] = useState<{ locale: Locale; stores: Store[] }>();
  const [retry, setRetry] = useState(0);
  const vi = locale === "vi";
  const loading = storeList?.locale !== locale;
  // The store a link asks for comes first.
  const linked = params.get("store");
  const stores = loading ? [] : storeList.stores.toSorted((a, b) => Number(b.code === linked) - Number(a.code === linked));
  const active = (selected?.linked === linked && stores.find(({ code }) => code === selected.code)) || stores[0];
  const now = new Date();

  useEffect(() => {
    const controller = new AbortController();
    void readJson<Store[]>(`/api/stock/stores?locale=${locale}`, controller.signal)
      .then((stores) => { if (!controller.signal.aborted) setStoreList({ locale, stores }); })
      .catch(() => { if (!controller.signal.aborted) setStoreList({ locale, stores: [] }); });
    return () => controller.abort();
  }, [locale, retry]);

  const search = stores.length > 0 && <StockSearch stores={stores} locale={locale} />;
  return <div className="store-page">
    <PageHeader title={vi ? "Cửa hàng Tori" : "Tori stores"} description={vi ? "Đây là cửa hàng mô phỏng cho đồ án môn học, các địa điểm chỉ mang tính gần đúng." : "This is a simulated shop for coursework, and the places are approximate."} />
    {loading ? <Loading locale={locale} rows={6} /> : stores.length === 0 && <>
      <p role="alert">{vi ? "Thông tin cửa hàng và tồn kho chưa xác nhận." : "Store information and stock are unconfirmed."}</p>
      <Button variant="outline" onClick={() => { setStoreList(undefined); setRetry(retry + 1); }}>{vi ? "Thử lại" : "Try again"}</Button>
    </>}
    {/* A link from a product asks about its stock, so the answer stands first. */}
    {params.has("sku") && search}
    {active && <div className="store-cities" role="group" aria-label={vi ? "Chọn cửa hàng" : "Choose a store"}>
      {stores.map((store) => <button key={store.code} type="button" aria-pressed={store.code === active.code} aria-controls="store-details" className="store-city" onClick={() => setSelected({ linked, code: store.code })}>
        <strong>{store.name}</strong>
        <span lang="vi">{store.area}</span>
        <span>{openText(store.days, now, locale)}</span>
      </button>)}
    </div>}
    {!params.has("sku") && search}
    {active && <>
      <div id="store-details"><StoreCard key={active.code} store={active} locale={locale} /></div>
      <section className="store-shared">
        <h2>{vi ? "Nhận hàng và hỗ trợ" : "Pickup and help"}</h2>
        <ul className="store-links">
          <li><Link to={active.pickup_path}>{vi ? "Nhận đơn hàng: chọn khi thanh toán" : "Collect an order: choose it at checkout"}</Link></li>
          <li><Link to="/account">{vi ? "Thu cũ đổi mới: gửi từ tài khoản" : "Trade in your bike: ask from your account"}</Link></li>
          <li><Link to="/support">{vi ? "Trò chuyện với nhân viên" : "Chat with staff"}</Link></li>
          <li><Link to="/assistant">{vi ? "Hỏi trợ lý Tori" : "Ask the Tori assistant"}</Link></li>
        </ul>
      </section>
    </>}
  </div>;
}
