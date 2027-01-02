import { useEffect, useState } from "react";
import type { RefObject } from "react";
import { preload } from "react-dom";
import type { WebGLRenderer } from "three";

/** How far each bike's camera stands, so that a viewer 1.6 times the photo shows the bike as large as the photo does. */
export const bikeFieldOfView = 24;

/**
 * The products with a 3D model, by the cut-out photo that shows the same colour, with the camera
 * position that looks at the model the way the photo does. The files are public/models/<name>.glb, in metres.
 * "unsized" is a model whose real size nobody published: AR would show it at a wrong size, so it has no AR.
 */
export const models: Record<string, string> = {
  "specialized-sirrus-x-2-0": "0deg 90deg 3.86m",
  "liv-zorya-long-finger-gloves": "0deg 90deg auto unsized",
  "sahoo-le-saddle-bag": "55deg 58deg auto",
  "giant-path-mips": "42deg 76deg auto unsized",
  "giant-podium-gel-gloves": "0deg 90deg auto unsized",
  "giant-transfer-long-sleeve-jersey": "18deg 90deg auto unsized",
  "giant-recon-hl-900": "40deg 75deg auto",
  "giant-illuminator-light-combo": "30deg 75deg auto",
  "brompton-c-line-4-speed": "0deg 90deg 4.02m",
  "giant-talon-20-lite": "0deg 90deg 2.93m",
  "specialized-p-4": "0deg 90deg 3.92m",
  "trek-precaliber-20-7-speed": "0deg 90deg 3.02m",
  "brompton-g-line-8-speed": "0deg 90deg 4.47m",
  "canyon-neuron-5": "0deg 90deg 3.95m",
  "canyon-precede-on-comfort-5": "0deg 90deg 4.38m",
  "giant-escape-disc-2": "0deg 90deg 3.85m",
  "specialized-chisel-comp": "0deg 90deg 4.04m",
  "trek-fx-2-gen-4": "0deg 90deg 3.75m",
  "trek-domane-al-2-gen-4": "0deg 90deg 3.76m",
  "giant-defy-advanced-2": "0deg 90deg 3.94m",
  "brompton-electric-c-line-4-speed": "0deg 90deg 4.02m",
  "brompton-p-line-4-speed": "0deg 90deg 4.05m",
  "brompton-t-line-explore-12-speed": "0deg 90deg 4.03m",
  "giant-talon-1": "0deg 90deg 3.82m",
  "trek-marlin-6-gen-3": "0deg 90deg 3.84m",
  "canyon-grizl-6": "0deg 90deg 3.95m",
  "liv-devote-2": "0deg 90deg 3.59m",
  "specialized-diverge-4-pro-ltd-sram-red-xplr": "0deg 90deg 3.78m",
  "specialized-tarmac-sl9-comp-shimano-105-di2": "0deg 90deg 3.83m",
  "canyon-endurace-cf-6": "0deg 90deg 3.83m",
  "trek-checkpoint-alr-5-gen-3": "0deg 90deg 3.81m",
  "fizik-tempo-argo-r3": "0deg 15deg auto",
  "fizik-tempo-bondcush": "60deg 80deg auto",
  "wahoo-elemnt-bolt-3": "0deg 90deg auto",
  "fizik-kudo-mips": "0deg 80deg auto",
  "giant-recon-tl-100": "60deg 80deg auto",
  "topeak-cagemount": "20deg 80deg auto",
  "bontrager-handlebar-water-bottle-cage-clamp": "0deg 75deg auto",
  "camelbak-podium-620": "0deg 80deg auto",
  "giant-control-mini-road": "0deg 75deg auto",
  "giant-control-tower-1": "0deg 80deg auto",
  "giant-escape-fender-set": "0deg 80deg auto",
  "giant-flex-key-coil-10": "10deg 75deg auto",
  "giant-surelock-flex-combo-8": "0deg 80deg auto",
  "giant-gateway-sidecar": "0deg 80deg auto",
  "giant-tire-lever-set": "0deg 85deg auto",
  "giant-tubeless-tire-installation-tool": "0deg 70deg auto",
  "giant-ultra-light-pedals": "60deg 65deg auto",
  "maxxis-ikon-29x2-20": "30deg 75deg auto",
  "maxxis-pursuer-700x28c": "30deg 75deg auto",
  "sahoo-12-in-1-multi-tool": "0deg 80deg auto",
  "sram-xx-sl-eagle-transmission-chain": "0deg 70deg auto",
  "wahoo-rpm-cadence-sensor": "0deg 85deg auto",
  "giant-race-day-socks": "0deg 85deg auto",
  "jett-alloy-rear-kickstand": "8deg 90deg 1.32m unsized",
  "jett-rear-40mm-2-bolt-kickstand": "8deg 90deg 1.14m",
  "jett-gear-cable": "0deg 90deg auto unsized",
  "jett-road-brake-cable": "0deg 90deg auto unsized",
  "muc-off-wet-weather-lube-50ml": "0deg 90deg 0.39m unsized",
};

export const modelPath = (name: string) => `/models/${name}.glb`;

type Asked = { file: Promise<ArrayBuffer | undefined>; heard?: () => void; stop: AbortController };
const asked = new Map<string, Asked>();

/** Reads the file as it arrives, so that whoever waits for it hears that it still moves. */
function download(src: string) {
  const stop = new AbortController();
  const read = async () => {
    const response = await fetch(src, { signal: stop.signal });
    if (!response.ok || !response.body) return undefined;
    const reader = response.body.getReader();
    const parts: Uint8Array<ArrayBuffer>[] = [];
    for (let part = await reader.read(); !part.done; part = await reader.read()) {
      parts.push(part.value);
      one.heard?.();
    }
    return new Blob(parts).arrayBuffer();
  };
  const one: Asked = { stop, file: read().catch(() => undefined) };
  return one;
}

/** Asks for a model beside the 3D code: otherwise the code, the model and its decoder wait for each other. Our own models need the decoder. */
export function askForModel(src: string) {
  // Not a preload, which Safari would load a second time for the viewer (WebKit bug 213683).
  if (!asked.has(src)) asked.set(src, download(src));
  // shortcut: three reads the decoder itself, so Safari loads it twice on the first visit; hand it over too if it grows.
  if (src.startsWith("/models/")) for (const path of ["/draco/draco_wasm_wrapper.js", "/draco/draco_decoder.wasm"])
    preload(path, { as: "fetch", crossOrigin: "anonymous" });
}

/** The file that askForModel asked for, once; undefined when nobody asked or it did not arrive. The signal ends the download. */
export async function askedModel(src: string, heard: () => void, signal: AbortSignal) {
  const one = asked.get(src);
  if (!one) return undefined;
  asked.delete(src);
  one.heard = heard;
  signal.addEventListener("abort", () => one.stop.abort(), { once: true });
  return one.file;
}

/** The visitor asked the browser to save data (Chromium only; the others never say so). */
export const savesData = () => !!(navigator as Navigator & { connection?: { saveData?: boolean } }).connection?.saveData;

/** Whether the element is on the screen or within half a screen of it; undefined until the browser has said. */
export function useNear(element: RefObject<Element | null>, rootMargin = "50% 0px") {
  const [near, setNear] = useState<boolean>();
  useEffect(() => {
    if (!element.current) return;
    const observer = new IntersectionObserver((entries) => setNear(entries.at(-1)!.isIntersecting), { rootMargin });
    observer.observe(element.current);
    return () => observer.disconnect();
  }, [element, rootMargin]);
  return near;
}

/** The words for the side the camera looks from, its angles in radians. Our bikes face the right of their photo, other bikes face the camera. */
export function sideInView(theta: number, phi: number, vi: boolean, ownBike: boolean) {
  const quarter = Math.round(theta / (Math.PI / 2));
  const side = (vi ? ["phía trước", "bên phải", "phía sau", "bên trái"] : ["front", "right", "back", "left"]).at((ownBike ? 1 - quarter : quarter) % 4);
  const height = phi < Math.PI / 3 ? (vi ? ", từ trên xuống" : ", from above") : phi > Math.PI * 2 / 3 ? (vi ? ", từ dưới lên" : ", from below") : "";
  return (vi ? `Nhìn từ ${side}` : `View from the ${side}`) + height;
}

/** The work, or an error once nothing was heard of it for half a minute: a connection can hang, and a decoder cut off on its way never answers. */
export function unlessQuiet<T>(work: (heard: () => void) => Promise<T>) {
  return new Promise<T>((resolve, reject) => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    const heard = () => {
      clearTimeout(timer);
      timer = setTimeout(() => reject(new Error("the 3D files do not arrive")), 30_000);
    };
    heard();
    void work(heard).then(resolve, reject).finally(() => clearTimeout(timer));
  });
}

/**
 * Gives the memory of a drawing back. Losing the context waits for all drawing under way, seconds without a graphics card,
 * and the next page would wait with it, so the context stays until that drawing is done.
 */
export function loseWhenDrawn(gl: WebGLRenderer, lose = () => gl.forceContextLoss()) {
  const context = gl.getContext() as WebGL2RenderingContext;
  const drawn = context.fenceSync(context.SYNC_GPU_COMMANDS_COMPLETE, 0);
  context.flush();
  const check = () => {
    if (drawn && context.getSyncParameter(drawn, context.SYNC_STATUS) === context.UNSIGNALED) setTimeout(check, 50);
    else lose();
  };
  check();
}

/** Loads the 3D viewer, and its AR part only for a model in its real size and where the browser can show AR. */
export async function loadModelScene(sized: boolean) {
  const [{ ModelScene }, ar] = await unlessQuiet(() => Promise.all([
    import("./model-scene"),
    !sized ? undefined : navigator.xr?.isSessionSupported("immersive-ar").then((can) => can ? import("./ar") : undefined).catch(() => undefined),
  ]));
  return { ModelScene, ar };
}

let closeLast: (() => void) | undefined;

/** One 3D scene at a time: opening one closes the one before it. */
export function claimStage(close: () => void) {
  closeLast?.();
  closeLast = close;
  return () => { if (closeLast === close) closeLast = undefined; };
}
