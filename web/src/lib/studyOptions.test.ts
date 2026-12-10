import { describe, expect, it } from "vitest";
import { studyOptions } from "./studyOptions";

// the sentence's list as it is, each item with what it was given
const t = (k: string, v?: Record<string, string | number>) => (k === "cmp.opts" ? `opts: ${v?.list}` : `${k}${v ? JSON.stringify(v) : ""}`);
const f = (x: number | null | undefined, d = 0) => (x == null ? "–" : String(Math.round(x * 10 ** d) / 10 ** d));

describe("the study's options on the capacity screen", () => {
  it("says nothing without results", () => {
    expect(studyOptions(t, f, null)).toBe("");
    expect(studyOptions(t, f, {})).toBe("");
  });

  it("says the measured margin and the fused sections, and the options only where they are on", () => {
    const base = { conductor_temperature_c: 20, pv_power_factor: 1, overload: null, fused_sections: 11,
      v_low_margin: { basis: "measured", min_pu: 0.0031, median_pu: 0.0066, max_pu: 0.0096 } };
    const s = studyOptions(t, f, base);
    expect(s).toContain("cmp.opt.margin");
    expect(s).toContain('"lo":"0.31"');
    expect(s).toContain('cmp.opt.fused{"n":"11"}');
    expect(s).not.toContain("cmp.opt.temp");
    expect(s).not.toContain("cmp.opt.pf");
    const on = studyOptions(t, f, { ...base, conductor_temperature_c: 60, pv_power_factor: 0.95,
      overload: { transformer_hours_per_year: 10, transformer_cap_pct: 120, cable_hours_per_year: 0, cable_cap_pct: 110 } });
    expect(on).toContain('cmp.opt.temp{"v":"60"}');
    expect(on).toContain('cmp.opt.pf{"v":"0.95"}');
    expect(on).toContain('cmp.opt.overload{"h":"10","cap":"120"}');
    expect(on).not.toContain("cmp.opt.lineOverload");
  });

  it("does not claim a measured margin that was fixed", () => {
    expect(studyOptions(t, f, { v_low_margin: { basis: "fixed (no 10-minute household profiles in this data folder)",
      min_pu: 0.01, median_pu: 0.01, max_pu: 0.01 } })).toBe("");
  });
});
