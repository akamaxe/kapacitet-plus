/**
 * How a network is drawn, on a map and in its single-line diagram, the way network tools draw one
 * (the route colours of Vision Network Analysis, which the user asked for on 11-12-2026): every feeder
 * in a colour of its own, its cables and its cabinets alike; a dot for each cabinet, with its name once
 * the view is near enough; the feeder's tag at its head; and the houses in the colours of what the
 * screen says about them (their connection, their voltage, their power), never their feeder's.
 *
 * The colours are the feeder palette, `--feeder-1` … `--feeder-8` (tokens.css): eight, in a fixed
 * order checked for colour-vision separation, repeated from the ninth feeder on. A feeder is therefore
 * never told by its colour alone: its tag stands at its head, and the key and the project tree name it.
 *
 * Under it, by day, the street map is OpenFreeMap's positron in the colours of a city plan
 * (`streetLook`): blocks in tan, water in blue, roads in white.
 */
import type { ExpressionSpecification, GeoJSONSource, Map as MLMap } from "maplibre-gl";
import type { Tokens } from "./colors";
import type { MapTilt } from "./store";

/** How many colours the feeder palette has before it repeats. */
export const FEEDER_SLOTS = 8;

/** A feeder's place in the palette (feeders are numbered from 0, as the network numbers them), or
 *  null for what lies on no feeder (the busbar, the transformer). */
export function feederSlot(feeder: unknown): number | null {
  if (feeder === null || feeder === undefined || feeder === "") return null;
  const f = Number(feeder);
  return Number.isInteger(f) && f >= 0 ? f % FEEDER_SLOTS : null;
}

/** A feeder's colour as a CSS value that follows the theme (the diagram, the tree, the keys). */
export function feederVar(feeder: unknown): string | undefined {
  const slot = feederSlot(feeder);
  return slot === null ? undefined : `var(--feeder-${slot + 1})`;
}

/** A feeder's colour from the tokens read for a map, or `fallback` for what lies on no feeder. */
export function feederColor(tk: Tokens, feeder: unknown, fallback: string): string {
  const slot = feederSlot(feeder);
  return slot === null ? fallback : tk.feeders[slot] || fallback;
}

/** The MapLibre expression that colours a feature by its `feeder` property, like `feederColor`. */
export function feederExpression(tk: Tokens, fallback: string): ExpressionSpecification {
  const feeder: ExpressionSpecification = ["to-number", ["get", "feeder"], -1];
  // `at` hands back the palette's string: a colour property needs it as a colour (`to-color`), or
  // MapLibre refuses the whole layer
  return ["case", [">=", feeder, 0],
    ["to-color", ["at", ["%", feeder, FEEDER_SLOTS], ["literal", tk.feeders]]],
    ["to-color", fallback]] as ExpressionSpecification;
}

/** The camera of a map in plan (straight from above, north up) or tilted in 3D. */
export function cameraOf(tilt: MapTilt): { pitch: number; bearing: number } {
  return tilt === "tilt" ? { pitch: 50, bearing: -18 } : { pitch: 0, bearing: 0 };
}

/**
 * The houses' height on a map: in plan they lie flat on their footprints, as a network plan draws
 * them, so the network reads over them and no house shows its walls at the edge of the view; tilted,
 * they stand by their floors. `raised` is a screen's own height for a standing house (the request
 * raises the house it answers for).
 */
export function houseHeight(tilt: MapTilt, raised: ExpressionSpecification = ["get", "height"]): ExpressionSpecification | number {
  return tilt === "tilt" ? raised : 0;
}

/** The point `share` of the way along a line, by its length (flat at a neighbourhood's scale). */
export function along(coords: number[][], share: number): number[] | null {
  if (!coords.length) return null;
  if (coords.length === 1) return coords[0];
  const seg = coords.slice(1).map((p, i) => Math.hypot(p[0] - coords[i][0], p[1] - coords[i][1]));
  const total = seg.reduce((a, b) => a + b, 0);
  if (!(total > 0)) return coords[0];
  let left = total * Math.max(0, Math.min(1, share));
  for (let i = 0; i < seg.length; i++) {
    if (left <= seg[i] || i === seg.length - 1) {
      const k = seg[i] > 0 ? Math.min(1, left / seg[i]) : 0;
      return [coords[i][0] + (coords[i + 1][0] - coords[i][0]) * k, coords[i][1] + (coords[i + 1][1] - coords[i][1]) * k];
    }
    left -= seg[i];
  }
  return coords[coords.length - 1];
}

/**
 * Each feeder's tag where it leaves the substation: near the end of its first cable, the one every
 * customer of the feeder lies beyond (the cable with the most downstream), so the tags stand apart
 * from one another and from the substation's mark.
 */
export function feederHeads(features: any[], tag: (n: number) => string): any[] {
  const head = new Map<number, any>();
  for (const ft of features) {
    const p = ft?.properties ?? {};
    if (p.layer !== "cable" || ft.geometry?.type !== "LineString") continue;
    const f = feederSlot(p.feeder) === null ? null : Number(p.feeder);
    if (f === null) continue;
    const best = head.get(f);
    if (!best || Number(p.downstream ?? 0) > Number(best.properties.downstream ?? 0)) head.set(f, ft);
  }
  const out: any[] = [];
  for (const [f, ft] of [...head.entries()].sort((a, b) => a[0] - b[0])) {
    const at = along(ft.geometry.coordinates, 0.85);
    if (at) out.push({ type: "Feature", geometry: { type: "Point", coordinates: at }, properties: { feeder: f, tag: tag(f + 1) } });
  }
  return out;
}

/** The fonts the background offers for words on the map, or null where it has none to offer (no
 *  background, or one without glyphs): the map then writes no names, and the key and the tree do. */
export function mapFonts(map: MLMap): { regular: string[]; bold: string[] } | null {
  const style = map.getStyle();
  if (!style?.glyphs) return null;
  const seen = new Set<string>();
  for (const layer of style.layers ?? []) {
    const font = (layer as any).layout?.["text-font"];
    if (Array.isArray(font) && typeof font[0] === "string") seen.add(font[0]);
  }
  const all = [...seen];
  const regular = all.find((f) => /regular/i.test(f)) ?? all[0];
  if (!regular) return null;
  return { regular: [regular], bold: [all.find((f) => /bold/i.test(f)) ?? regular] };
}

/**
 * OpenFreeMap's positron (the day background) in the colours of a city plan, as network tools draw
 * their street maps: blocks in tan, parks and woods in a quiet green, water in blue, roads in white
 * with a warm edge. Only the layers it knows by name are touched, so another style is left as it is.
 */
export function streetLook(map: MLMap, tk: Tokens): void {
  const paint = (id: string, prop: string, value: string) => {
    if (map.getLayer(id)) map.setPaintProperty(id, prop as any, value);
  };
  paint("background", "background-color", tk.map.land);
  paint("landuse_residential", "fill-color", tk.map.block);
  // positron lets the blocks go from zoom 16; a network is read nearer than that
  if (map.getLayer("landuse_residential")) map.setLayerZoomRange("landuse_residential", 0, 24);
  paint("park", "fill-color", tk.map.park);
  paint("landcover_wood", "fill-color", tk.map.wood);
  paint("water", "fill-color", tk.map.water);
  paint("waterway", "line-color", tk.map.water);
  for (const id of ["highway_path", "highway_minor", "highway_major_inner", "highway_motorway_inner", "highway_motorway_bridge_inner"]) {
    paint(id, "line-color", tk.map.road);
  }
  for (const id of ["highway_major_casing", "highway_motorway_casing", "highway_motorway_bridge_casing", "tunnel_motorway_casing"]) {
    paint(id, "line-color", tk.map.roadEdge);
  }
}

/**
 * The network's marks over its cables: each cabinet and joint as a dot in its feeder's colour, ringed
 * in the page colour, with its name from near; each feeder's tag at its head, in ink; and the
 * substation named by its transformer, as the diagram names it and a network tool labels a station.
 * They go on top of what the screen drew; a source already there takes the new data.
 */
export function addNetworkMarks(map: MLMap, features: any[], tk: Tokens, opts: { prefix: string; tag: (n: number) => string }): void {
  const fc = (fs: any[]) => ({ type: "FeatureCollection", features: fs });
  const put = (id: string, data: any) => {
    const source = map.getSource(id) as GeoJSONSource | undefined;
    if (source) source.setData(data as any);
    else map.addSource(id, { type: "geojson", data } as any);
  };
  const p = opts.prefix;
  put(`${p}nodes`, fc(features.filter((f) => f?.geometry && (f.properties?.layer === "cabinet" || f.properties?.layer === "junction"))));
  put(`${p}tags`, fc(feederHeads(features, opts.tag)));
  put(`${p}station`, fc(features.filter((f) => f?.geometry && f.properties?.layer === "substation")));
  if (!map.getLayer(`${p}nodes`)) {
    map.addLayer({
      id: `${p}nodes`, type: "circle", source: `${p}nodes`,
      paint: {
        "circle-radius": ["interpolate", ["linear"], ["zoom"], 14, 2, 16, 3.5, 18, 6.5],
        "circle-color": feederExpression(tk, tk.text2),
        "circle-stroke-width": ["interpolate", ["linear"], ["zoom"], 14, 1, 18, 2],
        "circle-stroke-color": tk.surface,
      },
    });
  }
  const fonts = mapFonts(map);
  if (!fonts) return;
  if (!map.getLayer(`${p}node-names`)) {
    map.addLayer({
      id: `${p}node-names`, type: "symbol", source: `${p}nodes`, minzoom: 16.8,
      layout: {
        "text-field": ["coalesce", ["get", "name"], ""], "text-font": fonts.regular, "text-size": 11,
        "text-anchor": "left", "text-offset": [0.9, 0], "text-optional": true, "text-max-width": 14,
      },
      paint: { "text-color": tk.text2, "text-halo-color": tk.surface, "text-halo-width": 1.6 },
    });
  }
  if (!map.getLayer(`${p}tags`)) {
    map.addLayer({
      id: `${p}tags`, type: "symbol", source: `${p}tags`, minzoom: 14,
      // beside the cable where there is room, on any side: tags that crowd round the substation
      // find a place each
      layout: {
        "text-field": ["get", "tag"], "text-font": fonts.bold, "text-size": 12.5, "text-padding": 1,
        "text-variable-anchor": ["left", "right", "top", "bottom", "top-left", "bottom-right"], "text-radial-offset": 0.5,
      },
      paint: { "text-color": tk.text, "text-halo-color": tk.surface, "text-halo-width": 2 },
    });
  }
  if (!map.getLayer(`${p}station-name`)) {
    // added last, so it is placed first: the feeders' tags round the substation find room around it
    map.addLayer({
      id: `${p}station-name`, type: "symbol", source: `${p}station`, minzoom: 14,
      layout: {
        "text-field": ["coalesce", ["get", "trafo_type"], ""], "text-font": fonts.bold, "text-size": 12, "text-padding": 2,
        "text-variable-anchor": ["right", "left", "bottom", "top"], "text-radial-offset": 1.3,
      },
      paint: { "text-color": tk.text, "text-halo-color": tk.surface, "text-halo-width": 2 },
    });
  }
}
