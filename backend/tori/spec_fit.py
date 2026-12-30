"""Fit of a catalogue item on a catalogue bike from the published specifications.

Only text in the catalogue counts. A fact the catalogue does not state stays
unknown, and a match is only "fits_by_specification": the store still checks it.
"""

import re
from typing import Any

from sqlalchemy.orm import Session

from tori.hardware_fit import Check, Decision, Interface, check_variant_pair
from tori.models import Product, Variant

# Catalogue category -> bench mount (shown on the bike) and fit interface.
mounts: dict[str, tuple[str, Interface]] = {
    "phone-mount": ("handlebar", "handlebar_clamp"),
    "bottle-cage-mount": ("handlebar", "handlebar_clamp"),
    "front-light": ("lamp", "handlebar_clamp"),
    "rear-light": ("rear_light", "seatpost_clamp"),
    "bottle-cage": ("bottle", "bottle_cage_mount"),
    "rear-rack": ("rack", "rack_mount"),
    "kickstand": ("kickstand", "kickstand_mount"),
    "child-seat": ("child_seat", "child_seat_mount"),
    "fender": ("fender", "fender_mount"),
}
# Catalogue category -> bike zone of a part that is not drawn on the bike.
zones: dict[str, tuple[str, Interface]] = {
    "tyre": ("wheels", "tyre"),
    "inner-tube": ("wheels", "inner_tube"),
    "brake-pads": ("brakes", "brake_pad"),
    "chain": ("drivetrain", "chain"),
}
# The categories that `placement` finds a place for.
placeable = (*mounts, *zones, "cable")
bsd_by_size = {
    "700": 622,
    "29": 622,
    "28": 622,
    "27.5": 584,
    "26": 559,
    "24": 507,
    "20": 406,
    "16": 349,
}
inches_by_bsd = {349: 16, 406: 20, 507: 24, 559: 26, 584: 27.5, 622: 29}
size_pattern = re.compile(
    r"\b(\d{2})-(349|406|507|559|584|622)\b"
    r"|\b(349|406|507|559|584|622|700|29|28|27[.,]5|26|24|20|16)c?\s*[\"”]?"
    r"\s*[x×]\s*(\d+(?:[.,]\d+)?)",
    re.IGNORECASE,
)
tyre_keys = r"tire|tyre|lốp|bánh xe|wheels|ruột"
# "Material" alone, not "Wheel Material".
frame_keys = r"^(main |rear )?frame|frameset|khung|^material$|chất liệu"
metal = r"alumin(i)?um|aluxx|alloy|steel|titanium|chromoly|nhôm|thép"
carbon = r"carbon|composite"
brake_keys = r"brake|thắng|phanh"


def placement(product: Product) -> tuple[str, Interface, bool] | None:
    """Bench place, interface and whether the item is drawn on the bike."""
    if product.category in mounts:
        return (*mounts[product.category], True)
    if product.category in zones:
        return (*zones[product.category], False)
    if product.category == "cable":
        if "brake" in mounting(product):
            return "brakes", "brake_cable", False
        return "drivetrain", "gear_cable", False
    return None


def mounting(product: Product) -> dict[str, Any]:
    value = (product.provenance or {}).get("mounting")
    return value if isinstance(value, dict) else {}


def lines(specs: Any) -> list[tuple[str, str]]:
    if not isinstance(specs, dict):
        return []
    return [
        (
            str(key),
            " ".join(map(str, value)) if isinstance(value, list) else str(value),
        )
        for key, value in specs.items()
    ]


def find(
    specs: list[tuple[str, str]], key: str, value: str | re.Pattern[str]
) -> list[tuple[re.Match[str], str]]:
    """Matches of value in spec lines whose key matches, each with its quote."""
    found = []
    pattern = re.compile(value, re.IGNORECASE) if isinstance(value, str) else value
    for name, text in specs:
        if re.search(key, name, re.IGNORECASE):
            for match in pattern.finditer(text):
                start, end = max(0, match.start() - 40), match.end() + 40
                quote = (
                    ("…" if start else "")
                    + text[start:end]
                    + ("…" if end < len(text) else "")
                )
                found.append((match, f"{name}: {quote}"))
    return found


def number(text: str) -> float:
    return float(text.replace(",", "."))


def size(match: re.Match[str]) -> tuple[int, float]:
    """ETRTO bead seat diameter and tyre width in mm."""
    if match[1]:
        return int(match[2]), number(match[1])
    width = number(match[4])
    return bsd_by_size.get(match[3].lower().replace(",", "."), 0) or int(
        match[3]
    ), width * 25.4 if width < 5 else width


class Host:
    """Facts stated in a bike's catalogue specs, with the text they came from."""

    def __init__(self, bike: Product) -> None:
        self.bike = bike
        self.specs = lines(bike.specs)

    def wheel(self) -> tuple[int | None, float | None, str | None]:
        found = find(self.specs, tyre_keys, size_pattern)
        bsds = {size(match)[0] for match, _ in found}
        if len(bsds) != 1:
            return None, None, found[0][1] if found else None
        widths = {size(match)[1] for match, _ in found}
        return bsds.pop(), widths.pop() if len(widths) == 1 else None, found[0][1]

    def clearance(self) -> tuple[float | None, str | None]:
        found = find(
            self.specs, "clearance", r"(\d+(?:[.,]\d+)?)\s*(?:mm|[\"”])?"
        ) + find(self.specs, ".", r"(\d+(?:[.,]\d+)?)\s*mm max tire size")
        values = [
            (number(m[1]) * (25.4 if number(m[1]) < 5 else 1), q) for m, q in found
        ]
        return min(values) if values else (None, None)

    def valve(self) -> tuple[str | None, str | None]:
        presta = find(self.specs, tyre_keys + r"|rim|vành|tube", r"\bpresta\b")
        schrader = find(self.specs, tyre_keys + r"|rim|vành|tube", r"\bschrader\b")
        if bool(presta) == bool(schrader):
            return None, None
        return ("presta", presta[0][1]) if presta else ("schrader", schrader[0][1])

    def brakes(self) -> tuple[str | None, str | None]:
        """Disc or rim, from brake lines that name the brake system."""
        kinds: dict[str, str] = {}
        for name, text in self.specs:
            if not re.search(brake_keys, name, re.IGNORECASE) or re.search(
                "lever|tay", name, re.IGNORECASE
            ):
                continue
            if re.search(r"disc|đĩa|rotor", name + " " + text, re.IGNORECASE):
                kinds.setdefault("disc", f"{name}: {text[:120]}")
            elif re.search(
                r"caliper|v-brake|phanh v|linear pull|rim brake|dual pivot",
                text,
                re.IGNORECASE,
            ):
                kinds.setdefault("rim", f"{name}: {text[:120]}")
        return kinds.popitem() if len(kinds) == 1 else (None, None)

    def actuation(self) -> tuple[str | None, str | None]:
        """Hydraulic or cable brakes, when every brake line says which."""
        kinds = set()
        quote = None
        for match, quote in find(
            self.specs,
            brake_keys,
            r"hydraulic|thủy lực|mechanical|linear pull|v-brake|phanh v|dual pivot",
        ):
            kinds.add(
                "hydraulic"
                if re.fullmatch("hydraulic|thủy lực", match[0], re.IGNORECASE)
                else "cable"
            )
        return (kinds.pop(), quote) if len(kinds) == 1 else (None, None)

    def speeds(self) -> tuple[int | None, str | None]:
        # Hub and frame lines name freehub standards or chain keepers, not gears.
        found = find(
            self.specs,
            r"^(?!.*(wheel|hub|đùm|moay|khung|frame|previous))",
            r"\b(\d{1,2})\s*-?\s*(?:speed|s\b|tốc độ)",
        )
        counts = {int(match[1]) for match, _ in found}
        return (counts.pop(), found[0][1]) if len(counts) == 1 else (None, None)

    def electronic(self) -> str | None:
        found = find(self.specs, ".", r"\bDi2\b|\bAXS\b|\beTap\b")
        return found[0][1] if found else None

    def frame(self, pattern: str) -> str | None:
        found = find(self.specs, frame_keys, pattern)
        return found[0][1] if found else None


def range_of(text: str) -> tuple[float, float] | None:
    values = [number(value) for value in re.findall(r"\d+(?:[.,]\d+)?", text)]
    return (min(values), max(values)) if values else None


def specification_fit(interface: str, bike: Product, item: Product) -> Decision:
    """Compare published specs of a bike and an item for one interface."""
    host = Host(bike)
    key: str | None
    quote: str | None
    mount = mounting(item)
    item_specs = item.specs if isinstance(item.specs, dict) else {}

    def verdict(
        result: str, reason: str, host_spec: str | None, item_key: str | None
    ) -> Decision:
        attachment = None
        if item_key:
            value = mount.get(item_key, item_specs.get(item_key))
            shown = ", ".join(map(str, value)) if isinstance(value, list) else value
            attachment = f"{item_key}: {shown}"
        return Decision.model_validate(
            {
                "result": result,
                "reason": reason,
                "host_spec": host_spec,
                "attachment_spec": attachment,
            }
        )

    def unknown(
        reason: str, host_spec: str | None = None, key: str | None = None
    ) -> Decision:
        return verdict("unknown", reason, host_spec, key)

    def fits(host_spec: str | None, key: str | None) -> Decision:
        return verdict("fits_by_specification", "specifications_match", host_spec, key)

    def conflict(reason: str, host_spec: str | None, key: str | None) -> Decision:
        return verdict("does_not_fit", reason, host_spec, key)

    placed = placement(item)
    if placed is None or placed[1] != interface:
        # The interface may come from a client or a hotspot, not from the item.
        return unknown("interface_not_item_category")

    if interface == "handlebar_clamp":
        key = next(
            (k for k in ("handlebar_diameter_mm", "handlebar_clamp_mm") if k in mount),
            None,
        )
        span = range_of(str(mount[key])) if key else None
        if "diameter_mm_min" in mount and "diameter_mm_max" in mount:
            key = "diameter_mm_min"
            span = (number(str(mount[key])), number(str(mount["diameter_mm_max"])))
        if not span:
            return unknown("attachment_specification_missing")
        found = find(
            host.specs,
            r"^(?!.*(tape|control)).*(handlebar|ghi đông|cockpit|stem|pô tăng)",
            r"(22[.,]2|25[.,]4|31[.,]8)\s*mm",
        )
        sizes = {number(match[1]) for match, _ in found}
        if len(sizes) != 1:
            return unknown("host_specification_missing", None, key)
        quote = found[0][1]
        if span[0] <= sizes.pop() <= span[1]:
            return fits(quote, key)
        return conflict("handlebar_diameter_out_of_range", quote, key)

    if interface in ("tyre", "inner_tube"):
        bsd, width, quote = host.wheel()
        if bsd is None:
            return unknown(
                "size_depends_on_frame" if quote else "host_specification_missing",
                quote,
            )
        if interface == "tyre":
            key = "tyre_size"
            match = size_pattern.search(str(mount.get(key, "")))
            if not match:
                return unknown("attachment_specification_missing")
            new_bsd, new_width = size(match)
            if new_bsd != bsd:
                return conflict("wheel_size_mismatch", quote, key)
            clearance, limit = host.clearance()
            if clearance is not None and new_width > clearance:
                return conflict("wider_than_frame_clearance", limit, key)
            if width is None:
                return unknown("host_specification_missing", quote, key)
            # Under 1 mm apart: inch and ETRTO names of one size (2.20" = 56 mm).
            if abs(new_width - width) < 1:
                return fits(quote, key)
            # shortcut: rim width is not compared, so another width than stock stays
            # unknown; add a rim width rule when bike specs state it.
            return unknown("rim_width_not_checked", quote, key)
        ranges = []
        for text in mount.get("etrto", []):
            pairs = re.findall(r"(\d{2})-(\d{3})", str(text))
            if pairs and len({seat for _, seat in pairs}) == 1:
                widths = [int(w) for w, _ in pairs]
                ranges.append((int(pairs[0][1]), min(widths), max(widths)))
        key = "etrto"
        if not ranges and (
            match := re.search(
                r"(700|29|28|27\.5|26|24|20|16)c?\s*[x×]\s*(\d+)\s*[–-]\s*(\d+)",
                str(mount.get("tyre_size", "")),
                re.IGNORECASE,
            )
        ):
            key = "tyre_size"
            ranges = [(bsd_by_size[match[1]], int(match[2]), int(match[3]))]
        if not ranges:
            return unknown("attachment_specification_missing")
        sized = [(lo, hi) for seat, lo, hi in ranges if seat == bsd]
        if not sized:
            return conflict("wheel_size_mismatch", quote, key)
        if width is None:
            return unknown("host_specification_missing", quote, key)
        if not any(lo <= width <= hi for lo, hi in sized):
            return conflict("tyre_width_out_of_range", quote, key)
        valve, valve_quote = host.valve()
        item_valve = str(item_specs.get("valve", "")).lower()
        if valve is None or not item_valve:
            return unknown("valve_unknown", quote, key)
        if valve not in item_valve:
            return unknown("valve_differs", valve_quote, "valve")
        return fits(valve_quote, key)

    if interface == "brake_pad":
        system, quote = host.brakes()
        key = "caliper" if "caliper" in mount else "brake" if "brake" in mount else None
        if key is None:
            return unknown("attachment_specification_missing")
        needed = "disc" if key == "caliper" else str(mount[key]).lower()
        if system is None:
            return unknown("host_specification_missing", None, key)
        if system != needed:
            return conflict("brake_system_mismatch", quote, key)
        if key == "brake":
            # "rim" alone does not say V-brake or caliper pad, so a rim bike stays open.
            return unknown("pad_type_unspecified", quote, key)
        brand, _, models = str(mount[key]).partition(":")
        brake_text = " ".join(
            text
            for name, text in host.specs
            if re.search(brake_keys, name, re.IGNORECASE)
        )
        if brand.split()[0].lower() in brake_text.lower() and any(
            re.search(rf"\b{re.escape(model.strip())}\b", brake_text, re.IGNORECASE)
            for model in models.split(",")
            if model.strip()
        ):
            return fits(quote, key)
        return unknown("caliper_not_listed", quote, key)

    if interface == "brake_cable":
        actuation, quote = host.actuation()
        if actuation == "hydraulic":
            return conflict("hydraulic_brakes", quote, "brake")
        if (
            actuation == "cable"
            and mount.get("brake") == "road"
            and bike.category in ("road", "gravel")
        ):
            return fits(quote, "brake")
        return unknown("host_specification_missing", quote, "brake")

    if interface == "gear_cable":
        if quote := host.electronic():
            return conflict("electronic_shifting", quote, None)
        # The catalogue states no cable standard for any gear cable yet.
        return unknown("attachment_specification_missing")

    if interface == "chain":
        key = "drivetrain"
        needed = str(mount.get(key, ""))
        count = re.search(r"(\d{1,2})-speed", needed)
        if not count:
            return unknown("attachment_specification_missing")
        speeds, quote = host.speeds()
        if speeds is not None and speeds != int(count[1]):
            return conflict("speed_mismatch", quote, key)
        if "transmission" in needed.lower() and (
            found := find(host.specs, ".", r"\beagle transmission\b|\bt-type\b")
        ):
            return fits(found[0][1], key)
        return unknown("drivetrain_unverified", quote, key)

    if interface in ("rack_mount", "kickstand_mount"):
        bsd, width, quote = host.wheel()
        key = "wheel_size" if interface == "rack_mount" else "wheel_diameter_mm"
        plate = "40 mm 2-bolt" in str(mount.get("position", ""))
        if key not in mount and not plate:
            return unknown("attachment_specification_missing")
        if key in mount:
            span = range_of(str(mount[key]))
            if (
                bsd is None
                or span is None
                or (key == "wheel_diameter_mm" and width is None)
            ):
                return unknown("host_specification_missing", quote, key)
            value = (
                inches_by_bsd[bsd] if key == "wheel_size" else bsd + 2 * (width or 0)
            )
            if not span[0] <= value <= span[1]:
                return conflict("wheel_size_mismatch", quote, key)
        if interface == "rack_mount":
            eyelets = host.frame(r"rack[^,;]*mounts?|gắn baga")
            if eyelets is None:
                return unknown("rack_mounts_unknown", None, key)
            return fits(eyelets, key)
        if plate:
            boss = host.frame(r"40\s?mm[^,;]*kickstand|kickstand[^,;]*40\s?mm")
            if boss is None:
                return unknown(
                    "kickstand_plate_unknown",
                    host.frame("kickstand|chân chống"),
                    "position",
                )
            return fits(boss, "position")
        if "clamp" not in str(mount.get("position", "")):
            return unknown("attachment_specification_missing")
        if composite := host.frame(carbon):
            return unknown("clamp_on_carbon_frame", composite, "position")
        # A clamp needs a metal tube; a frame line that names no material stays open.
        if tube := host.frame(metal):
            return fits(tube, "position")
        return unknown("frame_material_unknown", None, "position")

    if interface == "child_seat_mount":
        if "rack_standard" in mount:
            return unknown("rack_load_unverified", None, "rack_min_load_kg")
        if mount.get("carbon_frames") is False and (composite := host.frame(carbon)):
            return conflict("carbon_frame", composite, "carbon_frames")
        return unknown("host_specification_missing", None, "round_tube_mm")

    if interface == "fender_mount":
        family = str(mount.get("bike_range", ""))
        if not family:
            return unknown("attachment_specification_missing")
        if bike.slug.startswith(family.lower().replace(" ", "-") + "-"):
            return fits(bike.slug, "bike_range")
        return unknown("outside_listed_bike_range", None, "bike_range")

    return unknown("host_specification_missing")


def fit_with_specification(
    db: Session, check: Check, host: Variant, attachment: Variant
) -> Decision:
    """Staff evidence wins; without any, the published specs decide."""
    decision = check_variant_pair(db, check, host, attachment)
    if decision.evidence_id is not None:
        return decision
    bike, item = (
        db.get(Product, host.product_id),
        db.get(Product, attachment.product_id),
    )
    if bike is None or item is None:
        return decision
    specified = specification_fit(check.interface, bike, item)
    return specified if specified.result != "unknown" else decision
