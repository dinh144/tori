import { useEffect, useRef, useState } from "react";
import { Pause, Play } from "lucide-react";
import { Link } from "react-router";
import type { Locale } from "./api";
import phoneAv1 from "./film/film-phone-av1.mp4";
import phoneH264 from "./film/film-phone.mp4";
import wideAv1 from "./film/film-wide-av1.mp4";
import wideH264 from "./film/film-wide.mp4";
import { savesData } from "./live-model";
import { Tyre } from "./tyre";
import "./film.css";

// theme.js asks for the same poster before the application loads.
const tall = "(max-aspect-ratio: 1/1)";

/** The film that opens the home page. Its first frame is the poster, which stays when the film may not or cannot play. */
export function Film({ locale, reduced, still, onward }: { locale: Locale; reduced: boolean; still: boolean; onward: () => void }) {
  const vi = locale === "vi";
  const video = useRef<HTMLVideoElement>(null);
  const [phone] = useState(() => matchMedia(tall).matches);
  const [posterDone, setPosterDone] = useState(false);
  const [opened, setOpened] = useState(false);
  const [moving, setMoving] = useState(false);
  const [failed, setFailed] = useState(false);
  // The visitor's own choice counts for more than the settings of the device.
  const [chosen, setChosen] = useState<boolean>();
  const wanted = chosen ?? !(phone || reduced || savesData());
  if (wanted && posterDone && !opened) setOpened(true);

  useEffect(() => {
    const film = video.current;
    if (!film || !wanted) return;
    const observer = new IntersectionObserver((entries) => {
      if (!entries.at(-1)!.isIntersecting) return film.pause();
      film.play().catch((error: DOMException) => {
        // The browser refuses to start a film by itself, as an iPhone does when it saves power.
        if (error.name === "NotAllowedError") setChosen(false);
      });
    });
    observer.observe(film);
    return () => { observer.disconnect(); film.pause(); };
  }, [wanted, opened]);

  const [av1, h264, level] = phone ? [phoneAv1, phoneH264, "05"] : [wideAv1, wideH264, "08"];
  return <section className="film" data-still={still || undefined} aria-label={vi ? "Phim mở đầu" : "Opening film"}>
    <div className="film-frame">
      <div className="film-window">
        <picture>
          <source media={tall} srcSet="/film/film-phone.webp" width="720" height="1280" />
          <img src="/film/film-wide.webp" width="1920" height="1080" alt="" fetchPriority="high" onLoad={() => setPosterDone(true)} onError={() => setPosterDone(true)} />
        </picture>
        {opened && !failed && <video ref={video} data-moving={moving || undefined} muted loop playsInline preload="auto" disablePictureInPicture disableRemotePlayback tabIndex={-1} aria-hidden="true"
          onPlaying={() => setMoving(true)} onError={() => setFailed(true)}>
          <source src={av1} type={`video/mp4; codecs="av01.0.${level}M.08"`} />
          <source src={h264} type="video/mp4" onError={() => setFailed(true)} />
        </video>}
      </div>
      {!still && <div className="film-ring" aria-hidden="true"><Tyre className="film-tyre" band={40} /></div>}
      <div className="film-words">
        <p>{vi ? "Ngồi lên xe, phố chậm lại." : "On a bike, the city slows down."}</p>
        <div>
          <Link className="button inverse" to="/bikes">{vi ? "Vào cửa hàng" : "Enter the shop"} <span className="dot" aria-hidden="true" /></Link>
          <button type="button" className="button-line" onClick={onward}>{vi ? "Lăn tiếp" : "Roll on"} <span aria-hidden="true">↓</span></button>
        </div>
      </div>
      {!failed && <button type="button" className="film-switch" onClick={() => setChosen(!wanted)}>
        {wanted ? <Pause aria-hidden="true" /> : <Play aria-hidden="true" />}{wanted ? (vi ? "Dừng phim" : "Pause film") : (vi ? "Xem phim" : "Play film")}
      </button>}
    </div>
  </section>;
}
