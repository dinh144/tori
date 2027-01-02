import { useEffect } from "react";
import { Link, useLocation } from "react-router";
import { ChevronDown } from "lucide-react";
import type { Locale } from "./api";
import { useBankOffered } from "./sign-in-to-buy";
import { policyLinks } from "./policy-links";
import { PageHeader } from "./states";
import { Button } from "./components/ui/button";
import "./policies.css";

const bankTerms = {
  vi: "Khi cửa hàng bật chuyển khoản, trang đơn hàng hiện mã VietQR có sẵn số tiền và nội dung. Đây cũng là chế độ thử: đừng chuyển tiền thật. Đơn chỉ được trả khi nhận đúng số tiền, đúng nội dung trong 30 phút giữ hàng; khoản thiếu, thừa, trễ hoặc chuyển thêm lần nữa được nhân viên trả lại.",
  en: "When the shop has bank transfer switched on, the order page shows a VietQR code with the amount and the text filled in. This is test mode too: do not send real money. An order is paid only by exactly that amount and text within the 30-minute hold; staff send back a transfer that is too small, too large, late or repeated.",
};

export const policyCopy = {
  terms: {
    vi: {
      title: "Điều khoản",
      intro: "Tori là đồ án môn học của sinh viên và không bán hàng thật. Mọi đơn hàng, tồn kho và thanh toán trên trang đều chỉ phục vụ việc thử nghiệm và trình bày đồ án.",
      sections: [
        ["Phạm vi và giá bán", [
          "Thông số và ảnh sản phẩm thuộc về các hãng xe và phụ kiện. Số lượng tồn kho, khung giờ nhận hàng và giờ mở cửa xưởng là dữ liệu mẫu.",
          "Giá hiển thị bằng VND khi chọn Tiếng Việt hoặc USD khi chọn English. Giá có dấu ≈ được quy đổi từ giá hãng công bố ở nước ngoài, chưa gồm thuế và vận chuyển. Tỷ giá USD được cập nhật mỗi ngày; nếu không lấy được tỷ giá mới, hệ thống tạm dùng tỷ giá gần nhất đã lưu trong tối đa 3 ngày.",
          "Thêm sản phẩm vào giỏ hàng không giữ hàng. Mỗi giỏ chứa tối đa 10 món khác nhau.",
        ]],
        ["Đặt hàng và thanh toán thử", [
          "Thanh toán bằng thẻ chạy qua Stripe ở chế độ thử (sandbox) và không trừ tiền thật. Vui lòng không nhập thẻ thật.",
          bankTerms.vi,
          "Khi cửa hàng bật trả tiền mặt khi nhận hàng, bước Kiểm tra đơn hiện lựa chọn này cho tài khoản đã xác minh email và đơn không có dịch vụ xưởng: nhận tại cửa hàng đang có sẵn hàng, hoặc giao tận nơi từ một cửa hàng với đơn chỉ gồm phụ kiện, tổng tiền kể cả phí giao dưới 1.000.000 ₫. Tính cả các đơn tiền mặt chưa trả, mỗi tài khoản và mỗi số điện thoại có tối đa 3 đơn, và mỗi tài khoản có tối đa 2 cái của cùng một biến thể (cỡ, màu).",
          "Đơn tiền mặt giữ hàng đến hạn ghi ở trang đơn hàng: 24 giờ sau khung giờ nhận tại cửa hàng, hoặc hết ngày giao mà cửa hàng lên kế hoạch (ít nhất 24 giờ sau khi đặt) nếu kiện chưa được gửi. Quá hạn, đơn tự đóng. Kiện giao thu tiền mặt được giao tối đa 2 lần.",
          "Kiện đã trả bằng thẻ cũng được giao tối đa 2 lần. Nếu không gặp bạn cả 2 lần hoặc bạn từ chối nhận, kiện về cửa hàng. Khi cửa hàng ghi nhận hàng đã về, số tiền bạn đã trả cho các món trong kiện được hoàn vào thẻ; phí giao hàng không được hoàn vì hàng đã được đi giao.",
          "Đơn trả bằng thẻ trên 99.999.999 ₫, nhận tại cửa hàng đang có sẵn hàng và không có dịch vụ xưởng, được đặt cọc 10% bằng thẻ, phần còn lại trả tại cửa hàng. Hàng được giữ 7 ngày từ khi trả cọc. Nếu đơn bị hủy hoặc quá hạn trước khi nhận hàng, toàn bộ tiền cọc được hoàn lại. Đơn đặt cọc và đơn tiền mặt chưa trả đủ được tính chung vào các giới hạn trên.",
          "Báo giá có hiệu lực trong 10 phút. Khi bắt đầu thanh toán bằng thẻ, hệ thống giữ hàng và lịch hẹn trong 30 phút, hoặc đến giờ bắt đầu lịch xưởng trong đơn nếu giờ đó đến sớm hơn. Nếu xác nhận thanh toán bằng thẻ đến muộn, đơn chỉ được giữ khi hàng và lịch vẫn còn; nếu không, khoản thanh toán thử được hoàn lại toàn bộ.",
          "Mã giảm giá (tối đa 3 mã mỗi đơn) và điểm thưởng chỉ áp dụng cho tiền hàng, không áp dụng cho dịch vụ xưởng. Mã giảm giá, điểm thưởng và khoản thu cũ không dùng chung trong cùng một đơn. Điểm thưởng không đổi thành tiền mặt.",
        ]],
        ["Thu cũ đổi mới", [
          "Khách có tài khoản gửi mô tả và 1–3 ảnh xe cũ. Cửa hàng xem ảnh rồi báo khoản thu cũ, có hiệu lực 30 ngày; hết hạn, bạn có thể gửi yêu cầu lại.",
          "Khoản thu cũ dùng một lần, chỉ trừ vào giá xe đạp trên một đơn nhận tại cửa hàng, không vượt quá giá xe và không đổi ra tiền mặt.",
          "Bạn mang xe cũ đến khi nhận xe mới. Nếu không mang xe cũ hoặc xe không đúng báo giá, cửa hàng không giao xe mới, hủy đơn và hoàn lại tiền bạn đã trả, trừ tiền dịch vụ xưởng đã bắt đầu hoặc đã làm xong.",
          "Nếu cửa hàng đã nhận xe cũ mà sau đó bạn không giữ xe mới nào đã dùng khoản thu cũ, khoản thu cũ có hiệu lực thêm 30 ngày kể từ ngày được trả lại. Đơn sau dùng khoản này không cần mang xe cũ nữa.",
        ]],
        ["Dịch vụ xưởng và bảo hành", [
          "Bạn tự đổi được lịch thử xe trên web đến giờ hẹn, tối đa 3 lần. Các lịch hẹn khác tự đổi được đến 24 giờ trước giờ hẹn. Khi không tự đổi được nữa, hãy nhờ cửa hàng đổi giúp trước giờ hẹn. Lịch nào cũng hủy được đến giờ hẹn. Khi đó, tiền dịch vụ đã trả được hoàn toàn bộ.",
          "Phí vắng hẹn là 30% số tiền dịch vụ đã trả và chỉ áp dụng khi nhân viên ghi nhận lý do từ 15 phút sau giờ hẹn.",
          "Đạp thử xe, đánh giá sửa chữa và một lần bảo dưỡng trong năm đầu cho mỗi xe đã mua là miễn phí. Vắng hẹn bảo dưỡng năm đầu được tính là đã dùng lượt đó, trừ khi cửa hàng điều chỉnh. Khi trả xe xong, lịch bảo dưỡng năm đầu đã đặt cho xe đó bị hủy; đổi cỡ thì lịch vẫn giữ.",
          "Thông tin bảo hành trên trang sản phẩm được tóm tắt từ trang chính thức của từng hãng. Tori không cam kết bảo hành vượt ngoài những gì được ghi nhận.",
          "Khi gửi yêu cầu bảo hành từ trang đơn hàng, bạn có thể đính kèm tối đa 3 ảnh JPEG hoặc PNG (mỗi ảnh tối đa 8 MiB và 4096 × 4096 px); chỉ bạn và nhân viên xử lý yêu cầu xem được các ảnh này.",
        ]],
        ["Tài khoản, đánh giá và trợ lý AI", [
          "Bạn có thể đặt đơn không cần tài khoản, hoặc đăng ký bằng email và mật khẩu (cũng có thể đăng nhập bằng Google hoặc Facebook khi được bật).",
          "Chỉ khách đã nhận sản phẩm mới viết được đánh giá cho sản phẩm đó. Đánh giá do nhóm làm đồ án thêm vào để trình diễn luôn có nhãn “Đánh giá mẫu” và không tính vào điểm trung bình.",
          "Trợ lý AI tra cứu danh mục, tồn kho và trạng thái đơn gần đây của bạn (khi đã đăng nhập), đồng thời có thể đề xuất món hàng vào giỏ để bạn tự xác nhận; trợ lý không thể đặt đơn hay xử lý thanh toán. Khi cần hỗ trợ, hãy nhắn nhân viên ở trang Hỗ trợ.",
        ]],
      ] as const,
      support: "Hỏi chúng tôi ở trang Hỗ trợ",
    },
    en: {
      title: "Terms",
      intro: "Tori is student coursework and does not sell real goods. All orders, stock levels, and payments on this site are for testing and demonstration only.",
      sections: [
        ["Scope and prices", [
          "Product specifications and photos belong to the bike and gear brands. Stock counts, pickup windows, and workshop hours are demonstration data.",
          "Prices display in VND for Tiếng Việt or USD for English. Prices marked ≈ are converted from the maker’s price abroad, before tax and shipping. The USD rate refreshes daily and falls back to the last stored rate for up to 3 days if the feed is unavailable.",
          "Adding items to your cart does not reserve stock. Each cart holds up to 10 different items.",
        ]],
        ["Orders and test payments", [
          "Card payments run through Stripe in test mode (sandbox) and charge no real money. Never enter a real card.",
          bankTerms.en,
          "While the shop has cash on receipt switched on, Checkout Review shows it for accounts with a verified email and orders without workshop services: pickup at a store that already has the goods, or delivery from one store of accessories alone, with a total under ₫1,000,000 including the delivery fee. Counting unpaid cash orders, each account and each phone number can have at most 3 orders, and each account at most 2 units of the same variant (size, colour).",
          "A cash order holds its goods until the time on the order page: 24 hours after the pickup window, or the end of the delivery day the store planned (at least 24 hours after ordering) if the shipment has not left. After that the order closes by itself. A cash shipment gets at most 2 delivery attempts.",
          "A shipment paid by card also gets at most 2 delivery attempts. If we miss you both times, or you refuse it, it goes back to the store. Once the store records that the items are back, what you paid for them is refunded to your card; the delivery fee is not refunded, because the delivery was made.",
          "A card order above ₫99,999,999, for pickup at a store that already has the goods and without workshop services, is paid with a 10% deposit by card and the rest at the store, both in VND. The goods are held for 7 days from the payment of the deposit. If the order is cancelled or runs out before pickup, the whole deposit is refunded. Deposit orders and cash orders that are not fully paid count together towards the limits above.",
          "Quotes expire after 10 minutes. Starting a card payment holds stock and appointments for 30 minutes, or until the workshop visit in the order starts if that is sooner. If card payment confirmation arrives late, the order is kept only while everything is still available; otherwise, the test payment is refunded in full.",
          "Discount codes (up to 3 per order) and reward points apply to goods only, not workshop services. Discount codes, reward points and a trade-in credit cannot be combined in the same order. Reward points are never paid out as money.",
        ]],
        ["Trade-ins", [
          "Customers with an account send a description and 1–3 photos of the old bike. The store looks at the photos and quotes a credit, valid for 30 days; after that you can ask again.",
          "A credit is used once, only against the price of bikes on one store pickup order, never above that price and never paid out as money.",
          "Bring the old bike when you collect the new one. If it is missing or does not match the quote, the store does not hand over the new bike, cancels the order and refunds what you paid, except for workshop services already started or done.",
          "If the store has taken the old bike and you then keep no new bike that the credit paid for, it is valid for 30 new days from the day it comes back. A later order that uses it does not need the old bike again.",
        ]],
        ["Workshop services and warranty", [
          "You can move a test ride online until it starts, at most 3 times. You can move any other visit online up to 24 hours before it starts. When you can no longer move a visit online, ask the store before it starts. You can cancel any visit until it starts. What you paid for the service is then refunded in full.",
          "A 30% no-show fee applies only when staff record a reason at least 15 minutes after the scheduled start.",
          "Test rides, repair assessments and one service in the first year for each bike you bought are free. A missed first-year visit uses it up unless the store corrects it. Once a bike is returned, its booked first-year visit is cancelled; a size exchange keeps it.",
          "Warranty information on product pages is summarised from each brand’s official page. Tori does not grant extra warranty promises beyond what is recorded.",
          "With a warranty request from the order page, you may attach up to 3 JPEG or PNG photos (each up to 8 MiB and 4096 × 4096 px); only you and staff handling the request can view them.",
        ]],
        ["Accounts, reviews and AI assistant", [
          "You can order without an account, or sign up with email and password (or Google or Facebook when enabled).",
          "Only customers who received a product can review it. Reviews that the project team added for demonstration always carry the label “Sample review” and do not count in the average.",
          "The AI assistant checks the catalogue, stock, and the status of your recent orders (when signed in), and can propose a cart item for your confirmation; it cannot place orders or process payments. For help, message staff on the Support page.",
        ]],
      ] as const,
      support: "Ask us on the Support page",
    },
  },
  shipping: {
    vi: {
      title: "Giao hàng",
      intro: "Tori là đồ án môn học của sinh viên nên không gửi kiện hàng thật. Trang này mô tả cách giao hàng và nhận tại cửa hàng đang chạy trong môi trường thử của Tori.",
      sections: [
        ["Phạm vi giao hàng và phí", [
          "Dịch vụ giao hàng áp dụng cho các khu vực đang hoạt động tại 34 tỉnh, thành phố của Việt Nam.",
          "Phí giao hàng tính theo tỉnh, thành phố và tổng khối lượng đơn hàng (mức thử mặc định chia theo mốc tối đa 2 kg, 5 kg và 30 kg, với phí ở Hà Nội và TP.HCM thấp hơn các tỉnh khác). Phí chính xác và ngày dự kiến giao hiện ở bước Kiểm tra đơn trước khi bạn đặt đơn.",
          "Sản phẩm chưa có cân nặng chính thức hoặc đơn vượt mức khối lượng hỗ trợ không thể giao tận nơi và chỉ nhận tại cửa hàng.",
          "Mỗi kiện được giao tối đa 2 lần. Nếu không gặp bạn cả 2 lần hoặc bạn từ chối nhận, kiện về cửa hàng. Nếu bạn đã trả bằng thẻ, số tiền bạn đã trả cho các món trong kiện được hoàn vào thẻ sau khi hàng về, còn phí giao hàng không được hoàn.",
          "Chuyến giao hiện ở trang đơn hàng là mô phỏng. Không có hãng vận chuyển nào, và điểm đến trên bản đồ chỉ là khoảng giữa phường, xã, không phải địa chỉ của bạn.",
        ]],
        ["Nhận tại 2 cửa hàng Hà Nội và TP.HCM", [
          "Nhận tại cửa hàng không mất phí tại hai cửa hàng mẫu: Hà Nội và TP.HCM (địa chỉ cụ thể chưa được công bố; giờ mở cửa từng ngày có ở trang Cửa hàng).",
          "Khi hàng đã có sẵn tại cửa hàng bạn chọn, bạn chọn khung giờ nhận ngay khi thanh toán (đơn có xe đạp cần ít nhất 24 giờ chuẩn bị trước khi nhận).",
          "Khi cần chuyển hàng từ cửa hàng còn lại, thời gian chuyển dự kiến là 3–5 ngày; bạn chọn giờ nhận sau khi cửa hàng xác nhận hàng đã về.",
          "Đơn dùng khoản thu cũ chỉ nhận tại cửa hàng; hãy mang xe cũ theo khi đến nhận, trừ khi cửa hàng đã nhận xe đó.",
        ]],
        ["Hủy trước khi giao hoặc nhận", [
          "Với đơn giao hàng, bạn có thể hủy từng kiện hàng khi kiện còn đang chuẩn bị (chưa gửi đi). Phí giao hàng chỉ được hoàn khi mọi kiện trong đơn đều bị hủy trước khi gửi.",
          "Với đơn nhận tại cửa hàng, bạn có thể hủy toàn bộ hàng trước khi nhân viên ghi nhận đã giao hàng. Nếu lịch hẹn xưởng cần món hàng này, hãy hủy lịch hẹn trước.",
          "Email trạng thái đơn (sẵn sàng nhận, đã gửi, đã giao, đã về cửa hàng) đi qua hàng đợi thư của hệ thống và được gửi vào hộp thư thử Mailtrap của nhóm.",
        ]],
      ] as const,
      stores: "Xem cửa hàng và tồn kho",
      support: "Hỏi chúng tôi ở trang Hỗ trợ",
    },
    en: {
      title: "Shipping",
      intro: "Tori is student coursework, so no real packages are shipped. This page describes how delivery and store pickup work in Tori’s test setup.",
      sections: [
        ["Delivery coverage and fees", [
          "Delivery covers active areas across Vietnam’s 34 provinces and cities.",
          "Fees depend on the province or city and total order weight (default test bands cover up to 2 kg, 5 kg, and 30 kg, with lower fees in Hanoi and Ho Chi Minh City than other provinces). The exact fee and estimated delivery date appear at Checkout Review before you place the order.",
          "Items without an official weight or orders exceeding supported weight bands cannot be delivered and are store pickup only.",
          "Each shipment gets at most 2 delivery attempts. If we miss you both times, or you refuse it, it goes back to the store. If you paid by card, what you paid for its items is refunded to your card once they are back, but the delivery fee is not refunded.",
          "The delivery trip on the order page is simulated. There is no carrier, and the destination on the map is only the middle of the ward or commune, not your address.",
        ]],
        ["Pickup at our Hanoi and Ho Chi Minh City stores", [
          "Store pickup is free at the two demo stores: Hanoi and Ho Chi Minh City (street addresses have not been published; the opening hours of each day are on the Stores page).",
          "When items are already in stock at your chosen store, you pick a pickup window during checkout (orders including a bicycle require at least 24 hours of preparation before pickup).",
          "When items must transfer from the other store, transfer takes an estimated 3–5 days, and you choose a pickup window after the store confirms arrival.",
          "Orders that use a trade-in credit are store pickup only; bring the old bike when you collect, unless the store already has it.",
        ]],
        ["Cancelling before dispatch or pickup", [
          "For delivery orders, you may cancel individual shipments while they are still preparing (before dispatch). The delivery fee is refunded only if every shipment in the order is cancelled before dispatch.",
          "For store pickup orders, you may cancel all goods before staff record collection. If a workshop booking needs these goods, cancel the booking first.",
          "Status emails (ready to collect, shipped, delivered, back at the store) are queued through the outbox and go to the team’s Mailtrap test inbox.",
        ]],
      ] as const,
      stores: "View stores and stock",
      support: "Ask us on the Support page",
    },
  },
  returns: {
    vi: {
      title: "Đổi trả",
      intro: "Đây là quy định trả hàng, đổi cỡ hoặc màu và hoàn tiền đang được cài đặt trong Tori (đồ án môn học chạy ở chế độ thử, không hoàn tiền thật).",
      sections: [
        ["Trả hàng sau khi nhận", [
          "Sau khi giao hàng hoặc nhận tại cửa hàng, bạn có thể gửi yêu cầu trả hàng từ trang đơn hàng với 4 lý do: đổi ý, hàng lỗi, giao sai hàng hoặc không tương thích.",
          "Hạn trả vì đổi ý là đến hết ngày thứ 7 kể từ ngày nhận hàng (theo giờ Việt Nam; mốc giờ cụ thể không bao gồm thời điểm đó được hiện trên từng món).",
          "Phụ kiện do xưởng lắp theo điều kiện trả hàng đã xác nhận khi đặt đơn không được trả vì đổi ý.",
          "Sau hạn đổi ý, bạn vẫn có thể báo hàng lỗi, giao sai hoặc không tương thích. Với phụ kiện do xưởng lắp, bạn cũng có thể báo lắp sai hoặc không tương thích.",
          "Với món hàng lỗi, bạn có thể đính kèm tối đa 3 ảnh JPEG hoặc PNG của một món (mỗi ảnh tối đa 8 MiB và 4096 × 4096 px); chỉ bạn và nhân viên xử lý đơn xem được các ảnh này.",
        ]],
        ["Đổi cỡ hoặc màu", [
          "Áp dụng cho một món trong thời hạn đổi ý, đổi sang biến thể khác của cùng sản phẩm có cùng đúng giá trước giảm giá và còn hàng tại cửa hàng xử lý.",
          "Đổi hàng không bù được chênh lệch giá; với lựa chọn khác giá, hãy trả món cũ rồi đặt đơn mới.",
          "Sau khi duyệt, cửa hàng giữ một món thay thế đến hết ngày thứ 7 sau ngày duyệt. Hãy gửi món cũ chưa dùng trong thời hạn đó; khi món cũ đạt kiểm tra, nhân viên giao món mới mà không phát sinh thanh toán, hoàn tiền hay thay đổi điểm thưởng (món mới giữ nguyên giá và hạn trả hàng gốc).",
          "Nếu hết hạn giữ 7 ngày, món cũ về muộn hoặc không đạt kiểm tra, cửa hàng hủy giữ món thay thế và xử lý yêu cầu như trả hàng thông thường.",
        ]],
        ["Xem xét, rút yêu cầu và hoàn tiền", [
          "Việc gửi yêu cầu trả hàng không tự động hoàn tiền: nhân viên cần xem xét yêu cầu và kiểm tra hàng trả về trước khi chốt. Bạn có thể rút yêu cầu khi đang chờ xem xét hoặc đã duyệt (trước khi cửa hàng nhận để kiểm tra); rút yêu cầu không kéo dài hạn đổi ý.",
          "Phí giao hàng không được hoàn khi trả hàng (chỉ hoàn khi hủy toàn bộ các kiện trước lúc gửi đi).",
          "Với đơn thanh toán bằng thẻ, tiền hoàn được xử lý qua Stripe ở chế độ thử (không hoàn tiền thẻ thật); với đơn thanh toán bằng cách khác, việc hoàn tiền do nhân viên cửa hàng xử lý. Điểm thưởng đã tích từ món trả hàng sẽ bị thu lại.",
          "Nếu Stripe từ chối hoặc trả lại khoản hoàn, khoản đó chờ quản trị viên xem lại: gửi lại qua Stripe, hoặc đóng lại rồi trả cho bạn bằng cách khác. Trạng thái nằm ở mục Hoàn tiền của trang đơn hàng.",
          "Tiền hoàn là số bạn thực trả, không gồm phần đã trừ bằng khoản thu cũ. Khi bạn không giữ xe nào đã dùng khoản thu cũ, khoản đó dùng lại được cho đơn khác đến hết hạn báo giá ban đầu, hoặc thêm 30 ngày nếu cửa hàng đã nhận xe cũ.",
        ]],
      ] as const,
      support: "Hỏi chúng tôi ở trang Hỗ trợ",
    },
    en: {
      title: "Returns",
      intro: "These are the return, size or colour exchange, and refund rules implemented in Tori (student coursework running in test mode — no real money is refunded).",
      sections: [
        ["Returning goods after receipt", [
          "After delivery or store collection, you can submit a return request from your order page under 4 reasons: change of mind, faulty goods, wrong goods, or wrong fit.",
          "The change-of-mind deadline is until the end of the 7th calendar day after receipt (Vietnam time; the exact exclusive cutoff is shown on each item).",
          "Accessories fitted by our workshop under confirmed fitted-return terms cannot be returned for a change of mind.",
          "After the change-of-mind deadline, you can still report faulty, wrong, or wrong-fit items. For workshop-fitted accessories you can also report incorrect fitting or incompatibility.",
          "For a faulty item, you may attach up to 3 JPEG or PNG photos of one unit (each up to 8 MiB and 4096 × 4096 px); only you and staff handling the order can view them.",
        ]],
        ["Exchanging for another size or colour", [
          "Allowed for one unit within the change-of-mind period, for another variant of the same product with the exact same pre-discount price, in stock at the handling store.",
          "Exchanges cannot cover a price difference; for an option at a different price, return the item and place a new order.",
          "Once approved, the store holds one replacement unit until the end of the 7th day after approval. Return the unused original item within that period; after it passes inspection, staff hand over the replacement with no payment, refund, or reward-point change (the new item keeps the original price and return deadline).",
          "If the 7-day hold expires, the item arrives late, or inspection fails, the hold is released and the request continues as a normal return.",
        ]],
        ["Review, withdrawal, and refunds", [
          "Submitting a return request does not issue an automatic refund: staff review the request and inspect the returned item before settling. You can withdraw a request while it is awaiting review or approved (before receipt for inspection); withdrawing does not extend the change-of-mind deadline.",
          "Delivery fees are not refunded for returns (only when cancelling all shipments before dispatch).",
          "For card payments, approved refunds return via Stripe in test mode (no real card credit); for orders paid another way, store staff handle the refund. Reward points earned on returned items are taken back.",
          "If Stripe refuses or bounces a refund, it waits for an administrator, who sends it through Stripe again or closes it and pays you another way. The status is under Refunds on the order page.",
          "A refund is what you actually paid, without the part covered by a trade-in credit. Once you keep no bike that the credit paid for, you can use it on another order until its original quote ends, or for 30 new days if the store already has the old bike.",
        ]],
      ] as const,
      support: "Ask us on the Support page",
    },
  },
} as const;

type NewPolicySlug = keyof typeof policyCopy;

const termsSections = ["scope", "payments", "trade-in", "workshop", "accounts"];
const paymentLeads = {
  vi: ["Thẻ", "Chuyển khoản", "Tiền mặt khi nhận", "Hạn giữ đơn tiền mặt", "Giao đơn đã trả bằng thẻ", "Đặt cọc", "Hạn báo giá và giữ hàng", "Mã giảm giá và điểm thưởng"],
  en: ["Cards", "Bank transfer", "Cash on receipt", "Cash order hold", "Delivery of card orders", "Deposits", "Quote and hold deadlines", "Discount codes and reward points"],
};

function TermsSections({ locale }: { locale: Locale }) {
  const copy = policyCopy.terms[locale];
  const bank = useBankOffered();
  const { hash } = useLocation();
  const contents = locale === "vi" ? "Tìm theo mục" : "Browse sections";
  useEffect(() => {
    const id = hash.slice(1);
    if (termsSections.includes(id)) document.getElementById(id)?.scrollIntoView();
  }, [hash]);
  const links = <nav className="policy-index" aria-label={contents}>
    {copy.sections.map(([title], index) => <a key={title} href={`#${termsSections[index]}`}>{title}</a>)}
  </nav>;
  return <article className="shop-policy policy-terms">
    <PageHeader title={locale === "vi" ? "Điều khoản mua hàng" : "Shopping terms"} />
    <p className="policy-notice">{copy.intro}</p>
    <div className="policy-split">
      <div className="policy-sidebar">
        <details className="policy-index-phone">
          <summary>{contents}<ChevronDown aria-hidden="true" /></summary>
          {links}
        </details>
        <div className="policy-index-wide"><p>{contents}</p>{links}</div>
      </div>
      <div className="policy-reading">
        {copy.sections.map(([title, items], index) => <section className="policy-section" key={title}>
          <h2 id={termsSections[index]} tabIndex={-1}>{title}</h2>
          <ul>{items.map((item, itemIndex) => bank || item !== bankTerms[locale] ? <li key={item}>
            {index === 1 && <strong className="policy-payment-lead">{paymentLeads[locale][itemIndex]}</strong>}{item}
          </li> : null)}</ul>
        </section>)}
        <PolicyRelated slug="terms" locale={locale} />
      </div>
    </div>
  </article>;
}

function PolicyRelated({ slug, locale }: { slug: NewPolicySlug; locale: Locale }) {
  const copy = policyCopy[slug][locale];
  return <nav className="policy-related" aria-label={copy.title}>
    {policyLinks.filter(([path]) => path !== slug).map(([path, name]) => <Link key={path} to={`/${path}`}>{name[locale]}</Link>)}
    <Link to="/support">{copy.support}</Link>
  </nav>;
}

export function Terms({ locale }: { locale: Locale }) {
  return <TermsSections locale={locale} />;
}

export function Shipping({ locale }: { locale: Locale }) {
  const copy = policyCopy.shipping[locale];
  const vi = locale === "vi";
  const [[, delivery], [, pickup], [cancelTitle, cancel]] = copy.sections;
  return <article className="shop-policy">
    <PageHeader title={vi ? "Giao hàng và nhận tại cửa hàng" : "Delivery and pickup"} />
    <p className="policy-notice">{copy.intro}</p>
    <div className="policy-choices">
      <section className="policy-choice" aria-labelledby="shipping-delivery">
        <h2 id="shipping-delivery">{vi ? "Giao tận nơi" : "Home delivery"}</h2>
        <PolicyItems items={delivery.slice(0, 3)} />
      </section>
      <section className="policy-choice" aria-labelledby="shipping-pickup">
        <h2 id="shipping-pickup">{vi ? "Nhận tại cửa hàng" : "Store pickup"}</h2>
        <PolicyItems items={pickup} />
        <Button variant="outline" render={<Link to="/stores" />}>{vi ? copy.stores : "Check stores and stock"}</Button>
      </section>
    </div>
    <div className="policy-reading">
      <section className="policy-section">
        <h2>{vi ? "Khi giao hàng không thành công" : "When delivery fails"}</h2>
        <PolicyItems items={delivery.slice(3)} />
      </section>
      <section className="policy-section">
        <h2>{cancelTitle}</h2>
        <PolicyItems items={cancel} />
      </section>
      <PolicyRelated slug="shipping" locale={locale} />
    </div>
  </article>;
}

function PolicyItems({ items }: { items: readonly string[] }) {
  return <ul>{items.map((item) => <li key={item}>{item}</li>)}</ul>;
}

export function Returns({ locale }: { locale: Locale }) {
  const copy = policyCopy.returns[locale];
  const vi = locale === "vi";
  const [[, [start, deadline, fitted, faults, photos]], exchange, review] = copy.sections;
  return <article className="shop-policy">
    <PageHeader title={vi ? "Đổi và trả hàng" : "Exchanges and returns"} />
    <p className="policy-notice">{copy.intro}</p>
    <div className="policy-choices">
      <section className="policy-choice" aria-labelledby="return-change">
        <h2 id="return-change">{vi ? "Đổi ý" : "Changed your mind?"}</h2>
        <p>{deadline}</p><p>{fitted}</p>
      </section>
      <section className="policy-choice" aria-labelledby="return-problem">
        <h2 id="return-problem">{vi ? "Hàng lỗi, giao sai hoặc không tương thích" : "Faulty, incorrect or incompatible item"}</h2>
        <p>{faults}</p>
      </section>
    </div>
    <div className="policy-reading">
      <p>{start}</p>
      <div className="policy-actions">
        <Button render={<Link to="/account" />}>{vi ? "Mở đơn hàng" : "Open orders"}</Button>
        <Button variant="outline" render={<Link to="/account/order-access" />}>{vi ? "Tìm đơn mua không cần tài khoản" : "Find a guest order"}</Button>
      </div>
      <section className="policy-section"><h2>{exchange[0]}</h2><PolicyItems items={exchange[1]} /></section>
      <section className="policy-section">
        <h2>{review[0]}</h2>
        <PolicyItems items={[photos, ...review[1]]} />
      </section>
      <PolicyRelated slug="returns" locale={locale} />
    </div>
  </article>;
}
