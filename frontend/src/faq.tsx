import { Link, useSearchParams } from "react-router";
import { formatPrice, type Locale } from "./api";
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "./components/ui/accordion";
import { Button } from "./components/ui/button";
import { PageHeader } from "./states";
import "./faq.css";
import rules from "./shop-rules.json";

const topics = {
  shipping: { vi: "Giao hàng và nhận hàng", en: "Delivery and pickup" },
  payment: { vi: "Thanh toán", en: "Payment" },
  aftercare: { vi: "Đổi trả và bảo hành", en: "Returns and warranty" },
  bikes: { vi: "Thử xe và thu cũ", en: "Test rides and trade-ins" },
  account: { vi: "Tài khoản", en: "Account" },
};

/** Short answers; the pages behind the links hold the whole rule. The server's tests compare the numbers with its own. */
export function faq(locale: Locale, topic = ""): { topic: keyof typeof topics; question: string; answer: string; links: [path: string, name: string][] }[] {
  const vi = locale === "vi";
  const dong = (amount: number) => formatPrice(amount, locale, "VND");
  const shipping: [string, string] = ["/shipping", vi ? "Giao hàng và nhận hàng" : "Shipping and pickup"];
  const terms: [string, string] = ["/terms", vi ? "Điều khoản" : "Terms"];
  const questions: ReturnType<typeof faq> = [
    {
      topic: "shipping",
      question: vi ? "Tori giao hàng tới đâu, phí bao nhiêu?" : "Where does Tori deliver, and what does it cost?",
      answer: vi
        ? "Tori giao tới các khu vực đang nhận giao hàng trên cả nước. Phí tính theo tỉnh, thành phố và cân nặng của đơn. Bạn thấy phí và ngày dự kiến giao trước khi đặt đơn. Món chưa có cân nặng thì chỉ nhận tại cửa hàng."
        : "Tori delivers to the active delivery areas across Vietnam. The fee depends on the province and the weight of the order. You see the fee and the expected date before you order. Items without a known weight are for pickup only.",
      links: [shipping],
    },
    {
      topic: "shipping",
      question: vi ? "Tôi có thể nhận hàng tại cửa hàng không?" : "Can I pick up my order at a store?",
      answer: vi
        ? "Có, ở Hà Nội và TP.HCM, không mất phí. Nếu cửa hàng có sẵn hàng, bạn chọn giờ nhận khi thanh toán. Nếu phải chuyển hàng từ cửa hàng kia, bạn chọn giờ sau khi hàng về."
        : "Yes, in Hanoi and Ho Chi Minh City, free of charge. If the store has the goods, you choose the pickup time at checkout. If they come from the other store, you choose it after they arrive.",
      links: [["/stores", vi ? "Cửa hàng" : "Stores"], shipping],
    },
    {
      topic: "payment",
      question: vi ? "Tôi có thể trả tiền mặt không?" : "Can I pay in cash?",
      answer: vi
        ? `Khi cửa hàng bật trả tiền mặt, bạn chọn cách này ở bước Kiểm tra đơn. Bạn cần tài khoản đã xác minh email, và đơn không có dịch vụ xưởng. Bạn trả khi nhận tại cửa hàng có sẵn hàng, hoặc khi nhận phụ kiện giao tận nơi với tổng tiền dưới ${dong(rules.cash_delivery_below_vnd)}.`
        : `When the shop accepts cash, you choose it at the Review step. You need an account with a verified email, and the order must have no workshop service. You pay at a store that has the goods, or on delivery of accessories with a total below ${dong(rules.cash_delivery_below_vnd)}.`,
      links: [terms],
    },
    {
      topic: "payment",
      question: vi ? `Đơn trên ${dong(rules.card_maximum_vnd)} trả thế nào?` : `How do I pay for an order above ${dong(rules.card_maximum_vnd)}?`,
      answer: vi
        ? `Trả qua mạng thì bạn đặt cọc ${rules.deposit_percent}% bằng thẻ và trả phần còn lại tại cửa hàng. Cách này dành cho đơn tính bằng VND, nhận tại cửa hàng có sẵn hàng và không có dịch vụ xưởng. Cửa hàng giữ hàng ${rules.deposit_hold_days} ngày từ khi bạn trả cọc. Nếu đơn bị hủy hoặc quá hạn trước khi nhận hàng, bạn được hoàn toàn bộ tiền cọc. Khi cửa hàng bật trả tiền mặt và bạn chọn cách này, bạn trả tại cửa hàng và không cần đặt cọc.`
        : `To pay online, you pay a ${rules.deposit_percent}% deposit by card and the rest at the store. This is for orders in VND, picked up at a store that has the goods, without workshop services. The store holds the goods for ${rules.deposit_hold_days} days after you pay the deposit. If the order is cancelled or expires before pickup, you get the whole deposit back. When the shop accepts cash and you choose it, you pay at the store without a deposit.`,
      links: [terms],
    },
    {
      topic: "aftercare",
      question: vi ? "Tôi đổi ý thì có trả hàng được không?" : "Can I return something if I change my mind?",
      answer: vi
        ? `Được, đến hết ngày thứ ${rules.change_of_mind_days} kể từ ngày nhận hàng. Bạn gửi yêu cầu ở trang đơn hàng. Cửa hàng kiểm tra hàng rồi mới hoàn tiền, phí giao hàng không được hoàn. Phụ kiện do xưởng lắp có thể không trả được vì đổi ý.`
        : `Yes, until the end of day ${rules.change_of_mind_days} after you receive it. Send the request from the order page. The shop checks the goods before it refunds you, and the delivery fee is not refunded. Parts fitted by the workshop may not be returnable for a change of mind.`,
      links: [["/returns", vi ? "Đổi trả" : "Returns"]],
    },
    {
      topic: "aftercare",
      question: vi ? "Bảo hành thế nào?" : "How does the warranty work?",
      answer: vi
        ? "Thời hạn và điều kiện của hãng nằm ở mục Bảo hành trên trang sản phẩm. Với món đã nhận, bạn gửi yêu cầu bảo hành ở trang đơn hàng. Cửa hàng xem rồi trả lời tại đó."
        : "The maker's period and conditions are in the Warranty part of the product page. For goods you have received, send a warranty request from the order page. The shop reviews it and answers there.",
      links: [["/account", vi ? "Đơn hàng của tôi" : "My orders"], terms],
    },
    {
      topic: "bikes",
      question: vi ? "Thu cũ đổi mới hoạt động thế nào?" : "How does a trade-in work?",
      answer: vi
        ? `Bạn đăng nhập, mô tả xe cũ và gửi ảnh. Cửa hàng báo khoản thu cũ, có hiệu lực ${rules.trade_in_days} ngày. Khoản này trừ một lần vào giá xe đạp trên đơn nhận tại cửa hàng và không đổi ra tiền mặt. Bạn mang xe cũ đến khi nhận xe mới.`
        : `Sign in, describe your old bike and send photos. The shop offers a credit that is valid for ${rules.trade_in_days} days. It is taken once off the price of a bike that you pick up at a store, and it is not paid out in cash. Bring the old bike when you collect the new one.`,
      links: [["/account/trade-in", vi ? "Gửi xe cũ" : "Trade in a bike"], terms],
    },
    {
      topic: "bikes",
      question: vi ? "Tôi có thể thử xe trước khi mua không?" : "Can I try a bike before I buy it?",
      answer: vi
        ? "Có, miễn phí và không cần tài khoản. Bạn chọn mẫu xe mà cửa hàng đang có và giờ hẹn."
        : "Yes, free of charge and without an account. Choose a bike that the store has and a time.",
      links: [["/test-ride", vi ? "Đặt lịch thử xe" : "Book a test ride"]],
    },
    {
      topic: "account",
      question: vi ? "Làm sao để xóa tài khoản?" : "How do I delete my account?",
      answer: vi
        ? "Bạn gửi yêu cầu ở trang Tài khoản, mục Bảo mật và dữ liệu. Quản trị viên xác nhận thì tài khoản mới bị xóa; trước đó bạn vẫn rút yêu cầu được. Đơn hàng, trả hàng, bảo hành hay lịch hẹn đang mở phải xong trước."
        : "Send the request on the Account page, under Security and data. The account is deleted once an administrator confirms it; until then you can withdraw the request. Open orders, returns, warranty requests and appointments must be finished first.",
      links: [["/privacy", vi ? "Quyền riêng tư" : "Privacy"]],
    },
  ];
  return Object.hasOwn(topics, topic) ? questions.filter((entry) => entry.topic === topic) : questions;
}

export function Faq({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const [params, setParams] = useSearchParams();
  const requested = params.get("topic") ?? "";
  const topic = Object.hasOwn(topics, requested) ? requested : "";
  const choose = (value: string) => setParams((current) => {
    const next = new URLSearchParams(current);
    if (value) next.set("topic", value);
    else next.delete("topic");
    return next;
  });
  const topicLabel = vi ? "Chủ đề" : "Topic";
  const options = [["", vi ? "Tất cả" : "All"], ...Object.entries(topics).map(([key, label]) => [key, label[locale]])];
  return <article className="shop-faq">
    <PageHeader title={vi ? "Câu hỏi thường gặp" : "Frequently asked questions"} />
    <div className="faq-layout">
      <label className="faq-topic-select">
        {topicLabel}
        <select value={topic} onChange={(event) => choose(event.currentTarget.value)}>
          {options.map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select>
      </label>
      <div className="faq-topic-buttons" role="group" aria-label={vi ? "Chủ đề" : "Topics"}>
        {options.map(([key, label]) => <Button key={key} variant="outline" aria-pressed={topic === key} onClick={() => choose(key)}>{label}</Button>)}
      </div>
      <div className="faq-reading">
        <Accordion className="faq-questions" multiple hiddenUntilFound>
          {faq(locale, topic).map(({ question, answer, links }) => <AccordionItem key={question} value={question}>
            <AccordionTrigger>{question}</AccordionTrigger>
            <AccordionContent className="faq-answer" role="group">
              <p>{answer}</p>
              <div className="faq-links">{links.map(([path, name]) => <Link key={path} to={path}>{name}</Link>)}</div>
            </AccordionContent>
          </AccordionItem>)}
        </Accordion>
        <nav className="faq-links" aria-label={vi ? "Hỏi thêm" : "Ask more"}>
          <Link to="/support">{vi ? "Hỏi nhân viên ở trang Hỗ trợ" : "Ask staff on the Support page"}</Link>
          <Link to="/assistant">{vi ? "Hỏi trợ lý AI" : "Ask the AI assistant"}</Link>
        </nav>
      </div>
    </div>
  </article>;
}
