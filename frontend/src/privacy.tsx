import { Link } from "react-router";
import type { Locale } from "./api";
import { policyLinks } from "./policy-links";

export const privacyText = {
  vi: {
    title: "Quyền riêng tư",
    intro: "Tori là đồ án môn học của sinh viên. Trang này cho biết chúng tôi giữ dữ liệu gì, ai nhận được và cách bạn lấy lại hoặc xóa dữ liệu.",
    sections: [
      ["Dữ liệu chúng tôi giữ", [
        "Tài khoản: địa chỉ email và mật khẩu ở dạng không đọc ngược lại được. Nếu bạn đăng nhập bằng Google hoặc Facebook, chúng tôi giữ mã tài khoản của bạn ở dịch vụ đó.",
        "Đơn hàng và lịch hẹn: họ tên, số điện thoại, email, địa chỉ giao hàng, món hàng, số tiền và số khung của xe đã mua; với lịch thử xe hoặc kiểm tra xe là số điện thoại hoặc email bạn để lại.",
        "Sổ địa chỉ: tối đa 20 địa chỉ bạn tự lưu, gồm tên gợi nhớ, họ tên và số điện thoại người nhận, địa chỉ giao hàng. Bạn sửa hoặc xóa được bất cứ lúc nào; sổ này cũng bị xóa cùng tài khoản.",
        "Nội dung bạn gửi: đánh giá và tên hiển thị nếu bạn ghi, tin nhắn hỗ trợ, lý do trả hàng kèm ảnh, mô tả và ảnh xe cũ khi hỏi thu cũ, yêu cầu bảo hành kèm ảnh, câu hỏi cho trợ lý, cấu hình xe đã lưu và phiếu bầu.",
        "Thiết bị đang đăng nhập: tên trình duyệt, hệ điều hành, lúc đăng nhập và lúc dùng lần cuối. Danh sách này không có vị trí hay địa chỉ mạng.",
        "Địa chỉ mạng chỉ dùng để chặn việc thử quá nhiều lần, rồi bị xóa sau khoảng nửa giờ, hoặc một ngày với lịch hẹn miễn phí tại cửa hàng (kiểm tra xe, thử xe, bảo dưỡng năm đầu). Để đếm số câu hỏi cho trợ lý trong ngày, chúng tôi giữ một mã thay cho địa chỉ và xóa mã đó khi hết ngày.",
        "Mục vừa xem: tối đa 8 sản phẩm bạn vừa mở được lưu ngay trên trình duyệt (không gửi lên máy chủ). Bạn có thể xóa từng mục hoặc xóa tất cả; danh sách cũng tự xóa khi bạn đăng xuất hoặc yêu cầu xóa tài khoản.",
      ]],
      ["Ai nhận được dữ liệu", [
        "Nhân viên cửa hàng xem đơn hàng, lịch hẹn và tin nhắn hỗ trợ để phục vụ bạn.",
        "Stripe (ở chế độ thử) nhận email, mã đơn hàng, tên các món hàng hoặc dịch vụ và số tiền khi bạn trả bằng thẻ. Thông tin thẻ đi thẳng tới biểu mẫu của Stripe; chúng tôi không thấy hay lưu số thẻ.",
        "Mailtrap nhận địa chỉ email người nhận, tiêu đề, nội dung thư và liên kết xác minh hoặc mở đơn hàng (thư tài khoản và thông báo đơn hàng). Trang đang chạy thử nên thư vào hộp thư thử của nhóm.",
        "Trợ lý AI (Anthropic) nhận câu hỏi bạn gửi và tối đa 6 lượt hỏi gần nhất trong phiên, cùng thông tin sản phẩm công khai; nếu bạn đã đăng nhập và hỏi về đơn hàng, AI chỉ thấy trạng thái và hạn thanh toán của các đơn gần đây, không thấy họ tên, email, số điện thoại, địa chỉ hay đánh giá. Trước khi gửi, máy tự bỏ số điện thoại, email, liên kết, mã đơn, địa chỉ và số giấy tờ hoặc số thẻ mà nó nhận ra theo cách viết thường gặp. Thông tin viết theo cách khác và tên riêng vẫn có thể lọt qua, nên đừng nhập thông tin cá nhân.",
        "Khi nhân viên nhờ AI soạn nháp trả lời, các tin nhắn hỗ trợ gần đây của bạn và cả tin nhắn nhân viên đã trả lời trong cuộc trò chuyện đó được gửi tới Anthropic. Khi nhân viên nhờ AI tóm tắt đánh giá, nội dung và số sao của các đánh giá đã đăng được gửi, không kèm tên hiển thị. Máy lọc như trên và bỏ thêm tên trên đơn hàng khỏi tin nhắn, tên hiển thị khỏi đánh giá. Số điện thoại, địa chỉ hay tên viết theo cách khác vẫn có thể lọt qua. Nhân viên luôn đọc và tự quyết định trước khi gửi trả lời.",
        "Google hoặc Facebook chỉ tham gia khi bạn chọn đăng nhập bằng dịch vụ đó. Khi bạn đồng ý, dịch vụ chuyển lại cho chúng tôi mã tài khoản và địa chỉ email của bạn để đăng nhập; chúng tôi không xin danh bạ hay bài đăng.",
        "YouTube và Vimeo chỉ nhận yêu cầu từ trình duyệt khi bạn bấm xem video chính hãng trên trang sản phẩm; chúng tôi dùng đường dẫn nhúng bảo mật riêng tư (youtube-nocookie.com, Vimeo DNT) và không tải sẵn video khi mở trang.",
      ]],
      ["Thời gian giữ", [
        "Phiên đăng nhập hết hạn sau 7 ngày. Khi phiên kết thúc và bị xóa, câu hỏi cho trợ lý trong phiên đó cũng bị xóa.",
        "Đơn hàng, lịch hẹn, đánh giá và tin nhắn hỗ trợ chưa có hạn xóa. Mục dưới cho biết phần nào mất và phần nào ở lại khi bạn xóa tài khoản.",
        "Máy chủ giữ 7 bản sao lưu mới nhất. Dữ liệu đã xóa còn trong các bản cũ đến khi chúng bị thay.",
      ]],
      ["Khi bạn xóa tài khoản", [
        "Bạn gửi yêu cầu, quản trị viên xác nhận. Bạn cần đăng nhập trong 15 phút gần đây mới gửi được yêu cầu. Bạn có thể rút yêu cầu trước khi được xác nhận.",
        "Chúng tôi chưa xác nhận khi còn đơn hàng, yêu cầu trả hàng, yêu cầu bảo hành hoặc hoàn tiền chưa xong, có lịch hẹn hoặc xe ở xưởng, hoặc điểm thưởng đang chờ.",
        "Bị xóa: email, mật khẩu, họ tên, số điện thoại, địa chỉ, liên kết Google và Facebook, thiết bị đăng nhập, giỏ hàng, cấu hình xe, tin nhắn hỗ trợ, ảnh trả hàng, mô tả và ảnh xe cũ, nội dung và ảnh của yêu cầu bảo hành và thư chưa gửi.",
        "Được giữ nhưng không còn tên: đơn hàng, thanh toán, hoàn tiền, lịch hẹn, các bước bảo hành, số khung xe, khoản thu cũ, sổ điểm và phiếu bầu. Chúng tôi cần các mục này để đối soát và để kết quả bầu không đổi. Lý do và ghi chú nhân viên viết khi xử lý bị xóa. Mã tham chiếu thanh toán do nhân viên nhập được giữ nguyên để tra lại khoản tiền. Mô tả việc sửa xe và vị trí lắp phụ tùng cũng được giữ nguyên; nhân viên được nhắc không ghi tên hay số điện thoại vào đó. Điểm còn lại không dùng được nữa.",
        "Tên hiển thị của đánh giá bị xóa cùng tài khoản, còn nội dung và số sao vẫn hiển thị. Nếu không muốn giữ nội dung đó, hãy tự xóa đánh giá trước ở trang sản phẩm.",
        "Đơn mua không cần tài khoản được xử lý như đơn của tài khoản khi email trong đơn là email đã xác minh của tài khoản, trừ đơn đã được thêm vào tài khoản khác. Đơn dùng email khác thì không bị xóa theo; hãy thêm đơn đó vào tài khoản trước. Lịch hẹn kiểm tra xe hoặc thử xe đặt không cần tài khoản chỉ bị xóa liên hệ khi đó là email đã xác minh của tài khoản; nếu bạn để lại số điện thoại, chúng tôi không biết lịch đó là của bạn. Stripe và các dịch vụ trên giữ hồ sơ riêng của họ.",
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
        "Orders and bookings: name, phone number, email, delivery address, items, amounts and the frame number of a bike you bought; for a test ride or repair assessment, the phone number or email you leave.",
        "Address book: up to 20 addresses you choose to save, each with its label, the recipient's name and phone number, and the delivery address. You can change or delete them at any time; the book is also deleted with your account.",
        "What you send us: reviews with the display name you may add, support messages, reasons and photos for returns, the description and photos of an old bike you want to trade in, warranty requests and their photos, questions to the assistant, saved setups, and votes.",
        "Signed-in devices: browser name, operating system, time of sign-in and last use. The list holds no location and no network address.",
        "Your network address is used only to stop too many tries. It is dropped after about half an hour, or a day for free visits to a store (repair assessment, test ride, first-year service). To count the questions to the assistant in a day, we keep a code in place of the address and delete it when the day ends.",
        "Recently viewed: up to 8 products you opened are stored only in your browser (never sent to our server). You can remove items or clear the list at any time; it is also cleared when you sign out or request account deletion.",
      ]],
      ["Who receives it", [
        "Shop staff see orders, bookings and support messages so that they can help you.",
        "Stripe (in test mode) receives your email, order ID, item or service names, and amounts when you pay by card. Card details go straight to Stripe's form; we never see or store the card number.",
        "Mailtrap receives the recipient email address, subject, message text, and verification or order links for account and order emails. This site runs in test mode, so mail goes to the team's test inbox.",
        "The AI assistant (Anthropic) receives your question and up to 6 recent turns in the session, along with public product data; if you are signed in and ask about orders, it only sees the status and payment due date of recent orders, never your name, email, phone, address, or reviews. Before sending, a filter removes the phone numbers, emails, links, order codes, addresses, and ID or card numbers that it recognises by their usual form. Details typed in another form and names can still pass, so do not enter private details.",
        "When staff ask the AI to draft a reply, your recent support messages and the replies of staff in that chat go to Anthropic. When staff ask it to sum up reviews, the text and stars of published reviews go there, without display names. The same filter is used, and it also removes the name on your order from the messages and your display name from your review. A phone number, address or name typed in another form can still pass. A person always reads the draft and decides before a reply is sent.",
        "Google or Facebook are only involved if you choose to sign in with them. After you confirm, they share only your account identifier and email address with us for sign-in; we do not ask for contacts or posts.",
        "YouTube and Vimeo receive a request from your browser only when you click to play an official product video; we use privacy-enhanced embeds (youtube-nocookie.com, Vimeo DNT) and do not load them beforehand.",
      ]],
      ["How long we keep it", [
        "A sign-in ends after 7 days. When it is ended and removed, the questions you asked the assistant in it go too.",
        "Orders, bookings, reviews and support messages have no end date. The next section says what goes and what stays when you delete your account.",
        "The server keeps the 7 newest backups. Deleted data stays in older ones until they are replaced.",
      ]],
      ["When you delete your account", [
        "You send a request and an administrator confirms it. Sending it needs a sign-in from the last 15 minutes. You can withdraw it until then.",
        "We do not confirm while an order, a return, a warranty claim or a refund is open, a visit is booked or your bike is in the workshop, or reward points are on hold.",
        "Deleted: email, password, name, phone number, addresses, Google and Facebook links, signed-in devices, cart, saved setups, support messages, return photos, the description and photos of an old bike, the text and photos of warranty requests and unsent mail.",
        "Kept without your name: orders, payments, refunds, bookings, warranty steps, frame numbers, trade-in credits, the points ledger and votes. We need these for our accounts and to keep the results of a vote. The reasons and notes staff wrote while handling a case are deleted. Payment references typed by staff stay as they are, so that money can be traced. Descriptions of repair work and of where a part was fitted stay as they are too; staff are reminded not to write a name or phone number there. Points you have left can no longer be used.",
        "The display name of a review is removed with the account; its text and stars stay visible. If you do not want the text to stay, delete the review first on the product page.",
        "An order placed without an account is treated like an order of the account when its email is your account's verified email, unless another account has added it. An order under another email is not deleted with it; add it to your account first. A repair assessment or test ride booked without an account loses its contact only if that contact is your account's verified email; if you left a phone number, we cannot tell the visit is yours. Stripe and the other services keep their own records.",
      ]],
    ] as const,
    actions: "Download or delete your data", support: "Ask us on the Support page",
  },
};

export function Privacy({ locale }: { locale: Locale }) {
  const copy = privacyText[locale];
  return <article className="account-panel privacy-page">
    <h1>{copy.title}</h1>
    <p>{copy.intro}</p>
    {copy.sections.map(([title, items]) => <section key={title}>
      <h2>{title}</h2>
      <ul>{items.map((item) => <li key={item}>{item}</li>)}</ul>
    </section>)}
    <nav aria-label={copy.title}>
      <Link to="/account/security">{copy.actions}</Link>
      {policyLinks.filter(([path]) => path !== "privacy").map(([path, name]) => <Link key={path} to={`/${path}`}>{name[locale]}</Link>)}
      <Link to="/support">{copy.support}</Link>
    </nav>
  </article>;
}
