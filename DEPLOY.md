# Đưa Tori lên máy chủ

Từ một máy Ubuntu trống tới trang chạy thật. Lần đầu mất khoảng một giờ, phần lớn là chờ cài và build.
Một người chạy các lệnh này. Đừng đưa mật khẩu, khóa hay tệp `.env.prod` vào chat, issue hay ảnh chụp.

## 1. Chuẩn bị máy

- Ubuntu 24.04, ít nhất 2 vCPU, 4 GB RAM, 80 GB đĩa. Gắn IP tĩnh **trước** khi đăng ký địa chỉ với bất kỳ dịch vụ nào.
- Mở tường lửa ở trang quản lý của nhà cung cấp (không dùng `ufw`, vì Docker đi vòng qua nó): TCP 80, TCP 443, UDP 443. Cổng SSH 22 chỉ mở cho IP của người quản trị.

Đăng nhập SSH rồi thêm 4 GB swap, vì lúc build cần nhiều bộ nhớ hơn lúc chạy:

```sh
sudo fallocate -l 4G /swapfile && sudo chmod 600 /swapfile
sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
free -h
```

Cài Docker theo [hướng dẫn chính thức](https://docs.docker.com/engine/install/ubuntu/):

```sh
sudo apt update && sudo apt install -y ca-certificates curl git
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
sudo tee /etc/apt/sources.list.d/docker.sources <<EOT
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: $(. /etc/os-release && echo "${UBUNTU_CODENAME:-$VERSION_CODENAME}")
Components: stable
Architectures: $(dpkg --print-architecture)
Signed-By: /etc/apt/keyrings/docker.asc
EOT
sudo apt update
sudo apt install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo usermod -aG docker "$USER"
```

Thoát SSH rồi vào lại để quyền Docker có hiệu lực. `docker run --rm hello-world` chạy được là xong.

## 2. Lấy code bằng khóa chỉ đọc

```sh
ssh-keygen -t ed25519 -N '' -C tori-server -f ~/.ssh/tori_deploy
cat ~/.ssh/tori_deploy.pub
```

Trưởng nhóm mở kho trên GitHub: **Settings → Deploy keys → Add deploy key**, dán dòng vừa in ra, **không** đánh dấu "Allow write access". Rồi trên máy chủ, thay `REPO` bằng tên kho của nhóm:

```sh
REPO=<tài-khoản>/<kho>
sudo install -d -o "$USER" -g "$USER" /srv/tori
git clone -c core.sshCommand="ssh -i ~/.ssh/tori_deploy -o IdentitiesOnly=yes" "git@github.com:$REPO.git" /srv/tori
cd /srv/tori
```

Khi SSH hỏi, so dấu vân tay với [trang của GitHub](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/githubs-ssh-key-fingerprints) rồi mới gõ `yes`.

## 3. Cấu hình

Thay `IP` bằng IP tĩnh của máy. Nếu có tên miền riêng đã trỏ về IP này thì đặt thẳng `SITE=ten-mien-cua-nhom`.

```sh
IP=<ip-tĩnh>
SITE="${IP//./-}.sslip.io"
install -m 600 .env.prod.example .env.prod
sed -i "s/replace-with-hostname.sslip.io/$SITE/; s/replace-with-a-long-random-url-safe-password/$(openssl rand -hex 24)/" .env.prod
getent hosts "$SITE"
```

Dòng cuối phải in ra đúng IP của máy. Mật khẩu cơ sở dữ liệu đã được tạo ngẫu nhiên, không cần gõ. Các khóa dịch vụ để trống cũng chạy được, thêm sau ở bước 6.

## 4. Chạy lần đầu

```sh
./deploy.sh origin/main
curl --fail "https://$SITE/api/health"
```

Thấy `Active release: ...` và `{"status":"ok"}` là trang đã chạy, có HTTPS. Mở `https://<SITE>` trên điện thoại dùng 4G để thử.

Cửa hàng lúc này còn trống. Nạp danh mục xe và tồn kho giả lập, chỉ một lần, chỉ cho trang trình diễn:

```sh
docker compose -p tori-prod --env-file .env.prod -f compose.prod.yaml exec api python -m tori.demo
```

Máy đã có đơn hàng thì chỉ thêm các bài nhật ký còn thiếu (không sửa bài đã có):

```sh
docker compose -p tori-prod --env-file .env.prod -f compose.prod.yaml exec api python -m tori.demo --journal-only
```

### Dữ liệu mẫu cho xe cũ, lịch đạp và bình chọn / Samples for pre-owned bikes, rides and ballots

Trên máy chủ, sao lưu cơ sở dữ liệu trước, rồi chạy `add` để thêm các mục có nhãn **Mẫu**. Lệnh `status` liệt kê các mục mẫu. Chạy `remove` để xóa các mục chưa được khách sử dụng. Lệnh báo tên các mục được giữ lại vì khách đã dùng: bình chọn, đăng ký, giỏ hàng, mục yêu thích, câu hỏi, giữ chỗ hoặc đơn hàng. Khách mua được xe mẫu như xe cũ khác; đơn đó có trong báo cáo doanh thu.

On the server, back up the database first, then run `add` to publish entries labelled **Sample**. Run `status` to list them. Run `remove` to delete untouched samples. It names the entries it keeps because a customer used them: votes, sign-ups, carts, favourites, questions, reservations or orders. A customer can buy a sample bike like any pre-owned bike, and that order is in the revenue report.

```sh
cd /srv/tori
./backup.sh
docker compose -p tori-prod --env-file .env.prod -f compose.prod.yaml exec api python -m tori.showcase add
docker compose -p tori-prod --env-file .env.prod -f compose.prod.yaml exec api python -m tori.showcase status
# Khi cần xóa / When ready to remove
docker compose -p tori-prod --env-file .env.prod -f compose.prod.yaml exec api python -m tori.showcase remove
```

Muốn trang trình diễn trông như đã bán được một thời gian (danh sách đơn, lịch xưởng, sổ kho có dữ liệu), chạy thêm lệnh sau, sau lệnh nạp ở trên. Chỉ dùng cho trang trình diễn, không bao giờ cho cửa hàng thật:

```sh
./backup.sh
docker compose -p tori-prod --env-file .env.prod -f compose.prod.yaml exec api python -m tori.demo --activity
```

- Nếu cơ sở dữ liệu đã có đơn, lịch xưởng, cuộc trò chuyện hỗ trợ hay xe cũ đổi mới của khách thật (email không phải `@demo-activity.test`), lệnh dừng và không đổi gì; chỉ có tài khoản khách thì không sao. Muốn thêm vẫn được thì ghi thêm `--allow-orders`, sau khi đã sao lưu.
- Lệnh tạo 400 đơn trả tiền mặt của 60 khách trong 26 tuần (nhận tại cửa hàng và giao hàng thu tiền), mỗi đơn đi tới một kết quả: đã nhận, đã giao đúng hẹn hay trễ hẹn, vắng nhà lần đầu, đang chờ, khách hủy, khách không nhận, trả hàng và hoàn tiền. Thêm 30 lịch kiểm tra xe miễn phí ở xưởng và các lần nhập kho đủ cho số đơn đó, nên không sản phẩm nào hết hàng vì các đơn này.
- `--until 2026-12-25` đặt ngày cuối của lịch sử (mặc định là hôm nay), `--seed` đổi bộ số ngẫu nhiên, `--orders` đổi số đơn. Cùng ba giá trị này thì ra cùng một lịch sử. Khi chạy lại, hãy ghi đúng ba giá trị của lần đầu. Nếu `--seed`, `--orders` hay danh mục hàng đang bán làm lịch sử khác với các đơn và lần nhập kho demo đã có, lệnh dừng trước khi ghi và không đổi gì.
- Khách và nhân viên đều là người giả, email `@demo-activity.test`. Mật khẩu được tạo ngẫu nhiên mỗi lần chạy và không được in ra, nên không ai đăng nhập bằng các tài khoản này. Không có lượt bán nào được thêm ngoài các đơn này. Lệnh thêm khoảng 80 đánh giá mẫu của các khách đã nhận hàng; mỗi đánh giá mang nhãn “Đánh giá mẫu” và không tính vào điểm số sao.
- Lệnh cũng thêm lượt xem trang giả cho 30 ngày trước ngày cuối, để cách sắp xếp "Phổ biến nhất" có dữ liệu. Đơn và lượt xem demo chỉ được tính vào cách sắp xếp này khi đặt `TORI_DEMO_SHOP=1` trong `.env.prod`; mặc định là 0. Các dòng này có `demo = true` trong bảng `product_views`, tách khỏi lượt xem thật; chạy lại không thêm gì. Khách không bao giờ thấy số lượt xem hay số đã bán. Muốn bỏ: `DELETE FROM product_views WHERE demo`.
- Không gửi thư nào: thư tới `@demo-activity.test` được đánh dấu xong mà không gửi. Không gọi Stripe hay cổng thanh toán nào.
- Đơn được tạo bằng tiền mặt ngay cả khi máy chủ đặt `TORI_CASH_ENABLED=0`; lệnh chỉ bật tiền mặt bên trong chính nó, khách vẫn không thấy lựa chọn tiền mặt.
- Sau các đơn là đời sống của những xe đã bán: số khung `DEMO-…`, lần kiểm tra khi giao xe, 25 lần sửa (chỉ có tiền công, vì phụ tùng cần bằng chứng lắp vừa đã được duyệt), 6 yêu cầu bảo hành, 10 cuộc trò chuyện hỗ trợ và 5 xe cũ đổi mới, ở nhiều trạng thái khác nhau.
- Mọi thứ trên được lùi ngày theo đúng thứ tự: đặt, trả tiền, giao xe, sửa, bảo hành. Đơn còn đang chờ mang ngày đặt từ một đến bốn ngày trước; hạn nhận vẫn ở tương lai, như 30 lịch xưởng. Nhật ký quản trị, nhật ký giao xe, số khung và sổ điểm bị cơ sở dữ liệu chặn sửa, nên vẫn mang ngày chạy lệnh.
- Cửa hàng đã chạy bản cũ của lệnh này (lịch sử 60 ngày) không nâng lên lịch sử mới được: sổ và nhật ký cũ không sửa hay xóa được, và các mã đơn trùng nhau. Lệnh dừng, không đổi gì. Muốn có lịch sử mới thì sao lưu, tạo cơ sở dữ liệu mới, chạy `alembic upgrade head`, `python -m tori.demo` rồi `python -m tori.demo --activity`. Nếu cửa hàng đã có khách thật thì giữ nguyên dữ liệu cũ.
- Vì lần nhập kho demo mang ngày đã lùi (trước tuần đầu và trước tuần thứ 14 của lịch sử), trong sổ kho chúng đứng trước những lần nhập, xuất kho thật ghi sau ngày đó, kể cả những lần đã ghi trước khi chạy lệnh. Khi đối chiếu sổ kho, đừng đọc thứ tự dòng như thứ tự nhập thật.
- Đơn dùng chỗ thật: các đơn đang chờ nhận giữ chỗ trong các khung giờ nhận hàng sắp tới (mỗi khung 10 chỗ), và 30 lịch xưởng chiếm giờ thật từ 2 đến 15 ngày tới.
- Chạy lại lệnh không thêm gì, chỉ làm nốt các đơn mà lần chạy trước bị dừng giữa chừng. Đơn đang chờ nhận được tính là xong ngay khi tạo, kể cả khi máy chủ đã tự hủy vì quá hạn giữ chỗ, nên chạy lại không coi chúng là dừng giữa chừng. Nếu lệnh in cảnh báo kèm danh sách đơn và thoát với lỗi, các đơn đó chưa tới kết quả dự định. Nếu cảnh báo ghi `skipped`, các mã đó đã bị một đơn hay lịch không do lệnh tạo dùng trước, nên lệnh để nguyên và bỏ qua chúng. Lịch xưởng rơi vào giờ đã kín hay ngày đóng cửa có cảnh báo `skipped` riêng, ghi rõ giờ xưởng kín hoặc đóng cửa. Đơn bị dừng giữa chừng rồi bị máy chủ tự hủy khi quá hạn (hàng đã trả về kho) được để nguyên ở trạng thái hủy, không tính là lỗi; lệnh in một dòng báo số đơn đó. Dữ liệu này không xóa gọn được (sổ kho, nhật ký chỉ ghi thêm), nên hãy sao lưu trước như dòng `./backup.sh` ở trên.

Chạy xong, khóa tài khoản quản trị và hai tài khoản nhân viên giả (trang quản trị chưa có nút khóa tài khoản):

```sh
docker exec tori-prod-postgres-1 sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "UPDATE users SET active = false WHERE lower(email) LIKE '"'%@demo-activity.test'"' AND role IN ('"'admin'"', '"'staff'"')"'
```

Phải in `UPDATE 3`. Sau đó chạy lại `--activity` vẫn xong bình thường nếu không còn gì phải làm (đơn đang chờ nhận đã bị hủy vì quá hạn không tính là việc còn dở). Nếu còn việc cần tới tài khoản nhân viên giả (nhập kho, làm nốt đơn bị dừng giữa chừng), lệnh dừng với thông báo `Could not sign in as ...`: mở khóa ba tài khoản (`active = true`), chạy lại, rồi khóa lại như trên.

Cửa hàng đã nạp từ bản cũ (ảnh còn trỏ tới trang của hãng) thì chạy lại lệnh trên một lần sau khi cập nhật: chỉ phần ảnh đổi sang ảnh của Tori, không thêm hàng. Nếu cửa hàng đã có đơn, thêm `--allow-orders` vào cuối lệnh. Lệnh này cũng ghi lại đủ tên cỡ bị cắt của mũ Bell Sidetrack II (`UY (50` thành `UY (50 - 57cm)`); chạy nhiều lần vẫn cho cùng kết quả.

Câu trả lời của trợ lý nạp riêng, chạy lại sau mỗi lần cập nhật cũng được (câu nhân viên đã sửa thì giữ nguyên):

```sh
docker compose -p tori-prod --env-file .env.prod -f compose.prod.yaml exec api python -m tori.demo --answers-only
```

Không bao giờ nạp các tệp `frontend/e2e/*.sql`: chúng tạo tài khoản có mật khẩu ai cũng đọc được trong kho code.

**Tài khoản quản trị đầu tiên.** Bật đăng nhập Google ở bước 6, đăng nhập trang một lần bằng tài khoản Google của bạn, rồi chạy (thay email):

```sh
docker exec tori-prod-postgres-1 sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "UPDATE users SET role = '"'admin'"' WHERE email = '"'admin@example.test'"' AND email_verified_at IS NOT NULL"'
```

Phải in `UPDATE 1`. Quản trị viên và nhân viên nên đăng nhập bằng Google. Người có quyền đọc hộp thư thử Mailtrap có thể dùng liên kết đặt lại mật khẩu được gửi vào đó. Chỉ trưởng nhóm giữ quyền vào hộp thư.

## 5. Sao lưu hằng đêm và dọn đĩa

`crontab -e`, thêm hai dòng:

```cron
0 2 * * * cd /srv/tori && ./backup.sh
0 3 * * 0 docker builder prune -f --filter until=168h
```

Mỗi bản sao lưu là một tệp `.tar` trong `.tori-deploy/backups/`, gồm cơ sở dữ liệu và ảnh sản phẩm. Mỗi lần đưa bản mới lên cũng tự sao lưu trước. Máy giữ 7 bản mới nhất, và bản cuối cùng của mỗi ngày trong 7 ngày gần nhất có sao lưu. Các tệp này nằm cùng ổ đĩa với trang, nên hãy chép một bản ra máy khác:

```sh
scp ubuntu@<ip-tĩnh>:/srv/tori/.tori-deploy/backups/<tệp>.tar .
```

Bản sao lưu **không** có tệp `.env.prod`. Trưởng nhóm giữ riêng một bản của tệp đó trong trình quản lý mật khẩu; mất nó là phải tạo lại mọi khóa dịch vụ.

Không ai được báo khi bản sao lưu hằng đêm bị lỗi. Mỗi tuần xem một lần, tệp đầu tiên phải là của đêm qua (giờ UTC trong tên tệp):

```sh
ls -t .tori-deploy/backups | head -n 3
```

## 6. Bật từng tính năng

### Khóa lưu trữ xác minh hai bước / Two-step storage key

- **Tiếng Việt.** Hệ thống mặc định đóng đăng ký xác minh hai bước. Phát hành bản Android và bản cài đặt quầy có hỗ trợ xác minh hai bước, rồi xác nhận nhân viên đã cập nhật. Sau đó đặt `TORI_TWO_STEP_ENROLLMENT=on` trên mọi bản sao API. Tắt đăng ký vẫn yêu cầu tài khoản đã đăng ký hoàn tất bước xác minh khi đăng nhập.
- **English.** Two-step enrollment is closed by default. Distribute the Android and counter installers that support two-step verification and confirm staff have updated. Then set `TORI_TWO_STEP_ENROLLMENT=on` on every API replica. Closing enrollment still requires enrolled accounts to complete verification at sign-in.

- **Tiếng Việt.** Chạy `alembic upgrade head` theo quy trình triển khai thông thường. Tạo khóa bằng `python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode("ascii"))'` trong môi trường API tin cậy. Đặt `TORI_TWO_STEP_KEY` trong `.env.prod`, dùng cùng một khóa trên mọi bản sao API rồi tạo lại dịch vụ API. Giữ khóa ngoài Git và nhật ký, đồng thời sao lưu riêng với cơ sở dữ liệu. Nếu thiếu khóa, hệ thống ẩn phần thiết lập và tài khoản đã bật xác minh vẫn có thể dùng mã khôi phục. Khôi phục khóa cũ để dùng lại mã từ ứng dụng xác thực. Quản trị viên có thể đặt lại xác minh cho nhân viên trong trang quản lý tài khoản.
- **English.** Run `alembic upgrade head` through the normal deployment process. Generate a key with `python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode("ascii"))'` in a trusted API environment. Set `TORI_TWO_STEP_KEY` in `.env.prod`, use the same key on every API replica, then recreate the API service. Keep the key out of Git and logs and back it up separately from the database. If the key is missing, enrollment is hidden and enrolled accounts can still use recovery codes. Restore the original key to resume using authenticator codes. Admins can reset two-step verification for staff from the user management page.

- **Tiếng Việt.** Nếu không còn quản trị viên nào đăng nhập được vì mất thiết bị xác thực và đã dùng hết mã khôi phục, người vận hành máy chủ dùng lại lệnh ở mục **Tài khoản quản trị đầu tiên**. Thay email ví dụ bằng email đã xác minh của một tài khoản khách hàng đang hoạt động do chủ cửa hàng kiểm soát. Khi lệnh báo `UPDATE 1`, đăng nhập lại bằng tài khoản vừa được cấp quyền và kiểm tra trang quản trị. Bật xác minh hai bước cho tài khoản này và cất mã khôi phục riêng với thiết bị xác thực.
- **English.** If no admin can sign in after losing their authenticator device and using all recovery codes, the server operator can reuse the command in **Tài khoản quản trị đầu tiên** (First admin account). Replace the example email with the verified email of an active customer account controlled by the shop owner. After the command reports `UPDATE 1`, sign in again with the promoted account and open the admin page. Enable two-step verification for that account and store its recovery codes separately from the authenticator device.

The internal CopilotKit chat transport is off by default. Set `TORI_CHAT_RUNTIME=on` (or `off`) in `.env.prod` and recreate only the API from the active release's Compose file with `up -d --no-deps --no-build --pull never api`. If the runtime fails, FastAPI continues the same answer directly without running it twice. The runtime has no published port, no external network, and no enabled telemetry, channels, or inspector. FastAPI admits at most four simultaneous runtime streams, one per visitor address (IPv6 `/64`).

Các công cụ trong khung chat của cửa hàng có công tắc riêng và mặc định tắt. Khi chủ cửa hàng đồng ý, đặt `TORI_CHAT_SHOP_TOOLS=on` cùng với `TORI_CHAT_RUNTIME=on`, rồi tạo lại API như trên. Khi bật, khách có thể chọn ảnh JPEG/PNG (tối đa 4 MiB và 4096 pixel mỗi chiều) và mở các trang cửa hàng mà không thay đổi dữ liệu, với tùy chọn Hoàn tác. API gửi ảnh JPEG đã xóa siêu dữ liệu và thu nhỏ đến nhà cung cấp AI đã cấu hình; Tori không lưu ảnh hoặc cuộc trò chuyện có ảnh vào lịch sử chat. Hai điểm cuối API dùng chung các giới hạn chat và ngân sách mô hình hiện có. Tắt công tắc công cụ chat để trở về khung chat ban đầu.

Mở `nano .env.prod`, điền dòng cần bật, lưu lại rồi chạy:

```sh
./deploy.sh "$(head -n 1 .tori-deploy/active)"
```

Lệnh này giữ nguyên phiên bản đang chạy, chỉ áp dụng cấu hình mới. Dùng khóa **thử nghiệm** (test, sandbox) cho thanh toán. Cấu hình thư thật nằm bên dưới.

| Tính năng | Điền vào `.env.prod` | Đăng ký ở trang dịch vụ |
|---|---|---|
| Thẻ Stripe | `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `VITE_STRIPE_PUBLISHABLE_KEY` | Webhook `https://<SITE>/api/webhooks/stripe` |
| Chuyển khoản VietQR (SePay chế độ thử) | `TORI_BANK_BIN`, `TORI_BANK_NAME`, `TORI_BANK_ACCOUNT`, `TORI_BANK_HOLDER`, `SEPAY_WEBHOOK_SECRET`; không bắt buộc: `SEPAY_API_TOKEN`. `TORI_BANK_ACCOUNT` phải là tài khoản ảo của chế độ thử (`SBSEPAY` và 12 ký tự) | Webhook `https://<SITE>/api/webhooks/sepay`, kiểu HMAC-SHA256, JSON |
| Hộp thư thử | `MAILTRAP_API_TOKEN`, `MAILTRAP_SANDBOX_ID` | |
| Đăng nhập Google | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | `https://<SITE>/api/auth/google/callback` |
| Đăng nhập Facebook | `FACEBOOK_APP_ID`, `FACEBOOK_APP_SECRET` | `https://<SITE>/api/auth/facebook/callback` |
| Trợ lý | `ANTHROPIC_API_KEY` | Đặt hạn mức chi tiêu cho khóa |
| Thông báo đẩy | `VAPID_PRIVATE_KEY`, `VAPID_SUBJECT` | Tạo khóa bằng lệnh bên dưới |

Tạo khóa VAPID (chỉ chạy một lần, dán kết quả vào `VAPID_PRIVATE_KEY`):

```sh
docker compose -p tori-prod --env-file .env.prod -f compose.prod.yaml exec api python -c "from cryptography.hazmat.primitives.asymmetric.ec import generate_private_key, SECP256R1; from base64 import urlsafe_b64encode; k=generate_private_key(SECP256R1()); print(urlsafe_b64encode(k.private_numbers().private_value.to_bytes(32,'big')).rstrip(b'=').decode())"
```

`VAPID_SUBJECT` là email liên hệ dạng `mailto:ban@gmail.com` hoặc địa chỉ trang. Không có thì để trống, dùng `APP_ORIGIN`.

### Gửi thư thật / Real email delivery

1. Triển khai bản đã nêu Gmail của Google trên trang Quyền riêng tư, vẫn dùng Mailtrap. Trước khi bật SMTP, chạy lệnh kiểm tra bên dưới và chỉ làm tiếp khi nó in `OK`. Sau đó tạm dừng `api`, `payment-worker` và `mail-worker` trong thời gian bảo trì, rồi chạy truy vấn bên dưới. Với mỗi thư đang chờ, quyết định rõ sẽ gửi hay hủy. Nếu còn thư chưa được duyệt, khởi động lại ở chế độ Mailtrap để xử lý rồi kiểm tra lại. Đối soát thư `unknown` riêng: trang quản trị "Thư gửi thất bại" hiện chúng là "chưa rõ đã gửi hay chưa", và gửi lại có thể làm khách nhận hai thư. Dòng `stock_alert` là yêu cầu báo có hàng chưa xếp hàng: khi hàng về, thư thật sẽ tự gửi. Muốn hủy một yêu cầu, xóa bằng chứng của nó: `DELETE FROM mail_proofs WHERE id = (SELECT proof_id FROM stock_alerts WHERE id = '<id>');`.
2. Điền đủ `TORI_SMTP_HOST` (`smtp.gmail.com`), `TORI_SMTP_PORT` (`587`, STARTTLS), `TORI_SMTP_USER`, `TORI_SMTP_PASSWORD` (mật khẩu ứng dụng Google) và `TORI_SMTP_FROM` (địa chỉ gửi đã xác minh). Giới hạn quyền đọc tệp (`chmod 600 .env.prod`). Đặt hạn mức phù hợp với tài khoản, kể cả thư gửi ngoài Tori. Mặc định là 10 lần thử mỗi phút và 100 lần trong 24 giờ trượt, làm tròn theo giờ. Lưu tệp xong, chạy lại lệnh kiểm tra.
3. Triển khai lại với `TORI_MAIL_ON=0`. Công tắc này chỉ điều khiển thư mời nhân viên. Yêu cầu đặt lại mật khẩu một lần cho tài khoản thử có địa chỉ thật do bạn quản lý. Kiểm tra hộp thư đến, thư rác, người gửi, nội dung và liên kết. Sau khi nhận được thư thử, đặt `TORI_MAIL_ON=1` và triển khai lại để gửi thư mời nhân viên.
4. Trước khi về Mailtrap hoặc chạy `./rollback.sh`, chạy lệnh kiểm tra, dừng các tiến trình ở bước 1 và kiểm tra lại hàng đợi. Xử lý hết thư mời nhân viên đang chờ hoặc hủy lời mời và cấp liên kết mới sau khi quay lại. Đối soát các thư `leased` đã bắt đầu gửi SMTP và đánh dấu `unknown` nếu chưa rõ kết quả, để bản cũ không gửi lại. Xóa giá trị `TORI_MAIL_ON` và cả năm giá trị kết nối SMTP, giữ cấu hình Mailtrap, rồi chạy lại lệnh kiểm tra. Nếu lệnh triển khai bị từ chối hoặc lỗi, bản đang dùng chạy lại với cấu hình SMTP cũ; hãy điền lại các giá trị SMTP vào `.env.prod` ngay, vì lần triển khai sau sẽ đọc tệp đó và gửi thư của khách vào Mailtrap. Sau khi triển khai, kiểm tra trạng thái và nhật ký `mail-worker` cùng các thư `unknown`.

1. Deploy the release that names Gmail by Google on the Privacy page while still using Mailtrap. Before enabling SMTP, run the check below and go on only if it prints `OK`. Then stop `api`, `payment-worker` and `mail-worker` during maintenance and run the query below. Decide explicitly which waiting jobs to send or cancel. If any remain unapproved, resume in Mailtrap mode to handle them and check again. Reconcile `unknown` jobs separately: the admin page "Failed email" shows them as "may have been sent", and sending one again can reach the customer twice. A `stock_alert` row is a back-in-stock request that is not queued yet: real email goes out by itself once the goods return. To cancel one, delete its proof: `DELETE FROM mail_proofs WHERE id = (SELECT proof_id FROM stock_alerts WHERE id = '<id>');`.
2. Set all five connection values. Use `smtp.gmail.com`, port `587` with STARTTLS, the Gmail username, a Google App Password and a verified sender. Restrict the environment file to the deploy account. Account for any mail sent outside Tori when setting the quotas. Defaults are 10 attempts per minute and 100 per rolling 24 hours, rounded conservatively by hour. After saving the file, run the check again.
3. Redeploy with `TORI_MAIL_ON=0`. This switch controls staff invitations only. Request one password reset for a test account with a real inbox you control. Check the inbox and spam folder, sender, message and link. Once it arrives, set `TORI_MAIL_ON=1` and redeploy to enable invitation emails.
4. Before returning to Mailtrap or running `./rollback.sh`, run the check, stop the services in step 1 and check the queue again. Resolve waiting staff invitations or revoke them and issue fresh links after rollback. Reconcile `leased` jobs that started SMTP submission and mark uncertain outcomes `unknown` so the old worker cannot resend them. Clear `TORI_MAIL_ON` and the five SMTP connection values and retain the Mailtrap settings, then run the check again. If the deployment is refused or fails, the active release starts again with its old SMTP settings; put the SMTP values back into `.env.prod` at once, because the next deployment reads that file and would send customer mail to Mailtrap. After deployment, check `mail-worker` health, logs and any `unknown` jobs.

Kiểm tra `.env.prod` trước khi dừng dịch vụ. Lệnh không in giá trị nào; nếu không in `OK`, tìm dấu nháy thiếu hoặc giá trị bắt buộc còn trống. `./deploy.sh` và `./rollback.sh` cũng tự kiểm tra như vậy trước khi build hoặc dừng dịch vụ.

Check `.env.prod` before stopping anything. The command prints no values; if it does not print `OK`, look for an unmatched quote or an empty required value. `./deploy.sh` and `./rollback.sh` make the same check before they build or stop anything.

```sh
docker compose -p tori-prod --env-file .env.prod -f compose.prod.yaml config --quiet 2>/dev/null && echo OK || echo 'LỖI / ERROR: .env.prod'
```

Sau khi lệnh trên in `OK` / Once it prints `OK`:

```sh
docker compose -p tori-prod --env-file .env.prod -f compose.prod.yaml stop api payment-worker mail-worker
docker exec -i tori-prod-postgres-1 sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' <<'SQL'
SELECT j.operation_key, j.kind, p.purpose, j.status, j.next_run_at,
       j.payload->>'smtp_attempt' AS smtp_submission_started
FROM outbox_jobs j
LEFT JOIN mail_proofs p ON j.kind = 'send_mail_proof' AND p.id::text = j.payload->>'proof_id'
WHERE j.status IN ('pending', 'leased', 'unknown')
  AND j.kind IN ('send_mail_proof', 'confirm_order', 'notify_shipped',
                 'notify_shipped_simulated', 'notify_delivered', 'notify_returned',
                 'invite_pickup', 'notify_fit_withdrawal', 'notify_missed',
                 'notify_not_delivered', 'notify_warranty', 'remind_test_ride', 'remind_workshop',
                 'notify_back_in_stock', 'notify_ride')
UNION ALL
SELECT id::text, 'stock_alert', NULL, 'waiting for stock', coalesce(wait_until, created_at), NULL
FROM stock_alerts
WHERE NOT queued
ORDER BY next_run_at;
SQL
```

Migration `f_assistant_limits` đặt hạn mức chi tiêu của trợ lý đang để trống thành 2 USD mỗi ngày và 20 USD mỗi tháng. Quản trị viên không muốn có hạn mức thì xóa trống lại ô đó ở `/admin/assistant` sau khi đưa bản này lên.

`VITE_STRIPE_PUBLISHABLE_KEY` (`pk_test_...`) nằm công khai trong trang web, đừng dán nhầm khóa bí mật vào đó.

Xem trạng thái và nhật ký:

```sh
docker ps
docker logs --tail 20 tori-prod-mail-worker-1
```

Nhật ký truy cập nằm ở `docker logs tori-prod-web-1`, đã bỏ phần sau dấu `?` của địa chỉ. Một địa chỉ mạng gửi được tối đa 10 lần đặt đơn mỗi nửa giờ, tính cả lần không thành công, để không ai giữ hết hàng. Ngày trình bày, cả lớp dùng chung một mạng thì tăng `TORI_ORDERS_PER_HALF_HOUR` trong `.env.prod`. Tương tự, một địa chỉ mạng đặt được tối đa 6 lịch kiểm tra xe miễn phí mỗi ngày; muốn đổi thì tăng `TORI_ASSESSMENTS_PER_DAY`.

Tiến trình mail và thanh toán luôn chạy, thiếu khóa thì nằm chờ. Nếu bị từ chối khóa, nó sẽ thử 5 lần, cách nhau 30 giây, rồi dừng và hiện `unhealthy`. Trang không bị ảnh hưởng. Sửa khóa rồi chạy lại lệnh ở đầu mục này.

### Giới hạn đã biết / Known limits

- **Tiếng Việt.** Hai khoản chuyển bằng nhau cho cùng một đơn trong cùng một giây có thể bị tính là một: hãy đối chiếu sao kê khi khách báo đã chuyển hai lần. Khoản hoàn tiền Stripe được xác nhận sau nửa đêm mà mất phản hồi đầu tiên có thể nằm ở ngày, hoặc tháng, trước đó trong báo cáo. Khôi phục dữ liệu đặt lại số thư SMTP đã đếm trong ngày. Thông báo đẩy có thể tới hai lần nếu `mail-worker` bị tắt đột ngột khi đang gửi.
- **English.** Two equal transfers for one order in the same second can be counted as one: check the bank statement when a customer says they paid twice. A Stripe refund confirmed after midnight whose first answer was lost can be reported on the day, or in the month, before. A restore resets the daily SMTP count. A push notification can arrive twice if `mail-worker` is killed while sending.

## 7. Đưa bản mới lên và quay lại bản cũ

```sh
cd /srv/tori && git pull --ff-only && ./deploy.sh origin/main
```

Lệnh này build, sao lưu, cập nhật cơ sở dữ liệu rồi mới đổi phiên bản. Trang ngừng khoảng 10 giây lúc đổi. Nếu bản mới không khởi động được, bản cũ tự chạy lại. Máy chỉ giữ bản đang chạy và bản ngay trước.

Nếu lệnh báo `mail-worker is not started`, cơ sở dữ liệu đã có lời nhắc lịch xưởng kiểu mới mà bản cũ không biết gửi. Trang vẫn chạy nhưng có thể chưa gửi thư: sửa lỗi rồi chạy lại `./deploy.sh origin/main`.

Lệnh báo lỗi thì xem bản nào đang chạy trước khi làm gì khác:

```sh
head -n 1 .tori-deploy/active
```

Nếu vẫn là bản cũ thì **đừng** chạy `./rollback.sh`: không có gì để quay lại, và lệnh đó sẽ lùi thêm một bản nữa. Cũng đừng dùng `./deploy.sh <commit cũ>` để quay lại: khi bản mới có migration, lệnh dừng với `Can't locate revision`.

Trước lần đầu đưa lên bản có quy định thu cũ (migration `f_trade_in_rules`), xem hai danh sách sau. Các lệnh này chỉ đọc dữ liệu:

- Đơn **giao tận nơi** đã dùng khoản thu cũ từ trước vẫn được gửi đi mà hệ thống không kiểm tra xe cũ. Nhân viên phải tự xem xe cũ trước khi gửi các đơn này:

  ```sh
  docker exec -i tori-prod-postgres-1 sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"' <<'SQL'
  SELECT DISTINCT o.id AS don_hang, o.state, t.bike AS xe_cu, t.credit_vnd
  FROM trade_ins t
  JOIN orders o ON o.id = t.order_id AND o.state <> 'closed'
  JOIN shipments s ON s.order_id = o.id AND s.status IN ('reserved', 'preparing')
  ORDER BY o.id;
  SQL
  ```

- Báo giá từ 20.000.000 ₫ mà nhân viên đã gửi khách từ trước vẫn dùng được cho tới khi hết hạn, không cần quản trị viên duyệt. Giá nào không đúng thì quản trị viên báo giá lại hoặc từ chối:

  ```sh
  docker exec -i tori-prod-postgres-1 sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"' <<'SQL'
  SELECT t.id AS yeu_cau, t.store_id AS cua_hang, t.bike AS xe_cu, t.credit_vnd, t.updated_at
  FROM trade_ins t
  WHERE t.status = 'quoted' AND t.order_id IS NULL
    AND t.credit_vnd >= 20000000 AND t.bike <> '[deleted]'
    AND (SELECT u.role FROM admin_audit_events e JOIN users u ON u.id = e.actor_id
         WHERE e.action = 'trade_in.quote' AND e.subject_id = t.id::text
         ORDER BY e.id DESC LIMIT 1) IS DISTINCT FROM 'admin'
  ORDER BY t.credit_vnd DESC;
  SQL
  ```

Mỗi lần `main` thay đổi, workflow **Deploy** trên GitHub Actions chạy lại toàn bộ CI trên commit đó. Xanh hết thì nó nhận một vai trò AWS ngắn hạn qua GitHub OIDC (không lưu khóa AWS hay khóa SSH nào trên GitHub) và gửi tài liệu **ToriDeploy** của AWS Systems Manager tới máy, kèm mã commit. Máy không cần mở thêm cổng nào: SSM Agent trên máy tự kết nối ra AWS. Tài liệu này (bản trong kho là `deploy-ssm-document.yaml`) chỉ nhận đúng 40 ký tự hex và chỉ chạy `/usr/local/bin/tori-deploy-entry` dưới quyền `ubuntu` (bản trong kho là `deploy-entry.sh`). Lệnh đó lấy `main` từ GitHub, từ chối mọi commit không phải đỉnh hiện tại rồi chạy `./deploy.sh origin/main`. Vai trò AWS chỉ gửi được tài liệu này tới đúng máy này, và chỉ job trong environment `production` (nhánh `main`) mới nhận được vai trò đó.

Khi sửa một trong hai tệp trên, cập nhật lại trên máy hoặc trên AWS:

```sh
sudo install -o root -g root -m 755 deploy-entry.sh /usr/local/bin/tori-deploy-entry
aws ssm update-document --region ap-southeast-1 --name ToriDeploy --document-format YAML \
  --content file://deploy-ssm-document.yaml --document-version '$LATEST'
aws ssm update-document-default-version --region ap-southeast-1 --name ToriDeploy --document-version <số-phiên-bản-vừa-in>
```

Dựng lại máy mới: tạo một hybrid activation trong Systems Manager (giới hạn 1 máy, hết hạn sau 1 giờ, dùng vai trò `ToriSSMHybridNode`), đăng ký SSM Agent (bản snap có sẵn trên Ubuntu của Lightsail), xóa activation, cài `tori-deploy-entry` bằng lệnh `sudo install` ở trên, rồi đặt biến `TORI_SSM_NODE_ID` của environment `production` thành mã `mi-...` mới và sửa mã máy trong chính sách của vai trò deploy.

```sh
sudo snap stop amazon-ssm-agent
sudo /snap/amazon-ssm-agent/current/amazon-ssm-agent -register -y -id "$ID" -code "$CODE" -region ap-southeast-1
sudo snap start amazon-ssm-agent
```

```sh
./rollback.sh
```

Quay lại bản ngay trước. Lệnh này không lùi cơ sở dữ liệu. Trang ngừng khoảng 10 giây.

Chỉ chạy lệnh này **một lần**. Chạy lần nữa không lùi thêm mà đưa lại chính bản vừa bỏ; nếu bản đó có migration thì lệnh từ chối với `Not rolled back: ... is newer`. Muốn đưa bản mới lên lại thì dùng `./deploy.sh origin/main`, vì chỉ lệnh đó mới sao lưu và cập nhật cơ sở dữ liệu.

Cần biết trước khi quay lại hoặc revert:

- **Revert phải giữ tệp migration.** Cơ sở dữ liệu đã ghi nhận migration đó. Nếu PR revert xóa tệp trong `backend/migrations/versions/`, `alembic upgrade head` báo `Can't locate revision` và bản đó không lên được.
- **Sau khi quay lại, chỉ gộp bản sửa lỗi vào `main`.** `main` vẫn chứa bản lỗi, nên lần đưa `main` lên tiếp theo sẽ mang bản đó trở lại, dù PR vừa gộp không liên quan.
- **Trước khi quay lại, đóng các khoản hoàn tiền mà nhân viên trả cho khách bằng cách khác**, ở trang quản trị "Khoản hoàn tiền bị giữ" (cách làm: [README](README.md#close-a-refund-that-staff-repay)).
- **Trước khi quay lại bản chưa có đặt cọc, xử lý hết các đơn đang đặt cọc** (thu phần còn lại hoặc hủy để hoàn cọc). Bản cũ vẫn chạy trên cơ sở dữ liệu mới, nhưng cho giao hàng mà không nhắc thu phần còn lại, không cho khách hủy và không tự đóng đơn quá 7 ngày. Nếu khách trả cọc sau khi đã quay lại, bản cũ báo lỗi `Capture does not match order`: khách mất tiền mà không có đơn và không được hoàn. Vì vậy `./rollback.sh` dừng và báo `Not rolled back` khi còn đơn chưa trả cọc hoặc đã đặt cọc mà chưa trả phần còn lại; bản đang chạy được bật lại. Xem các đơn đó bằng: `SELECT o.id, o.state, p.state FROM payments p JOIN orders o ON o.id = p.order_id WHERE p.state = 'deposit_paid' OR (p.method = 'card' AND p.expected_minor <> o.total_minor AND o.state IN ('pending', 'checking'));`. Đơn `pending` hoặc `checking` là đơn chưa trả cọc: chờ khách trả hoặc đơn tự đóng khi hết giờ giữ hàng (khoảng 30 phút), rồi chạy lại lệnh. Các khoản hoàn tiền mặt (`cash_due`) của đơn đặt cọc cũng cần trả trước.
- **Sau khi quay lại bản chưa có đặt cọc, chưa hoàn tiền được khi khách trả lại xe của đơn đã đặt cọc và đã nhận.** Lệnh quay lại không dừng vì các đơn này. Bản cũ chỉ hoàn từ một khoản thu (tiền cọc hoặc phần trả tại cửa hàng), mà khoản nào cũng nhỏ hơn giá xe, nên bước "Hoàn tất trả hàng" báo `refund_balance_unavailable` và không lưu gì. Cách xử lý: vẫn nhận xe, kiểm tra và để yêu cầu ở trạng thái đã nhận lại; hẹn khách chờ tiền; khi bản có đặt cọc đã chạy lại, bấm "Hoàn tất trả hàng" lần nữa, tiền sẽ về thẻ trước, phần còn lại trả bằng tiền mặt. **Không** tự hoàn trong Stripe hoặc đưa tiền mặt trong lúc chờ: hệ thống không ghi nhận khoản đó và sẽ hoàn thêm lần nữa. Xem các đơn này bằng: `SELECT p.order_id FROM payments p JOIN orders o ON o.id = p.order_id WHERE p.method = 'card' AND p.state = 'cash_received' AND p.expected_minor <> o.total_minor;`.
- **Sau khi quay lại bản chưa biết nhận lại kiện hàng đã trả bằng thẻ, kiện đang chuyển về cửa hàng phải chờ.** Lệnh quay lại không dừng vì các kiện này. Bản cũ không có nút nhận lại kiện, nên hàng chưa vào kho và tiền chưa hoàn, nhưng không mất gì. Trang của bản cũ ghi "không phải trả tiền" và chỉ sang mục "Tiền mặt" vốn không có ở đơn này: hãy báo khách là tiền hàng được hoàn sau. Cách xử lý: để riêng kiện hàng; khi bản mới chạy lại, bấm "Đã nhận lại, hoàn tiền hàng" như thường. **Không** tự hoàn trong Stripe hoặc đưa tiền mặt trong lúc chờ: hệ thống không ghi nhận khoản đó và sẽ hoàn thêm lần nữa. Kiện đã nhận lại trước khi quay lại vẫn được hoàn tiền; riêng mail báo hàng về cửa hàng chờ tới khi bản mới chạy lại. Xem các đơn này bằng: `SELECT s.order_id FROM shipments s JOIN payments p ON p.order_id = s.order_id WHERE s.status = 'returning' AND p.method NOT LIKE 'cash%';`.
- **Đã có ảnh trong yêu cầu bảo hành thì không quay lại bản chưa có tính năng này.** Bản cũ coi các ảnh đó là ảnh chưa gửi và xóa sau 24 giờ. Vì vậy `./rollback.sh` dừng và báo `Not rolled back` khi còn ít nhất một ảnh; bản đang chạy được bật lại. Hãy sửa lỗi rồi đưa bản mới lên bằng `./deploy.sh`. Xem các đơn có ảnh bằng: `SELECT DISTINCT order_id FROM return_photos WHERE warranty_id IS NOT NULL;`.
- **Trước khi quay lại bản chưa có thư báo cửa hàng trả lời, đợi gửi hết các thư đó.** Bản cũ không biết các loại thư này và dừng gửi mọi thư cho tới khi chúng hết hạn (24 giờ). Lệnh quay lại không tự kiểm tra việc này. Đếm thư còn chờ bằng: `SELECT count(*) FROM outbox_jobs j JOIN mail_proofs p ON j.payload->>'proof_id' = p.id::text WHERE j.status IN ('pending', 'leased') AND p.purpose IN ('trade_in_answer', 'repair_quote', 'support_reply');`. Kết quả là 0 thì quay lại được.
- **Quay lại bản chưa có email báo hàng về thì các đăng ký chưa xác nhận bị xóa.** Bản cũ không biết thư xác nhận này và sẽ dừng gửi mọi thư. Vì vậy sau khi dừng bản đang chạy, `./rollback.sh` tự xóa các đăng ký đó bằng `DELETE FROM mail_proofs WHERE purpose = 'stock_alert' AND used_at IS NULL;`, kể cả khi thư đã gửi mà khách chưa bấm xác nhận; khách phải đăng ký lại khi bản mới chạy lại. Nếu lệnh từ chối vì lý do khác thì không xóa gì. Các yêu cầu đã xác nhận được giữ nguyên: bản cũ để yên, và khi đưa bản mới lên lại, email báo tin mới được gửi.
- **Sau khi quay lại bản chưa có lời mời và khóa nhân viên, tài khoản đang bị khóa vẫn bị khóa, và bản cũ không có trang để mở khóa.** Trước khi quay lại, đợi `mail-worker` gửi hết thư đang chờ, vì bản cũ không biết thư mời nhân viên.
- **Quay lại bản chưa có thư nhắc lịch xưởng thì phải xử lý hết thư nhắc đang chờ.** Bản cũ không gửi loại thư này, nên `./rollback.sh` dừng và báo `Not rolled back` khi còn thư. Xem các thư đó bằng: `SELECT j.operation_key, j.next_run_at, b.starts_at FROM outbox_jobs j JOIN bookings b ON b.id::text = j.payload->>'booking_id' WHERE j.kind = 'remind_workshop' AND j.status IN ('pending', 'leased');`. Đợi thư được gửi, hoặc tự báo khách rồi hủy thư bằng: `UPDATE outbox_jobs SET status = 'cancelled' WHERE operation_key = '<operation_key>' AND status = 'pending';`.
- **Nhiều PR trong một lần đưa lên thì quay lại cùng nhau.** Muốn quay lại được từng PR, hãy đợi PR trước chạy trên trang rồi mới gộp PR sau.
- **Trước khi đưa lên bản có migration, chép một bản sao lưu ra máy khác** (mục 5). Máy chỉ giữ 7 bản mới nhất và bản cuối của mỗi ngày trong 7 ngày, nên bản tạo ngay trước lần đưa lên bị xóa sau vài lần đưa lên nữa.
- **Bản sao lưu mới hơn bản đang chạy thì cần bản mới đó để khôi phục.** Nếu bản sao lưu có migration mà bản đang chạy không có, `./restore.sh ... --live` dừng với `Can't locate revision` và không đổi dữ liệu. Sau khi quay lại bản cũ, các bản sao lưu tạo trong lúc đó cũng vậy, vì cơ sở dữ liệu không lùi theo. Hãy đưa bản mới lên lại rồi mới khôi phục.

Nếu bản trước chưa có tính năng đổi cỡ, đổi màu, lệnh sẽ dừng và báo `Not rolled back` khi đang giữ hàng để đổi hoặc đã đổi xong ít nhất một món. Bản đó không biết trả lại hàng đang giữ và sẽ cộng điểm sai.

Nếu bản trước chưa có chuyển khoản, lệnh cũng dừng khi còn đơn chuyển khoản đang chờ tiền, khoản hoàn chuyển khoản chưa trả hoặc tiền chuyển khoản chưa rõ của đơn nào. Hãy xóa `SEPAY_WEBHOOK_SECRET` rồi triển khai lại để không có đơn mới, đợi 30 phút, đóng hết các khoản ở trang "Khoản hoàn tiền bị giữ", rồi chạy lại lệnh.

Để không ai duyệt đổi hàng giữa lúc kiểm tra và lúc đổi bản, lệnh dừng `api`, `mail-worker` và `payment-worker` trước khi kiểm tra, nên trang tạm ngừng phục vụ. Nếu lệnh từ chối hoặc kiểm tra bị lỗi, bản đang dùng tự chạy lại. Nếu thấy `Recovery failed`, xem nhật ký dịch vụ.

Khi lệnh từ chối:

- Đang giữ hàng, chưa đổi món nào: vào đơn, chọn "Trả hàng, không đổi" cho món đã nhận lại. Yêu cầu đã duyệt mà khách chưa mang hàng tới thì tự hết giữ sau hạn 7 ngày. Hết hàng đang giữ thì chạy lại lệnh.
- Đã đổi xong món nào: không quay lại bản đó nữa, hãy sửa lỗi rồi đưa bản mới lên bằng `./deploy.sh`.

Yêu cầu trả hàng mà khách đã rút không chặn lệnh này, nhưng điểm của đơn đó bị treo cho tới khi đưa bản mới lên lại.

Nếu bản trước chưa có trang bảo mật tài khoản, lệnh cũng dừng và báo `Not rolled back` khi:

- Còn thư báo đổi mật khẩu hoặc báo yêu cầu xóa tài khoản chưa gửi. Bản đó không biết loại thư này và sẽ dừng gửi mọi thư. Cách xử lý: đợi `mail-worker` gửi xong (thư hết hạn sau 24 giờ) rồi chạy lại lệnh.
- Đã xác nhận xóa ít nhất một tài khoản. Trang nhật ký thay đổi của bản đó sẽ báo lỗi ở dòng xóa tài khoản. Không quay lại bản đó nữa, hãy sửa lỗi rồi đưa bản mới lên bằng `./deploy.sh`.

Nếu bản trước chưa có dịch vụ sau bán hàng, lệnh cũng dừng khi đã có yêu cầu thu cũ nào: bản đó sẽ xóa ảnh xe cũ sau 24 giờ và không trả lại khoản thu cũ khi đơn bị hủy. Không quay lại bản đó nữa, hãy sửa lỗi rồi đưa bản mới lên bằng `./deploy.sh`. Lịch thử xe và lịch bảo dưỡng năm đầu không chặn lệnh này.

Nếu bản trước chưa có phần Tiền mặt trên trang đơn hàng, lệnh cũng không dừng: đơn trả tiền mặt đang giao mô phỏng vẫn xem được và vẫn ghi nhận giao hụt được, nhưng không bắt đầu được lần giao mới và không có chỗ ghi đã thu tiền. Hãy ghi tiền sau khi đưa bản mới lên lại.

Nếu bản trước chưa có giao hàng mô phỏng, lệnh không dừng: các trang của bản đó vẫn chạy, đơn đang giao chỉ không có mã vận đơn. Thư báo giao mô phỏng đã bắt đầu mà chưa gửi thì bản đó để nguyên trong hàng đợi; khi đưa bản mới lên lại, thư chưa quá 24 giờ mới được gửi. Nhưng khi xóa tài khoản, bản đó không xóa tên phường và lý do giao hụt trong bảng `delivery_trips`. Nếu đã xác nhận xóa tài khoản nào trong lúc chạy bản cũ, chạy lệnh sau (trên bản nào cũng được). Lệnh chỉ sửa đơn của tài khoản đã xóa, chạy lại nhiều lần không sao và in ra số dòng đã sửa:

```sh
docker exec -i tori-prod-postgres-1 sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' <<'SQL'
UPDATE delivery_trips
SET place = NULL,
    failed_reason = CASE WHEN failed_reason IS NOT NULL THEN '[deleted]' END
FROM shipments JOIN orders ON orders.id = shipments.order_id
WHERE shipments.id = delivery_trips.shipment_id
  AND orders.request_digest = '[deleted]'
  AND (delivery_trips.place IS NOT NULL OR delivery_trips.failed_reason <> '[deleted]');
SQL
```
Nếu bản trước đã có thu cũ nhưng chưa có quy định thu cũ (migration `f_trade_in_rules`), lệnh vẫn chạy và các trang vẫn dùng được. Giá đang chờ quản trị viên duyệt không hiện cho khách và không dùng để mua được. Trong lúc chạy bản đó, hệ thống **không** kiểm tra:

- Xe cũ khi giao xe mới. Nhân viên phải tự xem xe cũ trước khi bấm "Xác nhận đã nhận hàng", và không có nút hủy đơn khi xe cũ không đúng.
- Hạn 30 ngày của báo giá, và việc khoản thu cũ chỉ dùng cho đơn nhận tại cửa hàng.
- Báo giá từ 20.000.000 ₫: nhân viên báo là khách dùng được ngay, không chờ duyệt. Nhật ký thay đổi ghi giá đang chờ duyệt như một báo giá thường.

Lịch xưởng đang làm dở của đơn đã hủy khi giao xe thì chỉ hoàn tất được sau khi đưa bản mới lên lại. Khi đã đưa bản mới lên lại, làm thêm hai việc:

- Xóa giá và ghi chú đang chờ duyệt của các yêu cầu đã từ chối hoặc của tài khoản đã xóa, vì bản trước không xóa chúng. Sau đó mở danh sách chờ duyệt và từ chối các giá không còn đúng.

  ```sh
  docker exec tori-prod-postgres-1 sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "UPDATE trade_ins SET proposed_vnd = NULL, proposed_note = NULL, proposed_by = NULL WHERE status = '"'declined'"' OR bike = '"'[deleted]'"'"'
  ```

- Báo giá lại cho khách có báo giá đã hết hạn mà được báo lại trong lúc chạy bản trước: báo giá đó vẫn mang hạn cũ.

Nếu bản trước chưa có ưu đãi điểm, lệnh cũng dừng khi đã tạo ưu đãi nào: bản đó sẽ coi điểm ưu đãi là điểm của đơn và thu lại sai, và trang nhật ký thay đổi sẽ báo lỗi. Không quay lại bản đó nữa, hãy sửa lỗi rồi đưa bản mới lên bằng `./deploy.sh`.

Nếu bản trước chưa có bán hàng tại quầy (migration `f_counter_sales`), lệnh vẫn chạy. Đơn đã bán tại quầy hiện ra như đơn trả tiền mặt đã nhận tại cửa hàng, và doanh thu vẫn đúng. Trong lúc chạy bản đó:

- Không bán tại quầy và không đóng ca được. Ca đang mở vẫn mở; tiền mặt của đơn web ghi trong lúc đó vẫn được tính vào ca khi đưa bản mới lên lại.
- Khách mua tại quầy mà không để lại email thì chưa yêu cầu trả hàng hay bảo hành được. Hãy ghi lại và nhập sau.
- Lịch nhận hàng hiện mỗi ca như một khung giờ đã đóng, sức chứa 0. Đừng sửa các khung giờ đó.

Từ bản có thu tiền sửa xe (migration `f_repair_payments`), nhân viên ghi tiền mặt của lần sửa xe ngay trên trang lịch hẹn. **Lần sửa đã xong trước khi đưa bản này lên không được theo dõi**, vì trước đó Tori không ghi khoản thu này. Migration đánh dấu các lần đó (`repair_quotes.payment_untracked`): nhân viên thấy một câu báo và không thu tiền qua Tori được, khách không thấy còn nợ hay đã trả, và chúng không chặn việc xóa tài khoản. Xe đang sửa dở lúc đưa bản lên thì được theo dõi như thường.

Nếu bản trước chưa có thu tiền sửa xe, lệnh quay lại vẫn chạy và không dừng vì các khoản này. Trong lúc chạy bản đó:

- Không ghi được và không hủy được khoản thu tiền sửa xe nào. Các đơn sửa xe đã thu vẫn xem được, doanh thu không đổi.
- Xe sửa xong trong lúc đó sẽ hiện "Chưa thu" khi đưa bản mới lên lại. Hãy hỏi cửa hàng khách đã trả chưa trước khi thu, để không thu hai lần.
- Nếu xác nhận xóa tài khoản, bản đó xóa luôn dấu "đã sửa xong", nên sau này lần sửa đó không còn hiện là đã thu. Hãy đợi đưa bản mới lên lại rồi mới xác nhận.

Khi quay lại bản cũ hơn nữa, `./rollback.sh` vẫn dừng với `Not rolled back` nếu đã có ưu đãi điểm, hoặc còn đơn chuyển khoản đang chờ, khoản hoàn chuyển khoản chưa trả hay tiền chuyển khoản chưa rõ của đơn nào (xem ở trên). Đừng dùng `alembic downgrade` để quay lại: lệnh đó từ chối khi đã có ưu đãi điểm, quyết định giá, chuyển khoản, ca bán hàng hoặc mã vạch.

### Đổi ảnh cơ sở dữ liệu sang bản có pgvector (một lần)

Chỉ dành cho máy đã chạy từ trước khi `compose.prod.yaml` dùng ảnh `pgvector/pgvector`. `./deploy.sh` không thay container cơ sở dữ liệu đang chạy nên phải đổi bằng tay, **trước** khi gộp PR có migration `f_knowledge_vectors` vào `main` (gộp là máy chủ tự đưa bản mới lên). Nếu quên, lần cập nhật đó dừng với `extension "vector" is not available`, bản cũ vẫn chạy và dữ liệu không đổi; làm các bước dưới đây rồi đưa bản đó lên lại.

Hai ảnh đều là PostgreSQL 18.7 trên Debian 13 (glibc 2.41), cùng thư mục dữ liệu, cùng người dùng 999. Vì vậy ảnh mới dùng tiếp dữ liệu cũ, thứ tự chữ không đổi và không cần `REINDEX`. Đừng thay bằng ảnh Alpine hay bản Debian khác: các chỉ mục chữ có thể sai mà không báo lỗi.

Làm lần lượt, bước nào ra khác thì dừng ở đó.

1. Xem ảnh đang chạy. Phải là `postgres:18.7@sha256:5bf055c7…`. Hai lệnh sau dùng lại ở bước 6:

   ```sh
   cd /srv/tori
   db() { docker exec -i tori-prod-postgres-1 sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "${1:-$POSTGRES_DB}" -At' sh "$@"; }
   counts='SELECT (SELECT count(*) FROM orders), (SELECT count(*) FROM users), (SELECT count(*) FROM knowledge_texts)'
   docker inspect -f '{{.Config.Image}}' tori-prod-postgres-1
   db <<<"SELECT datcollversion, pg_database_collation_actual_version(oid) FROM pg_database WHERE datname = current_database()"   # 2.41|2.41
   ```

2. Sao lưu, rồi nạp thử bản sao lưu vào một cơ sở dữ liệu khác. Hai dòng số phải giống nhau, trừ khi khách vừa đặt thêm đơn. Chép tệp ra máy khác như ở bước 5 của tài liệu này.

   ```sh
   backup=$(./backup.sh) && echo "$backup"
   ./restore.sh "$backup" tap_duot
   db <<<"$counts"; db tap_duot <<<"$counts"
   docker exec tori-prod-postgres-1 sh -c 'dropdb -U "$POSTGRES_USER" tap_duot'
   ```

3. Keep the old configuration for rollback. Set `new` to the verified release branch or commit carrying the pgvector pin (`main` after merge). The deployment host has no `origin` remote; fetch from the same GitHub URL used by `deploy-entry.sh`. The last line must show `postgres:18.7` first and `pgvector/pgvector` second:

   ```sh
   new='REPLACE_WITH_VERIFIED_BRANCH_OR_COMMIT'
   cp ".tori-deploy/releases/$(head -n 1 .tori-deploy/active)/compose.prod.yaml" .tori-deploy/postgres-old.yaml
   git fetch https://github.com/dinh144/tori.git "$new" &&
     git show FETCH_HEAD:compose.prod.yaml > .tori-deploy/postgres-new.yaml
   grep -h postgres-image: .tori-deploy/postgres-old.yaml .tori-deploy/postgres-new.yaml
   ```

4. Tải ảnh mới trong lúc trang vẫn chạy:

   ```sh
   docker compose -p tori-prod --env-file .env.prod -f .tori-deploy/postgres-new.yaml pull postgres
   ```

5. Đổi ảnh. Trang ngừng khoảng 5 giây:

   ```sh
   use() { flock -n .tori-deploy/deploy.lock docker compose -p tori-prod --env-file .env.prod -f ".tori-deploy/postgres-$1.yaml" up -d --no-deps --wait postgres; }
   use new
   ```

6. Kiểm tra. Phải in `pgvector/pgvector:1.0.0-pg18-trixie@…`, `2.41|2.41`, `1.0.0`, các số như ở bước 2, rồi `{"status":"ok"}`:

   ```sh
   docker inspect -f '{{.Config.Image}}' tori-prod-postgres-1
   db <<<"SELECT datcollversion, pg_database_collation_actual_version(oid) FROM pg_database WHERE datname = current_database()"
   db <<<"SELECT default_version FROM pg_available_extensions WHERE name = 'vector'"
   db <<<"$counts"
   curl --fail "https://$(sed -n 's/^TORI_SITE=//p' .env.prod)/api/health"
   docker ps   # hai worker cũng phải đang chạy
   ```

7. Gộp PR, hoặc đưa bản đó lên lại bằng `./deploy.sh origin/main`. Vài phút sau, hai số của lệnh này phải bằng nhau. Trong lúc đó trợ lý vẫn trả lời, tìm theo chữ:

   ```sh
   db <<<'SELECT count(*), count(embedding) FROM knowledge_texts'
   ```

**Đường lui.** Trang có lỗi thì chạy `./rollback.sh` như thường và để nguyên ảnh mới: bản cũ chạy được trên ảnh mới. Chỉ khi chính ảnh mới có lỗi mới cần về ảnh cũ:

- `f_knowledge_vectors` chưa chạy: gõ lại hai lệnh `cd` và `use()` ở trên rồi `use old`.
- `f_knowledge_vectors` đã chạy: ảnh cũ không đọc được cột vector, và `./backup.sh` cũng sẽ lỗi, nên phải bỏ cột đó trước. Chỉ làm khi đó là migration mới nhất. Lệnh `alembic` dưới đây chỉ xóa các vector, thứ mà API tự tính lại được:

  ```sh
  ./rollback.sh   # về bản chưa có migration này
  release=$(sed -n 2p .tori-deploy/active)   # bản vừa rời khỏi
  TORI_RELEASE=$release docker compose -p tori-prod --env-file .env.prod -f ".tori-deploy/releases/$release/compose.prod.yaml" run --rm --no-deps --pull never api alembic downgrade f_knowledge_vectors-1
  use old
  ```

- `f_knowledge_vectors` đã chạy mà ảnh mới không khởi động được: `./rollback.sh` và `alembic` cần cơ sở dữ liệu đang chạy, nên làm ngược lại. Gõ lại hai lệnh `cd` và `use()` ở trên, chạy `use old` trước, rồi chạy ngay ba lệnh `./rollback.sh`, `release=…` và `TORI_RELEASE=…` ở trên. Ảnh cũ vẫn khởi động và bỏ được cột vector dù không có pgvector. Trong lúc cột còn đó, trợ lý tìm theo chữ và `./backup.sh` báo lỗi.

Muốn đưa bản mới lên lại thì làm lại từ bước 4.

Bản sao lưu tạo sau khi `f_knowledge_vectors` đã chạy chỉ khôi phục được trên ảnh có pgvector.

## 8. Khôi phục dữ liệu

Tập dượt, không đụng tới trang đang chạy:

```sh
./restore.sh .tori-deploy/backups/<tệp>.tar tap_duot
```

`tap_duot` là một bản đầy đủ dữ liệu của khách. Xem xong thì xóa ngay, nếu không lần tập dượt sau sẽ báo `already exists`:

```sh
docker exec tori-prod-postgres-1 sh -c 'dropdb -U "$POSTGRES_USER" tap_duot'
```

Khôi phục thật, thay toàn bộ dữ liệu đang chạy và chép lại ảnh còn thiếu:

```sh
./restore.sh .tori-deploy/backups/<tệp>.tar --live
```

Trang ngừng khoảng 10 giây lúc đổi. Lệnh in `Restored` khi trang đã trả lời lại; nếu in `Not restored` thì dữ liệu đang chạy còn nguyên.

- **Tiếng Việt.** `--live` kết thúc mọi phiên đăng nhập và phiên của khách vãng lai, đồng thời hủy lời mời nhân viên, liên kết đặt lại mật khẩu và liên kết đơn hàng còn mở trong bản sao lưu. Mọi người phải đăng nhập lại; hãy gửi lại các lời mời còn cần. Mật khẩu, xác minh hai bước, vai trò và trạng thái khóa tài khoản trở về như lúc sao lưu: kiểm tra lại danh sách nhân viên ngay, gỡ quyền của người đã nghỉ.
- **English.** `--live` ends every sign-in and guest session and cancels the staff invitations, password reset links and order links that were still open in the backup. Everyone has to sign in again; send the invitations you still need again. Passwords, two-step verification, roles and blocked accounts go back to what they were at the time of the backup: check the staff list at once and remove the access of people who have left.

**Mọi thứ khách và nhân viên làm sau giờ sao lưu biến mất khỏi trang**: đơn hàng, tiền mặt đã ghi, trả hàng, thu cũ, đánh giá, tài khoản mới. Stripe không lùi theo. Cơ sở dữ liệu cũ được giữ lại với tên `before_restore_...` mà lệnh in ra. Trước khi xóa nó, xem các đơn đã mất (thay số và giờ UTC trong tên tệp sao lưu):

```sh
docker exec -i tori-prod-postgres-1 sh -c 'psql -U "$POSTGRES_USER" -d before_restore_<số>' <<'SQL'
SELECT h.order_id AS don_hang, min(h.recorded_at) AS dat_luc, o.state, p.method, p.state AS thanh_toan, o.total_minor
FROM order_history h
JOIN orders o ON o.id = h.order_id
LEFT JOIN payments p ON p.order_id = h.order_id
GROUP BY h.order_id, o.id, p.order_id
HAVING min(h.recorded_at) > '2026-12-25 16:42:01 UTC'
ORDER BY dat_luc;
SQL
```

Báo cho từng khách và đối chiếu các khoản thu, hoàn trong Stripe từ giờ đó. Thư đang chờ gửi lúc sao lưu có thể được gửi thêm một lần.

Xong thì xóa cơ sở dữ liệu cũ:

```sh
docker exec tori-prod-postgres-1 sh -c 'dropdb -U "$POSTGRES_USER" before_restore_<số>'
```

Mất cả máy chủ: làm lại bước 1 đến 4 trên máy mới (bỏ qua mọi lệnh nạp dữ liệu và lệnh tạo quản trị viên), chép tệp sao lưu vào, rồi chạy `--live`. Điền lại các khóa từ bản `.env.prod` đã cất. Bản đưa lên phải mới bằng hoặc mới hơn bản đã tạo tệp sao lưu. Chuyển IP tĩnh sang máy mới thì địa chỉ trang không đổi.

## 9. Khi khởi động lại máy

Trang, cơ sở dữ liệu và hai tiến trình mail, thanh toán tự chạy lại. Kiểm tra bằng `docker ps`.
