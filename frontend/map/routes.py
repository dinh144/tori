"""Work out one bicycle route from each store to the centre of each ward nearby.

Runs once, inside the Valhalla container and without a network. Reads /work/wards.json and
the road tiles, writes /work/delivery-routes.json (five decimals, points closer than about
two metres to the line left out).
"""

import json
from math import cos, hypot, radians

import valhalla
from valhalla.utils import decode_polyline

# Where each store stands on the map is made up for the demonstration: the middle of its ward.
CITIES = {
    "hanoi": ("ha-noi", "Phường Hoàn Kiếm", (105.70, 20.90, 106.00, 21.15)),
    "hcmc": ("ho-chi-minh", "Phường Bến Thành", (106.52, 10.62, 106.90, 10.96)),
}
MARGIN = 0.01


def off_line(point, start, end):
    """Metres between a point and a straight leg."""
    scale = cos(radians(start[1])) * 111_195
    px, py = (point[0] - start[0]) * scale, (point[1] - start[1]) * 111_195
    ex, ey = (end[0] - start[0]) * scale, (end[1] - start[1]) * 111_195
    size = ex * ex + ey * ey
    share = max(0, min(1, (px * ex + py * ey) / size)) if size else 0
    return hypot(px - share * ex, py - share * ey)


def thin(line, limit=2.0):
    keep, todo = {0, len(line) - 1}, [(0, len(line) - 1)]
    while todo:
        first, last = todo.pop()
        far, at = 0.0, None
        for index in range(first + 1, last):
            gap = off_line(line[index], line[first], line[last])
            if gap > far:
                far, at = gap, index
        if at is not None and far > limit:
            keep.add(at)
            todo += [(first, at), (at, last)]
    return [line[index] for index in sorted(keep)]


def encode(line):
    text, before = "", (0, 0)
    for lng, lat in line:
        now = (round(lat * 1e5), round(lng * 1e5))
        for value, last in zip(now, before):
            value -= last
            value = ~(value << 1) if value < 0 else value << 1
            while value >= 32:
                text += chr((32 | value & 31) + 63)
                value >>= 5
            text += chr(value + 63)
        before = now
    return text


wards = json.load(open("/work/wards.json"))
out = {}
for store, (province, home, box) in CITIES.items():
    west, south, east, north = box
    engine = valhalla.Actor(f"/work/{store}.json")
    start = wards[province][home]
    places, metres = {}, []
    door = None
    for name, (lng, lat) in wards[province].items():
        if not (
            west + MARGIN < lng < east - MARGIN
            and south + MARGIN < lat < north - MARGIN
        ):
            continue
        # A ride to the store's own ward ends a little away from the door.
        answer = engine.route(
            {
                "locations": [
                    {"lon": start[0], "lat": start[1]},
                    {
                        "lon": lng + (0.004 if name == home else 0),
                        "lat": lat + (0.004 if name == home else 0),
                    },
                ],
                "costing": "bicycle",
                "costing_options": {"bicycle": {"bicycle_type": "City"}},
                "directions_type": "none",
            }
        )
        leg = answer["trip"]["legs"][0]
        line = [tuple(point) for point in decode_polyline(leg["shape"])]
        if any(not (west < x < east and south < y < north) for x, y in line):
            print("leaves the box:", store, name)
            continue
        door = door or line[0]
        places[name] = encode(thin(line))
        metres.append(answer["trip"]["summary"]["length"] * 1000)
    out[store] = {
        "province": province,
        "store": [round(value, 5) for value in door],
        "bounds": box,
        "places": places,
    }
    print(
        store,
        len(places),
        "routes, metres",
        round(min(metres)),
        round(sum(metres) / len(metres)),
        round(max(metres)),
    )
with open("/work/delivery-routes.json", "w", encoding="utf-8") as file:
    json.dump(out, file, ensure_ascii=False, indent=0)
    file.write("\n")
