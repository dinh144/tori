"""Centres of the wards of Hanoi and Ho Chi Minh City, from OSM boundaries. Runs offline in a container."""

import json
import sys
import unicodedata

from shapely.geometry import shape

names = {
    p["code"]: p["wards"]
    for p in json.load(open("/work/provinces.json"))
    if p["code"] in ("ha-noi", "ho-chi-minh")
}
rows = [json.loads(line.strip("\x1e")) for line in open("/work/areas.geojsonseq")]
levels = {}
cities, wards = {}, []
for row in rows:
    p = row["properties"]
    levels[p.get("admin_level")] = levels.get(p.get("admin_level"), 0) + 1
    geometry = shape(row["geometry"])
    name = unicodedata.normalize("NFC", p.get("name", ""))
    if p.get("admin_level") == "4" and name in (
        "Thành phố Hà Nội",
        "Hà Nội",
        "Thành phố Hồ Chí Minh",
        "Hồ Chí Minh",
    ):
        cities["ha-noi" if "Hà Nội" in name else "ho-chi-minh"] = geometry
    if p.get("admin_level") == "6":
        wards.append((name, geometry))
print(
    "levels",
    levels,
    "cities",
    {k: v.bounds for k, v in cities.items()},
    file=sys.stderr,
)


def plain(name):
    # OSM writes both spellings of the same vowels.
    for old, new in (
        ("òa", "oà"),
        ("óa", "oá"),
        ("ỏa", "oả"),
        ("õa", "oã"),
        ("ọa", "oạ"),
        ("ùy", "uỳ"),
        ("úy", "uý"),
        ("ủy", "uỷ"),
        ("ũy", "uỹ"),
        ("ụy", "uỵ"),
    ):
        name = name.replace(old, new)
    return name.casefold()


out = {}
for code, expected in names.items():
    here = {}
    for name, geometry in wards:
        if cities[code].contains(geometry.representative_point()):
            here[plain(name)] = geometry
    out[code] = {}
    for ward in expected:
        geometry = here.get(plain(ward))
        if geometry is None:
            print("missing", code, ward, file=sys.stderr)
            continue
        middle = (
            geometry.centroid
            if geometry.contains(geometry.centroid)
            else geometry.representative_point()
        )
        out[code][ward] = [round(middle.x, 5), round(middle.y, 5)]
    print(
        code,
        len(out[code]),
        "of",
        len(expected),
        "found; in OSM",
        len(here),
        file=sys.stderr,
    )
json.dump(out, open("/work/wards.json", "w"), ensure_ascii=False, indent=0)
