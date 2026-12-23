import { useEffect, useState } from "react";
import type { RefObject } from "react";

/** How far each bike's camera stands, so that a viewer 1.6 times the photo shows the bike as large as the photo does. */
export const bikeFieldOfView = "24deg";

/**
 * The products with a 3D model, by the cut-out photo that shows the same colour, with the camera
 * position that looks at the model the way the photo does. The files are public/models/<name>.glb.
 */
export const models: Record<string, string> = {
  "specialized-sirrus-x-2-0": "0deg 90deg 3.86m",
  "liv-zorya-long-finger-gloves": "0deg 90deg auto",
  "sahoo-le-saddle-bag": "55deg 58deg auto",
  "giant-path-mips": "42deg 76deg auto",
  "giant-podium-gel-gloves": "0deg 90deg auto",
  "giant-transfer-long-sleeve-jersey": "18deg 90deg auto",
  "giant-recon-hl-900": "40deg 75deg auto",
  "giant-illuminator-light-combo": "30deg 75deg auto",
};

export const modelPath = (name: string) => `/models/${name}.glb`;

/** The visitor asked the browser to save data (Chromium only; the others never say so). */
export const savesData = () => !!(navigator as Navigator & { connection?: { saveData?: boolean } }).connection?.saveData;

/** Whether the element is on the screen or within half a screen of it; undefined until the browser has said. */
export function useNear(element: RefObject<Element | null>) {
  const [near, setNear] = useState<boolean>();
  useEffect(() => {
    if (!element.current) return;
    const observer = new IntersectionObserver((entries) => setNear(entries.at(-1)!.isIntersecting), { rootMargin: "50% 0px" });
    observer.observe(element.current);
    return () => observer.disconnect();
  }, [element]);
  return near;
}

/** Loads the 3D viewer. A model that leaves the page also leaves the memory. */
export async function loadModelViewer() {
  const { ModelViewerElement } = await import("@google/model-viewer");
  ModelViewerElement.modelCacheSize = 0;
}

let closeLast: (() => void) | undefined;

/** One 3D scene at a time: opening one closes the one before it. */
export function claimStage(close: () => void) {
  closeLast?.();
  closeLast = close;
  return () => { if (closeLast === close) closeLast = undefined; };
}
