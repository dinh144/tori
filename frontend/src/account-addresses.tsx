import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";
import { shopRequest, type Locale } from "./api";
import { Button } from "./components/ui/button";
import { FieldError } from "./components/ui/field";
import { Input } from "./components/ui/input";
import { ConfirmButton } from "./confirm-button";
import { isOnePhone } from "./one-phone";
import { usePageTitle } from "./page-title";
import { PlacePicker, type Province } from "./place-picker";
import { formatSavedAddress, mergeServedProvinces, type SavedAddress, type ServedZone } from "./saved-addresses";
import { request, RequestError } from "./staff-request";
import { ErrorState, Loading, Nothing, PageHeader, show, WaitButton } from "./states";
import "./account-addresses.css";

type AddressField = "recipient_name" | "phone" | "locality" | "ward" | "street";

const copyByLocale = {
  vi: {
    title: "Sổ địa chỉ",
    back: "Quay lại tài khoản",
    intro: "Lưu địa chỉ giao hàng để chọn nhanh khi thanh toán.",
    existingOrders: "Sửa hoặc xóa địa chỉ trong sổ không làm thay đổi các đơn đã đặt.",
    savedHeading: "Địa chỉ đã lưu",
    empty: "Chưa có địa chỉ.",
    defaultBadge: "Mặc định",
    setDefault: "Đặt làm mặc định",
    edit: "Sửa",
    delete: "Xóa",
    deleteTitle: "Xóa địa chỉ này?",
    deleteText: "Địa chỉ này sẽ bị xóa khỏi sổ địa chỉ của bạn. Các đơn hàng đã đặt vẫn giữ nguyên địa chỉ cũ.",
    addHeading: "Thêm địa chỉ mới",
    editHeading: "Sửa địa chỉ",
    label: "Tên gợi nhớ (không bắt buộc)",
    labelPlaceholder: "Ví dụ: Nhà riêng, Công ty",
    recipientName: "Họ và tên người nhận",
    phone: "Số điện thoại",
    province: "Tỉnh hoặc thành phố",
    ward: "Phường, xã hoặc đặc khu",
    street: "Số nhà, tên đường",
    fullStreet: "Số nhà, tên đường và phường, xã hoặc đặc khu",
    placeSearch: "Gõ để tìm",
    noPlace: "Không tìm thấy",
    isDefault: "Đặt làm địa chỉ mặc định",
    save: "Lưu địa chỉ",
    saveChanges: "Lưu thay đổi",
    cancel: "Hủy",
    savedNotice: "Đã lưu địa chỉ vào sổ.",
    updatedNotice: "Đã cập nhật địa chỉ.",
    defaultNotice: "Đã cập nhật địa chỉ mặc định.",
    deletedNotice: "Đã xóa địa chỉ khỏi sổ.",
    promotedNotice: (name: string) => `Đã xóa địa chỉ, “${name}” giờ là địa chỉ mặc định.`,
    loadError: "Không tải được sổ địa chỉ.",
    retry: "Thử lại",
    checkAddress: "Kiểm tra địa chỉ",
    saving: "Đang lưu…",
    saveError: "Không thể lưu địa chỉ. Hãy thử lại.",
    limitError: "Bạn đã lưu tối đa 20 địa chỉ. Hãy xóa bớt địa chỉ cũ trước khi thêm mới.",
    fix: {
      recipient_name: "Hãy nhập họ và tên người nhận.",
      phone: "Hãy nhập đúng một số điện thoại, ví dụ 0901234567. Số nước ngoài bắt đầu bằng dấu +.",
      locality: "Hãy chọn tỉnh hoặc thành phố trong danh sách.",
      ward: "Hãy chọn phường, xã hoặc đặc khu trong danh sách.",
      street: "Hãy nhập số nhà và tên đường.",
    },
  },
  en: {
    title: "Address book",
    back: "Back to account",
    intro: "Save delivery addresses to fill in faster at checkout.",
    existingOrders: "Editing or deleting an address here never changes orders already placed.",
    savedHeading: "Saved addresses",
    empty: "No saved addresses.",
    defaultBadge: "Default",
    setDefault: "Set as default",
    edit: "Edit",
    delete: "Delete",
    deleteTitle: "Delete this address?",
    deleteText: "This removes the address from your address book. Orders already placed keep their saved details.",
    addHeading: "Add a new address",
    editHeading: "Edit address",
    label: "Label (optional)",
    labelPlaceholder: "For example: Home, Office",
    recipientName: "Recipient full name",
    phone: "Phone number",
    province: "Province or city",
    ward: "Ward, commune or special zone",
    street: "House number and street",
    fullStreet: "House number, street, and ward, commune or special zone",
    placeSearch: "Type to search",
    noPlace: "No match",
    isDefault: "Set as default address",
    save: "Save address",
    saveChanges: "Save changes",
    cancel: "Cancel",
    savedNotice: "Address saved to your address book.",
    updatedNotice: "Address updated.",
    defaultNotice: "Default address updated.",
    deletedNotice: "Address removed from your address book.",
    promotedNotice: (name: string) => `Address removed, “${name}” is now your default address.`,
    loadError: "Could not load address book.",
    retry: "Try again",
    checkAddress: "Check the address",
    saving: "Saving…",
    saveError: "Could not save this address. Try again.",
    limitError: "You can save up to 20 addresses. Delete an old one before adding another.",
    fix: {
      recipient_name: "Enter the recipient's full name.",
      phone: "Enter exactly one phone number, for example 0901234567. Start a number from abroad with +.",
      locality: "Choose a province or city from the list.",
      ward: "Choose a ward, commune or special zone from the list.",
      street: "Enter the house number and street.",
    },
  },
} as const;

async function loadServedProvinces(): Promise<Province[]> {
  return mergeServedProvinces(await shopRequest<ServedZone[]>("/zones"));
}

function applySavedEntry(current: SavedAddress[], saved: SavedAddress): SavedAddress[] {
  const rest = current
    .filter((item) => item.id !== saved.id)
    .map((item) => (saved.is_default && item.is_default ? { ...item, is_default: false } : item));
  return [saved, ...rest].sort((a, b) => Number(b.is_default) - Number(a.is_default));
}

export function AccountAddresses({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const text = copyByLocale[locale];
  const navigate = useNavigate();
  usePageTitle(text.title);

  const [addresses, setAddresses] = useState<SavedAddress[]>();
  const [provinces, setProvinces] = useState<Province[]>([]);
  const [loadFailed, setLoadFailed] = useState(false);
  const [loadAttempt, setLoadAttempt] = useState(0);

  const [editingId, setEditingId] = useState<string | null>(null);
  const [label, setLabel] = useState("");
  const [recipientName, setRecipientName] = useState("");
  const [phone, setPhone] = useState("");
  const [locality, setLocality] = useState("");
  const [ward, setWard] = useState<string | null>(null);
  const [street, setStreet] = useState("");
  // Only what the customer ticked; until then the box follows the list, which can change while the form is open.
  const [chosenDefault, setChosenDefault] = useState<boolean>();

  const [wrong, setWrong] = useState<AddressField[]>([]);
  const [pending, setPending] = useState<"save" | "card">();
  const busy = pending !== undefined;
  const [notice, setNotice] = useState<string>();
  // Where the pressed button stands: the form, or the card of one address.
  const [error, setError] = useState<{ at: string; text: string }>();

  const formHeading = useRef<HTMLHeadingElement>(null);
  const summary = useRef<HTMLDivElement>(null);
  const status = useRef<HTMLParagraphElement>(null);
  // The pressed button can be gone by now, or stand far below the answer.
  useEffect(() => { if (notice) status.current?.focus(); }, [notice]);
  const province = provinces.find((item) => item.code === locality) ?? null;
  const isDefault = chosenDefault ?? (editingId ? !!addresses?.find((item) => item.id === editingId)?.is_default : !addresses?.length);
  const streetLabel = province && !province.wards.length ? text.fullStreet : text.street;
  const fieldLabels: Record<AddressField, string> = {
    recipient_name: text.recipientName, phone: text.phone, locality: text.province, ward: text.ward, street: streetLabel,
  };

  useEffect(() => {
    let active = true;
    void Promise.all([
      request<SavedAddress[]>("/me/addresses", { cache: "no-store" }),
      loadServedProvinces(),
    ]).then(([saved, served]) => {
      if (!active) return;
      setAddresses(saved);
      setProvinces(served);
    }, (caught: unknown) => {
      if (!active) return;
      if (caught instanceof RequestError && caught.status === 401) {
        navigate("/account/login", { replace: true });
      } else {
        setLoadFailed(true);
      }
    });
    return () => { active = false; };
  }, [navigate, loadAttempt]);

  function resetForm() {
    setEditingId(null);
    setLabel("");
    setRecipientName("");
    setPhone("");
    setLocality("");
    setWard(null);
    setStreet("");
    setChosenDefault(undefined);
    setWrong([]);
    setError(undefined);
  }

  function startEdit(entry: SavedAddress) {
    setEditingId(entry.id);
    setLabel(entry.label ?? "");
    setRecipientName(entry.recipient_name);
    setPhone(entry.phone);
    setLocality(entry.locality);
    setWard(entry.ward);
    setStreet(entry.street);
    setChosenDefault(undefined);
    setWrong([]);
    setNotice(undefined);
    setError(undefined);
    formHeading.current?.focus();
  }

  const fixed = (field: AddressField) => setWrong((prev) => prev.filter((item) => item !== field));
  const mark = (field: AddressField) =>
    wrong.includes(field) ? { "aria-invalid": true, "aria-describedby": `address-${field}-error` } : {};
  const hint = (field: AddressField) =>
    wrong.includes(field) && <FieldError id={`address-${field}-error`} role={undefined}>{text.fix[field]}</FieldError>;
  const focusField = (field: AddressField) =>
    document.getElementById(`address-${field}`)?.querySelector<HTMLInputElement>('input:not([type="hidden"])')?.focus();

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || !addresses) return;
    const missing: AddressField[] = [];
    if (!recipientName.trim()) missing.push("recipient_name");
    if (!isOnePhone(phone)) missing.push("phone");
    if (!province) missing.push("locality");
    if (province?.wards.length && !province.wards.includes(ward ?? "")) missing.push("ward");
    if (!street.trim()) missing.push("street");
    if (missing.length) {
      setWrong(missing);
      setNotice(undefined);
      setError(undefined);
      requestAnimationFrame(() => {
        if (missing.length > 1) summary.current?.focus();
        else focusField(missing[0]);
      });
      return;
    }

    setPending("save");
    setWrong([]);
    setNotice(undefined);
    setError(undefined);
    const body = JSON.stringify({
      label: label.trim() || null,
      recipient_name: recipientName.trim(),
      phone: phone.trim(),
      locality: province!.code,
      ward: province!.wards.length ? ward : null,
      street: street.trim(),
      is_default: editingId ? chosenDefault : isDefault,
    });
    try {
      const saved = editingId
        ? await request<SavedAddress>(`/me/addresses/${editingId}`, { method: "PUT", body })
        : await request<SavedAddress>("/me/addresses", { method: "POST", body });
      setAddresses(applySavedEntry(addresses, saved));
      resetForm();
      setNotice(editingId ? text.updatedNotice : text.savedNotice);
    } catch (caught) {
      if (caught instanceof RequestError && caught.status === 401) {
        navigate("/account/login", { replace: true });
      } else if (caught instanceof RequestError && caught.code === "address_limit_reached") {
        setError({ at: "form", text: text.limitError });
      } else {
        setError({ at: "form", text: text.saveError });
      }
    } finally {
      setPending(undefined);
    }
  }

  async function makeDefault(id: string) {
    if (busy || !addresses) return;
    setPending("card");
    setNotice(undefined);
    setError(undefined);
    try {
      const saved = await request<SavedAddress>(`/me/addresses/${id}/default`, { method: "POST" });
      setAddresses(applySavedEntry(addresses, saved));
      if (id === editingId) setChosenDefault(undefined);
      setNotice(text.defaultNotice);
    } catch (caught) {
      if (caught instanceof RequestError && caught.status === 401) navigate("/account/login", { replace: true });
      else setError({ at: id, text: text.saveError });
    } finally {
      setPending(undefined);
    }
  }

  async function removeAddress(id: string) {
    if (busy || !addresses) return;
    setPending("card");
    setNotice(undefined);
    setError(undefined);
    try {
      await request(`/me/addresses/${id}`, { method: "DELETE" });
      const left = addresses.filter((item) => item.id !== id);
      // The shop chose the new default. The address is gone even if the list does not load.
      const next = await request<SavedAddress[]>("/me/addresses", { cache: "no-store" }).catch(() => left);
      setAddresses(next);
      if (editingId === id) resetForm();
      const promoted = next.find((item) => item.is_default && left.some((old) => old.id === item.id && !old.is_default));
      if (promoted && promoted.id === editingId) setChosenDefault(undefined);
      setNotice(promoted ? text.promotedNotice(promoted.label ?? promoted.street) : text.deletedNotice);
    } catch (caught) {
      if (caught instanceof RequestError && caught.status === 401) navigate("/account/login", { replace: true });
      else setError({ at: id, text: text.saveError });
    } finally {
      setPending(undefined);
    }
  }

  return <section className="address-book" aria-label={text.title}>
    <Link className="address-back" to="/account">← {text.back}</Link>
    <PageHeader title={text.title} description={text.intro} />
    {notice && <p className="notice address-notice" data-tone="success" role="status" ref={status} tabIndex={-1}>{notice}</p>}
    {loadFailed ? <ErrorState title={text.loadError} action={<Button variant="outline" onClick={() => {
      setLoadFailed(false);
      setLoadAttempt((attempt) => attempt + 1);
    }}>{text.retry}</Button>} /> : !addresses ? <Loading locale={locale} rows={2} /> : <div className="address-layout">
      <section aria-labelledby="saved-addresses-title">
        <h2 id="saved-addresses-title">{text.savedHeading}</h2>
        {addresses.length > 0 && <p className="address-caveat">{text.existingOrders}</p>}
        {addresses.length === 0 ? <Nothing>{text.empty}</Nothing> : <ul className="account-addresses">
          {addresses.map((entry) => { const name = entry.label || `${entry.recipient_name}, ${entry.street}`; return <li className="address-card" key={entry.id}>
            <div className="address-head">
              <strong>{entry.label || entry.recipient_name}</strong>
              {entry.is_default && <span className="address-badge">{text.defaultBadge}</span>}
            </div>
            <span>{entry.label ? `${entry.recipient_name} · ${entry.phone}` : entry.phone}</span>
            <span>{formatSavedAddress(entry, provinces, locale)}</span>
            <div className="address-actions">
              {!entry.is_default && <Button type="button" variant="outline" disabled={busy} onClick={() => void makeDefault(entry.id)}>{text.setDefault}<span className="sr-only"> {name}</span></Button>}
              <Button id={`edit-${entry.id}`} type="button" variant="outline" disabled={busy} onClick={() => startEdit(entry)}>{text.edit}<span className="sr-only"> {name}</span></Button>
              <ConfirmButton locale={locale} label={text.delete} of={name} title={text.deleteTitle} text={text.deleteText} disabled={busy} onConfirm={() => void removeAddress(entry.id)} />
            </div>
            {error?.at === entry.id && <p role="alert" ref={show}>{error.text}</p>}
          </li>; })}
        </ul>}
      </section>
      <section className="address-editor account-panel" aria-labelledby="address-form-title">
        <h2 id="address-form-title" tabIndex={-1} ref={formHeading}>{editingId ? text.editHeading : text.addHeading}</h2>
        <form onSubmit={(event) => void submit(event)} noValidate>
          {wrong.length > 0 && <div className="notice address-summary" ref={summary} tabIndex={-1} role="group" aria-labelledby="address-summary-title">
            <p id="address-summary-title"><strong>{text.checkAddress}</strong></p>
            <ul>{wrong.map((field) => <li key={field}><a href={`#address-${field}`} onClick={(event) => {
              event.preventDefault();
              focusField(field);
            }}>{fieldLabels[field]}</a></li>)}</ul>
          </div>}
          <div id="address-recipient_name"><label>{text.recipientName}<Input {...mark("recipient_name")} name="recipient_name" autoComplete="name" maxLength={150} required value={recipientName} onChange={(event) => { setRecipientName(event.target.value); fixed("recipient_name"); }} /></label>{hint("recipient_name")}</div>
          <div id="address-phone"><label>{text.phone}<Input {...mark("phone")} type="tel" name="phone" autoComplete="tel" maxLength={40} required value={phone} onChange={(event) => { setPhone(event.target.value); fixed("phone"); }} /></label>{hint("phone")}</div>
          <div id="address-locality"><PlacePicker key={locale} label={text.province} placeholder={text.placeSearch} empty={text.noPlace} field="locality" places={provinces} name={(item) => item[vi ? "name_vi" : "name_en"]}
            value={province} onChange={(place) => { setLocality(place?.code ?? ""); setWard(null); fixed("ward"); if (place) fixed("locality"); }} {...mark("locality")} />{hint("locality")}</div>
          {!!province?.wards.length && <div id="address-ward"><PlacePicker key={province.code} label={text.ward} placeholder={text.placeSearch} empty={text.noPlace} field="ward" places={province.wards} name={String}
            value={ward} onChange={(place) => { setWard(place); if (place) fixed("ward"); }} {...mark("ward")} />{hint("ward")}</div>}
          <div id="address-street"><label>{streetLabel}<Input {...mark("street")} name="street" autoComplete="street-address" maxLength={400} required value={street} onChange={(event) => { setStreet(event.target.value); fixed("street"); }} /></label>{hint("street")}</div>
          <label>{text.label}<Input name="label" maxLength={60} placeholder={text.labelPlaceholder} value={label} onChange={(event) => setLabel(event.target.value)} /></label>
          <label className="address-check"><input type="checkbox" checked={isDefault} onChange={(event) => setChosenDefault(event.target.checked)} /><span>{text.isDefault}</span></label>
          <div className="address-actions">
            <WaitButton type="submit" busy={busy}>{pending === "save" ? text.saving : editingId ? text.saveChanges : text.save}</WaitButton>
            {editingId && <Button type="button" variant="outline" disabled={busy} onClick={() => { document.getElementById(`edit-${editingId}`)?.focus(); resetForm(); }}>{text.cancel}</Button>}
          </div>
          {error?.at === "form" && <p role="alert" ref={show}>{error.text}</p>}
        </form>
      </section>
    </div>}
  </section>;
}
