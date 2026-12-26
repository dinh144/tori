import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import type { Display, Locale, UsdRate } from "./api";
import { Button } from "./components/ui/button";
import { Textarea } from "./components/ui/textarea";
import { suggestService, unsafeToRide } from "./fault-words";
import { Ownership } from "./ownership";
import { RateCredit, servicePrice } from "./rate-credit";
import { Bars, Loading, WaitButton } from "./states";
import { errorCopy, language, post, read, SlotPicker, type Booking, type Store } from "./workshop";

// A file of its own: the order page loads workshop.tsx and has no use for the word list.
type Service = { code: string; name_en: string; name_vi: string; assessment: boolean; price_vnd: number; minutes: number };
type Catalogue = { usd_rate?: UsdRate | null; services: Service[]; stores: Store[] };

const scopes: Record<string, [string, string]> = {
  "quick-check": ["Pressure, wheels, brakes, shifting and minor adjustments.", "Kiểm tra áp suất, bánh xe, phanh, chuyển số và tinh chỉnh nhẹ."],
  "ride-ready": ["Drivetrain cleaning and lubrication; brake and gear adjustments.", "Vệ sinh và bôi trơn bộ truyền động; chỉnh phanh và bộ số."],
  "repair-assessment": ["Inspection only. Review a separate quote before any repair begins.", "Chỉ kiểm tra tình trạng xe. Xem báo giá riêng trước khi xưởng sửa chữa."],
  "fit-basics": ["Saddle and reach adjustment.", "Điều chỉnh yên và tầm với."],
  "build-check": ["Assembly and safety check.", "Lắp ráp và kiểm tra an toàn."],
};

/** The words are not kept or shown to staff, and leave this field only when the visitor asks the assistant. */
function FaultField({ locale, services, selected, onChoose, words, onWords, warned, held, onLeave }: { locale: Locale; services: Service[]; selected?: Service; onChoose: (service: Service) => void; words: string; onWords: (words: string) => void; warned: boolean; held: boolean; onLeave: () => void }) {
  const text = language(locale);
  const [asking, setAsking] = useState(false);
  // An answer counts only for the words it was asked for.
  const [answer, setAnswer] = useState<{ words: string; code: string | null; replied: boolean }>();
  const unsafe = warned || unsafeToRide(words);
  const answered = answer?.words === words && !unsafe ? answer : undefined;
  const code = answered?.code ?? suggestService(words, services.map((service) => service.code));
  const suggested = services.find((service) => service.code === code);
  const askable = words.trim() && !unsafe && !answered;
  return <div className="workshop-panel workshop-form">
    <label className="w-full">{text("What is wrong with the bike?", "Xe bị gì?")}<Textarea rows={2} maxLength={500} autoComplete="off" value={words} onChange={(event) => onWords(event.target.value)} onBlur={onLeave} aria-describedby="fault-safety fault-privacy" /></label>
    <p id="fault-safety">{text("If the brakes, steering, wheels, fork or frame feel wrong, or you are not sure, do not ride the bike. Bring it in or call the store.", "Nếu thấy phanh, tay lái, bánh xe, phuộc hoặc khung có gì không ổn, hoặc bạn không chắc, đừng đạp xe. Hãy mang xe đến xưởng hoặc gọi cho cửa hàng.")}</p>
    <p id="fault-privacy">{text("We do not keep these words and staff do not see them, so tell the store when you arrive.", "Tori không lưu nội dung này và nhân viên không thấy, nên hãy kể lại với cửa hàng khi bạn đến.")}</p>
    {/* Not the Alert component: its classes would go into the styles that every page loads. */}
    {warned && <div id="fault-warning" role="alert" className="grid w-full gap-0.5 rounded-lg border px-2.5 py-2 text-left text-destructive">
      <strong>{text("Do not ride it. Bring it in.", "Đừng đạp xe này. Hãy mang xe đến xưởng.")}</strong>
      <p>{text("A fault in the brakes, steering, wheels, fork or frame can make you fall.", "Lỗi ở phanh, tay lái, bánh xe, phuộc hoặc khung có thể khiến bạn ngã.")}</p>
      {held && <p>{text("Your time is not booked yet.", "Giờ hẹn của bạn chưa được đặt.")}</p>}
    </div>}
    <div role="status">{suggested && <p>{text("Suggested service:", "Dịch vụ gợi ý:")} <strong>{suggested[`name_${locale}`]}</strong>. {text("You can choose another one below.", "Bạn có thể chọn dịch vụ khác bên dưới.")}</p>}
      {answered && !answered.code && <p>{answered.replied ? text("The assistant has no other suggestion.", "Trợ lý không có gợi ý khác.") : text("The assistant cannot answer right now.", "Trợ lý hiện chưa trả lời được.")}</p>}</div>
    <div className="workshop-actions">
      {suggested && <Button aria-pressed={suggested.code === selected?.code} onClick={() => onChoose(suggested)}>{text("Choose this service", "Chọn dịch vụ này")}</Button>}
      {askable && <WaitButton type="button" variant="outline" aria-describedby="fault-assistant" busy={asking} onClick={async () => {
        setAsking(true);
        const { service, answered: replied } = await post<{ service: string | null; answered: boolean }>("/workshop/suggestion", { problem: words }).catch(() => ({ service: null, answered: false }));
        setAnswer({ words, code: services.some((item) => item.code === service) ? service : null, replied });
        setAsking(false);
      }}>{text("Ask the AI assistant", "Hỏi trợ lý AI")}</WaitButton>}
    </div>
    {askable && <p id="fault-assistant">{text("If you ask the AI assistant, these words are sent to Anthropic.", "Khi bạn hỏi trợ lý AI, nội dung này được gửi đến Anthropic.")}</p>}
  </div>;
}

export function Workshop({ locale, currency }: Display) {
  const text = language(locale);
  const navigate = useNavigate();
  const [catalogue, setCatalogue] = useState<Catalogue>();
  const [params] = useSearchParams();
  const [picked, setSelected] = useState<Service>();
  // A link from a bike may name the service.
  const selected = picked ?? catalogue?.services.find((service) => service.code === params.get("service"));
  const [error, setError] = useState<unknown>();
  const [busy, setBusy] = useState(false);
  const [words, setWords] = useState("");
  // The words the warning goes by: they follow after a pause, so it does not come and go while the visitor types.
  const [settled, setSettled] = useState("");
  const warned = unsafeToRide(settled);
  const warnedAt = useRef(0);
  // A press on "Confirm time" gave the warning and no booking.
  const [held, setHeld] = useState(false);
  useEffect(() => { const pause = setTimeout(() => setSettled(words), 800); return () => clearTimeout(pause); }, [words]);
  useEffect(() => { if (warned) warnedAt.current = Date.now(); else setHeld(false); }, [warned]);
  const warnNow = () => { if (unsafeToRide(words)) setSettled(words); };
  const replay = useRef<{ payload: string; key: string } | null>(null);
  const picker = useRef<HTMLHeadingElement>(null);
  // On a phone the times open far below the pressed button.
  useEffect(() => { if (selected) picker.current?.focus(); }, [selected]);
  useEffect(() => { read<Catalogue>("/services").then(setCatalogue).catch(setError); }, []);
  return <section className="workshop-page">
    <p className="workshop-kicker">{text("TORI / SERVICE", "TORI / DỊCH VỤ")}</p>
    <h1>{text("Workshop", "Xưởng xe")}</h1>
    <p>{text("Book a service at your local Tori workshop. Not sure what your bike needs? Start with a free repair assessment.", "Đặt lịch tại xưởng Tori. Chưa rõ xe cần làm gì? Hãy bắt đầu bằng buổi đánh giá sửa chữa miễn phí.")} <Link to="/test-ride">{text("Want to try a bike first? Book a free test ride.", "Muốn thử xe trước? Đặt lịch thử xe miễn phí.")}</Link></p>
    {error != null && <p role="alert">{errorCopy(error, text)}</p>}
    <FaultField locale={locale} services={catalogue?.services ?? []} selected={selected} onChoose={setSelected} words={words} onWords={setWords} warned={warned} held={held} onLeave={warnNow} />
    {!catalogue && error == null && <Loading locale={locale}><div className="workshop-services">{[1, 2, 3, 4, 5].map((item) =>
      <div className="workshop-panel workshop-shape" key={item}><Bars widths={[45, 70, 95, 80]} /></div>)}</div></Loading>}
    <div className="workshop-services">{catalogue?.services.map((service) => <article className="workshop-panel" key={service.code}>
      <p className="workshop-kicker">{service.minutes} {text("min", "phút")} · {servicePrice(service, catalogue.usd_rate, { locale, currency })}</p>
      <h2>{service[`name_${locale}`]}</h2><p>{scopes[service.code] ? text(...scopes[service.code]) : null}</p>
      <Button variant={service.assessment ? "default" : "outline"} aria-pressed={service.code === selected?.code} onClick={() => setSelected(service)}>{text("Choose", "Chọn")} {service[`name_${locale}`]}</Button>
    </article>)}</div>
    {currency === "USD" && <RateCredit locale={locale} rate={catalogue?.usd_rate} />}
    {selected && catalogue && <section aria-label={text("Select an appointment", "Chọn lịch hẹn")}>
      <h2 ref={picker} tabIndex={-1}>{selected[`name_${locale}`]}</h2>
      <p>{selected.assessment ? text("No payment to book. If you approve repairs, settle the quote at the store.", "Không cần thanh toán khi đặt lịch. Nếu đồng ý sửa chữa, bạn thanh toán tại cửa hàng.") : text("Prepaid at checkout. Parts and work outside the stated scope are not included. Cancel before the start for a full refund; a no-show keeps a 30% fee.", "Thanh toán trước bằng thẻ khi đặt đơn. Không bao gồm phụ tùng và công việc ngoài phạm vi nêu trên. Hủy trước giờ hẹn được hoàn toàn bộ; nếu vắng mặt, xưởng giữ 30%.")}</p>
      <SlotPicker key={selected.code} locale={locale} service={selected.code} stores={catalogue.stores} askContact={selected.assessment} busy={busy} onPick={async (store_id, starts_at, service_revision, contact) => {
        // A press straight from the field shows the warning first; the next press confirms.
        if (unsafeToRide(words) && (!warned || Date.now() - warnedAt.current < 1000)) {
          warnNow();
          setHeld(true);
          requestAnimationFrame(() => document.getElementById("fault-warning")?.scrollIntoView({ block: "center" }));
          return;
        }
        setHeld(false);
        setBusy(true);
        try {
          if (selected.assessment) {
            await post("/bookings/assessment-session", {});
            const body = { store_id, starts_at, service_revision, contact };
            const payload = JSON.stringify(body);
            if (replay.current?.payload !== payload) replay.current = { payload, key: crypto.randomUUID() };
            const booking = await post<Booking>("/bookings/assessments", body, replay.current.key);
            navigate(`/workshop/bookings/${booking.id}`);
          } else {
            const cart = await read<{ checkout_id: string; revision: number }>("/cart");
            await post("/cart/services", { checkout_id: cart.checkout_id, revision: cart.revision, store_id, starts_at, service: selected.code });
            navigate("/cart");
          }
        } finally { setBusy(false); }
      }} />
    </section>}
    <Ownership locale={locale} />
  </section>;
}
