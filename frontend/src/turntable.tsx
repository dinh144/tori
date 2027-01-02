import { useEffect, useImperativeHandle, useRef, useState } from "react";
import type { Ref } from "react";
import { Link } from "react-router";
import type { BikeDetail, Locale } from "./api";
import { bikeParts } from "./bike-facts";
import { askForModel, bikeFieldOfView, claimStage, modelPath, models, savesData, useNear } from "./live-model";
import { ProductPhoto } from "./media";
import type { ModelSceneHandle } from "./model-scene";
import "./turntable.css";

export type TurntableHandle = { turn: (progress: number) => void };

const parts = ["Frame", "Gears", "Brakes", "Tyres"];

/** One bike in 3D that the scroll walks around. The photo comes first and stays when 3D is not wanted or does not load. */
export function Turntable({ slug, name, price, bike, still, locale, ref }: {
  slug: string; name: string; price?: string; bike?: BikeDetail | null; still: boolean; locale: Locale; ref: Ref<TurntableHandle>;
}) {
  const vi = locale === "vi";
  const photo = useRef<HTMLDivElement>(null);
  const viewer = useRef<ModelSceneHandle>(null);
  // On a phone the gear strip starts out short while its products load. Wait for the real layout
  // and for the bike itself to reach the viewport before asking for the viewer.
  const near = useNear(photo, "0px");
  const wanted = near && !!name && !still && !savesData();
  const [scene, setScene] = useState<typeof import("./model-scene")>();
  const [loaded, setLoaded] = useState(false);
  const [failed, setFailed] = useState(false);
  const progress = useRef(0);
  const [active, setActive] = useState(0);
  const summary: Record<string, string> = vi
    ? { Frame: "Khung nhôm Specialized A1", Gears: "Bộ đề MicroSHIFT 8 tốc độ", Brakes: "Phanh đĩa thủy lực", Tyres: "Lốp Pathfinder Sport 700 × 42 mm" }
    : { Frame: "Specialized A1 aluminium", Gears: "8-speed MicroSHIFT", Brakes: "Hydraulic disc brakes", Tyres: "Pathfinder Sport tyres, 700 × 42 mm" };
  const facts = bikeParts.filter(({ label }) => parts.includes(label.en)).flatMap(({ label, value }) => {
    const text = bike && value(bike.specs, locale);
    return text ? [{ label: label[locale], text: slug === "specialized-sirrus-x-2-0" ? summary[label.en] : text }] : [];
  });

  useEffect(() => {
    if (!wanted) return;
    let current = true;
    const release = claimStage(() => setScene(undefined));
    askForModel(modelPath(slug));
    void import("./model-scene").then((loaded) => { if (current) setScene(loaded); }, () => { if (current) setFailed(true); });
    return () => { current = false; release(); setScene(undefined); setLoaded(false); };
  }, [wanted, slug]);

  // It starts as the photo stands, looks a little from above on the first quarter of the way, and goes once around.
  const [, , distance] = models[slug].split(" ");
  const orbit = () => `${progress.current * 360}deg ${90 - 12 * Math.min(1, progress.current * 4)}deg ${distance}`;
  useImperativeHandle(ref, () => ({
    turn(next) {
      progress.current = next;
      viewer.current?.turn(orbit());
      setActive(Math.min(parts.length - 1, Math.floor(next * parts.length)));
    },
  }), []);

  return <section className="turntable on-wheel" data-still={still || undefined} aria-labelledby="turntable-heading">
    <div className="turntable-stage">
      <h2 id="turntable-heading">{vi ? "Đi một vòng quanh xe." : "Walk around the bike."}</h2>
      <div className="turntable-bike" ref={photo} data-live={(loaded && !failed) || undefined}>
        <ProductPhoto slug={slug} name={name} locale={locale} loading="lazy" sizes="(max-width: 760px) 96vw, 62vw" />
        {scene && !failed && <scene.ModelScene ref={viewer} src={modelPath(slug)} orbit={orbit()} fov={bikeFieldOfView} decay={120} className="turntable-model"
          onLoad={() => setLoaded(true)} onError={() => setFailed(true)} />}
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
