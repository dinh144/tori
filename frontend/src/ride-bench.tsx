import { useEffect, useRef, useState, type CSSProperties } from "react";
import { Link, useSearchParams } from "react-router";
import { formatPrice, getBench, getBikes } from "./api";
import type { Display, ProductCard, Locale } from "./api";
import { addable, points, reasonText, specText, verdicts, zones } from "./bench-data";
import type { BenchItem, Mount } from "./bench-data";
import type { BenchScene } from "./bench-scene";
import { AddToCart } from "./cart";
import { cutouts } from "./cutouts";
import { ProductPhoto } from "./media";
import { RateCredit, usdCents } from "./rate-credit";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";

// The bike the bench opens with: its specs state rack and kickstand mounts. The drawing stands for it; any other bike shows its photo.
const firstBike = "trek-fx-2-gen-4";

const motionPreference = "(prefers-reduced-motion: reduce)";
const phone = "(max-width: 700px)";
type SceneStatus = "still" | "loading" | "live" | "error";

export function RideBench({ locale, currency }: Display) {
  const vi = locale === "vi";
  const [bikes, setBikes] = useState<ProductCard[]>();
  const rate = currency === "USD" ? bikes?.[0]?.usd_rate?.vnd_per_usd : undefined;
  // Each price is rounded by itself, as in the cart.
  const amount = (vnd: number) => rate ? usdCents(vnd, rate) : vnd;
  const price = (value: number) => formatPrice(value, locale, rate ? "USD" : "VND");
  // The cart links to the bench of its bike.
  const [params] = useSearchParams();
  const linked = params.get("bike");
  const [bikeSlug, setBikeSlug] = useState(linked || firstBike);
  const [bench, setBench] = useState<{ bike: string; items?: BenchItem[] }>();
  const [choice, setChoice] = useState<string>();
  const [chosen, setChosen] = useState<ReadonlySet<string>>(new Set());
  const [focus, setFocus] = useState<Mount>();
  const [sceneStatus, setSceneStatus] = useState<SceneStatus>("still");
  const [opening, setOpening] = useState(() => bikeSlug === firstBike && !matchMedia(phone).matches && !matchMedia(motionPreference).matches);
  const [intro, setIntro] = useState(opening);
  const [titleReady, setTitleReady] = useState<Locale>();
  const canvas = useRef<HTMLDivElement>(null);
  const stage = useRef<HTMLDivElement>(null);
  const headline = useRef<HTMLHeadingElement>(null);
  const scene = useRef<BenchScene>(null);
  const sceneState = useRef<{ mounted: ReadonlySet<Mount>; focus?: Mount; reduced: boolean }>({ mounted: new Set(), reduced: matchMedia(motionPreference).matches });
  const rotateButton = useRef<HTMLButtonElement>(null);
  const requested = useRef(false);

  useEffect(() => {
    const heading = headline.current;
    if (!heading) return;
    const { fontWeight, fontFamily } = getComputedStyle(heading);
    let active = true;
    const reveal = () => { if (active) setTitleReady(locale); };
    void document.fonts.load(fontWeight + " 1em " + fontFamily, heading.textContent).then(reveal, reveal);
    return () => { active = false; };
  }, [locale]);

  useEffect(() => {
    const heading = headline.current;
    const plane = stage.current;
    if (!heading || !plane) return;
    const update = () => {
      const floor = heading.getBoundingClientRect().bottom - plane.getBoundingClientRect().top;
      plane.style.setProperty("--label-floor", floor + 30 + "px");
    };
    const observer = new ResizeObserver(update);
    observer.observe(heading);
    observer.observe(plane);
    update();
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    getBikes(locale, controller.signal).then((list) => {
      setBikes(list);
      setBikeSlug((slug) => list.some((bike) => bike.slug === slug) ? slug : list[0]?.slug ?? slug);
    }, () => { if (!controller.signal.aborted) setBikes([]); });
    return () => controller.abort();
  }, [locale]);

  useEffect(() => {
    const controller = new AbortController();
    getBench(bikeSlug, locale, controller.signal).then((items) => setBench({ bike: bikeSlug, items }),
      () => { if (!controller.signal.aborted) setBench({ bike: bikeSlug }); });
    return () => controller.abort();
  }, [bikeSlug, locale]);

  const items = bench?.bike === bikeSlug ? bench.items ?? [] : [];
  const picked = items.filter((item) => chosen.has(item.slug) && addable(item));
  const mounted: ReadonlySet<Mount> = new Set(picked.filter((item) => item.visible).map((item) => item.place as Mount));
  const mountedKey = [...mounted].join();

  useEffect(() => {
    sceneState.current = { ...sceneState.current, mounted, focus };
    scene.current?.update();
    // mountedKey stands for the derived set, which is new on every render.
  }, [mountedKey, focus]);

  useEffect(() => {
    const media = matchMedia(motionPreference);
    const change = () => {
      sceneState.current.reduced = media.matches;
      scene.current?.update();
    };
    media.addEventListener("change", change);
    return () => media.removeEventListener("change", change);
  }, []);

  useEffect(() => {
    if (!intro) return;
    const introTimer = window.setTimeout(() => setIntro(false), 2300);
    return () => clearTimeout(introTimer);
  }, [intro]);

  useEffect(() => {
    if (!opening || !canvas.current || !stage.current) return;
    const host = canvas.current;
    const plane = stage.current;
    let cancelled = false;
    setSceneStatus("loading");
    const start = performance.now();
    let failed = false;
    function close() {
      scene.current?.dispose();
      scene.current = null;
      for (const { mount } of points) {
        plane.style.removeProperty("--" + mount + "-x");
        plane.style.removeProperty("--" + mount + "-y");
      }
    }
    function lost() {
      failed = true;
      close();
      setSceneStatus("error");
    }
    void import("./bench-scene.js").then(({ openScene }) => {
      if (cancelled) return;
      return openScene(host, {
        manual: requested.current,
        startedAt: !requested.current && !sceneState.current.reduced ? start : undefined,
        current: () => sceneState.current,
        anchor(id, x, y) {
          plane.style.setProperty("--" + id + "-x", x + "%");
          plane.style.setProperty("--" + id + "-y", y + "cqh");
        },
        lost,
      }).then((opened) => {
        if (cancelled) { opened?.dispose(); return; }
        if (!opened) {
          setOpening(false);
          setSceneStatus("still");
          return;
        }
        scene.current = opened;
        setSceneStatus("live");
        if (requested.current) requestAnimationFrame(() => rotateButton.current?.focus());
      });
    }).catch(() => { if (!cancelled) lost(); });
    const loadTimer = window.setTimeout(() => {
      if (!scene.current && !requested.current && !failed) {
        setOpening(false);
        setSceneStatus("still");
      }
    }, 2450);
    return () => {
      cancelled = true;
      clearTimeout(loadTimer);
      close();
    };
  }, [opening]);

  const bike = bikes?.find(({ slug }) => slug === bikeSlug);
  const photo = bikeSlug === firstBike ? undefined : cutouts[bikeSlug];
  const own = photo?.ground && photo.rear && photo.front ? { "--span": 1 / (photo.front - photo.rear), "--middle": (photo.rear + photo.front) / 2, "--ground": photo.ground } as CSSProperties : undefined;
  const selected = items.find(({ slug }) => slug === choice) ?? items[0];
  const total = amount(bike?.from_price_vnd ?? 0) + picked.reduce((sum, item) => sum + amount(item.price_vnd ?? 0), 0);
  const parts = Object.keys(zones).map((zone) => [zone, items.filter((item) => !item.visible && item.place === zone)] as const)
    .filter(([, list]) => list.length);

  function pickBike(slug: string) {
    setBikeSlug(slug);
    setChosen(new Set());
    setChoice(undefined);
    setFocus(undefined);
    if (slug !== firstBike) {
      setOpening(false);
      setSceneStatus("still");
    }
  }

  // The link can be followed on the bench itself, from the open cart.
  const [followed, setFollowed] = useState(linked);
  if (linked !== followed) {
    setFollowed(linked);
    if (linked) pickBike(linked);
  }

  function choose(item: BenchItem) {
    setChoice(item.slug);
    if (!addable(item)) { setFocus(undefined); return; }
    const next = new Set(chosen);
    if (next.has(item.slug)) {
      next.delete(item.slug);
      setFocus(undefined);
    } else {
      // One item per mount point on the bike.
      if (item.visible) for (const other of items) if (other.visible && other.place === item.place) next.delete(other.slug);
      next.add(item.slug);
      setFocus(item.visible ? item.place as Mount : undefined);
    }
    setChosen(next);
  }

  const itemButton = (item: BenchItem) => {
    const ok = addable(item);
    const on = ok && chosen.has(item.slug);
    return <button type="button" key={item.slug} aria-pressed={ok ? on : undefined} data-fit={item.fit.result}
      data-current={selected?.slug === item.slug} onClick={() => choose(item)}>
      {item.poster_path ? <img src={item.poster_path} alt="" width="44" height="38" loading="lazy" /> : <span />}
      <span><strong>{item.name}</strong><small>{item.price_vnd === null ? (vi ? "Chưa có giá" : "No price yet") : price(amount(item.price_vnd)) + (item.sku ? "" : vi ? " · Hết hàng" : " · Out of stock")}</small></span>
      <span aria-hidden="true">{!ok ? "›" : on ? "−" : "+"}</span>
    </button>;
  };

  return <>
    <section className="ride-bench" aria-labelledby="bench-heading">
      <div className="bench-stage" data-mode={own ? "still" : sceneStatus} data-intro={intro}>
        <div className="bench-inner">
          <div className="bench-intro">
            <p className="eyebrow">{vi ? "Ráp thử" : "Ride Bench"} <span>·</span> {bike?.name ?? ""}</p>
            <h1 id="bench-heading" ref={headline} data-ready={titleReady === locale}>{vi ? "Lắp theo ý bạn." : "Build it your way."}</h1>
          </div>
          <div ref={stage} className="bench-plane">
            <div className="bench-shadow" />
            {own ? <div className="bench-own" style={own}><ProductPhoto slug={bikeSlug} name={bike?.name ?? ""} locale={locale} sizes="(max-width: 700px) 90vw, 600px" /></div> : <picture className="bench-still">
              <source media={phone} srcSet="/bench/city-phone.webp" />
              <img src="/bench/city.webp" alt={vi ? "Hình minh họa xe đạp" : "Bicycle illustration"} width="1440" height="454" fetchPriority="high" />
            </picture>}
            <div className="bench-canvas" ref={canvas} />
            {/* The points keep the places of the drawing; on a photo they would hang in the air. The list below has the same items. */}
            {!own && points.map((point) => {
              const item = picked.find(({ place }) => place === point.mount)
                ?? items.find(({ place, visible }) => visible && place === point.mount);
              if (!item) return null;
              const ok = addable(item);
              const on = ok && mounted.has(point.mount);
              return <div className="bench-point" data-mount={point.mount} key={point.mount}>
                {on && item.poster_path && <img className="bench-still-part" alt="" src={item.poster_path} />}
                <span className="bench-leader" aria-hidden="true" />
                <button type="button" aria-pressed={ok ? on : undefined} data-current={selected?.slug === item.slug}
                  onClick={() => choose(item)}><span aria-hidden="true">{!ok ? "›" : on ? "−" : "+"}</span>{point[locale]}</button>
              </div>;
            })}
          </div>
          {!own && <div className="bench-stage-note">
            <span>{vi ? "Hình minh họa, không phải xe đã chọn" : "Illustration, not the chosen bike"}</span>
            <div>
              {sceneStatus === "still" && <button type="button" onClick={() => { requested.current = true; setOpening(true); }}>{vi ? "Mở 3D" : "Open 3D"}</button>}
              {sceneStatus === "loading" && <small role="status">{vi ? "Đang mở 3D…" : "Loading 3D…"}</small>}
              {sceneStatus === "error" && <small role="status">{vi ? "3D không khả dụng." : "3D is unavailable."}</small>}
              {sceneStatus === "live" && <button type="button" ref={rotateButton} onClick={() => scene.current?.rotate()} aria-label={vi ? "Xoay xe 30°" : "Rotate bike 30°"}>↻</button>}
            </div>
          </div>}
        </div>
      </div>
      <div className="bench-panel">
        <label className="bench-bike">{vi ? "Xe của bạn" : "Your bike"}
          <NativeSelect value={bikeSlug} onChange={(event) => pickBike(event.target.value)} disabled={!bikes?.length}>
            {(bikes ?? []).map((option) => <NativeSelectOption key={option.slug} value={option.slug}>{option.name}</NativeSelectOption>)}
          </NativeSelect>
        </label>
        <h2>{vi ? "Chọn phụ kiện" : "Choose accessories"}</h2>
        {bench?.bike === bikeSlug && !bench.items && <p role="alert">{vi ? "Chưa tải được phụ kiện cho xe này." : "The accessories for this bike could not be loaded."}</p>}
        <div className="bench-items">{items.filter((item) => item.visible).map(itemButton)}</div>
        {!!parts.length && <section className="bench-parts" aria-labelledby="bench-parts-heading">
          <h2 id="bench-parts-heading">{vi ? "Phụ tùng theo bộ phận" : "Parts by area"}</h2>
          {parts.map(([zone, list]) => <div key={zone}>
            <h3>{zones[zone][locale]}</h3>
            <div className="bench-items">{list.map(itemButton)}</div>
          </div>)}
        </section>}
        <div className="bench-summary">
          {selected && <div className="bench-verdict" role="status" data-testid="bench-verdict">
            <strong>{verdicts[selected.fit.result][locale]} <span>· {selected.name}</span></strong>
            <p>{reasonText(selected.fit.reason, locale)}</p>
            {selected.fit.host_spec && <p><small>{vi ? "Xe" : "Bike"}: {selected.fit.host_spec}</small></p>}
            {selected.fit.attachment_spec && <p><small>{vi ? "Phụ kiện" : "Item"}: {specText(selected.fit.attachment_spec, locale)}</small></p>}
          </div>}
          <div className="bench-purchase">
            <div><small>{vi ? "Tổng bộ xe" : "Build total"}</small><strong data-testid="bench-total">{price(total)}</strong>{rate && <RateCredit locale={locale} rate={bikes?.[0]?.usd_rate} />}</div>
            <div>
              <AddToCart sku={picked.flatMap((item) => item.sku ?? [])} locale={locale} loose label={vi ? "Vào giỏ" : "Add to cart"} />
              <p><small>{vi ? "Giỏ nhận phụ kiện đã chọn, chưa gồm xe. " : "The cart takes the chosen items, not the bike. "}
                <Link to={"/bikes/" + bikeSlug}>{vi ? "Chọn cỡ xe" : "Pick a bike size"}</Link></small></p>
            </div>
          </div>
        </div>
      </div>
    </section>
    <HomeSections locale={locale} />
  </>;
}

function HomeSections({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const goods = [
    ["helmet", "Mũ bảo hiểm", "Helmets", "riding-gear"],
    ["jersey", "Áo đạp xe", "Cycling jersey", "riding-gear"],
    ["tools", "Bộ lục giác", "Hex key set", "parts-tools"],
    ["bell-card", "Chuông đồng", "Brass bell", "parts-tools"],
  ];
  return <div className="bench-below">
    <section>
      <div className="bench-section-title">
        <h2>{vi ? "Đồ cho chuyến đi." : "Gear for the ride."}</h2>
        <Link to="/riding-gear">{vi ? "Xem đồ đi xe" : "Shop riding gear"} <span aria-hidden="true">↗</span></Link>
      </div>
      <div className="bench-goods">
        {goods.map(([image, vietnamese, english, path]) => <Link to={"/" + path} key={image}>
          <img src={"/bench/" + image + ".webp"} alt="" loading="lazy" width="300" height="220" />
          <strong>{vi ? vietnamese : english} <span aria-hidden="true">↗</span></strong>
        </Link>)}
      </div>
    </section>
    <section className="bench-workshop">
      <div>
        <h2>{vi ? "Xưởng Tori." : "Tori Workshop."}</h2>
        <p>{vi ? "Căn chỉnh tư thế, kiểm tra và bảo dưỡng xe tại xưởng." : "Get fitted, book a check or bring in your bike for service."}</p>
        <div className="toolbar">
          <Link className="button" to="/workshop">{vi ? "Xem dịch vụ" : "View services"}</Link>
          <Link className="button" to="/fit">{vi ? "Tìm cỡ xe" : "Find my fit"}</Link>
        </div>
      </div>
      <img src="/bench/workshop.webp" alt="" loading="lazy" width="760" height="475" />
    </section>
    <section>
      <h2>{vi ? "Ghé Tori." : "Visit Tori."}</h2>
      <div className="bench-stores">
        {[["hanoi", vi ? "Hà Nội" : "Hanoi"], ["hcmc", vi ? "TP. Hồ Chí Minh" : "Ho Chi Minh City"]].map(([code, city]) =>
          <Link to={`/stores?store=${code}`} key={code}><strong>{city}</strong><span>{vi ? "Thử xe và nhận xe" : "Test rides and pickup"} ↗</span></Link>)}
      </div>
    </section>
  </div>;
}
