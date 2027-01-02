import { useCallback, useState } from "react";
import type { CSSProperties } from "react";
import { Link, useSearchParams } from "react-router";
import { getBike, getBikes, priceText } from "./api";
import type { BikeDetail, Display } from "./api";
import { bikeParts, namedSpecs } from "./bike-facts";
import { CompareThree, comparePair, comparePairSearch } from "./compare-three";
import { Button } from "./components/ui/button";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { Skeleton } from "./components/ui/skeleton";
import { Switch } from "./components/ui/switch";
import { ProductPhoto } from "./media";
import { RateCredit } from "./rate-credit";
import { useResource } from "./use-resource";
import { sizeName, sortSizes } from "./variant-choices";
import { PageHeader } from "./states";
import "./compare.css";

function useCompareBike(slug: string | undefined, locale: Display["locale"], attempt: number) {
  return useResource(useCallback((signal) => slug ? getBike(slug, locale, signal) : Promise.resolve(undefined), [slug, locale, attempt]));
}

export function Comparison({ locale, currency }: Display) {
  const vi = locale === "vi";
  const [params, setParams] = useSearchParams();
  const stock = (count: number) => vi ? `Còn ${count} xe` : `${count} in stock`;
  const slugs = [...new Set(params.getAll("bike").filter(Boolean))].slice(0, 3);
  const [catalogueAttempt, retryCatalogue] = useState(0);
  const [attempts, setAttempts] = useState<Record<string, number>>({});
  const catalogue = useResource(useCallback((signal) => {
    void catalogueAttempt;
    return getBikes(locale, signal);
  }, [locale, catalogueAttempt]));
  const first = useCompareBike(slugs[0], locale, attempts[slugs[0]] ?? 0);
  const second = useCompareBike(slugs[1], locale, attempts[slugs[1]] ?? 0);
  const third = useCompareBike(slugs[2], locale, attempts[slugs[2]] ?? 0);
  const requests = [first, second, third];
  const title = vi ? "So sánh xe đạp." : "Compare bikes.";
  const unknown = vi ? "Hãng chưa công bố" : "Not stated by manufacturer";
  const [differences, setDifferences] = useState(false);
  const [everything, setEverything] = useState(false);
  const columns = slugs.map((slug, index) => {
    const result = requests[index];
    const bike = result.status === "ready" && result.data?.slug === slug ? result.data : undefined;
    return { slug, bike, failed: result.status === "error" };
  });
  const ready = columns.filter(({ bike }) => bike).length;
  const curated = slugs.length === 2 && slugs.every((slug) => comparePair.some((entry) => entry.slug === slug));
  const pair = curated && columns.length === 2 && columns.every(({ slug, bike }, index) => bike && slug === slugs[index])
    ? columns.flatMap(({ bike }) => bike ? [bike] : []) : [];
  const named = new Map(everything ? columns.flatMap(({ bike }) => bike ? [[bike, namedSpecs(bike.specs, locale)] as const] : []) : []);
  const facts = [...new Set([...named.values()].flatMap((lines) => [...lines.keys()]))].sort((a, b) => a.localeCompare(b, locale));
  const cheapest = ({ variants }: BikeDetail) => variants.reduce<BikeDetail["variants"][number] | undefined>(
    (lowest, variant) => variant.price_vnd !== null && (lowest?.price_vnd == null || variant.price_vnd < lowest.price_vnd) ? variant : lowest, undefined);
  const price = (bike: BikeDetail) => {
    const variant = cheapest(bike);
    const fallback = currency === "USD" && !!variant && variant.price_usd_minor === null;
    return priceText(variant?.price_vnd ?? null, variant?.price_usd_minor ?? null, bike.provenance.price?.converted, { locale, currency: fallback ? "VND" : currency }) + (fallback ? " VND" : "");
  };
  const rows = [
    { label: vi ? "Giá từ" : "Price from", value: price },
    { label: vi ? "Loại xe" : "Category", value: (bike: BikeDetail) => bike.category_name ?? bike.category },
    { label: vi ? "Cỡ xe" : "Sizes", value: ({ variants }: BikeDetail) => {
      const sizes = [...new Set(variants.flatMap(({ size }) => size ? [size] : []))];
      return sizes.length ? sortSizes(sizes).map((size) => sizeName(size, locale)).join(", ") : undefined;
    } },
    { label: vi ? "Tồn kho" : "Stock", value: ({ variants }: BikeDetail) => variants.length
      ? stock(variants.reduce((total, variant) => total + variant.available, 0)) : undefined },
    ...bikeParts.map(({ label, value }) => ({ label: label[locale], value: (bike: BikeDetail) => value(bike.specs, locale) })),
    ...facts.map((label) => ({ label, value: (bike: BikeDetail) => named.get(bike)?.get(label) })),
  ].map(({ label, value }) => ({ label, cells: columns.map(({ slug, bike }) => ({ slug, text: bike && value(bike) })) }))
    // A part that no chosen bike states, or that is the same on all of them, tells nothing about the difference.
    .filter(({ cells }) => cells.some(({ text }) => text) && !(ready >= 2 && differences && new Set(cells.map(({ text }) => text)).size < 2));
  function update(index: number, slug: string) {
    const next = [...slugs];
    next[index] = slug;
    setParams({ bike: next.filter(Boolean) });
  }
  const cards = catalogue.status === "ready" ? catalogue.data : [];
  const examples = comparePair.flatMap(({ slug }) => cards.filter((bike) => bike.slug === slug));
  const chooseFirst = vi ? "Chọn xe đầu tiên" : "Choose first bike";
  const chooseSecond = vi ? "Chọn xe thứ hai" : "Choose a second bike";
  const chooseThird = vi ? "Thêm xe thứ ba" : "Add a third bike";
  const loading = vi ? "Đang tải thông số…" : "Loading specifications…";
  const photo = (bike: { slug: string; name: string }, path?: string | null, upload = false, alt = "") => <span className="compare-photo">
    <ProductPhoto slug={bike.slug} path={path} name={alt} locale={locale} upload={upload} sizes="(max-width: 760px) 36vw, 25vw" />
  </span>;
  const selector = (index: number, label: string, selected?: string) => <label className="compare-choice" data-new={!selected || undefined}>
    {label}
    <NativeSelect className="w-full" value={selected ?? ""} onChange={(event) => update(index, event.target.value)}>
      <NativeSelectOption value="">{selected ? (vi ? "Bỏ xe này" : "Remove this bike") : (vi ? "Chọn xe" : "Choose a bike")}</NativeSelectOption>
      {selected && !cards.some(({ slug }) => slug === selected) && <NativeSelectOption value={selected}>{selected}</NativeSelectOption>}
      {cards.map(({ slug, name, brand }) => {
        const short = slug === selected && brand && name.startsWith(`${brand} `) ? name.slice(brand.length + 1) : name;
        return <NativeSelectOption key={slug} value={slug} disabled={slug !== selected && slugs.includes(slug)}>{short}</NativeSelectOption>;
      })}
    </NativeSelect>
  </label>;
  const column = ({ slug, bike, failed }: typeof columns[number], index: number, single = false) => <>
    {bike ? <>
      {photo(bike, bike.photos?.[0]?.url ?? bike.provenance.photos?.[0]?.url, true, bike.pre_owned ? bike.photos?.[0]?.alt || bike.name : "")}
      <Link to={`/bikes/${encodeURIComponent(slug)}`}>{bike.name}</Link>
      {single && <p className="price">{price(bike)}</p>}
    </> : failed ? <>
      <p role="alert">{vi ? "Không tải được xe này." : "Couldn’t load this bike."}</p>
      <Button variant="outline" onClick={() => setAttempts((previous) => ({ ...previous, [slug]: (previous[slug] ?? 0) + 1 }))}>{vi ? "Thử lại" : "Retry"}</Button>
    </> : <p role="status">{loading}</p>}
    {cards.length > 0 && selector(index, vi ? "Đổi xe" : "Change bike", slug)}
  </>;
  const visibleTable = ready > 0;
  const fallback = currency === "USD" && columns.some(({ bike }) => {
    const variant = bike && cheapest(bike);
    return variant && variant.price_usd_minor === null;
  });
  return <section className="compare-page">
    <PageHeader title={title} description={!slugs.length ? (vi ? "Chọn tối đa 3 xe để so sánh giá, cỡ và thông số." : "Choose up to 3 bikes to compare prices, sizes and specs.") : undefined} />
    {catalogue.status === "loading" && <div role="status">{vi ? "Đang tải danh sách xe…" : "Loading bikes…"}<Skeleton className="loading-row" /></div>}
    {catalogue.status === "error" && <div className="error-state">
      <p role="alert">{vi ? "Không tải được danh sách xe." : "Couldn’t load bikes."}</p>
      <div className="toolbar">
        <Button onClick={() => retryCatalogue((value) => value + 1)}>{vi ? "Thử lại" : "Retry"}</Button>
        <Link className="link" to="/">{vi ? "Về trang chủ" : "Go to the home page"}</Link>
      </div>
    </div>}
    {fallback && <p>{vi ? "Chưa có giá USD. Giá hiển thị bằng VND." : "USD unavailable. Prices shown in VND."}</p>}
    {!slugs.length && catalogue.status === "ready" && (cards.length < 2 ? <div>
      <p>{vi ? "Chưa có đủ xe để so sánh." : "Too few bikes to compare."}</p>
      <Button render={<Link to="/bikes" />}>{vi ? "Xem xe đạp" : "Shop bikes"}</Button>
    </div> : <div className="compare-start">
      {selector(0, chooseFirst)}
      {examples.length === 2 && <div className="compare-example">
        <div>{examples.map((bike) => <figure key={bike.slug}>{photo(bike, bike.poster_path)}<figcaption>{bike.name}</figcaption></figure>)}</div>
        <Button variant="outline" render={<Link to={comparePairSearch} />}>{vi ? "Thử so sánh 3D" : "Try 3D comparison"}</Button>
      </div>}
    </div>)}
    {!!slugs.length && (slugs.length === 1 || !visibleTable) && <div className="compare-start compare-current">
      {columns.map((item, index) => <div className="compare-selected" key={item.slug}>{column(item, index, true)}</div>)}
      {slugs.length === 1 && cards.length > 1 && <div className="compare-selected">{selector(1, chooseSecond)}</div>}
    </div>}
    {visibleTable && <>
      {ready >= 2 && <label className="compare-differences"><Switch checked={differences} onCheckedChange={setDifferences} /> {vi ? "Chỉ hiện điểm khác" : "Only show differences"}</label>}
      <div className="compare-frame" data-three={columns.length === 3 || undefined} tabIndex={columns.length === 3 ? 0 : undefined} role="region" aria-label={vi ? "Bảng so sánh xe" : "Bike comparison table"}>
        <table role="table" className="compare-table" aria-label={title} style={{ "--bikes": columns.length } as CSSProperties}>
          <thead role="rowgroup"><tr role="row"><th scope="col" className="compare-label">{vi ? "Thông tin" : "Details"}</th>
            {columns.map((item, index) => <th scope="col" key={item.slug} aria-label={item.bike?.name}>{slugs.length === 1 ? item.bike?.name : column(item, index)}</th>)}
          </tr></thead>
          <tbody role="rowgroup">{rows.map(({ label, cells }, index) => <tr role="row" key={index}>
            <th role="rowheader" scope="row">{label}</th>
            {cells.map(({ slug, text }) => <td role="cell" key={slug}>{text ?? unknown}</td>)}
          </tr>)}</tbody>
        </table>
      </div>
      {!rows.length && <p>{vi ? "Không có khác biệt trong các mục này." : "No differences in these fields."}{" "}
        <Button variant="outline" onClick={() => setDifferences(false)}>{vi ? "Hiện tất cả" : "Show all"}</Button>
      </p>}
      <div className="compare-end">
        {columns.length === 2 && cards.length > 2 && selector(2, chooseThird)}
        <label className="compare-differences"><Switch checked={everything} onCheckedChange={setEverything} /> {vi ? "Hiện mọi thông số của hãng" : "Show every maker specification"}</label>
      </div>
      {pair.length === 2 && <CompareThree key={slugs.join(":")} bikes={pair} locale={locale} />}
    </>}
    {currency === "USD" && <RateCredit locale={locale} rate={columns.find(({ bike }) => bike?.usd_rate)?.bike?.usd_rate} />}
  </section>;
}
