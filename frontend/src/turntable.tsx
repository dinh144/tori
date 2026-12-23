import { createElement, useEffect, useImperativeHandle, useRef, useState } from "react";
import type { Ref } from "react";
import { Link } from "react-router";
import type { BikeDetail, Locale } from "./api";
import { bikeParts } from "./bike-facts";
import { bikeFieldOfView, claimStage, loadModelViewer, modelPath, models, savesData, useNear } from "./live-model";
import { ProductPhoto } from "./media";
import "./turntable.css";

export type TurntableHandle = { turn: (progress: number) => void };

const parts = ["Frame", "Gears", "Brakes", "Tyres"];

/** One bike in 3D that the scroll walks around. The photo comes first and stays when 3D is not wanted or does not load. */
export function Turntable({ slug, name, price, bike, still, locale, ref }: {
  slug: string; name: string; price?: string; bike?: BikeDetail | null; still: boolean; locale: Locale; ref: Ref<TurntableHandle>;
}) {
  const vi = locale === "vi";
  const section = useRef<HTMLElement>(null);
  const viewer = useRef<HTMLElement & { cameraOrbit?: string }>(null);
  const near = useNear(section);
  const wanted = near && !still && !savesData();
  const [ready, setReady] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [failed, setFailed] = useState(false);
  const progress = useRef(0);
  const [active, setActive] = useState(0);
  const facts = bikeParts.filter(({ label }) => parts.includes(label.en)).flatMap(({ label, value }) => {
    const text = bike && value(bike.specs, locale);
    return text ? [{ label: label[locale], text }] : [];
  });

  useEffect(() => {
    if (!wanted) return;
    let current = true;
    const release = claimStage(() => setReady(false));
    void loadModelViewer().then(() => { if (current) setReady(true); }, () => { if (current) setFailed(true); });
    return () => { current = false; release(); setReady(false); setLoaded(false); };
  }, [wanted]);

  // It starts as the photo stands, looks a little from above on the first quarter of the way, and goes once around.
  const [, , distance] = models[slug].split(" ");
  const orbit = () => `${progress.current * 360}deg ${90 - 12 * Math.min(1, progress.current * 4)}deg ${distance}`;
  useImperativeHandle(ref, () => ({
    turn(next) {
      progress.current = next;
      if (viewer.current) viewer.current.cameraOrbit = orbit();
      setActive(Math.min(parts.length - 1, Math.floor(next * parts.length)));
    },
  }), []);

  return <section className="turntable on-wheel" ref={section} data-still={still || undefined} aria-labelledby="turntable-heading">
    <div className="turntable-stage">
      <h2 id="turntable-heading">{vi ? "Đi một vòng quanh xe." : "Walk around the bike."}</h2>
      <div className="turntable-bike" data-live={loaded || undefined}>
        <ProductPhoto slug={slug} name={name} locale={locale} loading="lazy" sizes="(max-width: 760px) 96vw, 62vw" />
        {ready && !failed && createElement("model-viewer", {
          ref: viewer, src: modelPath(slug), "aria-hidden": "true", tabIndex: -1, "interaction-prompt": "none", "interpolation-decay": "120",
          "camera-orbit": orbit(), "min-camera-orbit": "-Infinity 0deg auto", "max-camera-orbit": "Infinity 95deg 20m", "field-of-view": bikeFieldOfView, "shadow-intensity": "0",
          onload: () => setLoaded(true), onerror: () => setFailed(true),
        })}
      </div>
      <dl>{facts.map(({ label, text }, index) => <div key={label} data-on={still || index === active || undefined}><dt>{label}</dt><dd>{text}</dd></div>)}</dl>
      <div className="turntable-deal">
        <strong>{name}</strong>
        <span className="num">{price ?? "…"}</span>
        <Link className="link" to={`/bikes/${encodeURIComponent(slug)}`}>{vi ? "Mở trang xe này" : "Open this bike’s page"}</Link>
      </div>
    </div>
  </section>;
}
