import { idlePath } from "./bird-art";

/** The Tori bird on a bicycle, for the simulated delivery. */
export function Courier() {
  return <svg viewBox="0 0 120 120" aria-hidden="true">
    <circle cx="60" cy="60" r="56" fill="#d5e67d" stroke="#fff" strokeWidth="6" />
    <g fill="none" stroke="#1b2226" strokeWidth="4.5" strokeLinejoin="round" strokeLinecap="round">
      <circle cx="37" cy="84" r="14" /><circle cx="85" cy="84" r="14" /><path d="M37 84l14-22h26l8 22M51 62l10 22h-24M61 84l16-22M75 56h9" />
    </g>
    <g transform="translate(33 13) scale(.5)">
      <path fill="#1b2226" fillRule="evenodd" d={idlePath} />
      <rect x="58" y="39" width="6" height="12" rx="3" fill="#d5e67d" /><rect x="70" y="38" width="6" height="12" rx="3" fill="#d5e67d" />
    </g>
  </svg>;
}
