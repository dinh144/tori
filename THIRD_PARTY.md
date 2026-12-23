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

## VNPay logo

`frontend/public/brands/vnpay.svg` is VNPay's own logo from
<https://pay.vnpay.vn/images/brands/logo-en.svg>, downloaded on 22 December 2026. VNPay's
[integration page](https://sandbox.vnpayment.vn/apis/docs/thanh-toan-pay/pay.html) links to that
file. IDs, editor names and empty paths were removed; the drawing is unchanged. The mark belongs to
VNPAY and is not covered by the licenses above. Tori uses it only to label this payment method.

## Opening film

`frontend/src/film` and the posters in `frontend/public/film` are cut from three clips on Pexels, shortened,
cropped, slowed and recoloured. Pexels License, https://www.pexels.com/license/ (read 23 December 2026):
free to use and change, no credit required; the people and brands in a clip do not endorse the shop.

- Wheel close up: Samson Katt, https://www.pexels.com/video/close-up-of-a-bicycle-wheel-5228664/
- Rider from above: cottonbro studio, https://www.pexels.com/video/city-bird-s-eye-view-road-woman-4612892/
- Rider on the road: Pavel Danilyuk, https://www.pexels.com/video/a-cyclist-on-the-road-5789978/

## 3D models

The files in `frontend/public/models` were made for this project after the makers' product photos.
The products, names and marks on them belong to the brands. Sides that no photo shows are plain or estimated.

- Modelled in Blender for this project: `specialized-sirrus-x-2-0`, `giant-recon-hl-900`, `giant-illuminator-light-combo`.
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
