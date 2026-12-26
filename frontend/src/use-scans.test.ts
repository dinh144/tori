import { expect, test, vi } from "vitest";
import { useScans } from "./use-scans";

// The tests have no page: the hook runs once, on a bare event target.
vi.mock("react", () => ({ useRef: (current: unknown) => ({ current }), useEffect: (run: () => void) => run() }));

class Field extends EventTarget {
  #value = "";
  get value() { return this.#value; }
  set value(text) { this.#value = text; }
}
vi.stubGlobal("HTMLInputElement", Field);
vi.stubGlobal("HTMLSelectElement", class {});

/** Types into one field; each part is its text and the ms before each of its keys, or before its first key and the others. */
function type(...parts: [text: string, first: number, others?: number][]) {
  const page = new EventTarget();
  vi.stubGlobal("window", page);
  const codes: string[] = [];
  useScans((code) => codes.push(code));
  const field = new Field();
  let now = 1000;
  let submitted = false;
  for (const [text, first, others = first] of parts) [...text].forEach((letter, index) => {
    now += index ? others : first;
    const key = letter === "\n" ? "Enter" : letter;
    const event = new Event("keydown", { cancelable: true });
    for (const [name, value] of Object.entries({ key, timeStamp: now, target: field })) Object.defineProperty(event, name, { value });
    page.dispatchEvent(event);
    if (key !== "Enter") field.value += letter;
    else if (!event.defaultPrevented) submitted = true;
  });
  return { codes, left: field.value, submitted };
}

test("a scan right after a name typed by hand is the code alone, and the name stays", () => {
  for (const wait of [50, 200, 499, 900]) {
    expect(type(["Nguyen Van An Binh", 120], ["4006381333931\n", wait, 5])).toEqual({ codes: ["4006381333931"], left: "Nguyen Van An Binh", submitted: false });
  }
});

test("a scanner that stops for a moment inside a code gives the whole code", () => {
  expect(type(["tori-", 5], ["wahoo-1\n", 120, 5])).toEqual({ codes: ["tori-wahoo-1"], left: "", submitted: false });
  expect(type(["9638", 5], ["5074\n", 120, 5])).toEqual({ codes: ["96385074"], left: "", submitted: false });
});

test("a name typed by hand is no scan", () => {
  expect(type(["Nguyen Van An\n", 120])).toEqual({ codes: [], left: "Nguyen Van An", submitted: true });
});

test("a scanner that stops after its first or second key gives the whole code", () => {
  for (const wait of [50, 120, 499]) {
    expect(type(["4", 5], ["006381333931\n", wait, 5])).toEqual({ codes: ["4006381333931"], left: "", submitted: false });
    expect(type(["40", 5], ["06381333931\n", wait, 5])).toEqual({ codes: ["4006381333931"], left: "", submitted: false });
  }
  // Long after a word typed by hand too.
  expect(type(["Nguyen Van An", 120], ["4", 900], ["006381333931\n", 120, 5])).toEqual({ codes: ["4006381333931"], left: "Nguyen Van An", submitted: false });
});
