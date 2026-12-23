import { Button } from "@base-ui/react/button";
import { Dialog } from "@base-ui/react/dialog";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { formatPrice } from "./api";
import type { Locale } from "./api";
import { demoBench as offer } from "./bench-data";
import type { BenchItem, FitState, Mount } from "./bench-data";
import type { BenchScene } from "./bench-scene";

const points = [
  { mount: "bell", vi: "Ghi đông", en: "Handlebar" },
  { mount: "lamp", vi: "Đầu xe", en: "Front end" },
  { mount: "bottle", vi: "Khung xe", en: "Frame" },
] as const;

const verdicts: Record<FitState, Record<Locale, string>> = {
  fits: { vi: "Vừa", en: "Fits" },
  conflict: { vi: "Không vừa", en: "Does not fit" },
  unknown: { vi: "Chưa rõ", en: "Unknown" },
};

const motionPreference = "(prefers-reduced-motion: reduce)";
const phone = "(max-width: 700px)";
type SceneStatus = "still" | "loading" | "live" | "error";

export function RideBench({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const price = (value: number) => formatPrice(value, locale, "VND");
  const [choice, setChoice] = useState("bell");
  const [mounted, setMounted] = useState<ReadonlySet<Mount>>(new Set());
  const [focus, setFocus] = useState<Mount>();
  const [sceneStatus, setSceneStatus] = useState<SceneStatus>("still");
  const [opening, setOpening] = useState(() => !matchMedia(phone).matches && !matchMedia(motionPreference).matches);
  const [intro, setIntro] = useState(opening);
  const [titleReady, setTitleReady] = useState<Locale>();
  const canvas = useRef<HTMLDivElement>(null);
  const stage = useRef<HTMLDivElement>(null);
  const headline = useRef<HTMLHeadingElement>(null);
  const scene = useRef<BenchScene>(null);
  const sceneState = useRef({ mounted, focus, reduced: matchMedia(motionPreference).matches });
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
    sceneState.current = { ...sceneState.current, mounted, focus };
    scene.current?.update();
  }, [mounted, focus]);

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
    function lost() {
      failed = true;
      scene.current?.dispose();
      scene.current = null;
      for (const { mount } of points) {
        plane.style.removeProperty("--" + mount + "-x");
        plane.style.removeProperty("--" + mount + "-y");
      }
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
      scene.current?.dispose();
      scene.current = null;
    };
  }, [opening]);

  const selected = offer.items.find(({ id }) => id === choice) ?? offer.items[0];
  const installed = offer.items.filter((item) => item.fit.state === "fits" && mounted.has(item.mount));
  const total = offer.bikePrice + installed.reduce((sum, item) => sum + item.price, 0);

  function choose(item: BenchItem) {
    setChoice(item.id);
    if (item.fit.state !== "fits") { setFocus(undefined); return; }
    const next = new Set(mounted);
    if (next.has(item.mount)) {
      next.delete(item.mount);
      setFocus(undefined);
    } else {
      next.add(item.mount);
      setFocus(item.mount);
    }
    setMounted(next);
  }

  return <>
    <section className="ride-bench" aria-labelledby="bench-heading">
      <div className="bench-stage" data-mode={sceneStatus} data-intro={intro}>
        <div className="bench-inner">
          <div className="bench-intro">
            <p className="eyebrow">{vi ? "Bàn lắp" : "Ride Bench"} <span>·</span> Tori City</p>
            <h1 id="bench-heading" ref={headline} data-ready={titleReady === locale}>{vi ? "Lắp theo ý bạn." : "Build it your way."}</h1>
          </div>
          <div ref={stage} className="bench-plane">
            <div className="bench-shadow" />
            <picture className="bench-still">
              <source media={phone} srcSet="/bench/city-phone.webp" />
              <img src="/bench/city.webp" alt={vi ? "Xe Tori City" : "Tori City bicycle"} width="1440" height="454" fetchPriority="high" />
            </picture>
            <div className="bench-canvas" ref={canvas} />
            {points.map((point) => {
              const item = offer.items.find(({ mount }) => mount === point.mount);
              if (!item) return null;
              return <div className="bench-point" data-mount={point.mount} key={point.mount}>
                {mounted.has(point.mount) && <img className="bench-still-part" alt="" src={"/bench/" + point.mount + "-detail.webp"} />}
                <span className="bench-leader" aria-hidden="true" />
                <Button type="button" aria-pressed={mounted.has(point.mount)} data-current={selected.id === item.id}
                  onClick={() => choose(item)}><span aria-hidden="true">{mounted.has(point.mount) ? "−" : "+"}</span>{point[locale]}</Button>
              </div>;
            })}
          </div>
          <div className="bench-stage-note">
            <span>{offer.demo && (vi ? "Dữ liệu minh họa" : "Demo data")}</span>
            <div>
              {sceneStatus === "still" && <Button onClick={() => { requested.current = true; setOpening(true); }}>{vi ? "Mở 3D" : "Open 3D"}</Button>}
              {sceneStatus === "loading" && <small role="status">{vi ? "Đang mở 3D…" : "Loading 3D…"}</small>}
              {sceneStatus === "error" && <small role="status">{vi ? "3D không khả dụng." : "3D is unavailable."}</small>}
              {sceneStatus === "live" && <Button ref={rotateButton} onClick={() => scene.current?.rotate()} aria-label={vi ? "Xoay xe 30°" : "Rotate bike 30°"}>↻</Button>}
            </div>
          </div>
        </div>
      </div>
      <div className="bench-panel">
        <h2>{vi ? "Chọn phụ kiện" : "Choose accessories"}</h2>
        <div className="bench-items">
          {offer.items.map((item) => {
            const on = item.fit.state === "fits" && mounted.has(item.mount);
            return <Button key={item.id} aria-pressed={item.fit.state === "fits" ? on : undefined}
              data-current={selected.id === item.id} onClick={() => choose(item)}>
              <img src={"/bench/" + item.mount + "-detail.webp"} alt="" width="44" height="38" />
              <span><strong>{item.name[locale]}</strong><small>{price(item.price)}</small></span>
              <span aria-hidden="true">{item.fit.state !== "fits" ? "›" : on ? "−" : "+"}</span>
            </Button>;
          })}
        </div>
        <div className="bench-summary">
          <div className="bench-verdict" role="status" data-testid="bench-verdict">
            <strong>{verdicts[selected.fit.state][locale]} <span>· {selected.name[locale]}{offer.demo && (vi ? " · Minh họa" : " · Demo")}</span></strong>
            <p>{selected.fit.reason[locale]}</p>
          </div>
          <div className="bench-purchase">
            <div><small>{vi ? "Tổng bộ xe" : "Build total"}</small><strong data-testid="bench-total">{price(total)}</strong></div>
            <Dialog.Root>
              <Dialog.Trigger className="inverse">{vi ? "Vào giỏ" : "Go to bag"} <span aria-hidden="true">↗</span></Dialog.Trigger>
              <Dialog.Portal>
                <Dialog.Backdrop className="bench-backdrop" />
                <Dialog.Popup className="bench-bag">
                  <Dialog.Title>{vi ? "Giỏ đồ minh họa" : "Demo bag"}</Dialog.Title>
                  <Dialog.Description>{vi ? "Bộ xe này dùng phụ kiện minh họa." : "This build uses sample accessories."}</Dialog.Description>
                  <ul><li>Tori City</li>{installed.map((item) => <li key={item.id}>{item.name[locale]}</li>)}</ul>
                  <p><strong>{price(total)}</strong></p>
                  <Dialog.Close>{vi ? "Đóng" : "Close"}</Dialog.Close>
                </Dialog.Popup>
              </Dialog.Portal>
            </Dialog.Root>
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
