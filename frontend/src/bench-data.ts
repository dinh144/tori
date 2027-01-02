import type { Locale } from "./api";
import { usdCents } from "./rate-credit";

type Localized = Record<Locale, string>;
export type FitResult = "fits" | "fits_by_specification" | "does_not_fit" | "unknown";

/** One catalogue item on the chosen catalogue bike, from GET /api/bench/{bike}. */
export interface BenchItem {
  slug: string;
  sku: string | null;
  name: string;
  finish: string | null;
  price_vnd: number | null;
  poster_path: string | null;
  place: string;
  /** Drawn on the bike at a mount point; otherwise a part listed by zone. */
  visible: boolean;
  fit: { result: FitResult; reason: string; host_spec: string | null; attachment_spec: string | null };
}

/** Controls for the illustrated bike. */
export const points = [
  { mount: "handlebar", vi: "Ghi đông", en: "Handlebar" },
  { mount: "lamp", vi: "Đèn trước", en: "Front light" },
  { mount: "rear_light", vi: "Đèn sau", en: "Rear light" },
  { mount: "bottle", vi: "Khung xe", en: "Frame" },
  { mount: "rack", vi: "Baga sau", en: "Rear rack" },
  { mount: "kickstand", vi: "Chân chống", en: "Kickstand" },
  { mount: "child_seat", vi: "Ghế trẻ em", en: "Child seat" },
  { mount: "fender", vi: "Chắn bùn", en: "Mudguards" },
] as const;
export type Preview = "lamp" | "rear_light";
export type Mount = (typeof points)[number]["mount"];

export const zones: Record<string, Localized> = {
  wheels: { vi: "Bánh xe", en: "Wheels" },
  brakes: { vi: "Phanh", en: "Brakes" },
  drivetrain: { vi: "Truyền động", en: "Drivetrain" },
};

export const verdicts: Record<FitResult, Localized> = {
  fits: { vi: "Vừa", en: "Fits" },
  fits_by_specification: { vi: "Hợp theo thông số, cần kiểm tra tại cửa hàng", en: "Matches the specifications, check at the store" },
  does_not_fit: { vi: "Không vừa", en: "Does not fit" },
  unknown: { vi: "Chưa rõ", en: "Unknown" },
};

export const addable = (item: BenchItem) =>
  (item.fit.result === "fits" || item.fit.result === "fits_by_specification") && !!item.sku && item.price_vnd !== null;

export type BuildFitStatus = "no_items" | "fits" | "check_at_store" | "unknown" | "incompatible";

export interface BuildItemFact {
  slug: string;
  name: string;
  price_vnd: number | null;
  weight_grams: number | null;
  weight_note: string | null;
  in_stock: boolean;
  fit: BenchItem["fit"];
}

export interface BuildSummary {
  bike_slug: string;
  bike_name: string;
  bike_price_vnd: number | null;
  bike_price_varies: boolean;
  bike_weight_grams: number | null;
  bike_weight_note: string | null;
  total_price_vnd: number | null;
  total_weight_grams: number | null;
  known_weight_grams: number | null;
  weight_approximate: boolean;
  missing_price_items: string[];
  missing_weight_items: string[];
  fit_status: BuildFitStatus;
  items: BuildItemFact[];
}

export interface BuildExplanation {
  text: string;
  tip?: string | null;
  source: "model" | "fallback";
  answered: boolean;
  summary: BuildSummary;
}

export function explanationTip(
  explanation: Pick<BuildExplanation, "tip">,
  locale: Locale,
): { label: string; text: string } | null {
  const text = explanation.tip?.trim();
  if (!text) return null;
  return {
    label: locale === "vi" ? "Gợi ý từ cửa hàng" : "Shop riding tip",
    text,
  };
}

/** Round each line before adding, as the cart does. */
export function buildPriceAmount(
  bike: number | null,
  items: ReadonlyArray<{ price_vnd: number | null }>,
  rate?: string,
): number | null {
  if (bike === null) return null;
  let total = rate ? usdCents(bike, rate) : bike;
  for (const { price_vnd } of items) {
    if (price_vnd === null) return null;
    total += rate ? usdCents(price_vnd, rate) : price_vnd;
  }
  return total;
}

export function formatWeight(grams: number, locale: Locale): string {
  if (grams < 1000) return `${grams} g`;
  const kg = (grams / 1000).toFixed(3).replace(/\.?0+$/, "");
  return `${locale === "vi" ? kg.replace(".", ",") : kg} kg`;
}

export function formatWeightNote(note: string, locale: Locale): string {
  if (locale !== "vi") return note;
  return note
    .replace(/^weight\s+/i, "")
    .replace(/\bweight\s+size\b/gi, "cỡ")
    .replace(/\bfrom\b/gi, "từ")
    .replace(/(\d+)\.(\d+)/g, "$1,$2");
}

export function buildWeightLabel(summary: BuildSummary, locale: Locale): string {
  if (summary.total_weight_grams !== null) {
    const formatted = formatWeight(summary.total_weight_grams, locale);
    if (!summary.weight_approximate) return formatted;
    return locale === "vi" ? `~ ${formatted} (số liệu tham khảo)` : `~ ${formatted} (maker reference)`;
  }
  const missing = summary.missing_weight_items.join(", ");
  const note = summary.bike_weight_note ? formatWeightNote(summary.bike_weight_note, locale) : null;
  if (note && missing) {
    return locale === "vi"
      ? `Chưa biết (hãng ghi ${note}; thiếu số liệu ${missing})`
      : `Unknown (maker reference: ${note}; missing exact weight for ${missing})`;
  }
  if (missing) {
    return locale === "vi"
      ? `Chưa biết (thiếu số liệu ${missing})`
      : `Unknown (missing weight data for ${missing})`;
  }
  return locale === "vi" ? "Chưa biết" : "Unknown";
}

const fitStatusLabels: Record<BuildFitStatus, Localized> = {
  no_items: { vi: "Chưa chọn phụ kiện", en: "No accessories selected" },
  fits: { vi: "Vừa hoàn toàn", en: "Fits" },
  check_at_store: { vi: "Hợp thông số, cửa hàng kiểm tra khi lắp", en: "Matches specifications, store checks when fitted" },
  unknown: { vi: "Có món chưa rõ độ vừa", en: "Some items have unknown fit" },
  incompatible: { vi: "Có món không vừa", en: "Some items do not fit" },
};

export const buildFitLabel = (status: BuildFitStatus, locale: Locale): string => fitStatusLabels[status][locale];

export const reasons: Record<string, Localized> = {
  specifications_match: { vi: "Thông số của xe và phụ kiện khớp nhau. Cửa hàng kiểm tra lại khi lắp.", en: "The bike and item specifications match. The store checks again when fitting it." },
  interface_and_installation_verified: { vi: "Cửa hàng đã đo và lắp thử cặp này.", en: "The store measured and fitted this pair." },
  attachment_specification_missing: { vi: "Thông số của phụ kiện chưa đủ để so.", en: "The item's specifications are not enough to compare." },
  host_specification_missing: { vi: "Thông số của xe chưa nêu chỗ lắp này.", en: "The bike's specifications do not state this mount." },
  handlebar_diameter_out_of_range: { vi: "Cỡ kẹp không hợp đường kính ghi đông.", en: "The clamp does not match the handlebar diameter." },
  size_depends_on_frame: { vi: "Cỡ bánh thay đổi theo cỡ khung.", en: "The wheel size depends on the frame size." },
  wheel_size_mismatch: { vi: "Cỡ bánh xe không hợp.", en: "The wheel size does not match." },
  wider_than_frame_clearance: { vi: "Lốp rộng hơn khoảng trống của khung.", en: "The tyre is wider than the frame clearance." },
  rim_width_not_checked: { vi: "Lốp khác cỡ lốp gốc, chưa đối chiếu bề rộng vành.", en: "The tyre differs from the stock size; rim width is not checked." },
  tyre_width_out_of_range: { vi: "Bề rộng lốp của xe nằm ngoài dải của ruột.", en: "The bike's tyre width is outside the tube's range." },
  valve_unknown: { vi: "Chưa rõ loại van.", en: "The valve type is not stated." },
  valve_differs: { vi: "Loại van khác van của vành xe. Cửa hàng kiểm tra lỗ van.", en: "The valve differs from the rim's valve. The store checks the valve hole." },
  brake_system_mismatch: { vi: "Loại phanh của xe khác loại phanh của má phanh.", en: "The bike's brakes are a different kind." },
  pad_type_unspecified: { vi: "Má phanh chỉ ghi \"phanh vành\", chưa rõ hợp loại ngàm nào.", en: "The pads only say \"rim\"; the caliper type is not stated." },
  caliper_not_listed: { vi: "Ngàm phanh của xe không có trong danh sách của má phanh.", en: "The bike's calipers are not on the pad's list." },
  hydraulic_brakes: { vi: "Xe dùng phanh dầu, không dùng dây phanh.", en: "The bike has hydraulic brakes, which use no brake cable." },
  electronic_shifting: { vi: "Xe sang số điện, không dùng dây đề.", en: "The bike shifts electronically, with no gear cable." },
  drivetrain_unverified: { vi: "Chưa xác nhận bộ truyền động của xe.", en: "The bike's drivetrain is not confirmed." },
  speed_mismatch: { vi: "Số tốc độ không khớp.", en: "The number of speeds does not match." },
  rack_mounts_unknown: { vi: "Thông số khung chưa nêu chỗ bắt baga.", en: "The frame specifications do not state rack mounts." },
  kickstand_plate_unknown: { vi: "Chưa rõ khung có chỗ bắt chân chống 40 mm hai ốc.", en: "A 40 mm two-bolt kickstand plate is not stated." },
  frame_material_unknown: { vi: "Thông số chưa nêu khung bằng kim loại để kẹp chân chống.", en: "The specifications do not state a metal frame to clamp the kickstand to." },
  clamp_on_carbon_frame: { vi: "Khung carbon: chưa rõ có kẹp chân chống được.", en: "Carbon frame: clamping a kickstand is not confirmed." },
  rack_load_unverified: { vi: "Chưa rõ tải trọng baga của xe.", en: "The rack's load rating is not stated." },
  carbon_frame: { vi: "Phụ kiện không dùng cho khung carbon.", en: "The item is not for carbon frames." },
  invalid_recorded_range: { vi: "Số đo đã ghi không hợp lệ.", en: "The recorded measurements are not valid." },
  invalid_recorded_evidence: { vi: "Bằng chứng đã ghi không hợp lệ.", en: "The recorded evidence is not valid." },
  evidence_for_different_interface: { vi: "Bằng chứng này là của chỗ lắp khác.", en: "This evidence is for a different mount." },
  interface_mismatch: { vi: "Chỗ lắp của xe và phụ kiện không khớp.", en: "The mounts of the bike and the item do not match." },
  installation_clearance_unverified: { vi: "Chưa kiểm tra khoảng trống khi lắp.", en: "The clearance when fitted is not checked." },
  installation_measurement_required: { vi: "Cần đo khi lắp.", en: "It must be measured when fitted." },
  outside_listed_bike_range: { vi: "Xe này không thuộc dòng xe phụ kiện ghi.", en: "This bike is outside the item's listed range." },
};

export const reasonText = (reason: string, locale: Locale) =>
  reasons[reason]?.[locale] ?? (locale === "vi" ? "Cửa hàng cần kiểm tra cặp này." : "The store needs to check this pair.");

const specNames: Record<string, Localized> = {
  bike_range: { vi: "Dòng xe", en: "Bike range" },
  brake: { vi: "Phanh", en: "Brake" },
  brakes: { vi: "Phanh", en: "Brakes" },
  caliper: { vi: "Cùm phanh", en: "Caliper" },
  cleat: { vi: "Cá giày", en: "Cleat" },
  diameter_mm_min: { vi: "Đường kính nhỏ nhất (mm)", en: "Smallest diameter (mm)" },
  drivetrain: { vi: "Bộ truyền động", en: "Drivetrain" },
  etrto: { vi: "Cỡ ETRTO", en: "ETRTO size" },
  handlebar_clamp_mm: { vi: "Ngàm kẹp ghi đông (mm)", en: "Handlebar clamp (mm)" },
  handlebar_diameter_mm: { vi: "Đường kính ghi đông (mm)", en: "Handlebar diameter (mm)" },
  interface: { vi: "Chuẩn lắp", en: "Mount" },
  max_tyre_width: { vi: "Bề rộng lốp lớn nhất", en: "Widest tyre" },
  position: { vi: "Vị trí lắp", en: "Position" },
  rack_min_load_kg: { vi: "Tải baga tối thiểu (kg)", en: "Rack load at least (kg)" },
  rack_standard: { vi: "Chuẩn baga", en: "Rack standard" },
  round_tube_mm: { vi: "Ống tròn (mm)", en: "Round tube (mm)" },
  tyre_size: { vi: "Cỡ lốp", en: "Tyre size" },
  valve: { vi: "Van", en: "Valve" },
  wheel_diameter_mm: { vi: "Đường kính bánh (mm)", en: "Wheel diameter (mm)" },
  wheel_size: { vi: "Cỡ bánh", en: "Wheel size" },
};

/** The shop writes the item's line as "key: value"; a key without a name here is left out. */
export const specText = (line: string, locale: Locale) =>
  line.replace(/^([a-z_]+): /, (_, key: string) => specNames[key] ? `${specNames[key][locale]}: ` : "");
