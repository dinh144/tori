import { useEffect, useRef, useState } from "react";
import type { Locale } from "./api";
import { BirdMark } from "./bird-mark";

const mediaQuery = "(pointer: fine) and (hover: hover) and (prefers-reduced-motion: no-preference)";

export function PointerControl({ locale }: { locale: Locale }) {
  const layer = useRef<HTMLDivElement>(null);
  const [on, setOn] = useState(() => localStorage.getItem("tori-pointer") !== "off");
  const enabled = useRef(on);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    localStorage.setItem("tori-pointer", on ? "on" : "off");
  }, [on]);

  useEffect(() => {
    let dispose: (() => void) | undefined;
    let cancelled = false;
    const frame = requestAnimationFrame(() => {
      const timerLayer = layer.current;
      if (!timerLayer) return;
      void import("./bird-motion").then(({ installBird }) => {
        if (cancelled) return;
        dispose = installBird(timerLayer, matchMedia(mediaQuery), () => enabled.current, setReady);
      }).catch(() => setReady(false));
    });
    return () => {
      cancelled = true;
      cancelAnimationFrame(frame);
      dispose?.();
    };
  }, []);

  return <>
    {ready && <button className="bird-toggle" type="button" aria-pressed={on} onClick={() => { enabled.current = !on; setOn(!on); }}>
      {locale === "vi" ? "Con trỏ Tori" : "Tori pointer"}
    </button>}
    <div className="pointer-layer" ref={layer} aria-hidden="true">
      <div className="pointer-dot" />
      <div className="pointer-outline" />
      <div className="pointer-bird"><BirdMark /><span className="pointer-label" /></div>
    </div>
  </>;
}
