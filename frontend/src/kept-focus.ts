import { useEffect } from "react";

const dialogs = "dialog, [role=dialog], [role=alertdialog]";
const parts = `section, article, form, main, ${dialogs}`;

/** The browser drops the keyboard focus when the focused control goes away or is locked during a request.
 * This gives it back: to the control once it is usable again, or else to the nearest part of the page that held it. */
export function useKeptFocus() {
  useEffect(() => {
    // The focused control and everything around it, from the inside out.
    let places: Element[] = [];
    // The same for what had the focus before a dialog opened; the dialog itself is no part of the page.
    let page: Element[] = [];
    let timer = 0;
    const remember = ({ target }: FocusEvent) => {
      const around: Element[] = [];
      for (let element = target as Element | null; element; element = element.parentElement) around.push(element);
      const inDialog = around.some((element) => element.matches(dialogs));
      if (!inDialog) page = around;
      places = inDialog ? [...around, ...page] : around;
    };
    // A press on an empty spot takes the focus away on purpose.
    // In a modal window it may close the window, which gives the focus back to the page.
    const forget = ({ target }: PointerEvent) => { places = (target as Element).closest("dialog:modal") ? page : []; };
    const restore = () => {
      timer = 0;
      if (document.activeElement !== document.body) return;
      const place = places.find((element) => element.getClientRects().length && (element === places[0] || element === page[0] || element.matches(parts)));
      // A locked control gets it back when it is unlocked, which is another change.
      if (!(place instanceof HTMLElement) || place.matches(":disabled")) return;
      if (place !== places[0] && place !== page[0] && !place.hasAttribute("tabindex")) place.tabIndex = -1;
      place.focus({ preventScroll: true });
    };
    // Later than the page's own moves and those of a closing dialog, which know a better place.
    const watch = new MutationObserver(() => { if (!timer && places.length && document.activeElement === document.body) timer = window.setTimeout(restore, 100); });
    watch.observe(document.body, { childList: true, subtree: true, attributeFilter: ["disabled"] });
    document.addEventListener("focusin", remember);
    document.addEventListener("pointerdown", forget, true);
    return () => {
      watch.disconnect();
      window.clearTimeout(timer);
      document.removeEventListener("focusin", remember);
      document.removeEventListener("pointerdown", forget, true);
    };
  }, []);
}
