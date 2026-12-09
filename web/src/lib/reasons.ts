/**
 * Why the static study approved or rejected a request, in the current language.
 *
 * The engine returns a code and a value next to its English sentence (engine/request.py
 * `_reason`), so the interface can say it in either language; an answer without a code falls
 * back to the English text.
 */
export function reasonText(
  t: (k: string, v?: Record<string, string | number>) => string,
  f: (x: number | null | undefined, d?: number) => string,
  s: { reason?: string; reason_code?: string; reason_value?: number | null } | undefined,
): string {
  if (!s?.reason_code) return s?.reason ?? "";
  const pu = s.reason_code === "over_v" || s.reason_code === "under_v";
  return t(`req.reason.${s.reason_code}`, { v: s.reason_value == null ? "" : f(s.reason_value, pu ? 3 : 0) });
}

type T = (k: string, v?: Record<string, string | number>) => string;
type F = (x: number | null | undefined, d?: number) => string;

/** The static study's own numbers at its worst-case hour: transformer, voltage, busiest cable. */
export function staticNumbers(t: T, f: F, s: any): string {
  if (!s || s.trafo_loading_pct === undefined) return "";
  return s.max_voltage_pu !== undefined
    ? t("req.staticNumbers", { trafo: f(s.trafo_loading_pct), v: f(s.max_voltage_pu, 3), line: f(s.max_line_loading_pct) })
    : t("req.staticImportNumbers", { trafo: f(s.trafo_loading_pct), v: f(s.min_voltage_pu, 3), line: f(s.max_line_loading_pct) });
}

/** One single-phase device tried on each phase (engine/request.py `_phase_check`), in one sentence. */
export function phaseText(t: T, f: F, d: any, limit: number): string {
  const rows: any[] = d.by_phase ?? [];
  const best = rows.find((r) => r.phase === d.best) ?? rows[0];
  const worst = rows.find((r) => r.phase === d.worst) ?? rows[0];
  if (!best || !worst) return "";
  const vmin = Math.min(...rows.map((r) => r.v_min_pu));
  const vmax = Math.max(...rows.map((r) => r.v_max_pu));
  return t("req.phase.detail", {
    device: t(`req.phase.dev.${d.device}`, { kw: f(d.kw, 1) }),
    best: f(best.vuf_pct, 2), bestPh: best.phase, worst: f(worst.vuf_pct, 2), worstPh: worst.phase,
    limit: f(limit, 0), vmin: f(vmin, 3), vmax: f(vmax, 3),
  });
}

/** The phase verdict's label: any phase, one named phase, or three-phase needed. */
export function phaseVerdict(t: T, d: any): { kind: "good" | "warning" | "critical"; text: string } {
  if (d.ok_all) return { kind: "good", text: t("req.phase.any") };
  if (d.ok_best) return { kind: "warning", text: t("req.phase.use", { ph: d.best }) };
  return { kind: "critical", text: t("req.phase.none") };
}

/** A house's minimum fault current against its main fuse (results/protection.json). */
export function faultText(t: T, f: F, h: any, seconds: number): string {
  return h.ok
    ? t("req.faultOk", { a: f(h.ik1_min_a), fuse: f(h.main_fuse_a), s: f(seconds) })
    : t("req.faultShort", { a: f(h.ik1_min_a), gate: f(h.gate_5s_a), fuse: f(h.main_fuse_a), s: f(seconds) });
}

/** The main fuse's verdict in one sentence (engine/request.py `fuse_verdict`). */
export function fuseText(t: T, f: F, fuse: any): string {
  const a = f(fuse.phase_current_a, 1);
  if (fuse.ok) return t("req.fuse.okDetail", { fuse: f(fuse.fuse_a), a });
  if (fuse.fuse_needed_a != null) return t("req.fuse.needDetail", { fuse: f(fuse.fuse_a), a, need: f(fuse.fuse_needed_a) });
  return t("req.fuse.beyond", { a, max: f(fuse.largest_a) });
}

/** What a request asks for, in a line: "10 kWp · 11 kW charger · heat pump". */
export function describeRequest(t: (k: string) => string, f: (v: number | null | undefined, d?: number) => string, q: any): string {
  return [
    q.fuse_a > 0 ? `${f(q.fuse_a)} A ${t("req.fuseShort")}` : null,
    q.pv_kwp > 0 ? `${f(q.pv_kwp, q.pv_kwp % 1 ? 1 : 0)} kWp${q.pv_kw_ac > 0 ? ` (${f(q.pv_kw_ac, q.pv_kw_ac % 1 ? 1 : 0)} kW)` : ""}` : null,
    q.ev_kw > 0 ? `${f(q.ev_kw, q.ev_kw % 1 ? 1 : 0)} kW ${t("req.evShort")}` : null,
    q.hp ? t("req.hpShort") : null,
    q.bat_kwh > 0 ? `${f(q.bat_kwh)} kWh ${t("req.batShort")}` : null,
  ].filter(Boolean).join(" · ");
}

/** The fields of a request as the form holds them: what is sent, and what an answer is compared with. */
export interface RequestForm {
  pv: number;
  /** the inverter's AC rating, kW; null for the panels' kWp over the DC/AC ratio */
  inverter: number | null;
  pvPhases: number;
  ev: number;
  evPhases: number;
  hp: boolean;
  bat: number;
  /** the main fuse asked for, A; null for the house's own */
  fuse: number | null;
}

/** The body of POST /requests for a form: a fuse equal to the house's own is no request for one. */
export function requestBody(form: RequestForm, cid: number, ownFuse: number, baseline: string) {
  return {
    cid,
    pv_kwp: form.pv,
    pv_kw_ac: form.pv > 0 && form.inverter ? form.inverter : 0,
    pv_phases: form.pv > 0 ? form.pvPhases : 0,
    ev_kw: form.ev,
    ev_phases: form.ev > 0 ? form.evPhases : 0,
    hp: form.hp,
    bat_kwh: form.pv > 0 ? form.bat : 0,
    fuse_a: form.fuse !== null && form.fuse !== ownFuse ? form.fuse : 0,
    baseline,
  };
}

/** Whether an answer was given to the question the form now asks (else it shows as one to ask again). */
export function sameRequest(asked: any, body: ReturnType<typeof requestBody>): boolean {
  const n = (v: unknown) => Number(v ?? 0);
  return asked.cid === body.cid && asked.baseline === body.baseline && n(asked.pv_kwp) === body.pv_kwp
    && n(asked.pv_kw_ac) === body.pv_kw_ac && n(asked.pv_phases) === body.pv_phases && n(asked.ev_kw) === body.ev_kw
    && n(asked.ev_phases) === body.ev_phases && !!asked.hp === body.hp && n(asked.bat_kwh) === body.bat_kwh
    && n(asked.fuse_a) === body.fuse_a;
}

/** What a request for another main fuse adds, set against the room at the connection point (engine fuse_upgrade). */
export function fuseUpgradeText(t: T, f: F, up: any): string {
  const base = { from: f(up.from_a), to: f(up.to_a), kva: f(Math.abs(up.added_kva), 1) };
  if (up.added_kva <= 0) return t("req.upgrade.smaller", base);
  if (up.room_hourly_kw == null) return t("req.upgrade.noStudy", base);
  const room = { ...base, kw: f(up.added_kw, 1), hourly: f(up.room_hourly_kw, 1), st: f(up.room_static_kw, 1) };
  if (up.entitlement_fits_hourly && up.entitlement_fits_static) return t("req.upgrade.fits", room);
  if (up.entitlement_fits_hourly) return t("req.upgrade.fitsHourly", room);
  return t("req.upgrade.over", room);
}

/** A reason the automatic rule gave for sending an application to a person (engine/rules.py). */
export interface RuleReason {
  code: string;
  params: Record<string, number | string>;
}

/** A reason the rule gave, in the reader's language, its figures in the reader's format. */
export function reasonLine(t: (k: string, v?: Record<string, string | number>) => string, f: (v: number | null | undefined, d?: number) => string, r: RuleReason): string {
  const params: Record<string, string | number> = {};
  for (const [k, v] of Object.entries(r.params ?? {})) {
    // hours are whole; shares read to a tenth; a queue refusal arrives as its own code
    if (typeof v === "number") params[k] = f(v, r.code === "violations" ? 0 : 1);
    else if (r.code === "queue" && k === "detail" && t(`err.${v}`) !== `err.${v}`) params[k] = t(`err.${v}`);
    else params[k] = v;
  }
  return t(`inbox.reason.${r.code}`, params);
}
