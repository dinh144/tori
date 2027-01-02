import { useEffect, useRef, useState } from "react";
import { ShopApiError, shopRequest } from "./api";
import type { Locale } from "./api";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle, AlertDialogTrigger } from "./components/ui/alert-dialog";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { Textarea } from "./components/ui/textarea";
import { ConfirmButton } from "./confirm-button";
import { embedded } from "./embedded";
import { WaitButton } from "./states";
import { optionText } from "./variant-choices";
import { storeName, type Store } from "./use-stores";
import { day } from "./warranty";

export type Aftercare = {
  cancel_pickup: boolean;
  cancel_shipment_ids: string[];
  return_units: { unit_id: string; cutoff_at: string; change_of_mind: boolean; exchange?: { sku: string; options: Record<string, string>; status: "available" | "out_of_stock" | "price_differs" }[] }[];
  return_claims: { id: string; unit_id: string; status: string; requested_at: string; photos?: string[]; exchange?: { options: Record<string, string>; reserved: boolean; expires_at: string | null } | null }[];
};

type AftercareOrder = {
  revision: number;
  pickup_store_id: number | null;
  aftercare: Aftercare;
  lines: { id: string; name: string; options: Record<string, string> }[];
  units: { id: string; line_id: string; shipment_id: string | null; net_minor: number; disposition: string }[];
  shipments: { id: string; store_id: number; status: string; promised_on: string }[];
  fee_minor: number;
  cash?: { state: string; deposit_minor?: number } | null;
};

type Attempt = { endpoint: string; key: string; body?: object; done: "cancelled" | "requested" | "withdrawn" | "exchangeRequested" };
const successes = ["cancelled", "requested", "withdrawn", "exchangeRequested"];
const exchangeErrors = ["exchange_price_differs", "exchange_out_of_stock", "exchange_unavailable"] as const;

const copy = {
  en: {
    noActions: "No actions available", cancel: "Cancel goods", pickup: "Cancel all goods for pickup", shipments: "Cancel selected shipments", shipment: "Shipment",
    cancelTerms: "Cancellation applies only to the selected goods, not workshop visits.", confirm: "I want to cancel these goods", cancelTitle: "Cancel and get {amount} back?", cancelRefund: "We refund {amount} the way you paid. This cannot be undone: to get these goods again you place a new order.", cancelUnpaidTitle: "Cancel these goods?", cancelUnpaid: "No money was paid for them, so there is nothing to refund. This cannot be undone: to get these goods again you place a new order.", keepGoods: "Keep goods",
    returns: "Request a return", issue: "Return type", choose: "Choose a return type", reason: "Reason for return", send: "Send return request", unit: "Unit",
    terms: "Returns are reviewed before any refund. Delivery fees are not refunded for returns.", cutoff: "Change-of-mind cutoff (exclusive)",
    bring: "Next, bring the item to {store}. We inspect it there.", claims: "Return and exchange requests", cancelled: "Cancellation recorded. Check Refunds for any amount due.", cancelledUnpaid: "Cancellation recorded. You have nothing to pay.", requested: "Return request received. Submitting a request does not issue a refund.",
    stale: "The order or its eligibility changed. Review the updated order and select again.", refreshError: "Could not refresh the order. Update its status before trying again.",
    uncertain: "The result could not be confirmed. Retry the same submission to check it without creating a duplicate.", retry: "Retry same submission",
    withdraw: "Withdraw request", withdrawTitle: "Withdraw this request?", withdrawTerms: "The item stays with you and the return deadline does not change. After the deadline you can no longer return it for a change of mind.", keep: "Keep request", withdrawn: "Request withdrawn.",
    photos: "Photos of the fault (optional)", photoTerms: "Up to 3 JPEG or PNG photos of one item, 8 MiB and 4096 px per side at most. Only you and the shop can see them.", photoChoice: "Choose at most 3 photos and only one item.", photo: "Photo",
    photoInvalid: "A photo could not be read. Use a JPEG or PNG up to 8 MiB and 4096 px per side. Nothing was sent.", photoLimit: "You have uploaded too many photos. Try again in a minute. If that does not work, send the request without photos or try again tomorrow.", photoFailed: "The photos could not be uploaded. Nothing was sent, please try again.",
    exchange: "Exchange size or colour", exchangeTerms: "Same product and same price only. The unused item must reach the shop first. The shop keeps the new one for 7 days after approval and hands it over once the old one passes inspection; otherwise the request goes on as a return.",
    target: "New size or colour", chooseTarget: "Choose what you want instead", outOfStock: "out of stock", priceDiffers: "different price",
    priceHelp: "An exchange cannot cover a price difference. For an option with a different price, return this item and buy the other one.",
    exchangeRequested: "Exchange request received. Keep the item until the shop approves.", exchange_price_differs: "That option now has a different price, so it cannot be exchanged. Return this item and buy the other one.",
    exchange_out_of_stock: "That option is now out of stock at the shop that handles this item. Choose another one or return the item.", exchange_unavailable: "That option is no longer sold. Choose another one or return the item.",
    exchangeTo: "Exchange for", kept: "kept for you until", waits: "ready for you at the shop", notKept: "no longer kept: this goes on as a return with a refund",
    issues: { change_of_mind: "Change of mind", faulty: "Faulty goods", wrong: "Wrong goods", wrong_fit: "Wrong fit" },
    statuses: { requested: "Awaiting review", approved: "Approved", received: "Received for inspection", rejected: "Rejected", completed: "Return completed", withdrawn: "Withdrawn", exchanged: "Exchanged" },
  },
  vi: {
    noActions: "Không còn thao tác khả dụng", cancel: "Hủy hàng", pickup: "Hủy toàn bộ hàng nhận tại cửa hàng", shipments: "Hủy các kiện hàng đã chọn", shipment: "Kiện hàng",
    cancelTerms: "Chỉ hủy hàng đã chọn, không hủy lịch hẹn xưởng.", confirm: "Tôi muốn hủy các món hàng này", cancelTitle: "Hủy và nhận lại {amount}?", cancelRefund: "Chúng tôi hoàn {amount} theo cách bạn đã trả. Không thể hoàn tác: muốn mua lại, bạn phải đặt đơn mới.", cancelUnpaidTitle: "Hủy các món hàng này?", cancelUnpaid: "Chưa có khoản tiền nào được trả cho hàng này nên không có gì phải hoàn. Không thể hoàn tác: muốn mua lại, bạn phải đặt đơn mới.", keepGoods: "Giữ hàng",
    returns: "Yêu cầu trả hàng", issue: "Loại yêu cầu trả hàng", choose: "Chọn loại yêu cầu", reason: "Lý do trả hàng", send: "Gửi yêu cầu trả hàng", unit: "Món",
    terms: "Yêu cầu được xem xét trước khi hoàn tiền. Phí giao hàng không được hoàn khi trả hàng.", cutoff: "Hạn đổi ý (không bao gồm thời điểm này)",
    bring: "Bước tiếp theo: hãy mang món hàng đến {store} để kiểm tra.", claims: "Yêu cầu trả, đổi hàng đã gửi", cancelled: "Đã ghi nhận hủy hàng. Xem mục Hoàn tiền để biết số tiền chờ hoàn.", cancelledUnpaid: "Đã ghi nhận hủy hàng. Bạn không phải trả tiền.", requested: "Đã nhận yêu cầu trả hàng. Việc gửi yêu cầu không đồng nghĩa với hoàn tiền.",
    stale: "Đơn hàng hoặc điều kiện đã thay đổi. Hãy kiểm tra đơn đã cập nhật và chọn lại.", refreshError: "Không thể tải lại đơn hàng. Hãy cập nhật trạng thái trước khi thử lại.",
    uncertain: "Chưa thể xác nhận kết quả. Hãy gửi lại cùng yêu cầu để kiểm tra mà không tạo yêu cầu trùng lặp.", retry: "Gửi lại cùng yêu cầu",
    withdraw: "Rút yêu cầu", withdrawTitle: "Rút yêu cầu này?", withdrawTerms: "Bạn giữ lại món hàng, hạn trả hàng không thay đổi. Quá hạn đó, bạn không thể trả hàng vì đổi ý nữa.", keep: "Giữ yêu cầu", withdrawn: "Đã rút yêu cầu.",
    photos: "Ảnh chỗ lỗi (không bắt buộc)", photoTerms: "Tối đa 3 ảnh JPEG hoặc PNG của một món, mỗi ảnh tối đa 8 MiB và 4096 px mỗi chiều. Chỉ bạn và cửa hàng xem được.", photoChoice: "Chọn tối đa 3 ảnh và chỉ một món.", photo: "Ảnh",
    photoInvalid: "Có ảnh không đọc được. Hãy dùng ảnh JPEG hoặc PNG, tối đa 8 MiB và 4096 px mỗi chiều. Yêu cầu chưa được gửi.", photoLimit: "Bạn đã tải lên quá nhiều ảnh. Hãy thử lại sau một phút. Nếu vẫn không được, hãy gửi yêu cầu không kèm ảnh hoặc thử lại vào ngày mai.", photoFailed: "Chưa tải được ảnh lên. Yêu cầu chưa được gửi, hãy thử lại.",
    exchange: "Đổi cỡ hoặc màu", exchangeTerms: "Chỉ đổi cùng sản phẩm và cùng giá. Món chưa dùng phải về cửa hàng trước. Cửa hàng giữ món mới 7 ngày sau khi duyệt và giao khi món cũ đạt kiểm tra; nếu không đạt, yêu cầu được xử lý như trả hàng.",
    target: "Cỡ hoặc màu mới", chooseTarget: "Chọn món muốn đổi", outOfStock: "hết hàng", priceDiffers: "khác giá",
    priceHelp: "Đổi hàng không bù được chênh lệch giá. Với lựa chọn khác giá, hãy trả món này rồi mua món kia.",
    exchangeRequested: "Đã nhận yêu cầu đổi hàng. Hãy giữ món hàng cho đến khi cửa hàng duyệt.", exchange_price_differs: "Lựa chọn đó nay đã khác giá nên không đổi được. Hãy trả món này rồi mua món kia.",
    exchange_out_of_stock: "Lựa chọn đó nay đã hết tại cửa hàng xử lý món này. Hãy chọn món khác hoặc trả hàng.", exchange_unavailable: "Lựa chọn đó không còn bán. Hãy chọn món khác hoặc trả hàng.",
    exchangeTo: "Đổi sang", kept: "giữ cho bạn đến", waits: "đang chờ bạn tại cửa hàng", notKept: "không còn giữ hàng: yêu cầu được xử lý như trả hàng có hoàn tiền",
    issues: { change_of_mind: "Đổi ý", faulty: "Hàng lỗi", wrong: "Giao sai hàng", wrong_fit: "Không tương thích" },
    statuses: { requested: "Chờ xem xét", approved: "Đã duyệt", received: "Đã nhận để kiểm tra", rejected: "Đã từ chối", completed: "Đã hoàn tất trả hàng", withdrawn: "Đã rút", exchanged: "Đã đổi" },
  },
};

async function uploadPhoto(path: string, file: File) {
  const response = await fetch(`/api${path}/return-photos`, { method: "POST", credentials: "same-origin", body: file, headers: { "Content-Type": "application/octet-stream" } });
  if (!response.ok) throw new ShopApiError(response.status);
  return (await response.json() as { id: string }).id;
}

export function CustomerAftercare({ locale, path, order, stores, money, time, refreshVersion, reload }: {
  locale: Locale; path: string; order: AftercareOrder; stores?: Store[]; money: (amount: number) => string;
  time: (timestamp: string) => string; refreshVersion: number; reload: () => Promise<void>;
}) {
  const text = copy[locale];
  const { aftercare } = order;
  const [shipmentIds, setShipmentIds] = useState<string[]>([]);
  const [unitIds, setUnitIds] = useState<string[]>([]);
  const [confirmed, setConfirmed] = useState(false);
  const [issue, setIssue] = useState("");
  const [reason, setReason] = useState("");
  const [target, setTarget] = useState("");
  const [photos, setPhotos] = useState<File[]>([]);
  const photoInput = useRef<HTMLInputElement>(null);
  const uploads = useRef(new Map<File, string>());
  const [withdrawing, setWithdrawing] = useState<string>();
  const [attempt, setAttempt] = useState<Attempt>();
  const [busy, setBusy] = useState(false);
  const sending = useRef(false);
  const [notice, setNotice] = useState<Attempt["done"] | typeof exchangeErrors[number] | "stale" | "refreshError" | "uncertain" | "photoInvalid" | "photoLimit" | "photoFailed">();
  const [failedRefresh, setFailedRefresh] = useState<number>();
  const cancellationNotice = useRef<HTMLParagraphElement>(null);
  useEffect(() => {
    if (notice === "cancelled") cancellationNotice.current?.focus();
  }, [notice]);
  const [selectionRevision, setSelectionRevision] = useState(order.revision);
  const eligibleShipments = order.shipments.filter((shipment) => aftercare.cancel_shipment_ids.includes(shipment.id));
  const exchanging = issue === "exchange";
  const eligibleUnits = aftercare.return_units.filter((unit) => exchanging ? unit.exchange?.length : issue !== "change_of_mind" || unit.change_of_mind);
  const currentSelection = selectionRevision === order.revision;
  const selectedShipments = currentSelection ? eligibleShipments.map(({ id }) => id).filter((id) => shipmentIds.includes(id)) : [];
  const selectedUnits = currentSelection ? eligibleUnits.map(({ unit_id }) => unit_id).filter((id) => unitIds.includes(id)) : [];
  const options = exchanging ? eligibleUnits.find((unit) => unit.unit_id === selectedUnits[0])?.exchange ?? [] : [];
  const targetMissing = exchanging && !options.some((option) => option.sku === target && option.status === "available");
  const chosenPhotos = issue === "faulty" ? photos : [];
  const photoProblem = chosenPhotos.length > 3 || chosenPhotos.length > 0 && selectedUnits.length > 1;
  // The amount cancel_order reserves: the fee comes back only when no parcel is left.
  const refund = order.cash?.state === "cash_due" ? order.cash.deposit_minor ?? 0
    : order.units.filter((unit) => aftercare.cancel_pickup || selectedShipments.includes(unit.shipment_id ?? "")).reduce((sum, unit) => sum + unit.net_minor, 0)
      + (order.shipments.length && order.shipments.every((shipment) => shipment.status === "cancelled" || selectedShipments.includes(shipment.id)) ? order.fee_minor : 0);
  const disabled = busy || !!attempt || failedRefresh === refreshVersion;

  function startSelection() {
    if (currentSelection) return;
    setSelectionRevision(order.revision);
    setShipmentIds([]);
    setUnitIds([]);
    setConfirmed(false);
  }

  function returnStore(id: string) {
    const shipment = order.shipments.find((item) => item.id === order.units.find((unit) => unit.id === id)?.shipment_id);
    const store = stores?.find((item) => item.id === (shipment?.store_id ?? order.pickup_store_id));
    return store ? storeName(store, locale) : locale === "vi" ? "cửa hàng" : "the store";
  }

  function unitLabel(id: string, price = true) {
    const unit = order.units.find((item) => item.id === id);
    const line = unit && order.lines.find((item) => item.id === unit.line_id);
    if (!unit || !line) return id;
    const ordinal = order.units.filter((item) => item.line_id === unit.line_id).indexOf(unit) + 1;
    return [line.name, optionText(line.options, locale), `${text.unit} ${ordinal}`, price && money(unit.net_minor)].filter(Boolean).join(" · ");
  }

  async function submit(next: Attempt) {
    if (sending.current) return;
    sending.current = true;
    setBusy(true);
    setNotice(undefined);
    let outcome: typeof notice = next.done;
    try {
      await shopRequest(`${path}/${next.endpoint}`, "POST", next.body, { "Idempotency-Key": next.key });
    } catch (error) {
      if (!(error instanceof ShopApiError) || error.status >= 500) {
        setAttempt(next);
        setNotice("uncertain");
        sending.current = false;
        setBusy(false);
        return;
      }
      const { code } = error;
      outcome = exchangeErrors.find((known) => known === code) ?? "stale";
    }
    try {
      await reload();
      setNotice(outcome);
    } catch {
      setNotice("refreshError");
      setFailedRefresh(refreshVersion);
    } finally {
      setAttempt(undefined);
      setShipmentIds([]);
      setUnitIds([]);
      setPhotos([]);
      if (photoInput.current) photoInput.current.value = "";
      setConfirmed(false);
      sending.current = false;
      setBusy(false);
    }
  }

  async function sendReturn() {
    if (sending.current) return;
    const body = {
      revision: order.revision, unit_ids: selectedUnits, reason: reason.trim(),
      ...(exchanging ? { issue: "change_of_mind", exchange_sku: target } : { issue }),
    };
    if (chosenPhotos.length) {
      sending.current = true;
      setBusy(true);
      setNotice(undefined);
      try {
        // A photo that arrived is kept for the next try.
        for (const file of chosenPhotos) {
          if (!uploads.current.has(file)) uploads.current.set(file, await uploadPhoto(path, file));
        }
      } catch (error) {
        const status = error instanceof ShopApiError ? error.status : 0;
        setNotice([413, 415, 422].includes(status) ? "photoInvalid" : status === 429 ? "photoLimit" : "photoFailed");
        setBusy(false);
        return;
      } finally {
        sending.current = false;
      }
    }
    await submit({
      endpoint: "returns", done: exchanging ? "exchangeRequested" : "requested", key: crypto.randomUUID(),
      body: chosenPhotos.length ? { ...body, photo_ids: chosenPhotos.map((file) => uploads.current.get(file)) } : body,
    });
  }

  const cancellable = aftercare.cancel_pickup || eligibleShipments.length > 0;
  const cancelForm = <>
    <p className="no-print">{text.cancelTerms}</p>
    <div className="checkout-fields no-print">
      <fieldset className="checkout-fields" disabled={disabled}>
        {eligibleShipments.map((shipment) => <label key={shipment.id}>
          <input type="checkbox" checked={selectedShipments.includes(shipment.id)} onChange={(event) => {
            startSelection();
            setShipmentIds(event.target.checked ? [...selectedShipments, shipment.id] : selectedShipments.filter((id) => id !== shipment.id));
            setConfirmed(false);
          }} /> {text.shipment} {order.shipments.indexOf(shipment) + 1} · {day(shipment.promised_on, locale)} · {order.units.filter((unit) => unit.shipment_id === shipment.id).map((unit) => unitLabel(unit.id)).join(", ")}
        </label>)}
        <label><input type="checkbox" checked={currentSelection && confirmed} onChange={(event) => { startSelection(); setConfirmed(event.target.checked); }} required /> {text.confirm}</label>
      </fieldset>
      <ConfirmButton locale={locale} disabled={disabled || !currentSelection || !confirmed || (!aftercare.cancel_pickup && !selectedShipments.length)} label={aftercare.cancel_pickup ? text.pickup : text.shipments}
        title={(refund ? text.cancelTitle : text.cancelUnpaidTitle).replace("{amount}", money(refund))} text={(refund ? text.cancelRefund : text.cancelUnpaid).replace("{amount}", money(refund))} keep={text.keepGoods}
        onConfirm={() => void submit({ endpoint: "cancel", done: "cancelled", key: crypto.randomUUID(), body: { revision: order.revision, shipment_ids: selectedShipments } })} />
    </div>
  </>;

  return <>
    {cancellable && (embedded
      ? <details className="order-new-return no-print" name="order-action"><summary>{text.cancel}</summary>{cancelForm}</details>
      : <><h2 className="no-print">{text.cancel}</h2>{cancelForm}</>)}
    {embedded && !cancellable && !aftercare.return_claims.length && !aftercare.return_units.length && <p>{text.noActions}</p>}
    {aftercare.return_claims.length > 0 && <><h2 id="order-return-requests" tabIndex={-1}>{text.claims}</h2><ul>{aftercare.return_claims.map((claim) => <li key={claim.id}>
      {unitLabel(claim.unit_id, !claim.exchange)} · {text.statuses[claim.status as keyof typeof text.statuses] ?? claim.status} · {time(claim.requested_at)}
      {claim.exchange && ` · ${text.exchangeTo} ${optionText(claim.exchange.options, locale)}`}
      {claim.exchange && ["approved", "received"].includes(claim.status) && ` · ${!claim.exchange.reserved ? text.notKept : claim.exchange.expires_at ? `${text.kept} ${time(claim.exchange.expires_at)}` : text.waits}`}
      {claim.status === "approved" && <p>{text.bring.replace("{store}", returnStore(claim.unit_id))}</p>}
      {["requested", "approved"].includes(claim.status) && <AlertDialog open={withdrawing === claim.id} onOpenChange={(open) => setWithdrawing(open ? claim.id : undefined)}>
        <AlertDialogTrigger render={<Button type="button" variant="outline" className="ms-2" disabled={disabled} />}>{text.withdraw}</AlertDialogTrigger>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{text.withdrawTitle}</AlertDialogTitle>
            <AlertDialogDescription>{unitLabel(claim.unit_id)}. {text.withdrawTerms}</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>{text.keep}</AlertDialogCancel>
            <AlertDialogAction type="button" onClick={() => {
              setWithdrawing(undefined);
              void submit({ endpoint: `returns/${claim.id}/withdraw`, done: "withdrawn", key: crypto.randomUUID() });
            }}>{text.withdraw}</AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>}
      {!!claim.photos?.length && <span className="mt-2 flex flex-wrap gap-2">{claim.photos.map((id, index) => <a key={id} href={`/api${path}/return-photos/${id}`} target="_blank" rel="noreferrer">
        <img className="h-20 w-20 object-cover" src={`/api${path}/return-photos/${id}`} alt={`${text.photo} ${index + 1}`} loading="lazy" />
      </a>)}</span>}
    </li>)}</ul></>}
    {aftercare.return_units.length > 0 && <details className="order-new-return no-print" name={embedded ? "order-action" : undefined} open={!embedded && !aftercare.return_claims.some((claim) => claim.status === "requested")}>
      <summary>{text.returns}</summary>
      <p className="no-print">{text.terms}</p>
      <form className="checkout-fields no-print" onSubmit={(event) => {
        event.preventDefault();
        if (!disabled && issue && selectedUnits.length && selectedUnits.length <= 100 && reason.trim() && !photoProblem && !targetMissing) void sendReturn();
      }}>
        <fieldset className="checkout-fields" disabled={disabled}>
          <label>{text.issue}<NativeSelect value={issue} onChange={(event) => { setIssue(event.target.value); setUnitIds([]); setPhotos([]); }} required>
            <NativeSelectOption value="">{text.choose}</NativeSelectOption>
            {Object.entries(text.issues).map(([value, label]) => <NativeSelectOption key={value} value={value} disabled={value === "change_of_mind" && !aftercare.return_units.some((unit) => unit.change_of_mind)}>{label}</NativeSelectOption>)}
            {aftercare.return_units.some((unit) => unit.exchange?.length) && <NativeSelectOption value="exchange">{text.exchange}</NativeSelectOption>}
          </NativeSelect></label>
          {exchanging && <p>{text.exchangeTerms}</p>}
          {issue && eligibleUnits.map((unit) => <label key={unit.unit_id}>
            <input type={exchanging ? "radio" : "checkbox"} name="return-unit" checked={selectedUnits.includes(unit.unit_id)} onChange={(event) => {
              startSelection();
              if (exchanging) {
                setTarget("");
                setUnitIds([unit.unit_id]);
              } else setUnitIds(event.target.checked ? [...selectedUnits, unit.unit_id] : selectedUnits.filter((id) => id !== unit.unit_id));
            }} /> {unitLabel(unit.unit_id)}{(exchanging || issue === "change_of_mind") && ` · ${text.cutoff}: ${time(unit.cutoff_at)}`}
          </label>)}
          {options.length > 0 && <>
            <label>{text.target}<NativeSelect value={target} onChange={(event) => setTarget(event.target.value)} required>
              <NativeSelectOption value="">{text.chooseTarget}</NativeSelectOption>
              {options.map((option) => <NativeSelectOption key={option.sku} value={option.sku} disabled={option.status !== "available"}>
                {optionText(option.options, locale) || option.sku}{option.status === "out_of_stock" ? ` · ${text.outOfStock}` : option.status === "price_differs" ? ` · ${text.priceDiffers}` : ""}
              </NativeSelectOption>)}
            </NativeSelect></label>
            {options.some((option) => option.status === "price_differs") && <p>{text.priceHelp}</p>}
          </>}
          <label>{text.reason}<Textarea value={reason} onChange={(event) => setReason(event.target.value)} maxLength={1000} required /></label>
          {issue === "faulty" && <>
            <label>{text.photos}<Input ref={photoInput} type="file" accept="image/jpeg,image/png" multiple aria-describedby="return-photo-terms" onChange={(event) => setPhotos([...event.target.files ?? []])} /></label>
            <p id="return-photo-terms">{text.photoTerms}</p>
            {photoProblem && <p role="alert">{text.photoChoice}</p>}
          </>}
        </fieldset>
        <Button type="submit" disabled={disabled || !issue || !selectedUnits.length || selectedUnits.length > 100 || !reason.trim() || photoProblem || targetMissing}>{text.send}</Button>
      </form>
    </details>}
    {notice && <p ref={cancellationNotice} tabIndex={notice === "cancelled" ? -1 : undefined} role={successes.includes(notice) ? "status" : "alert"} className="notice" data-tone={successes.includes(notice) ? "success" : undefined}>{text[notice === "cancelled" && order.cash?.state === "void" && !order.cash.deposit_minor ? "cancelledUnpaid" : notice]}</p>}
    {attempt && <WaitButton type="button" busy={busy} onClick={() => void submit(attempt)}>{text.retry}</WaitButton>}
  </>;
}
