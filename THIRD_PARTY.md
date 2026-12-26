# Third-party source

Tori imports individual components from the official shadcn/ui Base Nova registry
using `shadcn@4.24.1`. These sources use the MIT license.

| Component | Registry origin | License | Added |
| --- | --- | --- | --- |
| Button | https://ui.shadcn.com/r/styles/base-nova/button.json | MIT | 2026-12-16 |
| Switch | https://ui.shadcn.com/r/styles/base-nova/switch.json | MIT | 2026-12-16 |
| Input | https://ui.shadcn.com/r/styles/base-nova/input.json | MIT | 2026-12-16 |
| Native Select | https://ui.shadcn.com/r/styles/base-nova/native-select.json | MIT | 2026-12-16 |
| Toggle | https://ui.shadcn.com/r/styles/base-nova/toggle.json | MIT | 2026-12-16 |
| Toggle Group | https://ui.shadcn.com/r/styles/base-nova/toggle-group.json | MIT | 2026-12-16 |
| Sheet | https://ui.shadcn.com/r/styles/base-nova/sheet.json | MIT | 2026-12-16 |

The locally adapted styling uses Tori's Mineral / Citrus tokens.
[Upstream license](https://github.com/shadcn-ui/ui/blob/main/LICENSE.md)

MIT License

Copyright (c) 2023 shadcn

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

## Full Base Nova set

On 2026-12-16 the rest of the Base Nova components were added with
`shadcn@4.24.1 add --all`: every file in `frontend/src/components/ui`,
`frontend/src/hooks` and `frontend/src/lib/highlighter.tsx`. Same source and MIT
license as above. Icons come from `lucide-react` (ISC), animation classes from
`tw-animate-css` (MIT).

## Astryx design system

`@astryxdesign/core` 0.7.31 (MIT, Meta Platforms, https://github.com/meta/astryx) gives the
base styles and components, and `@stylexjs/stylex` 0.19.1 (MIT, Meta Platforms,
https://github.com/facebook/stylex) is its styling runtime. Both are npm packages pinned in
`frontend/package.json`; no source is copied. In `frontend/src/components/ui`, button, input,
textarea, native-select, checkbox, switch, toggle-group, badge, card, table, tabs, dialog,
alert-dialog, sheet and toast are Tori's own thin layer over Astryx and replace the shadcn/ui files of the same name. `frontend/src/theme.ts` holds Tori's own look.
`@astryxdesign/cli` 0.7.31 (MIT, same authors) looks up its components while developing and is not
shipped; `astryx init` is not used, because it writes instruction files into the repository.
The install scripts of both packages are refused in `frontend/pnpm-workspace.yaml`.

## Vietnamese provinces and wards

`frontend/src/provinces.json` and `backend/data/provinces.json` come from
[vietnamese-provinces-database](https://github.com/thanglequoc/vietnamese-provinces-database)
v5.2.0 (21 September 2026), file `json/full_json_generated_data_vn_units.json`.
Only codes and names are kept; `nearest_store` is added by Tori for the
demonstration delivery times. To update the checkout list, run:

```sh
jq -r '"[\n" + ([.[] | {code: (.CodeName | gsub("_"; "-")), name_vi: .FullName, name_en: .FullNameEn, wards: [.Wards[].FullName]} | tojson] | join(",\n")) + "\n]"' \
  full_json_generated_data_vn_units.json > frontend/src/provinces.json
```

MIT License, Copyright (c) 2021 Thang Le Quoc. The permission notice above applies.

## Motion on the home page

- GSAP 3.15.1 with ScrollTrigger, https://gsap.com. Standard "no charge" license, text in
  `frontend/public/licenses/gsap.txt`.
- Lenis 1.3.32, https://github.com/darkroomengineering/lenis. MIT license, text in
  `frontend/public/licenses/lenis.txt`.

## Opening film

`frontend/src/film` and the posters in `frontend/public/film` are cut from three clips on Pexels, shortened,
cropped, slowed and recoloured. Pexels License, https://www.pexels.com/license/ (read 23 December 2026):
free to use and change, no credit required; the people and brands in a clip do not endorse the shop.

- Wheel close up: Samson Katt, https://www.pexels.com/video/close-up-of-a-bicycle-wheel-5228664/
- Rider from above: cottonbro studio, https://www.pexels.com/video/city-bird-s-eye-view-road-woman-4612892/
- Rider on the road: Pavel Danilyuk, https://www.pexels.com/video/a-cyclist-on-the-road-5789978/

## 3D viewer

npm packages pinned in `frontend/package.json`; no source is copied.

- `@react-three/fiber` 9.8.2, https://github.com/pmndrs/react-three-fiber. MIT, by Paul Henschel (`license` and `author`
  of its package.json; the package holds no licence file).
- `@react-three/xr` 6.6.32, https://github.com/pmndrs/xr, with its core `@pmndrs/xr` 6.6.32. Its package.json points to the
  LICENSE file in the package, which has the MIT terms: Copyright 2024 Bela Bohlender, and for the core also
  Copyright 2023 Coconut Capital.

The permission notice at the top of this file has the same terms.

## 3D models

The files in `frontend/public/models` were made for this project after the makers' product photos.
The products, names and marks on them belong to the brands. Sides that no photo shows are plain or estimated.
`sahoo-le-saddle-bag` is scaled to the 240 mm length its dealer gives. `giant-path-mips`, `giant-transfer-long-sleeve-jersey` and
both pairs of gloves have no published size: they are not in real metres and are not offered in AR.
Their geometry is Draco-compressed (gltf-transform 4.5.1). `frontend/public/draco` holds the Draco decoder
(https://github.com/google/draco, Apache-2.0) as shipped with three.js 0.183.2.

- Modelled in Blender for this project: `specialized-sirrus-x-2-0`, `giant-recon-hl-900`,
  `giant-illuminator-light-combo`, `bontrager-handlebar-water-bottle-cage-clamp`, `brompton-c-line-4-speed`,
  `brompton-g-line-8-speed`, `camelbak-podium-620`, `canyon-neuron-5`, `canyon-precede-on-comfort-5`,
  `fizik-kudo-mips`, `fizik-tempo-argo-r3`, `fizik-tempo-bondcush`, `giant-control-mini-road`,
  `giant-control-tower-1`, `giant-escape-disc-2`, `giant-escape-fender-set`, `giant-flex-key-coil-10`,
  `giant-gateway-sidecar`, `giant-race-day-socks`, `giant-recon-tl-100`, `giant-surelock-flex-combo-8`,
  `giant-talon-20-lite`, `giant-tire-lever-set`, `giant-tubeless-tire-installation-tool`, `giant-ultra-light-pedals`,
  `maxxis-ikon-29x2-20`, `maxxis-pursuer-700x28c`, `sahoo-12-in-1-multi-tool`, `specialized-chisel-comp`,
  `specialized-p-4`, `sram-xx-sl-eagle-transmission-chain`, `topeak-cagemount`, `trek-fx-2-gen-4`,
  `trek-precaliber-20-7-speed`, `wahoo-elemnt-bolt-3`, `wahoo-rpm-cadence-sensor`, `brompton-electric-c-line-4-speed`,
  `brompton-p-line-4-speed`, `brompton-t-line-explore-12-speed`, `giant-talon-1`, `trek-marlin-6-gen-3`,
  `canyon-grizl-6`, `liv-devote-2`, `specialized-diverge-4-pro-ltd-sram-red-xplr`,
  `specialized-tarmac-sl9-comp-shimano-105-di2`, `canyon-endurace-cf-6`, `trek-checkpoint-alr-5-gen-3`,
  `trek-domane-al-2-gen-4`, `giant-defy-advanced-2`.
- Built from the outline and surface of the maker's photo: `liv-zorya-long-finger-gloves`, `giant-podium-gel-gloves`.
- Shape started from an image-to-3D model, then rebuilt and textured from the maker's photo:
  `giant-path-mips`, `sahoo-le-saddle-bag`, `giant-transfer-long-sleeve-jersey`. Tools used, none of them shipped here:
  TRELLIS.2, https://github.com/microsoft/TRELLIS.2 (MIT); nvdiffrast 0.4.0, https://github.com/NVlabs/nvdiffrast
  (NVIDIA Source Code License: non-commercial, research or evaluation only); DINOv3 weights,
  https://github.com/facebookresearch/dinov3 (DINOv3 License). These three models are for coursework, not for a real shop.

## Icons and share picture

`favicon.ico`, `apple-touch-icon.png` and `icon-*.png` in `frontend/public` are renders of
Tori's own bird mark (`favicon-32.svg`). `frontend/public/og.png` puts that mark and the name
in Manrope next to `cutouts/canyon-grizl-6.webp`, Canyon's product photo (see below; original
`source_url` for `canyon-grizl-6` in `backend/data/catalogue-real.json`).

## Product photos

The pictures in `frontend/public/cutouts` are the manufacturers' product photos with
the background removed. The pictures in `frontend/public/photos` are resized copies of the
makers' and shops' product photos; `backend/data/catalogue-real.json` records where each came
from (`source_url`). All of them belong to the brands and are not covered by the licenses above.

## Single parts borrowed from component registries

Each is one file of our own, cut down or rewritten from the source named; none was installed
as a package.

- `frontend/src/step-list.tsx` and `.checkout-steps` in `tokens.css`: the look of Dice UI `stepper`
  (indicator, separator, completed state).
- `frontend/src/file-drop.tsx` and the upload rows in `staff-product-photos.tsx`: the drop zone
  and progress bar of Dice UI `file-upload`, https://github.com/sadmann7/diceui. MIT License, Copyright (c) 2024 Sadman Sakib.
- `frontend/src/count-up.tsx` (after `CountUp`) and `frontend/src/name-loop.tsx` (after
  `LogoLoop`): React Bits, https://github.com/DavidHDev/react-bits. MIT + Commons Clause
  License Condition v1.0, Copyright (c) 2026 David Haz. They are part of the shop and are not
  to be sold as components.

Dice UI (MIT): Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal in the Software
without restriction, including without limitation the rights to use, copy, modify, merge,
publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to
whom the Software is furnished to do so, subject to the following conditions:

React Bits (MIT + Commons Clause): Permission is hereby granted, free of charge, to any person
obtaining a copy of this software and associated documentation files (the "Software"), to use,
copy, modify, merge, publish, and distribute the Software as part of an application, website,
or product, subject to the following conditions. You may not sell, sublicense, or redistribute
the components themselves, whether alone, in a bundle, or as a ported version.

Both: The above copyright notice and this permission notice shall be included in all copies or
substantial portions of the Software. THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF
ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR
COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION
OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR
THE USE OR OTHER DEALINGS IN THE SOFTWARE.

## Brand logos on the home page

The marks belong to their owners and are shown only to say which brands the shop sells. Files in
`frontend/public/brands/` were stripped of metadata, scripts and links; the home page draws them in one
colour. All fetched 2026-12-22.

- Brompton, `brompton.svg`: https://www.brompton.com/icons/brompton-logo-original.svg
- CamelBak, `camelbak.png`: https://commons.wikimedia.org/wiki/File:Logo_of_CamelBak_Products,_LLC.png
- Canyon, `canyon.svg`: https://commons.wikimedia.org/wiki/File:CanyonBicycles.svg (same mark as canyon.com)
- Fizik, `fizik.svg`: https://www.fizik.com/ (header)
- Giant, `giant.svg`: https://www.giant-bicycles.com/us (header)
- Liv, `liv.svg`: https://www.liv-cycling.com/us (header)
- Maxxis, `maxxis.svg`: https://www.maxxis.com/us/wp-content/themes/maxxis/assets/images/logo.svg
- Shimano, `shimano.svg`: https://commons.wikimedia.org/wiki/File:Shimano.svg
- Specialized, `specialized.svg`: https://www.specialized.com/us/en (header)
- SRAM, `sram.svg`: https://www.sram.com/en/sram (header)
- Topeak, `topeak.svg`: https://www.topeak.com/assets/front/images/common/site-logo-v2019-light.svg
- Trek, `trek.svg`: https://www.trekbikes.com/us/en_US/ (header)
- Wahoo, `wahoo.png`: https://www.wahoofitness.com/media/logo/default/wahoo-fitness-logo-header.png

## Map of the simulated delivery

The map runs without any outside service. `frontend/map/build.sh` makes its files again.

| Part | Version | Origin | License |
| --- | --- | --- | --- |
| MapLibre GL JS | 6.23.1 | https://github.com/maplibre/maplibre-gl-js | BSD-3-Clause |
| pmtiles | 4.5.0 | https://github.com/protomaps/PMTiles | BSD-3-Clause |
| Map tiles, `frontend/public/map` | Protomaps basemap build 2026-12-22 | https://build.protomaps.com | ODbL 1.0, © OpenStreetMap contributors |
| Ward centres and streets | Geofabrik extract of Vietnam, 2026-12 | https://download.geofabrik.de/asia/vietnam.html | ODbL 1.0, © OpenStreetMap contributors |
| Routes, `backend/data/delivery-routes.json` | made once with Valhalla 3.9.3 | https://github.com/valhalla/valhalla | tool MIT, data ODbL 1.0 |

Tools used only to make the files: go-pmtiles 1.31.2 (BSD-3-Clause), tippecanoe 2.79.0
(BSD-2-Clause), osmium-tool 1.18.0 (GPL-3.0). None of them is part of the site.

## Sign-in provider marks

- Google, `frontend/public/google-g.svg`: multicolor "G" mark per Google Identity branding guidelines, https://developers.google.com/identity/branding-guidelines
- Facebook, `frontend/public/facebook-f.svg`: official 2023 Facebook icon fetched 2026-12-24 from Wikimedia Commons, https://commons.wikimedia.org/wiki/File:2023_Facebook_icon.svg

## Search in the assistant

The assistant compares questions by meaning with
[multilingual-e5-small](https://huggingface.co/intfloat/multilingual-e5-small)
by intfloat, MIT license, revision `614241f`, in its 8-bit ONNX version. The file
is downloaded, not stored in this repository. The vectors are kept and compared in
PostgreSQL by [pgvector](https://github.com/pgvector/pgvector), PostgreSQL License,
from its official Docker image. Added 2026-12-23.
