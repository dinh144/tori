import { useRef } from "react";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "./components/ui/table";
import { Nothing, PageHeader } from "./states";
import { day } from "./warranty";

type StaffProductData = {
  slug: string; lifecycle: string;
  provenance: { id?: string; price?: { vnd: number; source: { accessed_on: string } } | null; official_logo?: object | null };
  translations: Partial<Record<Locale, { name: string; description: string }>>;
  stock: { sku: string; store: string; available: number }[];
};

export const lifecycles: Record<string, [string, string]> = { draft: ["Bản nháp", "Draft"], active: ["Đã đăng", "Published"], archived: ["Đã lưu trữ", "Archived"] };

/** What store staff look up about a product: they change none of it. */
export function StaffProduct({ locale, product, category }: { locale: Locale; product: StaffProductData; category: string }) {
  const vi = locale === "vi";
  const stock = useRef<HTMLHeadingElement>(null);
  const { price, id, official_logo } = product.provenance;
  const rows = product.stock.toSorted((a, b) => a.sku.localeCompare(b.sku, "en", { numeric: true }));
  const stores = [...new Set(product.stock.map((row) => row.store))];
  return <>
    <PageHeader title={product.translations[locale]?.name ?? product.slug}
      action={<Button className="staff-product-jump" onClick={() => { stock.current?.scrollIntoView(); stock.current?.focus({ preventScroll: true }); }}>{vi ? "Xem tồn kho" : "View stock"}</Button>} />
    <div className="staff-product">
      <dl className="admin-panel staff-product-facts">
        {id && <div>
          <dt>{vi ? "Giá" : "Price"}</dt>
          <dd>{price
            ? <><strong>{new Intl.NumberFormat(locale, { style: "currency", currency: "VND" }).format(price.vnd)}</strong><small>{vi ? "Tra cứu ngày" : "Checked"} {day(price.source.accessed_on, locale)}</small></>
            : vi ? "Giá chưa xác minh" : "Price unverified"}</dd>
        </div>}
        <div><dt>{vi ? "Trạng thái" : "Status"}</dt><dd>{lifecycles[product.lifecycle]?.[vi ? 0 : 1] ?? product.lifecycle}</dd></div>
        <div><dt>{vi ? "Danh mục" : "Category"}</dt><dd>{category}</dd></div>
        {id && official_logo === null && <div><dt>Logo</dt><dd>{vi ? "Chưa xác minh" : "Unverified"}</dd></div>}
      </dl>
      <section className="admin-panel staff-product-stock" aria-labelledby="staff-product-stock">
        <h2 id="staff-product-stock" ref={stock} tabIndex={-1}>{vi ? "Tồn kho theo cửa hàng" : "Stock by store"}</h2>
        {stores.map((store) => <div key={store}>
          <h3>{store}</h3>
          <Table aria-label={store}>
            <TableHeader><TableRow><TableHead>{vi ? "Mã hàng" : "SKU"}</TableHead><TableHead>{vi ? "Còn hàng" : "Available"}</TableHead></TableRow></TableHeader>
            <TableBody>{rows.filter((row) => row.store === store).map((row) => <TableRow key={row.sku}>
              <TableCell>{row.sku}</TableCell><TableCell>{row.available}</TableCell>
            </TableRow>)}</TableBody>
          </Table>
        </div>)}
        {!stores.length && <Nothing>{vi ? "Chưa có dữ liệu tồn kho" : "No stock records"}</Nothing>}
      </section>
      <div className="admin-panel staff-product-copy">
        {(["vi", "en"] as const).map((language) => {
          const copy = product.translations[language];
          return <section key={language}>
            <h2>{language === "vi" ? "Tiếng Việt" : "English"}</h2>
            {copy?.name && <p lang={language}><strong>{copy.name}</strong></p>}
            {copy?.description ? <p lang={language} className="whitespace-pre-wrap">{copy.description}</p> : <p>{vi ? "Chưa có mô tả." : "No description yet."}</p>}
          </section>;
        })}
      </div>
    </div>
  </>;
}
