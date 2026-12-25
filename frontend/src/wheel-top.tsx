import { useRef, useState } from "react";
import type { CSSProperties, ReactNode } from "react";
import { bikeCutout, cutoutFile, cutouts } from "./cutouts";
import { useBox } from "./home";
import { standOn, useRoll } from "./product-stage";
import { Tyre } from "./tyre";
import "./shop.css";

export type WheelItem = { key: string; cutout: string; label?: string; pressed?: boolean; choose?: () => void };

/** The top of a shop page: products standing on the wheel, and the page's title inside it. Items with `choose` are buttons. */
export function WheelTop({ items, label, children }: { items: WheelItem[]; label?: string; children: ReactNode }) {
  const top = useRef<HTMLElement>(null);
  const { width } = useBox(top);
  const [focused, setFocused] = useState<string>();
  const phone = width <= 760;
  const buttons = items.some(({ choose }) => choose);
  const shown = items.filter(({ cutout }) => cutouts[cutout]);
  const radius = Math.max(phone ? 420 : 640, width * (buttons ? .72 : .8));
  const band = phone ? 54 : 62;
  // A bike takes a whole place on the wheel, anything else half of one.
  const places = shown.map(({ cutout }) => buttons || bikeCutout(cutout) ? 1 : .55);
  const total = places.reduce((sum, place) => sum + place, 0);
  // On a very wide screen the products stay together, or the outer names would sink below the edge.
  const size = buttons && phone ? 128 : Math.min(phone ? 190 : 300, Math.min(width, 1440) * (buttons ? .97 : .84) / Math.max(1, total));
  const crest = Math.max(phone ? 118 : 150, Math.min(size, phone ? 190 : 300) * .68 + 14);
  const degrees = (length: number) => length / (radius + size * .25) * 180 / Math.PI;
  const angles = places.map((place, index) => degrees(size * 1.04 * (places.slice(0, index).reduce((sum, each) => sum + each, 0) + place / 2 - total / 2)));
  // Too many for the screen: the wheel turns the chosen one to the top, or the one the keyboard is on.
  const wide = total * size > width;
  const turn = wide ? -(angles[shown.findIndex(({ key }) => key === focused)] ?? angles[shown.findIndex(({ pressed }) => pressed)] ?? angles[Math.floor(shown.length / 2)] ?? 0) : 0;
  const tyre = useRoll(turn);

  function stand(cutout: string): CSSProperties {
    const bike = bikeCutout(cutout);
    if (bike) return standOn(bike, size * (bike.h / bike.w > .7 ? .8 : .97), radius);
    const { w, h } = cutouts[cutout];
    const height = Math.min(size * (buttons ? .56 : .42), size * (buttons ? .7 : .5) * h / w);
    return { height, width: height * w / h, left: `calc(50% - ${height * w / h / 2}px)`, bottom: 6 };
  }

  return <header className="wheel-top" ref={top} style={{ "--crest": `${crest}px`, "--band": `${band}px` } as CSSProperties}>
    <Tyre ref={tyre} className="product-tyre" radius={radius} crest={crest} band={band} spokes />
    {!!width && <div className="wheel-items" role={buttons ? "group" : undefined} aria-label={buttons ? label : undefined}
      style={{ height: crest, transform: `rotate(${turn}deg)`, transformOrigin: `50% ${crest + radius}px` }}>
      {shown.map(({ key, cutout, label: name, pressed, choose }, index) => {
        const style = stand(cutout);
        // The wheel is decoration: the photos of the list go first.
        const photo = <img {...bikeCutout(cutout) ? { src: cutoutFile(cutout, 600), srcSet: `${cutoutFile(cutout, 280)} 280w, ${cutoutFile(cutout, 440)} 440w, ${cutoutFile(cutout, 600)} 600w`, sizes: `${Math.round(Number(style.width))}px` } : { src: cutoutFile(cutout) }}
          alt="" fetchPriority="low" style={choose ? { ...style, bottom: Number(style.bottom) + band } : style} />;
        return <div key={key} style={{ transform: `rotate(${angles[index]}deg)`, transformOrigin: `50% ${crest + radius}px` }}>
          {choose ? <button type="button" aria-pressed={pressed} onClick={choose}
            onFocus={(event) => { if (event.currentTarget.matches(":focus-visible")) setFocused(key); }} onBlur={() => setFocused(undefined)} style={{ width: size, left: `calc(50% - ${size / 2}px)`, bottom: -band, height: size * .62 + band }}>
            {photo}<span>{name}</span>
          </button> : photo}
        </div>;
      })}
    </div>}
    <div className="wheel-text on-wheel">{children}</div>
  </header>;
}
