import { useEffect, useLayoutEffect, useRef, useState, type ComponentProps, type CSSProperties, type ReactNode } from "react";
import type { BikeDetail, BikeMedia, Locale, OfficialVideo } from "./api";
import { Play, ZoomIn } from "lucide-react";
import { cutoutFile, cutouts, finishCutout, sameFinish, type Cutout } from "./cutouts";
import { askForModel, bikeFieldOfView, claimStage, loadModelScene, modelPath, models, savesData, sideInView, useNear } from "./live-model";
import { videoEmbedSrc } from "./product-video";
import { Button } from "./components/ui/button";
import { ToggleGroup, ToggleGroupItem } from "./components/ui/toggle-group";
import "./media.css";

/** The smaller copies of a photo. The names come from product_photos.py and fetch_catalogue_photos.py. */
export function photoSet(path: string) {
  if (path.startsWith("/pilot/") && !path.endsWith("-640.webp")) return `${path.replace(".webp", "-640.webp")} 640w, ${path} 1440w`;
  if (path.startsWith("/photos/")) return `${path.replace(".webp", "-720.webp")} 720w, ${path} 1200w`;
  if (path.startsWith("/api/catalogue/photos/")) return [320, 720, 1200].map((width) => `${path}/${width}.webp ${width}w`).join(", ");
}

export function Poster({ path, name, locale, eager = false, sizes = "(max-width: 700px) 95vw, 60vw", onLoad, onError }: {
  path?: string; name: string; locale: Locale; eager?: boolean; sizes?: string; onLoad?: () => void; onError?: () => void;
}) {
  if (!path) return <div className="no-photo">{locale === "vi" ? "Chưa có ảnh xe" : "Photo unavailable"}</div>;
  return <img className="poster" src={path} srcSet={photoSet(path)} sizes={sizes}
    width="1440" height="900" alt={name} referrerPolicy="no-referrer" loading={eager ? "eager" : "lazy"} fetchPriority={eager ? "high" : "auto"} onLoad={onLoad} onError={onError} />;
}

/** The cut-out photo of a product, or its catalogue photo on a white disc when there is no cut-out. */
export function ProductPhoto({ slug, path, name, locale, sizes, upload, ...image }: {
  slug: string; path?: string | null; name: string; locale: Locale; sizes?: string; upload?: boolean;
} & Pick<ComponentProps<"img">, "style" | "loading" | "fetchPriority">) {
  const [failed, setFailed] = useState<string[]>([]);
  // Where the layout does not depend on measured cut-out art, an admin's upload replaces it.
  const uploaded = upload && path?.startsWith("/api/") && !failed.includes(path);
  const cutout = uploaded ? undefined : cutouts[slug];
  const source = `/cutouts/${slug}`;
  const fail = (key: string) => () => setFailed((known) => [...known, key]);
  if (cutout && !failed.includes(slug)) return <img className="cutout" src={`${source}.webp`} width={cutout.w} height={cutout.h}
    srcSet={cutout.ground ? `${cutoutFile(slug, 280)} 280w, ${cutoutFile(slug, 440)} 440w, ${cutoutFile(slug, 600)} 600w${cutout.w > 600 ? `, ${cutoutFile(slug)} ${cutout.w}w` : ""}` : `${cutoutFile(slug)} 1x`}
    sizes={cutout.ground ? sizes : undefined} alt={name} onError={fail(slug)} {...image} />;
  return <span className="photo-disc" style={image.style}>
    {path && !failed.includes(path) ? <Poster path={path} name={name} locale={locale} eager={image.fetchPriority === "high"} sizes={sizes} onError={fail(path)} />
      : <span className="no-photo">{locale === "vi" ? "Chưa có ảnh" : "No photo yet"}</span>}
  </span>;
}

const cutoutPath = /^\/cutouts\/(.+)\.webp$/;

/** Marks a photo taken on black, whose bike cannot be seen in a small round button as it is. */
function markDark(image: HTMLImageElement) {
  const side = 16;
  const context = Object.assign(document.createElement("canvas"), { width: side, height: side }).getContext("2d");
  if (!context) return;
  context.fillStyle = "#fff";
  context.fillRect(0, 0, side, side);
  context.drawImage(image, 0, 0, side, side);
  try {
    const light = context.getImageData(0, 0, side, side).data.reduce((sum, value, index) => index % 4 === 3 ? sum : sum + value, 0) / (side * side * 3);
    image.toggleAttribute("data-dark", light < 60);
  } catch { /* A photo of another site cannot be read and stays as it is. */ }
}

/** A small copy of a photo, where there is one. */
export function thumbnail(path: string) {
  const key = cutoutPath.exec(path)?.[1];
  if (key) return cutoutFile(key, cutouts[key]?.ground ? 280 : undefined);
  if (path.startsWith("/api/catalogue/photos/")) return `${path}/320.webp`;
  return path.replace(/^(\/photos\/.+)\.webp$/, "$1-160.webp");
}

const viewLimit = 6;

/** The photos, 3D model, and optional click-to-load official video of a product. With `stand` the photo stands free on a stage; without it, in a frame. */
export function Viewer({ media, video, name, locale, initialAngle = 0, transitionName, gear = false, stand, detail = false, children, viewLabels, extraControl }: {
  media?: BikeMedia; video?: OfficialVideo | null; name: string; locale: Locale; initialAngle?: number; transitionName?: string; gear?: boolean;
  stand?: (cutout: Cutout) => CSSProperties; detail?: boolean; children?: ReactNode;
  viewLabels?: readonly string[]; extraControl?: ReactNode;
}) {
  const [chosen, setChosen] = useState<string>();
  const [failed, setFailed] = useState<string[]>([]);
  const [everyView, setEveryView] = useState(false);
  const swipe = useRef<[x: number, y: number] | null>(null);
  const [large, setLarge] = useState(false);
  const [largePhoto, setLargePhoto] = useState<typeof import("./large-photo")>();
  const [largeFailed, setLargeFailed] = useState(false);
  const enlarge = useRef<HTMLButtonElement>(null);
  const [mode, setMode] = useState<"poster" | "loading" | "model" | "video" | "error">("poster");
  const [videoFailed, setVideoFailed] = useState(false);
  const [viewer, setViewer] = useState<Awaited<ReturnType<typeof loadModelScene>>>();
  const [loaded, setLoaded] = useState(false);
  const [asked, setAsked] = useState(false);
  const [arFailed, setArFailed] = useState(false);
  const [arOpening, setArOpening] = useState(false);
  const [rotation, setRotation] = useState(0);
  const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const vi = locale === "vi";
  const views = media ? [media.poster_path, ...media.angle_paths] : [];
  // A photo that does not load leaves the row, so nobody meets a broken picture.
  const angles = views.filter((path) => !failed.includes(path));
  const poster = chosen && angles.includes(chosen) ? chosen : angles[initialAngle] ?? angles[0];
  const angle = angles.indexOf(poster);
  const alt = media?.photo_alts?.[views.indexOf(poster)] ?? name;
  const viewingModel = mode === "loading" || mode === "model";
  const viewingVideo = mode === "video";
  const canEnlarge = poster && !viewingModel && !viewingVideo;
  const cutoutKey = cutoutPath.exec(poster ?? "")?.[1];
  const cutout = cutoutKey ? cutouts[cutoutKey] : undefined;
  const section = useRef<HTMLElement>(null);
  const near = useNear(section);
  const [photoDone, setPhotoDone] = useState(false);
  const [photoWanted, setPhotoWanted] = useState(false);
  // A bike with a model of ours turns from photo to 3D by itself, in the place where the photo stands.
  const fit = !gear && media?.orbit && cutout ? stand?.(cutout) : undefined;
  const alive = !!fit && !photoWanted && !reducedMotion && !savesData();
  // The dialog is a library of its own: it loads after the photo and the model, so that it also opens without a connection, or on the first press.
  const largeWanted = large || photoDone && (!alive || loaded || mode === "error");
  useEffect(() => {
    if (!largeWanted || largePhoto) return;
    let active = true;
    void import("./large-photo").then((found) => { if (active) { setLargePhoto(found); setLargeFailed(false); } },
      () => { if (active && large) { setLarge(false); setLargeFailed(true); } });
    return () => { active = false; };
  }, [largeWanted, large, largePhoto]);
  const row = useRef<HTMLDivElement>(null);
  const focused = useRef(false);
  const fail = (path: string) => () => {
    focused.current = !!row.current?.contains(document.activeElement);
    setFailed((known) => [...known, path]);
  };
  // The button of a failed photo takes the focus with it: the photo on show gets it back.
  useEffect(() => {
    if (focused.current && !row.current?.contains(document.activeElement)) row.current?.querySelector<HTMLElement>('[aria-pressed="true"]')?.focus();
    focused.current = false;
  }, [failed]);
  // A layout effect, so it listens before the first small photo can load.
  useLayoutEffect(() => {
    const viewer = section.current;
    const check = ({ target }: Event) => { if (target instanceof HTMLImageElement && target.closest(".view-thumb")) markDark(target); };
    viewer?.addEventListener("load", check, true);
    return () => viewer?.removeEventListener("load", check, true);
  }, []);

  // A layout effect: a deferred one can run after the click that chose another photo, and turn that photo into 3D.
  useLayoutEffect(() => {
    if (alive && near && photoDone) void open(false);
  }, [alive, near, photoDone]);
  // A model that is out of sight, or behind another one, gives its memory back.
  useEffect(() => {
    if (!viewingModel) return;
    const close = () => { setLoaded(false); setMode("poster"); };
    if (near === false) return close();
    return claimStage(close);
  }, [viewingModel, near]);

  const [theta, phi, distance, unsized] = media?.orbit?.split(" ") ?? [];
  async function open(byVisitor: boolean) {
    setAsked(byVisitor);
    setMode("loading");
    setRotation(0);
    setArFailed(false);
    if (media?.glb_path) askForModel(media.glb_path);
    try {
      setViewer(await loadModelScene(!!media?.orbit && !unsized));
      setMode((current) => current === "loading" ? "model" : current);
    } catch {
      setMode((current) => current === "loading" ? "error" : current);
    }
  }

  function openVideo() {
    setPhotoWanted(true);
    setLoaded(false);
    setVideoFailed(false);
    setMode("video");
  }

  function still(path?: string) {
    setPhotoWanted(true);
    if (path) setChosen(path);
    setRotation(0);
    setLoaded(false);
    setVideoFailed(false);
    setMode("poster");
  }

  const model = mode === "model" && viewer && media?.glb_path && <viewer.ModelScene src={media.glb_path} asked={asked}
    label={vi ? `${name}, mô hình 3D. Kéo hoặc dùng phím mũi tên để xoay.` : `${name}, 3D model. Drag or use the arrow keys to turn it.`}
    // The first photo of gear can show any side of it.
    nameSide={gear ? undefined : (theta, phi) => sideInView(theta, phi, vi, !!media.orbit)}
    shadow={!fit} fov={fit && bikeFieldOfView}
    // Once it stands where the photo stood, a bike turns a little to show that it can.
    orbit={theta ? `${parseFloat(theta) + rotation + (fit && loaded ? 24 : 0)}deg ${fit && loaded ? "82deg" : phi} ${distance}`
      : `${(angle === 0 ? 72 : 90) + rotation}deg ${angle === 0 ? 78 : 90}deg auto`}
    decay={reducedMotion ? 0 : fit ? 200 : 50}
    ar={viewer.ar && { Ar: viewer.ar.Ar, leave: vi ? "Thoát AR" : "Leave AR" }}
    onLoad={() => setLoaded(true)} onError={() => { setLoaded(false); setMode("error"); }}
    className={loaded ? "model loaded" : "model"}>{children}</viewer.ModelScene>;
  const modelAction = media?.glb_path && !viewingVideo && (!viewingModel || angles.length === 1) && <Button variant="outline" className={gear || views.length > 1 ? "stage-action" : "stage-action beside-row"} onClick={() => viewingModel ? still(poster) : void open(true)}>
        {viewingModel ? (vi ? (gear ? "Quay lại ảnh sản phẩm" : "Quay lại ảnh xe") : "Back to photo") : (vi ? "Mở mô hình 3D" : "Open 3D viewer")}
      </Button>;
  return <section ref={section} className="viewer" data-free={!!stand || undefined} aria-label={gear ? (vi ? "Hình ảnh sản phẩm" : "Product media") : (vi ? "Hình ảnh xe" : "Bike media")}>
    <div className="stage product-stage">
      <div className="product-still" data-hidden={loaded || viewingVideo || undefined} data-fit={!!fit || undefined} style={{ viewTransitionName: transitionName }}
        onPointerDown={(event) => { swipe.current = event.pointerType === "touch" && event.isPrimary ? [event.clientX, event.clientY] : null; }}
        onPointerCancel={() => { swipe.current = null; }}
        onPointerUp={(event) => {
          const start = swipe.current;
          swipe.current = null;
          if (!start || viewingModel || viewingVideo) return;
          const [x, y] = [event.clientX - start[0], event.clientY - start[1]];
          const next = angles[angles.indexOf(poster) + (x < 0 ? 1 : -1)];
          if (next && Math.abs(x) > 40 && Math.abs(x) > 2 * Math.abs(y)) still(next);
        }}
        onClick={(event) => { if (!viewingModel && !viewingVideo && event.target instanceof HTMLImageElement) setLarge(true); }}>
        {!poster ? <div className="no-photo">{gear ? (vi ? "Chưa có ảnh sản phẩm" : "Photo unavailable") : (vi ? "Chưa có ảnh xe" : "Photo unavailable")}</div>
          : cutout && stand ? <img key={poster} className="cutout" src={poster} width={cutout.w} height={cutout.h} style={stand(cutout)}
            srcSet={cutout.ground ? `${cutoutFile(cutoutKey!, 600)} 600w, ${cutoutFile(cutoutKey!)} ${cutout.w}w` : `${cutoutFile(cutoutKey!)} 1x`}
            sizes={cutout.ground ? `${Math.round(Number(stand(cutout).width))}px` : undefined} alt={name} fetchPriority="high" onLoad={() => setPhotoDone(true)} onError={fail(poster)} />
          : <Poster path={poster} name={alt} locale={locale} eager sizes={stand && "(max-width: 700px) 88vw, 600px"} onLoad={() => setPhotoDone(true)} onError={fail(poster)} />}
      </div>
      {model && fit ? <div className="model-fit" style={fit}>{model}</div> : model}
      {viewingVideo && video && <div className="product-video" role="region" aria-label={video.title}>
        {videoFailed ? <div className="product-video-fallback">
          <p role="alert">{vi ? "Không thể tải video chính hãng." : "Could not load the official video."}</p>
          {video.source_url.startsWith("https://") && <a href={video.source_url} target="_blank" rel="noopener noreferrer">{vi ? "Mở nguồn gốc ↗" : "Open source ↗"}</a>}
        </div> : video.provider === "self" ? <video controls playsInline autoPlay={!reducedMotion} preload="metadata" poster={video.poster_path ?? poster} onError={() => setVideoFailed(true)}>
          <source src={video.embed_url} type={video.embed_url.toLowerCase().endsWith(".webm") ? "video/webm" : "video/mp4"} />
        </video> : <iframe src={videoEmbedSrc(video, reducedMotion)} title={video.title}
          allow="accelerometer; autoplay; encrypted-media; gyroscope; picture-in-picture; fullscreen"
          referrerPolicy="strict-origin-when-cross-origin" allowFullScreen
          sandbox="allow-scripts allow-same-origin allow-presentation allow-popups" />}
        <div className="product-video-bar">
          <div>
            <strong>{video.title}</strong>
            <small>{video.rights_record}</small>
          </div>
          <div className="product-video-actions">
            {video.source_url.startsWith("https://") && <a href={video.source_url} target="_blank" rel="noopener noreferrer">{vi ? "Mở nguồn gốc ↗" : "Open source ↗"}</a>}
            <Button type="button" variant="outline" onClick={() => still(poster)}>{vi ? "Quay lại ảnh" : "Back to photo"}</Button>
          </div>
        </div>
      </div>}
      {!detail && modelAction}
      {canEnlarge && <Button ref={enlarge} variant="outline" className="photo-enlarge" aria-haspopup="dialog" aria-expanded={large} aria-label={vi ? "Phóng to ảnh" : "Enlarge photo"} onClick={() => setLarge(true)}><ZoomIn aria-hidden="true" /></Button>}
    </div>
    {canEnlarge && largePhoto && <largePhoto.LargePhoto key={poster} src={poster} alt={alt} locale={locale} open={large} onOpenChange={setLarge} button={enlarge} />}
    {(media || video) && <div className="toolbar media-controls">
      {extraControl}
      <div className="media-row">
        {views.length > 1 && <ToggleGroup ref={row} aria-label={vi ? "Góc nhìn" : "Photo views"}
          value={mode === "poster" ? [poster] : []}
          onValueChange={([value]) => { if (value !== undefined) still(value); }}>
          {(everyView ? angles : angles.slice(0, viewLimit)).map((path, index) => {
            const small = thumbnail(path);
            const source = failed.includes(small) ? path : small;
            return <ToggleGroupItem key={path} value={path} className={viewLabels ? "view-labeled" : "view-thumb"}
              aria-label={viewLabels?.[views.indexOf(path)] ?? (index === 0 ? (vi ? "Góc chính" : "Main view") : index === 1 && media?.id != null ? (vi ? "Góc ngang" : "Side view") : `${vi ? "Góc" : "View"} ${index + 1}`)}>
              {viewLabels?.[views.indexOf(path)] ?? <img src={source} alt="" width="56" height="56" loading="lazy" referrerPolicy="no-referrer" onError={fail(source)} />}
            </ToggleGroupItem>;
          })}
        </ToggleGroup>}
        {angles.length > viewLimit && <Button variant="outline" className="view-more hint" aria-expanded={everyView} onClick={() => setEveryView(!everyView)}
          aria-label={everyView ? (vi ? "Thu gọn ảnh" : "Show fewer photos") : (vi ? `Xem thêm ${angles.length - viewLimit} ảnh` : `Show ${angles.length - viewLimit} more photos`)}>
          {everyView ? "−" : `+${angles.length - viewLimit}`}
        </Button>}
        {video && <Button type="button" variant="outline" className="view-video" aria-pressed={viewingVideo}
          aria-label={viewingVideo ? (vi ? "Đóng video hãng" : "Close official video") : `${vi ? "Video hãng" : "Official video"}: ${video.title}`}
          onClick={() => viewingVideo ? still(poster) : openVideo()}>
          <Play aria-hidden="true" />{vi ? "Video hãng" : "Official video"}
        </Button>}
        {detail && modelAction}
        {loaded && <Button variant="outline" onClick={() => setRotation(rotation + 45)}>{vi ? "Xoay 45°" : "Rotate 45°"}</Button>}
      </div>
      {/* It takes its place while the photo still stands: later it would push the bike down in the middle of its change to 3D. */}
      {viewingModel && viewer?.ar && <Button variant="outline" disabled={!loaded || arOpening} onClick={() => { setArFailed(false); setArOpening(true); viewer.ar!.enterAr().catch(() => setArFailed(true)).finally(() => setArOpening(false)); }}>
        {vi ? "Xem bằng AR (chưa thử trên máy thật)" : "View in AR (not tested on a real device)"}</Button>}
      {media?.reference_size && <small>{vi ? "Cỡ mô hình" : "Model size"} {media.reference_size}</small>}
    </div>}
    {largeFailed && !large && <p role="status">{vi ? "Không mở được ảnh phóng to. Có thể cửa hàng vừa được cập nhật hoặc mạng bị ngắt. Hãy tải lại trang." : "The enlarged photo could not open. The shop may have just been updated, or the connection dropped. Reload the page."}</p>}
    {viewingModel && !loaded && !alive && <p role="status">{vi ? "Đang tải mô hình…" : "Loading 3D model…"}</p>}
    {arFailed && loaded && <p role="status">{vi ? "Không mở được AR. Bạn vẫn có thể xem mô hình 3D tại đây." : "AR could not open. You can still view the 3D model here."}</p>}
    {mode === "error" && <p role="status">{vi ? (gear ? "Không tải được mô hình 3D. Bạn vẫn có thể xem ảnh sản phẩm." : "Không tải được mô hình 3D. Bạn vẫn có thể xem ảnh xe.") : "The 3D model could not load. You can still browse the photos."}</p>}
  </section>;
}

/** The name of a photo at its maker without its size and upload marks: the catalogue lists one photo in several sizes. */
const photoName = (source: string) => source.split("?")[0].split("/").at(-1)!.replace(/_(master|grande)(?=\.)/, "").replace(/_[0-9a-f]{32}/g, "").replace(/__\d+\.\d+[\d.]*(?=\.jpg)/, "");

type CataloguePhoto = NonNullable<BikeDetail["provenance"]["photos"]>[number];

function cataloguePhotos({ provenance }: BikeDetail, finish?: string | null): CataloguePhoto[] {
  if (!Array.isArray(provenance.photos)) return [];
  const photos: CataloguePhoto[] = provenance.photos
    .filter((photo) => typeof photo?.url === "string" && photo.url.startsWith("/photos/") && typeof photo.source_url === "string")
    .sort((a, b) => Number(b.color === finish) - Number(a.color === finish));
  return photos.filter((photo, index) => photos.findIndex((other) => photoName(other.source_url) === photoName(photo.source_url)) === index);
}

const catalogueMedia = ([poster_path, ...angle_paths]: string[]): BikeMedia | undefined =>
  poster_path ? { poster_path, angle_paths, glb_path: null, reference_size: null } : undefined;

/**
 * The photos to show for the chosen colour, and the colour they show.
 * Photos an admin uploaded come first, then the reviewed media. Without them the cut-out leads; the maker's other photos follow when they show the same colour.
 */
export function finishPhotos(product: BikeDetail, finish?: string | null, reviewed?: BikeMedia | null): { media?: BikeMedia; shown?: string } {
  if (product.photos?.length) {
    const [poster_path, ...angle_paths] = product.photos.map((photo) => photo.url);
    return { media: { glb_path: null, reference_size: null, ...reviewed, poster_path, angle_paths, photo_alts: product.photos.map((photo) => photo.alt) } };
  }
  if (reviewed) return { media: reviewed };
  const wanted = finish === "standard" ? undefined : finish;
  const key = finishCutout(product.slug, wanted) ?? (cutouts[product.slug] ? product.slug : undefined);
  const photos = cataloguePhotos(product, wanted);
  const model = models[key ?? product.slug] && { glb_path: modelPath(key ?? product.slug), orbit: models[key ?? product.slug] };
  if (!key) {
    const media = catalogueMedia(photos.map(({ url }) => url));
    return { media: model ? { poster_path: "", angle_paths: [], reference_size: null, ...media, ...model } : media };
  }
  const single = new Set(product.variants.map((variant) => variant.finish)).size < 2;
  // Our copies have names without a meaning: the maker's address tells the colour.
  const others = sameFinish[key] ? photos.filter(({ source_url }) => sameFinish[key].test(source_url)) : single ? photos.slice(1) : [];
  return {
    media: { ...catalogueMedia([`/cutouts/${key}.webp`, ...others.map(({ url }) => url)])!, ...model },
    shown: cutouts[key].finish,
  };
}
