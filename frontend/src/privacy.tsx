import { Link } from "react-router";
import type { Locale } from "./api";

const text = {
  vi: {
    title: "Quyền riêng tư",
    intro: "Tori là đồ án môn học của sinh viên. Trang này cho biết chúng tôi giữ dữ liệu gì, ai nhận được và cách bạn lấy lại hoặc xóa dữ liệu.",
    sections: [
      ["Dữ liệu chúng tôi giữ", [
        "Tài khoản: địa chỉ email và mật khẩu ở dạng không đọc ngược lại được. Nếu bạn đăng nhập bằng Google hoặc Facebook, chúng tôi giữ mã tài khoản của bạn ở dịch vụ đó.",
        "Đơn hàng và lịch hẹn: họ tên, số điện thoại, email, địa chỉ giao hàng, món hàng, số tiền và số khung của xe đã mua.",
        "Nội dung bạn gửi: đánh giá, tin nhắn hỗ trợ, lý do trả hàng kèm ảnh, yêu cầu bảo hành, câu hỏi cho trợ lý và cấu hình xe đã lưu.",
        "Thu cũ đổi mới: ảnh, mẫu xe và tình trạng xe cũ bạn gửi, giá cửa hàng báo và ghi chú trả lời.",
        "Thiết bị đang đăng nhập: tên trình duyệt, hệ điều hành, lúc đăng nhập và lúc dùng lần cuối. Danh sách này không có vị trí hay địa chỉ mạng.",
        "Trình duyệt của bạn, không phải máy chủ, nhớ ngôn ngữ, giao diện sáng hay tối, khu vực giao bạn chọn và những gì bạn đang điền ở bước thanh toán. Phần thanh toán mất khi bạn đóng thẻ.",
        "Số lần mỗi trang sản phẩm được mở trong một ngày, để sắp xếp theo độ phổ biến. Con số này không cho biết ai đã xem.",
        "Địa chỉ mạng chỉ dùng để chặn việc thử quá nhiều lần và để mỗi người xem một sản phẩm chỉ được tính một lần mỗi ngày. Nó bị xóa sau khoảng nửa giờ, hoặc khoảng một ngày với lịch hẹn kiểm tra xe và lượt xem.",
      ]],
      ["Dùng dữ liệu để gợi ý cho bạn", [
        "Gợi ý mua thêm: chúng tôi đếm những nhóm hàng hay được mua cùng nhau trong các đơn, không cho ai xem đơn của người khác. Phần “Dành cho bạn” ở trang chủ dùng đơn hàng và xe của chính bạn, và giỏ hàng dùng xe của bạn để gợi ý đồ lắp vừa; bạn tắt được cả hai trong tài khoản.",
        "Ưu đãi điểm cá nhân: để chọn ưu đãi, chúng tôi dùng ngày bạn đặt đơn, nhận xe và đưa xe vào xưởng. Trang tài khoản ghi lý do bạn thấy ưu đãi và có nút tắt. Chúng tôi giữ lựa chọn đó và ưu đãi bạn đã nhận.",
        "Ngày bảo dưỡng tới ở trang “Xe của tôi”: chúng tôi ước tính từ ngày bạn nhận xe và các lần bảo dưỡng, sửa xe. Ngày này được tính khi bạn mở trang, không được lưu và không dùng cho việc khác.",
        "Gợi ý và ưu đãi điểm có hai nút tắt riêng trong tài khoản. Tắt một nút không tắt nút kia.",
        "Đếm chung, không kèm tên: chúng tôi đếm số món đã bán để dự báo lượng bán và để quản trị viên cân nhắc giảm giá hàng bán chậm. Mọi khách thấy cùng một giá.",
      ]],
      ["Ai nhận được dữ liệu", [
        "Nhân viên cửa hàng xem đơn hàng, lịch hẹn và tin nhắn hỗ trợ để phục vụ bạn.",
        "Stripe nhận email và số tiền khi bạn trả bằng thẻ. Chúng tôi không thấy số thẻ.",
        "Mailtrap nhận thư chúng tôi gửi. Trang đang chạy thử nên thư vào hộp thư thử của nhóm.",
        "Anthropic nhận câu hỏi bạn gửi cho trợ lý. Chúng tôi cố gắng che email, số điện thoại và địa chỉ trước khi gửi.",
        "Google hoặc Facebook, chỉ khi bạn chọn đăng nhập bằng dịch vụ đó.",
      ]],
      ["Thời gian giữ", [
        "Phiên đăng nhập hết hạn sau 7 ngày. Khi phiên kết thúc và bị xóa, câu hỏi cho trợ lý trong phiên đó cũng bị xóa.",
        "Đơn hàng, lịch hẹn, đánh giá và tin nhắn hỗ trợ chưa có hạn xóa. Mục dưới cho biết phần nào mất và phần nào ở lại khi bạn xóa tài khoản.",
        "Máy chủ giữ 7 bản sao lưu mới nhất. Dữ liệu đã xóa còn trong các bản cũ đến khi chúng bị thay.",
      ]],
      ["Khi bạn xóa tài khoản", [
        "Bạn gửi yêu cầu, quản trị viên xác nhận. Bạn cần đăng nhập trong 15 phút gần đây mới gửi được yêu cầu. Bạn có thể rút yêu cầu trước khi được xác nhận.",
        "Chúng tôi chưa xác nhận khi còn đơn hàng, yêu cầu trả hàng, yêu cầu bảo hành hoặc hoàn tiền chưa xong, có lịch hẹn hoặc xe ở xưởng, hoặc điểm thưởng đang chờ.",
        "Bị xóa: email, mật khẩu, họ tên, số điện thoại, địa chỉ, liên kết Google và Facebook, thiết bị đăng nhập, giỏ hàng, cấu hình xe, tin nhắn hỗ trợ, ảnh trả hàng, nội dung yêu cầu bảo hành và thư chưa gửi.",
        "Cũng bị xóa: ảnh và mô tả xe cũ bạn gửi để thu cũ đổi mới, và lựa chọn của bạn về gợi ý và ưu đãi điểm. Khoản thu cũ đã dùng cho đơn hàng được giữ, không kèm tên.",
        "Được giữ nhưng không còn tên: đơn hàng, thanh toán, hoàn tiền, lịch hẹn, các bước bảo hành, số khung xe, sổ điểm và ghi chú xử lý của nhân viên. Chúng tôi cần các mục này để đối soát. Điểm còn lại không dùng được nữa.",
        "Đánh giá vẫn hiển thị và vốn không kèm tên. Nếu nội dung có thông tin riêng, hãy nhờ chúng tôi ẩn trước khi xóa tài khoản.",
        "Đơn mua không cần tài khoản được xử lý như đơn của tài khoản khi email trong đơn là email đã xác minh của tài khoản, trừ đơn đã được thêm vào tài khoản khác. Đơn dùng email khác thì không bị xóa theo; hãy thêm đơn đó vào tài khoản trước. Lịch hẹn kiểm tra xe đặt không cần tài khoản chỉ bị xóa liên hệ khi đó là email đã xác minh của tài khoản; nếu bạn để lại số điện thoại, chúng tôi không biết lịch đó là của bạn. Stripe và các dịch vụ trên giữ hồ sơ riêng của họ.",
      ]],
    ] as const,
    actions: "Tải hoặc xóa dữ liệu của bạn", support: "Hỏi chúng tôi ở trang Hỗ trợ",
  },
  en: {
    title: "Privacy",
    intro: "Tori is student coursework. This page says what we keep, who receives it, and how you get your data back or have it deleted.",
    sections: [
      ["What we keep", [
        "Account: your email address and your password in a form that cannot be read back. If you sign in with Google or Facebook, we keep your account number at that service.",
        "Orders and bookings: name, phone number, email, delivery address, items, amounts and the frame number of a bike you bought.",
        "What you send us: reviews, support messages, reasons and photos for returns, warranty requests, questions to the assistant and saved setups.",
        "Trade-ins: the photos, model and condition of the old bike you send, the price we quote and our reply.",
        "Signed-in devices: browser name, operating system, time of sign-in and last use. The list holds no location and no network address.",
        "Your browser, not our server, remembers your language, light or dark theme, the delivery area you chose and what you are typing at checkout. The checkout part is gone when you close the tab.",
        "How often each product page is opened in a day, to sort products by popularity. The number does not say who looked.",
        "Your network address is used only to stop too many tries and to count each visitor once a day on a product page. It is dropped after about half an hour, or about a day for workshop assessments and page views.",
      ]],
      ["Using data to suggest things to you", [
        "Suggestions: we count which kinds of goods are often bought together across orders, and show nobody another person's order. “For you” on the home page uses your own orders and bikes, and the cart uses your bikes to suggest items that fit them; you can turn both off in your account.",
        "Personal point offers: to choose one, we use the dates of your orders, of receiving your bike and of your workshop visits. Your account page says why you see an offer and has a button to turn offers off. We keep that choice and the offers you took.",
        "The next service date on “My bikes”: we estimate it from the day you received the bike and its services and repairs. It is worked out when you open the page, not stored, and used for nothing else.",
        "Suggestions and point offers have two separate switches in your account. Turning one off leaves the other on.",
        "Counted for everyone, without names: we count the items sold to forecast sales and to let an administrator consider a lower price for slow goods. Every customer sees the same price.",
      ]],
      ["Who receives it", [
        "Shop staff see orders, bookings and support messages so that they can help you.",
        "Stripe receives your email and the amount when you pay by card. We never see the card number.",
        "Mailtrap receives the mail we send. This site runs in test mode, so mail goes to the team's test inbox.",
        "Anthropic receives the questions you ask the assistant. We try to remove emails, phone numbers and addresses first.",
        "Google or Facebook, only if you choose to sign in with them.",
      ]],
      ["How long we keep it", [
        "A sign-in ends after 7 days. When it is ended and removed, the questions you asked the assistant in it go too.",
        "Orders, bookings, reviews and support messages have no end date. The next section says what goes and what stays when you delete your account.",
        "The server keeps the 7 newest backups. Deleted data stays in older ones until they are replaced.",
      ]],
      ["When you delete your account", [
        "You send a request and an administrator confirms it. Sending it needs a sign-in from the last 15 minutes. You can withdraw it until then.",
        "We do not confirm while an order, a return, a warranty claim or a refund is open, a visit is booked or your bike is in the workshop, or reward points are on hold.",
        "Deleted: email, password, name, phone number, addresses, Google and Facebook links, signed-in devices, cart, saved setups, support messages, return photos, the text of warranty requests and unsent mail.",
        "Also deleted: photos and descriptions of an old bike you sent for a trade-in, and your choices about suggestions and point offers. A trade-in credit used on an order stays, without your name.",
        "Kept without your name: orders, payments, refunds, bookings, warranty steps, frame numbers, the points ledger and staff notes on how a case was handled. We need these for our accounts. Points you have left can no longer be used.",
        "Reviews stay visible; they never showed a name. If yours contains private details, ask us to hide it before you delete the account.",
        "An order placed without an account is treated like an order of the account when its email is your account's verified email, unless another account has added it. An order under another email is not deleted with it; add it to your account first. A workshop visit booked without an account loses its contact only if that contact is your account's verified email; if you left a phone number, we cannot tell the visit is yours. Stripe and the other services keep their own records.",
      ]],
    ] as const,
    actions: "Download or delete your data", support: "Ask us on the Support page",
  },
};

export function Privacy({ locale }: { locale: Locale }) {
  const copy = text[locale];
  return <article className="account-panel privacy-page">
    <h1>{copy.title}</h1>
    <p>{copy.intro}</p>
    {copy.sections.map(([title, items]) => <section key={title}>
      <h2>{title}</h2>
      <ul>{items.map((item) => <li key={item}>{item}</li>)}</ul>
    </section>)}
    <nav aria-label={copy.title}><Link to="/account/security">{copy.actions}</Link><Link to="/support">{copy.support}</Link></nav>
  </article>;
}
