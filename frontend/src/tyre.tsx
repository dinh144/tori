import { useImperativeHandle, useLayoutEffect, useRef, type Ref } from "react";

export type TyreHandle = { turn: (degrees: number) => void };

const knob = 13;

/**
 * The knobbly tyre with a citrus line, drawn on a canvas that fills its own CSS box.
 * With `radius` it is one arc of a big wheel: the tyre's top sits `crest` px below the box top, centred.
 * Without it the whole wheel is fitted into the box as an open ring.
 */
export function Tyre({ radius, crest = 0, band = 62, spokes = false, className, ref }: {
  radius?: number; crest?: number; band?: number; spokes?: boolean; className?: string; ref?: Ref<TyreHandle>;
}) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const angle = useRef(0);
  const redraw = useRef(() => {});

  useImperativeHandle(ref, () => ({
    turn(degrees) {
      angle.current = degrees;
      redraw.current();
    },
  }), []);

  useLayoutEffect(() => {
    const element = canvas.current;
    const context = element?.getContext("2d");
    if (!element || !context) return;
    let width = 0;
    let height = 0;
    let wheel = "";
    let rim = "";

    function draw() {
      if (!element || !context || !width || !height) return;
      const open = radius === undefined;
      const r = radius ?? Math.min(width, height) / 2 - 8;
      if (r <= band) return; // the box has no room yet, as before the styles have loaded
      const turned = angle.current * Math.PI / 180;
      const reach = open ? Math.PI : Math.asin(Math.min(1, width / 2 / r)) + .06;
      // An open ring needs a whole number of knobs, or the first and the last one overlap.
      const gap = open ? 2 * Math.PI / (2 * Math.round(Math.PI * r / knob)) : knob / r;
      const fan = (step: number, each: (index: number) => void) => {
        for (let index = Math.ceil((-reach - turned) / step); index * step + turned < reach; index++) {
          context.save();
          context.rotate(index * step + turned);
          each(index);
          context.restore();
        }
      };
      context.clearRect(0, 0, width, height);
      context.save();
      context.translate(width / 2, open ? height / 2 : crest + r);
      context.fillStyle = wheel;
      context.beginPath();
      context.arc(0, 0, r, 0, 2 * Math.PI);
      if (open) context.arc(0, 0, r - band, 0, 2 * Math.PI, true);
      context.fill();
      fan(gap, (index) => context.fillRect(-4.2, -r - (index % 2 ? 7 : 5.5), 8.4, 12));
      context.strokeStyle = rim;
      context.lineWidth = 2.5;
      context.beginPath();
      context.arc(0, 0, r - band, 0, 2 * Math.PI);
      context.stroke();
      if (spokes) {
        context.strokeStyle = "#ffffff1c";
        context.lineWidth = 1.5;
        fan(.085, (index) => {
          context.beginPath();
          context.moveTo(0, -r + band + 2);
          context.lineTo((index % 2 ? 1 : -1) * r * .1, -r + band + height * .6);
          context.stroke();
        });
      }
      context.restore();
    }

    function colours() {
      const style = getComputedStyle(document.documentElement);
      wheel = style.getPropertyValue("--wheel").trim();
      rim = style.getPropertyValue("--rim").trim();
      draw();
    }

    function fit() {
      if (!element || !context) return;
      width = element.clientWidth;
      height = element.clientHeight;
      const density = Math.min(devicePixelRatio, 2);
      element.width = width * density;
      element.height = height * density;
      context.setTransform(density, 0, 0, density, 0, 0);
      draw();
    }

    redraw.current = draw;
    colours();
    const size = new ResizeObserver(fit);
    size.observe(element);
    fit();
    const theme = new MutationObserver(colours);
    theme.observe(document.documentElement, { attributeFilter: ["data-theme"] });
    return () => {
      size.disconnect();
      theme.disconnect();
      redraw.current = () => {};
    };
  }, [radius, crest, band, spokes]);

  return <canvas ref={canvas} className={className} aria-hidden="true" />;
}
