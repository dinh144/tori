import type { Locale } from "./api";

// States whose own word would say something else, or nothing, to a reader.
const englishStates: Record<string, string> = {
  ready_to_collect: "Ready to collect",
  kept: "confirmed", active: "in progress", returning: "going back to the store", returned: "back at the store", restored: "back in stock",
  quarantined: "set aside", allocated: "assigned", saleable: "can be sold", wrong: "wrong item", ineligible: "not eligible",
};
const states: Record<string, string> = {
  pending: "Đang chờ", checking: "Đang kiểm tra", kept: "Đã xác nhận", closed: "Đã đóng",
  reserved: "Đã giữ chỗ", preparing: "Đang chuẩn bị", shipped: "Đã gửi", delivered: "Đã giao", cancelled: "Đã hủy",
  returning: "Đang chuyển về cửa hàng", returned: "Đã về cửa hàng",
  allocated: "Đã phân bổ", in_transit: "Đang chuyển", arrived: "Đã đến",
  active: "Đang xử lý", awaiting_receipt: "Chờ nhận", quarantined: "Đã cách ly", restored: "Đã nhập lại kho",
  held: "Đã giữ chỗ", booked: "Đã đặt lịch", collected: "Đã nhận hàng", released: "Đã hủy giữ chỗ", ready_to_collect: "Sẵn sàng để nhận",
  requested: "Đã yêu cầu", approved: "Đã duyệt", rejected: "Đã từ chối", received: "Đã tiếp nhận", completed: "Đã hoàn tất", withdrawn: "Khách đã rút", exchanged: "Đã đổi",
  checked_in: "Đã tiếp nhận xe", no_show: "Khách vắng mặt", corrected: "Đã điều chỉnh",
  saleable: "Có thể bán", damaged: "Hư hỏng", unused: "Chưa sử dụng", faulty: "Có lỗi", wrong: "Sai sản phẩm",
  wrong_fit: "Không vừa", ineligible: "Không đủ điều kiện",
};

/** What staff read for a state of an order, a parcel, a visit or a return. */
export function statusLabel(state: string, locale: Locale) {
  return (locale === "vi" ? states[state] : englishStates[state]) ?? state.replaceAll("_", " ");
}

export function staffOrderStatus(order: {
  state: string;
  cancelled?: boolean;
  pickup: { state: string } | null;
  shipments: { status: string }[];
}, locale: Locale) {
  if (order.cancelled) return statusLabel("cancelled", locale);
  if (order.pickup?.state === "collected") return statusLabel("collected", locale);
  const shipments = order.shipments.filter(row => row.status !== "cancelled");
  if (shipments.length && shipments.every(row => row.status === "delivered")) {
    return statusLabel("delivered", locale);
  }
  return statusLabel(order.state, locale);
}
