PARTIAL

# Fresh clone rehearsal (26/12/2026)

Branch `claude/fresh-clone-0104`, head `55bbc8e7`, from `main` at `dd418bcc`. No pull request, no merge, no deployment.
There is no AGENTS.md or CLAUDE.md, so I followed README.md and the guides it links to.

**Result:** the corrected guides lead from an empty folder to a working shop in 133 seconds, of which 113 are the optional sales history. All backend tests pass, and CI and the Android build on GitHub are green.
**Why PARTIAL:** the Android app could not be built on this machine, because it has no Android SDK and Google's download server is blocked here. The browser tests also ran only on GitHub.

## Steps
Clone 1 used the guides of `main`; clone 2 the corrected ones. Linux, 4 cores, Node 24.24, pnpm 12.30.1. Docker images and packages came over a fast connection, or from the cache in clone 2; allow more time at home. In clone 1 the sales history and the first walk through the shop ran beside the tests, so they were slower.

| Step | Clone 1 | Clone 2 |
| --- | --- | --- |
| Get the code | 3 s; no guide gave the command | 5.5 s |
| Copy `.env`, choose three passwords | Works | Works |
| Database (`docker compose up`) | 8 s | 3 s |
| Create the tables | 5 s | 3 s |
| Demo data | 3 s | 3 s |
| Sales history (`--activity`), optional | 164 s; the guide said about a minute | 113 s |
| Desk samples, optional | 2 s | 1 s |
| `pnpm install` | 2.4 s | 0.3 s |
| Start API and storefront | Works | Works |
| Sign in: customer, staff HCMC, staff Hanoi, administrator | Works, 2 s each | Works |
| Buy a bike with cash (Trek FX 2 Gen 4) | Works | Works |
| Book the workshop as a guest | Works | Works |
| Staff pages: 13 for each staff account, 30 for the administrator | All open without an error | All open without an error |
| Demo script: helmet with DEMO10, cash, return, refund | Works | Works |
| Demo script: revenue, change log, test ride, support chat, trade-in | Not tried | Works |
| ruff, format, mypy | Pass, 27 s | Pass in the working copy |
| `pnpm build`, `pnpm test` | Pass, 5 s and 3 s | Pass, 6 s and 5 s; 178 tests |
| Backend tests without a database | **44 failed, 52 errors** | Fixed: 1,231 passed, 1,470 skipped, 20 s (in the working copy) |
| Backend tests with a database | No steps in the guide; **3 failed, 8 errors**, 643 s | 2,701 passed, 659 s |
| Browser tests | Not tried | Cannot start here: the browser version they need is not installed. On GitHub: 1,776 passed, 30 skipped |
| Android build | **Fails here** after 21 s: no SDK, download server blocked | On GitHub: tests, lint, debug and beta build pass in 6.5 minutes |

A script in a real browser did the clicking. Its first run had wrong selectors of its own; those were no faults of the shop.

## What was wrong, and is corrected
| Where | Problem | Now |
| --- | --- | --- |
| README, CONTRIBUTING | No `git clone` command; README did not list Git | Added |
| README, CONTRIBUTING | `uvicorn --reload` watched about 9,000 Python files, packages included, and used a third to a half of a core all the time | `--reload-dir tori`: 90 files, about 1%; a change still reloads |
| README | A second clone in another folder named `tori` silently gets the database of the first | Explained, with the command |
| README, CONTRIBUTING | The test database was required, but not how to make it. Tests run where `.env` is loaded fail, because it sets `TORI_REFRESH_RATES=1` | A section "Checks and tests" with every command; it also names `pnpm test` |
| README | No link to the Android guide | Added |
| README | Asked to add the photo folder and volume to `compose.prod.yaml`, which has them already | Describes what is there |
| README, demo script | `--activity` takes about a minute | One to three minutes |
| Demo script | "Cỡ của bạn: S" is not what the page shows; passwords only "from the team leader" | Matches the page; local passwords are in `.env` |
| mobile/README | Not said how Gradle finds the SDK, nor where the APK is | Added |
| `.env.prod.example` | "Keep 0 until the cash screens are ready"; they are ready | The comment says what 0 and 1 do; the value is still 0 |
| Tests | `test_deposit.py`, `test_reviews.py` and one test of `fuzz/test_hooks.py` failed without a database, where the others skip | They skip too |

No shop code was changed. `.env.example` was right and is unchanged.
Two of the three failures of clone 1 with a database (interrupted restore) came from how I started that run in the background, not from the project.

## Checked in the guides
- Links inside the repository, headings and named project files: all exist.
- Ports 5173, 8000 and 5432, and the four demo accounts: match the code.
- Pictures: the guides have none.
- Outside links: only the uv page could be opened. The network here blocks Stripe, Docker, GitHub Docs and the brand and photo pages of THIRD_PARTY.md, so those are unchecked.
- DEPLOY.md was read, not run.

## Open points
1. **Build the Android app once on a computer with Android Studio.** The new lines about the SDK are written from the Gradle rules and were not tried.
2. **Decide if the public site takes cash.** The sample for the server has `TORI_CASH_ENABLED=0`. Without Stripe keys nobody can buy there, and the demo script needs cash.
3. **The saved API copy of the Android app is behind the shop.** The command in mobile/README adds 122 lines to `openapi.json` (for example the brand and colour filters). I did not commit that, because it belongs with a change to the app. The tests pass with the old copy.
4. USD prices could not be tried: the exchange-rate site is blocked here.
5. Windows and macOS were not tried.
6. Open the outside links once by hand.

CI: https://github.com/dinh144/tori/actions/runs/51934039648 (head `55bbc8e7`)
Android: https://github.com/dinh144/tori/actions/runs/51933243135 (on `ff753a7c`; the later commit changes only times in two guides)

## Văn bản PR

**Tiêu đề:** Sửa hướng dẫn cài đặt sau khi thử lấy code về từ đầu

Closes #

### Đã đổi gì
- README và CONTRIBUTING: thêm lệnh `git clone`; `uvicorn` chỉ theo dõi thư mục `tori` nên máy nhẹ hơn; README nói rõ khi có hai bản code cùng tên thư mục.
- README: thêm mục "Checks and tests" với đủ lệnh tạo database để chạy test, thêm liên kết tới hướng dẫn Android, sửa phần ảnh sản phẩm đã cũ.
- Kịch bản trình diễn: sửa thời gian chạy `--activity`, dòng chữ ở trang tìm cỡ và chỗ lấy mật khẩu ở máy cá nhân.
- `mobile/README.md`: cách chỉ đường dẫn Android SDK và nơi có tệp APK.
- `.env.prod.example`: sửa ghi chú về tiền mặt, giá trị vẫn là 0.
- Ba tệp test: bỏ qua khi không có database, như các test khác. Không đổi code của cửa hàng.

### Đã thử thế nào
- Lấy code về thư mục trống hai lần, lần hai theo hướng dẫn đã sửa: 133 giây là có cửa hàng chạy, kể cả 113 giây tạo lịch sử bán hàng.
- Đăng nhập cả bốn tài khoản demo, mua xe trả tiền mặt, đặt lịch xưởng, mở mọi trang nhân viên, đi hết câu chuyện chính của kịch bản.
- Test backend: 2.701 đạt. CI xanh, test trình duyệt 1.776 đạt. Bản Android build được trên GitHub.
- Chưa thử: build Android trên máy cá nhân, Windows, macOS.

### Trả lời thầy
- Phần này làm gì: giúp người mới lấy code về và chạy được cửa hàng chỉ bằng hướng dẫn.
- Dữ liệu đi từ đâu tới đâu: `.env.example` được chép thành `.env`; máy chủ và lệnh nạp dữ liệu demo đọc tệp này rồi ghi vào PostgreSQL trong Docker.
- Nếu lỗi thì sao: hướng dẫn ghi cách xử lý khi trùng cổng, trùng database hoặc cần làm lại từ đầu.

### Trước khi xin duyệt
- [x] Đã chạy kiểm tra trên máy trước khi chuyển PR khỏi dạng nháp
- [x] CI xanh (chạy tay trên nhánh, xem lại khi mở PR)
- [ ] Đã xem ở tiếng Việt và tiếng Anh, trên máy tính và điện thoại (không đổi giao diện)
- [x] Không có khóa, mật khẩu hay file môi trường
- [ ] Tôi giải thích được mọi dòng trong PR này
