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
