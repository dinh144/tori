PARTIAL: four faults are fixed on the branch; a fifth fix (memory of closed bikes) is ready as a patch and still has to be added

# 3D on weak phones and bad networks, 26 Dec 2026

**One fix is not on the branch.** A closed bike never left the memory. I found this after the single push that was allowed, so the tested fix is here as `closed-3d-bike-memory.patch`. To add it, on `claude/steady-3d-0104`:

```sh
git fetch origin cloud-report-1226-3d
git show origin/cloud-report-1226-3d:closed-3d-bike-memory.patch | git am
```

Branch `claude/steady-3d-0104`, one commit (`d11ec07b`) on `main` at `dd418bcc`. No pull request, merge or deploy.

All numbers come from a local stack: headless Chromium on a computer without a graphics card (software drawing), phone size 390 x 844. No real phone was used.

## Result per case

"Safe" means: the photo is visible, the buy button works, and there is a plain message where 3D failed.

| Case | Before | Now |
| --- | --- | --- |
| No WebGL | safe | safe |
| WebGL context lost | safe, 3D opens again on a press | same |
| Model missing (aborted, 404, or an HTML page in its place) | safe | safe |
| Model file cut off | safe | safe |
| Model never arrives | photo and buy button, but loading for ever and no failure message | **fixed**: message after 30 s without a byte, the next press tries again |
| Decoder cut off | same fault | **fixed**, same way |
| 3D code hangs, or the browser never answers the AR question | photo and buy button, loading for ever | limited to 30 s; the shared limit has a unit test, this case has no browser test |
| 3D code missing | safe | safe |
| Leaving the page while the model loads | the next page still started 4 decoder workers | **fixed**: 0 workers |
| Ten bikes one after another | at most 1 live WebGL context and 0 after leaving, but the shapes of every closed bike stayed: 3.7 MB after the first, 16.6 MB after ten and leaving | **fixed in the patch only**: 3.3 MB after ten and leaving |
| `/bench`: model never arrives | "Đang mở 3D…" for ever beside the drawing | **fixed**: "3D không khả dụng." after 30 s |
| `/bench`: opened and left 4 times | 4 live WebGL contexts | **fixed**: 0 |
| Reduced motion | photo stays, 3D only on a press | same |
| Keyboard | Enter opens 3D, focus is kept, arrow keys turn the bike | same |
| Tab in the background (simulated: no frames, page marked hidden) | does not draw, goes on when shown | same |
| AR impossible (no support, or the browser says no) | no AR button | same |
| AR code does not load | 3D works, no AR button | same |

The ten visits were nine different bikes, all drawn in 3D; Escape Disc 2 came twice. Neuron, Marlin, Grizl, Endurace and Defy open in a colour that has no model, so they show only the photo, by design.

## Numbers

Sirrus X 2.0, first visit, processor slowed 4 times on the slow profiles. One run each, before the change. After it, the 1.6 Mbit/s profile gave 4.6 s and 9.5 s, which is the same within the noise:

| Profile | Photo visible | 3D visible |
| --- | --- | --- |
| No limit | 0.4 s | 2.8 s |
| 1.6 Mbit/s, 150 ms | 4.8 s | 10.3 s |
| 400 kbit/s, 400 ms | 16.0 s | 29.8 s |

The model is asked for only after the photo has loaded, so 3D does not delay the photo.

- Requests: about 40 for the page, 1.2 MB. 3D is 5 of them, 496 KB: model 258, 3D library 153, decoder 63 + 13, viewer 9.
- The local server sends the model uncompressed. The live server is set to compress it: about 209 KB for this bike.
- Bike models: 97 to 353 KB, 24,900 to 57,500 triangles, textures at most 1024 px wide and under 1 MB of graphics memory.
- Gear models: 26 to 888 KB, some with large textures (below).

## Changes

- `live-model.ts`: one shared limit, 30 s without news. A slow download that still moves is never cut.
- `model-scene.tsx`: uses the limit, and stops the download and the decoder when the page is left.
- `bench-scene.js`: same limit, and releases its WebGL context.
- In the patch, `model-scene.tsx`: what the drawing leaves behind no longer holds the model, with one more browser test (it fails without the fix: 5.2 MB kept after three more visits).
- New tests on the branch: 1 unit test, 3 browser tests in `film.spec.ts` and 2 in `bench.spec.ts`, each on desktop and phone. Four of the five browser tests were seen failing on the old code. The fifth (bench memory) first failed on a wrong selector; the fault itself was measured with a script, 4 live contexts before and 0 after.

No new library, no model touched, `budget.spec` limits unchanged.

## Checks

- Type check: clean. Unit tests: 179 passed.
- 3D group (bench, content-policy, film, home, photo, shop): 200 passed, 6 skipped on the branch; 202 passed, 6 skipped with the patch.
- Budget and loading: 41 passed, 15 skipped. Budget alone with the patch: 15 passed, 15 skipped (it counts bytes on the phone size only). Staff catalogue and hotspot spec: 12 passed.
- Local runs used Node 22 and Chromium build 1243; the project asks for Node 24 and a newer Chromium. CI uses the project's versions.
- CI does not start on a push here, so I started it by hand for the branch, without the patch: all jobs green, https://github.com/dinh144/tori/actions/runs/51933611304

## What could be saved (nothing was changed)

Graphics memory is estimated as width x height x 4 bytes, plus a third for the smaller copies.

| Model | File | Largest texture | Graphics memory, all textures |
| --- | --- | --- | --- |
| wahoo-elemnt-bolt-3 | 888 KB, 730 of it textures | 960 x 1716 | 18.8 MB |
| wahoo-rpm-cadence-sensor | 330 KB, 288 textures | 2048 x 1480 | 20.6 MB |
| fizik-tempo-bondcush | 602 KB, 423 textures | 1280 x 768 | 18.0 MB |
| fizik-tempo-argo-r3 | 353 KB, 192 textures | 2080 x 1200 | 17.6 MB |
| giant-path-mips | 599 KB, 348 textures | 1024 x 1024 | 10.5 MB |
| giant-transfer-long-sleeve-jersey | 420 KB, 211 textures | 1024 x 1024 | 10.4 MB |
| sahoo-le-saddle-bag | 438 KB, 181 textures | 1078 x 909 | 10.3 MB |

- Halving both sides of a texture cuts its graphics memory to a quarter. Start with the two Wahoo models and the two Fizik ones.
- Chisel, Diverge and Tarmac carry 141 to 167 KB for one 660 x 68 picture each; Sirrus 89 KB. The same picture as a smaller file type would save most of it.
- `bench/city.glb` is 1,304 KB (465 KB compressed) because its shapes are not packed like those in `models/`.
- `pilot/*.glb` (4 files, 6 MB) and `bench/bell.glb` are not named in the source code. Check the live product data before removing them.

## Open points

1. Try it on a real weak Android phone and an iPhone. Memory there and AR were not tested.
2. On a very slow network the photo needs 16 s. That is the size of the page itself, not 3D.
3. While 3D loads by itself there is no loading text, only the photo and the button "Quay lại ảnh xe". This is how it was built; the failure message appears only at the end.
4. After a 3D failure `/bench` has no "try again" button, the visitor must reload.
5. Leaving `/bench` while it loads does not stop its download.

## Nội dung PR (tiếng Việt)

**Tiêu đề:** Giữ trang 3D ổn định trên máy yếu và mạng kém

**Thay đổi**

- Mô hình hoặc bộ giải nén không tải về được: sau 30 giây không nhận thêm dữ liệu, trang giữ ảnh xe và báo "Không tải được mô hình 3D. Bạn vẫn có thể xem ảnh xe." Bấm "Mở mô hình 3D" để thử lại. Mạng chậm nhưng vẫn đang tải thì không bị ngắt.
- Rời trang khi mô hình đang tải: trang sau không còn phải giải nén mô hình đó.
- (Khi đã thêm bản vá) Xe đã đóng không còn chiếm bộ nhớ: sau mười xe còn 3,3 MB thay vì 16,6 MB.
- Trang Ráp thử (`/bench`): cũng dừng chờ sau 30 giây và trả lại bộ nhớ đồ họa khi rời trang.

Không thêm thư viện, không đổi tệp mô hình, giữ nguyên giới hạn trong `budget.spec`.

**Đã kiểm tra**

- Kiểm tra kiểu, 179 unit test, các spec 3D, budget và loading đều đạt trên máy cục bộ.
- Đã thử: không có WebGL, mất WebGL, thiếu tệp, tệp bị cắt, tệp không về, mở mười xe liên tiếp, giảm chuyển động, bàn phím, tab chạy nền, máy không có AR.

**Chưa kiểm tra:** điện thoại thật và AR trên máy thật.
