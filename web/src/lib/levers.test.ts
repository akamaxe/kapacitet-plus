import { describe, expect, it } from "vitest";
import { levers, tornadoLevel, type TornadoDoc } from "./levers";
import { fmtFor } from "./format";

const tornado: TornadoDoc = {
  order: 2,
  base: { timeseries_kw: 500, binding_mv_pu: 1.06 },
  cases: [
    { key: "mv_voltage", level: "0.98 pu", timeseries_kw: 540, binding_mv_pu: 0.98 },
    { key: "pv_pf", level: "cos φ 0.95", timeseries_kw: 490, binding_mv_pu: 0.98 },
    { key: "pv_pf", level: "cos φ 0.90", timeseries_kw: 450, binding_mv_pu: 0.98 },
    { key: "overload", level: "10 h/yr, up to 120 %", timeseries_kw: 500, binding_mv_pu: 1.06 },
  ],
};
const consumption = {
  ev_charging: {
    scenarios: [
      { key: "static_convention", adopters: { median: 2 } },
      { key: "on_arrival", adopters: { median: 20 } },
      { key: "night_start", adopters: { median: 32 } },
      { key: "night_spread", adopters: { median: 82.5 } },
    ],
  },
};

describe("levers", () => {
  it("reads each setting's row from its result, with the data's own sign", () => {
    const rows = levers(tornado, consumption);
    expect(rows.map((r) => r.key)).toEqual(["pv_pf", "pv_pf", "overload", "night_spread", "night_start"]);
    const pf = rows[0];
    expect(pf).toMatchObject({ level: "cos φ 0.95", unit: "kw", base: 500, value: 490, baseEnd: 1.06, end: 0.98 });
    expect(pf.pct).toBeCloseTo(-2, 10);          // a setting that takes capacity away says so
    expect(rows[2].pct).toBe(0);
  });

  it("sets the timers against charging on arrival", () => {
    const night = levers(null, consumption).find((r) => r.key === "night_spread")!;
    expect(night).toMatchObject({ unit: "chargers", base: 20, value: 82.5, end: null });
    expect(night.pct).toBeCloseTo(312.5, 10);
  });

  it("leaves out what is not published, and a case the sensitivity study did not reach", () => {
    expect(levers(undefined, undefined)).toEqual([]);
    const partial = { ...tornado, cases: [{ key: "pv_pf", level: "cos φ 0.95", timeseries_kw: null }] };
    expect(levers(partial, { ev_charging: { scenarios: [{ key: "night_spread", adopters: { median: 9 } }] } })).toEqual([]);
  });

  it("says a sensitivity level in the reader's language, decimal point included", () => {
    const sv: Record<string, string> = { "tor.hoursUpTo": "h/år, upp till", "tor.noLoad": "(ingen last)", "tor.theYears": "(årets)" };
    const t = (k: string) => sv[k] ?? k;
    expect(tornadoLevel(t, "10 h/yr, up to 120 %", fmtFor("sv"))).toBe("10 h/år, upp till 120 %");
    expect(tornadoLevel(t, "cos φ 0.95", fmtFor("sv"))).toBe("cos φ 0,95");
    expect(tornadoLevel(t, "cos φ 0.95", fmtFor("en"))).toBe("cos φ 0.95");
    expect(tornadoLevel(t, "×0 (no load)")).toBe("×0 (ingen last)");
  });

  it("gives no change in % where the base is zero", () => {
    const rows = levers(null, { ev_charging: { scenarios: [
      { key: "on_arrival", adopters: { median: 0 } }, { key: "night_spread", adopters: { median: 4 } }] } });
    expect(rows[0].pct).toBeNull();
  });
});
