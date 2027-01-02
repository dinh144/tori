import { useEffect } from "react";
import { Link, useLocation } from "react-router";
import { Button } from "./components/ui/button";
import { PageHeader } from "./states";
import "./policies.css";
import "./privacy.css";
import type { Locale } from "./api";
import { useBankOffered } from "./sign-in-to-buy";
import { policyLinks } from "./policy-links";

export const privacyText = {
  vi: {
    title: "Quyền riêng tư",
    intro: "Tori là đồ án môn học của sinh viên. Trang này cho biết chúng tôi giữ dữ liệu gì, ai nhận được và cách bạn lấy lại hoặc xóa dữ liệu.",
    sections: [
      ["Dữ liệu chúng tôi giữ", [
        "Sản phẩm yêu thích và thông báo: tối đa 100 sản phẩm bạn lưu, đến khi bạn bỏ lưu; và tối đa 50 thông báo mới nhất, mỗi cái chỉ gồm loại, đơn hoặc yêu cầu được nói tới, thời điểm và bạn đã đọc chưa. Cả hai bị xóa cùng tài khoản.",
        "Thông báo đẩy: nếu bạn bật, chúng tôi giữ địa chỉ gửi tin của trình duyệt và khóa mã hóa để gửi tin báo đơn hàng. Chúng tôi chỉ gửi khi đơn đã xác nhận, sẵn sàng, đã gửi hoặc đã giao. Bạn tắt lúc nào cũng được; khi tắt hoặc đăng xuất thì chúng tôi xóa luôn.",
        "Tài khoản: địa chỉ email và mật khẩu ở dạng không đọc ngược lại được. Nếu bạn đăng nhập bằng Google hoặc Facebook, chúng tôi giữ mã tài khoản của bạn ở dịch vụ đó.",
        "Nếu bạn lưu họ tên và số điện thoại trong tài khoản, chúng tôi điền sẵn hai thông tin này khi bạn thanh toán. Bạn có thể sửa chúng trong tài khoản. Cả hai có trong bản tải xuống dữ liệu cá nhân và bị xóa khi tài khoản bị xóa.",
        "Đơn hàng và lịch hẹn: họ tên, số điện thoại, email, địa chỉ giao hàng, món hàng, số tiền và số khung của xe đã mua; với lịch thử xe hoặc kiểm tra xe là số điện thoại hoặc email bạn để lại.",
        "Sổ địa chỉ: tối đa 20 địa chỉ bạn tự lưu, gồm tên gợi nhớ, họ tên và số điện thoại người nhận, địa chỉ giao hàng. Bạn sửa hoặc xóa được bất cứ lúc nào; sổ này cũng bị xóa cùng tài khoản.",
        "Báo khi có hàng lại: email của bạn và phiên bản bạn chờ. Chúng tôi xóa cả hai khi email báo tin đã gửi đi hoặc không gửi được, khi bạn hủy, khi đã 180 ngày kể từ lúc bạn xác nhận, hoặc khi tài khoản dùng email đó bị xóa. Có tài khoản thì tính từ lúc bạn bấm nút. Không có tài khoản thì bạn hủy bằng liên kết trong email xác nhận. Nếu bạn không xác nhận, chúng tôi xóa sau khoảng 30 phút. Để không ai gửi quá nhiều email xác nhận tới một địa chỉ, chúng tôi giữ một mã thay cho địa chỉ đó và xóa mã sau khi hết ngày.",
        "Nội dung bạn gửi: đánh giá, tên hiển thị nếu bạn ghi và ảnh nếu bạn kèm (ai cũng xem được), tin nhắn hỗ trợ kèm ảnh, lý do trả hàng kèm ảnh, mô tả và ảnh xe cũ khi hỏi thu cũ, yêu cầu bảo hành kèm ảnh, câu hỏi cho trợ lý, cấu hình xe đã lưu, chuyến đạp chung bạn đăng ký (nhân viên cửa hàng xem được email của bạn), phiếu bầu, xe đã đăng cùng tên hiển thị nếu bạn ghi (ai cũng xem được sau khi duyệt), câu hỏi về sản phẩm và bình luận cùng tên hiển thị nếu bạn ghi (ai cũng xem được ngay), và báo cáo nội dung xấu mà chỉ nhân viên đọc. Ảnh bạn gửi được ghi lại thành tệp mới, không còn vị trí chụp hay thông tin khác về máy ảnh.",
        "Thiết bị đang đăng nhập: tên trình duyệt, hệ điều hành, lúc đăng nhập và lúc dùng lần cuối. Danh sách này không có vị trí hay địa chỉ mạng.",
        "Địa chỉ mạng chỉ dùng để chặn việc thử quá nhiều lần và để mỗi người xem một sản phẩm hay tìm một từ không có kết quả chỉ được tính một lần mỗi ngày, rồi bị xóa sau khoảng nửa giờ, hoặc khoảng một ngày với lượt xem và lịch hẹn miễn phí tại cửa hàng (kiểm tra xe, thử xe, bảo dưỡng năm đầu). Để đếm số câu hỏi cho trợ lý trong ngày, chúng tôi giữ một mã thay cho địa chỉ và xóa mã đó khi hết ngày.",
        "Trình duyệt của bạn, không phải máy chủ, nhớ ngôn ngữ, giao diện sáng hay tối, khu vực giao bạn chọn, cuộc trò chuyện với trợ lý và những gì bạn đang điền ở bước thanh toán. Hai phần cuối mất khi bạn đóng thẻ.",
        "Mục vừa xem: tối đa 8 sản phẩm bạn vừa mở được lưu ngay trên trình duyệt (không gửi lên máy chủ). Bạn có thể xóa từng mục hoặc xóa tất cả; danh sách cũng tự xóa khi bạn đăng xuất hoặc yêu cầu xóa tài khoản.",
      ]],
      ["Dùng dữ liệu để gợi ý cho bạn", [
        "Gợi ý mua thêm: chúng tôi đếm những nhóm hàng hay được mua cùng nhau trong các đơn, không cho ai xem đơn của người khác. Chỉ khi bạn bật trong tài khoản, phần “Dành cho bạn” ở trang chủ mới dùng đơn hàng và xe của chính bạn, và giỏ hàng mới dùng xe của bạn để gợi ý đồ lắp vừa.",
        "Ưu đãi điểm cá nhân: chỉ khi bạn bật, chúng tôi mới dùng ngày bạn đặt đơn, nhận xe và đưa xe vào xưởng để chọn ưu đãi. Trang tài khoản ghi lý do bạn thấy ưu đãi và có nút tắt. Chúng tôi giữ lựa chọn đó, ưu đãi đi kèm báo giá của bạn cho đến khi bạn tắt, và ưu đãi bạn đã nhận.",
        "Ngày bảo dưỡng tới ở trang “Xe của tôi”: chỉ khi bạn bật gợi ý trong tài khoản, chúng tôi mới ước tính từ ngày bạn nhận xe và các lần bảo dưỡng, sửa xe. Ngày này được tính khi bạn mở trang, không được lưu và không dùng cho việc khác.",
        "Gợi ý và ưu đãi điểm tắt sẵn, có hai nút bật, tắt riêng trong tài khoản. Tắt một nút không tắt nút kia. Khi bạn xóa tài khoản, hai lựa chọn này cũng bị xóa.",
        "Đếm chung, không kèm tên: chúng tôi đếm số lần mỗi trang sản phẩm được mở trong một ngày và số đơn đã trả tiền có sản phẩm đó để sắp xếp theo độ phổ biến, và số món đã bán để dự báo lượng bán và để quản trị viên cân nhắc giảm giá hàng bán chậm. Khoảng ngày giao dự kiến dựa vào ngày giao của các đơn trước từ cùng cửa hàng tới cùng khu vực. Khi bạn tìm mà không có kết quả, chúng tôi giữ tối đa 90 ngày chỉ những từ đã tìm, ngày và số lần để biết nên bán thêm gì, không kèm thông tin về bạn, và bỏ cả lượt tìm nếu thấy giống số điện thoại, email, mã đơn hay địa chỉ. Mọi khách thấy cùng một giá.",
      ]],
      ["Ai nhận được dữ liệu", [
        "Nhân viên cửa hàng xem đơn hàng, lịch hẹn và tin nhắn hỗ trợ để phục vụ bạn.",
        "Stripe (ở chế độ thử) nhận email, mã đơn hàng, tên các món hàng hoặc dịch vụ và số tiền khi bạn trả bằng thẻ. Thông tin thẻ đi thẳng tới biểu mẫu của Stripe; chúng tôi không thấy hay lưu số thẻ.",
        "SePay (ở chế độ thử, khi cửa hàng bật chuyển khoản) báo cho chúng tôi số tiền, thời điểm, mã giao dịch và nội dung của khoản chuyển. Khi nội dung nêu đúng một đơn hàng, chúng tôi không giữ nội dung đó; nếu không, nhân viên thấy nội dung cho đến khi xử lý xong. Số tiền và mã giao dịch được giữ để đối soát.",
        "Thư của Tori đi qua một nhà cung cấp dịch vụ email. Khi bật gửi thư thật, nhà cung cấp là Gmail của Google. Trong chế độ thử, địa chỉ người nhận, tiêu đề, nội dung và liên kết được gửi vào hộp thư thử Mailtrap của nhóm. Khi gửi thư thật, Gmail nhận các thông tin này để chuyển thư.",
        "Nói vào ô chat: nút micro dùng tính năng nhận giọng nói của trình duyệt. Nhiều trình duyệt gửi âm thanh tới hãng làm ra nó (như Google hoặc Apple) để chép thành chữ. Tori không nhận và không giữ âm thanh; chỉ câu chữ bạn tự bấm gửi mới tới cửa hàng.",
        "Trợ lý AI (Anthropic) nhận câu hỏi bạn gửi và tối đa 6 lượt hỏi gần nhất trong phiên, cùng thông tin sản phẩm công khai; nếu bạn đã đăng nhập và hỏi về đơn hàng, AI chỉ thấy trạng thái và hạn thanh toán của các đơn gần đây, không thấy họ tên, email, số điện thoại, địa chỉ hay đánh giá. Trước khi gửi, máy tự bỏ số điện thoại, email, liên kết, mã đơn, địa chỉ và số giấy tờ hoặc số thẻ mà nó nhận ra theo cách viết thường gặp. Thông tin viết theo cách khác và tên riêng vẫn có thể lọt qua, nên đừng nhập thông tin cá nhân. Khi bạn bấm “Hỏi trợ lý AI” ở trang Xưởng xe, phần mô tả lỗi của xe cũng được lọc như vậy rồi gửi đến đó, và Tori không lưu phần mô tả này.",
        "Nếu bạn bật phần trợ lý nhớ chiều cao và ngân sách trong tài khoản, chúng tôi lưu hai con số đó và gửi cho AI khi phù hợp với câu hỏi. Khi bạn tắt, chúng tôi xóa hai con số đã lưu trong tài khoản, nhưng câu trả lời cũ vẫn có thể nhắc lại chúng và được gửi cho AI trong các lượt tiếp theo. Nhân viên cũng có thể thấy chúng nếu cửa hàng còn giữ câu trả lời chưa tốt để xem lại. Bấm “Chat mới” để xóa lịch sử và các câu trả lời chưa tốt trong phiên hiện tại.",
        "Chụp nhãn tìm sản phẩm: khi bạn bấm gửi, Anthropic nhận ảnh để đọc nhãn. Tori không lưu ảnh và không thể cam kết khi nào Anthropic xóa ảnh.",
        "Nếu bạn đồng ý cho AI xem ảnh xe thu cũ, Anthropic nhận ảnh đã xóa thông tin máy ảnh và vị trí chụp. Chỉ chụp xe đạp. Tori lưu ảnh và ghi chú AI kèm yêu cầu thu cũ. Nhân viên xem ghi chú và tự quyết định mức báo giá.",
        "Khi nhân viên nhờ AI soạn nháp trả lời, các tin nhắn hỗ trợ gần đây của bạn và cả tin nhắn nhân viên đã trả lời trong cuộc trò chuyện đó được gửi tới Anthropic. Khi nhân viên nhờ AI tóm tắt đánh giá, nội dung và số sao của các đánh giá đã đăng được gửi, không kèm tên hiển thị. Máy lọc như trên và cố bỏ thêm tên trên đơn hàng khỏi tin nhắn, tên hiển thị khỏi đánh giá. Số điện thoại, địa chỉ hay tên viết theo cách khác vẫn có thể lọt qua. Nhân viên luôn đọc và tự quyết định trước khi gửi trả lời.",
        "Google hoặc Facebook chỉ tham gia khi bạn chọn đăng nhập bằng dịch vụ đó. Khi bạn đồng ý, dịch vụ chuyển lại cho chúng tôi mã tài khoản và địa chỉ email của bạn để đăng nhập; chúng tôi không xin danh bạ hay bài đăng.",
        "YouTube và Vimeo chỉ nhận yêu cầu từ trình duyệt khi bạn bấm xem video chính hãng trên trang sản phẩm; chúng tôi dùng đường dẫn nhúng bảo mật riêng tư (youtube-nocookie.com, Vimeo DNT) và không tải sẵn video khi mở trang.",
      ]],
      ["Thời gian giữ", [
        "Phiên đăng nhập hết hạn sau 7 ngày. Khi phiên kết thúc và bị xóa, câu hỏi cho trợ lý trong phiên đó cũng bị xóa. Câu trợ lý trả lời chưa tốt được giữ thêm tối đa 90 ngày để cửa hàng xem lại, hoặc tới khi bạn xóa tài khoản, hay bấm Chat mới trước khi đăng xuất hoặc trước khi phiên truy cập hết hạn. Cửa hàng dạy trợ lý bằng câu tự viết, không chép lại câu của bạn.",
        "Đơn hàng, lịch hẹn, đánh giá và tin nhắn hỗ trợ chưa có hạn xóa. Mục dưới cho biết phần nào mất và phần nào ở lại khi bạn xóa tài khoản.",
        "Máy chủ giữ 7 bản sao lưu mới nhất và bản cuối cùng của mỗi ngày trong 7 ngày gần nhất có sao lưu. Dữ liệu đã xóa còn trong các bản cũ đến khi chúng bị thay.",
      ]],
      ["Khi bạn xóa tài khoản", [
        "Bạn gửi yêu cầu, quản trị viên xác nhận. Bạn cần đăng nhập trong 15 phút gần đây mới gửi được yêu cầu. Bạn có thể rút yêu cầu trước khi được xác nhận.",
        "Chúng tôi chưa xác nhận khi còn đơn hàng, yêu cầu trả hàng, yêu cầu bảo hành hoặc hoàn tiền chưa xong, có lịch hẹn hoặc xe ở xưởng, điểm thưởng đang chờ, hoặc có khoản thu cũ của chiếc xe cửa hàng đã nhận quay lại sau khi bạn gửi yêu cầu.",
        "Bị xóa: email, mật khẩu, họ tên, số điện thoại, địa chỉ, liên kết Google và Facebook, thiết bị đăng nhập, giỏ hàng, cấu hình xe, sản phẩm yêu thích, thông báo, đăng ký chuyến đạp chung, xe đã đăng, câu hỏi và bình luận của bạn cùng câu trả lời, báo cáo nội dung của bạn, tin nhắn hỗ trợ kèm ảnh, ảnh trong đánh giá, ảnh trả hàng, mô tả và ảnh xe cũ, nội dung và ảnh của yêu cầu bảo hành và thư chưa gửi.",
        "Được giữ nhưng không còn tên: đơn hàng, thanh toán, hoàn tiền, lịch hẹn, các bước bảo hành, số khung xe, khoản thu cũ, sổ điểm và phiếu bầu. Chúng tôi cần các mục này để đối soát và để kết quả bầu không đổi. Lý do và ghi chú nhân viên viết khi xử lý bị xóa. Mã tham chiếu thanh toán do nhân viên nhập được giữ nguyên để tra lại khoản tiền. Mô tả việc sửa xe và vị trí lắp phụ tùng cũng được giữ nguyên; nhân viên được nhắc không ghi tên hay số điện thoại vào đó. Điểm còn lại không dùng được nữa.",
        "Tên hiển thị và ảnh của đánh giá bị xóa cùng tài khoản, còn nội dung và số sao vẫn hiển thị. Nếu không muốn giữ nội dung đó, hãy tự xóa đánh giá trước ở trang sản phẩm.",
        "Đơn mua không cần tài khoản được xử lý như đơn của tài khoản khi email trong đơn là email đã xác minh của tài khoản, trừ đơn đã được thêm vào tài khoản khác. Đơn dùng email khác thì không bị xóa theo; hãy thêm đơn đó vào tài khoản trước. Lịch hẹn kiểm tra xe hoặc thử xe đặt không cần tài khoản chỉ bị xóa liên hệ khi đó là email đã xác minh của tài khoản; nếu bạn để lại số điện thoại, chúng tôi không biết lịch đó là của bạn. Đơn mua tại quầy chỉ ghi tên hoặc số điện thoại cũng không được tìm thấy khi bạn xóa tài khoản hoặc tải dữ liệu; hãy nhắn cho nhân viên ở trang Hỗ trợ, kèm cửa hàng và ngày mua, để yêu cầu xem hoặc xóa. Stripe và các dịch vụ trên giữ hồ sơ riêng của họ.",
      ]],
    ] as const,
    actions: "Quản lý dữ liệu cá nhân",
    contents: "Tìm theo mục",
    groups: ["Tài khoản và đơn hàng", "Nội dung bạn gửi", "Thiết bị và trình duyệt"],
    support: "Hỏi chúng tôi ở trang Hỗ trợ",
  },
  en: {
    title: "Privacy",
    intro: "Tori is student coursework. This page says what we keep, who receives it, and how you get your data back or have it deleted.",
    sections: [
      ["What we keep", [
        "Favourites and notifications: up to 100 products you save, until you remove them; and up to your 50 newest notifications, each only its type, the order or request it is about, its time and whether you have read it. Both are deleted with your account.",
        "Push notifications: if you turn them on, we keep your browser's push endpoint and an encryption key to send order alerts. We only send when an order is confirmed, ready, shipped or delivered. You can turn them off at any time; turning them off or signing out deletes the endpoint.",
        "Account: your email address and your password in a form that cannot be read back. If you sign in with Google or Facebook, we keep your account number at that service.",
        "If you save your name and phone number in your account, we fill them in at checkout. You can edit them in your account. Both are included in your personal data download and removed when your account is deleted.",
        "Orders and bookings: name, phone number, email, delivery address, items, amounts and the frame number of a bike you bought; for a test ride or repair assessment, the phone number or email you leave.",
        "Address book: up to 20 addresses you choose to save, each with its label, the recipient's name and phone number, and the delivery address. You can change or delete them at any time; the book is also deleted with your account.",
        "Back-in-stock emails: your email address and the version you wait for. We delete both when that one email is sent or cannot be sent, when you cancel, 180 days after you confirmed, or when the account with that address is deleted. With an account, the days count from when you pressed the button. Without an account, you cancel with the link in the confirmation email. If you do not confirm, we delete them after about 30 minutes. So that nobody can send too many confirmation emails to one address, we keep a code in place of that address and delete the code after the day ends.",
        "What you send us: reviews with the display name you may add and the photos you may attach (public), support messages and their photos, reasons and photos for returns, the description and photos of an old bike you want to trade in, warranty requests and their photos, questions to the assistant, saved setups, the group rides you sign up for (store staff see your email), votes, builds you posted with the display name you may add (public once approved), product questions and comments with the display name you may add (public at once), and your reports of bad content, which only staff read. The photos you send are written out as new files, without the place or other data of the camera.",
        "Signed-in devices: browser name, operating system, time of sign-in and last use. The list holds no location and no network address.",
        "Your network address is used only to stop too many tries and to count each visitor once a day on a product page or for a search that finds nothing. It is dropped after about half an hour, or about a day for page views and free visits to a store (repair assessment, test ride, first-year service). To count the questions to the assistant in a day, we keep a code in place of the address and delete it when the day ends.",
        "Your browser, not our server, remembers your language, light or dark theme, the delivery area you chose, the chat with the assistant and what you are typing at checkout. The last two are gone when you close the tab.",
        "Recently viewed: up to 8 products you opened are stored only in your browser (never sent to our server). You can remove items or clear the list at any time; it is also cleared when you sign out or request account deletion.",
      ]],
      ["Using data to suggest things to you", [
        "Suggestions: we count which kinds of goods are often bought together across orders, and show nobody another person's order. Only when you turn it on in your account does “For you” on the home page use your own orders and bikes, and the cart use your bikes to suggest items that fit them.",
        "Personal point offers: only when you turn them on, we use the dates of your orders, of receiving your bike and of your workshop visits to choose one. Your account page says why you see an offer and has a switch to turn offers off. We keep that choice, the offer that came with a price quote until you turn offers off, and the offers you took.",
        "The next service date on “My bikes”: only when you turn suggestions on in your account, we estimate it from the day you received the bike and its services and repairs. It is worked out when you open the page, not stored, and used for nothing else.",
        "Suggestions and point offers are off at first, with two separate switches in your account. Turning one off leaves the other on. When you delete your account, both choices are deleted too.",
        "Counted for everyone, without names: we count how often each product page is opened in a day and the paid orders with that product to sort products by popularity, and the items sold to forecast sales and to let an administrator consider a lower price for slow goods. The expected delivery dates come from the delivery dates of past orders from the same store to the same area. When a search finds nothing, we keep for up to 90 days only the words, the day and a count, to decide what to sell, with nothing about you, and we drop the whole search if it looks like it holds a phone number, email, order code or address. Every customer sees the same price.",
      ]],
      ["Who receives it", [
        "Shop staff see orders, bookings and support messages so that they can help you.",
        "Stripe (in test mode) receives your email, order ID, item or service names, and amounts when you pay by card. Card details go straight to Stripe's form; we never see or store the card number.",
        "SePay (in test mode, when the shop has bank transfer switched on) tells us the amount, time, bank reference and text of a transfer. When the text names one order, we do not keep the text; otherwise staff see it until they have dealt with the money. The amount and the bank reference stay for our accounts.",
        "Tori uses a mail service provider. Once live delivery is enabled, that provider is Gmail by Google. In test mode, the recipient address, subject, message content and links go to the team’s Mailtrap test inbox. With live delivery on, Gmail receives these details to deliver the email.",
        "Speaking into the chat: the microphone button uses the speech recognition of your browser. Many browsers send the sound to their maker (such as Google or Apple) to turn it into text. Tori neither receives nor keeps the sound; only the text you send yourself reaches the shop.",
        "The AI assistant (Anthropic) receives your question and up to 6 recent turns in the session, along with public product data; if you are signed in and ask about orders, it only sees the status and payment due date of recent orders, never your name, email, phone, address, or reviews. Before sending, a filter removes the phone numbers, emails, links, order codes, addresses, and ID or card numbers that it recognises by their usual form. Details typed in another form and names can still pass, so do not enter private details. When you press “Ask the AI assistant” on the Workshop page, your description of the bike’s fault is filtered the same way and sent there too, and Tori does not keep it.",
        "If you let the assistant remember your height and budget, we save those numbers in your account and send them to the AI when they are relevant to your question. Turning it off deletes the saved numbers from your account, but past replies may still quote them and be sent to the AI in later turns. Staff may also see them in replies the shop keeps for review. Use “New chat” to clear the current session’s history and replies kept for review.",
        "Label scan: when you choose to send a photo, Anthropic receives it to read the label. Tori does not store it or promise when Anthropic deletes it.",
        "If you opt in to an AI review of your trade-in photos, Anthropic receives the photos with camera and location metadata removed. Photograph only the bike. Tori keeps the photos and AI note with the trade-in request. Staff consider the note and decide the quote.",
        "When staff ask the AI to draft a reply, your recent support messages and the replies of staff in that chat go to Anthropic. When staff ask it to sum up reviews, the text and stars of published reviews go there, without display names. The same filter is used, and it also tries to remove the name on your order from the messages and your display name from your review. A phone number, address or name typed in another form can still pass. A person always reads the draft and decides before a reply is sent.",
        "Google or Facebook are only involved if you choose to sign in with them. After you confirm, they share only your account identifier and email address with us for sign-in; we do not ask for contacts or posts.",
        "YouTube and Vimeo receive a request from your browser only when you click to play an official product video; we use privacy-enhanced embeds (youtube-nocookie.com, Vimeo DNT) and do not load them beforehand.",
      ]],
      ["How long we keep it", [
        "A sign-in ends after 7 days. When it is ended and removed, the questions you asked the assistant in it go too. One it did not answer well is kept for the shop to review for up to 90 days, or until you delete your account, or press New chat before you sign out or your visit expires. The shop teaches the assistant in its own words and does not copy yours.",
        "Orders, bookings, reviews and support messages have no end date. The next section says what goes and what stays when you delete your account.",
        "The server keeps the 7 newest backups and the last one of each of the 7 newest days with a backup. Deleted data stays in older ones until they are replaced.",
      ]],
      ["When you delete your account", [
        "You send a request and an administrator confirms it. Sending it needs a sign-in from the last 15 minutes. You can withdraw it until then.",
        "We do not confirm while an order, a return, a warranty claim or a refund is open, a visit is booked or your bike is in the workshop, reward points are on hold, or a trade-in credit for a bike the store already has came back after you asked.",
        "Deleted: email, password, name, phone number, addresses, Google and Facebook links, signed-in devices, cart, saved setups, favourites, notifications, group ride sign-ups, builds you posted, your questions and comments with the answers to them, your reports of content, support messages and their photos, the photos of your reviews, return photos, the description and photos of an old bike, the text and photos of warranty requests and unsent mail.",
        "Kept without your name: orders, payments, refunds, bookings, warranty steps, frame numbers, trade-in credits, the points ledger and votes. We need these for our accounts and to keep the results of a vote. The reasons and notes staff wrote while handling a case are deleted. Payment references typed by staff stay as they are, so that money can be traced. Descriptions of repair work and of where a part was fitted stay as they are too; staff are reminded not to write a name or phone number there. Points you have left can no longer be used.",
        "The display name and the photos of a review are removed with the account; its text and stars stay visible. If you do not want the text to stay, delete the review first on the product page.",
        "An order placed without an account is treated like an order of the account when its email is your account's verified email, unless another account has added it. An order under another email is not deleted with it; add it to your account first. A repair assessment or test ride booked without an account loses its contact only if that contact is your account's verified email; if you left a phone number, we cannot tell the visit is yours. A purchase at the counter with only a name or phone number is not found either when you delete your account or download your data; message staff on the Support page with the store and the date to ask for a copy or deletion. Stripe and the other services keep their own records.",
      ]],
    ] as const,
    actions: "Manage personal data",
    contents: "Browse sections",
    groups: ["Account and orders", "Content you send", "Devices and browsers"],
    support: "Ask us on the Support page",
  },
};

const privacySections = ["data-we-keep", "suggestions", "recipients", "retention", "account-deletion"] as const;

function PrivacyItems({ items }: { items: readonly string[] }) {
  return <ul>{items.map((item) => <li key={item}>{item}</li>)}</ul>;
}

export function Privacy({ locale }: { locale: Locale }) {
  const copy = privacyText[locale];
  const bank = useBankOffered();
  const { hash } = useLocation();
  const [[inventoryTitle, inventory], ...sections] = copy.sections;
  useEffect(() => {
    const id = hash.slice(1);
    if (privacySections.some((section) => section === id)) document.getElementById(id)?.scrollIntoView();
  }, [hash]);
  return <article className="shop-policy shop-privacy">
    <PageHeader title={copy.title} description={copy.intro} />
    <div className="policy-split">
      <div className="privacy-sidebar">
        <Button className="privacy-manage" render={<Link to="/account/security" />}>{copy.actions}</Button>
        <div className="privacy-index">
          <p>{copy.contents}</p>
          <nav className="policy-index" aria-label={copy.contents}>
            {copy.sections.map(([title], index) => <a key={title} href={`#${privacySections[index]}`}>{title}</a>)}
          </nav>
        </div>
      </div>
      <div className="policy-reading">
        <section className="policy-section">
          <h2 id={privacySections[0]} tabIndex={-1}>{inventoryTitle}</h2>
          <div className="privacy-group">
            <h3>{copy.groups[0]}</h3>
            <PrivacyItems items={[inventory[0], ...inventory.slice(2, 7)]} />
          </div>
          <div className="privacy-group">
            <h3>{copy.groups[1]}</h3>
            <PrivacyItems items={inventory.slice(7, 8)} />
            <div className="privacy-jumps">
              <a href={`#${privacySections[2]}`}>{copy.sections[2][0]}</a>
              <a href={`#${privacySections[3]}`}>{copy.sections[3][0]}</a>
            </div>
          </div>
          <div className="privacy-group">
            <h3>{copy.groups[2]}</h3>
            <PrivacyItems items={[inventory[1], ...inventory.slice(8)]} />
          </div>
        </section>
        {sections.map(([title, items], index) => <section className="policy-section" key={title}>
          <h2 id={privacySections[index + 1]} tabIndex={-1}>{title}</h2>
          <PrivacyItems items={items.filter((item) => bank || !item.startsWith("SePay"))} />
        </section>)}
        <nav className="policy-related" aria-label={copy.title}>
          {policyLinks.filter(([path]) => path !== "privacy").map(([path, name]) => <Link key={path} to={`/${path}`}>{name[locale]}</Link>)}
          <Link to="/support">{copy.support}</Link>
        </nav>
      </div>
    </div>
  </article>;
}
