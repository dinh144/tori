// After React Bits CountUp (https://reactbits.dev), rewritten on requestAnimationFrame; see THIRD_PARTY.md.
import { useEffect, useRef } from "react";

/** Counts from zero to a number the first time it is on screen. Screen readers only ever get the number. */
export function CountUp({ to }: { to: number }) {
  const shown = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    const element = shown.current;
    if (!element || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    let frame = 0;
    const observer = new IntersectionObserver((entries) => {
      if (!entries.some((entry) => entry.isIntersecting)) return;
      observer.disconnect();
      // Digits of one width while they change, the font's own spacing once they rest.
      element.style.fontVariantNumeric = "tabular-nums";
      const start = performance.now();
      const step = (time: number) => {
        const left = 1 - Math.min(1, Math.max(0, time - start) / 1200);
        element.textContent = String(Math.round(to * (1 - left ** 3)));
        if (left) frame = requestAnimationFrame(step);
        else element.style.fontVariantNumeric = "";
      };
      step(start);
    });
    observer.observe(element);
    return () => { observer.disconnect(); cancelAnimationFrame(frame); element.textContent = String(to); element.style.fontVariantNumeric = ""; };
  }, [to]);
  return <><span aria-hidden="true" ref={shown}>{to}</span><span className="sr-only">{to}</span></>;
}
