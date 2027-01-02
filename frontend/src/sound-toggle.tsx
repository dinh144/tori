import { Volume2, VolumeX } from "lucide-react";
import { useLayoutEffect, useState } from "react";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { mountShopSound, setShopSound, shopSoundAvailable, shopSoundEnabled } from "./shop-sound";

export function SoundToggle({ locale }: { locale: Locale }) {
  const [on, setOn] = useState<boolean>();
  useLayoutEffect(() => mountShopSound(() => {
    setOn(shopSoundAvailable() ? shopSoundEnabled() : undefined);
  }), []);
  if (on === undefined) return null;
  const label = locale === "vi" ? "Âm thanh" : "Sound";
  const title = locale === "vi" ? (on ? "Tắt âm thanh" : "Bật âm thanh") : (on ? "Mute sound" : "Unmute sound");
  return <Button type="button" variant="outline" size="icon-sm" aria-label={label} aria-pressed={on} title={title} onClick={() => setShopSound(!on)}>
    {on ? <Volume2 size={20} aria-hidden="true" /> : <VolumeX size={20} aria-hidden="true" />}
  </Button>;
}
