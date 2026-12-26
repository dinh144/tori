import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";
import { shopRequest, type Locale } from "./api";
import { Button } from "./components/ui/button";
import { FieldError } from "./components/ui/field";
import { Input } from "./components/ui/input";
import { ConfirmButton } from "./confirm-button";
import { usePageTitle } from "./page-title";
import { PlacePicker, type Province } from "./place-picker";
import { formatSavedAddress, mergeServedProvinces, type SavedAddress, type ServedZone } from "./saved-addresses";
import { request, RequestError } from "./staff-request";
import { Loading, Nothing, WaitButton } from "./states";

type AddressField = "recipient_name" | "phone" | "locality" | "ward" | "street";

const copyByLocale = {
  vi: {
    title: "Sổ địa chỉ",
    back: "Quay lại tài khoản",
    intro: "Lưu sẵn địa chỉ giao hàng để chọn nhanh khi thanh toán. Sửa hoặc xóa địa chỉ trong sổ không làm thay đổi các đơn đã đặt.",
    savedHeading: "Địa chỉ đã lưu",
    empty: "Bạn chưa lưu địa chỉ nào.",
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
    loadError: "Không thể tải sổ địa chỉ.",
    saveError: "Không thể lưu địa chỉ. Hãy thử lại.",
    limitError: "Bạn đã lưu tối đa 20 địa chỉ. Hãy xóa bớt địa chỉ cũ trước khi thêm mới.",
    formError: "Hãy kiểm tra lại các thông tin đã nhập.",
    fix: {
      recipient_name: "Hãy nhập họ và tên người nhận.",
      phone: "Hãy nhập số điện thoại.",
      locality: "Hãy chọn tỉnh hoặc thành phố trong danh sách.",
      ward: "Hãy chọn phường, xã hoặc đặc khu trong danh sách.",
      street: "Hãy nhập số nhà và tên đường.",
    },
  },
  en: {
    title: "Address book",
    back: "Back to account",
    intro: "Save delivery addresses to fill in faster at checkout. Editing or deleting an address here never changes orders already placed.",
    savedHeading: "Saved addresses",
    empty: "You have no saved addresses yet.",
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
    loadError: "Could not load your address book.",
    saveError: "Could not save this address. Try again.",
    limitError: "You can save up to 20 addresses. Delete an old one before adding another.",
    formError: "Check the details you entered.",
    fix: {
      recipient_name: "Enter the recipient's full name.",
      phone: "Enter a phone number.",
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

  const [editingId, setEditingId] = useState<string | null>(null);
  const [label, setLabel] = useState("");
  const [recipientName, setRecipientName] = useState("");
  const [phone, setPhone] = useState("");
  const [locality, setLocality] = useState("");
  const [ward, setWard] = useState<string | null>(null);
  const [street, setStreet] = useState("");
  const [isDefault, setIsDefault] = useState(true);

  const [wrong, setWrong] = useState<AddressField[]>([]);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string>();
  const [error, setError] = useState<string>();

  const formHeading = useRef<HTMLHeadingElement>(null);
  const panel = useRef<HTMLElement>(null);
  const province = provinces.find((item) => item.code === locality) ?? null;

  useEffect(() => {
    let active = true;
    void Promise.all([
      request<SavedAddress[]>("/me/addresses", { cache: "no-store" }),
      loadServedProvinces(),
    ]).then(([saved, served]) => {
      if (!active) return;
      setAddresses(saved);
      setProvinces(served);
      setIsDefault(saved.length === 0);
    }, (caught: unknown) => {
      if (!active) return;
      if (caught instanceof RequestError && caught.status === 401) {
        navigate("/account/login", { replace: true });
      } else {
        setLoadFailed(true);
      }
    });
    return () => { active = false; };
  }, [navigate]);

  function resetForm(nextCount = addresses?.length ?? 0) {
    setEditingId(null);
    setLabel("");
    setRecipientName("");
    setPhone("");
    setLocality("");
    setWard(null);
    setStreet("");
    setIsDefault(nextCount === 0);
    setWrong([]);
  }

  function startEdit(entry: SavedAddress) {
    setEditingId(entry.id);
    setLabel(entry.label ?? "");
    setRecipientName(entry.recipient_name);
    setPhone(entry.phone);
    setLocality(entry.locality);
    setWard(entry.ward);
    setStreet(entry.street);
    setIsDefault(entry.is_default);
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

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || !addresses) return;
    const missing: AddressField[] = [];
    if (!recipientName.trim()) missing.push("recipient_name");
    if (!phone.trim()) missing.push("phone");
    if (!province) missing.push("locality");
    if (province?.wards.length && !ward) missing.push("ward");
    if (!street.trim()) missing.push("street");
    if (missing.length) {
      setWrong(missing);
      setNotice(undefined);
      setError(text.formError);
      requestAnimationFrame(() => panel.current?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus());
      return;
    }

    setBusy(true);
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
      is_default: isDefault,
    });
    try {
      const saved = editingId
        ? await request<SavedAddress>(`/me/addresses/${editingId}`, { method: "PUT", body })
        : await request<SavedAddress>("/me/addresses", { method: "POST", body });
      const next = applySavedEntry(addresses, saved);
      setAddresses(next);
      setNotice(editingId ? text.updatedNotice : text.savedNotice);
      resetForm(next.length);
    } catch (caught) {
      if (caught instanceof RequestError && caught.status === 401) {
        navigate("/account/login", { replace: true });
      } else if (caught instanceof RequestError && caught.code === "address_limit_reached") {
        setError(text.limitError);
      } else {
        setError(text.saveError);
      }
    } finally {
      setBusy(false);
    }
  }

  async function makeDefault(id: string) {
    if (busy || !addresses) return;
    setBusy(true);
    setNotice(undefined);
    setError(undefined);
    try {
      const saved = await request<SavedAddress>(`/me/addresses/${id}/default`, { method: "POST" });
      setAddresses(applySavedEntry(addresses, saved));
      setNotice(text.defaultNotice);
    } catch (caught) {
      if (caught instanceof RequestError && caught.status === 401) navigate("/account/login", { replace: true });
      else setError(text.saveError);
    } finally {
      setBusy(false);
    }
  }

  async function removeAddress(id: string) {
    if (busy || !addresses) return;
    setBusy(true);
    setNotice(undefined);
    setError(undefined);
    try {
      await request(`/me/addresses/${id}`, { method: "DELETE" });
      const next = addresses.filter((item) => item.id !== id);
      setAddresses(next);
      if (editingId === id) resetForm(next.length);
      else if (next.length === 0 && !editingId) setIsDefault(true);
      setNotice(text.deletedNotice);
    } catch (caught) {
      if (caught instanceof RequestError && caught.status === 401) navigate("/account/login", { replace: true });
      else setError(text.saveError);
    } finally {
      setBusy(false);
    }
  }

  return <section className="account-panel" aria-labelledby="address-book-title" ref={panel}>
    <Link to="/account">← {text.back}</Link>
    <h1 id="address-book-title">{text.title}</h1>
    <p>{text.intro}</p>
    {notice && <p role="status">{notice}</p>}
    {error && <p role="alert">{error}</p>}
    {loadFailed ? <p role="alert">{text.loadError}</p> : !addresses ? <Loading locale={locale} /> : <>
      <section aria-labelledby="saved-addresses-title">
        <h2 id="saved-addresses-title">{text.savedHeading}</h2>
        {addresses.length === 0 ? <Nothing>{text.empty}</Nothing> : <ul className="account-addresses">
          {addresses.map((entry) => <li className="address-card" key={entry.id}>
            <div className="address-head">
              <strong>{entry.label || entry.recipient_name}</strong>
              {entry.is_default && <span className="address-badge">{text.defaultBadge}</span>}
            </div>
            <span>{entry.label ? `${entry.recipient_name} · ${entry.phone}` : entry.phone}</span>
            <span>{formatSavedAddress(entry, provinces, locale)}</span>
            <div className="address-actions">
              {!entry.is_default && <Button type="button" variant="outline" disabled={busy} onClick={() => void makeDefault(entry.id)}>{text.setDefault}</Button>}
              <Button type="button" variant="outline" disabled={busy} onClick={() => startEdit(entry)}>{text.edit}</Button>
              <ConfirmButton locale={locale} label={text.delete} title={text.deleteTitle} text={text.deleteText} disabled={busy} onConfirm={() => void removeAddress(entry.id)} />
            </div>
          </li>)}
        </ul>}
      </section>
      <section aria-labelledby="address-form-title">
        <h2 id="address-form-title" tabIndex={-1} ref={formHeading}>{editingId ? text.editHeading : text.addHeading}</h2>
        <form onSubmit={(event) => void submit(event)} noValidate>
          <label>{text.label}<Input name="label" maxLength={60} placeholder={text.labelPlaceholder} value={label} onChange={(event) => setLabel(event.target.value)} /></label>
          <label>{text.recipientName}<Input {...mark("recipient_name")} name="recipient_name" autoComplete="name" maxLength={150} required value={recipientName} onChange={(event) => { setRecipientName(event.target.value); fixed("recipient_name"); }} /></label>{hint("recipient_name")}
          <label>{text.phone}<Input {...mark("phone")} type="tel" name="phone" autoComplete="tel" maxLength={40} required value={phone} onChange={(event) => { setPhone(event.target.value); fixed("phone"); }} /></label>{hint("phone")}
          <PlacePicker key={locale} label={text.province} placeholder={text.placeSearch} empty={text.noPlace} field="locality" places={provinces} name={(item) => item[vi ? "name_vi" : "name_en"]}
            value={province} onChange={(place) => { setLocality(place?.code ?? ""); setWard(null); if (place) fixed("locality"); }} {...mark("locality")} />{hint("locality")}
          {!!province?.wards.length && <PlacePicker key={province.code} label={text.ward} placeholder={text.placeSearch} empty={text.noPlace} field="ward" places={province.wards} name={String}
            value={ward} onChange={(place) => { setWard(place); if (place) fixed("ward"); }} {...mark("ward")} />}{hint("ward")}
          <label>{province && !province.wards.length ? text.fullStreet : text.street}<Input {...mark("street")} name="street" autoComplete="street-address" maxLength={400} required value={street} onChange={(event) => { setStreet(event.target.value); fixed("street"); }} /></label>{hint("street")}
          <label className="address-check"><input type="checkbox" checked={isDefault} onChange={(event) => setIsDefault(event.target.checked)} /><span>{text.isDefault}</span></label>
          <div className="address-actions">
            <WaitButton type="submit" busy={busy}>{editingId ? text.saveChanges : text.save}</WaitButton>
            {editingId && <Button type="button" variant="outline" disabled={busy} onClick={() => resetForm()}>{text.cancel}</Button>}
          </div>
        </form>
      </section>
    </>}
  </section>;
}
