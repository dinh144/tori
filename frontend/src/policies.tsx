import { Link } from "react-router";
import type { Locale } from "./api";
import { policyLinks } from "./policy-links";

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
          "Khi cửa hàng bật chuyển khoản, trang đơn hàng hiện mã VietQR có sẵn số tiền và nội dung. Đây cũng là chế độ thử: đừng chuyển tiền thật. Đơn chỉ được trả khi nhận đúng số tiền, đúng nội dung trong 30 phút giữ hàng; khoản thiếu, thừa, trễ hoặc chuyển thêm lần nữa được nhân viên trả lại.",
          "Báo giá có hiệu lực trong 10 phút. Khi bắt đầu thanh toán bằng thẻ, hệ thống giữ hàng và lịch hẹn trong 30 phút. Nếu xác nhận thanh toán bằng thẻ đến muộn, đơn chỉ được giữ khi hàng và lịch vẫn còn; nếu không, khoản thanh toán thử được hoàn lại toàn bộ.",
          "Mã giảm giá (tối đa 3 mã mỗi đơn) và điểm thưởng chỉ áp dụng cho tiền hàng, không áp dụng cho dịch vụ xưởng và không dùng chung trong cùng một đơn. Điểm thưởng không đổi thành tiền mặt.",
        ]],
        ["Dịch vụ xưởng và bảo hành", [
          "Lịch hẹn xưởng có thể tự đổi trực tuyến đến 24 giờ trước giờ hẹn; sau đó hãy nhờ xưởng hỗ trợ. Hủy trước giờ hẹn được hoàn toàn bộ tiền dịch vụ.",
          "Phí vắng hẹn là 30% số tiền dịch vụ đã trả và chỉ áp dụng khi nhân viên ghi nhận lý do từ 15 phút sau giờ hẹn.",
          "Thông tin bảo hành trên trang sản phẩm được tóm tắt từ trang chính thức của từng hãng. Tori không cam kết bảo hành vượt ngoài những gì được ghi nhận.",
        ]],
        ["Tài khoản và trợ lý AI", [
          "Bạn có thể đặt đơn không cần tài khoản, hoặc đăng ký bằng email và mật khẩu (cũng có thể đăng nhập bằng Google hoặc Facebook khi được bật).",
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
          "When the shop has bank transfer switched on, the order page shows a VietQR code with the amount and the text filled in. This is test mode too: do not send real money. An order is paid only by exactly that amount and text within the 30-minute hold; staff send back a transfer that is too small, too large, late or repeated.",
          "Quotes expire after 10 minutes. Starting a card payment holds stock and appointments for 30 minutes. If card payment confirmation arrives late, the order is kept only while everything is still available; otherwise, the test payment is refunded in full.",
          "Discount codes (up to 3 per order) and reward points apply to goods only, not workshop services, and cannot be combined in the same order. Reward points are never paid out as money.",
        ]],
        ["Workshop services and warranty", [
          "Workshop bookings can be rescheduled online up to 24 hours before start; after that, ask the workshop. Cancelling before start receives a full service refund.",
          "A 30% no-show fee applies only when staff record a reason at least 15 minutes after the scheduled start.",
          "Warranty information on product pages is summarised from each brand’s official page. Tori does not grant extra warranty promises beyond what is recorded.",
        ]],
        ["Accounts and AI assistant", [
          "You can order without an account, or sign up with email and password (or Google or Facebook when enabled).",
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
        ]],
        ["Nhận tại 2 cửa hàng Hà Nội và TP.HCM", [
          "Nhận tại cửa hàng không mất phí tại hai cửa hàng mẫu: Hà Nội và TP.HCM (địa chỉ cụ thể và giờ mở cửa chưa được công bố).",
          "Khi hàng đã có sẵn tại cửa hàng bạn chọn, bạn chọn khung giờ nhận ngay khi thanh toán (đơn có xe đạp cần ít nhất 24 giờ chuẩn bị trước khi nhận).",
          "Khi cần chuyển hàng từ cửa hàng còn lại, thời gian chuyển dự kiến là 3–5 ngày; bạn chọn giờ nhận sau khi cửa hàng xác nhận hàng đã về.",
        ]],
        ["Hủy trước khi giao hoặc nhận", [
          "Với đơn giao hàng, bạn có thể hủy từng kiện hàng khi kiện còn đang chuẩn bị (chưa gửi đi). Phí giao hàng chỉ được hoàn khi mọi kiện trong đơn đều bị hủy trước khi gửi.",
          "Với đơn nhận tại cửa hàng, bạn có thể hủy toàn bộ hàng trước khi nhân viên ghi nhận đã giao hàng. Nếu lịch hẹn xưởng cần món hàng này, hãy hủy lịch hẹn trước.",
          "Email trạng thái đơn (sẵn sàng nhận, đã gửi, đã giao) đi qua hàng đợi thư của hệ thống và được gửi vào hộp thư thử Mailtrap của nhóm.",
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
          "Delivery covers active localities across Vietnam’s 34 provinces and cities.",
          "Fees depend on the province or city and total order weight (default test bands cover up to 2 kg, 5 kg, and 30 kg, with lower fees in Hanoi and Ho Chi Minh City than other provinces). The exact fee and estimated delivery date appear at Checkout Review before you place the order.",
          "Items without an official weight or orders exceeding supported weight bands cannot be delivered and are store pickup only.",
        ]],
        ["Pickup at our Hanoi and Ho Chi Minh City stores", [
          "Store pickup is free at the two demo stores: Hanoi and Ho Chi Minh City (physical street addresses and opening hours have not been published).",
          "When items are already in stock at your chosen store, you pick a pickup window during checkout (orders including a bicycle require at least 24 hours of preparation before pickup).",
          "When items must transfer from the other store, transfer takes an estimated 3–5 days, and you choose a pickup window after the store confirms arrival.",
        ]],
        ["Cancelling before dispatch or pickup", [
          "For delivery orders, you may cancel individual shipments while they are still preparing (before dispatch). The delivery fee is refunded only if every shipment in the order is cancelled before dispatch.",
          "For store pickup orders, you may cancel all goods before staff record collection. If a workshop booking needs these goods, cancel the booking first.",
          "Status emails (ready to collect, shipped, delivered) are queued through the outbox and go to the team’s Mailtrap test inbox.",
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
          "Hạn trả vì đổi ý là đến hết ngày thứ 7 kể từ ngày nhận hàng (theo giờ Việt Nam; mốc giờ cụ thể không bao gồm thời điểm đó được hiện trên từng món). Quá hạn này, bạn vẫn có thể báo hàng lỗi, giao sai hoặc không tương thích.",
          "Phụ kiện do xưởng lắp theo điều kiện trả hàng đã xác nhận khi đặt đơn không được trả vì đổi ý; bạn vẫn có thể báo hàng lỗi, giao sai hoặc lắp sai/không tương thích.",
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
          "Với đơn thanh toán bằng thẻ, tiền hoàn được xử lý qua Stripe ở chế độ thử (không hoàn tiền thẻ thật); với đơn thanh toán bằng tiền mặt hoặc chuyển khoản, việc hoàn tiền do nhân viên cửa hàng xử lý. Điểm thưởng đã tích từ món trả hàng sẽ bị thu lại.",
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
          "The change-of-mind deadline is until the end of the 7th calendar day after receipt (Vietnam time; the exact exclusive cutoff is shown on each item). After that deadline, you can still report faulty, wrong, or wrong-fit items.",
          "Accessories fitted by our workshop under confirmed fitted-return terms cannot be returned for a change of mind, though faulty, wrong, or wrongly fitted claims remain eligible.",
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
          "For card payments, approved refunds return via Stripe in test mode (no real card credit); for orders paid in cash or by bank transfer, store staff handle the refund. Reward points earned on returned items are taken back.",
        ]],
      ] as const,
      support: "Ask us on the Support page",
    },
  },
} as const;

type NewPolicySlug = keyof typeof policyCopy;

function PolicyPage({ slug, locale }: { slug: NewPolicySlug; locale: Locale }) {
  const copy = policyCopy[slug][locale];
  return <article className="account-panel privacy-page">
    <h1>{copy.title}</h1>
    <p>{copy.intro}</p>
    {copy.sections.map(([title, items]) => <section key={title}>
      <h2>{title}</h2>
      <ul>{items.map((item) => <li key={item}>{item}</li>)}</ul>
    </section>)}
    <nav aria-label={copy.title}>
      {policyLinks.filter(([path]) => path !== slug).map(([path, name]) => <Link key={path} to={`/${path}`}>{name[locale]}</Link>)}
      {slug === "shipping" && <Link to="/stores">{policyCopy.shipping[locale].stores}</Link>}
      <Link to="/support">{copy.support}</Link>
    </nav>
  </article>;
}

export function Terms({ locale }: { locale: Locale }) {
  return <PolicyPage slug="terms" locale={locale} />;
}

export function Shipping({ locale }: { locale: Locale }) {
  return <PolicyPage slug="shipping" locale={locale} />;
}

export function Returns({ locale }: { locale: Locale }) {
  return <PolicyPage slug="returns" locale={locale} />;
}
