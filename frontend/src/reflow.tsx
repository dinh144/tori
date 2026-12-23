import { useLayoutEffect, useRef } from "react";
import type { RefObject } from "react";

const roll = "cubic-bezier(.22, .9, .24, 1)"; // --roll in tokens.css
const still = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

/**
 * When the content changes, the children that stay glide from their old place to the new one.
 * With `enter`, new ones rise into place too. Nothing waits for it: every child is at its new place from the first moment.
 */
export function useReflow(list: RefObject<HTMLElement | null>, content: unknown, enter = false) {
  const last = useRef({ width: 0, places: new Map<Element, [number, number]>() });
  useLayoutEffect(() => {
    const { width, places } = last.current;
    const box = list.current;
    const children = [...box?.children ?? []] as HTMLElement[];
    last.current = { width: box?.offsetWidth ?? 0, places: new Map(children.map((child) => [child, [child.offsetLeft, child.offsetTop]])) };
    // After a change of width the old places say nothing.
    if (!places.size || width !== last.current.width || still()) return;
    for (const [child, [x, y]] of last.current.places) {
      const old = places.get(child);
      if (old && (old[0] !== x || old[1] !== y)) child.animate({ translate: [`${old[0] - x}px ${old[1] - y}px`, "0 0"] }, { duration: 420, easing: roll });
      else if (!old && enter) child.animate({ translate: ["0 2.5rem", "0 0"], opacity: [0, 1] }, { duration: 420, easing: roll });
    }
  }, [list, content, enter]);
}

/** A number or price that rolls up into place when it changes. It stays readable all the time. */
export function Tick({ children }: { children: string | number }) {
  const element = useRef<HTMLSpanElement>(null);
  const shown = useRef(children);
  useLayoutEffect(() => {
    if (shown.current === children) return;
    shown.current = children;
    if (!still()) element.current?.animate({ translate: ["0 .55em", "0 -.08em", "0 0"] }, { duration: 320, easing: roll });
  }, [children]);
  return <span className="tick" ref={element}>{children}</span>;
}
