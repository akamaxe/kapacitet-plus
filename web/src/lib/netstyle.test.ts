import { describe, expect, it } from "vitest";
import { FEEDER_SLOTS, addNetworkMarks, along, cameraOf, feederColor, feederExpression, feederHeads, feederSlot, feederVar, houseHeight } from "./netstyle";
import { feedersOf } from "../components/FeederKey";
import type { Tokens } from "./colors";

// Every feeder in a colour of its own, as a network tool draws it: eight colours in a fixed order,
// repeated from the ninth feeder, and never told by colour alone (the tag stands at the feeder's head).

const tk = { feeders: ["#1f8fbf", "#c2378a", "#6d4bc4", "#008f86", "#a65a24", "#4c5fd0", "#d0679f", "#8c7a1a"], text2: "#3d4752" } as unknown as Tokens;
const cable = (line: number, feeder: number | null, downstream: number, coords: number[][]) =>
  ({ type: "Feature", geometry: { type: "LineString", coordinates: coords }, properties: { layer: "cable", line, feeder, downstream } });

describe("a feeder's colour", () => {
  it("is its place in a palette of eight, repeated from the ninth feeder on", () => {
    expect(FEEDER_SLOTS).toBe(8);
    expect([0, 1, 7, 8, 10].map(feederSlot)).toEqual([0, 1, 7, 0, 2]);
    expect(feederSlot("3")).toBe(3);                                   // as the data may carry it
  });

  it("is nobody's for what lies on no feeder: the busbar, the transformer, a bad value", () => {
    expect([null, undefined, "", -1, 2.5, "x"].map(feederSlot)).toEqual([null, null, null, null, null, null]);
    expect(feederVar(-1)).toBeUndefined();
    expect(feederColor(tk, null, "ink")).toBe("ink");
  });

  it("follows the theme in CSS, and reads the theme's tokens on a map", () => {
    expect(feederVar(0)).toBe("var(--feeder-1)");
    expect(feederVar(9)).toBe("var(--feeder-2)");
    expect(feederColor(tk, 10, "ink")).toBe("#6d4bc4");
  });

  it("is a colour to MapLibre, never the palette's bare string (a layer would be refused)", () => {
    const expr = feederExpression(tk, tk.text2) as any[];
    expect(expr[0]).toBe("case");
    expect(expr[2][0]).toBe("to-color");
    expect(expr[3][0]).toBe("to-color");
    expect(JSON.stringify(expr)).toContain(JSON.stringify(tk.feeders));
  });
});

describe("a feeder's tag", () => {
  it("stands near the end of its first cable, the one its whole feeder lies beyond", () => {
    const heads = feederHeads([
      cable(1, 0, 11, [[0, 0], [10, 0]]),
      cable(2, 0, 7, [[10, 0], [20, 0]]),                              // further out on the same feeder
      cable(3, 1, 18, [[0, 0], [0, 20]]),
      cable(4, null, 3, [[0, 0], [5, 5]]),                             // on no feeder: no tag
      { type: "Feature", geometry: { type: "Point", coordinates: [1, 1] }, properties: { layer: "cabinet", feeder: 0 } },
    ], (n) => `F${n}`);
    expect(heads.map((h) => h.properties)).toEqual([{ feeder: 0, tag: "F1" }, { feeder: 1, tag: "F2" }]);
    expect(heads[0].geometry.coordinates[0]).toBeCloseTo(8.5);
    expect(heads[1].geometry.coordinates[1]).toBeCloseTo(17);
  });

  it("finds its place along a line of several pieces, by length", () => {
    expect(along([[0, 0], [10, 0], [10, 10]], 0.75)).toEqual([10, 5]);
    expect(along([[3, 4]], 0.5)).toEqual([3, 4]);
    expect(along([], 0.5)).toBeNull();
  });
});

describe("the key and the camera", () => {
  it("list the feeders the cables have, in their order", () => {
    expect(feedersOf([cable(1, 2, 1, [[0, 0], [1, 1]]), cable(2, 0, 1, [[0, 0], [1, 1]]), cable(3, 2, 1, [[0, 0], [1, 1]]), cable(4, null, 1, [[0, 0], [1, 1]])])).toEqual([0, 2]);
    expect(feedersOf(undefined)).toEqual([]);
  });

  it("see the map from straight above in plan, tilted and turned in 3D", () => {
    expect(cameraOf("plan")).toEqual({ pitch: 0, bearing: 0 });
    expect(cameraOf("tilt")).toEqual({ pitch: 50, bearing: -18 });
  });

  it("lay the houses flat in plan, as a network plan draws them, and raise them in 3D", () => {
    expect(houseHeight("plan")).toBe(0);
    expect(houseHeight("tilt")).toEqual(["get", "height"]);
    const raised = ["*", ["get", "height"], 2] as any;
    expect(houseHeight("tilt", raised)).toBe(raised);
    expect(houseHeight("plan", raised)).toBe(0);
  });
});

/** Enough of a MapLibre map to see what the marks add to it. */
function fakeMap(glyphs: boolean) {
  const sources = new Map<string, any>();
  const layers: any[] = [];
  return {
    layers,
    sources,
    getSource: (id: string) => sources.get(id),
    addSource: (id: string, spec: any) => { sources.set(id, { ...spec, setData: (d: any) => { sources.get(id).data = d; } }); },
    getLayer: (id: string) => layers.find((l) => l.id === id),
    addLayer: (spec: any) => { layers.push(spec); },
    getStyle: () => (glyphs ? { glyphs: "https://example.org/{fontstack}/{range}.pbf", layers: [{ id: "road-name", layout: { "text-font": ["Noto Sans Regular"] } }] } : { layers: [] }),
  };
}

describe("the network's marks on a map", () => {
  const features = [
    cable(1, 0, 11, [[0, 0], [10, 0]]),
    { type: "Feature", geometry: { type: "Point", coordinates: [10, 0] }, properties: { layer: "cabinet", feeder: 0, name: "F1 cabinet 1" } },
    { type: "Feature", geometry: { type: "Point", coordinates: [0, 0] }, properties: { layer: "substation", trafo_type: "0.4 MVA 10/0.4 kV" } },
  ];
  const tags = (n: number) => `F${n}`;

  it("name the substation by its transformer, last, so the feeders' tags make room for it", () => {
    const map = fakeMap(true);
    addNetworkMarks(map as any, features, { ...tk, text: "#111", surface: "#fff" } as Tokens, { prefix: "t-", tag: tags });
    expect(map.sources.get("t-station").data.features.map((f: any) => f.properties.trafo_type)).toEqual(["0.4 MVA 10/0.4 kV"]);
    expect(map.layers.at(-1).id).toBe("t-station-name");
    expect(map.layers.at(-1).layout["text-field"]).toEqual(["coalesce", ["get", "trafo_type"], ""]);
    expect(map.layers.map((l) => l.id)).toEqual(["t-nodes", "t-node-names", "t-tags", "t-station-name"]);
  });

  it("write no words where the background has no glyphs to write them with: the dots stay", () => {
    const map = fakeMap(false);
    addNetworkMarks(map as any, features, tk, { prefix: "t-", tag: tags });
    expect(map.layers.map((l) => l.id)).toEqual(["t-nodes"]);
  });
});
