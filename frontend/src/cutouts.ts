// Cut-out product photos in public/cutouts. Bikes also have 280, 440 and 600 px copies.
// ground, rear and front are shares of the photo: where the tyres touch the floor and where each axle is.
// finish is the colour on the photo; "slug--colour" is the same product in another colour.
export type Cutout = { w: number; h: number; ground?: number; rear?: number; front?: number; finish?: string };

export const cutouts: Record<string, Cutout> = {
  "bell-sidetrack-2": { w: 640, h: 435, finish: "Black" },
  "bell-sidetrack-2--blue": { w: 440, h: 251, finish: "Blue" },
  "bell-sidetrack-2--orange": { w: 440, h: 252, finish: "Orange" },
  "bell-sidetrack-2--white": { w: 440, h: 329, finish: "White" },
  "bell-sidetrack-2--yellow": { w: 440, h: 314, finish: "Yellow" },
  "brompton-c-line-4-speed": { w: 944, h: 696, ground: 0.9885, rear: 0.1568, front: 0.8512, finish: "Lunar Ice" },
  "brompton-electric-c-line-4-speed": { w: 862, h: 637, ground: 0.9882, rear: 0.1575, front: 0.8565, finish: "Racing Green" },
  "brompton-g-line-8-speed": { w: 921, h: 676, ground: 0.929, rear: 0.1645, front: 0.8393, finish: "Brompton Blue" },
  "brompton-p-line-4-speed": { w: 1000, h: 743, ground: 0.9946, rear: 0.1614, front: 0.8521, finish: "Racing Green" },
  "brompton-p-line-4-speed--matt-black": { w: 900, h: 716, ground: 0.993, rear: 0.1599, front: 0.8546, finish: "Matt Black" },
  "brompton-t-line-explore-12-speed": { w: 984, h: 732, ground: 0.9945, rear: 0.1519, front: 0.8506, finish: "Blasted Titanium" },
  "camelbak-podium-620": { w: 440, h: 555, finish: "Mercury Blush" },
  "camelbak-podium-620--black": { w: 328, h: 943, finish: "Black" },
  "camelbak-podium-620--carbon": { w: 328, h: 935, finish: "Carbon" },
  "camelbak-podium-620--crystal-blue": { w: 330, h: 940, finish: "Crystal Blue" },
  "camelbak-podium-620--deep-fern": { w: 328, h: 933, finish: "Deep Fern" },
  "camelbak-podium-620--mercury-deep-sea": { w: 440, h: 552, finish: "Mercury Deep Sea" },
  "camelbak-podium-620--mercury-fog": { w: 440, h: 562, finish: "Mercury Fog" },
  "camelbak-podium-620--mercury-teal": { w: 440, h: 557, finish: "Mercury Teal" },
  "camelbak-podium-620--navy-blue": { w: 332, h: 939, finish: "Navy Blue" },
  "camelbak-podium-620--pink": { w: 328, h: 933, finish: "Pink" },
  "camelbak-podium-620--purpe": { w: 328, h: 940, finish: "Purpe" },
  "camelbak-podium-620--red": { w: 330, h: 940, finish: "Red" },
  "camelbak-podium-620--smoke": { w: 332, h: 946, finish: "Smoke" },
  "camelbak-podium-620--white-red": { w: 329, h: 939, finish: "White Red" },
  "canyon-endurace-cf-6": { w: 1040, h: 623, ground: 0.9888, rear: 0.2053, front: 0.7942, finish: "Milk Tea" },
  "canyon-endurace-cf-6--stealth": { w: 801, h: 480, ground: 0.9875, rear: 0.2054, front: 0.7934, finish: "Stealth" },
  "canyon-grizl-6": { w: 1054, h: 619, ground: 0.9887, rear: 0.2021, front: 0.7984, finish: "Milk" },
  "canyon-grizl-6--off-berry": { w: 812, h: 477, ground: 0.9874, rear: 0.2038, front: 0.7962, finish: "Off Berry" },
  "canyon-neuron-5": { w: 1115, h: 602, ground: 0.9867, rear: 0.1937, front: 0.8058, finish: "Doppio" },
  "canyon-neuron-5--aloe": { w: 858, h: 464, ground: 0.9849, rear: 0.1941, front: 0.8054, finish: "Aloe" },
  "canyon-precede-on-comfort-5": { w: 1039, h: 634, ground: 0.9874, rear: 0.1838, front: 0.8157, finish: "Anchor Grey" },
  "canyon-precede-on-comfort-5--light-yellow": { w: 800, h: 488, ground: 0.9877, rear: 0.1837, front: 0.815, finish: "Light Yellow" },
  "canyon-precede-on-comfort-5--moon-silver": { w: 800, h: 488, ground: 0.9877, rear: 0.1837, front: 0.815, finish: "Moon Silver" },
  "canyon-strive-on-cfr": { w: 1125, h: 627, ground: 0.9936, rear: 0.1764, front: 0.8098 },
  "fizik-kudo-mips": { w: 640, h: 759, finish: "Bronze" },
  "fizik-kudo-mips--black": { w: 440, h: 522, finish: "Black" },
  "fizik-kudo-mips--white": { w: 440, h: 527, finish: "White" },
  "fizik-tempo-argo-r3": { w: 640, h: 376 },
  "fizik-tempo-bondcush": { w: 572, h: 767 },
  "giant-control-mini-road": { w: 640, h: 355, finish: "Silver" },
  "giant-control-tower-1": { w: 130, h: 382 },
  "giant-defy-advanced-2": { w: 1200, h: 744, ground: 0.9898, rear: 0.2065, front: 0.7943, finish: "Spruce" },
  "giant-defy-advanced-2--abyss-black-chrome": { w: 900, h: 541, ground: 0.9908, rear: 0.2063, front: 0.7937, finish: "Abyss Black/Chrome" },
  "giant-escape-disc-2": { w: 804, h: 464, ground: 0.9784, rear: 0.2021, front: 0.8004, finish: "Dried Matcha" },
  "giant-escape-fender-set": { w: 640, h: 602 },
  "giant-flex-key-coil-10": { w: 474, h: 331 },
  "giant-gateway-sidecar": { w: 200, h: 383 },
  "giant-path-mips": { w: 640, h: 364, finish: "Matte Black" },
  "giant-podium-gel-gloves": { w: 255, h: 331, finish: "Black/Blue" },
  "giant-race-day-socks": { w: 237, h: 373 },
  "giant-recon-hl-900": { w: 235, h: 203 },
  "giant-recon-tl-100": { w: 271, h: 224 },
  "giant-relay-mips": { w: 495, h: 332, finish: "Gloss Black" },
  "giant-rev-pro": { w: 437, h: 287 },
  "giant-surelock-flex-combo-8": { w: 355, h: 325 },
  "giant-talon-1": { w: 772, h: 410, ground: 0.9829, rear: 0.2008, front: 0.7953 },
  "giant-talon-20-lite": { w: 772, h: 434, ground: 0.9839, rear: 0.1891, front: 0.8096 },
  "giant-tire-lever-set": { w: 88, h: 387 },
  "giant-transfer-long-sleeve-jersey": { w: 276, h: 320 },
  "giant-tubeless-tire-installation-tool": { w: 435, h: 260 },
  "giant-ultra-light-pedals": { w: 585, h: 484 },
  "giant-uniclip-seat-bag": { w: 414, h: 308 },
  "liv-devote-2": { w: 771, h: 425, ground: 0.9835, rear: 0.2088, front: 0.7925 },
  "liv-rev-mips": { w: 372, h: 204 },
  "liv-rosa-short-sleeve-jersey": { w: 208, h: 313 },
  "liv-zorya-long-finger-gloves": { w: 295, h: 290 },
  "maxxis-ikon-29x2-20": { w: 401, h: 776 },
  "maxxis-pursuer-700x28c": { w: 640, h: 702 },
  "sahoo-12-in-1-multi-tool": { w: 640, h: 451 },
  "sahoo-le-saddle-bag": { w: 640, h: 375 },
  "specialized-chisel-comp": { w: 1200, h: 670, ground: 0.9887, rear: 0.193, front: 0.8046 },
  "specialized-diverge-4-pro-ltd-sram-red-xplr": { w: 1200, h: 687, ground: 0.989, rear: 0.2034, front: 0.7974 },
  "specialized-p-4": { w: 1200, h: 702, ground: 0.9892, rear: 0.1958, front: 0.8018 },
  "specialized-sirrus-x-2-0": { w: 1200, h: 690, ground: 0.989, rear: 0.2009, front: 0.7959 },
  "specialized-tarmac-sl9-comp-shimano-105-di2": { w: 1200, h: 733, ground: 0.9897, rear: 0.2059, front: 0.7953 },
  "sram-xx-sl-eagle-transmission-chain": { w: 640, h: 596 },
  "topeak-cagemount": { w: 640, h: 821 },
  "trek-checkpoint-alr-5-gen-3": { w: 1200, h: 694, ground: 0.996, rear: 0.2051, front: 0.7955, finish: "Bronze Age" },
  "trek-checkpoint-alr-5-gen-3--fjord-blue-to-miami-green-fade": { w: 900, h: 521, ground: 0.995, rear: 0.203, front: 0.795, finish: "Fjord Blue to Miami Green Fade" },
  "trek-domane-al-2-gen-4": { w: 1200, h: 706, ground: 0.9951, rear: 0.2057, front: 0.7946, finish: "Crimson" },
  "trek-domane-al-2-gen-4--plasma-grey-pearl": { w: 900, h: 535, ground: 0.9855, rear: 0.206, front: 0.7943, finish: "Plasma Grey Pearl" },
  "trek-fx-2-gen-4": { w: 1200, h: 672, ground: 0.9948, rear: 0.2098, front: 0.8023, finish: "Matte Trek Black" },
  "trek-fx-2-gen-4--lava": { w: 900, h: 513, ground: 0.9949, rear: 0.2065, front: 0.8037, finish: "Lava" },
  "trek-marlin-6-gen-3": { w: 1200, h: 643, ground: 0.9924, rear: 0.2042, front: 0.7996, finish: "Green" },
  "trek-marlin-6-gen-3--lava": { w: 900, h: 477, ground: 0.9934, rear: 0.2013, front: 0.8042, finish: "Lava" },
  "trek-marlin-6-gen-3--purple": { w: 900, h: 473, ground: 0.9933, rear: 0.1984, front: 0.8033, finish: "Purple" },
  "trek-precaliber-20-7-speed": { w: 1200, h: 698, ground: 0.9914, rear: 0.1888, front: 0.8083 },
  "wahoo-elemnt-bolt-3": { w: 332, h: 570 },
  "wahoo-rpm-cadence-sensor": { w: 427, h: 347 },
};

/** The address of a cut-out. It changes with the pictures, so that a browser can keep them for a year. */
export const cutoutFile = (key: string, width?: number) => `/cutouts/${key}${width ? `-${width}` : ""}.webp?v=${import.meta.env.VITE_CUTOUTS}`;

/** The key of the cut-out that shows this colour, or undefined when there is no such photo. */
export function finishCutout(slug: string, finish: string | null | undefined) {
  if (!cutouts[slug]) return;
  if (!finish || (cutouts[slug].finish ?? finish) === finish) return slug;
  return Object.keys(cutouts).find((key) => key.startsWith(`${slug}--`) && cutouts[key].finish === finish);
}

// Which catalogue photos show the same colour as a cut-out, without the photo it was cut from.
// The catalogue itself says so for one bike only; these were checked by eye on 22 December 2026.
export const sameFinish: Record<string, RegExp> = {
  "bell-sidetrack-2": /matte-black-(?!front-left)/,
  "bell-sidetrack-2--blue": /blue-green-(?!front-left)/,
  "bell-sidetrack-2--orange": /orange-yellow-(?!front-left)/,
  "bell-sidetrack-2--white": /gloss-white-(?!front-left)/,
  "bell-sidetrack-2--yellow": /hi-viz-red-(?!front-left)/,
  "brompton-c-line-4-speed": /00UK_[^5]/,
  "brompton-electric-c-line-4-speed": /GGGG00UK_[^5]/,
  "brompton-g-line-8-speed": /28R077.*UK_[^6]/,
  "brompton-p-line-4-speed": /M4L0GGB00.*UK_[^5]/,
  "brompton-t-line-explore-12-speed": /UK_[^5]/,
  "fizik-kudo-mips": /1003d_[2-9]_/,
  "fizik-kudo-mips--black": /10010_[2-9]_/,
  "fizik-kudo-mips--white": /10020_[2-9]_/,
  "fizik-tempo-argo-r3": /detail/,
  "trek-checkpoint-alr-5-gen-3": /49946-a/,
  "trek-checkpoint-alr-5-gen-3--fjord-blue-to-miami-green-fade": /49946-c/,
  "trek-domane-al-2-gen-4": /41587-c-(?!primary)/,
  "trek-domane-al-2-gen-4--plasma-grey-pearl": /41587-b/,
  "trek-fx-2-gen-4": /40815-a/,
  "trek-fx-2-gen-4--lava": /40815-b/,
  "trek-marlin-6-gen-3--lava": /57365-c-(?!primary)/,
  "trek-marlin-6-gen-3--purple": /57365-d-(?!primary)/,
  "trek-precaliber-20-7-speed": /79834-a-(?!primary)/,
};

export type BikeCutout = Required<Omit<Cutout, "finish">>;

export function bikeCutout(key: string): BikeCutout | undefined {
  const { w, h, ground, rear, front } = cutouts[key] ?? {};
  if (w && h && ground && rear && front) return { w, h, ground, rear, front };
}
