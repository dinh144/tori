import { useLayoutEffect, useState, useSyncExternalStore, type RefObject } from "react";

const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");

export function useReducedMotion() {
  return useSyncExternalStore((change) => {
    reducedMotion.addEventListener("change", change);
    return () => reducedMotion.removeEventListener("change", change);
  }, () => reducedMotion.matches);
}

export function useBox(element: RefObject<HTMLElement | null>) {
  const [box, setBox] = useState({ width: 0, height: 0 });
  useLayoutEffect(() => {
    const target = element.current;
    if (!target) return;
    const measure = () => setBox({ width: target.clientWidth, height: target.clientHeight });
    const observer = new ResizeObserver(measure);
    observer.observe(target);
    measure();
    return () => observer.disconnect();
  }, [element]);
  return box;
}
