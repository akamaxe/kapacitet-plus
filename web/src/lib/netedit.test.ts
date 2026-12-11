import { describe, expect, it } from "vitest";
import { addBus, addCustomer, addService, beyond, csvOf, drawingOf, emptyNet, filesOf, freshId, hangFrom, insertBus, isMediumVoltage, isServiceEnd, netOf,
  removeBus, removeCustomer, rootOf, setCell, type Net, type Table } from "./netedit";
import { layoutSld, sldInput } from "./sld";

const table = (columns: string[], rows: string[][]): Table => ({ columns, rows: rows.map((r) => Object.fromEntries(columns.map((c, i) => [c, r[i] ?? ""]))) });

/** A busbar (1), a cabinet (2) with two service points (3, 4) and a second cabinet (5) with a customer on it. */
function small(): Net {
  return netOf({
    buses: table(["bus_id", "kind", "name"], [["1", "substation", "LV busbar"], ["2", "cabinet", "K12"], ["3", "service"], ["4", "service"], ["5", "cabinet", "K14"]]),
    lines: table(["line_id", "from_bus", "to_bus", "length_m", "std_type", "parallel", "fuse_a"], [
      ["0", "1", "2", "115", "AXQJ 4x240/72", "1", "200"], ["1", "2", "3", "18", "N1XV 4x10", "1", ""],
      ["2", "2", "4", "22", "N1XV 4x10", "1", ""], ["3", "2", "5", "60", "AXQJ 4x150/41", "2", ""]]),
    transformer: table(["lv_bus", "sn_mva", "vn_hv_kv", "vn_lv_kv"], [["1", "0.4", "10", "0.4"]]),
    customers: table(["customer_id", "bus", "fuse_a", "note"], [["10", "3", "20", "villa"], ["11", "4", "20", ""], ["12", "5", "25", ""]]),
    equipment: table(["customer_id", "pv_kwp"], [["10", "8"], ["12", "5"]]),
  });
}

/** One radial tree from the transformer that reaches every bus, with every customer on a bus. */
function isTree(net: Net) {
  const gone = beyond(net, rootOf(net));
  expect(gone.buses.size).toBe(net.buses.rows.length);
  expect(gone.lines.size).toBe(net.lines.rows.length);
  expect(new Set(net.lines.rows.map((l) => l.to_bus)).size).toBe(net.lines.rows.length);     // one cable into each bus
  for (const c of net.customers.rows) expect(gone.buses.has(c.bus)).toBe(true);
  for (const t of [net.buses, net.lines, net.customers]) for (const r of t.rows) expect(Object.keys(r).sort()).toEqual([...t.columns].sort());
}

describe("the network editor's changes", () => {
  it("adds a cabinet on a new cable like the one that reaches its bus, and leaves the old network alone", () => {
    const net = small();
    const a = addBus(net, "5");
    isTree(a.net);
    expect(a.bus).toBe("6");                                               // the table counts: the next number
    expect(a.line).toBe("4");
    expect(a.net.lines.rows.at(-1)).toMatchObject({ from_bus: "5", to_bus: "6", length_m: "50", std_type: "AXQJ 4x150/41", parallel: "2", fuse_a: "" });
    expect(a.net.buses.rows.at(-1)).toMatchObject({ bus_id: "6", kind: "cabinet", name: "" });
    expect(net.buses.rows).toHaveLength(5);
    expect(() => addBus(net, "99")).toThrow();
  });

  it("adds a customer on a service cable of its own, with the fuse most customers have", () => {
    const a = addService(small(), "5");
    isTree(a.net);
    expect(a.net.buses.rows.at(-1)).toMatchObject({ bus_id: a.bus, kind: "service" });
    // a service cable like the network's service cables, not like the feeder it hangs from
    expect(a.net.lines.rows.at(-1)).toMatchObject({ to_bus: a.bus, length_m: "20", std_type: "N1XV 4x10", parallel: "1" });
    expect(a.net.customers.rows.at(-1)).toMatchObject({ customer_id: "13", bus: a.bus, fuse_a: "20", note: "" });
    expect(addCustomer(emptyNet(), "1").net.customers.rows[0]).toMatchObject({ customer_id: "C1", bus: "1", fuse_a: "16" });
  });

  it("hangs a new cable from the bus a customer's service cable leaves, not from its end", () => {
    const net = small();
    expect(isServiceEnd(net, "3")).toBe(true);
    expect(hangFrom(net, "3")).toBe("2");
    expect(isServiceEnd(net, "5")).toBe(false);                            // a cabinet, with a customer on it
    expect(hangFrom(net, "5")).toBe("5");
    // a chain of service points, each with its customer and the cable to the next: every one is a bus to build from
    const chain = addService(net, "3").net;
    expect(isServiceEnd(chain, "3")).toBe(false);
    expect(hangFrom(chain, "3")).toBe("3");
  });

  it("puts a cabinet in the middle of a cable", () => {
    const a = insertBus(small(), "0");
    isTree(a.net);
    const [first, second] = a.net.lines.rows.filter((l) => l.line_id === "0" || l.line_id === a.line);
    expect(first).toMatchObject({ from_bus: "1", to_bus: a.bus, length_m: "57.5", fuse_a: "200" });
    expect(second).toMatchObject({ from_bus: a.bus, to_bus: "2", length_m: "57.5", std_type: "AXQJ 4x240/72", fuse_a: "" });
    expect(a.net.lines.rows.map((l) => l.line_id).indexOf(a.line)).toBe(1);        // beside the cable it continues
  });

  it("removes a bus with everything beyond it, and a customer with its service point", () => {
    const net = small();
    const cut = removeBus(net, "2");
    isTree(cut);
    expect(cut.buses.rows.map((b) => b.bus_id)).toEqual(["1"]);
    expect(cut.lines.rows).toHaveLength(0);
    expect(cut.customers.rows).toHaveLength(0);
    expect(cut.other.equipment.rows).toHaveLength(0);
    expect(() => removeBus(net, "1")).toThrow();
    const one = removeCustomer(net, "10");
    isTree(one);
    expect(one.buses.rows.map((b) => b.bus_id)).toEqual(["1", "2", "4", "5"]);     // its service point went with it
    expect(one.other.equipment.rows.map((r) => r.customer_id)).toEqual(["12"]);
    const kept = removeCustomer(net, "12");                                        // on a cabinet: the cabinet stays
    expect(kept.buses.rows).toHaveLength(5);
    expect(kept.customers.rows.map((c) => c.customer_id)).toEqual(["10", "11"]);
  });

  it("changes a cell, adding a column the table did not have", () => {
    const net = small();
    const a = setCell(net, "lines", "3", "length_m", "75");
    expect(a.lines.rows[3].length_m).toBe("75");
    expect(net.lines.rows[3].length_m).toBe("60");
    const b = setCell(net, "customers", "11", "phase", "a");
    expect(b.customers.columns).toContain("phase");
    expect(b.customers.rows.map((c) => c.phase)).toEqual(["", "a", ""]);
    expect(setCell(net, "transformer", "", "sn_mva", "0.63").transformer.rows[0].sn_mva).toBe("0.63");
  });

  it("names new rows as the table names its own", () => {
    expect(freshId(["1", "2", "7"], "B")).toBe("8");
    expect(freshId(["K12", "K14"], "B")).toBe("B3");
    expect(freshId(["B3", "x"], "B")).toBe("B4");
    expect(freshId([], "C")).toBe("C1");
  });

  it("writes the files a network is imported from, every column it came with", () => {
    const net = setCell(small(), "buses", "2", "name", 'Skåp "12", norr');
    const files = filesOf(net);
    expect(Object.keys(files).sort()).toEqual(["buses", "customers", "equipment", "lines", "transformer"]);
    expect(files.customers.split("\n")[0]).toBe("customer_id,bus,fuse_a,note");
    expect(files.customers.split("\n")[1]).toBe("10,3,20,villa");
    expect(files.buses.split("\n")[2]).toBe('2,cabinet,"Skåp ""12"", norr"');
    expect(csvOf({ columns: ["a"], rows: [] })).toBe("a\n");
    expect(filesOf(removeBus(net, "2")).equipment).toBeUndefined();                 // an optional table left empty is not sent
  });

  it("draws as the single-line diagram reads a network, back to the tables' names", () => {
    const d = drawingOf(small());
    const out = layoutSld(sldInput(d.network));
    expect(out.unreached).toEqual({ buses: [], lines: [] });
    expect(out.nodes.map((n) => d.buses[n.bus]).sort()).toEqual(["1", "2", "5"]);  // the service points are no bars
    expect(out.leaves.map((l) => d.customers[l.cid]).sort()).toEqual(["10", "11", "12"]);
    expect(out.edges.map((e) => d.lines[e.line]).sort()).toEqual(["0", "3"]);
    const cable = d.network.features.find((f) => f.properties.layer === "cable" && f.properties.line === 3)!.properties;
    expect(cable).toMatchObject({ std_type: "AXQJ 4x150/41", length_m: 60, parallel: 2, fuse_a: null, feeder: 0 });
    expect(d.network.features.at(-1)!.properties.trafo_type).toBe("0.4 MVA 10/0.4 kV");
    // an empty network is its transformer and its busbar
    const none = layoutSld(sldInput(drawingOf(emptyNet()).network));
    expect(none.nodes).toHaveLength(1);
    expect(isMediumVoltage(emptyNet())).toBe(false);
    expect(isMediumVoltage(setCell(emptyNet(), "transformer", "", "vn_lv_kv", "20"))).toBe(true);
  });
});
