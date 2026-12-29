import { useEffect, useId, useState } from "react";
import type { BikeDetail, Locale } from "./api";
import { Button } from "./components/ui/button";
import { cutoutFile } from "./cutouts";
import { modelPath } from "./live-model";
import { compareAngles, comparePitchRange, initialOrbit, useSharedOrbit } from "./use-shared-orbit";

export const comparePair = [
  {
    slug: "giant-escape-disc-2",
    notes: [
      { vi: "Lốp 38 mm, theo hãng có lớp chống đâm thủng.", en: "38 mm tires, listed with puncture protection." },
      { vi: "Hai đĩa trước 30/46 răng, líp 11–36.", en: "Two front chainrings (30/46T), with an 11–36 cassette." },
    ],
    source: "Giant Việt Nam",
    url: "https://giant.vn/shop/xe-dap-duong-pho-touring-giant-escape-2-disc-phanh-dia-banh-700c-2025/",
  },
  {
    slug: "trek-fx-2-gen-4",
    notes: [
      { vi: "Lốp 35 mm, hẹp hơn 3 mm theo thông số.", en: "35 mm tires, 3 mm narrower on paper." },
      { vi: "Một đĩa trước 40 răng, líp 11–46.", en: "One 40T front chainring, with an 11–46 cassette." },
    ],
    source: "Ride Plus",
    url: "https://rideplus.vn/products/xe-dap-the-thao-thanh-pho-trek-fx2-gen4",
  },
];

export const comparePairSearch = `?${new URLSearchParams(comparePair.map(({ slug }) => ["bike", slug]))}`;

export function CompareThree({ bikes, locale }: { bikes: BikeDetail[]; locale: Locale }) {
  const vi = locale === "vi";
  const heading = useId();
  const hint = useId();
  const [active, setActive] = useState(false);
  const [failed, setFailed] = useState(false);
  const [drawn, setDrawn] = useState<string[]>([]);
  const [Scene, setScene] = useState<typeof import("./model-scene").ModelScene>();
  const ready = active && !failed && drawn.length === bikes.length;
  const { scenes, preset, choose, reset, events } = useSharedOrbit(ready);

  useEffect(() => {
    if (!active || Scene) return;
    let current = true;
    void import("./model-scene").then(({ ModelScene }) => {
      if (current) setScene(() => ModelScene);
    }, () => { if (current) showPhotos(); });
    return () => { current = false; };
  }, [active, Scene]);

  function toggle() {
    setActive(!active);
    setFailed(false);
    setDrawn([]);
    reset();
  }

  function showPhotos() {
    setActive(false);
    setFailed(true);
  }

  return <section className="compare-three" aria-labelledby={heading}>
    <header className="compare-three-heading">
      <div>
        <h2 id={heading}>{vi ? "Hai xe, cùng góc nhìn" : "Two bikes, one angle"}</h2>
        <p>{vi ? "Mỗi mẫu 3D được căn riêng, không dùng để so kích thước thực." : "The models are framed independently and aren’t shown to scale."}</p>
      </div>
      <Button onClick={toggle} aria-pressed={active && !failed}>{vi ? "Góc nhìn 3D" : "3D view"}</Button>
    </header>
    <div className="compare-three-controls">
      {ready && <>
        <div className="compare-three-presets" role="group" aria-label={vi ? "Góc nhìn chung" : "Shared viewing angle"}>
          {compareAngles.map((option) => <Button key={option.en} variant="outline" aria-pressed={preset === option.view} onClick={() => choose(option.view)}>{option[locale]}</Button>)}
        </div>
        <p id={hint}>{vi ? "Kéo một trong hai xe hoặc dùng phím mũi tên để xoay cả hai." : "Drag either bike or use the arrow keys to turn both."}</p>
      </>}
      <p role="status">{failed ? (vi ? "Không tải được 3D. Bạn vẫn có thể xem ảnh và bảng thông số." : "3D could not load. You can still use the photos and spec table.")
        : active && !ready ? (vi ? "Đang tải hai mẫu 3D…" : "Loading both 3D models…") : null}</p>
    </div>
    <div className="compare-three-grid">
      {bikes.map(({ slug, name }) => {
        const { notes, source, url } = comparePair.find((entry) => entry.slug === slug)!;
        return <article key={slug}>
          <div className="compare-three-stage" data-ready={ready || undefined}
            {...ready && { ...events, role: "group", tabIndex: 0, "aria-label": name, "aria-describedby": hint }}>
            <img src={cutoutFile(slug, 440)} alt={name} hidden={ready} />
            {active && !failed && Scene && <Scene src={modelPath(slug)} orbit={initialOrbit} decay={0} fill={.9} pitchRange={comparePitchRange} asked
              ref={(scene) => { if (scene) scenes.current.set(slug, scene); else scenes.current.delete(slug); }}
              className="compare-three-model" onLoad={() => setDrawn((previous) => previous.includes(slug) ? previous : [...previous, slug])}
              onError={showPhotos} />}
          </div>
          <div className="compare-three-note">
            <h3>{name}</h3>
            <ul>{notes.map((note) => <li key={note.en}>{note[locale]}</li>)}</ul>
            <div className="compare-three-source">
              <a className="link" href={url}>{source}</a>
              <time dateTime="2026-12-15">{vi ? "15/12/2026" : "Dec 15, 2026"}</time>
            </div>
          </div>
        </article>;
      })}
    </div>
  </section>;
}
