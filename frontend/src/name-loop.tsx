// After React Bits LogoLoop (https://reactbits.dev), rewritten as a CSS loop of names; see THIRD_PARTY.md.
import { useEffect, useRef, useState, type CSSProperties } from "react";
import { findBrandLogo } from "./brand-logos";

/** A strip of names that runs sideways. It eases to a stop on the button or under the pointer; reduced motion keeps it still. */
export function NameLoop({ names, label, pause, play }: { names: string[]; label: string; pause: string; play: string }) {
  const [paused, setPaused] = useState(false);
  const [hovered, setHovered] = useState(false);
  const track = useRef<HTMLDivElement>(null);
  const still = paused || hovered;
  useEffect(() => {
    const loop = track.current?.getAnimations()[0];
    if (!loop) return;
    const target = still ? 0 : 1;
    let frame = 0;
    let last = performance.now();
    const ease = (time: number) => {
      const next = loop.playbackRate + (target - loop.playbackRate) * (1 - Math.exp(-Math.max(0, time - last) / 250));
      last = time;
      loop.playbackRate = Math.abs(target - next) < .01 ? target : next;
      if (loop.playbackRate !== target) frame = requestAnimationFrame(ease);
    };
    frame = requestAnimationFrame(ease);
    return () => cancelAnimationFrame(frame);
  }, [still]);
  return <div className="name-loop" style={{ "--seconds": `${names.length * 2.5}s` } as CSSProperties}>
    <div className="name-loop-window" onPointerEnter={() => setHovered(true)} onPointerLeave={() => setHovered(false)}>
      <div ref={track}>
        {/* The second list only fills the gap while the first scrolls out. */}
        {[false, true].map((copy) => <ul key={String(copy)} aria-label={copy ? undefined : label} aria-hidden={copy || undefined}>
          {names.map((name) => {
            const logo = findBrandLogo(name);
            return <li key={name}>{logo ? <img src={`/brands/${logo[0]}`} width={logo[1]} height={logo[2]} alt={name} loading="lazy" /> : name}</li>;
          })}
        </ul>)}
      </div>
    </div>
    <button type="button" onClick={() => setPaused(!paused)}>{paused ? play : pause}</button>
  </div>;
}
