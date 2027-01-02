import { afterEach, beforeEach, expect, test, vi } from "vitest";

let stored: string | null;
let reduced: boolean;
let pathname: string;
let windowEvents: EventTarget;
let motionEvents: EventTarget;
let start: ReturnType<typeof vi.fn>;
let resume: ReturnType<typeof vi.fn>;
let profile: Response;
let gain: { value: number; setValueAtTime: () => void; linearRampToValueAtTime: () => void };
let close: ReturnType<typeof vi.fn>;
let sounds: typeof import("./shop-sound");
let dispose: () => void;

function gesture(type = "keydown", properties = {}) {
  const event = new Event(type);
  Object.defineProperties(event, { isTrusted: { value: true } });
  Object.assign(event, properties);
  windowEvents.dispatchEvent(event);
}

beforeEach(async () => {
  vi.resetModules();
  stored = null;
  reduced = false;
  pathname = "/cart";
  windowEvents = new EventTarget();
  motionEvents = new EventTarget();
  start = vi.fn();
  gain = { value: 0, setValueAtTime() {}, linearRampToValueAtTime() {} };
  close = vi.fn(async () => {});
  resume = vi.fn(async () => {});
  profile = new Response(null, { status: 401 });
  vi.stubGlobal("fetch", vi.fn(async () => profile.clone()));
  vi.stubGlobal("window", Object.assign(windowEvents, {
    location: { get pathname() { return pathname; } },
    matchMedia: () => Object.defineProperty(motionEvents, "matches", { configurable: true, get: () => reduced }),
    localStorage: { getItem: () => stored, setItem: (_key: string, value: string) => { stored = value; } },
    AudioContext: class {
      currentTime = 1;
      get state() { return resume.mock.calls.length ? "running" : "suspended"; }
      resume = resume;
      close = close;
      createGain() { return { gain, connect() {}, disconnect() {} }; }
      createOscillator() {
        return { frequency: { setValueAtTime() {}, exponentialRampToValueAtTime() {} }, connect() {}, start, stop() {} };
      }
    },
  }));
  sounds = await import("./shop-sound");
  dispose = sounds.mountShopSound(() => {});
  await waitForProfile();
});

function waitForProfile() {
  return new Promise<void>((resolve) => setTimeout(resolve, 0));
}

afterEach(() => {
  dispose();
  vi.unstubAllGlobals();
});

test("default sound waits for a trusted key press or tap", async () => {
  expect(sounds.shopSoundEnabled()).toBe(true);
  windowEvents.dispatchEvent(new Event("keydown"));
  sounds.playShopSound("bird");
  expect(resume).not.toHaveBeenCalled();
  expect(start).not.toHaveBeenCalled();
  gesture();
  await Promise.resolve();
  sounds.playShopSound("bird");
  expect(start).toHaveBeenCalledTimes(1);

  dispose();
  resume.mockClear();
  dispose = sounds.mountShopSound(() => {});
  await waitForProfile();
  gesture("pointerdown", { pointerType: "touch", button: 0 });
  expect(resume).not.toHaveBeenCalled();
  gesture("pointerup", { pointerType: "touch", button: 0 });
  await Promise.resolve();
  sounds.playShopSound("cart");
  expect(start).toHaveBeenCalledTimes(2);
});

test("reduced motion defaults to silence and an explicit choice survives a fresh page", async () => {
  reduced = true;
  motionEvents.dispatchEvent(new Event("change"));
  gesture();
  sounds.playShopSound("cart");
  expect(sounds.shopSoundEnabled()).toBe(false);
  expect(resume).not.toHaveBeenCalled();

  sounds.setShopSound(true);
  await Promise.resolve();
  sounds.playShopSound("order");
  expect(start).toHaveBeenCalledTimes(1);
  expect(stored).toBe("on");

  dispose();
  vi.resetModules();
  sounds = await import("./shop-sound");
  dispose = sounds.mountShopSound(() => {});
  await waitForProfile();
  expect(sounds.shopSoundEnabled()).toBe(true);
  sounds.setShopSound(false);
  expect(gain.value).toBe(0);

  dispose();
  vi.resetModules();
  sounds = await import("./shop-sound");
  dispose = sounds.mountShopSound(() => {});
  await waitForProfile();
  reduced = false;
  expect(sounds.shopSoundEnabled()).toBe(false);
});

test("mute stops playback and prevents a cue queued during audio activation", async () => {
  let ready!: () => void;
  resume.mockImplementationOnce(() => new Promise<void>((resolve) => { ready = resolve; }));
  gesture();
  sounds.playShopSound("bird");
  sounds.setShopSound(false);
  expect(gain.value).toBe(0);
  ready();
  await Promise.resolve();
  await Promise.resolve();
  sounds.playShopSound("order");
  expect(start).not.toHaveBeenCalled();
});

test("late customer responses are silent on staff and admin routes", async () => {
  gesture();
  await Promise.resolve();
  for (const path of ["/admin", "/ADMIN/orders", "/staff/orders"]) {
    pathname = path;
    sounds.playShopSound("order");
  }
  expect(start).not.toHaveBeenCalled();
  dispose();
  expect(close).toHaveBeenCalledTimes(1);
});

test.each(["staff", "admin"])("a signed-in %s hears nothing on storefront pages", async (role) => {
  dispose();
  pathname = "/faq";
  stored = "on";
  profile = Response.json({ role });
  dispose = sounds.mountShopSound(() => {});

  gesture();
  sounds.playShopSound("bird");
  await waitForProfile();
  gesture();
  for (const cue of ["bird", "cart", "order"] as const) sounds.playShopSound(cue);
  await Promise.resolve();
  expect(resume).not.toHaveBeenCalled();
  expect(start).not.toHaveBeenCalled();
  expect(stored).toBe("on");
});

test("a session recheck silences queued cues until a customer session is confirmed", async () => {
  let ready!: () => void;
  resume.mockImplementationOnce(() => new Promise<void>((resolve) => { ready = resolve; }));
  gesture();
  sounds.playShopSound("order");
  profile = new Response(null, { status: 503 });
  windowEvents.dispatchEvent(new Event("focus"));
  expect(gain.value).toBe(0);
  ready();
  await waitForProfile();
  sounds.playShopSound("bird");
  expect(start).not.toHaveBeenCalled();

  profile = Response.json({ role: "customer" });
  windowEvents.dispatchEvent(new Event("focus"));
  await waitForProfile();
  gesture();
  sounds.playShopSound("bird");
  expect(start).toHaveBeenCalledTimes(1);
});

test("blocked audio can be retried after the next gesture", async () => {
  resume.mockRejectedValueOnce(new Error("Audio blocked"));
  gesture();
  sounds.playShopSound("cart");
  await Promise.resolve();
  await Promise.resolve();
  expect(start).not.toHaveBeenCalled();
  gesture();
  await Promise.resolve();
  sounds.playShopSound("cart");
  expect(start).toHaveBeenCalledTimes(1);
});
