/**
 * The DSO's options a study was computed with, as one sentence for the capacity screen's basis line
 * (hourly.json's `limits`, written by engine/hourly.py). The measured margin under the lower voltage
 * limit and the sections held to their fuse are said whenever they are there; the options a DSO
 * switches on (a conductor temperature, a power factor of the inverters, brief overloads) only when
 * they are on. Every value comes from the results.
 */
type T = (k: string, v?: Record<string, string | number>) => string;
type F = (x: number | null | undefined, d?: number) => string;

export interface StudyLimits {
  conductor_temperature_c?: number;
  pv_power_factor?: number;
  overload?: { transformer_hours_per_year: number; transformer_cap_pct: number; cable_hours_per_year: number;
    cable_cap_pct: number } | null;
  fused_sections?: number;
  v_low_margin?: { basis: string; min_pu: number; median_pu: number; max_pu: number };
}

export function studyOptions(t: T, f: F, limits: StudyLimits | null | undefined): string {
  if (!limits) return "";
  const parts: string[] = [];
  const m = limits.v_low_margin;
  if (m?.basis === "measured") parts.push(t("cmp.opt.margin", { lo: f(100 * m.min_pu, 2), hi: f(100 * m.max_pu, 2) }));
  if (limits.fused_sections) parts.push(t("cmp.opt.fused", { n: f(limits.fused_sections) }));
  if (limits.conductor_temperature_c != null && Math.abs(limits.conductor_temperature_c - 20) > 1e-9) {
    parts.push(t("cmp.opt.temp", { v: f(limits.conductor_temperature_c) }));
  }
  if (limits.pv_power_factor != null && limits.pv_power_factor < 1) parts.push(t("cmp.opt.pf", { v: f(limits.pv_power_factor, 2) }));
  const o = limits.overload;
  if (o?.transformer_hours_per_year) parts.push(t("cmp.opt.overload", { h: f(o.transformer_hours_per_year), cap: f(o.transformer_cap_pct) }));
  if (o?.cable_hours_per_year) parts.push(t("cmp.opt.lineOverload", { h: f(o.cable_hours_per_year), cap: f(o.cable_cap_pct) }));
  return parts.length ? t("cmp.opts", { list: parts.join("; ") }) : "";
}
