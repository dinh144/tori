import { useRef, useState } from "react";
import type { FormEvent } from "react";
import { Link, useSearchParams } from "react-router";
import type { Locale } from "./api";
import { Input } from "./components/ui/input";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { useBox } from "./home";
import { readHeight } from "./typed-numbers";
import { Tyre } from "./tyre";
import { WaitButton } from "./states";
import "./shop.css";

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
function Dial({ result, height, locale }: { result?: Result; height: number; locale: Locale }) {
  const vi = locale === "vi";
  const dial = useRef<HTMLDivElement>(null);
  const { width } = useBox(dial);
  const ranges = result?.chart.ranges ?? [];
  const low = Math.min(...ranges.map(({ min_cm }) => min_cm));
  const high = Math.max(...ranges.map(({ max_cm }) => max_cm));
  const angle = (cm: number) => -115 + 230 * (cm - low) / (high - low);
  const fits = result?.matches ?? [];
  const inside = height >= low && height <= high;
  return <div className="fit-dial" ref={dial}>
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
    <p>{result ? <>
      {fits.length > 0 && <span>{vi ? "Cỡ của bạn" : "Your size"}</span>}
      <strong>{fits.map(({ size }) => shortSize(size)).join(" · ") || "?"}</strong>
      <span>{height} cm</span>
    </> : <span>{vi ? "Nhập chiều cao để xem cỡ" : "Enter your height to see your size"}</span>}</p>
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
  const [result, setResult] = useState<Result>();
  const [status, setStatus] = useState<"idle" | "loading" | "error" | "unread">("idle");

  async function submit(event: FormEvent) {
    event.preventDefault();
    setResult(undefined);
    if (cm === undefined) return setStatus("unread");
    setStatus("loading");
    try {
      const query = new URLSearchParams({ model, height_cm: String(cm) });
      const response = await fetch(`/api/fit?${query}`);
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      setResult(await response.json() as Result);
      setStatus("idle");
    } catch {
      setStatus("error");
    }
  }

  const [, , category, slug] = models.find(([id]) => id === model)!;
  return <section className="fit-page">
    <div className="fit-ask">
    <h1>{vi ? "Tìm cỡ xe." : "Find my fit."}</h1>
    <p>{vi ? "Tra cỡ xe theo chiều cao dựa trên bảng công bố của từng mẫu tham khảo." : "Look up sizes by height using the published chart for each reference model."}</p>
    <form className="fit-form" onSubmit={(event) => void submit(event)}>
      <label htmlFor="fit-model">{vi ? "Mẫu tham khảo" : "Reference model"}</label>
      <NativeSelect id="fit-model" value={model} disabled={status === "loading"} onChange={(event) => { setParams({ model: event.target.value }, { replace: true }); setResult(undefined); }}>
        {models.map(([id, name]) => <NativeSelectOption key={id} value={id}>{name}</NativeSelectOption>)}
      </NativeSelect>
      <label htmlFor="fit-height">{vi ? "Chiều cao (cm)" : "Height (cm)"}</label>
      <Input id="fit-height" inputMode="decimal" maxLength={12} required value={height} aria-invalid={status === "unread" || undefined} aria-describedby={status === "unread" ? "fit-unread" : undefined}
        disabled={status === "loading"} onChange={(event) => { setHeight(event.target.value); setResult(undefined); setStatus("idle"); }} />
      {status === "unread" && <p id="fit-unread" role="alert">{vi ? "Hãy nhập chiều cao bằng cm, ví dụ 170." : "Enter your height in cm, for example 170."}</p>}
      <WaitButton type="submit" busy={status === "loading"}>{vi ? "Tra cỡ xe" : "Check size"}</WaitButton>
    </form>
    </div>
    <div className="fit-answer">
    <Dial result={result} height={cm ?? 0} locale={locale} />
    {status === "loading" && <p role="status">{vi ? "Đang tra cỡ xe…" : "Checking size…"}</p>}
    {status === "error" && <p role="alert">{vi ? "Chưa tra được cỡ xe. Hãy thử lại." : "Could not check sizes. Try again."}</p>}
    {result && <section className="fit-result" aria-live="polite">
      <h2>{vi ? "Kết quả theo chiều cao" : "Height chart results"}</h2>
      {result.overlap && <p>{vi ? "Nhiều cỡ có khoảng chiều cao trùng nhau. Hãy thử các cỡ phù hợp." : "Published ranges overlap. Try the matching sizes in person."}</p>}
      {!!result.borderline_sizes.length && <p>{vi ? "Chiều cao nằm đúng ranh giới của cỡ" : "Your height is at a published boundary for"} <strong>{result.borderline_sizes.join(", ")}</strong>.</p>}
      {result.matches.length ? <ul>{result.matches.map((row) => <li key={row.size}><strong>{row.size}</strong> <span>{row.min_cm}–{row.max_cm} cm</span></li>)}</ul>
        : <p>{vi ? "Chiều cao nằm ngoài khoảng công bố của mẫu này." : "Your height falls outside the published ranges for this model."}</p>}
      <a href={result.chart.source_url}>{vi ? "Bảng chiều cao của hãng" : "Manufacturer’s height chart"} · {result.chart.name}</a>
      <p>{vi ? "Hãng khác có thể lệch một cỡ. Chưa chắc thì tới cửa hàng ngồi thử." : "Another maker’s sizes can differ by one. When in doubt, try the bike in a store."}</p>
      <div className="fit-next">
        {slug && <Link className="button" to={`/bikes/${slug}${sku ? `?${new URLSearchParams({ sku })}` : ""}`}>{vi ? "Xem" : "See the"} {result.chart.name.replace(/ \(.*/, "")}</Link>}
        <Link className="link" to={`/bikes?category=${category}`}>{vi ? "Xe khác cùng loại" : "Other bikes of this kind"}</Link>
      </div>
    </section>}
    </div>
  </section>;
}
