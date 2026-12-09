/**
 * What the screens conclude from the open project's results, as pure functions: a verdict, the
 * limit that binds, which words a note takes, where a curve's labels go.
 *
 * The screens were written for the reference network, where the transformer binds and the
 * envelopes add capacity. On a network where every house fits they said "Fail" next to 0 h, named
 * a transformer that limits nothing, called the grid full and piled every label on one point
 * (H11 of the technical review of 14-11-2026). Each conclusion is now drawn from the figures it
 * stands beside, and tested here on both kinds of network.
 */

/** showcase.verification, as far as these conclusions read it. */
export interface Verification {
  uncontrolled_violation_hours: number;
  uncontrolled_overvoltage_hours?: number;
  uncontrolled_trafo_overload_hours?: number;
  uncontrolled_line_overload_hours?: number;
  uncontrolled_max_voltage_pu: number;
  uncontrolled_max_trafo_loading_pct?: number;
}

export interface Sentence {
  key: string;
  vars: { h?: number; v?: number; load?: number };
}

/** "Pass" when the same houses without control break no limit in any hour: 0 h is not a failure. */
export function uncontrolledPasses(v: Verification): boolean {
  return v.uncontrolled_violation_hours === 0;
}

/**
 * The limit the same houses break without control: the one broken in the most hours (the
 * transformer, a cable or the voltage), or, when none is, that nothing binds and how close the
 * network comes. Results older than the breakdown by limit keep a sentence that names none.
 */
export function bindingLimit(v: Verification): Sentence {
  if (!v.uncontrolled_violation_hours) {
    return v.uncontrolled_max_trafo_loading_pct == null
      ? { key: "cmp.binding.noneV", vars: { v: v.uncontrolled_max_voltage_pu } }
      : { key: "cmp.binding.none", vars: { v: v.uncontrolled_max_voltage_pu, load: v.uncontrolled_max_trafo_loading_pct } };
  }
  const hours: [string, number][] = [
    ["trafo", v.uncontrolled_trafo_overload_hours ?? 0],
    ["line", v.uncontrolled_line_overload_hours ?? 0],
    ["voltage", v.uncontrolled_overvoltage_hours ?? 0],
  ];
  const [which, h] = hours.reduce((best, x) => (x[1] > best[1] ? x : best));
  if (h <= 0) return { key: "cmp.binding.some", vars: { h: v.uncontrolled_violation_hours, v: v.uncontrolled_max_voltage_pu } };
  return { key: `cmp.binding.${which}`, vars: { h, v: v.uncontrolled_max_voltage_pu } };
}

/**
 * The note under the static baseline of a request: the grid is "full for that method" only when
 * the static study does not connect every house.
 */
export function staticNoteKey(firm: number, customers: number | null | undefined): string {
  return customers != null && firm >= customers ? "req.base.staticNoteAll" : "req.base.staticNote";
}

/** The hours a request would be held back in, per kind of device, in one weather year of its answer. */
export const LIMITED_HOURS = ["hours_limited", "ev_hours_limited", "hp_hours_limited"] as const;

export interface HourlyVerdict {
  /** the hourly study connects it firm: no hour of any weather year breaks a limit with all it asks for */
  fits: boolean;
  /** the hours a limit would be exceeded in, summed over the weather years and the devices */
  hours: number;
  /** how many weather years the answer ran */
  years: number;
  /** the weather year with the most of those hours, and how many; null when there are none */
  worst: { year: number; hours: number } | null;
}

/**
 * Where the envelopes are off, the second verdict on a request is the hourly study's: every weather
 * year run with everything the request asks for, firm only if no hour of any of them breaks a limit.
 * It is the rule the queue applies when it approves on that basis (engine/queue.py, decision
 * "hourly"), so the button it enables is one the queue will not refuse for that reason.
 */
export function hourlyVerdict(perYear: Record<string, unknown>[] | null | undefined): HourlyVerdict {
  const rows = perYear ?? [];
  let hours = 0;
  let worst: { year: number; hours: number } | null = null;
  for (const e of rows) {
    const h = LIMITED_HOURS.reduce((s, k) => s + (Number(e[k]) || 0), 0);
    hours += h;
    if (h > 0 && (!worst || h > worst.hours)) worst = { year: Number(e.year), hours: h };
  }
  return { fits: rows.length > 0 && hours === 0, hours, years: rows.length, worst };
}

export type MarkPosition = "insideEndTop" | "insideStartTop";

/**
 * The vertical marks of a curve (the static, hourly and envelope medians): marks at the same
 * kilowatt share one label, and a mark close to the one before it takes the other end of the
 * line, so no label covers another. `span` is the width of the axis, in the marks' unit.
 */
export function curveMarks(marks: { x: number; name: string }[], span: number): { x: number; name: string; position: MarkPosition }[] {
  const out: { x: number; name: string; position: MarkPosition }[] = [];
  for (const m of [...marks].sort((a, b) => a.x - b.x)) {
    const last = out[out.length - 1];
    if (last && Math.abs(m.x - last.x) < 0.5) {
      last.name = `${last.name} = ${m.name}`;
      continue;
    }
    const close = !!last && Math.abs(m.x - last.x) < Math.max(span, 1) * 0.06;
    out.push({ x: m.x, name: m.name, position: close && last.position === "insideEndTop" ? "insideStartTop" : "insideEndTop" });
  }
  return out;
}

/** One adoption order's row of hosting_summary.json, as far as the gain reads it. */
export interface OrderRow {
  static: { kw_ac: number };
  timeseries: { kw_ac: number };
}

export interface Gain {
  /** the hourly study over the static one, in percent: the median order, the lowest and the highest */
  median: number;
  lo: number;
  hi: number;
  /** the orders it is measured on (those whose static study connects anything) */
  n: number;
}

/**
 * What the hourly study adds to the static one, order by order, as a range. The screens said one
 * multiplier ("×1.5"), which is the far end against the strictest static study; a DSO whose own
 * method already allows for coincidence sees less, so the figure is given with its spread and with
 * the method it is measured against (finding V1 of the review of 8-12-2026). Negative where the
 * static method admits more than the hourly record carries.
 */
export function hourlyGain(rows: OrderRow[] | null | undefined): Gain | null {
  const pct = (rows ?? [])
    .filter((r) => r?.static?.kw_ac > 0 && Number.isFinite(r?.timeseries?.kw_ac))
    .map((r) => (r.timeseries.kw_ac / r.static.kw_ac - 1) * 100)
    .sort((a, b) => a - b);
  if (!pct.length) return null;
  const mid = pct.length >> 1;
  const median = pct.length % 2 ? pct[mid] : (pct[mid - 1] + pct[mid]) / 2;
  return { median, lo: pct[0], hi: pct[pct.length - 1], n: pct.length };
}

/**
 * How the gain is said: more than the static study, less (a static method that admits houses some
 * hour does not carry), or the same in every adoption order, where the hourly study adds nothing
 * and a percentage would say so badly.
 */
export function gainKind(gain: Gain): "more" | "less" | "same" {
  const flat = Math.abs(gain.lo) < 0.05 && Math.abs(gain.hi) < 0.05;
  return flat ? "same" : gain.median >= 0 ? "more" : "less";
}

/** hosting_summary.static_definition, as far as the screens read it. */
export interface StaticDefinition {
  pv_factor?: number;
  load_rule?: string;
  max_loading_pct?: number;
  v_rise_limit_pct?: number | null;
}

/**
 * Whether the static study on show is the strict one (every system at its full rating at once, no
 * DSO criteria of its own) or a DSO's own method: the gain is said against whichever it is.
 */
export function staticIsStrict(d: StaticDefinition | null | undefined): boolean {
  if (!d) return true;
  return (d.pv_factor ?? 1) >= 1 && (d.max_loading_pct ?? 100) >= 100 && !d.v_rise_limit_pct
    && (d.load_rule ?? "min_daytime_summer") === "min_daytime_summer";
}
