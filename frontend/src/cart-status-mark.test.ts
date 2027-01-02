import { expect, it, vi } from "vitest";
import { playCartStatusMark } from "./cart-status-mark";

it("leaves the completed check still under reduced motion", () => {
  const animate = vi.fn();
  const observe = vi.fn();
  vi.stubGlobal("matchMedia", (query: string) => ({ matches: query === "(prefers-reduced-motion: reduce)" }));
  vi.stubGlobal("IntersectionObserver", observe);
  try {
    expect(playCartStatusMark({ animate } as unknown as SVGSVGElement)).toBeUndefined();
    expect(observe).not.toHaveBeenCalled();
    expect(animate).not.toHaveBeenCalled();
  } finally {
    vi.unstubAllGlobals();
  }
});
