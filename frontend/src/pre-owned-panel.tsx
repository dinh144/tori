import type { Locale, PreOwnedDetail } from "./api";
import { gradeLabels, inspectionParts, inspectionRatings, warrantyLabel } from "./pre-owned-words";
import { storeName, useStores } from "./use-stores";

export function PreOwnedPanel({ preOwned, locale }: { preOwned: PreOwnedDetail; locale: Locale }) {
  const vi = locale === "vi";
  const stores = useStores();
  const store = stores?.find((item) => item.id === preOwned.store_id);
  const inspectedOn = new Intl.DateTimeFormat(vi ? "vi-VN" : "en-US", {
    timeZone: "Asia/Ho_Chi_Minh",
    dateStyle: "medium",
  }).format(new Date(preOwned.inspected_at));

  return <section className="product-facts" aria-labelledby="pre-owned-heading">
    <div>
      <h2 id="pre-owned-heading">{vi ? "Kiểm định xe cũ." : "Pre-owned inspection."}</h2>
      <p>{vi ? "Mỗi xe cũ chỉ có đúng 1 chiếc với mã riêng, đã được kỹ thuật viên Tori kiểm tra trước khi đăng bán." : "Each pre-owned bike is a single inspected unit with its own unique code, checked by Tori technicians before listing."}</p>
    </div>
    <div>
      <dl>
        <div><dt>{vi ? "Mã xe riêng" : "Unique code"}</dt><dd>{preOwned.unit_code}</dd></div>
        <div><dt>{vi ? "Phân loại" : "Condition grade"}</dt><dd>{gradeLabels[preOwned.condition_grade][locale]}</dd></div>
        <div><dt>{vi ? "Tình trạng chi tiết" : "Condition notes"}</dt><dd>{preOwned.condition}</dd></div>
        <div><dt>{vi ? "Kiểm tra tại" : "Inspected at"}</dt><dd>{store ? storeName(store, locale) : `#${preOwned.store_id}`}</dd></div>
        <div><dt>{vi ? "Ngày kiểm tra" : "Inspected on"}</dt><dd>{inspectedOn}</dd></div>
        {preOwned.frame_serial && <div><dt>{vi ? "Số khung" : "Frame serial"}</dt><dd>{preOwned.frame_serial}</dd></div>}
        <div><dt>{vi ? "Bảo hành" : "Warranty"}</dt><dd>{warrantyLabel(preOwned.warranty_months, locale)}</dd></div>
      </dl>
      <div className="size-table">
        <h3 id="pre-owned-checks">{vi ? "Kết quả kiểm tra 5 hạng mục" : "5-point workshop check"}</h3>
        <div tabIndex={0} role="region" aria-labelledby="pre-owned-checks">
          <table>
            <tbody>
              {inspectionParts.map(({ key, vi: labelVi, en: labelEn }) => {
                const status = preOwned.inspection_checks[key];
                return <tr key={key}>
                  <th scope="row">{vi ? labelVi : labelEn}</th>
                  <td>{status ? inspectionRatings[status][locale] : "—"}</td>
                </tr>;
              })}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  </section>;
}
