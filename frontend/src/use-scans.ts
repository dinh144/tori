import { useEffect, useRef } from "react";

// shortcut: a scanner is told from a hand by its speed, so a very slow one types into the focused field; make this a setting then.
const gap = 50;
// A scanner may stop for a moment inside a code (radio, busy computer): then only a pause this long begins a new one.
const pause = 500;
// Shorter codes are read only in the search field.
const shortest = 6;
// shortcut: a scanner may also stop after its first or second key, so one or two letters typed by hand right before a scan are read with it; tell them apart by the check digit if that happens.
const start = 2;

/** Hands every scanned code to `read`, wherever the focus is, and takes back what the scanner typed into a field. */
export function useScans(read?: (code: string) => void) {
  const latest = useRef(read);
  useEffect(() => { latest.current = read; });
  useEffect(() => {
    let code = "";
    let quick = 0;
    let last = 0;
    // The code began after a rest, not behind a word typed by hand.
    let fresh = true;
    let field: EventTarget | null = null;
    let before = "";
    // Most keys came faster than a hand can type.
    const machine = () => quick * 2 > code.length;
    const key = (event: KeyboardEvent) => {
      if (!latest.current || event.key === "Shift") return;
      const since = event.timeStamp - last;
      last = event.timeStamp;
      if (event.key.length === 1 && !event.ctrlKey && !event.metaKey && !event.altKey) {
        // A scan may follow a word typed by hand at once: that word is no part of the code.
        if (!code || since >= pause || since >= gap && !machine() && !(fresh && code.length <= start)) {
          fresh = !code || since >= pause;
          code = "";
          quick = 0;
          field = event.target;
          before = field instanceof HTMLInputElement || field instanceof HTMLSelectElement ? field.value : "";
        } else if (since < gap && !event.repeat) quick++;
        code += event.key;
        return;
      }
      const scanned = event.key === "Enter" && since < pause && code.length >= shortest && machine() ? code : "";
      code = "";
      if (!scanned) return;
      // Neither a submit nor a press of the focused button.
      event.preventDefault();
      event.stopPropagation();
      if ((field instanceof HTMLInputElement || field instanceof HTMLSelectElement) && field.value !== before) {
        // React hears of a value only through the setter of the element's class and an event.
        Object.getOwnPropertyDescriptor(Object.getPrototypeOf(field), "value")!.set!.call(field, before);
        field.dispatchEvent(new Event(field instanceof HTMLSelectElement ? "change" : "input", { bubbles: true }));
      }
      latest.current(scanned);
    };
    window.addEventListener("keydown", key, true);
    return () => window.removeEventListener("keydown", key, true);
  }, []);
}
