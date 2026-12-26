import type { OfficialVideo } from "./api";

/** Compute the click-to-load player URL, disabling autoplay when reduced motion is requested. */
export function videoEmbedSrc(video: OfficialVideo, reducedMotion: boolean): string {
  if (video.provider === "self" || reducedMotion) return video.embed_url;
  const separator = video.embed_url.includes("?") ? "&" : "?";
  return `${video.embed_url}${separator}autoplay=1`;
}
