const preference = "tori-sound";
const cues = {
  cart: { from: 520, to: 700, length: .10 },
  order: { from: 440, to: 660, length: .21 },
  bird: { from: 1350, to: 1950, length: .075 },
};

let motion: MediaQueryList | undefined;
let choice: boolean | undefined;
let activated = false;
let context: AudioContext | undefined;
let output: GainNode | undefined;
let resuming: Promise<void> | undefined;
let changed: (() => void) | undefined;
let revision = 0;
let sessionAllowsSound = false;
export const shopSoundSessionChange = "tori-shop-sound-session";

function inShop() {
  return !/^\/(admin|staff)(\/|$)/i.test(window.location.pathname);
}

export function shopSoundEnabled() {
  return shopSoundAvailable() && (choice ?? !motion?.matches);
}

export function shopSoundAvailable() {
  return sessionAllowsSound && inShop();
}

function muteSound() {
  revision++;
  if (output) output.gain.value = 0;
}

function updateSound() {
  revision++;
  if (output) output.gain.value = shopSoundEnabled() ? 1 : 0;
  changed?.();
}

export function refreshShopSoundSession() {
  setShopSoundSession(false);
  window.dispatchEvent(new Event(shopSoundSessionChange));
}

export function setShopSoundSession(allowed: boolean) {
  if (sessionAllowsSound === allowed) return;
  sessionAllowsSound = allowed;
  updateSound();
}

function unlock() {
  if (!motion || !activated || !shopSoundEnabled() || resuming) return;
  try {
    if (!context) {
      if (!window.AudioContext) return;
      const audio = new window.AudioContext();
      const gain = audio.createGain();
      gain.connect(audio.destination);
      output = gain;
      context = audio;
    }
    if (context.state === "running") return;
    const pending = context.resume();
    resuming = pending;
    const clear = () => { if (resuming === pending) resuming = undefined; };
    void pending.then(clear, clear);
  } catch {
    // Audio may be blocked or unavailable on this device.
  }
}

function onGesture(event: PointerEvent | KeyboardEvent) {
  if (!event.isTrusted || !inShop()) return;
  if ("pointerType" in event) {
    if (event.button !== 0 || (event.pointerType === "mouse") !== (event.type === "pointerdown")) return;
  } else if (event.key === "Escape" || event.repeat) return;
  activated = true;
  unlock();
}

export function mountShopSound(onChange: () => void) {
  motion = window.matchMedia("(prefers-reduced-motion: reduce)");
  try {
    const saved = window.localStorage.getItem(preference);
    if (saved === "on" || saved === "off") choice = saved === "on";
  } catch {
    // Keep the current preference when storage is unavailable.
  }
  changed = onChange;
  motion.addEventListener("change", updateSound);
  window.addEventListener("pointerdown", onGesture, true);
  window.addEventListener("pointerup", onGesture, true);
  window.addEventListener("keydown", onGesture, true);
  onChange();

  return () => {
    window.removeEventListener("pointerdown", onGesture, true);
    window.removeEventListener("pointerup", onGesture, true);
    window.removeEventListener("keydown", onGesture, true);
    motion?.removeEventListener("change", updateSound);
    motion = undefined;
    changed = undefined;
    activated = false;
    sessionAllowsSound = false;
    muteSound();
    if (context) void context.close().catch(() => {});
    context = output = resuming = undefined;
  };
}

export function setShopSound(on: boolean) {
  if (!shopSoundAvailable()) return;
  choice = on;
  try {
    window.localStorage.setItem(preference, on ? "on" : "off");
  } catch {
    // The control still works for this visit.
  }
  updateSound();
  if (on) unlock();
}

export function playShopSound(cue: keyof typeof cues) {
  if (!motion || !activated || !shopSoundEnabled()) return;
  const requested = revision;
  function play() {
    if (requested !== revision || !shopSoundEnabled() || context?.state !== "running" || !output) return;
    try {
      const { from, to, length } = cues[cue];
      const now = context.currentTime;
      const oscillator = context.createOscillator();
      const envelope = context.createGain();
      oscillator.frequency.setValueAtTime(from, now);
      oscillator.frequency.exponentialRampToValueAtTime(to, now + length);
      envelope.gain.setValueAtTime(0, now);
      envelope.gain.linearRampToValueAtTime(.035, now + .012);
      envelope.gain.linearRampToValueAtTime(0, now + length);
      oscillator.connect(envelope);
      envelope.connect(output);
      oscillator.onended = () => envelope.disconnect();
      oscillator.start(now);
      oscillator.stop(now + length);
    } catch {
      // Feedback is optional even if the audio device becomes unavailable.
    }
  }
  if (resuming) void resuming.then(play, () => {});
  else play();
}
