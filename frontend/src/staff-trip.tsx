import { useRef, useState } from "react";
import type { Locale } from "./api";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle } from "./components/ui/alert-dialog";
import { Input } from "./components/ui/input";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { TripCard, TripUnknown, type Seen } from "./delivery-trip";
import { WaitButton } from "./states";

const speeds = [1, 2, 5, 10, 30];

type Question = { title: string; text: string; label: string; yes: () => void };

/** Asks before a record that cannot be undone. The question stays while the dialog fades out. */
function useQuestion(locale: Locale) {
  const [question, setQuestion] = useState<Question>();
  const [open, setOpen] = useState(false);
  const dialog = <AlertDialog open={open} onOpenChange={setOpen}>
    {question && <AlertDialogContent>
      <AlertDialogHeader>
        <AlertDialogTitle>{question.title}</AlertDialogTitle>
        <AlertDialogDescription>{question.text}</AlertDialogDescription>
      </AlertDialogHeader>
      <AlertDialogFooter>
        <AlertDialogCancel>{locale === "vi" ? "Hủy" : "Cancel"}</AlertDialogCancel>
        <AlertDialogAction type="button" onClick={() => { setOpen(false); question.yes(); }}>{question.label}</AlertDialogAction>
      </AlertDialogFooter>
    </AlertDialogContent>}
  </AlertDialog>;
  return { dialog, ask: (next: Question) => { setQuestion(next); setOpen(true); } };
}

const noMoreVisits = (vi: boolean) => vi ? "Kiện hàng sẽ không được giao lại và phải về cửa hàng. Tiền hàng chỉ được hoàn khi hàng đã về. Không sửa lại được." : "The parcel will not be sent again and must come back to the store. Its items are refunded only once they are back. This cannot be undone.";
const secondMiss = (vi: boolean) => ({ title: vi ? "Ghi nhận lần giao hụt thứ hai?" : "Record the second missed visit?", text: noMoreVisits(vi) });

/** Runs the simulated delivery of one shipment. The parcel leaves by the rules of the ordinary dispatch, and only a person marks it delivered. With `cash` still to collect, the cash section of the page records how the visit ended. */
export function TripDesk({ locale, path, shipment, seen, late, name, cash, busy, error, act }: {
  locale: Locale; path: string; shipment: { id: string; status: string; tracking: string | null; cash_delivery_attempts?: number }; seen?: Seen; late: boolean; name?: string; cash?: string; busy: boolean; error: string; act: (action: string, body: object) => Promise<void>;
}) {
  const vi = locale === "vi";
  const latest = useRef(seen);
  latest.current = seen;
  // After a change the buttons wait for the new state: the old one names a trip and a revision that are gone.
  const [stale, setStale] = useState<Seen>();
  const { dialog, ask } = useQuestion(locale);
  const row = seen?.deliveries.find((delivery) => delivery.shipment_id === shipment.id);
  const trip = row?.trip;
  const send = async (body: object) => { await act(`/shipments/${shipment.id}/trip`, body); setStale(latest.current); };
  const wait = !!seen && stale === seen;
  const steer = (action: string, more = {}) => void send({ action, trip_id: trip?.id, revision: trip?.revision, ...more });
  const riding = trip?.state === "moving" || trip?.state === "paused";
  if (shipment.status === "shipped" && shipment.tracking && !trip) return <p className="trip-note">{vi ? "Kiện hàng đã có mã vận đơn nên không giao mô phỏng được." : "The parcel has a tracking number, so its delivery cannot be simulated."}</p>;
  return <>
    {seen && row ? <TripCard locale={locale} path={path} row={row} seen={seen} name={name} desk cash={cash} /> : <TripUnknown locale={locale} shipment={shipment} seen={seen} late={late} name={name} />}
    {riding && <div className="staff-actions" role="group" aria-label={vi ? "Điều khiển mô phỏng" : "Simulation controls"}>
      <WaitButton type="button" busy={busy} error={error} disabled={wait} onClick={() => steer(trip.state === "paused" ? "resume" : "pause")}>{trip.state === "paused" ? (vi ? "Đi tiếp" : "Resume") : (vi ? "Tạm dừng" : "Pause")}</WaitButton>
      <WaitButton type="button" busy={busy} error={error} variant="outline" disabled={wait} onClick={() => steer("next")}>{vi ? "Sang bước tiếp theo" : "Next step"}</WaitButton>
      <label>{vi ? "Tốc độ đi" : "Riding speed"}<NativeSelect value={trip.speed} disabled={busy || wait} onChange={(event) => steer("speed", { speed: Number(event.target.value) })}>
        {speeds.map((speed) => <NativeSelectOption key={speed} value={speed}>{speed === 1 ? (vi ? "Bình thường" : "Normal") : (vi ? `Nhanh gấp ${speed}` : `${speed} times faster`)}</NativeSelectOption>)}
      </NativeSelect></label>
    </div>}
    {(riding || trip?.state === "arrived") && !cash && <form className="staff-actions" onSubmit={(event) => {
      event.preventDefault();
      const reason = new FormData(event.currentTarget).get("reason");
      const label = vi ? "Ghi nhận giao hụt" : "Record failed attempt";
      // The second miss ends the delivery for good.
      if (shipment.cash_delivery_attempts) ask({ ...secondMiss(vi), label, yes: () => steer("fail", { reason }) });
      else steer("fail", { reason });
    }}>
      <div className="grid gap-1"><label>{vi ? "Lý do giao hụt" : "Reason for the failed attempt"}<Input name="reason" required maxLength={500} pattern=".*\S.*" aria-describedby={`trip-reason-${shipment.id}`} /></label>
      <small id={`trip-reason-${shipment.id}`}>{vi ? "Khách sẽ thấy lý do này." : "The customer sees this reason."}</small></div>
      <WaitButton type="submit" busy={busy} error={error} variant="outline" disabled={wait}>{vi ? "Ghi nhận giao hụt" : "Record failed attempt"}</WaitButton>
    </form>}
    {(shipment.status === "preparing" || trip?.state === "failed") && <form className="staff-actions" onSubmit={(event) => {
      event.preventDefault();
      void send({ action: "start", pace: new FormData(event.currentTarget).get("pace") });
    }}>
      <label>{vi ? "Tốc độ mô phỏng" : "Simulation pace"}<NativeSelect name="pace" defaultValue="demo">
        <NativeSelectOption value="demo">{vi ? "Trình diễn, khoảng 2 phút" : "Demo, about 2 minutes"}</NativeSelectOption>
        <NativeSelectOption value="real">{vi ? "Như thật, 30 đến 60 phút" : "True to life, 30 to 60 minutes"}</NativeSelectOption>
      </NativeSelect></label>
      <WaitButton type="submit" busy={busy} error={error} disabled={wait}>{trip ? (vi ? "Giao lại (mô phỏng)" : "Deliver again (simulated)") : (vi ? "Bắt đầu giao (mô phỏng)" : "Start simulated delivery")}</WaitButton>
    </form>}
    {dialog}
  </>;
}

/** A parcel already paid by card that nobody took: the visits, then its way back. The refund starts only with "Parcel is back". */
export function ParcelBack({ locale, shipment, seen, busy, error, act }: {
  locale: Locale; shipment: { id: string; status: string; tracking: string | null; cash_delivery_attempts?: number }; seen?: Seen; busy: boolean; error: string; act: (action: string, body: object, key: string) => Promise<void>;
}) {
  const vi = locale === "vi";
  // The same record keeps its key, so the server counts a repeated one once.
  const last = useRef({ record: "", key: "" });
  const { dialog, ask } = useQuestion(locale);
  const attempts = shipment.cash_delivery_attempts ?? 0;
  const trip = seen?.deliveries.find((delivery) => delivery.shipment_id === shipment.id)?.trip;
  const back = shipment.status === "returning";
  // A ride on the road ends with its own form; a counted miss waits for the next ride.
  const missable = shipment.tracking ? !trip : trip?.state === "failed" && trip.attempt > attempts;
  const send = (body: object) => {
    const record = JSON.stringify(body);
    if (last.current.record !== record) last.current = { record, key: crypto.randomUUID() };
    void act(`/shipments/${shipment.id}/attempt`, body, last.current.key);
  };
  return <><form key={`${shipment.status} ${attempts}`} className="staff-actions" onSubmit={(event) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const submitter = event.nativeEvent.submitter as HTMLButtonElement | null;
    const action = submitter?.value;
    const reason = String(form.get("reason")).trim();
    const label = submitter?.textContent ?? "";
    if (action === "absent") {
      const miss = () => send({ action, reason, failed_attempts: attempts });
      return attempts ? ask({ ...secondMiss(vi), label, yes: miss }) : miss();
    }
    const condition = form.get("condition");
    const sale = condition === "saleable";
    ask({ label, ...(back ? {
      yes: () => send({ action, reason, condition }),
      title: vi ? "Kiện hàng đã về cửa hàng?" : "Is the parcel back at the store?",
      text: vi ? `${sale ? "Hàng được nhập lại kho để bán." : "Hàng được để riêng, không bán."} Tiền hàng được hoàn cho khách, không gồm phí giao hàng. Không sửa lại được.` : `${sale ? "The items go back into stock for sale." : "The items are set aside and not sold."} The customer is refunded for them, without the delivery fee. This cannot be undone.`,
    } : {
      yes: () => send({ action, reason }),
      title: vi ? "Ghi nhận khách từ chối?" : "Record that the customer refused?",
      text: noMoreVisits(vi),
    }) });
  }}>
    {back && <label>{vi ? "Tình trạng hàng" : "Condition of the items"}<NativeSelect name="condition" required defaultValue="">
      <NativeSelectOption value="" disabled>{vi ? "Chọn một mục" : "Choose an option"}</NativeSelectOption>
      <NativeSelectOption value="saleable">{vi ? "Còn tốt, bán được" : "Good, can be sold"}</NativeSelectOption>
      <NativeSelectOption value="quarantine">{vi ? "Để riêng, không bán" : "Set aside, not for sale"}</NativeSelectOption>
    </NativeSelect></label>}
    <label>{back ? vi ? "Ghi chú khi nhận lại" : "Note on the returned items" : vi ? "Lý do không giao được" : "Reason it was not delivered"}<Input name="reason" required maxLength={500} pattern=".*\S.*" /></label>
    {back ? <WaitButton type="submit" value="return" busy={busy} error={error}>{vi ? "Đã nhận lại, hoàn tiền hàng" : "Parcel is back, refund its items"}</WaitButton> : <>
      {missable && <WaitButton type="submit" value="absent" variant="outline" busy={busy} error={error}>{vi ? "Không gặp khách" : "Customer missed"}</WaitButton>}
      <WaitButton type="submit" value="refuse" variant="outline" busy={busy} error={error}>{vi ? "Khách từ chối" : "Customer refused"}</WaitButton></>}
  </form>
    {dialog}</>;
}
