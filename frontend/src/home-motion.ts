import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import Lenis from "lenis";

export type HomeMotion = { stop: () => void };

type Stage = {
  turnGear: (degrees: number) => void;
  /** The wheel sizes came into view: show them one after another. */
  rollSizes: () => void;
  /** Walk around the bike in 3D; 1 is one full round. */
  walk: (progress: number) => void;
};

export function startHomeMotion(home: HTMLElement, stage: Stage): HomeMotion {
  gsap.registerPlugin(ScrollTrigger);
  const lenis = new Lenis({
    lerp: .11,
    autoRaf: false,
    // Sheets and the phone menu open next to #root and scroll by themselves.
    prevent: (node) => node.parentElement === document.body && node.id !== "root",
  });
  const tick = (seconds: number) => lenis.raf(seconds * 1000);
  lenis.on("scroll", ScrollTrigger.update);
  gsap.ticker.add(tick);
  gsap.ticker.lagSmoothing(0);

  const context = gsap.context((self) => {
    const find = (selector: string) => self.selector!(selector) as Element[];
    if (find(".turntable").length) ScrollTrigger.create({
      trigger: ".turntable", start: "top top", end: "bottom bottom", onUpdate: ({ progress }) => stage.walk(progress),
    });
    ScrollTrigger.create({
      trigger: ".orbit", start: "top bottom", end: "bottom top",
      onUpdate: ({ progress }) => stage.turnGear(-34 + progress * 90),
    });
    if (find(".scale").length) ScrollTrigger.create({ trigger: ".scale", start: "top 72%", once: true, onEnter: stage.rollSizes });
    gsap.fromTo(".porthole img", { rotation: -10, scale: 1.12 }, {
      rotation: 0, scale: 1, ease: "none", scrollTrigger: { trigger: ".porthole", start: "top bottom", end: "bottom 60%", scrub: .6 },
    });
    for (const wheel of find(".twin-wheel")) gsap.fromTo(wheel, { rotation: -200, svgOrigin: wheel.getAttribute("data-axle")! }, {
      rotation: 0, ease: "none", scrollTrigger: { trigger: ".twin", start: "top bottom", end: "bottom bottom", scrub: .6 },
    });
    for (const line of find(".twin-line") as SVGGeometryElement[]) {
      const length = line.getTotalLength();
      gsap.fromTo(line, { strokeDasharray: length, strokeDashoffset: length }, {
        strokeDashoffset: 0, ease: "none", scrollTrigger: { trigger: ".twin-bike", start: "top 85%", end: "bottom 98%", scrub: .6 },
      });
    }
  }, home);
  // Text can change the height of the page after it was measured.
  const resized = new ResizeObserver(() => ScrollTrigger.refresh());
  resized.observe(home);

  return {
    stop() {
      resized.disconnect();
      context.revert();
      gsap.ticker.remove(tick);
      lenis.destroy();
    },
  };
}
