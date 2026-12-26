PARTIAL

# Borrowed material and its credits (26/12/2026)

Branch `claude/credits-0104`, one commit 5f83b585 on `main` at dd418bcc. No pull request, merge or deploy. There is no AGENTS.md or CLAUDE.md; I followed README.md and CONTRIBUTING.md.
Facts come from the repository, its whole history and the package files. "Unknown" means none of these says it. This is a reading of licence texts, not legal advice.

**Short answer.** The credits that could be proven are now in `THIRD_PARTY.md`, the project's only credits file; the website has no credits page. For coursework nothing found forbids the use outright, but permission for the makers' product photos and logos is not recorded anywhere. Three 3D models may not be used by a real shop.

## Needs a decision by the owner (nothing was removed)
| # | Item | Where it is shown | Why it is doubtful |
| --- | --- | --- | --- |
| 1 | Models `giant-path-mips`, `sahoo-le-saddle-bag`, `giant-transfer-long-sleeve-jersey` | Their product pages | **Forbids commercial use.** nvdiffrast's licence allows only non-commercial research or evaluation. `THIRD_PARTY.md` already says "for coursework, not for a real shop" |
| 2 | 322 product photos (966 files with the small copies) and 202 cut-out files | Lists, product pages, home, journal covers, Android app | Source and day recorded for all 322; licence and permission: unknown. They belong to the brands and shops, and the cut-outs are changed copies |
| 3 | `og.png` | Picture of shared links | Contains Canyon's photo of the Grizl 6; same doubt as 2 |
| 4 | 13 brand logos | Home strip, product pages | Trade marks; permission unknown. CamelBak, Canyon and Shimano come from Wikimedia Commons, but the licence on those pages was not written down |
| 5 | `facebook-f.svg`, `google-g.svg` | Sign-in page | Facebook: Commons page recorded, licence not. Google: only the guidelines are recorded, the origin of the file is unknown |
| 6 | 4 models and 16 pictures in `public/pilot` | `/launch` ("Sample"), testers' menu in the Android app | Author and source unknown. The models were exported from Blender and added on 15/12 (0d3311d7); no file says who made them |
| 7 | 3 models and 10 pictures in `public/bench` | `/bench` | Same: author and source unknown (a9a9d817, f4c14ecd) |
| 8 | `giant-illuminator-light-combo` model | Its product page | Said to follow the maker's photo, but the catalogue holds no photo of it: which one is unknown |
| 9 | `frontend/e2e/sirrus.jpg`, `sirrus.glb` | Browser tests only | Source unknown |
| 10 | Android icons `ic_account`, `ic_back`, `ic_bike`, `ic_cart`, `ic_gear` | Android app | Source unknown |

If the team made 6, 7, 9 and 10 itself, one line in `THIRD_PARTY.md` settles them.

## Credits that are asked for and still missing
| What | Detail |
| --- | --- |
| Notices of the libraries on the live site | MIT, ISC and BSD want their notice to go with copies. The built JavaScript keeps only MapLibre's. Vite can write them all with `build.license` (off now); I did not change the build |
| A way to the credits | `THIRD_PARTY.md` is not linked from README.md or the site. The texts under `/licenses/` are served but not linked |
| The Android app | It shows no licence list. The font files carry their own licence; the Apache libraries' texts were not looked for in the APK |
| `embla-carousel-react`, `pmtiles`, `@react-three/fiber`, `@astryxdesign/core`, `@stylexjs/stylex` | The licence is named in package.json, but the package has no licence file to copy |
| `mobile/licenses/OFL-manrope.txt` | Says 2018, the font file in the app says 2019. Not changed |
| Tori itself | The repository has no licence of its own, so others get no right to reuse it. A choice for the team |

## Libraries
Direct ones with version, licence and author are in `THIRD_PARTY.md`. Summary:

| Part | Direct | Licences |
| --- | --- | --- |
| Website, shipped | 29 and 2 build packages whose code ships (`tailwindcss`, `class-variance-authority`) | MIT, except: `lucide-react` ISC; `maplibre-gl`, `pmtiles` BSD-3-Clause; the two fonts OFL-1.1; GSAP its own "no charge" licence; `class-variance-authority` Apache-2.0 |
| Website, build and test | 15 | MIT; Playwright, TypeScript, gltf-validator Apache-2.0; `@axe-core/playwright` MPL-2.0 |
| Server | 11 | MIT, BSD-3-Clause, `anthropic` Apache-2.0, `psycopg` LGPL-3.0-only (used unchanged as a package) |
| Server, tests | 11 | MIT, diff-cover Apache-2.0, Hypothesis MPL-2.0 |
| Android | 17 and 7 for tests | SceneView, Retrofit, OkHttp, Coil, Kotlin: Apache-2.0; JUnit EPL-1.0; Robolectric MIT; Roborazzi Apache-2.0 |

- **Android, unknown:** AndroidX, Compose, ARCore and the Android Gradle plugin. This session could not reach Google's package server. Two small packages, Retrofit's serialization converter and Coil's network part, were refused by Maven Central (too many requests); the table gives the licence of their main package.
- **Indirect website packages:** the unusual ones are Font Awesome icons (CC-BY-4.0, asks for credit), which come with the AR emulator. The build leaves that out and no trace of it is in the built files.
- **Indirect server packages:** permissive, plus `certifi` MPL-2.0 and `psycopg-binary` LGPL-3.0-only.
- **Copied code:** shadcn/ui (MIT), Dice UI (MIT), React Bits (MIT with Commons Clause: fine inside a shop, not for sale as components), Gradle start scripts (Apache-2.0). All credited.
- **Server images** Caddy, PostgreSQL, Python, Node and ImageMagick are used from their publishers; the repository does not record their licences.

## Pictures, models, fonts, video, texts
| Item | Source and author | Licence | Shown at | Credit |
| --- | --- | --- | --- | --- |
| Photos: Bell 29, CamelBak 15, Fizik 41, Trek 69, Bontrager 4, Wahoo 15, SRAM 7, Sahoo 7, Jett 8, Muc-Off 2, Rapha 2, Tubolito 2, Castelli 1, Schwalbe 1 | Ride Plus (rideplus.vn) | unknown | product pages and lists | yes, `source_url` each |
| Photos: Giant 26, Liv 5, Maxxis 2 | Giant Vietnam; giant-bicycles.com, liv-cycling.com | unknown | same | yes |
| Photos: Brompton 64, Canyon 15, Specialized 7, Topeak 4, Shimano 1 | the makers' sites | unknown | same | yes |
| Photos: Thule 3 | TL Vietnam | unknown | same | yes |
| `cutouts/drivetrain.webp` | part of Giant's photo of the Defy Advanced 2, Spruce (found by comparing the pictures) | unknown | home, workshop | **added** |
| 49 other models | the team, after makers' photos | marks belong to the brands | product pages, AR, app | yes |
| 2 pairs of gloves | from the outline and surface of the maker's photo | as the photos | product pages | yes |
| Opening film and posters | Pexels: Samson Katt, cottonbro studio, Pavel Danilyuk | Pexels License, no credit needed | home | yes |
| Manrope, Be Vietnam Pro | their project authors | OFL-1.1 | everywhere, app | **added** (texts were there) |
| Tori bird, favicons, app icons | the team | own | everywhere | yes |
| Map tiles, wards, streets, routes | OpenStreetMap, Protomaps, Geofabrik | ODbL-1.0 | delivery map | yes, also on the map |
| Provinces and wards | Thang Le Quoc | MIT | checkout | yes |
| Dollar rate | ExchangeRate-API | terms not in the repository | next to dollar prices, site and app | shown there; **added** to the file |
| 4 journal articles | the team; 13 sources listed at the end of the articles | not a copy as far as the files say; wording not compared with the sources | journal | yes, in each article |
| Warranty terms, size charts, weights, product facts | makers' and shops' pages, with address and day | facts; own summary for warranties | product pages, orders, size finder | **added** pointer to the files |
| Sound | none in the repository | | | |

## What changed
- `THIRD_PARTY.md`: fonts, three.js, remaining libraries, exchange rate and sources of texts added. Two statements corrected: `gsap.txt` holds a link and not the licence text; the cut-outs also come from shops, not only from makers.
- New in `frontend/public/licenses`: `maplibre.txt` and `apache-2.0.txt` (for the Draco decoder). Both licences ask for their text to go with the files.
- No page, picture or model was changed. The contributors table was left to the team.

## Checks
Type check clean, 178 unit tests passed, build passed (before the edit). CI run 51932968891 on 5f83b585 (started by hand, because a push alone starts none) was still running when this was written.
Every one of the 322 photo files has a catalogue entry with a source (330 entries, some share a file; the brand numbers above count entries), and all 54 product models are named in `THIRD_PARTY.md`.
The unmerged branches `dinh144/vnpay` and `nqv1208/assistant-vectors` also edit `THIRD_PARTY.md`; expect a small conflict there. Licence pages on the web were not opened, because facts had to come from the repository and packages.

## Pull request text
**Tiêu đề:** Bổ sung nguồn và giấy phép của những phần mượn

**Nội dung:**
- Ghi thêm vào `THIRD_PARTY.md`: hai phông chữ, three.js, các thư viện của trang web, máy chủ và ứng dụng Android, nguồn tỷ giá, nguồn bài viết và số liệu.
- Sửa hai chỗ chưa đúng: `gsap.txt` chỉ có đường dẫn tới giấy phép; ảnh tách nền lấy từ cả hãng lẫn cửa hàng.
- Thêm toàn văn giấy phép của MapLibre và Apache 2.0 (cho bộ giải nén Draco) vào `frontend/public/licenses`.
- Không đổi trang, ảnh hay mô hình 3D nào. Bảng thành viên để nhóm tự ghi.

**Cần trưởng nhóm quyết định:** ảnh sản phẩm và logo chưa có ghi nhận về quyền sử dụng; ba mô hình 3D chỉ được dùng cho bài học, không dùng cho cửa hàng thật; chưa rõ ai làm ảnh và mô hình trong `pilot` và `bench`.

**Đã kiểm tra:** kiểm tra kiểu và 178 unit test đều đạt. CI 51932968891 đang chạy.
