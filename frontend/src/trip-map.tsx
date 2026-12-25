import { useEffect, useRef, useState } from "react";
import { addProtocol, Map as StreetMap, Marker, NavigationControl, setWorkerUrl } from "maplibre-gl";
import type { ExpressionSpecification, GeoJSONSource, StyleSpecification } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import { Protocol } from "pmtiles";
import type { Locale } from "./api";
import { Courier } from "./courier";
import { along, type Point, type Road } from "./trip-road";

// Everything the map needs comes from this host: the worker, the tiles in public/map and, because the
// style names no glyph address, the letters, which are drawn from the page's own fonts.
setWorkerUrl(workerUrl);
addProtocol("pmtiles", new Protocol().tile);

const build = "20261222";
const credit = '<a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">© OpenStreetMap</a> · Protomaps';
const place: ExpressionSpecification = ["coalesce", ["get", "name:vi"], ["get", "name"]];
const strong = ["Be Vietnam Pro SemiBold", "Be Vietnam Pro"];
const feature = (coordinates: Point[]) => ({ type: "Feature" as const, properties: {}, geometry: { type: "LineString" as const, coordinates } });

function style(element: HTMLElement, road: Road): StyleSpecification {
  const tokens = getComputedStyle(element);
  const color = (name: string) => tokens.getPropertyValue(`--map-${name}`).trim();
  const width = (small: number, large: number): ExpressionSpecification => ["interpolate", ["exponential", 1.6], ["zoom"], 10, small, 17, large];
  const major: ExpressionSpecification = ["match", ["get", "kind"], ["highway", "major_road"], true, false];
  const streets = { type: "line", source: "city", "source-layer": "roads", layout: { "line-cap": "round", "line-join": "round" } } as const;
  const line = { "line-cap": "round", "line-join": "round" } as const;
  return {
    version: 8,
    sources: {
      city: { type: "vector", url: `pmtiles://${location.origin}/map/${road.store}-${build}.pmtiles`, attribution: credit },
      road: { type: "geojson", data: feature(road.line) },
      ridden: { type: "geojson", data: feature(road.line.slice(0, 2)) },
    },
    layers: [
      { id: "land", type: "background", paint: { "background-color": color("land") } },
      { id: "green", type: "fill", source: "city", "source-layer": "landuse", paint: { "fill-color": color("green") } },
      { id: "water", type: "fill", source: "city", "source-layer": "water", filter: ["==", ["geometry-type"], "Polygon"], paint: { "fill-color": color("water") } },
      { id: "houses", type: "fill", source: "city", "source-layer": "buildings", minzoom: 14, paint: { "fill-color": color("house") } },
      { ...streets, id: "lanes", minzoom: 12, filter: ["==", ["get", "kind"], "minor_road"], paint: { "line-color": color("street"), "line-width": width(.4, 9) } },
      { ...streets, id: "street-edges", filter: major, paint: { "line-color": color("edge"), "line-width": width(1.6, 21) } },
      { ...streets, id: "streets", filter: major, paint: { "line-color": color("street"), "line-width": width(1, 17) } },
      { id: "road-edge", type: "line", source: "road", layout: line, paint: { "line-color": color("land"), "line-width": 10 } },
      { id: "road", type: "line", source: "road", layout: line, paint: { "line-color": color("ahead"), "line-width": 6 } },
      { id: "ridden", type: "line", source: "ridden", layout: line, paint: { "line-color": color("ridden"), "line-width": 6 } },
      { id: "blocks", type: "fill-extrusion", source: "city", "source-layer": "buildings", minzoom: 14, layout: { visibility: "none" }, paint: { "fill-extrusion-color": color("house"), "fill-extrusion-height": ["coalesce", ["get", "height"], 6], "fill-extrusion-opacity": .85 } },
      { id: "street-names", type: "symbol", source: "city", "source-layer": "roads", minzoom: 13, filter: major, layout: { "symbol-placement": "line", "text-field": place, "text-font": ["Be Vietnam Pro"], "text-size": 12 }, paint: { "text-color": color("text"), "text-halo-color": color("land"), "text-halo-width": 1.5 } },
      { id: "place-names", type: "symbol", source: "city", "source-layer": "places", filter: ["all", ["any", ["==", ["get", "kind"], "macrohood"], [">=", ["zoom"], 14]], ["!", ["in", "Khu phố", ["coalesce", ["get", "name"], ""]]]], layout: { "text-field": place, "text-font": strong, "text-size": 13, "text-max-width": 8, "symbol-sort-key": ["coalesce", ["get", "min_zoom"], 20] }, paint: { "text-color": color("text"), "text-halo-color": color("land"), "text-halo-width": 2 } },
    ],
  };
}

const copy = {
  vi: { "Map.Title": "Bản đồ đường giao hàng mô phỏng", "Marker.Title": "Điểm trên bản đồ", "NavigationControl.ZoomIn": "Phóng to", "NavigationControl.ZoomOut": "Thu nhỏ", "AttributionControl.ToggleAttribution": "Nguồn bản đồ", "CooperativeGesturesHandler.WindowsHelpText": "Giữ Ctrl và cuộn để phóng bản đồ", "CooperativeGesturesHandler.MacHelpText": "Giữ ⌘ và cuộn để phóng bản đồ", "CooperativeGesturesHandler.MobileHelpText": "Dùng hai ngón tay để di chuyển bản đồ" },
  en: { "Map.Title": "Map of the simulated delivery", "Marker.Title": "Point on the map", "CooperativeGesturesHandler.MobileHelpText": "Use two fingers to move the map" },
};

/** The ride of a parcel or, without a `target`, one store at an approximate point. */
export default function TripMap({ locale, road, share, stand, tilted, store, target, onFail }: {
  locale: Locale; road: Road; share: () => number; /** Where the marker stands; none while it moves. */ stand?: number; tilted: boolean; store: string; target?: string; onFail: () => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const courier = useRef<HTMLDivElement>(null);
  const labels = [useRef<HTMLDivElement>(null), useRef<HTMLDivElement>(null)];
  const [ready, setReady] = useState<{ map: StreetMap; rider: Marker }>();

  useEffect(() => {
    let map: StreetMap | undefined;
    let ended = false;
    const fail = () => { if (!ended) onFail(); };
    // A map that shows nothing after this long is of no use on the page.
    const patience = window.setTimeout(fail, 15_000);
    // The letters are drawn once and kept, so the Vietnamese part of the font has to be here first.
    void Promise.all(["400", "600"].map((weight) => document.fonts.load(`${weight} 24px "Be Vietnam Pro"`, "aếĐ"))).catch(() => {}).then(() => {
      if (ended || !box.current) return;
      const [west, south, east, north] = road.bounds;
      try {
        map = new StreetMap({
          container: box.current, style: style(box.current, road), locale: { ...copy[locale], ...(target ? {} : { "Map.Title": locale === "vi" ? `Bản đồ khu vực ${store}` : `Map of the area of ${store}` }) }, minZoom: 10, maxZoom: 17, maxBounds: [[west, south], [east, north]],
          center: road.line[0], zoom: 12, cooperativeGestures: true, dragRotate: false, pitchWithRotate: false, touchPitch: false, attributionControl: { compact: false }, fadeDuration: 0,
        });
      } catch {
        return fail();
      }
      const shown = map;
      shown.addControl(new NavigationControl({ showCompass: false }), "top-right");
      shown.touchZoomRotate.disableRotation();
      shown.keyboard.disableRotation();
      shown.on("error", () => { if (!shown.loaded()) fail(); });
      shown.on("webglcontextlost", fail);
      const [first, last] = [road.line[0], road.line[road.line.length - 1]];
      // Each name reaches towards the other end, so a narrow map does not cut it off,
      // and sits above the bird (3.75rem across) when it waits at either end.
      for (const [label, end, other] of [[labels[0], first, last], [labels[1], last, first]] as const) {
        if (label === labels[1] && !target) continue;
        new Marker({ element: label.current!, anchor: end[0] < other[0] ? "bottom-left" : "bottom-right", offset: [end[0] < other[0] ? -12 : 12, -36] }).setLngLat(end).addTo(shown);
      }
      const rider = new Marker({ element: courier.current! }).setLngLat(road.line[0]).addTo(shown);
      shown.once("load", () => { window.clearTimeout(patience); setReady({ map: shown, rider }); });
    });
    return () => { ended = true; window.clearTimeout(patience); map?.remove(); };
    // The map is made once for one road; the tracker gives a new road, language or theme a new key.
  }, []);

  useEffect(() => {
    if (!ready) return;
    const { map } = ready;
    map.setLayoutProperty("blocks", "visibility", tilted ? "visible" : "none");
    map.setLayoutProperty("houses", "visibility", tilted ? "none" : "visible");
    // The tilted view rides along; the flat one is the reader's to move.
    for (const hand of [map.dragPan, map.scrollZoom, map.keyboard, map.doubleClickZoom, map.touchZoomRotate]) if (tilted) hand.disable(); else hand.enable();
    if (tilted) return;
    const lng = road.line.map(([value]) => value), lat = road.line.map(([, value]) => value);
    map.jumpTo({ pitch: 0, bearing: 0 });
    map.fitBounds([[Math.min(...lng), Math.min(...lat)], [Math.max(...lng), Math.max(...lat)]], { padding: { top: 84, bottom: 56, left: 56, right: 56 }, maxZoom: target ? 15 : 13, animate: false });
  }, [ready, tilted, road]);

  useEffect(() => {
    if (!ready) return;
    const { map, rider } = ready;
    let frame = 0, painted = -Infinity, heading: number | undefined;
    const draw = (now: number) => {
      const covered = stand ?? share();
      const { here, ridden } = along(road.line, covered);
      rider.setLngLat(here);
      if (now - painted > 400) {
        painted = now;
        void map.getSource<GeoJSONSource>("ridden")?.setData(feature(ridden.length > 1 ? ridden : [here, here]));
      }
      if (tilted) {
        const ahead = covered < .99 ? along(road.line, Math.min(1, covered + .015)).here : here;
        const wanted = ahead === here ? heading ?? 0 : Math.atan2((ahead[0] - here[0]) * Math.cos(here[1] * Math.PI / 180), ahead[1] - here[1]) * 180 / Math.PI;
        const turn = ((wanted - (heading ?? wanted) + 540) % 360) - 180;
        heading = (heading ?? wanted) + turn * .04;
        map.jumpTo({ center: here, zoom: 16.2, pitch: 58, bearing: heading });
      }
      if (stand === undefined) frame = requestAnimationFrame(draw);
    };
    draw(performance.now());
    return () => cancelAnimationFrame(frame);
  }, [ready, tilted, stand, share, road]);

  return <div className="trip-map" data-ready={!!ready || undefined} data-tilted={tilted || undefined}>
    <div ref={box} className="trip-canvas" />
    {/* The map takes these three out of here and moves them. */}
    <div hidden>
      <div ref={labels[0]} className="trip-pin" role="img" aria-label={store}>{store}</div>
      {target && <div ref={labels[1]} className="trip-pin" role="img" aria-label={target}>{target}</div>}
      <div ref={courier} className="trip-rider" role="img" aria-label={!target ? store : locale === "vi" ? "Chim Tori đang giao hàng" : "The Tori bird, delivering"}><Courier /></div>
    </div>
  </div>;
}
