import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router";
import type { Locale } from "./api";
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "./components/ui/accordion";
import { Button } from "./components/ui/button";
import { PageButtons } from "./staff-desk-controls";
import { Loading, Nothing, Rows } from "./states";
import { optionText, sortSizes } from "./variant-choices";
import { ViewTabs } from "./view-tabs";

type Store = { code: string; name: string; workshop_path: string; pickup_path: string };
type Entry = { name: string; sku: string; options: Record<string, string>; available: number; revision: number };
type Snapshot = { store: string; server_time: string; entries: Entry[] };

async function readJson<Data>(path: string, signal: AbortSignal): Promise<Data> {
  const response = await fetch(path, { signal, cache: "no-store" });
  if (!response.ok) throw new Error(`Stock request failed (${response.status})`);
  return response.json() as Promise<Data>;
}

const pageSize = 20;

/** One row for each product of a store; it opens to its sizes and colours. */
function StockList({ entries, locale, onPage }: { entries: Entry[]; locale: Locale; onPage: () => void }) {
  const vi = locale === "vi";
  const [offset, setOffset] = useState(0);
  const count = (items: Entry[]) => {
    const total = items.reduce((sum, item) => sum + item.available, 0);
    return vi ? `${total} sản phẩm` : `${total} available`;
  };
  const products = [...new Set(entries.map(({ name }) => name))].map((name) => [name, entries.filter((item) => item.name === name)] as const);
  // Live stock can shorten the list below the open page.
  const start = offset < products.length ? offset : 0;
  return <>
    <Accordion key={start} multiple className="[&_h3]:m-0" defaultValue={products.length === 1 ? [products[0][0]] : []}>
      {products.slice(start, start + pageSize).map(([name, items]) => {
        const sizes = sortSizes([...new Set(items.map(({ options }) => options.size ?? ""))]);
        const order = items.toSorted((a, b) => (a.options.finish ?? "").localeCompare(b.options.finish ?? "") || sizes.indexOf(a.options.size ?? "") - sizes.indexOf(b.options.size ?? ""));
        return <AccordionItem key={name} value={name} className="border-(--line)">
          <AccordionTrigger className="gap-3 bg-transparent px-1 py-3 text-base"><span className="grow">{name}</span><span className="shrink-0 font-normal tabular-nums">{count(items)}</span></AccordionTrigger>
          <AccordionContent className="text-base"><ul className="m-0 grid list-none gap-2 px-1">{order.map((item) => <li key={item.sku}>
            {[optionText(item.options, locale), count([item])].filter(Boolean).join(" · ")}<span className="block text-sm text-muted-foreground">{item.sku}</span>
          </li>)}</ul></AccordionContent>
        </AccordionItem>;
      })}
    </Accordion>
    {products.length > pageSize && <PageButtons locale={locale} offset={start} size={pageSize} more={products.length > start + pageSize}
      go={(next) => { setOffset(next); onPage(); }} />}
  </>;
}

function StoreStock({ store, sku, locale }: { store: Store; sku: string; locale: Locale }) {
  // undefined until the first answer; null when the last one failed
  const [snapshot, setSnapshot] = useState<Snapshot | null>();
  const heading = useRef<HTMLHeadingElement>(null);
  const vi = locale === "vi";

  useEffect(() => {
    const params = new URLSearchParams({ store: store.code, locale });
    if (sku) params.set("sku", sku);
    const path = `/api/stock?${params}`;
    let source: EventSource | undefined;
    let pollRequest: AbortController | undefined;
    let heartbeat: number | undefined;
    let reconnect: number | undefined;
    let live = false;
    let disposed = false;

    async function poll() {
      if (live || disposed || pollRequest) return;
      const controller = new AbortController();
      pollRequest = controller;
      const deadline = window.setTimeout(() => controller.abort(), 4500);
      try {
        const current = await readJson<Snapshot>(path, controller.signal);
        if (!live && !disposed && current.store === store.code) setSnapshot(current);
      } catch {
        if (!live && !disposed) setSnapshot(null);
      } finally {
        window.clearTimeout(deadline);
        if (pollRequest === controller) pollRequest = undefined;
      }
    }

    function offline() {
      if (disposed) return;
      if (live) setSnapshot(null);
      live = false;
      window.clearTimeout(heartbeat);
      void poll();
    }

    function watch() {
      window.clearTimeout(heartbeat);
      heartbeat = window.setTimeout(restart, 35000);
    }

    function restart() {
      offline();
      source?.close();
      window.clearTimeout(reconnect);
      reconnect = window.setTimeout(connect, 5000);
    }

    function connect() {
      if (typeof EventSource === "undefined") return;
      source = new EventSource(`/api/stock/events?${params}`);
      source.addEventListener("snapshot", (event: MessageEvent<string>) => {
        const current = JSON.parse(event.data) as Snapshot;
        if (current.store !== store.code) return;
        live = true;
        pollRequest?.abort();
        setSnapshot(current);
        watch();
      });
      source.addEventListener("heartbeat", watch);
      source.addEventListener("unconfirmed", restart);
      source.onerror = restart;
      watch();
    }

    const polling = window.setInterval(poll, 5000);
    connect();
    if (!source) void poll();
    return () => {
      disposed = true;
      pollRequest?.abort();
      source?.close();
      window.clearInterval(polling);
      window.clearTimeout(heartbeat);
      window.clearTimeout(reconnect);
    };
  }, [store.code, sku, locale]);

  return <section aria-label={store.name}>
    <h2>{store.name}</h2>
    <p>{vi ? "Địa chỉ và giờ mở cửa chưa được công bố." : "Address and opening hours have not been published."}</p>
    <div className="toolbar">
      <Button variant="outline" render={<Link to={store.workshop_path} />}>{vi ? "Đặt lịch xưởng" : "Workshop appointments"}</Button>
      <Button variant="outline" render={<Link to={`/test-ride?store=${encodeURIComponent(store.code)}`} />}>{vi ? "Đặt lịch thử xe" : "Book a test ride"}</Button>
      <Button variant="outline" render={<Link to={store.pickup_path} />}>{vi ? "Chọn lịch nhận khi thanh toán" : "Choose pickup at checkout"}</Button>
    </div>
    <h3 ref={heading} tabIndex={-1}>{vi ? "Tồn kho có thể bán" : "Sellable stock"}</h3>
    <p role="status" className={snapshot === null ? "notice" : undefined} data-tone="info">{snapshot === undefined ? (vi ? "Đang tải tồn kho…" : "Loading stock…") : snapshot
      ? (vi ? "Tồn kho đã xác nhận. Lịch nhận được xác nhận khi thanh toán." : "Stock confirmed. Pickup times are confirmed at checkout.")
      : (vi ? "Tồn kho chưa xác nhận. Đang thử kết nối lại." : "Stock unconfirmed. Trying to reconnect.")}</p>
    {snapshot === undefined && <Rows count={6} />}
    {snapshot && (snapshot.entries.length === 0
      ? <Nothing next={vi ? "Chọn cửa hàng khác để xem tồn kho." : "Choose another store to see its stock."}>{vi ? "Không có mặt hàng nào được niêm yết trong lựa chọn này." : "No public items match this selection."}</Nothing>
      : <StockList entries={snapshot.entries} locale={locale} onPage={() => heading.current?.focus()} />)}
  </section>;
}

export function Stores({ locale }: { locale: Locale }) {
  const [params, setParams] = useSearchParams();
  const [storeList, setStoreList] = useState<{ locale: Locale; stores: Store[] }>();
  const [retry, setRetry] = useState(0);
  const vi = locale === "vi";
  const sku = params.get("sku") ?? "";
  const loading = storeList?.locale !== locale;
  const stores = loading ? [] : storeList.stores;
  const selected = stores.find((store) => store.code === params.get("store")) ?? stores[0];

  useEffect(() => {
    const controller = new AbortController();
    void readJson<Store[]>(`/api/stock/stores?locale=${locale}`, controller.signal)
      .then((stores) => { if (!controller.signal.aborted) setStoreList({ locale, stores }); })
      .catch(() => { if (!controller.signal.aborted) setStoreList({ locale, stores: [] }); });
    return () => controller.abort();
  }, [locale, retry]);

  return <>
    <h1>{vi ? "Cửa hàng" : "Stores"}</h1>
    <p>{vi ? "Đây là cửa hàng mô phỏng cho đồ án môn học, các địa điểm chỉ mang tính gần đúng." : "This is a simulated shop for coursework, and the places are approximate."}</p>
    {loading ? <Loading locale={locale} rows={6} /> : stores.length === 0 && <>
      <p role="alert">{vi ? "Thông tin cửa hàng và tồn kho chưa xác nhận." : "Store information and stock are unconfirmed."}</p>
      <Button variant="outline" onClick={() => { setStoreList(undefined); setRetry(retry + 1); }}>{vi ? "Thử lại" : "Try again"}</Button>
    </>}
    {selected && <>
      <ViewTabs label={vi ? "Chọn cửa hàng" : "Choose a store"} value={selected.code} views={stores.map((store) => [store.code, store.name] as const)}
        choose={(code) => setParams((current) => {
          const next = new URLSearchParams(current);
          next.set("store", code);
          return next;
        })}>
        {sku && <Button variant="outline" onClick={() => setParams({ store: selected.code })}>{vi ? "Xem tất cả mặt hàng" : "Show all items"}</Button>}
        <StoreStock key={JSON.stringify([selected.code, sku, locale])} store={selected} sku={sku} locale={locale} />
      </ViewTabs>
    </>}
  </>;
}
