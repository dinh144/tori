import { Fragment, useEffect, useRef, useState, type CSSProperties } from "react";
import { Link, useSearchParams } from "react-router";
import { explainBench, formatPrice, getBench, getBikes } from "./api";
import type { Display, ProductCard, Locale } from "./api";
import { addable, buildFitLabel, buildPriceAmount, buildWeightLabel, explanationTip, points, reasonText, specText, verdicts, zones } from "./bench-data";
import type { BenchItem, BuildExplanation, Preview } from "./bench-data";
import { handlebarPreviews, lampMounts, lightSlugs, rearMounts, type HandlebarPreview } from "./bench-mounts";
import { models, savesData } from "./live-model";
import type { BenchScene } from "./bench-scene";
import { AddToCart } from "./cart";
import { cutouts } from "./cutouts";
import { ProductPhoto } from "./media";
import { RateCredit, usdCents } from "./rate-credit";
import { optionText } from "./variant-choices";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { Button } from "./components/ui/button";
import { ErrorState, PageHeader } from "./states";
import "./bench.css";

const firstBike = "trek-fx-2-gen-4";

const motionPreference = "(prefers-reduced-motion: reduce)";
const phone = "(max-width: 700px)";
type SceneStatus = "still" | "loading" | "live" | "error";

export function RideBench({ locale, currency }: Display) {
  const vi = locale === "vi";
  const unknown = vi ? "Chưa biết" : "Unknown";
  const [bikes, setBikes] = useState<ProductCard[]>();
  const rate = currency === "USD" ? bikes?.[0]?.usd_rate?.vnd_per_usd : undefined;
  // Each price is rounded by itself, as in the cart.
  const amount = (vnd: number) => rate ? usdCents(vnd, rate) : vnd;
  const price = (value: number) => formatPrice(value, locale, rate ? "USD" : "VND");
  // The cart links to the bench of its bike.
  const [params] = useSearchParams();
  const linked = params.get("bike");
  const [bikeSlug, setBikeSlug] = useState(linked || firstBike);
  const [bench, setBench] = useState<{ bike: string; revision: number; locale: Locale; items?: BenchItem[] }>();
  const [staleBench, setStaleBench] = useState<{ bike: string; revision: number }>();
  const [benchRevision, setBenchRevision] = useState(0);
  const [choice, setChoice] = useState<string>();
  const [mount, setMount] = useState<string>();
  const [chosen, setChosen] = useState<ReadonlyMap<string, string>>(new Map());
  const [explanation, setExplanation] = useState<{ key: string; data?: BuildExplanation; error?: boolean }>();
  const [explainingKey, setExplainingKey] = useState<string>();
  const explainController = useRef<AbortController>(null);
  const [fitted, setFitted] = useState<Partial<Record<Preview, boolean>>>({});
  const [preview, setPreview] = useState<Preview>();
  const [sceneResult, setSceneResult] = useState<{ bike: string; status: SceneStatus }>();
  const [lampFailed, setLampFailed] = useState<Partial<Record<Preview, boolean>>>({});
  const [handlebarFailed, setHandlebarFailed] = useState<Partial<Record<HandlebarPreview, boolean>>>({});
  const [opening, setOpening] = useState(() => !matchMedia(phone).matches && !matchMedia(motionPreference).matches);
  const [intro, setIntro] = useState(opening && bikeSlug === firstBike && !savesData());
  const [titleReady, setTitleReady] = useState<Locale>();
  const canvas = useRef<HTMLDivElement>(null);
  const stage = useRef<HTMLDivElement>(null);
  const headline = useRef<HTMLHeadingElement>(null);
  const scene = useRef<BenchScene>(null);
  const sceneState = useRef({ lamp: false, rear_light: false, preview: undefined as Preview | undefined, handlebar: undefined as HandlebarPreview | undefined, reduced: matchMedia(motionPreference).matches });
  const previewButton = useRef<HTMLButtonElement>(null);
  const rotateButton = useRef<HTMLButtonElement>(null);
  const requested = useRef<"open" | "preview" | undefined>(undefined);

  const hasModel = Object.hasOwn(models, bikeSlug);
  const hasLampMount = Object.hasOwn(lampMounts, bikeSlug);
  const hasRearMount = Object.hasOwn(rearMounts, bikeSlug);
  const sceneStatus = sceneResult?.bike === bikeSlug ? sceneResult.status : "still";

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
    const controller = new AbortController();
    getBikes(locale, controller.signal).then((list) => {
      setBikes(list);
      setBikeSlug((slug) => list.some((bike) => bike.slug === slug) ? slug : list[0]?.slug ?? slug);
    }, () => { if (!controller.signal.aborted) setBikes([]); });
    return () => controller.abort();
  }, [locale]);

  useEffect(() => {
    const controller = new AbortController();
    getBench(bikeSlug, locale, controller.signal).then((items) => {
      if (controller.signal.aborted) return;
      setBench({ bike: bikeSlug, revision: benchRevision, locale, items });
      setStaleBench((stale) => stale?.bike === bikeSlug && stale.revision < benchRevision ? undefined : stale);
    }, () => {
      if (!controller.signal.aborted) setBench({ bike: bikeSlug, revision: benchRevision, locale });
    });
    return () => controller.abort();
  }, [bikeSlug, locale, benchRevision]);

  const currentBench = bench?.bike === bikeSlug && bench.revision === benchRevision && bench.locale === locale ? bench : undefined;
  const items = currentBench?.items ?? [];
  const isChosen = (item: BenchItem) => chosen.get(item.slug) === item.sku;
  const picked = items.filter((item) => isChosen(item) && addable(item));
  const selections = picked.map(({ slug, sku }) => ({ slug, sku }));
  const buildKey = JSON.stringify([bikeSlug, locale, selections]);
  const needsRefresh = staleBench?.bike === bikeSlug;
  const benchFailed = currentBench !== undefined && !currentBench.items;
  const canRetry = needsRefresh || benchFailed;
  const explaining = explainingKey === buildKey;
  const currentExplanation = explanation?.key === buildKey ? explanation : undefined;
  const summary = currentExplanation?.data?.summary;
  const explainedPrice = summary && summary.total_price_vnd !== null
    ? buildPriceAmount(summary.bike_price_vnd, summary.items, rate) : null;
  const tip = currentExplanation?.data ? explanationTip(currentExplanation.data, locale) : null;

  useEffect(() => () => {
    explainController.current?.abort();
    setExplainingKey(undefined);
  }, [buildKey]);

  async function requestExplanation() {
    if (canRetry) {
      setChosen(new Map());
      setBenchRevision((revision) => revision + 1);
      return;
    }
    explainController.current?.abort();
    const controller = new AbortController();
    explainController.current = controller;
    const key = buildKey;
    setExplainingKey(key);
    setExplanation(undefined);
    try {
      const data = await explainBench(bikeSlug, selections, locale, controller.signal);
      if (!controller.signal.aborted) setExplanation({ key, data });
    } catch (error) {
      if (!controller.signal.aborted) {
        if (error instanceof Response && error.status === 409) setStaleBench({ bike: bikeSlug, revision: benchRevision });
        else setExplanation({ key, error: true });
      }
    } finally {
      if (!controller.signal.aborted) setExplainingKey((current) => (current === key ? undefined : current));
    }
  }
  const lamp = !lampFailed.lamp && hasLampMount && (!!fitted.lamp || picked.some(({ slug }) => slug === lightSlugs.lamp));
  const rear_light = !lampFailed.rear_light && hasRearMount && (!!fitted.rear_light || picked.some(({ slug }) => slug === lightSlugs.rear_light));
  const available = { lamp, rear_light };
  const scenePreview = preview && available[preview] ? preview : undefined;
  const previewItem = preview && items.find(({ slug }) => slug === lightSlugs[preview]);
  const handlebar = bikeSlug === "giant-escape-disc-2" ? items.find((item) =>
    choice === item.slug && Object.hasOwn(handlebarPreviews, item.slug) && !handlebarFailed[item.slug as HandlebarPreview] &&
    (item.fit.result === "fits" || item.fit.result === "fits_by_specification") &&
    (isChosen(item) || item.slug === "topeak-cagemount"))?.slug as HandlebarPreview | undefined : undefined;

  useEffect(() => {
    sceneState.current = { ...sceneState.current, lamp, rear_light, preview: scenePreview, handlebar };
    scene.current?.update();
  }, [lamp, rear_light, scenePreview, handlebar]);

  useEffect(() => {
    if (!preview) return;
    const escape = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        if (document.activeElement?.classList.contains("bench-remove")) {
          previewButton.current?.focus();
        }
        setPreview(undefined);
      }
    };
    window.addEventListener("keydown", escape);
    return () => window.removeEventListener("keydown", escape);
  }, [preview]);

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
    if (!opening || !hasModel || savesData() || !canvas.current || !stage.current) return;
    const host = canvas.current;
    let cancelled = false;
    const manual = requested.current;
    const controller = new AbortController();
    const status = (status: SceneStatus) => setSceneResult({ bike: bikeSlug, status });
    status("loading");
    const start = performance.now();
    let failed = false;
    function close() {
      scene.current?.dispose();
      scene.current = null;
    }
    function lost() {
      failed = true;
      close();
      setFitted({});
      setPreview(undefined);
      status("error");
    }
    void import("./bench-scene.js").then(({ openScene }) => {
      if (cancelled) return;
      return openScene(host, {
        manual: !!manual,
        slug: bikeSlug,
        signal: controller.signal,
        lampUnavailable: (light) => { if (!cancelled) setLampFailed((previous) => ({ ...previous, [light]: true })); },
        handlebarUnavailable: (slug) => { if (!cancelled) setHandlebarFailed((previous) => ({ ...previous, [slug]: true })); },
        startedAt: intro && !manual && !sceneState.current.reduced ? start : undefined,
        current: () => sceneState.current,
        lost,
      }).then((opened) => {
        if (cancelled) { opened?.dispose(); return; }
        if (!opened) {
          setOpening(false);
          status("still");
          return;
        }
        scene.current = opened;
        status("live");
        if (manual === "open" && document.activeElement === document.body) requestAnimationFrame(() => {
          if (!cancelled && document.activeElement === document.body) rotateButton.current?.focus();
        });
      });
    }).catch(() => { if (!cancelled) lost(); });
    const loadTimer = window.setTimeout(() => {
      if (!scene.current && !manual && !failed) {
        setOpening(false);
        status("still");
      }
    }, 2450);
    return () => {
      cancelled = true;
      controller.abort();
      clearTimeout(loadTimer);
      close();
    };
  }, [opening, bikeSlug, hasModel]);

  const bike = bikes?.find(({ slug }) => slug === bikeSlug);
  const photo = cutouts[bikeSlug];
  const own = photo?.ground && photo.rear && photo.front ? { "--span": 1 / (photo.front - photo.rear), "--middle": (photo.rear + photo.front) / 2, "--ground": photo.ground } as CSSProperties : undefined;
  const accessories = items.filter((item) => item.visible);
  const activeMount = mount ?? accessories[0]?.place;
  const matching = accessories.filter((item) => item.place === activeMount);
  const selected = items.find(({ slug }) => slug === choice) ?? matching[0];
  const eligible = canRetry ? [] : picked;
  const subtotal = buildPriceAmount(0, eligible, rate);
  const selectedWithoutPreview = selected && isChosen(selected) && selected.visible &&
    !(selected.slug === lightSlugs.lamp && lamp || selected.slug === lightSlugs.rear_light && rear_light ||
      selected.slug === handlebar && sceneStatus === "live");
  const total = buildPriceAmount(bike?.from_price_vnd ?? null, picked, rate);
  const parts = Object.keys(zones).map((zone) => [zone, items.filter((item) => !item.visible && item.place === zone)] as const)
    .filter(([, list]) => list.length);

  function pickBike(slug: string) {
    if (slug === bikeSlug) return;
    setPreview(undefined);
    setFitted({});
    setLampFailed({});
    setHandlebarFailed({});
    setIntro(false);
    setSceneResult(undefined);
    setBikeSlug(slug);
    setChosen(new Map());
    setStaleBench(undefined);
    setChoice(undefined);
    setMount(undefined);
    setOpening(!!requested.current || !matchMedia(phone).matches && !matchMedia(motionPreference).matches);
  }

  // The link can be followed on the bench itself, from the open cart.
  const [followed, setFollowed] = useState(linked);
  if (linked !== followed) {
    setFollowed(linked);
    if (linked) pickBike(linked);
  }

  function inspect(item: BenchItem) {
    setChoice(item.slug);
    if (item.visible) setMount(item.place);
  }

  function inspectMount(id: string) {
    setMount(id);
    setChoice(picked.find(({ place }) => place === id)?.slug ?? accessories.find(({ place }) => place === id)?.slug);
  }

  function choose(item: BenchItem) {
    setPreview(undefined);
    inspect(item);
    if (canRetry || !item.sku || !addable(item)) return;
    const next = new Map(chosen);
    if (isChosen(item)) {
      next.delete(item.slug);
    } else {
      // One item per mount point on the bike.
      if (item.visible) for (const other of items) if (other.visible && other.place === item.place) next.delete(other.slug);
      next.set(item.slug, item.sku);
    }
    setChosen(next);
  }

  const itemButton = (item: BenchItem) => {
    const ok = !canRetry && addable(item);
    const on = ok && isChosen(item);
    const finish = optionText({ finish: item.finish ?? "" }, locale);
    const current = selected?.slug === item.slug;
    return <Fragment key={item.slug}>
      <button type="button" aria-pressed={ok ? on : undefined} data-fit={item.fit.result}
        data-current={current} onFocus={(event) => {
          if (event.currentTarget.matches(":focus-visible")) inspect(item);
        }} onClick={() => choose(item)}>
        {item.poster_path ? <img src={item.poster_path} alt="" width="44" height="38" loading="lazy" /> : <span />}
        <span><strong>{item.name}{finish && ` · ${finish}`}</strong><small>{item.price_vnd === null ? (vi ? "Chưa có giá" : "No price yet") : price(amount(item.price_vnd)) + (item.sku ? "" : vi ? " · Hết hàng" : " · Out of stock")}</small></span>
        <span aria-hidden="true">{!ok ? "›" : on ? "−" : "+"}</span>
      </button>
      {current && <div className="bench-verdict" role="status" data-testid="bench-verdict">
        <strong>{verdicts[item.fit.result][locale]} <span>· {item.name}</span></strong>
        <p>{item.price_vnd === null ? (vi ? "Chưa có giá" : "No price yet") : price(amount(item.price_vnd))}</p>
        <p>{reasonText(item.fit.reason, locale)}</p>
        {item.fit.host_spec && <p><small>{vi ? "Xe" : "Bike"}: {item.fit.host_spec}</small></p>}
        {item.fit.attachment_spec && <p><small>{vi ? "Phụ kiện" : "Item"}: {specText(item.fit.attachment_spec, locale)}</small></p>}
        {selectedWithoutPreview && <p><small>{vi ? "Chưa có bản xem trước vị trí lắp phụ kiện này." : "No mounting preview is available for this item."}</small></p>}
        {item.slug === handlebar && sceneStatus === "live" && <p><small>{vi ? "Vị trí xem trước: ghi đông." : "Preview position: handlebar."}</small></p>}
      </div>}
    </Fragment>;
  };
  const removableLight = preview && scenePreview && sceneStatus !== "error" && fitted[preview] &&
    !picked.some(({ slug }) => slug === lightSlugs[preview]);

  return <section className="ride-bench" aria-labelledby="bench-heading">
    <div className="bench-layout">
      <div className="bench-intro" data-ready={titleReady === locale}>
        <PageHeader headingRef={(node) => { headline.current = node; if (node) { node.id = "bench-heading"; node.dataset.ready = String(titleReady === locale); } }}
          title={vi ? "Ráp thử phụ kiện" : "Try accessories"} />
      </div>
      <label className="bench-bike">{vi ? "Xe của bạn" : "Your bike"}
        <NativeSelect value={bikeSlug} onChange={(event) => pickBike(event.target.value)} disabled={!bikes?.length}>
          {(bikes ?? []).map((option) => <NativeSelectOption key={option.slug} value={option.slug}>{option.name}</NativeSelectOption>)}
        </NativeSelect>
      </label>
      <div className="bench-stage" data-mode={sceneStatus} data-intro={intro}>
        <div className="bench-inner">
          <div className="bench-view">
          <div ref={stage} className="bench-plane">
            <div className="bench-shadow" />
            <div className={`bench-still ${own ? "bench-own" : ""}`} style={own} aria-hidden={sceneStatus === "live"}>
              <ProductPhoto slug={bikeSlug} path={bike?.poster_path} name={bike?.name ?? (bikeSlug === firstBike ? "Trek FX 2 Gen 4" : "")} locale={locale} sizes="(max-width: 1023px) 90vw, 560px" fetchPriority="high" />
            </div>
            <div className="bench-canvas" ref={canvas} />
          </div>
          <div className="bench-stage-note">
            {!hasModel && <span>{vi ? "Xe này chưa có mô hình 3D." : "This bike has no 3D model yet."}</span>}
            {hasModel && savesData() && <span>{vi ? "Đang tiết kiệm dữ liệu: chỉ hiện ảnh." : "Data Saver is on: showing the photo."}</span>}
            <div>
              {hasModel && !savesData() && sceneStatus === "still" && <button type="button" onClick={() => { requested.current = "open"; setOpening(true); }}>{vi ? "Mở 3D" : "Open 3D"}</button>}
              {sceneStatus === "loading" && <small role="status">{vi ? "Đang tải mô hình 3D…" : "Loading 3D model…"}</small>}
              {sceneStatus === "error" && <small role="status">{vi ? "Không mở được 3D. Bạn vẫn có thể chọn phụ kiện." : "3D unavailable. You can still choose accessories."}</small>}
              {sceneStatus === "live" && <button type="button" ref={rotateButton} onClick={() => { setPreview(undefined); scene.current?.rotate(); }} aria-label={vi ? "Xoay xe 30°" : "Rotate bike 30°"}>↻</button>}
            </div>
          </div>
          </div>
          <div className="bench-controls">
            <div className="bench-mounts" data-loaded={!!bench}>
              {points.map((point) => {
                if (hasModel && !savesData() && (point.mount === "lamp" || point.mount === "rear_light")) {
                  const id = point.mount;
                  const active = preview === id;
                  const canPreview = (id === "lamp" ? hasLampMount : hasRearMount) && !lampFailed[id] && sceneStatus !== "error";
                  return <div className="bench-point" data-mount={point.mount} key={point.mount}>
                    <button type="button" ref={active ? previewButton : undefined} aria-pressed={active ? undefined : canPreview && !!fitted[id]} aria-expanded={active}
                      aria-describedby={active ? "bench-cue" : undefined} data-current={activeMount === id}
                      onFocus={() => inspectMount(id)}
                      onClick={() => {
                        if (!active) inspectMount(id);
                        if (!active && canPreview) setFitted((previous) => ({ ...previous, [id]: true }));
                        setPreview(active ? undefined : id);
                        if (!active && canPreview && sceneStatus === "still") {
                          requested.current = "preview";
                          setOpening(true);
                        }
                      }}>
                      <span aria-hidden="true">{active ? "←" : canPreview && fitted[id] ? "✓" : "↗"}</span>
                      {active ? (vi ? "Toàn xe" : "Full bike") : point[locale]}
                    </button>
                  </div>;
                }
                const item = picked.find(({ place }) => place === point.mount)
                  ?? items.find(({ place, visible }) => visible && place === point.mount);
                if (!item) return null;
                const ok = !canRetry && addable(item);
                const on = ok && isChosen(item);
                return <div className="bench-point" data-mount={point.mount} key={point.mount}>
                  <button type="button" aria-pressed={ok ? on : undefined} data-current={activeMount === point.mount}
                    onFocus={() => inspect(item)} onClick={() => choose(item)}><span aria-hidden="true">{!ok ? "›" : on ? "−" : "+"}</span>{point[locale]}</button>
                </div>;
              })}
            </div>
            <div id="bench-cue" role="status">
              {preview && <>
                <strong>{previewItem?.name ?? (preview === "lamp" ? "Giant Recon HL 900" : "Giant Recon TL 100")}</strong>
                {previewItem && <><br />{previewItem.price_vnd === null ? (vi ? "Chưa có giá" : "No price yet") : price(amount(previewItem.price_vnd))} · {verdicts[previewItem.fit.result][locale]}</>}
                <br />{!scenePreview
                  ? (vi ? "Chưa có vị trí lắp để xem trên xe này." : "No mounting preview is available for this bike.")
                  : preview === "lamp"
                    ? (vi ? "Vị trí xem trước: ghi đông." : "Preview position: handlebar.")
                    : (vi ? "Vị trí xem trước: cọc yên." : "Preview position: seatpost.")}
              </>}
            </div>
            {removableLight && <button type="button" className="bench-remove" onClick={() => {
              setFitted((previous) => ({ ...previous, [preview]: false }));
              setPreview(undefined);
              previewButton.current?.focus();
            }}>{vi ? "Tháo đèn" : "Remove light"}</button>}
          </div>
        </div>
      </div>
      <section className="bench-matches" aria-labelledby="bench-matches-heading">
        <h2 id="bench-matches-heading">{points.find((point) => point.mount === activeMount)?.[locale] ?? (vi ? "Phụ kiện" : "Accessories")}</h2>
        {!currentBench && <p role="status">{vi ? "Đang tải phụ kiện…" : "Loading accessories…"}</p>}
        {canRetry && currentBench && <ErrorState
          title={benchFailed ? (vi ? "Chưa tải được phụ kiện cho xe này." : "The accessories for this bike could not be loaded.")
            : (vi ? "Phụ kiện đã chọn không còn khả dụng." : "A selected item is no longer available.")}
          action={<Button type="button" variant="outline" onClick={() => void requestExplanation()}>{vi ? "Tải lại dữ liệu" : "Reload data"}</Button>} />}
        {!!matching.length && <div className="bench-items">{matching.map(itemButton)}</div>}
        {currentBench?.items && !matching.length && <p>{vi ? "Chưa có phụ kiện ở chỗ lắp này." : "No accessories for this mount yet."}</p>}
      </section>
      {!!parts.length && <section className="bench-parts" aria-labelledby="bench-parts-heading">
        <h2 id="bench-parts-heading">{vi ? "Phụ tùng theo bộ phận" : "Parts by area"}</h2>
        {parts.map(([zone, list]) => <details key={zone}>
          <summary>{zones[zone][locale]}</summary>
          <div className="bench-items">{list.map(itemButton)}</div>
        </details>)}
      </section>}
      <section className="bench-purchase" aria-labelledby="bench-purchase-heading">
        <h2 id="bench-purchase-heading">{vi ? "Phụ kiện vào giỏ" : "Accessories for the cart"}</h2>
        {eligible.length ? <ul>{eligible.map((item) => <li key={item.slug}>{item.name}</li>)}</ul>
          : <p>{vi ? "Chưa chọn phụ kiện" : "No accessories selected"}</p>}
        <div className="bench-cost">
          <span>{vi ? "Tiền phụ kiện (chưa gồm xe)" : "Accessories subtotal (bike excluded)"}</span>
          <strong data-testid="bench-subtotal">{subtotal === null ? unknown : price(subtotal)}</strong>
        </div>
        <AddToCart sku={eligible.flatMap((item) => item.sku ?? [])} locale={locale} loose label={vi ? "Thêm phụ kiện vào giỏ" : "Add accessories to cart"} />
        <div className="bench-cost bench-build-total">
          <span>{vi ? "Tổng bộ xe tham khảo" : "Estimated build total"}</span>
          <strong data-testid="bench-total">{total === null ? unknown : price(total)}</strong>
          <Link to={"/bikes/" + bikeSlug}>{vi ? "Chọn cỡ xe" : "Pick a bike size"}</Link>
          {rate && <RateCredit locale={locale} rate={bikes?.[0]?.usd_rate} />}
        </div>
      </section>
        <details className="bench-explain">
          <summary>{vi ? "Giá, cân nặng và độ vừa" : "Price, weight and fit"}</summary>
          <div className="bench-explain-head">
            <Button type="button" variant="outline" data-testid="bench-explain-button" disabled={explaining || !currentBench} aria-busy={explaining || !currentBench || undefined} onClick={() => void requestExplanation()}>
              {!currentBench ? (vi ? "Đang tải bàn lắp ráp…" : "Loading Ride Bench…") : canRetry ? (vi ? "Tải lại bàn lắp ráp" : "Refresh Ride Bench") : explaining ? (vi ? "Đang giải thích…" : "Explaining…") : (vi ? "Giải thích xe vừa ráp" : "Explain this build")}
            </Button>
            <small>{vi ? "Tóm tắt cân nặng, giá và độ vừa từ dữ liệu cửa hàng." : "Summarizes weight, price, and fit from shop records."}</small>
          </div>
          {currentExplanation?.error && <p role="alert">{vi ? "Hiện chưa giải thích được bộ xe này." : "Could not explain this build right now."}</p>}
          <div role="status">
            {currentExplanation?.data && <div className="bench-explanation" data-testid="bench-explanation">
              <strong>{vi ? "Tóm tắt từ dữ liệu cửa hàng" : "Summary from shop records"}</strong>
              <p>{currentExplanation.data.text}</p>
              {tip && <p className="bench-explain-tip" data-testid="bench-explanation-tip"><strong>{tip.label}:</strong> {tip.text}</p>}
              {rate && <small className="bench-explain-note">{vi ? "Số tiền trong đoạn giải thích tính bằng VND." : "Prices in the explanation are in VND."}</small>}
              <dl className="bench-facts">
                <div>
                  <dt>{vi ? "Giá" : "Price"}</dt>
                  <dd>{explainedPrice !== null
                    ? (currentExplanation.data.summary.bike_price_varies ? (vi ? "Từ " : "From ") : "") + price(explainedPrice)
                    : unknown}</dd>
                </div>
                <div>
                  <dt>{vi ? "Cân nặng" : "Weight"}</dt>
                  <dd>{buildWeightLabel(currentExplanation.data.summary, locale)}</dd>
                </div>
                <div>
                  <dt>{vi ? "Độ vừa" : "Fit"}</dt>
                  <dd>{buildFitLabel(currentExplanation.data.summary.fit_status, locale)}</dd>
                </div>
              </dl>
            </div>}
          </div>
        </details>
    </div>
  </section>;
}
