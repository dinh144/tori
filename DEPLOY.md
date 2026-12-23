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

Cửa hàng đã nạp từ bản cũ (ảnh còn trỏ tới trang của hãng) thì chạy lại lệnh trên một lần sau khi cập nhật: chỉ phần ảnh đổi sang ảnh của Tori, không thêm hàng. Nếu cửa hàng đã có đơn, thêm `--allow-orders` vào cuối lệnh.

Không bao giờ nạp các tệp `frontend/e2e/*.sql`: chúng tạo tài khoản có mật khẩu ai cũng đọc được trong kho code.

**Tài khoản quản trị đầu tiên.** Bật đăng nhập Google ở bước 6, đăng nhập trang một lần bằng tài khoản Google của bạn, rồi chạy (thay email):

```sh
docker exec tori-prod-postgres-1 sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "UPDATE users SET role = '"'admin'"' WHERE email = '"'ban@gmail.com'"' AND email_verified_at IS NOT NULL"'
```

Phải in `UPDATE 1`. Quản trị viên và nhân viên nên đăng nhập bằng Google. Mail của Tori đang vào hộp thư thử Mailtrap, nên ai xem được hộp thư đó cũng đặt lại được mật khẩu của mọi tài khoản. Chỉ trưởng nhóm giữ quyền vào hộp thư.

## 5. Sao lưu hằng đêm và dọn đĩa

`crontab -e`, thêm hai dòng:

```cron
0 2 * * * cd /srv/tori && ./backup.sh
0 3 * * 0 docker builder prune -f --filter until=168h
```

Mỗi bản sao lưu là một tệp `.tar` trong `.tori-deploy/backups/`, gồm cơ sở dữ liệu và ảnh sản phẩm. Máy giữ 7 bản mới nhất. Mỗi lần đưa bản mới lên cũng tự sao lưu trước, và tính chung vào 7 bản đó. Các tệp này nằm cùng ổ đĩa với trang, nên hãy chép một bản ra máy khác:

```sh
scp ubuntu@<ip-tĩnh>:/srv/tori/.tori-deploy/backups/<tệp>.tar .
```

## 6. Bật từng tính năng

Mở `nano .env.prod`, điền dòng cần bật, lưu lại rồi chạy:

```sh
./deploy.sh "$(head -n 1 .tori-deploy/active)"
```

Lệnh này giữ nguyên phiên bản đang chạy, chỉ áp dụng cấu hình mới. Chỉ dùng khóa **thử nghiệm** (test, sandbox). Khóa nào trống thì tính năng đó tắt, trang vẫn chạy.

| Tính năng | Điền vào `.env.prod` | Đăng ký ở trang dịch vụ |
|---|---|---|
| Thẻ Stripe | `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `VITE_STRIPE_PUBLISHABLE_KEY` | Webhook `https://<SITE>/api/webhooks/stripe` |
| VNPay (sandbox) | `VNPAY_TMN_CODE`, `VNPAY_HASH_SECRET` (để trống `VNPAY_BASE_URL`) | IPN `https://<SITE>/api/webhooks/vnpay` |
| Gửi mail | `MAILTRAP_API_TOKEN`, `MAILTRAP_SANDBOX_ID` | |
| Đăng nhập Google | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | `https://<SITE>/api/auth/google/callback` |
| Đăng nhập Facebook | `FACEBOOK_APP_ID`, `FACEBOOK_APP_SECRET` | `https://<SITE>/api/auth/facebook/callback` |
| Trợ lý | `ANTHROPIC_API_KEY` | Đặt hạn mức chi tiêu cho khóa |

`VITE_STRIPE_PUBLISHABLE_KEY` (`pk_test_...`) nằm công khai trong trang web, đừng dán nhầm khóa bí mật vào đó.

Địa chỉ quay về của VNPay được gửi kèm từng đơn (`https://<SITE>/orders/<mã đơn>/result`), không phải khai báo. Tori chỉ chạy với VNPay sandbox: `VNPAY_BASE_URL` trỏ tới máy chủ khác thì API không khởi động.

**Quay về bản phát hành chưa có VNPay.** Bản cũ không nhận được tiền và không hoàn được tiền của đơn VNPay, và `rollback.sh` không kiểm tra giúp bạn. Hãy làm đúng thứ tự:

1. Điền `VNPAY_PAUSED=1` vào `.env.prod`, giữ nguyên hai khóa VNPay, rồi chạy lại `deploy.sh`. Khách không đặt được đơn VNPay mới; đơn đang mở, IPN và hoàn tiền vẫn chạy.
2. Đợi đến khi cả ba số dưới đây bằng 0. Đơn không trả tiền tự đóng sau khoảng 45 phút, nhưng còn được hỏi lại trong một ngày để tìm tiền đến muộn, nên hãy đợi đủ một ngày kể từ đơn cuối. Khoản cần người xử lý thì làm theo README.

   ```sh
   docker exec -i tori-prod-postgres-1 sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"' <<'SQL'
   SELECT
     (SELECT count(*) FROM payments p JOIN orders o ON o.id = p.order_id
       WHERE p.method = 'vnpay' AND (o.state IN ('pending', 'checking')
         OR o.state = 'closed' AND p.provider_intent_id IS NULL AND p.first_sent_at > now() - interval '1 day')) AS don_dang_mo,
     (SELECT count(*) FROM refunds WHERE settlement_key LIKE 'vnpay:%' AND status <> 'succeeded') AS khoan_hoan_chua_xong,
     (SELECT count(*) FROM payment_debits WHERE resolved_at IS NULL) AS khoan_can_xem;
   SQL
   ```
3. Chạy `./rollback.sh`. Khách hủy hoặc trả một đơn VNPay đã thanh toán sau lúc này thì bản cũ không hoàn được: hãy đưa bản có VNPay lên lại trước khi xử lý.

Xem trạng thái và nhật ký:

```sh
docker ps
docker logs --tail 20 tori-prod-mail-worker-1
```

Nhật ký truy cập nằm ở `docker logs tori-prod-web-1`, đã bỏ phần sau dấu `?` của địa chỉ. Một địa chỉ mạng gửi được tối đa 10 lần đặt đơn mỗi nửa giờ, tính cả lần không thành công, để không ai giữ hết hàng. Ngày trình bày, cả lớp dùng chung một mạng thì tăng `TORI_ORDERS_PER_HALF_HOUR` trong `.env.prod`. Tương tự, một địa chỉ mạng đặt được tối đa 6 lịch kiểm tra xe miễn phí mỗi ngày; muốn đổi thì tăng `TORI_ASSESSMENTS_PER_DAY`.

Tiến trình mail và thanh toán luôn chạy, thiếu khóa thì nằm chờ. Nếu bị từ chối khóa, nó sẽ thử 5 lần, cách nhau 30 giây, rồi dừng và hiện `unhealthy`. Trang không bị ảnh hưởng. Sửa khóa rồi chạy lại lệnh ở đầu mục này.

## 7. Đưa bản mới lên và quay lại bản cũ

```sh
cd /srv/tori && git pull --ff-only && ./deploy.sh origin/main
```

Lệnh này build, sao lưu, cập nhật cơ sở dữ liệu rồi mới đổi phiên bản. Nếu bản mới không khởi động được, bản cũ tự chạy lại. Máy chỉ giữ bản đang chạy và bản ngay trước.

```sh
./rollback.sh
```

Quay lại bản ngay trước. Lệnh này không lùi cơ sở dữ liệu.

Nếu bản trước chưa có tính năng đổi cỡ, đổi màu, lệnh sẽ dừng và báo `Not rolled back` khi đang giữ hàng để đổi hoặc đã đổi xong ít nhất một món. Bản đó không biết trả lại hàng đang giữ và sẽ cộng điểm sai.

Để không ai duyệt đổi hàng giữa lúc kiểm tra và lúc đổi bản, lệnh dừng `api`, `mail-worker` và `payment-worker` trước khi kiểm tra, nên trang tạm ngừng phục vụ. Nếu lệnh từ chối hoặc kiểm tra bị lỗi, bản đang dùng tự chạy lại. Nếu thấy `Recovery failed`, xem nhật ký dịch vụ.

Khi lệnh từ chối:

- Đang giữ hàng, chưa đổi món nào: vào đơn, chọn "Trả hàng, không đổi" cho món đã nhận lại. Yêu cầu đã duyệt mà khách chưa mang hàng tới thì tự hết giữ sau hạn 7 ngày. Hết hàng đang giữ thì chạy lại lệnh.
- Đã đổi xong món nào: không quay lại bản đó nữa, hãy sửa lỗi rồi đưa bản mới lên bằng `./deploy.sh`.

Yêu cầu trả hàng mà khách đã rút không chặn lệnh này, nhưng điểm của đơn đó bị treo cho tới khi đưa bản mới lên lại.

Nếu bản trước chưa có trang bảo mật tài khoản, lệnh cũng dừng và báo `Not rolled back` khi:

- Còn thư báo đổi mật khẩu hoặc báo yêu cầu xóa tài khoản chưa gửi. Bản đó không biết loại thư này và sẽ dừng gửi mọi thư. Cách xử lý: đợi `mail-worker` gửi xong (thư hết hạn sau 24 giờ) rồi chạy lại lệnh.
- Đã xác nhận xóa ít nhất một tài khoản. Trang nhật ký thay đổi của bản đó sẽ báo lỗi ở dòng xóa tài khoản. Không quay lại bản đó nữa, hãy sửa lỗi rồi đưa bản mới lên bằng `./deploy.sh`.

## 8. Khôi phục dữ liệu

Tập dượt, không đụng tới trang đang chạy:

```sh
./restore.sh .tori-deploy/backups/<tệp>.tar tap_duot
```

Khôi phục thật, thay toàn bộ dữ liệu đang chạy và chép lại ảnh còn thiếu:

```sh
./restore.sh .tori-deploy/backups/<tệp>.tar --live
```

Trang ngừng vài giây lúc đổi. Cơ sở dữ liệu cũ được giữ lại với tên `before_restore_...` mà lệnh in ra. Kiểm tra trang xong thì xóa nó:

```sh
docker exec tori-prod-postgres-1 sh -c 'dropdb -U "$POSTGRES_USER" before_restore_<số>'
```

Mất cả máy chủ: làm lại bước 1 đến 4 trên máy mới (bỏ qua lệnh nạp danh mục), chép tệp sao lưu vào, rồi chạy `--live`. Chuyển IP tĩnh sang máy mới thì địa chỉ trang không đổi.

## 9. Khi khởi động lại máy

Trang, cơ sở dữ liệu và hai tiến trình mail, thanh toán tự chạy lại. Kiểm tra bằng `docker ps`.
