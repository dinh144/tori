import { useState, type FormEvent } from "react";
import type { Locale } from "./api";
import { Input } from "./components/ui/input";
import { Textarea } from "./components/ui/textarea";
import { levels, RideFacts, type Ride } from "./group-rides";
import { request, RequestError, useAdminData } from "./staff-request";
import { saved } from "./staff-saved";
import { Loading, Nothing, WaitButton } from "./states";
import { storeName, type Store } from "./use-stores";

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
    <label>{vi ? "Tên tiếng Việt" : "Name in Vietnamese"}<Input name="name_vi" required maxLength={80} defaultValue={ride?.name_vi} /></label>
    <label>{vi ? "Tên tiếng Anh" : "Name in English"}<Input name="name_en" required maxLength={80} defaultValue={ride?.name_en} /></label>
    <label>{vi ? "Giới thiệu tiếng Việt" : "Description in Vietnamese"}<Textarea name="about_vi" required maxLength={500} rows={2} defaultValue={ride?.about_vi} /></label>
    <label>{vi ? "Giới thiệu tiếng Anh" : "Description in English"}<Textarea name="about_en" required maxLength={500} rows={2} defaultValue={ride?.about_en} /></label>
    <label>{vi ? "Ngày giờ xuất phát (giờ Việt Nam)" : "Start date and time (Vietnam time)"}<Input name="starts_at" type="datetime-local" required defaultValue={ride && fieldTime(ride.starts_at)} /></label>
    <label>{vi ? "Thời gian đi (phút)" : "Duration (minutes)"}<Input name="minutes" type="number" required min={15} max={1440} defaultValue={ride?.minutes} /></label>
    <label>{vi ? "Quãng đường (km)" : "Distance (km)"}<Input name="km" type="number" required min={1} max={1000} defaultValue={ride?.km} /></label>
    <label>{vi ? "Độ khó" : "Level"}<select name="level" defaultValue={ride?.level}>
      {Object.entries(levels).map(([value, name]) => <option key={value} value={value}>{name[vi ? 0 : 1]}</option>)}
    </select></label>
    <label>{vi ? "Số chỗ" : "Places"}<Input name="places" type="number" required min={1} max={200} defaultValue={ride?.places} /></label>
  </>;
}

export function AdminRides({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const [asked, setAsked] = useState(0);
  const { data, error, refreshing } = useAdminData<StaffRide[]>(`/staff/rides?v=${asked}`);
  const { data: stores, error: noStores } = useAdminData<Store[]>("/admin/desk-stores");
  const [busy, setBusy] = useState("");
  const [problem, setProblem] = useState<{ key: string; text: string }>();
  const failed = (key: string) => problem?.key === key ? problem.text : undefined;

  async function send(key: string, path: string, method: string, body: object, done: string) {
    if (busy) return false;
    setBusy(key);
    setProblem(undefined);
    try {
      await request(path, { method, body: JSON.stringify(body) });
      saved(done);
      setAsked((count) => count + 1);
      return true;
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
        : why[known?.code ?? ""] ?? ["Chưa lưu được. Hãy kiểm tra nội dung rồi thử lại.", "Could not save. Check the text and try again."];
      setProblem({ key, text: text[vi ? 0 : 1]! });
      return false;
    } finally {
      setBusy("");
    }
  }

  async function add(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    if (await send("add", "/staff/rides", "POST", sent(form), vi ? "Đã tạo chuyến." : "Ride created.")) form.reset();
  }

  return <section className="staff-list">
    <h1>{vi ? "Đạp chung" : "Group rides"}</h1>
    <p>{vi ? "Khách thấy chuyến ngay sau khi tạo. Đổi giờ, đổi cửa hàng hoặc hủy chuyến thì người đã đăng ký được gửi email." : "Customers see a ride as soon as it is created. A new time or store, or a cancellation, is mailed to whoever signed up."}</p>
    {error || noStores ? <p role="alert">{vi ? "Không tải được danh sách." : "Could not load the list."}</p> : !data || !stores ? <Loading locale={locale} /> : <>
      <form className="admin-panel" onSubmit={(event) => void add(event)}>
        <h2>{vi ? "Tạo chuyến" : "New ride"}</h2>
        <RideFields stores={stores} locale={locale} />
        <WaitButton type="submit" busy={busy === "add"} disabled={!!busy} error={failed("add")}>{vi ? "Tạo chuyến" : "Create ride"}</WaitButton>
      </form>
      {!data.length ? <Nothing next={vi ? "Tạo chuyến đầu tiên ở trên." : "Create the first one above."}>{vi ? "Chưa có chuyến nào." : "No rides yet."}</Nothing>
        : <ul className="grid list-none gap-4 p-0" aria-label={vi ? "Các chuyến" : "Rides"}>{data.map((ride) => {
          const name = ride[`name_${locale}`];
          const open = !ride.started && ride.reason === null;
          return <li className="card" key={ride.id}>
            <span className="eyebrow">{ride.reason !== null ? vi ? "Đã hủy" : "Cancelled" : ride.started ? vi ? "Đã xuất phát" : "Started" : vi ? "Sắp tới" : "Coming"}</span>
            <h2>{name}</h2>
            <RideFacts ride={ride} locale={locale} />
            {ride.reason !== null && <p>{vi ? "Lý do: " : "Reason: "}{ride.reason}</p>}
            <p>{vi ? `${ride.people.length}/${ride.places} người đã đăng ký` : `${ride.people.length} of ${ride.places} signed up`}</p>
            {!!ride.people.length && <details><summary>{vi ? "Danh sách email" : "Email list"}<span className="sr-only">: {name}</span></summary>
              <ul className="break-all">{ride.people.map((email) => <li key={email}>{email}</li>)}</ul></details>}
            {open && <details><summary>{vi ? "Sửa chuyến" : "Change ride"}<span className="sr-only">: {name}</span></summary>
              <form key={ride.revision} className="admin-panel" onSubmit={(event) => { event.preventDefault(); void send(ride.id, `/staff/rides/${ride.id}`, "PATCH", { ...sent(event.currentTarget), revision: ride.revision }, vi ? "Đã lưu chuyến." : "Ride saved."); }}>
                <RideFields ride={ride} stores={stores} locale={locale} />
                <WaitButton type="submit" busy={busy === ride.id} disabled={!!busy || refreshing} error={failed(ride.id)}>{vi ? "Lưu thay đổi" : "Save changes"}</WaitButton>
              </form></details>}
            {open && <details><summary>{vi ? "Hủy chuyến" : "Cancel ride"}<span className="sr-only">: {name}</span></summary>
              <form className="admin-panel" onSubmit={(event) => { event.preventDefault(); void send(`cancel-${ride.id}`, `/staff/rides/${ride.id}/cancel`, "POST", { revision: ride.revision, reason: String(new FormData(event.currentTarget).get("reason")).trim() }, vi ? "Đã hủy chuyến." : "Ride cancelled."); }}>
                <label>{vi ? "Lý do (người đã đăng ký đọc được)" : "Reason (those signed up read it)"}<Input name="reason" required maxLength={500} /></label>
                <p>{vi ? "Chuyến đã hủy không mở lại được." : "A cancelled ride cannot be opened again."}</p>
                <WaitButton type="submit" variant="outline" busy={busy === `cancel-${ride.id}`} disabled={!!busy || refreshing} error={failed(`cancel-${ride.id}`)}>{vi ? "Hủy chuyến này" : "Cancel this ride"}</WaitButton>
              </form></details>}
          </li>;
        })}</ul>}
    </>}
  </section>;
}
