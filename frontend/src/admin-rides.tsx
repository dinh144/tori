import { useEffect, useRef, useState } from "react";
import type { Locale } from "./api";
import { Badge } from "./components/ui/badge";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { Textarea } from "./components/ui/textarea";
import { levels, RideFacts, type Ride } from "./group-rides";
import { request, RequestError, useAdminData } from "./staff-request";
import { saved } from "./staff-saved";
import { ErrorState, Loading, Nothing, PageHeader, WaitButton } from "./states";
import { storeName, type Store } from "./use-stores";
import "./admin-rides.css";

type StaffRide = Ride & { revision: number; started: boolean; reason: string | null; people: string[] };

// The field holds Vietnam time, whatever the clock of this computer says.
const fieldTime = (at: string) => new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Ho_Chi_Minh", dateStyle: "short", timeStyle: "short" }).format(new Date(at)).replace(" ", "T");

function sent(form: HTMLFormElement) {
  const values = Object.fromEntries([...new FormData(form)].map(([name, value]) => [name, String(value).trim()]));
  return { ...values, store_id: Number(values.store_id), minutes: Number(values.minutes), km: Number(values.km), places: Number(values.places), starts_at: `${values.starts_at}:00+07:00` };
}

function RideFields({ ride, stores, locale }: { ride?: StaffRide; stores: Store[]; locale: Locale }) {
  const vi = locale === "vi";
  return <>
    <label>{vi ? "Cửa hàng xuất phát" : "Starting store"}<select name="store_id" required defaultValue={ride?.store_id}>
      {stores.map((store) => <option key={store.id} value={store.id}>{storeName(store, locale)}</option>)}
    </select></label>
    <label>{vi ? "Ngày giờ xuất phát (giờ Việt Nam)" : "Start date and time (Vietnam time)"}<Input name="starts_at" type="datetime-local" required defaultValue={ride && fieldTime(ride.starts_at)} /></label>
    <label>{vi ? "Thời gian đi (phút)" : "Duration (minutes)"}<Input name="minutes" type="number" required min={15} max={1440} defaultValue={ride?.minutes} /></label>
    <label>{vi ? "Quãng đường (km)" : "Distance (km)"}<Input name="km" type="number" required min={1} max={1000} defaultValue={ride?.km} /></label>
    <label>{vi ? "Độ khó" : "Level"}<select name="level" defaultValue={ride?.level}>
      {Object.entries(levels).map(([value, name]) => <option key={value} value={value}>{name[vi ? 0 : 1]}</option>)}
    </select></label>
    <label>{vi ? "Số chỗ" : "Places"}<Input name="places" type="number" required min={1} max={200} defaultValue={ride?.places} /></label>
    <label>{vi ? "Tên tiếng Việt" : "Name in Vietnamese"}<Input name="name_vi" required maxLength={80} defaultValue={ride?.name_vi} /></label>
    <label>{vi ? "Tên tiếng Anh" : "Name in English"}<Input name="name_en" required maxLength={80} defaultValue={ride?.name_en} /></label>
    <label>{vi ? "Giới thiệu tiếng Việt" : "Description in Vietnamese"}<Textarea name="about_vi" required maxLength={500} rows={2} defaultValue={ride?.about_vi} /></label>
    <label>{vi ? "Giới thiệu tiếng Anh" : "Description in English"}<Textarea name="about_en" required maxLength={500} rows={2} defaultValue={ride?.about_en} /></label>
  </>;
}

const isOpen = (ride: StaffRide) => !ride.started && ride.reason === null;
// What is still to come, the next one first; then what is over, the latest first.
const inOrder = (rides: StaffRide[]) => rides.toSorted((a, b) => Number(isOpen(b)) - Number(isOpen(a))
  || (Date.parse(a.starts_at) - Date.parse(b.starts_at)) * (isOpen(a) ? 1 : -1));
const takeFocus = (node: HTMLElement | null) => node?.focus();

export function AdminRides({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const [asked, setAsked] = useState(0);
  const [retries, setRetries] = useState(0);
  // "new", or the id of the ride that is being changed.
  const [editing, setEditing] = useState<string>();
  const opener = useRef<HTMLElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const wasEditing = useRef(false);
  const { data, error, refreshing } = useAdminData<StaffRide[]>(`/staff/rides?v=${asked}`);
  const { data: stores, error: noStores } = useAdminData<Store[]>(`/admin/desk-stores${retries ? `?v=${retries}` : ""}`);
  const [busy, setBusy] = useState("");
  const [problem, setProblem] = useState<{ key: string; text: string }>();
  const failed = (key: string) => problem?.key === key ? problem.text : undefined;

  const changing = data?.find((ride) => ride.id === editing && isOpen(ride));
  const editor = editing === "new" || !!changing;
  // The closed editor takes the pressed button with it.
  useEffect(() => {
    if (wasEditing.current && !editor) (opener.current?.isConnected ? opener.current : heading.current)?.focus();
    wasEditing.current = editor;
  }, [editor]);
  const open = (next: string, button: HTMLElement) => { opener.current = button; setProblem(undefined); setEditing(next); };

  async function send(key: string, path: string, method: string, body: object, done: string) {
    if (busy) return;
    setBusy(key);
    setProblem(undefined);
    try {
      await request(path, { method, body: JSON.stringify(body) });
      saved(done);
      setAsked((count) => count + 1);
      setEditing(undefined);
    } catch (failure) {
      const known = failure instanceof RequestError ? failure : undefined;
      const why: Record<string, [string, string]> = {
        ride_changed: ["Nhân viên khác vừa đổi chuyến này. Hãy tải lại trang.", "Another staff member just changed this ride. Reload the page."],
        ride_in_past: ["Giờ xuất phát phải ở tương lai.", "The start must be in the future."],
        ride_started: ["Chuyến này đã xuất phát nên không sửa được.", "This ride has started, so it cannot change."],
        ride_cancelled: ["Chuyến này đã bị hủy. Hãy tải lại trang.", "This ride is cancelled. Reload the page."],
        places_below_signups: ["Số chỗ không được ít hơn số người đã đăng ký.", "Places cannot be fewer than the people signed up."],
      };
      const text = known?.status === 401 ? ["Phiên đăng nhập đã hết. Đăng nhập lại ở một thẻ khác rồi bấm lại; nội dung bạn gõ vẫn còn.", "Your session has ended. Sign in in another tab and press again; what you typed is still here."]
        : why[known?.code ?? ""] ?? ["Chưa lưu được chuyến. Hãy kiểm tra nội dung rồi thử lại.", "Could not save ride. Check the text and try again."];
      setProblem({ key, text: text[vi ? 0 : 1]! });
    } finally {
      setBusy("");
    }
  }

  const back = <Button type="button" variant="outline" disabled={!!busy} onClick={() => setEditing(undefined)}>{vi ? "Quay lại" : "Back"}</Button>;
  const title = vi ? "Đạp chung" : "Group rides";
  if (error || noStores) return <section className="staff-list">
    <PageHeader title={title} />
    <ErrorState title={vi ? "Không tải được chuyến." : "Could not load rides."}
      action={<Button type="button" variant="outline" onClick={() => { setAsked((count) => count + 1); setRetries((count) => count + 1); }}>{vi ? "Thử lại" : "Retry"}</Button>} />
  </section>;

  return <section className="staff-list rides-desk" data-editing={editor || undefined}>
    <PageHeader title={title} headingRef={heading} action={editing !== "new" && data && stores
      && <Button type="button" disabled={!!busy} onClick={(event) => open("new", event.currentTarget)}>{vi ? "Tạo chuyến" : "Create ride"}</Button>} />
    {!data || !stores ? <Loading locale={locale} /> : <div className="rides-columns">
      <div className="rides-list">{!data.length ? <Nothing next={vi ? "Bấm Tạo chuyến để thêm chuyến đầu tiên." : "Press Create ride to add the first one."}>{vi ? "Chưa có chuyến nào." : "No rides yet."}</Nothing>
        : <ul aria-label={vi ? "Các chuyến" : "Rides"}>{inOrder(data).map((ride) => {
          const name = ride[`name_${locale}`];
          return <li key={ride.id} data-current={ride.id === editing || undefined}>
            <div>
              <Badge variant="secondary">{ride.reason !== null ? vi ? "Đã hủy" : "Cancelled" : ride.started ? vi ? "Đã xuất phát" : "Started" : vi ? "Sắp tới" : "Coming"}</Badge>
              <h2>{name}</h2>
              <RideFacts ride={ride} locale={locale} />
              {ride.reason !== null && <p>{vi ? "Lý do: " : "Reason: "}{ride.reason}</p>}
            </div>
            <div>
              <p><strong>{vi ? `${ride.people.length}/${ride.places}` : `${ride.people.length} of ${ride.places}`}</strong> {vi ? "người đã đăng ký" : "signed up"}</p>
              {isOpen(ride) && <Button type="button" variant="outline" disabled={!!busy} onClick={(event) => open(ride.id, event.currentTarget)}>{vi ? "Sửa chuyến" : "Change ride"}<span className="sr-only">: {name}</span></Button>}
            </div>
            {!!ride.people.length && <details><summary>{vi ? "Danh sách email" : "Email list"}<span className="sr-only">: {name}</span></summary>
              <ul>{ride.people.map((email) => <li key={email}>{email}</li>)}</ul></details>}
          </li>;
        })}</ul>}</div>
      {editing === "new" ? <form key="new" className="admin-panel ride-editor" onSubmit={(event) => { event.preventDefault(); void send("add", "/staff/rides", "POST", sent(event.currentTarget), vi ? "Đã tạo chuyến." : "Ride created."); }}>
        <h2 ref={takeFocus} tabIndex={-1}>{vi ? "Chuyến mới" : "New ride"}</h2>
        <div className="ride-fields"><RideFields stores={stores} locale={locale} /></div>
        <p>{vi ? "Khách thấy chuyến ngay sau khi đăng." : "Customers see the ride as soon as it is published."}</p>
        <div className="staff-actions"><WaitButton type="submit" busy={busy === "add"} disabled={!!busy} error={failed("add")}>{vi ? "Đăng chuyến" : "Publish ride"}</WaitButton>{back}</div>
      </form>
        : changing && <div key={`${changing.id}:${changing.revision}`} className="admin-panel ride-editor">
          <h2 ref={takeFocus} tabIndex={-1}>{vi ? "Sửa chuyến" : "Change ride"}: {changing[`name_${locale}`]}</h2>
          <form onSubmit={(event) => { event.preventDefault(); void send(changing.id, `/staff/rides/${changing.id}`, "PATCH", { ...sent(event.currentTarget), revision: changing.revision }, vi ? "Đã lưu chuyến." : "Ride saved."); }}>
            <div className="ride-fields"><RideFields ride={changing} stores={stores} locale={locale} /></div>
            <p>{vi ? "Đổi giờ hoặc đổi cửa hàng thì người đã đăng ký được gửi email." : "A new time or store is mailed to whoever signed up."}</p>
            <div className="staff-actions"><WaitButton type="submit" busy={busy === changing.id} disabled={!!busy || refreshing} error={failed(changing.id)}>{vi ? "Lưu thay đổi" : "Save changes"}</WaitButton>{back}</div>
          </form>
          <details><summary>{vi ? "Hủy chuyến" : "Cancel ride"}</summary>
            <form onSubmit={(event) => { event.preventDefault(); void send(`cancel-${changing.id}`, `/staff/rides/${changing.id}/cancel`, "POST", { revision: changing.revision, reason: String(new FormData(event.currentTarget).get("reason")).trim() }, vi ? "Đã hủy chuyến." : "Ride cancelled."); }}>
              <label>{vi ? "Lý do (người đã đăng ký đọc được)" : "Reason (those signed up read it)"}<Input name="reason" required maxLength={500} /></label>
              <p>{vi ? "Người đã đăng ký được gửi email. Chuyến đã hủy không mở lại được." : "Whoever signed up gets an email. A cancelled ride cannot be opened again."}</p>
              <WaitButton type="submit" variant="destructive" busy={busy === `cancel-${changing.id}`} disabled={!!busy || refreshing} error={failed(`cancel-${changing.id}`)}>{vi ? "Hủy chuyến này" : "Cancel this ride"}</WaitButton>
            </form></details>
        </div>}
    </div>}
  </section>;
}
