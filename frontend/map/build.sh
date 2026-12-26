#!/usr/bin/env bash
# Makes the map files of the simulated delivery again. Not part of a build or a deploy: the results are in git.
#   ./build.sh <empty folder>    about 15 minutes and 1 GB, then copy the four files it names.
# Every tool runs in a container that sees only that folder. Only the two downloads use the network.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
work=$(realpath "$1")
build=20261222
extract=https://download.geofabrik.de/asia/vietnam-latest.osm.pbf
pmtiles=protomaps/go-pmtiles:v1.31.2@sha256:06574f01f55a78f78f887bc7ebf729a5c093c0d6e17d9876300cfcb0758b59d3
valhalla=ghcr.io/valhalla/valhalla:3.9.3@sha256:cf618ccafdead96829282acc81a70aa00947c2f28ddcf118f0194acf2fbc7e9d
box() { docker run --rm --cap-drop ALL --security-opt no-new-privileges --memory 6g --user "$(id -u):$(id -g)" -v "$work:/work" -v "$here:/scripts:ro" "$@"; }

docker build -q -t tori-osm-tools - < "$here/osm.Dockerfile"
docker build -q -t tori-tippecanoe - < "$here/tippecanoe.Dockerfile"
cp "$here/../src/provinces.json" "$work/"
curl -fsSL -o "$work/vietnam-latest.osm.pbf" "$extract"
(cd "$work" && curl -fsSL "$extract.md5" | sed 's/vietnam-[^ ]*$/vietnam-latest.osm.pbf/' | md5sum -c)

box --network none tori-osm-tools osmium tags-filter -O -o /work/admin.osm.pbf /work/vietnam-latest.osm.pbf r/boundary=administrative
box --network none tori-osm-tools osmium export -O -f geojsonseq --geometry-types=polygon -o /work/areas.geojsonseq /work/admin.osm.pbf
box --network none tori-osm-tools python3 -I /scripts/wards.py

# City, box of the map, box of the roads: a little wider, so that a route can go around.
while read -r city map roads; do
  box "$pmtiles" extract "https://build.protomaps.com/$build.pmtiles" "/work/$city-full.pmtiles" --bbox="$map" --maxzoom=14
  box --network none tori-tippecanoe tile-join -f -pk -q -Z10 -o "/work/$city-$build.pmtiles" \
    -l earth -l water -l landuse -l roads -l places -l buildings -J /scripts/tiles-filter.json \
    -y kind -y name -y name:vi -y height -y min_zoom -y population_rank "/work/$city-full.pmtiles"
  box --network none tori-osm-tools osmium extract -O --bbox="$roads" -o "/work/$city.osm.pbf" /work/vietnam-latest.osm.pbf
  mkdir -p "$work/$city-tiles"
  box --network none --entrypoint valhalla_build_config "$valhalla" --mjolnir-tile-dir "/work/$city-tiles" \
    --mjolnir-timezone "" --mjolnir-admin "" --mjolnir-concurrency 4 > "$work/$city.json"
  box --network none --entrypoint valhalla_build_tiles "$valhalla" -c "/work/$city.json" "/work/$city.osm.pbf"
done <<'CITIES'
hanoi 105.70,20.90,106.00,21.15 105.64,20.84,106.06,21.21
hcmc 106.52,10.62,106.90,10.96 106.46,10.56,106.96,11.02
CITIES
box --network none --entrypoint python3 "$valhalla" -I /scripts/routes.py

echo "Copy delivery-routes.json to backend/data, wards.json here, and *-$build.pmtiles to frontend/public/map."
echo "A new tile build needs its date in frontend/src/trip-map.tsx."
