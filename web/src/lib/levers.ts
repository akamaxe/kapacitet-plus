/**
 * What a setting gives without building anything (V6 of the review of 8-12-2026): a requirement on
 * the inverters' power factor, admitting brief overloads of the transformer, and timers that spread
 * the night charging. Each row is read from a published result: the sensitivity study
 * (results/tornado.json, one adoption order) for the solar rows and the consumption study
 * (results/consumption.json, the median over the orders) for the chargers. Pure, so its arithmetic is
 * tested without a screen; the sign is the data's, a setting that takes capacity away included.
 */

export type LeverKey = "pv_pf" | "overload" | "night_spread" | "night_start";

export interface Lever {
  key: LeverKey;
  /** the case's own level as the sensitivity study names it ("cos φ 0.95"); the chargers' rows have none */
  level: string | null;
  unit: "kw" | "chargers";
  /** without the setting, and with it */
  base: number;
  value: number;
  /** the change in % of `base`; null where the base is zero */
  pct: number | null;
  /** the end of the MV band whose hourly study binds, without the setting and with it (solar rows) */
  baseEnd: number | null;
  end: number | null;
}

interface TornadoRow {
  key: string;
  level: string;
  timeseries_kw: number | null;
  binding_mv_pu?: number | null;
}

export interface TornadoDoc {
  order: number;
  base: { timeseries_kw: number; binding_mv_pu?: number | null };
  cases: TornadoRow[];
}

interface Scenario {
  key: string;
  adopters: { median: number };
}

export interface ChargingDoc {
  ev_charging?: { scenarios: Scenario[] } | null;
}

const pct = (base: number, value: number): number | null => (base > 0 ? (value / base - 1) * 100 : null);

/**
 * A sensitivity case's level in the reader's language: the engine names it in English ("10 h/yr, up
 * to 120 %", "cos φ 0.95"), so the words are swapped for the dictionary's and, given `f`, a decimal
 * point for the language's own.
 */
export function tornadoLevel(t: (k: string) => string, level: string,
                             f?: (v: number | null | undefined, d?: number) => string): string {
  let s = level.replace("(no load)", t("tor.noLoad")).replace("(the year's)", t("tor.theYears"))
    .replace("h/yr, up to", t("tor.hoursUpTo"));
  if (f) {
    const dec = f(1.5, 1).replace(/[^.,]/g, "") || ".";
    s = s.replace(/(\d)\.(\d)/g, `$1${dec}$2`);
  }
  return s;
}

/** The rows, solar first; empty where neither result is published. */
export function levers(tornado: TornadoDoc | null | undefined, consumption: ChargingDoc | null | undefined): Lever[] {
  const out: Lever[] = [];
  if (tornado?.base && Number.isFinite(tornado.base.timeseries_kw)) {
    const base = tornado.base.timeseries_kw;
    for (const key of ["pv_pf", "overload"] as const) {
      for (const c of tornado.cases ?? []) {
        if (c.key !== key || c.timeseries_kw == null) continue;
        out.push({
          key, level: c.level, unit: "kw", base, value: c.timeseries_kw, pct: pct(base, c.timeseries_kw),
          baseEnd: tornado.base.binding_mv_pu ?? null, end: c.binding_mv_pu ?? null,
        });
      }
    }
  }
  const scen = consumption?.ev_charging?.scenarios ?? [];
  const arrival = scen.find((s) => s.key === "on_arrival");
  if (arrival) {
    // against charging on arrival, which is what the cars do with no timer at all
    for (const key of ["night_spread", "night_start"] as const) {
      const s = scen.find((x) => x.key === key);
      if (!s) continue;
      const base = arrival.adopters.median;
      out.push({
        key, level: null, unit: "chargers", base, value: s.adopters.median, pct: pct(base, s.adopters.median),
        baseEnd: null, end: null,
      });
    }
  }
  return out;
}
