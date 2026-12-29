import { useCallback, useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import type { ModelSceneHandle } from "./model-scene";

const side = { yaw: 0, pitch: 90 };
const quarter = { yaw: 45, pitch: 75 };
const front = { yaw: 90, pitch: 90 };
export const compareAngles = [
  { view: side, vi: "Ngang", en: "Side" },
  { view: quarter, vi: "Góc chéo", en: "Three-quarter" },
  { view: front, vi: "Chính diện", en: "Front" },
];

type View = typeof side;
type Drag = { pointer: number; x: number; y: number; time: number; yaw: number; pitch: number };
const motionQuery = "(prefers-reduced-motion: reduce)";
export const comparePitchRange = [65, 100] as const;
const limitPitch = (pitch: number) => Math.max(comparePitchRange[0], Math.min(comparePitchRange[1], pitch));
const wrap = (yaw: number) => ((yaw + 180) % 360 + 360) % 360 - 180;
export const initialOrbit = "0deg 90deg auto";

export function useSharedOrbit(ready: boolean) {
  const scenes = useRef(new Map<string, ModelSceneHandle>());
  const view = useRef(side);
  const drag = useRef<Drag>(null);
  const frame = useRef(0);
  const [preset, setPreset] = useState<View | null>(side);

  const draw = useCallback((next: View) => {
    view.current = next;
    const orbit = `${Number(next.yaw.toFixed(3))}deg ${Number(next.pitch.toFixed(3))}deg auto`;
    for (const scene of scenes.current.values()) scene.turn(orbit);
  }, []);

  const stop = useCallback(() => cancelAnimationFrame(frame.current), []);

  const animate = useCallback((target: View, duration: number) => {
    stop();
    const motion = window.matchMedia(motionQuery);
    if (motion.matches) { draw(target); return; }
    const start = view.current;
    const yaw = wrap(target.yaw - start.yaw);
    let previous = performance.now();
    let elapsed = 0;
    function step(time: number) {
      elapsed += Math.max(0, Math.min(80, time - previous));
      previous = time;
      const fraction = Math.min(1, elapsed / duration);
      if (fraction === 1 || motion.matches) { draw(target); return; }
      const ease = 1 - (1 - fraction) ** 3;
      draw({ yaw: start.yaw + yaw * ease, pitch: start.pitch + (target.pitch - start.pitch) * ease });
      frame.current = requestAnimationFrame(step);
    }
    frame.current = requestAnimationFrame(step);
  }, [draw, stop]);

  useEffect(() => {
    if (!ready) return;
    draw(side);
    if (!window.matchMedia(motionQuery).matches) {
      frame.current = requestAnimationFrame(() => {
        setPreset(quarter);
        animate(quarter, 900);
      });
    }
    return () => { stop(); drag.current = null; };
  }, [animate, draw, ready, stop]);

  function choose(next: View) {
    setPreset(next);
    animate(next, 360);
  }

  function onPointerDown(event: PointerEvent<HTMLDivElement>) {
    if (!ready || !event.isPrimary || event.button !== 0) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    drag.current = { pointer: event.pointerId, x: event.clientX, y: event.clientY, time: event.timeStamp, yaw: 0, pitch: 0 };
  }

  function onPointerMove(event: PointerEvent<HTMLDivElement>) {
    const prior = drag.current;
    if (!prior || prior.pointer !== event.pointerId) return;
    const yaw = (prior.x - event.clientX) * .45;
    const pitch = (prior.y - event.clientY) * .35;
    if (!yaw && !pitch) return;
    stop();
    const elapsed = Math.max(12, event.timeStamp - prior.time);
    const velocity = (change: number) => Math.min(.45, Math.max(-.45, change / elapsed));
    drag.current = { pointer: event.pointerId, x: event.clientX, y: event.clientY, time: event.timeStamp, yaw: velocity(yaw), pitch: velocity(pitch) };
    setPreset(null);
    draw({ yaw: wrap(view.current.yaw + yaw), pitch: limitPitch(view.current.pitch + pitch) });
  }

  function onPointerUp(event: PointerEvent<HTMLDivElement>) {
    const prior = drag.current;
    if (!prior || prior.pointer !== event.pointerId) return;
    drag.current = null;
    if (event.type !== "pointerup" || event.timeStamp - prior.time > 180 || (!prior.yaw && !prior.pitch) || window.matchMedia(motionQuery).matches) return;
    animate({ yaw: wrap(view.current.yaw + 145 * prior.yaw), pitch: limitPitch(view.current.pitch + 145 * prior.pitch) }, 470);
  }

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    const keys: Record<string, View> = { ArrowLeft: { yaw: 15, pitch: 0 }, ArrowRight: { yaw: -15, pitch: 0 }, ArrowUp: { yaw: 0, pitch: 8 }, ArrowDown: { yaw: 0, pitch: -8 } };
    const move = keys[event.key];
    if (!move || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    event.preventDefault();
    setPreset(null);
    animate({ yaw: wrap(view.current.yaw + move.yaw), pitch: limitPitch(view.current.pitch + move.pitch) }, 210);
  }

  function reset() {
    stop();
    draw(side);
    setPreset(side);
  }

  return { scenes, preset, choose, reset, events: { onKeyDown, onPointerDown, onPointerMove, onPointerUp, onPointerCancel: onPointerUp, onLostPointerCapture: onPointerUp } };
}
