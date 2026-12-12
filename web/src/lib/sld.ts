/**
 * The single-line diagram of a radial network, laid out by rule. Pure: the same network gives the
 * same drawing, so nothing about it is stored.
 *
 * The drawing is the one a planner knows from a substation's diagram. The low-voltage busbar is a bar
 * along the top with the transformer above it; each feeder hangs from it. Every bus with something
 * beyond it is a bar of its own, as a cable cabinet is a busbar with its outgoing ways: the cable from
 * the substation's side lands on its left end, the feeder goes on straight below that end (the way
 * with the most customers behind it), the customers of the bus hang beside it, and the branches leave
 * further right, each to a bar one level down. A service point with one customer and nothing beyond
 * it is drawn as that customer on its cable, without a bar.
 *
 * Positions are in drawing units (px at scale 1). No subtree overlaps another: each takes the width
 * of its widest level.
 */

export interface SldLine {
  line: number;
  from_bus: number;
  to_bus: number;
  kind?: string | null;
  feeder?: number | null;
  /** customers behind the section, where the network says it (it is counted here when absent) */
  downstream?: number | null;
}

export interface SldBus {
  bus: number;
  /** "lv_busbar", "cabinet", "junction", "customer" (a service point), … */
  kind?: string | null;
  name?: string | null;
}

export interface SldInput {
  lines: SldLine[];
  customers: { cid: number; bus: number }[];
  buses?: SldBus[];
  /** the bus the transformer feeds; when absent, the one bus that lines leave and none enters */
  root?: number | null;
}

/** A bus drawn as a bar from (x, y) to (x2, y); the cable from above lands at `x`. */
export interface SldNode {
  bus: number;
  x: number;
  x2: number;
  y: number;
  level: number;
  root: boolean;
  kind: string | null;
  name: string | null;
  /** the feeder it belongs to (the index of the root's way it hangs from), null for the root */
  feeder: number | null;
}

/** A cable between two bars: a vertical run at `x` from the upper bar (`y1`) to the lower (`y2`). */
export interface SldEdge {
  line: number;
  from: number;
  to: number;
  x: number;
  y1: number;
  y2: number;
  /** the first section of a feeder, leaving the root's bar */
  head: boolean;
  feeder: number | null;
}

/** A customer: its mark centred at (x, y), on a stub from its bar at `y0`. `line` is its own service
 * cable where it has one (a service point drawn without a bar), else null: it sits on the bus itself. */
export interface SldLeaf {
  cid: number;
  bus: number;
  /** the bar it hangs from */
  at: number;
  line: number | null;
  x: number;
  y: number;
  y0: number;
  feeder: number | null;
}

export interface SldLayout {
  nodes: SldNode[];
  edges: SldEdge[];
  leaves: SldLeaf[];
  /** the transformer's mark, above the root's bar: its centre line and where its two windings sit */
  trafo: { x: number; yGrid: number; yHv: number; yLv: number; yBar: number } | null;
  width: number;
  height: number;
  /** buses and lines the tree from the root does not reach (a network that is not one radial tree) */
  unreached: { buses: number[]; lines: number[] };
}

/** The drawing's measures, in px at scale 1. */
export const SLD = {
  slot: 22,       // one way across: a customer's mark with room for its number
  level: 96,      // from one bar to the next below
  stub: 24,       // from a bar to the customer hanging from it
  stubLine: 34,   // the same for a customer on a service cable of its own: a little longer
  top: 118,       // the root's bar, below the transformer's mark
  pad: 36,        // around the drawing
  over: 6,        // a bar runs this far past its first and last way
  gap: 1,         // free ways between two feeders
  leaf: 12,       // a customer's mark: a load's arrowhead, this wide and this tall
};

interface Tree {
  root: number;
  children: Map<number, SldLine[]>;
  own: Map<number, number[]>;         // bus -> the cids connected at it
  behind: Map<number, number>;        // bus -> customers at it and beyond
  kind: Map<number, string | null>;
  name: Map<number, string | null>;
}

function findRoot(input: SldInput): number | null {
  if (input.root != null) return input.root;
  const busbar = input.buses?.find((b) => b.kind === "lv_busbar" || b.kind === "busbar");
  if (busbar) return busbar.bus;
  const entered = new Set(input.lines.map((l) => l.to_bus));
  const left = [...new Set(input.lines.map((l) => l.from_bus))].filter((b) => !entered.has(b));
  if (left.length) return Math.min(...left);
  return input.customers.length ? input.customers[0].bus : null;
}

function treeOf(input: SldInput, root: number): Tree {
  const children = new Map<number, SldLine[]>();
  for (const l of input.lines) {
    if (!children.has(l.from_bus)) children.set(l.from_bus, []);
    children.get(l.from_bus)!.push(l);
  }
  const own = new Map<number, number[]>();
  for (const c of input.customers) {
    if (!own.has(c.bus)) own.set(c.bus, []);
    own.get(c.bus)!.push(c.cid);
  }
  for (const list of own.values()) list.sort((a, b) => a - b);
  const behind = new Map<number, number>();
  const seen = new Set<number>();
  // children first, without recursion: a long feeder is a deep tree
  const order: number[] = [];
  const stack = [root];
  while (stack.length) {
    const bus = stack.pop()!;
    if (seen.has(bus)) continue;
    seen.add(bus);
    order.push(bus);
    for (const l of children.get(bus) ?? []) stack.push(l.to_bus);
  }
  for (let i = order.length - 1; i >= 0; i--) {
    const bus = order[i];
    let n = own.get(bus)?.length ?? 0;
    for (const l of children.get(bus) ?? []) n += behind.get(l.to_bus) ?? 0;
    behind.set(bus, n);
  }
  const kind = new Map<number, string | null>();
  const name = new Map<number, string | null>();
  for (const b of input.buses ?? []) {
    kind.set(b.bus, b.kind ?? null);
    name.set(b.bus, b.name ?? null);
  }
  return { root, children, own, behind, kind, name };
}

/** A service point drawn as its customer alone: one customer, nothing beyond, on a bus that is one. */
function isServiceLeaf(tree: Tree, bus: number, parent: number): boolean {
  if ((tree.children.get(bus)?.length ?? 0) > 0) return false;
  if ((tree.own.get(bus)?.length ?? 0) !== 1) return false;
  const k = tree.kind.get(bus);
  if (k != null && k !== "customer" && k !== "service") return false;
  // a customer at the end of a chain of customers is one more bus of the chain, drawn as they are
  const pk = tree.kind.get(parent);
  return !(pk === "customer" || pk === "service") || parent === tree.root;
}

/** The ways out of a bus, in the order they are drawn: the feeder's own way first (the one with the
 * most customers behind it), then the branches by the same measure; the root's by feeder number. */
function ordered(tree: Tree, bus: number): SldLine[] {
  const list = [...(tree.children.get(bus) ?? [])];
  if (bus === tree.root) {
    return list.sort((a, b) => (a.feeder ?? 0) - (b.feeder ?? 0) || a.line - b.line);
  }
  return list.sort((a, b) => (tree.behind.get(b.to_bus) ?? 0) - (tree.behind.get(a.to_bus) ?? 0) || a.line - b.line);
}

export function layoutSld(input: SldInput): SldLayout {
  const empty: SldLayout = { nodes: [], edges: [], leaves: [], trafo: null, width: SLD.pad * 2, height: SLD.top + SLD.pad,
    unreached: { buses: [], lines: [] } };
  const root = findRoot(input);
  if (root == null) return empty;
  const tree = treeOf(input, root);
  const nodes: SldNode[] = [];
  const edges: SldEdge[] = [];
  const leaves: SldLeaf[] = [];
  const X = (slot: number) => SLD.pad + slot * SLD.slot;
  const Y = (level: number) => SLD.top + level * SLD.level;
  let deepest = 0;
  const reached = new Set<number>([root]);
  const drawn = new Set<number>();

  /** Places `bus` with its incoming cable at way `x0`; returns how many ways its subtree takes. */
  function place(bus: number, x0: number, level: number, feeder: number | null): number {
    deepest = Math.max(deepest, level);
    const isRoot = bus === root;
    const ways = ordered(tree, bus);
    const bars: SldLine[] = [];
    const direct: { cid: number; bus: number; line: number | null }[] = (tree.own.get(bus) ?? []).map((cid) => ({ cid, bus, line: null }));
    for (const l of ways) {
      if (reached.has(l.to_bus)) continue;                 // a second path to a bus: not a tree; left out
      reached.add(l.to_bus);
      drawn.add(l.line);
      if (isServiceLeaf(tree, l.to_bus, bus)) direct.push({ cid: tree.own.get(l.to_bus)![0], bus: l.to_bus, line: l.line });
      else bars.push(l);
    }
    let last = x0;                                         // the last way the bar reaches
    let width = 1;
    let next = x0;                                         // where the next subtree may start
    const y = Y(level);
    const hang = (from: number) => {
      direct.forEach((c, i) => {
        const x = X(from + i);
        leaves.push({ cid: c.cid, bus: c.bus, at: bus, line: c.line, x, y: y + (c.line == null ? SLD.stub : SLD.stubLine), y0: y,
          feeder: isRoot ? null : feeder });
      });
      if (direct.length) last = Math.max(last, from + direct.length - 1);
    };
    const drop = (l: SldLine, at: number, f: number | null): number => {
      const w = place(l.to_bus, at, level + 1, f);
      edges.push({ line: l.line, from: bus, to: l.to_bus, x: X(at), y1: y, y2: Y(level + 1), head: isRoot, feeder: f });
      last = Math.max(last, at);
      return w;
    };
    if (isRoot) {
      // every way of the root is a feeder, side by side with a free way between two
      bars.forEach((l, i) => {
        const f = l.feeder ?? i;
        const w = drop(l, next, f);
        next += w + SLD.gap;
      });
      hang(next);
      width = Math.max(1, next + direct.length - (bars.length && !direct.length ? SLD.gap : 0) - x0);
    } else if (bars.length === 0) {
      hang(x0);                                            // nothing beyond: the customers start under the cable
      width = Math.max(1, direct.length);
    } else {
      const w0 = drop(bars[0], x0, feeder);                // the feeder goes on straight below
      hang(x0 + 1);                                        // its customers beside it
      next = x0 + Math.max(1 + direct.length, w0);
      for (const l of bars.slice(1)) next += drop(l, next, feeder);
      width = next - x0;
    }
    nodes.push({ bus, x: X(x0) - SLD.over, x2: X(last) + SLD.over, y, level, root: isRoot, kind: tree.kind.get(bus) ?? null,
      name: tree.name.get(bus) ?? null, feeder: isRoot ? null : feeder });
    return width;
  }

  const total = place(root, 0, 0, null);
  const rootNode = nodes.find((n) => n.root)!;
  const mid = (rootNode.x + rootNode.x2) / 2;
  const lowest = leaves.reduce((m, l) => Math.max(m, l.y), Y(deepest));
  const allBuses = new Set<number>([...input.lines.flatMap((l) => [l.from_bus, l.to_bus]), ...input.customers.map((c) => c.bus)]);
  return {
    nodes: nodes.sort((a, b) => a.level - b.level || a.x - b.x),
    edges,
    leaves,
    trafo: { x: mid, yGrid: SLD.top - 92, yHv: SLD.top - 58, yLv: SLD.top - 40, yBar: SLD.top },
    width: X(Math.max(1, total) - 1) + SLD.pad + SLD.over,
    height: lowest + SLD.leaf + 30 + SLD.pad,
    unreached: {
      buses: [...allBuses].filter((b) => !reached.has(b)).sort((a, b) => a - b),
      lines: input.lines.filter((l) => !drawn.has(l.line)).map((l) => l.line).sort((a, b) => a - b),
    },
  };
}

/** The layout's input from the API's /network answer: its cables, its houses, and the buses it names
 * (`topology`, where the server gives it; cabinets and junctions from the features where not). */
export function sldInput(network: any): SldInput {
  const features: any[] = network?.features ?? [];
  const lines: SldLine[] = [];
  const customers: { cid: number; bus: number }[] = [];
  const named = new Map<number, SldBus>();
  for (const ft of features) {
    const p = ft?.properties ?? {};
    if (p.layer === "cable") {
      lines.push({ line: p.line, from_bus: p.from_bus, to_bus: p.to_bus, kind: p.kind ?? null, feeder: p.feeder ?? null,
        downstream: p.downstream ?? null });
    } else if (p.layer === "house") {
      customers.push({ cid: p.cid, bus: p.bus });
    } else if (p.layer === "cabinet" || p.layer === "junction") {
      named.set(p.bus, { bus: p.bus, kind: p.layer, name: p.name ?? null });
    }
  }
  const topo = network?.topology;
  for (const b of (topo?.buses as SldBus[] | undefined) ?? []) named.set(b.bus, { bus: b.bus, kind: b.kind ?? null, name: b.name ?? null });
  return { lines, customers, buses: [...named.values()], root: topo?.root ?? null };
}

/** A customer's mark says its house number where its address ends in one ("Smedslättsvägen 71A" is
 * "71A"); the whole address is in its card. Null where there is none to say. */
export function shortLabel(address: string | null | undefined): string | null {
  const m = /(\d+\s?[A-Za-z]?)\s*$/.exec((address ?? "").trim());
  return m ? m[1].replace(/\s/g, "") : null;
}
