/**
 * The network editor's model (screens/NetworkEditor.tsx): a network as the contract's tables, and the
 * changes a planner makes to it on the single-line diagram. Pure: every change returns a new network
 * and leaves the old one as it was, so undo is a list of networks.
 *
 * A table keeps every column it came with, known to the editor or not, and every cell as the text the
 * server gave it (GET /network/tables); nothing an export said is lost on the way through. What is
 * saved is the same four files a network is imported from (`filesOf`), checked and built by the same
 * steps as any other export: the editor draws a network, it computes nothing.
 *
 * The network stays one radial tree from the transformer by construction: a bus is only ever added on
 * a new cable from a bus that is there, and a bus is removed with everything beyond it.
 */
export type Row = Record<string, string>;
export interface Table { columns: string[]; rows: Row[] }

export interface Net {
  buses: Table;
  lines: Table;
  transformer: Table;
  customers: Table;
  /** the optional tables an export came with (equipment, cable_types), passed through */
  other: Record<string, Table>;
}

export type Pick =
  | { kind: "bus"; id: string }
  | { kind: "line"; id: string }
  | { kind: "customer"; id: string }
  | { kind: "transformer" };

const REQUIRED = ["buses", "lines", "transformer", "customers"] as const;
const ELECTRICAL = ["std_type", "r_ohm_per_km", "x_ohm_per_km", "c_nf_per_km", "max_i_ka", "parallel"];

export function netOf(tables: Record<string, Table>): Net {
  for (const name of REQUIRED) if (!tables[name]) throw new Error(`no ${name} table`);
  const copy = (t: Table): Table => ({ columns: [...t.columns], rows: t.rows.map((r) => ({ ...r })) });
  const other: Record<string, Table> = {};
  for (const [name, table] of Object.entries(tables)) if (!(REQUIRED as readonly string[]).includes(name)) other[name] = copy(table);
  return { buses: copy(tables.buses), lines: copy(tables.lines), transformer: copy(tables.transformer), customers: copy(tables.customers), other };
}

/** The smallest network there is: a transformer and its busbar, to draw the rest from. */
export function emptyNet(): Net {
  return {
    buses: { columns: ["bus_id", "kind", "name", "lon", "lat"], rows: [{ bus_id: "1", kind: "substation", name: "", lon: "", lat: "" }] },
    lines: { columns: ["line_id", "from_bus", "to_bus", "length_m", "std_type", "parallel", "fuse_a"], rows: [] },
    transformer: { columns: ["lv_bus", "sn_mva", "vn_hv_kv", "vn_lv_kv", "vk_percent", "vkr_percent", "vector_group", "tap_pos"],
      rows: [{ lv_bus: "1", sn_mva: "0.4", vn_hv_kv: "10", vn_lv_kv: "0.4", vk_percent: "4", vkr_percent: "1.325", vector_group: "Dyn", tap_pos: "0" }] },
    customers: { columns: ["customer_id", "bus", "fuse_a", "phase", "footprint_m2", "annual_kwh"], rows: [] },
    other: {},
  };
}

// ------------------------------------------------------------------------------ reading
export const rootOf = (net: Net): string => net.transformer.rows[0]?.lv_bus ?? "";

/** A medium-voltage network: its transformer's secondary at 1 kV or more (importer/validate.medium_voltage). */
export function isMediumVoltage(net: Net): boolean {
  const lv = Number(net.transformer.rows[0]?.vn_lv_kv);
  return Number.isFinite(lv) && (lv >= 100 ? lv / 1000 : lv) >= 1;
}

export const busOf = (net: Net, id: string) => net.buses.rows.find((b) => b.bus_id === id);
export const lineOf = (net: Net, id: string) => net.lines.rows.find((l) => l.line_id === id);
export const customerOf = (net: Net, id: string) => net.customers.rows.find((c) => c.customer_id === id);
/** The cable that reaches a bus from the transformer's side. */
export const incoming = (net: Net, bus: string) => net.lines.rows.find((l) => l.to_bus === bus);

/** A bus with everything beyond it: the buses, the cables (the one that reaches it included) and the customers. */
export function beyond(net: Net, bus: string): { buses: Set<string>; lines: Set<string>; customers: Set<string> } {
  const buses = new Set<string>([bus]);
  const lines = new Set<string>();
  const todo = [bus];
  while (todo.length) {
    const at = todo.pop()!;
    for (const l of net.lines.rows) {
      if (l.from_bus === at && !buses.has(l.to_bus)) {
        buses.add(l.to_bus);
        lines.add(l.line_id);
        todo.push(l.to_bus);
      }
    }
  }
  const up = incoming(net, bus);
  if (up) lines.add(up.line_id);
  const customers = new Set(net.customers.rows.filter((c) => buses.has(c.bus)).map((c) => c.customer_id));
  return { buses, lines, customers };
}

/** A service point that is only the end of one customer's service cable: nothing leaves it and one
 * customer is on it. The diagram draws it as that customer on its cable, with no bar of its own. */
export function isServiceEnd(net: Net, bus: string): boolean {
  return busOf(net, bus)?.kind === "service" && !net.lines.rows.some((l) => l.from_bus === bus)
    && net.customers.rows.filter((c) => c.bus === bus).length === 1;
}

/** The bus a new cable is drawn from when `bus` is asked for: the bus itself, or the one its service
 * cable leaves where it is only a customer's service point. */
export function hangFrom(net: Net, bus: string): string {
  return isServiceEnd(net, bus) ? incoming(net, bus)?.from_bus ?? bus : bus;
}

/** An identifier no row has: the next number where the table counts, else the prefix and a number. */
export function freshId(taken: Iterable<string>, prefix: string): string {
  const ids = new Set(taken);
  const numbers = [...ids].filter((x) => /^\d+$/.test(x)).map(Number);
  if (ids.size > 0 && numbers.length === ids.size) return String(Math.max(...numbers) + 1);
  for (let n = ids.size + 1; ; n++) {
    const id = `${prefix}${n}`;
    if (!ids.has(id)) return id;
  }
}

// ------------------------------------------------------------------------------ changing
const withRows = (t: Table, rows: Row[], columns: string[] = t.columns): Table => ({ columns, rows });
const blankRow = (t: Table): Row => Object.fromEntries(t.columns.map((c) => [c, ""]));

/** The cable data a new section takes. A service cable is like the network's service cables (the kind
 * most of them are); a cable between cabinets is like the one that reaches the bus it leaves, or like
 * the first feeder where it leaves the transformer's bus. A network with no such cable has none to
 * copy, and the field is left for the planner. */
function cableLike(net: Net, bus: string, kind: "cabinet" | "service"): Row {
  const service = new Set(net.buses.rows.filter((b) => b.kind === "service").map((b) => b.bus_id));
  let like: Row | undefined;
  if (kind === "service") {
    const counts = new Map<string, { n: number; row: Row }>();
    for (const l of net.lines.rows) {
      if (!service.has(l.to_bus)) continue;
      const key = ELECTRICAL.map((c) => l[c] ?? "").join("|");
      const at = counts.get(key);
      if (at) at.n++;
      else counts.set(key, { n: 1, row: l });
    }
    like = [...counts.values()].sort((a, b) => b.n - a.n)[0]?.row;
  }
  like ??= incoming(net, bus) ?? net.lines.rows.find((l) => !service.has(l.to_bus)) ?? net.lines.rows[0];
  const out: Row = {};
  for (const c of ELECTRICAL) if (like?.[c]) out[c] = like[c];
  if (!out.parallel && net.lines.columns.includes("parallel")) out.parallel = "1";
  return out;
}

/** A new bus on a new cable from `parent`: a cabinet (50 m away) or a service point (20 m). */
export function addBus(net: Net, parent: string, kind: "cabinet" | "service" = "cabinet"): { net: Net; bus: string; line: string } {
  if (!busOf(net, parent)) throw new Error(`no bus ${parent}`);
  const bus = freshId(net.buses.rows.map((b) => b.bus_id), "B");
  const line = freshId(net.lines.rows.map((l) => l.line_id), "L");
  const busRow = { ...blankRow(net.buses), bus_id: bus, kind };
  const lineRow: Row = { ...blankRow(net.lines), ...cableLike(net, parent, kind), line_id: line, from_bus: parent, to_bus: bus,
    length_m: kind === "service" ? "20" : "50" };
  for (const c of Object.keys(lineRow)) if (!net.lines.columns.includes(c)) delete lineRow[c];
  return { net: { ...net, buses: withRows(net.buses, [...net.buses.rows, busRow]), lines: withRows(net.lines, [...net.lines.rows, lineRow]) }, bus, line };
}

/** A new customer at `bus`, with the fuse most customers have (16 A in an empty network); a
 * medium-voltage network's connection point takes a peak instead. */
export function addCustomer(net: Net, bus: string): { net: Net; customer: string } {
  if (!busOf(net, bus)) throw new Error(`no bus ${bus}`);
  const customer = freshId(net.customers.rows.map((c) => c.customer_id), "C");
  const row: Row = { ...blankRow(net.customers), customer_id: customer, bus };
  let columns = net.customers.columns;
  if (isMediumVoltage(net)) {
    if (!columns.includes("peak_kw")) columns = [...columns, "peak_kw"];
    row.peak_kw = "100";
  } else {
    if (!columns.includes("fuse_a")) columns = [...columns, "fuse_a"];
    const counts = new Map<string, number>();
    for (const c of net.customers.rows) if (c.fuse_a) counts.set(c.fuse_a, (counts.get(c.fuse_a) ?? 0) + 1);
    row.fuse_a = [...counts.entries()].sort((a, b) => b[1] - a[1])[0]?.[0] ?? "16";
  }
  return { net: { ...net, customers: withRows(net.customers, [...net.customers.rows, row], columns) }, customer };
}

/** A new customer on a service cable of its own from `parent`: the service point and the customer at it. */
export function addService(net: Net, parent: string): { net: Net; bus: string; line: string; customer: string } {
  const a = addBus(net, parent, "service");
  const b = addCustomer(a.net, a.bus);
  return { net: b.net, bus: a.bus, line: a.line, customer: b.customer };
}

/** A new cabinet in the middle of a cable: the cable ends at it, and a second one of the same kind goes
 * on to where the first went, each half as long; a fuse at the cable's head stays at its head. */
export function insertBus(net: Net, lineId: string): { net: Net; bus: string; line: string } {
  const old = lineOf(net, lineId);
  if (!old) throw new Error(`no line ${lineId}`);
  const bus = freshId(net.buses.rows.map((b) => b.bus_id), "B");
  const line = freshId(net.lines.rows.map((l) => l.line_id), "L");
  const length = Number(old.length_m);
  const half = Number.isFinite(length) && length > 0 ? String(Math.round((length / 2) * 1000) / 1000) : old.length_m;
  const first = { ...old, to_bus: bus, length_m: half };
  const second = { ...old, line_id: line, from_bus: bus, length_m: half };
  if ("fuse_a" in second) second.fuse_a = "";
  const rows = net.lines.rows.flatMap((l) => (l.line_id === lineId ? [first, second] : [l]));
  return { net: { ...net, buses: withRows(net.buses, [...net.buses.rows, { ...blankRow(net.buses), bus_id: bus, kind: "cabinet" }]),
    lines: withRows(net.lines, rows) }, bus, line };
}

/** Without a bus and everything beyond it. The transformer's own bus stays. */
export function removeBus(net: Net, bus: string): Net {
  if (bus === rootOf(net)) throw new Error("the transformer's bus cannot be removed");
  const gone = beyond(net, bus);
  const other: Record<string, Table> = {};
  for (const [name, t] of Object.entries(net.other)) {
    other[name] = name === "equipment" ? withRows(t, t.rows.filter((r) => !gone.customers.has(r.customer_id))) : t;
  }
  return {
    ...net,
    buses: withRows(net.buses, net.buses.rows.filter((b) => !gone.buses.has(b.bus_id))),
    lines: withRows(net.lines, net.lines.rows.filter((l) => !gone.lines.has(l.line_id))),
    customers: withRows(net.customers, net.customers.rows.filter((c) => !gone.customers.has(c.customer_id))),
    other,
  };
}

/** Without a customer; its service point goes with it where it was that point's only customer and
 * nothing lies beyond. */
export function removeCustomer(net: Net, id: string): Net {
  const c = customerOf(net, id);
  if (!c) return net;
  const bus = busOf(net, c.bus);
  const alone = !net.customers.rows.some((x) => x.bus === c.bus && x.customer_id !== id) && !net.lines.rows.some((l) => l.from_bus === c.bus);
  if (bus?.kind === "service" && alone && c.bus !== rootOf(net)) return removeBus(net, c.bus);
  const other: Record<string, Table> = {};
  for (const [name, t] of Object.entries(net.other)) other[name] = name === "equipment" ? withRows(t, t.rows.filter((r) => r.customer_id !== id)) : t;
  return { ...net, customers: withRows(net.customers, net.customers.rows.filter((x) => x.customer_id !== id)), other };
}

const KEYS = { buses: "bus_id", lines: "line_id", customers: "customer_id" } as const;

/** One cell changed; a column the table did not have is added to it. */
export function setCell(net: Net, table: "buses" | "lines" | "customers" | "transformer", id: string, column: string, value: string): Net {
  const t = net[table];
  const columns = t.columns.includes(column) ? t.columns : [...t.columns, column];
  const rows = t.rows.map((r, i) => {
    const mine = table === "transformer" ? i === 0 : r[KEYS[table]] === id;
    return mine ? { ...r, [column]: value } : columns === t.columns ? r : { ...r, [column]: r[column] ?? "" };
  });
  return { ...net, [table]: { columns, rows } };
}

// ------------------------------------------------------------------------------ writing
function cell(value: string): string {
  return /[",\n\r]/.test(value) ? `"${value.replace(/"/g, '""')}"` : value;
}

export function csvOf(t: Table): string {
  return [t.columns.map(cell).join(","), ...t.rows.map((r) => t.columns.map((c) => cell(r[c] ?? "")).join(","))].join("\n") + "\n";
}

/** The network as the files it is checked and built from: the contract's four, and the optional ones
 * it came with while they still have rows. */
export function filesOf(net: Net): Record<string, string> {
  const out: Record<string, string> = { buses: csvOf(net.buses), lines: csvOf(net.lines), transformer: csvOf(net.transformer), customers: csvOf(net.customers) };
  for (const [name, t] of Object.entries(net.other)) if (t.rows.length) out[name] = csvOf(t);
  return out;
}

// ------------------------------------------------------------------------------ drawing
const DRAWN_KIND: Record<string, string> = { substation: "lv_busbar", cabinet: "cabinet", service: "customer" };

export interface Drawing {
  /** the network as the single-line diagram reads it: the shape of the API's /network answer */
  network: { features: { properties: Record<string, unknown> }[]; topology: { root: number | null; buses: { bus: number; kind: string; name: string | null }[] } };
  /** the diagram's numbers, back to the tables' identifiers */
  buses: string[];
  lines: string[];
  customers: string[];
}

/** The network for components/Diagram.tsx: every bus, cable and customer under a number of its own
 * (its row), since the diagram counts and the tables name. */
export function drawingOf(net: Net): Drawing {
  const buses = net.buses.rows.map((b) => b.bus_id);
  const lines = net.lines.rows.map((l) => l.line_id);
  const customers = net.customers.rows.map((c) => c.customer_id);
  const busNo = new Map(buses.map((id, i) => [id, i]));
  const root = rootOf(net);
  // each cable's feeder: the way of the transformer's bus it hangs from, in the order of the file
  const feeder = new Map<string, number>();
  let next = 0;
  const walk = (bus: string, f: number | null) => {
    for (const l of net.lines.rows) {
      if (l.from_bus !== bus || feeder.has(l.line_id)) continue;
      const mine = f ?? next++;
      feeder.set(l.line_id, mine);
      walk(l.to_bus, mine);
    }
  };
  walk(root, null);
  const num = (v: string | undefined) => (v !== undefined && v !== "" && Number.isFinite(Number(v)) ? Number(v) : null);
  const kindOf = new Map(net.buses.rows.map((b) => [b.bus_id, b.kind]));
  const features: Drawing["network"]["features"] = [];
  net.lines.rows.forEach((l, i) => {
    features.push({ properties: { layer: "cable", line: i, from_bus: busNo.get(l.from_bus) ?? -1, to_bus: busNo.get(l.to_bus) ?? -1,
      kind: kindOf.get(l.to_bus) === "service" ? "service" : "main", feeder: feeder.get(l.line_id) ?? 0,
      std_type: l.std_type ?? "", length_m: num(l.length_m) ?? 0, parallel: num(l.parallel) ?? 1, fuse_a: num(l.fuse_a) } });
  });
  net.customers.rows.forEach((c, i) => {
    features.push({ properties: { layer: "house", cid: i, bus: busNo.get(c.bus) ?? -1, label: c.customer_id } });
  });
  const tr = net.transformer.rows[0] ?? {};
  features.push({ properties: { layer: "substation", trafo_type: tr.sn_mva ? `${tr.sn_mva} MVA ${tr.vn_hv_kv ?? ""}/${tr.vn_lv_kv ?? ""} kV` : "" } });
  return {
    network: { features, topology: { root: busNo.get(root) ?? null,
      buses: net.buses.rows.map((b, i) => ({ bus: i, kind: DRAWN_KIND[b.kind] ?? "cabinet", name: b.name || null })) } },
    buses, lines, customers,
  };
}
