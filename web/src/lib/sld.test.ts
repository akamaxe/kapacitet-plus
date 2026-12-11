import { describe, expect, it } from "vitest";
import { SLD, layoutSld, shortLabel, sldInput, type SldInput, type SldLayout } from "./sld";

/** What every drawing holds, whatever the network: nothing overlaps and every cable meets its bars. */
function check(input: SldInput, out: SldLayout) {
  const node = new Map(out.nodes.map((n) => [n.bus, n]));
  // every cable runs from its upper bar to its lower one, inside the upper and at the lower's first way
  for (const e of out.edges) {
    const a = node.get(e.from)!;
    const b = node.get(e.to)!;
    expect(a.y).toBe(e.y1);
    expect(b.y).toBe(e.y2);
    expect(e.y2).toBeGreaterThan(e.y1);
    expect(e.x).toBeGreaterThanOrEqual(a.x);
    expect(e.x).toBeLessThanOrEqual(a.x2);
    expect(e.x).toBe(b.x + SLD.over);
  }
  // bars of one level stand apart
  const byLevel = new Map<number, typeof out.nodes>();
  for (const n of out.nodes) byLevel.set(n.level, [...(byLevel.get(n.level) ?? []), n]);
  for (const row of byLevel.values()) {
    const sorted = [...row].sort((p, q) => p.x - q.x);
    for (let i = 1; i < sorted.length; i++) expect(sorted[i].x).toBeGreaterThan(sorted[i - 1].x2);
  }
  // every customer once, under its own bar, and no two at one place
  expect(out.leaves.map((l) => l.cid).sort((p, q) => p - q)).toEqual(input.customers.map((c) => c.cid).sort((p, q) => p - q));
  const places = new Set<string>();
  for (const l of out.leaves) {
    const bar = node.get(l.at)!;
    expect(l.y0).toBe(bar.y);
    expect(l.x).toBeGreaterThanOrEqual(bar.x);
    expect(l.x).toBeLessThanOrEqual(bar.x2);
    const key = `${l.x}:${l.y0}`;
    expect(places.has(key)).toBe(false);
    places.add(key);
    // no cable leaves the bar where a customer hangs, and none passes through one from above
    for (const e of out.edges) {
      if (e.x === l.x) expect(e.y1 < l.y0 && e.y2 > l.y0).toBe(false);
      if (e.x === l.x && e.y1 === l.y0) throw new Error(`a cable and customer ${l.cid} share a way`);
    }
  }
  // inside the sheet
  for (const n of out.nodes) {
    expect(n.x).toBeGreaterThanOrEqual(0);
    expect(n.x2).toBeLessThanOrEqual(out.width);
  }
  for (const l of out.leaves) expect(l.y).toBeLessThan(out.height);
}

/** A network like the reference one: feeders of cabinets, each with service points, some branching. */
function suburb(seed: number): SldInput {
  let s = seed;
  const rnd = () => ((s = (s * 1103515245 + 12345) % 2147483648) / 2147483648);
  const lines: SldInput["lines"] = [];
  const customers: SldInput["customers"] = [];
  const buses: NonNullable<SldInput["buses"]> = [{ bus: 1, kind: "lv_busbar", name: "LV busbar" }];
  let bus = 1;
  let line = 0;
  let cid = 0;
  const grow = (from: number, feeder: number, depth: number) => {
    const cabinet = ++bus;
    buses.push({ bus: cabinet, kind: rnd() < 0.15 ? "junction" : "cabinet", name: `F${feeder + 1} cabinet ${cabinet}` });
    lines.push({ line: line++, from_bus: from, to_bus: cabinet, kind: "main", feeder });
    const houses = Math.floor(rnd() * 7);
    for (let i = 0; i < houses; i++) {
      const point = ++bus;
      buses.push({ bus: point, kind: "customer" });
      lines.push({ line: line++, from_bus: cabinet, to_bus: point, kind: "service", feeder });
      customers.push({ cid: cid++, bus: point });
    }
    if (depth < 5) {
      const ways = rnd() < 0.25 ? 2 : rnd() < 0.85 ? 1 : 0;
      for (let i = 0; i < ways; i++) grow(cabinet, feeder, depth + 1);
    }
  };
  const feeders = 2 + Math.floor(rnd() * 8);
  for (let f = 0; f < feeders; f++) grow(1, f, 0);
  return { lines, customers, buses, root: 1 };
}

describe("the single-line diagram's layout", () => {
  it("hangs each feeder from the busbar, its cabinets below one another and their houses beside them", () => {
    const input: SldInput = {
      root: 1,
      buses: [{ bus: 1, kind: "lv_busbar" }, { bus: 2, kind: "cabinet", name: "F1 cabinet" }, { bus: 3, kind: "cabinet" },
        { bus: 4, kind: "customer" }, { bus: 5, kind: "customer" }, { bus: 6, kind: "customer" }, { bus: 7, kind: "cabinet" }],
      lines: [
        { line: 0, from_bus: 1, to_bus: 2, kind: "main", feeder: 0 },
        { line: 1, from_bus: 2, to_bus: 3, kind: "main", feeder: 0 },
        { line: 2, from_bus: 2, to_bus: 4, kind: "service", feeder: 0 },
        { line: 3, from_bus: 2, to_bus: 5, kind: "service", feeder: 0 },
        { line: 4, from_bus: 3, to_bus: 6, kind: "service", feeder: 0 },
        { line: 5, from_bus: 1, to_bus: 7, kind: "main", feeder: 1 },
      ],
      customers: [{ cid: 10, bus: 4 }, { cid: 11, bus: 5 }, { cid: 12, bus: 6 }, { cid: 13, bus: 7 }],
    };
    const out = layoutSld(input);
    check(input, out);
    const node = new Map(out.nodes.map((n) => [n.bus, n]));
    // the service points are no bars: their customers hang from the cabinet on their own cables
    expect(out.nodes.map((n) => n.bus).sort()).toEqual([1, 2, 3, 7]);
    expect(out.leaves.find((l) => l.cid === 10)).toMatchObject({ at: 2, line: 2 });
    expect(out.leaves.find((l) => l.cid === 13)).toMatchObject({ at: 7, line: null });       // a customer on the bus itself
    // the feeder goes on straight below the cabinet's first way, and its houses hang beside it
    expect(out.edges.find((e) => e.line === 1)!.x).toBe(out.edges.find((e) => e.line === 0)!.x);
    expect(out.leaves.find((l) => l.cid === 10)!.x).toBe(out.edges.find((e) => e.line === 0)!.x + SLD.slot);
    // the second feeder stands clear of the first, and the busbar spans both
    expect(node.get(7)!.x).toBeGreaterThan(node.get(2)!.x2);
    expect(node.get(1)!.x).toBeLessThanOrEqual(node.get(2)!.x);
    expect(node.get(1)!.x2).toBeGreaterThanOrEqual(out.edges.find((e) => e.line === 5)!.x);
    expect(out.edges.filter((e) => e.head).map((e) => e.line)).toEqual([0, 5]);
    expect(out.trafo!.x).toBe((node.get(1)!.x + node.get(1)!.x2) / 2);
    expect(out.unreached).toEqual({ buses: [], lines: [] });
  });

  it("draws a chain of customers as a ladder, the last one a bus like the others", () => {
    const n = 6;
    const input: SldInput = {
      root: 1,
      buses: [{ bus: 1, kind: "lv_busbar" }, ...Array.from({ length: n }, (_, i) => ({ bus: i + 2, kind: "customer" }))],
      lines: Array.from({ length: n }, (_, i) => ({ line: i, from_bus: i + 1, to_bus: i + 2, kind: "main", feeder: 0 })),
      customers: Array.from({ length: n }, (_, i) => ({ cid: i, bus: i + 2 })),
    };
    const out = layoutSld(input);
    check(input, out);
    expect(out.nodes).toHaveLength(n + 1);
    const xs = new Set(out.edges.map((e) => e.x));
    expect(xs.size).toBe(1);                                             // one straight feeder
    expect(out.leaves.every((l) => l.line === null)).toBe(true);
    expect(Math.max(...out.nodes.map((nd) => nd.level))).toBe(n);
  });

  it("holds its rules on networks of every shape, and gives the same drawing twice", () => {
    for (let seed = 1; seed <= 40; seed++) {
      const input = suburb(seed);
      const out = layoutSld(input);
      check(input, out);
      expect(layoutSld(input)).toEqual(out);
      expect(out.unreached.buses).toEqual([]);
    }
  });

  it("finds the root where none is named, and says what a tree from it does not reach", () => {
    const input: SldInput = {
      lines: [{ line: 0, from_bus: 5, to_bus: 6 }, { line: 1, from_bus: 6, to_bus: 7 }, { line: 2, from_bus: 8, to_bus: 9 }],
      customers: [{ cid: 0, bus: 7 }, { cid: 1, bus: 9 }],
    };
    const out = layoutSld(input);
    expect(out.nodes.find((n) => n.root)!.bus).toBe(5);
    expect(out.unreached).toEqual({ buses: [8, 9], lines: [2] });
    expect(layoutSld({ lines: [], customers: [] }).nodes).toEqual([]);
  });

  it("reads the network answer of the API", () => {
    const input = sldInput({
      features: [
        { properties: { layer: "cable", line: 0, from_bus: 1, to_bus: 2, kind: "main", feeder: 0, downstream: 1 } },
        { properties: { layer: "cable", line: 1, from_bus: 2, to_bus: 3, kind: "service", feeder: 0 } },
        { properties: { layer: "house", cid: 0, bus: 3 } },
        { properties: { layer: "cabinet", bus: 2 } },
        { properties: { layer: "substation" } },
      ],
      topology: { root: 1, buses: [{ bus: 1, kind: "lv_busbar", name: "LV busbar" }, { bus: 2, kind: "cabinet", name: "F1 cabinet 12" },
        { bus: 3, kind: "customer", name: null }] },
    });
    expect(input.root).toBe(1);
    expect(input.buses!.find((b) => b.bus === 2)!.name).toBe("F1 cabinet 12");
    const out = layoutSld(input);
    expect(out.leaves).toHaveLength(1);
    expect(out.leaves[0]).toMatchObject({ cid: 0, at: 2, line: 1 });
  });

  it("labels a customer by its house number", () => {
    expect(shortLabel("Smedslättsvägen 71A")).toBe("71A");
    expect(shortLabel("Alviksvägen 104 B")).toBe("104B");
    expect(shortLabel("MV point at Bus 4")).toBe("4");
    expect(shortLabel("Storgatan")).toBeNull();
    expect(shortLabel(null)).toBeNull();
  });
});
