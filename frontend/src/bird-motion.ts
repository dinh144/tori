import { idleEyes, idlePath, poses } from "./bird-art";
import { birdPoints } from "./bird-points";

const controls = "a[href], button, select, summary, input:is([type=button], [type=submit], [type=reset], [type=checkbox], [type=radio]), [role=button]";
const editable = "input:not([type=button], [type=submit], [type=reset], [type=checkbox], [type=radio]), textarea, [contenteditable]:not([contenteditable=false])";
// What a click or a drag does here. Each one also has its own button or link for touch and keyboard.
const jobs: [string, string, string][] = [
  ["model-viewer, .bench-stage[data-mode=live]", "Kéo để xoay", "Drag to rotate"],
  [".product-still:not([data-hidden]) img", "Phóng to", "Enlarge"],
  ["video", "Phát", "Play"],
  ["main a:is([href^='/bikes/'], [href^='/gear/'])", "Xem", "View"],
];
const pointing = 6000; // How long the bird shows where a new answer waits.

function jobOf(hit: Element, vi: boolean) {
  const job = jobs.find(([hosts]) => hit.closest(hosts));
  if (job) return job[vi ? 1 : 2];
  return hit.closest<HTMLElement>("[data-bird-label]")?.dataset.birdLabel ?? "";
}

const clamp = (value: number, min: number, max: number) => Math.max(min, Math.min(max, value));
const smooth = (value: number) => value * value * (3 - 2 * value);
const mix = (from: number, to: number, amount: number) => from + (to - from) * amount;

function morphPath(from: typeof birdPoints[number], to: typeof birdPoints[number], amount: number) {
  const vertices = from.map(([x, y], index) => ({
    x: mix(x, to[index][0], amount), y: mix(y, to[index][1], amount),
  }));
  const count = vertices.length;
  const pair = (x: number, y: number) => `${x.toFixed(1)} ${y.toFixed(1)}`;
  const segments = vertices.map((b, i) => {
    const a = vertices[(i + count - 1) % count];
    const c = vertices[(i + 1) % count];
    const d = vertices[(i + 2) % count];
    return `C${pair(b.x + (c.x - a.x) / 6, b.y + (c.y - a.y) / 6)} ${pair(c.x - (d.x - b.x) / 6, c.y - (d.y - b.y) / 6)} ${pair(c.x, c.y)}`;
  });
  return `M${pair(vertices[0].x, vertices[0].y)}${segments.join("")}Z`;
}

function wheelCutouts(amount: number) {
  const radius = 7 + 25 * amount;
  const polar = (r: number, angle: number) => {
    const radians = angle * Math.PI / 180;
    return `${50 + r * Math.cos(radians)} ${50 + r * Math.sin(radians)}`;
  };
  return Array.from({ length: 9 }, (_, index) => {
    const start = index * 40 + 2.5;
    const end = start + 35;
    return `M${polar(8, start + 6)}L${polar(radius, start)}A${radius} ${radius} 0 0 1 ${polar(radius, end)}L${polar(8, end - 6)}A8 8 0 0 0 ${polar(8, start + 6)}Z`;
  }).join("");
}

function painter(svg: SVGSVGElement) {
  const body = svg.querySelector(".bird-body")!;
  const details = [".bird-detail", ".bird-cutout", ".bird-fill"].map((selector) => svg.querySelector(selector)!);
  const eyes = [...svg.querySelectorAll(".bird-eye")];
  let previous = "";
  return (index: number, amount: number, gazeX = 0, gazeY = 0) => {
    const key = [index, amount.toFixed(2), gazeX.toFixed(1), gazeY.toFixed(1)].join("/");
    if (previous === key) return;
    previous = key;
    const pose = poses[index];
    const opacity = smooth(clamp((amount - .62) / .38, 0, 1));
    const holes = pose[0] === "Wheel" && opacity > .01 ? wheelCutouts(opacity) : "";
    body.setAttribute("d", amount > 0 ? morphPath(birdPoints[0], birdPoints[index], amount) + holes : idlePath);
    details.forEach((detail, i) => {
      detail.setAttribute("d", pose[i + 3]?.toString() ?? "");
      detail.setAttribute("opacity", String(opacity));
    });
    eyes.forEach((eye, i) => {
      const offset = i * 4;
      const [x, y, rx, ry] = idleEyes.slice(offset, offset + 4)
        .map((value, j) => mix(value, pose[2][offset + j], amount));
      eye.setAttribute("x", String(x - rx + gazeX));
      eye.setAttribute("y", String(y - ry + gazeY));
      eye.setAttribute("width", String(rx * 2));
      eye.setAttribute("height", String(ry * 2));
      eye.setAttribute("rx", String(Math.min(rx, ry)));
    });
  };
}

export function installBird(layer: HTMLDivElement, eligible: MediaQueryList, isEnabled: () => boolean, ready: (value: boolean) => void) {
  const dot = layer.querySelector<HTMLElement>(".pointer-dot")!;
  const outline = layer.querySelector<HTMLElement>(".pointer-outline")!;
  const bird = layer.querySelector<HTMLElement>(".pointer-bird")!;
  const label = layer.querySelector<HTMLElement>(".pointer-label")!;
  const logo = document.querySelector<SVGSVGElement>("[data-bird-logo]")!;
  const paintLogo = painter(logo);
  const paintBird = painter(bird.querySelector("svg")!);
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  const listeners = new AbortController();
  const options = { capture: true, passive: true, signal: listeners.signal };
  let frame = 0;
  let logoFrame = 0;
  let activeSince = 0;
  let x = 0;
  let y = 0;
  let birdX = 0;
  let birdY = 0;
  let last = 0;
  let unreadSince = 0;

  function reset() {
    delete layer.dataset.active;
    delete logo.dataset.flying;
    cancelAnimationFrame(frame);
    frame = 0;
  }

  function fail() {
    reset();
    cancelAnimationFrame(logoFrame);
    listeners.abort();
    ready(false);
  }

  function morph(now: number, start: number, paint: ReturnType<typeof painter>, gazeX = 0, gazeY = 0) {
    const elapsed = Math.max(0, now - start);
    const index = Math.floor(elapsed / 4500) % poses.length;
    const phase = (elapsed % 4500 - 900) / 1400;
    const amount = smooth(clamp(Math.min(phase / .4, (1 - phase) / .4), 0, 1));
    paint(index, amount, gazeX, gazeY);
  }

  function animate(now: number) {
    try {
      const hit = document.elementFromPoint(x, y);
      if (!isEnabled() || !hit || hit.closest(`${editable}, iframe`)) {
        reset();
        return;
      }
      const button = hit.closest(controls);
      const bounds = button?.getBoundingClientRect();
      if (button && bounds) {
        const radius = getComputedStyle(button).borderRadius;
        Object.assign(outline.style, {
          left: `${bounds.left}px`, top: `${bounds.top}px`,
          width: `${bounds.width}px`, height: `${bounds.height}px`, borderRadius: radius,
        });
      }
      outline.hidden = !button;
      dot.hidden = !!button;
      const elapsed = 1 - Math.exp(-Math.min(now - last, 48) / 105);
      const unread = document.querySelector(".chat-button[data-unread]")?.getBoundingClientRect();
      if (!unread) unreadSince = 0;
      else unreadSince ||= now;
      const goal = unread && now - unreadSince < pointing ? unread : undefined;
      const vi = document.documentElement.lang === "vi";
      const text = goal ? (vi ? "Có câu trả lời" : "New answer") : jobOf(hit, vi);
      if (label.textContent !== text) label.textContent = text;
      label.hidden = !text;
      const left = goal ? goal.left > innerWidth / 2 : x > innerWidth - 220;
      label.toggleAttribute("data-left", left);
      const targetX = goal ? goal.left + goal.width / 2 : clamp(x + (x > innerWidth - 95 ? -76 : 76), 26, innerWidth - 26);
      const targetY = goal ? goal.bottom + 34 : clamp(y + (y > innerHeight - 90 ? -63 : 63), 26, innerHeight - 26);
      birdX = mix(birdX, targetX, elapsed);
      birdY = mix(birdY, targetY, elapsed);
      last = now;
      const overlaps = bounds && birdX + 25 > bounds.left && birdX - 25 < bounds.right &&
        birdY + 25 > bounds.top && birdY - 25 < bounds.bottom;
      bird.hidden = !!overlaps || Math.hypot(birdX - x, birdY - y) < 40;
      bird.style.transform = `translate(${birdX}px, ${birdY}px)`;
      morph(now, activeSince, paintBird, clamp((x - birdX) / 35, -1.6, 1.6), clamp((y - birdY) / 35, -1.6, 1.6));
      logo.toggleAttribute("data-flying", !bird.hidden);
      layer.dataset.active = "";
      frame = requestAnimationFrame(animate);
    } catch {
      fail();
    }
  }

  function move(event: PointerEvent) {
    try {
      if (!isEnabled() || !eligible.matches || event.pointerType !== "mouse") {
        reset();
        return;
      }
      if (event.target instanceof Element && event.target.closest(`${editable}, iframe`)) {
        reset();
        return;
      }
      x = event.clientX;
      y = event.clientY;
      dot.style.transform = `translate(${x}px, ${y}px)`; // With the event, not a frame later.
      if (frame) return;
      const home = logo.getBoundingClientRect();
      birdX = home.left + home.width / 2;
      birdY = home.top + home.height / 2;
      activeSince = last = performance.now();
      animate(last);
    } catch {
      fail();
    }
  }

  function updateMedia() {
    reset();
    cancelAnimationFrame(logoFrame);
    ready(eligible.matches);
    if (eligible.matches || reduced.matches) {
      paintLogo(0, 0);
      return;
    }
    const start = performance.now();
    const animateLogo = (now: number) => {
      try {
        morph(now, start, paintLogo);
        logoFrame = requestAnimationFrame(animateLogo);
      } catch {
        fail();
      }
    };
    logoFrame = requestAnimationFrame(animateLogo);
  }

  document.addEventListener("pointermove", move, options);
  document.addEventListener("pointerdown", move, options);
  document.addEventListener("pointerout", (event) => {
    if (!event.relatedTarget) reset();
  }, options);
  for (const name of ["keydown", "pointercancel", "visibilitychange"]) {
    document.addEventListener(name, reset, options);
  }
  for (const name of ["blur", "pagehide"]) window.addEventListener(name, reset, options);
  for (const name of ["error", "unhandledrejection"]) window.addEventListener(name, fail, options);
  eligible.addEventListener("change", updateMedia, options);
  reduced.addEventListener("change", updateMedia, options);
  updateMedia();
  return () => {
    listeners.abort();
    reset();
    cancelAnimationFrame(logoFrame);
    paintLogo(0, 0);
  };
}
