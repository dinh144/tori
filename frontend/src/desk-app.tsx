import type { Locale } from "./api";
import { promptInstall, useInstallOffer } from "./install-app";

/** Offers the counter app when the browser can install it. */
export function DeskApp({ locale }: { locale: Locale }) {
  const offer = useInstallOffer(true);
  return offer && <button className="desk-install" type="button" onClick={() => promptInstall(offer)}>{locale === "vi" ? "Cài ứng dụng" : "Install app"}</button>;
}
