import { useCallback, useState } from "react";
import type { CSSProperties } from "react";
import { Link, useSearchParams } from "react-router";
import { getBike, getBikes, priceText } from "./api";
import type { BikeDetail, Display } from "./api";
import { bikeParts, namedSpecs } from "./bike-facts";
import { CompareThree, comparePair, comparePairSearch } from "./compare-three";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { Skeleton } from "./components/ui/skeleton";
import { Switch } from "./components/ui/switch";
import { ReloadOrHome } from "./lazy-page";
import { ProductPhoto } from "./media";
import { RateCredit } from "./rate-credit";
import { Loading, Nothing } from "./states";
import { useResource } from "./use-resource";
import { sizeName, sortSizes } from "./variant-choices";
import { WheelTop } from "./wheel-top";

export function Comparison({ locale, currency }: Display) {
  const vi = locale === "vi";
  const [params, setParams] = useSearchParams();
  const stock = (count: number) => vi ? `Còn ${count} xe` : `${count} in stock`;
  const slugs = [...new Set(params.getAll("bike").filter(Boolean))].slice(0, 3);
  const selection = JSON.stringify(slugs);
  const catalogue = useResource(useCallback((signal) => getBikes(locale, signal), [locale]));
  const details = useResource(useCallback(async (signal) => {
    const requested = JSON.parse(selection) as string[];
    return Promise.all(requested.map(async (slug) => {
      try {
        return { slug, bike: await getBike(slug, locale, signal) };
      } catch {
        return { slug, bike: undefined };
      }
    }));
  }, [selection, locale]));
  const title = vi ? "So sánh xe đạp." : "Compare bikes.";
  const unknown = vi ? "Hãng chưa ghi" : "Not stated";
  const [differences, setDifferences] = useState(false);
  const [everything, setEverything] = useState(false);
  const columns = details.status === "ready" ? details.data : [];
  const curated = slugs.length === 2 && slugs.every((slug) => comparePair.some((entry) => entry.slug === slug));
  const pair = curated && columns.length === 2 && columns.every(({ slug, bike }, index) => bike && slug === slugs[index])
    ? columns.flatMap(({ bike }) => bike ? [bike] : []) : [];
  const named = new Map(everything ? columns.flatMap(({ bike }) => bike ? [[bike, namedSpecs(bike.specs, locale)] as const] : []) : []);
  const facts = [...new Set([...named.values()].flatMap((lines) => [...lines.keys()]))].sort((a, b) => a.localeCompare(b, locale));
  const rows = [
    { label: vi ? "Giá từ" : "Price from", value: ({ variants, provenance }: BikeDetail) => {
      const cheapest = variants.reduce<BikeDetail["variants"][number] | undefined>(
        (lowest, variant) => variant.price_vnd !== null &&
          (lowest?.price_vnd == null || variant.price_vnd < lowest.price_vnd) ? variant : lowest, undefined,
      );
      return priceText(cheapest?.price_vnd ?? null, cheapest?.price_usd_minor ?? null, provenance.price?.converted, { locale, currency });
    } },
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
    .filter(({ cells }) => cells.some(({ text }) => text) && !(differences && new Set(cells.map(({ text }) => text)).size < 2));
  function update(index: number, slug: string) {
    const next = [...slugs];
    next[index] = slug;
    setParams({ bike: next.filter(Boolean) });
  }
  return <>
    <WheelTop items={slugs.map((slug) => ({ key: slug, cutout: slug }))}>
      <h1>{title}</h1>
      <p>{vi ? "Chọn tối đa ba xe để đối chiếu giá, cỡ và thông số." : "Choose up to three bikes to compare price, sizes and specifications."}</p>
    </WheelTop>
    {catalogue.status === "ready" ? <div className="compare-selectors">
      {Array.from({ length: 3 }, (_, index) => <label key={index}>
        {vi ? `Xe ${index + 1}` : `Bike ${index + 1}`}
        <NativeSelect className="w-full" value={slugs[index] ?? ""} onChange={(event) => update(index, event.target.value)}>
          <NativeSelectOption value="">{vi ? "Chọn xe" : "Choose a bike"}</NativeSelectOption>
          {slugs[index] && !catalogue.data.some(({ slug }) => slug === slugs[index])
            && <NativeSelectOption value={slugs[index]}>{vi ? "Xe không có sẵn" : "Bike unavailable"}</NativeSelectOption>}
          {catalogue.data.map(({ slug, name }) =>
            <NativeSelectOption key={slug} value={slug} disabled={slug !== slugs[index] && slugs.includes(slug)}>{name}</NativeSelectOption>)}
        </NativeSelect>
      </label>)}
    </div> : catalogue.status === "error" ? <><p role="alert">{(vi ? "Không thể tải dữ liệu." : "Could not load data.")}</p><ReloadOrHome locale={locale} /></>
      : <Loading locale={locale}><div className="compare-selectors">{[1, 2, 3].map((item) => <Skeleton key={item} className="loading-row" />)}</div></Loading>}
    {!slugs.length && catalogue.status === "ready" && <Nothing next={vi ? "Chọn xe trong các ô ở trên để bắt đầu." : "Pick a bike in the fields above to begin."}>{vi ? "Chưa có xe nào để so sánh." : "No bikes to compare yet."}</Nothing>}
    {slugs.length > 0 && catalogue.status === "ready" && details.status === "loading" && <Loading locale={locale} rows={8} />}
    {pair.length === 2 && <CompareThree key={selection} bikes={pair} locale={locale} />}
    {!curated && catalogue.status === "ready" && comparePair.every(({ slug }) => catalogue.data.some((bike) => bike.slug === slug)) && <p className="compare-pair-link">
      <Link className="link" to={comparePairSearch}>{vi ? "Thử so sánh 3D: Giant Escape Disc 2 và Trek FX 2 Gen 4" : "Try 3D comparison: Giant Escape Disc 2 and Trek FX 2 Gen 4"}</Link>
    </p>}
    {!!columns.length && <>
      <div className="compare-options">
        {columns.length > 1 && <label><Switch checked={differences} onCheckedChange={setDifferences} /> {vi ? "Chỉ hiện điểm khác" : "Only show differences"}</label>}
        <label><Switch checked={everything} onCheckedChange={setEverything} /> {vi ? "Hiện mọi thông số của hãng" : "Show every maker specification"}</label>
      </div>
      {/* The rows are laid out as grids, so each part says its table role itself. */}
      <table role="table" className="comparison" aria-label={title} style={{ "--bikes": columns.length } as CSSProperties}>
        <thead role="rowgroup"><tr role="row"><th role="columnheader" scope="col" className="sr-only">{vi ? "Thông tin" : "Details"}</th>
          {columns.map(({ slug, bike }) => <th role="columnheader" scope="col" key={slug}>
            {bike?.pre_owned && <span className="shop-photo" data-plain>
              <ProductPhoto slug={slug} path={bike.photos?.[0]?.url ?? bike.provenance.photos?.[0]?.url}
                name={bike.name} locale={locale} upload sizes="(max-width: 760px) 40vw, 25vw" />
            </span>}
            {bike ? <Link to={`/bikes/${encodeURIComponent(slug)}`}>{bike.name}</Link> : (vi ? "Xe không có sẵn" : "Bike unavailable")}
          </th>)}
        </tr></thead>
        <tbody role="rowgroup">{rows.map(({ label, cells }, index) => <tr role="row" key={index}>
          <th role="rowheader" scope="row">{label}</th>
          {cells.map(({ slug, text }) => <td role="cell" key={slug} data-none={!text || undefined}>{text ?? unknown}</td>)}
        </tr>)}</tbody>
      </table>
    </>}
    {currency === "USD" && <RateCredit locale={locale} rate={columns.find(({ bike }) => bike?.usd_rate)?.bike?.usd_rate} />}
  </>;
}
