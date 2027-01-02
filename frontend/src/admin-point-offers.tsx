import { useState, type FormEvent } from "react";
import { formatPrice, rewardNumber, type Locale } from "./api";
import { Badge } from "./components/ui/badge";
import { Input } from "./components/ui/input";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { priceIn, PriceInput } from "./price-input";
import { request, RequestError, useAdminData } from "./staff-request";
import { saved } from "./staff-saved";
import { Loading, Nothing, WaitButton } from "./states";

type Offer = {
  id: number; revision: number; rule: "service_due" | "comeback"; service_code: string | null; min_vnd: number | null; after_days: number;
  points: number; budget_points: number; used_points: number; starts_at: string; ends_at: string; active: boolean;
};
type Service = { code: string; name_vi: string; name_en: string; assessment: boolean; active: boolean };

// Whole days on the shop's clock: from the first minute of one to the last of the other.
const localDay = (value: Date) => value.toLocaleDateString("en-CA", { timeZone: "Asia/Ho_Chi_Minh" });
const inDays = (days: number) => localDay(new Date(Date.now() + days * 86_400_000));

function OfferForm({ offer, services, locale, onSave }: { offer?: Offer; services: Service[]; locale: Locale; onSave: (offer: Offer) => void }) {
  const vi = locale === "vi";
  const [rule, setRule] = useState(offer?.rule ?? "service_due");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    setBusy(true);
    setMessage("");
    try {
      onSave(await request<Offer>(`/admin/point-offers${offer ? `/${offer.id}` : ""}`, { method: offer ? "PUT" : "POST", body: JSON.stringify({
        revision: offer?.revision ?? 0, rule,
        service_code: rule === "service_due" ? values.get("service_code") : null,
        min_vnd: rule === "comeback" ? priceIn(values, "min_vnd") : null,
        after_days: Number(values.get("after_days")), points: Number(values.get("points")), budget_points: Number(values.get("budget_points")),
        starts_at: `${values.get("starts_on")}T00:00:00+07:00`, ends_at: `${values.get("ends_on")}T23:59:59+07:00`, active: values.has("active"),
      }) }));
      saved(vi ? "Đã lưu ưu đãi." : "Offer saved.");
    } catch (failure) {
      const code = failure instanceof RequestError ? failure.code ?? failure.status : 0;
      setMessage(code === "point_offer_changed" ? vi ? "Ưu đãi đã thay đổi. Hãy tải lại trang." : "The offer changed. Reload the page."
        : code === "point_offer_budget_used" ? vi ? "Chưa lưu: ngân sách thấp hơn số điểm đã dùng." : "Not saved: the budget is below the points already used."
        : code === "point_offer_above_minimum" ? vi ? "Chưa lưu: số điểm đáng giá hơn đơn tối thiểu hoặc giá dịch vụ." : "Not saved: the points are worth more than the minimum order or the price of the service."
        : code === 422 ? vi ? "Chưa lưu: hãy kiểm tra ngày, và ngân sách phải đủ cho ít nhất một khách." : "Not saved: check the dates, and the budget must cover at least one customer."
        : vi ? "Không thể lưu ưu đãi." : "Could not save the offer.");
    } finally {
      setBusy(false);
    }
  }

  const label = offer ? vi ? `Sửa ưu đãi ${offer.id}` : `Edit offer ${offer.id}` : vi ? "Thêm ưu đãi" : "Add offer";
  const number = (name: "after_days" | "points" | "budget_points", text: string, value: number, max = 2147483647) => <label>{text}
    <Input name={name} type="number" min="1" max={max} defaultValue={offer?.[name] ?? value} required /></label>;
  return <form className="offers-form" aria-label={label} onSubmit={(event) => void submit(event)}>
    <label>{vi ? "Điều kiện" : "Rule"}<NativeSelect value={rule} onChange={(event) => setRule(event.target.value as Offer["rule"])}>
      <NativeSelectOption value="service_due">{vi ? "Xe đến hạn bảo dưỡng" : "Bike due for service"}</NativeSelectOption>
      <NativeSelectOption value="comeback">{vi ? "Khách lâu chưa mua" : "Customer who has not bought for a while"}</NativeSelectOption>
    </NativeSelect></label>
    {rule === "service_due" ? <label>{vi ? "Dịch vụ" : "Service"}<NativeSelect name="service_code" defaultValue={offer?.service_code ?? undefined} required>
      {services.filter((service) => service.active || service.code === offer?.service_code).map((service) => <NativeSelectOption key={service.code} value={service.code}>{vi ? service.name_vi : service.name_en}</NativeSelectOption>)}
    </NativeSelect></label> : <label>{vi ? "Tiền hàng ít nhất (đồng)" : "Least amount of goods (VND)"}
      <PriceInput name="min_vnd" value={offer?.min_vnd ?? 1_000_000} max={2147483647} locale={locale} /></label>}
    {number("after_days", rule === "service_due" ? vi ? "Số ngày từ lần vào xưởng gần nhất" : "Days since the last workshop visit" : vi ? "Số ngày từ đơn gần nhất" : "Days since the last order", 180, 3650)}
    {number("points", vi ? "Điểm tặng mỗi khách" : "Points for each customer", 300)}
    {number("budget_points", vi ? "Tổng ngân sách điểm" : "Points budget in total", 10_000)}
    <label>{vi ? "Từ ngày" : "First day"}<Input name="starts_on" type="date" defaultValue={offer ? localDay(new Date(offer.starts_at)) : inDays(0)} required /></label>
    <label>{vi ? "Đến hết ngày" : "Last day"}<Input name="ends_on" type="date" defaultValue={offer ? localDay(new Date(offer.ends_at)) : inDays(30)} required /></label>
    <label className="offers-check"><input name="active" type="checkbox" defaultChecked={offer?.active ?? true} />{vi ? "Đang bật" : "Active"}</label>
    <WaitButton type="submit" busy={busy} error={message}>{offer ? vi ? "Lưu ưu đãi" : "Save offer" : label}</WaitButton>
  </form>;
}

export function AdminPointOffers({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const { data, error, setData } = useAdminData<Offer[]>("/admin/point-offers");
  const catalogue = useAdminData<Service[]>("/admin/services");
  const services = catalogue.data?.filter((service) => !service.assessment);
  const day = (value: string) => new Intl.DateTimeFormat(vi ? "vi-VN" : "en-US", { dateStyle: "medium", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(value));
  const condition = (offer: Offer) => {
    const days = rewardNumber(offer.after_days, locale);
    if (offer.rule === "comeback") {
      const least = formatPrice(offer.min_vnd ?? 0, locale, "VND");
      return vi ? `Khách chưa mua ${days} ngày · đơn từ ${least}` : `No order for ${days} days · goods from ${least}`;
    }
    const service = services?.find((row) => row.code === offer.service_code);
    const name = (vi ? service?.name_vi : service?.name_en) ?? offer.service_code;
    return vi ? `${name} · ${days} ngày từ lần vào xưởng` : `${name} · ${days} days since the last visit`;
  };
  return <section className="staff-list offers" aria-labelledby="point-offers">
    <h2 id="point-offers">{vi ? "Ưu đãi điểm cho từng khách" : "Personal point offers"}</h2>
    <p>{vi ? "Mỗi khách chỉ thấy nhiều nhất một ưu đãi, kèm lý do, và có thể tắt. Ưu đãi chỉ chạy khi điểm thưởng đang bật." : "A customer sees at most one offer, with the reason, and can turn offers off. Offers run only while rewards are enabled."}</p>
    <details><summary>{vi ? "Cách tính ngân sách" : "How the budget works"}</summary><p>{vi ? "Điểm được giữ chỗ khi khách đặt đơn và cộng khi đơn hoàn tất, nên không vượt ngân sách. Đơn bị hủy trả điểm lại ngân sách; điểm thu lại vì trả hàng thì không." : "Points are set aside when the order is placed and added when it is finished, so they never pass the budget. A cancelled order gives its points back to the budget; points taken back after a return do not go back."}</p></details>
    {error || catalogue.error ? <p role="alert">{vi ? "Không thể tải ưu đãi." : "Could not load offers."}</p> : !data || !services ? <Loading locale={locale} /> : <>
      <details className="admin-panel" key={data.length}><summary>{vi ? "Thêm ưu đãi" : "Add offer"}</summary>
        <OfferForm services={services} locale={locale} onSave={(offer) => setData([offer, ...data])} /></details>
      {!data.length && <Nothing>{vi ? "Chưa có ưu đãi." : "No offers yet."}</Nothing>}
      {data.map((offer) => <article key={`${offer.id}:${offer.revision}`} className="admin-panel">
        <h3>{vi ? "Ưu đãi" : "Offer"} {offer.id} <Badge variant="secondary">{offer.active ? vi ? "Đang bật" : "Active" : vi ? "Đã tắt" : "Off"}</Badge></h3>
        <p>{condition(offer)}</p>
        <p>{vi ? `${rewardNumber(offer.points, locale)} điểm mỗi khách` : `${rewardNumber(offer.points, locale)} points per customer`} · {day(offer.starts_at)} – {day(offer.ends_at)}</p>
        <p>{vi ? `Đã dùng ${rewardNumber(offer.used_points, locale)} trên ${rewardNumber(offer.budget_points, locale)} điểm` : `${rewardNumber(offer.used_points, locale)} of ${rewardNumber(offer.budget_points, locale)} points used`}</p>
        {services.some((service) => service.code === offer.service_code && !service.active) && <p>{vi ? "Dịch vụ này đang tắt nên khách không thấy ưu đãi." : "This service is switched off, so customers do not see the offer."}</p>}
        <details><summary>{vi ? `Sửa ưu đãi ${offer.id}` : `Edit offer ${offer.id}`}</summary>
          <OfferForm offer={offer} services={services} locale={locale} onSave={(next) => setData(data.map((row) => row.id === next.id ? next : row))} /></details>
      </article>)}
    </>}
  </section>;
}
