import { useEffect, useRef, useState, type FormEvent } from "react";
import { flushSync } from "react-dom";
import { Link } from "react-router";
import { getBike, getBikes, getGearDetail, getProducts, type GearDetail, type BikeDetail, type Locale, type ProductCard } from "./api";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { Textarea } from "./components/ui/textarea";
import { ConfirmButton } from "./confirm-button";
import { Discussion, ReportButton } from "./discussion";
import { EmptySection } from "./launch-empty";
import { Poster } from "./media";
import { request, RequestError, useAdminData } from "./staff-request";
import { CardShapes, Loading, WaitButton } from "./states";
import { optionText } from "./variant-choices";

export type BuildPart = { slug: string; on_sale: boolean; name_vi: string; name_en: string; poster: string | null; options: Record<string, string> };
export type PublicBuild = { id: string; name: string; body: string; author: string | null; parts: BuildPart[] };
export type Build = PublicBuild & { state: "pending" | "approved" | "rejected"; reason: string | null; created_at: string };
type Saved = { id: string; created_at: string; parts: BuildPart[] };
type Mine = { verified: boolean; setups: Saved[]; builds: Build[] };
type Extra = { slug: string; name: string };

export function buildState({ state }: Build, locale: Locale): string {
  const vi = locale === "vi";
  return { pending: vi ? "Chờ duyệt" : "Waiting for approval", approved: vi ? "Đang hiện" : "On show", rejected: vi ? "Không được duyệt" : "Not approved" }[state];
}

const partText = (part: BuildPart, locale: Locale) => [part[`name_${locale}`], optionText(part.options, locale)].filter(Boolean).join(" · ");

export function BuildBody({ build, locale }: { build: PublicBuild; locale: Locale }) {
  const vi = locale === "vi";
  const [bike] = build.parts;  // The API lists the bike first.
  return <>
    <Poster path={bike?.poster ?? undefined} name="" locale={locale} />
    <h2>{build.name}</h2>
    {build.author && <span className="eyebrow">{vi ? "Của " : "By "}{build.author}</span>}
    <p className="whitespace-pre-line">{build.body}</p>
    <ul className="grid list-none gap-1 p-0" aria-label={vi ? "Trong cấu hình này" : "In this setup"}>
      {build.parts.map((part) => <li key={part.slug}>
        {part.on_sale ? <Link to={`/${part === bike ? "bikes" : "gear"}/${part.slug}`}>{partText(part, locale)}</Link> : partText(part, locale)}
      </li>)}
    </ul>
  </>;
}

/** The API needs the exact version of each product, so a change in between is refused, not saved wrongly. */
const selection = (product: BikeDetail | GearDetail, sku: string, mode: "bike" | "loose") => {
  const variant = product.variants.find((one) => one.sku === sku)!;
  return { sku, mode, variant_revision: variant.revision, product_revision: product.revision };
};

const focus = (node: HTMLElement | null) => node?.focus();

const ended = (failure: unknown, vi: boolean) => failure instanceof RequestError && failure.status === 401
  ? vi ? "Phiên đăng nhập đã hết. Hãy đăng nhập lại." : "Your session has ended. Sign in again." : undefined;

function SetupForm({ locale, say, done }: { locale: Locale; say: (text: string) => void; done: () => void }) {
  const vi = locale === "vi";
  const [bikes, setBikes] = useState<ProductCard[]>([]);
  const [gear, setGear] = useState<ProductCard[]>([]);
  const [chosen, setChosen] = useState("");
  const [bike, setBike] = useState<BikeDetail>();
  const asking = useRef<AbortController>(undefined);
  const [extras, setExtras] = useState<Extra[]>([]);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const adding = useRef<HTMLSelectElement>(null);
  const failed = vi ? "Chưa tải được sản phẩm. Hãy tải lại trang." : "Could not load the products. Reload the page.";
  useEffect(() => {
    const controller = new AbortController();
    void Promise.all([getBikes(locale, controller.signal), getProducts(locale, controller.signal)]).then(([one, all]) => {
      setBikes(one);
      setGear(all.filter(({ kind }) => kind === "accessory" || kind === "part"));
    }, () => { if (!controller.signal.aborted) setMessage(failed); });
    return () => controller.abort();
  }, [locale]);

  async function choose(slug: string) {
    // The answer about an earlier choice must not replace the bike that is shown as chosen.
    asking.current?.abort();
    const { signal } = asking.current = new AbortController();
    setChosen(slug);
    setBike(undefined);
    setMessage("");
    say("");
    if (!slug) return;
    try {
      const found = await getBike(slug, locale, signal);
      if (!signal.aborted) setBike(found);
    } catch {
      if (!signal.aborted) setMessage(failed);
    }
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!bike || busy) return;
    const sku = String(new FormData(event.currentTarget).get("variant"));
    setBusy(true);
    setMessage("");
    try {
      const details = await Promise.all(extras.map(({ slug }) => getGearDetail(slug, locale, new AbortController().signal)));
      // shortcut: an accessory with several versions is saved as its first one; let people choose when the page shows versions.
      const items = [selection(bike, sku, "bike"), ...details.filter((one) => one.variants.length).map((one) => selection(one, one.variants[0]!.sku, "loose"))];
      await request("/setups", { method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() }, body: JSON.stringify({ items }) });
      setExtras([]);
      void choose("");
      const leftOut = extras.filter((_, at) => !details[at]!.variants.length).map(({ name }) => name).join(", ");
      say((vi ? "Đã lưu cấu hình." : "Setup saved.")
        + (leftOut && (vi ? ` Không lưu kèm ${leftOut} vì món này hiện không có phiên bản nào để bán.` : ` Saved without ${leftOut}: there is no version for sale now.`)));
      done();
    } catch (failure) {
      const code = failure instanceof RequestError ? failure.code : undefined;
      setMessage(code === "setup_limit" ? vi ? "Bạn đã lưu tối đa 50 cấu hình." : "You already saved 50 setups, the most allowed."
        : code === "selection_changed" || code === "selection_unavailable" ? vi ? "Một sản phẩm vừa thay đổi. Hãy chọn lại." : "A product just changed. Choose again."
        : ended(failure, vi) ?? (vi ? "Chưa lưu được. Hãy thử lại." : "Could not save. Try again."));
    } finally {
      setBusy(false);
    }
  }

  return <form className="admin-panel" onSubmit={(event) => void save(event)}>
    <h3>{vi ? "Lưu cấu hình mới" : "Save a new setup"}</h3>
    <label>{vi ? "Xe" : "Bike"}<select required value={chosen} disabled={busy} onChange={(event) => void choose(event.target.value)}>
      <option value="">{vi ? "Chọn xe" : "Choose a bike"}</option>
      {bikes.map(({ slug, name }) => <option key={slug} value={slug}>{name}</option>)}
    </select></label>
    {bike && <label>{vi ? "Cỡ và màu" : "Size and colour"}<select name="variant" key={bike.slug} required>
      {bike.variants.map(({ sku, size, finish }) => <option key={sku} value={sku}>{[size, finish].filter(Boolean).join(", ") || sku}</option>)}
    </select></label>}
    <label>{vi ? "Thêm phụ kiện" : "Add accessories"}<select ref={adding} value="" disabled={extras.length >= 19} onChange={(event) => {
      const found = gear.find(({ slug }) => slug === event.target.value);
      if (found) setExtras([...extras, { slug: found.slug, name: found.name }]);
    }}>
      <option value="">{vi ? "Chọn phụ kiện" : "Choose an accessory"}</option>
      {gear.filter(({ slug }) => !extras.some((one) => one.slug === slug)).map(({ slug, name }) => <option key={slug} value={slug}>{name}</option>)}
    </select></label>
    {!!extras.length && <ul aria-label={vi ? "Phụ kiện đã chọn" : "Chosen accessories"}>{extras.map(({ slug, name }) => <li key={slug}>{name}{" "}
      <Button type="button" variant="ghost" aria-label={`${vi ? "Bỏ" : "Remove"}: ${name}`} onClick={() => {
        flushSync(() => setExtras(extras.filter((one) => one.slug !== slug)));  // A full list keeps the select disabled until then.
        adding.current?.focus();
      }}>{vi ? "Bỏ" : "Remove"}</Button></li>)}</ul>}
    <WaitButton type="submit" variant="outline" busy={busy} disabled={!bike} error={message}>{vi ? "Lưu cấu hình" : "Save setup"}</WaitButton>
  </form>;
}

function MyBuilds({ locale, changed }: { locale: Locale; changed: () => void }) {
  const vi = locale === "vi";
  const [asked, setAsked] = useState(0);
  const { data, error, status } = useAdminData<Mine | null>(`/me/launch-builds?v=${asked}`);
  const [busy, setBusy] = useState("");
  const [message, setMessage] = useState("");
  const [kept, setKept] = useState<{ id: string; text: string }>();
  /** What was just saved, sent or removed. */
  const [said, say] = useState("");
  if (data === null || status === 401) return <p className="notice" data-tone="info"><Link to="/account/login">{vi ? "Đăng nhập tài khoản khách hàng để gửi xe của bạn" : "Sign in with a customer account to send your bike"}</Link></p>;
  if (error) return <p role="alert">{vi ? "Không tải được xe của bạn." : "Could not load your bikes."}</p>;
  if (data === undefined) return <Loading locale={locale} rows={2} />;
  const refresh = () => setAsked((count) => count + 1);

  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = Object.fromEntries([...new FormData(form)].map(([name, value]) => [name, String(value).trim()]));
    setBusy("send");
    setMessage("");
    say("");
    try {
      await request("/launch/builds", { method: "POST", body: JSON.stringify({ ...values, author: values.author || null }) });
      form.reset();
      say(vi ? "Đã gửi xe. Nhân viên đọc trước khi xe được hiện." : "Bike sent. Staff read it before it shows.");
      refresh();
    } catch (failure) {
      const code = failure instanceof RequestError ? failure.code : undefined;
      setMessage(code === "build_limit" ? vi ? "Bạn đã gửi tối đa 10 xe. Hãy gỡ bớt một xe." : "You already sent 10 bikes, the most allowed. Remove one first."
        : code === "send_limit" ? vi ? "Bạn đã gửi 20 lần trong nửa giờ. Hãy đợi một lúc rồi gửi lại." : "You sent 20 times in half an hour. Wait a while, then send again."
        : ended(failure, vi) ?? (vi ? "Chưa gửi được. Hãy kiểm tra nội dung rồi thử lại." : "Could not send. Check the text and try again."));
    } finally {
      setBusy("");
    }
  }

  async function remove(id: string) {
    setBusy(id);
    setKept(undefined);
    say("");
    try {
      await request(`/launch/builds/${id}`, { method: "DELETE" });
      say(vi ? "Đã gỡ xe." : "Bike removed.");
      refresh();
      changed();
    } catch (failure) {
      setKept({ id, text: ended(failure, vi) ?? (vi ? "Chưa gỡ được. Hãy thử lại." : "Could not remove it. Try again.") });
    } finally {
      setBusy("");
    }
  }

  return <section className="grid gap-4" aria-labelledby="my-builds">
    <h2 id="my-builds">{vi ? "Gửi xe của bạn" : "Send your bike"}</h2>
    {!!data.builds.length && <ul className="catalogue cards" aria-label={vi ? "Xe bạn đã gửi" : "Bikes you sent"}>{data.builds.map((build) => <li className="card" key={build.id}>
      <span className="eyebrow">{buildState(build, locale)}</span>
      <h3>{build.name}</h3>
      <p className="whitespace-pre-line">{build.body}</p>
      <p>{vi ? "Cấu hình đã gửi: " : "Submitted setup: "}{build.parts.map((part) => partText(part, locale)).join(" + ")}</p>
      {build.reason && <><p>{vi ? "Lý do: " : "Reason: "}{build.reason}</p><p>{vi ? "Gỡ xe này rồi gửi lại cấu hình với nội dung mới." : "Remove this bike, then send the setup again with new text."}</p></>}
      <ConfirmButton locale={locale} disabled={!!busy} label={vi ? "Gỡ xe" : "Remove bike"} of={build.name} title={vi ? `Gỡ xe ${build.name}?` : `Remove ${build.name}?`}
        text={vi ? "Tên và mô tả của xe này sẽ bị xóa. Cấu hình đã lưu vẫn còn để bạn gửi lại." : "The name and description of this bike will be deleted. The saved setup stays, so you can send it again."} onConfirm={() => void remove(build.id)} />
      {kept?.id === build.id && <p role="alert" tabIndex={-1} ref={focus}>{kept.text}</p>}
    </li>)}</ul>}
    {said && <p role="status" tabIndex={-1} ref={focus} className="notice" data-tone="success">{said}</p>}
    {!data.verified && <p className="notice" data-tone="info">
      {vi ? "Bạn cần xác minh email trước khi gửi xe. " : "Verify your email before you send a bike. "}
      <Link to="/account/forgot">{vi ? "Nhận thư đặt lại mật khẩu để xác minh" : "Get a password reset email to verify it"}</Link>
    </p>}
    {data.setups.length ? <form className="admin-panel" onSubmit={(event) => void send(event)}>
      <h3>{vi ? "Gửi một cấu hình đã lưu" : "Send a saved setup"}</h3>
      <label>{vi ? "Cấu hình" : "Setup"}<select name="setup_id" required>
        {data.setups.map(({ id, parts }) => <option key={id} value={id}>{parts.map((part) => partText(part, locale)).join(" + ")}</option>)}
      </select></label>
      <label>{vi ? "Đặt tên cho xe" : "Name your bike"}<Input name="name" required maxLength={80} /></label>
      <label>{vi ? "Mô tả" : "Description"}<Textarea name="body" required maxLength={1000} rows={3} /></label>
      <label>{vi ? "Tên hiển thị (không bắt buộc)" : "Name to show (optional)"}<Input name="author" maxLength={60} autoComplete="off" /></label>
      <p><small>{vi ? "Để trống thì không ai thấy tên bạn. Email không bao giờ hiện ra. Nhân viên đọc trước khi xe được hiện." : "Leave it empty and nobody sees your name. Your email never shows. Staff read it before it shows."}</small></p>
      <WaitButton type="submit" busy={busy === "send"} disabled={!!busy || !data.verified} error={message}>{vi ? "Gửi để duyệt" : "Send for approval"}</WaitButton>
    </form> : <p>{data.builds.length
      ? (vi ? "Muốn gửi xe khác? Hãy lưu cấu hình mới bên dưới." : "To send another bike, save a new setup below.")
      : (vi ? "Lưu một cấu hình trước, rồi bạn gửi được ở đây." : "Save a setup first, then you can send it here.")}</p>}
    <SetupForm locale={locale} say={say} done={refresh} />
  </section>;
}

/** Comments load only when asked for: the list holds up to 60 bikes. */
function BuildTalk({ build, locale }: { build: PublicBuild; locale: Locale }) {
  const vi = locale === "vi";
  const [opened, setOpened] = useState(false);
  return <>
    <details onToggle={(event) => { if (event.currentTarget.open) setOpened(true); }}>
      <summary>{vi ? "Bình luận" : "Comments"}<span className="sr-only">: {build.name}</span></summary>
      {opened && <Discussion topic="build" id={build.id} locale={locale} />}
    </details>
    <ReportButton kind="build" id={build.id} of={build.name} label={vi ? "Báo cáo xe này" : "Report this bike"} locale={locale} />
  </>;
}

export function LaunchBuilds({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const [asked, setAsked] = useState(0);
  const { data, error } = useAdminData<PublicBuild[]>(`/launch/builds?v=${asked}`);
  return <>
    {error ? <p role="alert" className="catalogue">{vi ? "Không tải được xe của khách." : "Could not load the customer builds."}</p>
      : !data ? <Loading locale={locale}><CardShapes count={3} /></Loading>
      : !data.length ? <EmptySection section="builds" locale={locale} />
      : <ul className="catalogue cards launch-cards" aria-label={vi ? "Xe của khách" : "Customer builds"}>{data.map((build) => <li className="card bike-card" key={build.id}><BuildBody build={build} locale={locale} /><BuildTalk build={build} locale={locale} /></li>)}</ul>}
    <MyBuilds locale={locale} changed={() => setAsked((count) => count + 1)} />
  </>;
}
