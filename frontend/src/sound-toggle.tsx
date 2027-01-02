import { Volume2, VolumeX } from "lucide-react";
import { useLayoutEffect, useState } from "react";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { mountShopSound, setShopSound, shopSoundAvailable, shopSoundEnabled } from "./shop-sound";

export function useShopSound(active: boolean) {
  const [on, setOn] = useState<boolean>();
  useLayoutEffect(() => active ? mountShopSound(() => {
    setOn(shopSoundAvailable() ? shopSoundEnabled() : undefined);
  }) : undefined, [active]);
  return active ? on : undefined;
}

export function SoundToggle({ locale, on, menu }: { locale: Locale; on?: boolean; menu?: boolean }) {
  if (on === undefined) return null;
  const label = locale === "vi" ? "Âm thanh" : "Sound";
  const title = locale === "vi" ? (on ? "Tắt âm thanh" : "Bật âm thanh") : (on ? "Mute sound" : "Unmute sound");
  const icon = on ? <Volume2 size={20} aria-hidden="true" /> : <VolumeX size={20} aria-hidden="true" />;
  if (menu) return <button className="phone-sound" type="button" role="menuitemcheckbox" aria-checked={on} onClick={() => setShopSound(!on)}>{icon}{label}</button>;
  return <Button className="header-sound" type="button" variant="outline" size="icon-sm" aria-label={label} aria-pressed={on} title={title} onClick={() => setShopSound(!on)}>
    {icon}
  </Button>;
}
