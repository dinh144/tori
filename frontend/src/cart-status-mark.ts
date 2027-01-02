// Done glyph and settle keyframes from React Bits StatusMark. See THIRD_PARTY.md.
export function playCartStatusMark(mark: SVGSVGElement) {
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  if (reduced.matches || typeof IntersectionObserver === "undefined" || !mark.animate) return;

  let visible = false;
  let animation: Animation | undefined;
  const sync = () => {
    if (visible && !document.hidden) {
      if (!animation) {
        animation = mark.animate([
          { transform: "scale(1)" },
          { transform: "scale(.88)", offset: .25 },
          { transform: "scale(1.075)", offset: .6 },
          { transform: "scale(1)" },
        ], { duration: 350, easing: "ease-out" });
        animation.onfinish = stop;
      } else {
        animation.play();
      }
    } else {
      animation?.pause();
    }
  };
  const observer = new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    sync();
  });
  function stop() {
    observer.disconnect();
    document.removeEventListener("visibilitychange", sync);
    reduced.removeEventListener("change", stop);
    animation?.cancel();
  }
  document.addEventListener("visibilitychange", sync);
  reduced.addEventListener("change", stop);
  observer.observe(mark);
  return stop;
}
