import { describe, expect, it } from "vitest";
import { videoEmbedSrc } from "./product-video";
import type { OfficialVideo } from "./api";

const base: OfficialVideo = {
  provider: "youtube",
  embed_url: "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ?rel=0",
  source_url: "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
  title: "Launch film",
  rights_record: "Maker channel",
};

describe("videoEmbedSrc", () => {
  it("appends autoplay=1 for remote embeds when motion is allowed", () => {
    expect(videoEmbedSrc(base, false)).toBe(
      "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ?rel=0&autoplay=1",
    );
    expect(
      videoEmbedSrc({ ...base, provider: "vimeo", embed_url: "https://player.vimeo.com/video/123" }, false),
    ).toBe("https://player.vimeo.com/video/123?autoplay=1");
  });

  it("omits autoplay when reduced motion is preferred or video is self-hosted", () => {
    expect(videoEmbedSrc(base, true)).toBe(base.embed_url);
    expect(
      videoEmbedSrc({ ...base, provider: "self", embed_url: "/videos/demo.mp4" }, false),
    ).toBe("/videos/demo.mp4");
  });
});
