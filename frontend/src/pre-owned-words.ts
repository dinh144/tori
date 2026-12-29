import type { InspectionStatus, Locale, PreOwnedGrade } from "./api";

export const gradeLabels: Record<PreOwnedGrade, Record<Locale, string>> = {
  like_new: { vi: "Như mới", en: "Like new" },
  good: { vi: "Tốt", en: "Good" },
  fair: { vi: "Khá", en: "Fair" },
};

export const inspectionParts: { key: "frame" | "brakes" | "drivetrain" | "wheels" | "tyres"; vi: string; en: string }[] = [
  { key: "frame", vi: "Khung sườn", en: "Frame" },
  { key: "brakes", vi: "Phanh", en: "Brakes" },
  { key: "drivetrain", vi: "Bộ truyền động", en: "Drivetrain" },
  { key: "wheels", vi: "Bánh xe", en: "Wheels" },
  { key: "tyres", vi: "Lốp xe", en: "Tyres" },
];

export const inspectionRatings: Record<InspectionStatus, Record<Locale, string>> = {
  excellent: { vi: "Rất tốt", en: "Excellent" },
  good: { vi: "Tốt", en: "Good" },
  fair: { vi: "Khá", en: "Fair" },
  replaced: { vi: "Đã thay mới", en: "Replaced" },
};

export function warrantyLabel(months: number, locale: Locale) {
  if (months <= 0) return locale === "vi" ? "Không kèm bảo hành cửa hàng" : "No shop warranty";
  return locale === "vi" ? `Bảo hành cửa hàng ${months} tháng` : `${months}-month shop warranty`;
}

export function preOwnedTag(unitCode: string, locale: Locale) {
  return `${locale === "vi" ? "Xe cũ đã kiểm tra" : "Inspected pre-owned"} · ${unitCode}`;
}

const failures: Record<string, [en: string, vi: string]> = {
  sku_taken: ["This pre-owned code or SKU is already used.", "Mã xe cũ hoặc mã hàng này đã tồn tại."],
  trade_in_not_received: ["The store has not collected this trade-in bike yet.", "Cửa hàng chưa nhận chiếc xe thu cũ này."],
  trade_in_wrong_store: ["List this bike at the store that collected it.", "Hãy đăng bán ở cửa hàng đã nhận chiếc xe cũ này."],
  trade_in_already_listed: ["This trade-in bike already has a resale listing.", "Xe thu cũ này đã được tạo mã bán lại."],
  pre_owned_changed: ["Someone else updated this listing. Reload to see the latest details.", "Xe cũ này vừa được người khác cập nhật. Hãy tải lại để xem bản mới nhất."],
  pre_owned_admin_required: ["Only administrators can set prices or change listing status.", "Chỉ quản trị viên mới có thể đặt giá hoặc đổi trạng thái đăng bán."],
  big_price_change: ["Confirm the price change before saving.", "Hãy xác nhận thay đổi giá trước khi lưu."],
  no_photo: ["Add a photo in product settings before publishing.", "Hãy thêm ảnh trong phần quản lý sản phẩm trước khi đăng bán."],
  not_ready: ["Check the category, names, active SKU, price and photo in product settings before publishing.", "Hãy kiểm tra danh mục, tên, mã hàng đang bán, giá và ảnh trong phần quản lý sản phẩm trước khi đăng bán."],
  pre_owned_sold: ["This pre-owned bike is already sold and cannot be put back on sale.", "Chiếc xe cũ này đã bán nên không thể mở bán lại."],
  pre_owned_single_unit: ["Each inspected pre-owned bike has one code and at most one bike in stock.", "Mỗi xe cũ đã kiểm tra chỉ có một mã riêng và tối đa một chiếc trong kho."],
  category_retired: ["This category was retired. Choose another one.", "Danh mục này đã ngừng dùng. Hãy chọn danh mục khác."],
  brand_retired: ["This brand was retired. Choose another one.", "Thương hiệu này đã ngừng dùng. Hãy chọn thương hiệu khác."],
  unknown_store: ["Store not found.", "Không tìm thấy cửa hàng."],
};

export function preOwnedFailure(code: string | undefined, locale: Locale) {
  const pair = code ? failures[code] : undefined;
  if (pair) return locale === "en" ? pair[0] : pair[1];
  return locale === "en" ? "Could not save the pre-owned bike. Nothing changed; try again." : "Không lưu được xe cũ bán lại. Chưa có gì thay đổi, hãy thử lại.";
}
