import { useEffect, useState } from "react";
import { Link } from "react-router";
import { formatPrice, shopRequest } from "./api";
import type { Locale } from "./api";
import { day } from "./warranty";

type Offer = {
  id: number; points: number; reason: "bike" | "service" | "order"; since: string; ends_at: string;
  service_vi: string | null; service_en: string | null; min_vnd: number | null;
};
type Offers = { enabled: boolean; available: boolean; offer: Offer | null; free_visit_order?: string | null };

export type OffersState = ReturnType<typeof useOffers>;

/** The offer and its switch stand apart on the account page, so the page holds what both show. */
export function useOffers(customer: boolean) {
  const [offers, setOffers] = useState<Offers>();
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (!customer) return;
    let active = true;
    void shopRequest<Offers>("/me/offers").then((loaded) => { if (active) setOffers(loaded); }, () => { if (active) setFailed(true); });
    return () => { active = false; };
  }, [customer]);

  async function choose(enabled: boolean) {
    setBusy(true);
    setFailed(false);
    try {
      setOffers(await shopRequest<Offers>("/me/offers", "PUT", { enabled }));
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  }
  return { offers, busy, failed, choose };
}

/** At most one offer with its reason; nothing for a customer who did not ask, or while the shop runs none. */
export function PersonalOffer({ offers, locale }: { offers?: Offers; locale: Locale }) {
  const vi = locale === "vi";
  if (!offers?.enabled || !(offers.available || offers.offer)) return null;
  const { offer, free_visit_order: free } = offers;
  const points = offer && new Intl.NumberFormat(vi ? "vi-VN" : "en-US").format(offer.points);
  const since = offer && day(offer.since, locale);
  return <section aria-labelledby="personal-offer">
    <h3 id="personal-offer">{vi ? "Ưu đãi dành cho bạn" : "An offer for you"}</h3>
    <div role="status" className="grid gap-2">
      {!offer ? <p>{vi ? "Hiện chưa có ưu đãi nào cho bạn." : "There is no offer for you right now."}</p> : <>
          <p>{offer.min_vnd === null
            ? vi ? `Đặt dịch vụ “${offer.service_vi}” đến hết ${day(offer.ends_at, locale)}: thêm ${points} điểm khi xưởng làm xong.`
              : `Book “${offer.service_en}” by ${day(offer.ends_at, locale)}: ${points} extra points when the work is done.`
            : vi ? `Mua hàng từ ${formatPrice(offer.min_vnd, locale, "VND")} đến hết ${day(offer.ends_at, locale)}: thêm ${points} điểm khi đơn hoàn tất.`
              : `Buy goods for at least ${formatPrice(offer.min_vnd, locale, "VND")} by ${day(offer.ends_at, locale)}: ${points} extra points when the order is finished.`}</p>
          <p>{{
            bike: vi ? `Lý do: bạn nhận xe ngày ${since} và chưa đưa xe vào xưởng từ đó.` : `Why you see this: you received your bike on ${since} and it has not been in our workshop since.`,
            service: vi ? `Lý do: xe của bạn vào xưởng lần gần nhất ngày ${since}.` : `Why you see this: your bike was last in our workshop on ${since}.`,
            order: vi ? `Lý do: bạn mua hàng lần gần nhất ngày ${since}.` : `Why you see this: your last order was on ${since}.`,
          }[offer.reason]}</p>
          <p>{vi ? "Mỗi khách nhận một lần. Trả hàng thì điểm này có thể bị thu lại." : "Once for each customer. Returning the goods can take these points back."}</p>
          {free && <p>{vi ? "Đây là dịch vụ có trả tiền. Một xe khác của bạn còn lượt bảo dưỡng năm đầu miễn phí: " : "This is a paid service. Another bike of yours still has its free first-year service: "}<Link to={`/orders/${free}`}>{vi ? "đặt lượt miễn phí" : "book the free one"}</Link>.</p>}
          <p>{offer.min_vnd === null ? <Link to="/workshop">{vi ? "Đặt lịch xưởng" : "Book the workshop"}</Link> : <Link to="/bikes">{vi ? "Xem sản phẩm" : "Shop now"}</Link>}</p>
        </>}
    </div>
  </section>;
}
