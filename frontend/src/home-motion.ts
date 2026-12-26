import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import Lenis from "lenis";

export type HomeMotion = { ride: (index: number, instant?: boolean) => void; stop: () => void };

type Stage = {
  /** How many bikes are on the wheel. */
  bikes: () => number;
  /** Turn the wheel; 0 puts the first bike on top, 1 the second. */
  turn: (position: number) => void;
  turnGear: (degrees: number) => void;
  /** The wheel sizes came into view: show them one after another. */
  rollSizes: () => void;
  /** Walk around the bike in 3D; 1 is one full round. */
  walk: (progress: number) => void;
};

// Each bike stands still for 14% of the scroll at both ends of its turn.
function held(progress: number) {
  const index = Math.floor(progress);
  const part = gsap.utils.clamp(0, 1, (progress - index - .14) / .72);
  return index + (part < .5 ? 4 * part ** 3 : 1 - (-2 * part + 2) ** 3 / 2);
}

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

  let ride: ScrollTrigger | undefined;
  const context = gsap.context((self) => {
    const find = (selector: string) => self.selector!(selector) as Element[];
    const [film, frame, picture, ring] = [".film", ".film-frame", ".film-window", ".film-ring"].map((name) => find(name)[0] as HTMLElement);
    // The film lies over the wheel. Scrolling closes it into a wheel of its own, which rolls away as the first bike rolls in.
    const whole = () => Math.hypot(frame.clientWidth, frame.clientHeight) / 2;
    const iris = () => ring.offsetWidth / 2 - 48;
    const away = () => frame.clientWidth / 2 + ring.offsetWidth / 2;
    const place = () => {
      const left = 1 - gsap.utils.clamp(0, 1, ((opening.scrollTrigger?.progress ?? 1) - .58) / .42);
      stage.turn(left ? -.95 * left ** 3 : held((ride?.progress ?? 0) * (stage.bikes() - 1)));
    };
    const opening = gsap.timeline({
      defaults: { ease: "none" },
      scrollTrigger: { trigger: film, start: "top top", end: "bottom bottom", scrub: true, invalidateOnRefresh: true, onUpdate: place },
    });
    opening
      .fromTo(picture, { clipPath: () => `circle(${whole()}px at 50% 50%)` }, { clipPath: () => `circle(${iris()}px at 50% 50%)`, duration: .55, ease: "power1.inOut" }, 0)
      .fromTo(ring, { scale: () => whole() / iris(), autoAlpha: 1 }, { scale: 1, duration: .55, ease: "power1.inOut" }, 0)
      .fromTo(ring, { rotation: -70 }, { rotation: 0, duration: .6 }, 0)
      .to(".film-words", { autoAlpha: 0, y: -40, duration: .22 }, 0)
      .to(picture, { "--scrim": 0, duration: .35 }, 0)
      .to(".film-switch", { autoAlpha: 0, duration: .08 }, .62)
      .to([picture, ring], { x: away, duration: .4, ease: "power2.in" }, .6)
      .to(ring, { rotation: () => away() / iris() * 180 / Math.PI, duration: .4, ease: "power2.in" }, .6)
      // The film stops when it is off the screen (src/film.tsx). Safari and Firefox do not see that the closed circle has left; this tells them.
      .set(picture, { display: "none" }, 1);
    ride = ScrollTrigger.create({
      trigger: ".ride", start: () => `top top-=${film.offsetHeight - frame.offsetHeight}`, end: "bottom bottom", onUpdate: place,
    });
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
    ride(index, instant = false) {
      if (!ride) return;
      const target = ride.start + (ride.end - ride.start) * index / Math.max(1, stage.bikes() - 1);
      lenis.scrollTo(target, instant ? { immediate: true, force: true } : { duration: 1.4 });
    },
    stop() {
      resized.disconnect();
      context.revert();
      gsap.ticker.remove(tick);
      lenis.destroy();
    },
  };
}
