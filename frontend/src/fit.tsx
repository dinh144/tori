import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { Link, useSearchParams } from "react-router";
import type { Locale } from "./api";
import { Input } from "./components/ui/input";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { useBox } from "./hooks/use-viewport";
import { readHeight } from "./typed-numbers";
import { Tyre } from "./tyre";
import { ErrorState, PageHeader, WaitButton } from "./states";
import { Button } from "./components/ui/button";
import "./fit.css";

type SizeRange = { size: string; min_cm: number; max_cm: number };
type Result = {
  chart: { name: string; source_url: string; ranges: SizeRange[] };
  matches: SizeRange[];
  overlap: boolean;
  borderline_sizes: string[];
};

// The chart of each reference model, the list of its kind, and the model itself when the shop sells it.
const models = [
  ["road", "Giant Defy Advanced 2 (2026)", "road", "giant-defy-advanced-2"], ["city", "Giant Escape Disc 2 (2025)", "city", "giant-escape-disc-2"],
  ["mountain", "Giant Talon 1 (2027)", "mtb", "giant-talon-1"], ["gravel", "Giant Revolt 2 (2026)", "gravel"],
];

const shortSize = (size: string) => size.replace(/ \(.*\)$/, "");
const point = (degrees: number, radius: number) => `${200 + radius * Math.sin(degrees * Math.PI / 180)} ${200 - radius * Math.cos(degrees * Math.PI / 180)}`;

/** The size chart on a wheel: each size takes the part of the wheel its heights cover, and the needle stands at the rider's. */
function Dial({ result, height, locale }: { result: Result; height: number; locale: Locale }) {
  const vi = locale === "vi";
  const dial = useRef<HTMLDivElement>(null);
  const { width } = useBox(dial);
  const ranges = result.chart.ranges;
  const low = Math.min(...ranges.map(({ min_cm }) => min_cm));
  const high = Math.max(...ranges.map(({ max_cm }) => max_cm));
  const angle = (cm: number) => -115 + 230 * (cm - low) / (high - low);
  const fits = result.matches;
  const inside = height >= low && height <= high;
  return <div className="fit-dial" ref={dial} aria-hidden="true">
    <Tyre band={width * .22} />
    <svg viewBox="0 0 400 400" aria-hidden="true">
      {ranges.map(({ size, min_cm, max_cm }, index) => {
        const radius = index % 2 ? 160 : 131;
        const [from, to] = [angle(min_cm) + .8, angle(max_cm) - .8];
        const [x, y] = point((from + to) / 2, radius).split(" ");
        return <g key={size} data-on={fits.some((row) => row.size === size)}>
          <path d={`M${point(from, radius)}A${radius} ${radius} 0 0 1 ${point(to, radius)}`} />
          <text x={x} y={y} dy=".35em">{shortSize(size)}</text>
        </g>;
      })}
      {inside && <g transform={`rotate(${angle(height)} 200 200)`}><line x1="200" y1="22" x2="200" y2="88" /><line x1="200" y1="24" x2="200" y2="86" /></g>}
    </svg>
    <p>
      {fits.length > 0 && <span>{vi ? "Cỡ của bạn" : "Your size"}</span>}
      <strong>{fits.map(({ size }) => shortSize(size)).join(" · ") || "?"}</strong>
      <span>{height} cm</span>
    </p>
  </div>;
}

export function FitFinder({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const [params, setParams] = useSearchParams();
  const model = models.find(([id]) => id === params.get("model"))?.[0] ?? "road";
  // The variant the buyer came from; choosing another model drops it.
  const sku = params.get("sku");
  const [height, setHeight] = useState("");
  const cm = readHeight(height);
  const field = useRef<HTMLInputElement>(null);
  const request = useRef<AbortController>(null);
  const [response, setResponse] = useState<{ model: string; result?: Result; status: "loading" | "error" | "ready" }>();
  const [invalid, setInvalid] = useState(false);
  const current = response?.model === model ? response : undefined;
  const { result, status } = current ?? {};
  const unread = !height.trim()
    ? (vi ? "Hãy nhập chiều cao của bạn" : "Enter your height")
    : (vi ? "Nhập chiều cao bằng cm, ví dụ 170" : "Enter height in cm, for example 170");

  useEffect(() => () => request.current?.abort(), [model]);

  function clear() {
    request.current?.abort();
    setResponse(undefined);
    setInvalid(false);
  }

  function rejectHeight() {
    clear();
    setInvalid(true);
    field.current?.focus();
  }

  async function checkSize() {
    if (cm === undefined) return rejectHeight();
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    setResponse({ model, status: "loading" });
    try {
      const query = new URLSearchParams({ model, height_cm: String(cm) });
      const reply = await fetch(`/api/fit?${query}`, { signal: controller.signal });
      if (!reply.ok) throw new Error(`HTTP ${reply.status}`);
      const result = await reply.json() as Result;
      if (!controller.signal.aborted) setResponse({ model, result, status: "ready" });
    } catch {
      if (!controller.signal.aborted) setResponse({ model, status: "error" });
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    void checkSize();
  }

  const [, , category, slug] = models.find(([id]) => id === model)!;
  return <section className="fit-page">
    <PageHeader title={vi ? "Tìm cỡ xe" : "Find my bike size"} />
    <div className="fit-layout">
      <form className="fit-form" onSubmit={submit}>
        <label htmlFor="fit-model">{vi ? "Mẫu tham khảo" : "Reference model"}</label>
        <NativeSelect id="fit-model" value={model} onChange={(event) => {
          clear();
          setParams({ model: event.target.value }, { replace: true });
        }}>
          {models.map(([id, name]) => <NativeSelectOption key={id} value={id}>{name}</NativeSelectOption>)}
        </NativeSelect>
        <label htmlFor="fit-height">{vi ? "Chiều cao (cm)" : "Height (cm)"}</label>
        <p id="fit-hint">{vi ? "Đứng thẳng, đo chiều cao không mang giày." : "Stand straight and measure without shoes."}</p>
        <Input id="fit-height" ref={field} inputMode="decimal" maxLength={12} required value={height}
          aria-invalid={invalid || undefined} aria-describedby={invalid ? "fit-unread fit-hint" : "fit-hint"}
          onInvalid={(event) => { event.preventDefault(); rejectHeight(); }}
          onChange={(event) => { setHeight(event.target.value); clear(); }} />
        {invalid && <p id="fit-unread" role="alert">{unread}</p>}
        <WaitButton type="submit" busy={status === "loading"}>{vi ? "Tra cỡ xe" : "Check size"}</WaitButton>
      </form>
      <div className="fit-answer">
        <div className="fit-result" aria-live="polite" aria-busy={status === "loading"}>
          {status === "loading" && <p>{vi ? "Đang tra cỡ xe…" : "Checking size…"}</p>}
          {result && <>
            <div className="fit-recommendation">
              <div className="fit-sizes">
                <h2>{vi ? "Cỡ theo bảng của hãng" : "Sizes on the manufacturer’s chart"}</h2>
                {result.matches.length ? <ul>{result.matches.map((row) => <li key={row.size}><strong>{row.size}</strong><span>{row.min_cm}–{row.max_cm} cm</span></li>)}</ul>
                  : <p>{vi ? "Chiều cao ngoài bảng cỡ của mẫu này" : "Height outside this model’s chart"}</p>}
                {result.overlap && <p>{vi ? "Các khoảng chiều cao trùng nhau. Bạn nên thử cả hai cỡ." : "The height ranges overlap. Try both sizes."}</p>}
                {!!result.borderline_sizes.length && <p>{vi ? "Chiều cao nằm đúng ranh giới của cỡ" : "Your height is at a published boundary for"} <strong>{result.borderline_sizes.join(", ")}</strong>.</p>}
              </div>
              {cm !== undefined && <Dial result={result} height={cm} locale={locale} />}
            </div>
            <a className="fit-chart" href={result.chart.source_url}>{vi ? "Bảng chiều cao của hãng" : "Manufacturer’s height chart"} · {result.chart.name}</a>
            <p>{vi ? "Hãng khác có thể lệch một cỡ. Chưa chắc thì tới cửa hàng ngồi thử." : "Another maker’s sizes can differ by one. When in doubt, try the bike in a store."}</p>
            <div className="fit-next">
              {slug && <Button variant="outline" render={<Link to={`/bikes/${slug}${sku ? `?${new URLSearchParams({ sku })}` : ""}`} />}>{vi ? "Xem" : "See the"} {result.chart.name.replace(/ \(.*/, "")}</Button>}
              <Link className="link" to={`/bikes?category=${category}`}>{vi ? "Xe khác cùng loại" : "Other bikes of this kind"}</Link>
            </div>
          </>}
        </div>
        {status === "error" && <ErrorState title={vi ? "Không tải được bảng cỡ" : "Couldn’t load the size chart"}
          action={<Button type="button" variant="outline" onClick={() => void checkSize()}>{vi ? "Thử lại" : "Try again"}</Button>} />}
      </div>
    </div>
  </section>;
}
