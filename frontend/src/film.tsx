import { useEffect, useRef } from "react";
import type { Locale } from "./api";
import phoneAv1 from "./film/film-phone-av1.mp4";
import phoneH264 from "./film/film-phone.mp4";
import wideAv1 from "./film/film-wide-av1.mp4";
import wideH264 from "./film/film-wide.mp4";

export function Film({ locale, onFailure }: { locale: Locale; onFailure: () => void }) {
  const video = useRef<HTMLVideoElement>(null);
  const phone = matchMedia("(max-aspect-ratio: 1/1)").matches;
  const [av1, h264, level] = phone ? [phoneAv1, phoneH264, "05"] : [wideAv1, wideH264, "08"];

  useEffect(() => {
    const film = video.current;
    if (!film) return;
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) void film.play().catch(() => {});
      else film.pause();
    });
    observer.observe(film);
    return () => { observer.disconnect(); film.pause(); };
  }, []);

  return <video ref={video} className="ride-film" aria-label={locale === "vi" ? "Phim mở đầu" : "Opening film"}
    muted loop playsInline preload="auto" disablePictureInPicture disableRemotePlayback onError={onFailure}>
    <source src={av1} type={'video/mp4; codecs="av01.0.' + level + 'M.08"'} />
    <source src={h264} type="video/mp4" onError={onFailure} />
  </video>;
}
