import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { Loading, Nothing, Rows } from "./states";
import { ViewTabs } from "./view-tabs";

type Store = { code: string; name: string; workshop_path: string; pickup_path: string };
type Snapshot = { store: string; server_time: string; entries: { name: string; sku: string; available: number; revision: number }[] };

async function readJson<Data>(path: string, signal: AbortSignal): Promise<Data> {
  const response = await fetch(path, { signal, cache: "no-store" });
  if (!response.ok) throw new Error(`Stock request failed (${response.status})`);
  return response.json() as Promise<Data>;
}

function StoreStock({ store, sku, locale }: { store: Store; sku: string; locale: Locale }) {
  // undefined until the first answer; null when the last one failed
  const [snapshot, setSnapshot] = useState<Snapshot | null>();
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
    <h3>{vi ? "Tồn kho có thể bán" : "Sellable stock"}</h3>
    <p role="status" className={snapshot === null ? "notice" : undefined} data-tone="info">{snapshot === undefined ? (vi ? "Đang tải tồn kho…" : "Loading stock…") : snapshot
      ? (vi ? "Tồn kho đã xác nhận. Lịch nhận được xác nhận khi thanh toán." : "Stock confirmed. Pickup times are confirmed at checkout.")
      : (vi ? "Tồn kho chưa xác nhận. Đang thử kết nối lại." : "Stock unconfirmed. Trying to reconnect.")}</p>
    {snapshot === undefined && <Rows count={6} />}
    {snapshot && (snapshot.entries.length === 0
      ? <Nothing next={vi ? "Chọn cửa hàng khác để xem tồn kho." : "Choose another store to see its stock."}>{vi ? "Không có mặt hàng nào được niêm yết trong lựa chọn này." : "No public items match this selection."}</Nothing>
      : <ul>{snapshot.entries.map((item) => <li key={item.sku}>
        <strong>{item.name}</strong> · {item.sku} · {vi ? `${item.available} sản phẩm` : `${item.available} available`}
      </li>)}</ul>)}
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
