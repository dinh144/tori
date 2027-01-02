export type InterfaceKind =
  | "handlebar_clamp"
  | "seatpost_clamp"
  | "pedal_thread"
  | "valve"
  | "bottle_cage_mount"
  | "rack_mount"
  | "kickstand_mount"
  | "child_seat_mount"
  | "fender_mount"
  | "brake_pad"
  | "brake_cable"
  | "gear_cable"
  | "chain"
  | "tyre"
  | "inner_tube";

export const interfaceLabels: Record<InterfaceKind, [vi: string, en: string]> = {
  handlebar_clamp: ["Kẹp ghi đông", "Handlebar clamp"],
  seatpost_clamp: ["Kẹp cọc yên", "Seatpost clamp"],
  pedal_thread: ["Ren bàn đạp", "Pedal thread"],
  valve: ["Van ruột xe", "Valve"],
  bottle_cage_mount: ["Chỗ gắn gọng bình nước", "Bottle cage mount"],
  rack_mount: ["Chỗ gắn baga", "Rack mount"],
  kickstand_mount: ["Chỗ gắn chân chống", "Kickstand mount"],
  child_seat_mount: ["Chỗ gắn ghế trẻ em", "Child seat mount"],
  fender_mount: ["Chỗ gắn chắn bùn", "Fender mount"],
  brake_pad: ["Má phanh", "Brake pad"],
  brake_cable: ["Dây phanh", "Brake cable"],
  gear_cable: ["Dây đề", "Gear cable"],
  chain: ["Xích xe", "Chain"],
  tyre: ["Lốp xe", "Tyre"],
  inner_tube: ["Ruột xe", "Inner tube"],
};

export const interfaceList = Object.keys(interfaceLabels) as InterfaceKind[];

export type SizeRuleDraft = {
  size: string;
  min_cm: string;
  max_cm: string;
  source_url: string;
  chart_version: string;
  region: string;
  model_year: string;
  verified_on: string;
};

export type SizeRulePayload = {
  size: string;
  min_cm: number;
  max_cm: number;
  source_url: string;
  chart_version: string;
  region: string;
  model_year: number;
  verified_on: string;
};

export type SizeRuleValidation =
  | { ok: true; sorted: SizeRulePayload[] }
  | {
    ok: false;
    kind: "empty_size" | "unknown_size" | "invalid_bounds" | "duplicate_size" | "invalid_url" | "overlap" | "gap";
    message: string;
    /** The sizes whose heights are wrong. */
    sizes?: string[];
  };

function isHttpUrl(raw: string): boolean {
  try {
    const parsed = new URL(raw);
    return (parsed.protocol === "http:" || parsed.protocol === "https:") && Boolean(parsed.hostname);
  } catch {
    return false;
  }
}

export function validateSizeRuleDrafts(
  rows: SizeRuleDraft[],
  vi: boolean,
  allowedSizes?: readonly string[],
): SizeRuleValidation {
  const canonicalSizes = allowedSizes
    ? new Map(allowedSizes.map((item) => [item.toLowerCase(), item]))
    : null;
  const seen = new Set<string>();
  const parsed: SizeRulePayload[] = [];
  for (const row of rows) {
    const rawSize = row.size.trim();
    if (!rawSize) {
      return {
        ok: false,
        kind: "empty_size",
        message: vi ? "Vui lòng nhập tên cỡ cho tất cả các dòng." : "Please enter a size label for every row.",
      };
    }
    let size = rawSize;
    if (canonicalSizes) {
      const matched = canonicalSizes.get(rawSize.toLowerCase());
      if (!matched) {
        return {
          ok: false,
          kind: "unknown_size",
          message: vi
            ? `Cỡ ${rawSize} không tồn tại trên các phiên bản hiện có của xe.`
            : `Size ${rawSize} does not exist on this bike's variants.`,
        };
      }
      size = matched;
    }
    const sourceUrl = row.source_url.trim();
    if (!isHttpUrl(sourceUrl)) {
      return {
        ok: false,
        kind: "invalid_url",
        message: vi
          ? `URL nguồn của cỡ ${size} phải bắt đầu bằng http:// hoặc https://.`
          : `Source URL for size ${size} must start with http:// or https://.`,
      };
    }
    const minCm = Number(row.min_cm);
    const maxCm = Number(row.max_cm);
    if (
      !row.min_cm.trim()
      || !row.max_cm.trim()
      || !Number.isFinite(minCm)
      || !Number.isFinite(maxCm)
      || minCm < 50
      || maxCm > 250
      || minCm >= maxCm
    ) {
      return {
        ok: false,
        kind: "invalid_bounds",
        sizes: [size],
        message: vi
          ? `Khoảng chiều cao của cỡ ${size} không hợp lệ (50 ≤ nhỏ nhất < lớn nhất ≤ 250 cm).`
          : `Height bounds for size ${size} are invalid (50 ≤ min < max ≤ 250 cm).`,
      };
    }
    const key = size.toLowerCase();
    if (seen.has(key)) {
      return {
        ok: false,
        kind: "duplicate_size",
        message: vi ? `Cỡ ${size} bị trùng lặp.` : `Size ${size} is duplicated.`,
      };
    }
    seen.add(key);
    const year = Number(row.model_year);
    if (!row.model_year.trim() || !Number.isInteger(year) || year < 1990 || year > 2100) {
      return {
        ok: false,
        kind: "invalid_bounds",
        message: vi
          ? `Năm mẫu của cỡ ${size} phải là số nguyên từ 1990 đến 2100.`
          : `Model year for size ${size} must be an integer between 1990 and 2100.`,
      };
    }
    if (!row.chart_version.trim() || !row.region.trim() || !row.verified_on.trim()) {
      return {
        ok: false,
        kind: "invalid_bounds",
        message: vi
          ? `Thiếu phiên bản, khu vực hoặc ngày xác minh cho cỡ ${size}.`
          : `Missing chart version, region, or verified date for size ${size}.`,
      };
    }
    parsed.push({
      size,
      min_cm: minCm,
      max_cm: maxCm,
      source_url: sourceUrl,
      chart_version: row.chart_version.trim(),
      region: row.region.trim(),
      model_year: year,
      verified_on: row.verified_on.trim(),
    });
  }

  const sorted = [...parsed].sort((a, b) => a.min_cm - b.min_cm || a.max_cm - b.max_cm || a.size.localeCompare(b.size));
  for (let i = 1; i < sorted.length; i += 1) {
    const prev = sorted[i - 1];
    const curr = sorted[i];
    if (curr.min_cm < prev.max_cm) {
      return {
        ok: false,
        kind: "overlap",
        sizes: [prev.size, curr.size],
        message: vi
          ? `Khoảng cỡ bị chồng chéo giữa ${prev.size} (${prev.min_cm}–${prev.max_cm} cm) và ${curr.size} (${curr.min_cm}–${curr.max_cm} cm).`
          : `Size range overlap between ${prev.size} (${prev.min_cm}–${prev.max_cm} cm) and ${curr.size} (${curr.min_cm}–${curr.max_cm} cm).`,
      };
    }
    if (curr.min_cm > prev.max_cm) {
      return {
        ok: false,
        kind: "gap",
        sizes: [prev.size, curr.size],
        message: vi
          ? `Khoảng cỡ bị hở giữa ${prev.size} (${prev.max_cm} cm) và ${curr.size} (${curr.min_cm} cm).`
          : `Size range gap between ${prev.size} (${prev.max_cm} cm) and ${curr.size} (${curr.min_cm} cm).`,
      };
    }
  }
  return { ok: true, sorted };
}

export function parseOptionalCoords(
  xRaw: string,
  yRaw: string,
  zRaw: string,
  vi: boolean,
): { ok: true; value: [number, number, number] | null } | { ok: false; message: string } {
  const parts = [xRaw.trim(), yRaw.trim(), zRaw.trim()];
  if (parts.every((value) => value === "")) return { ok: true, value: null };
  if (parts.some((value) => value === "")) {
    return {
      ok: false,
      message: vi
        ? "Hãy nhập đủ cả 3 tọa độ X, Y, Z hoặc để trống cả ba."
        : "Enter all three X, Y, Z coordinates or leave all three blank.",
    };
  }
  const nums = parts.map(Number);
  if (nums.some((n) => !Number.isFinite(n) || n < -10 || n > 10)) {
    return {
      ok: false,
      message: vi
        ? "Tọa độ 3D phải là số hợp lệ trong khoảng -10 đến 10 m."
        : "3D coordinates must be finite numbers between -10 and 10 m.",
    };
  }
  return { ok: true, value: [nums[0], nums[1], nums[2]] };
}
