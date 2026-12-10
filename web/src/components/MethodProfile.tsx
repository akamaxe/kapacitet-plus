/**
 * The DSO's static method as a profile (GET/PUT /api/v1/method-profile, task 2.5): the solar output
 * of the summer snapshot, its household load, and the DSO's own limits. The default profile is
 * today's static study; a saved one changes the static figures at the next computation of the
 * capacity, which this says, with the command. The fields' limits come from the server's model.
 */
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { CommandLine } from "./bits";
import { Icon } from "./Icon";
import { RoleNote } from "./RoleNote";
import { toast } from "./Toast";
import { apiWrite, useApi } from "../lib/api";
import { useCan } from "../lib/auth";
import { responseRefusal } from "../lib/errors";
import { useFmt } from "../lib/format";
import { useT } from "../lib/i18n";
import { log } from "../lib/log";

type Rule = "min_daytime_summer" | "no_load" | "fixed_per_customer";
interface Profile {
  pv_factor: number;
  load_rule: Rule;
  min_load_factor: number;
  fixed_load_kw: number | null;
  v_rise_limit_pct: number | null;
  max_loading_pct: number;
  /** the DSO's options of a study, each off by default (findings P7, P8, P9 and P13 of the review of 8-12-2026) */
  conductor_temperature_c: number;
  pv_power_factor: number;
  overload_hours_per_year: number;
  overload_cap_pct: number;
  line_overload_hours_per_year: number;
  line_overload_cap_pct: number;
  resolution_margin: "measured" | "fixed";
  /** its static method for consumption (V3): the model's peak hour, or Velander with its constants */
  consumption_rule: "hourly_peak" | "velander";
  velander_k1: number | null;
  velander_k2: number | null;
  ev_coincidence: number;
  base_load_floor_kw: number;
  source: string;
}
interface Doc {
  profile: Profile | null;
  default: Profile;
  in_use: Record<string, number | string>;
  velander_published?: { ej_elvarme: [number, number]; elvarme: [number, number] };
}
const RULES: Rule[] = ["min_daytime_summer", "no_load", "fixed_per_customer"];

export function MethodProfile({ onRun }: {
  /** where the figures can be computed again at once: offered after a save in place of the command */
  onRun?: () => void;
} = {}) {
  const t = useT();
  const f = useFmt();
  const qc = useQueryClient();
  const can = useCan("method_profile");
  const doc = useApi<Doc>("/method-profile");
  const [form, setForm] = useState<Profile | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (doc.data && !form) setForm(doc.data.profile ?? doc.data.default);
  }, [doc.data, form]);
  if (!doc.data || !form) return null;
  const set = <K extends keyof Profile>(k: K, v: Profile[K]) => setForm({ ...form, [k]: v });
  const num = (v: string) => (v.trim() === "" ? null : Number(v.replace(",", ".")));

  const save = async () => {
    setBusy(true);
    try {
      const r = await apiWrite("/method-profile", form, "PUT");
      if (!r.ok) return toast.error(await responseRefusal(t, r));
      const out = await r.json();
      setSaved(out.command);
      log.ok(t("mp.saved"));
      await qc.invalidateQueries({ queryKey: ["/method-profile"] });
    } catch {
      toast.error(t("ui.offline"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="block stack method-profile" aria-labelledby="mp-title">
      <div className="block-head"><h3 id="mp-title">{t("mp.title")}</h3></div>
      <p className="caption">{t("mp.lead")}</p>
      <div className="mp-grid">
        <label>
          <span>{t("mp.pv")}</span>
          <input type="number" step="0.05" min={0.1} max={1.5} value={form.pv_factor} disabled={!can.ok}
            onChange={(e) => set("pv_factor", Number(e.currentTarget.value))} />
        </label>
        <label>
          <span>{t("mp.rule")}</span>
          <select value={form.load_rule} disabled={!can.ok} onChange={(e) => set("load_rule", e.currentTarget.value as Rule)}>
            {RULES.map((r) => <option key={r} value={r}>{t(`mp.rule.${r}`)}</option>)}
          </select>
        </label>
        {form.load_rule === "min_daytime_summer" && (
          <label>
            <span>{t("mp.minLoad")}</span>
            <input type="number" step="0.1" min={0} max={3} value={form.min_load_factor} disabled={!can.ok}
              onChange={(e) => set("min_load_factor", Number(e.currentTarget.value))} />
          </label>
        )}
        {form.load_rule === "fixed_per_customer" && (
          <label>
            <span>{t("mp.fixed")}</span>
            <input type="number" step="0.05" min={0} max={20} value={form.fixed_load_kw ?? ""} disabled={!can.ok}
              onChange={(e) => set("fixed_load_kw", num(e.currentTarget.value))} />
          </label>
        )}
        <label>
          <span>{t("mp.rise")}</span>
          <input type="number" step="0.5" min={0} max={10} value={form.v_rise_limit_pct ?? ""} placeholder={t("mp.none")} disabled={!can.ok}
            onChange={(e) => set("v_rise_limit_pct", num(e.currentTarget.value))} />
        </label>
        <label>
          <span>{t("mp.loading")}</span>
          <input type="number" step="1" min={50} max={100} value={form.max_loading_pct} disabled={!can.ok}
            onChange={(e) => set("max_loading_pct", Number(e.currentTarget.value))} />
        </label>
      </div>
      <h4 className="mp-sub">{t("mp.options")}</h4>
      <p className="caption">{t("mp.options.lead")}</p>
      <div className="mp-grid">
        <label>
          <span>{t("mp.temp")}</span>
          <input type="number" step="5" min={-20} max={90} value={form.conductor_temperature_c} disabled={!can.ok}
            onChange={(e) => set("conductor_temperature_c", Number(e.currentTarget.value))} />
        </label>
        <label>
          <span>{t("mp.pf")}</span>
          <input type="number" step="0.01" min={0.8} max={1} value={form.pv_power_factor} disabled={!can.ok}
            onChange={(e) => set("pv_power_factor", Number(e.currentTarget.value))} />
        </label>
        <label>
          <span>{t("mp.overload")}</span>
          <input type="number" step="1" min={0} max={500} value={form.overload_hours_per_year} disabled={!can.ok}
            onChange={(e) => set("overload_hours_per_year", Math.round(Number(e.currentTarget.value)))} />
        </label>
        <label>
          <span>{t("mp.overloadCap")}</span>
          <input type="number" step="5" min={100} max={200} value={form.overload_cap_pct} disabled={!can.ok || form.overload_hours_per_year === 0}
            onChange={(e) => set("overload_cap_pct", Number(e.currentTarget.value))} />
        </label>
        <label>
          <span>{t("mp.lineOverload")}</span>
          <input type="number" step="1" min={0} max={500} value={form.line_overload_hours_per_year} disabled={!can.ok}
            onChange={(e) => set("line_overload_hours_per_year", Math.round(Number(e.currentTarget.value)))} />
        </label>
        <label>
          <span>{t("mp.lineOverloadCap")}</span>
          <input type="number" step="5" min={100} max={200} value={form.line_overload_cap_pct} disabled={!can.ok || form.line_overload_hours_per_year === 0}
            onChange={(e) => set("line_overload_cap_pct", Number(e.currentTarget.value))} />
        </label>
        <label>
          <span>{t("mp.margin")}</span>
          <select value={form.resolution_margin} disabled={!can.ok} onChange={(e) => set("resolution_margin", e.currentTarget.value as Profile["resolution_margin"])}>
            <option value="measured">{t("mp.margin.measured")}</option>
            <option value="fixed">{t("mp.margin.fixed")}</option>
          </select>
        </label>
        <label>
          <span>{t("mp.cons")}</span>
          <select value={form.consumption_rule} disabled={!can.ok} onChange={(e) => set("consumption_rule", e.currentTarget.value as Profile["consumption_rule"])}>
            <option value="hourly_peak">{t("mp.cons.peak")}</option>
            <option value="velander">{t("mp.cons.velander")}</option>
          </select>
        </label>
        {form.consumption_rule === "velander" && (
          <>
            <label>
              <span>{t("mp.k1")}</span>
              <input type="number" step="0.000001" min={0} max={0.01} value={form.velander_k1 ?? ""} disabled={!can.ok}
                onChange={(e) => set("velander_k1", num(e.currentTarget.value))} />
            </label>
            <label>
              <span>{t("mp.k2")}</span>
              <input type="number" step="0.0001" min={0} max={1} value={form.velander_k2 ?? ""} disabled={!can.ok}
                onChange={(e) => set("velander_k2", num(e.currentTarget.value))} />
            </label>
          </>
        )}
        <label>
          <span>{t("mp.evco")}</span>
          <input type="number" step="0.05" min={0.05} max={1} value={form.ev_coincidence} disabled={!can.ok}
            onChange={(e) => set("ev_coincidence", Number(e.currentTarget.value))} />
        </label>
        <label>
          <span>{t("mp.floor")}</span>
          <input type="number" step="0.05" min={0} max={5} value={form.base_load_floor_kw} disabled={!can.ok}
            onChange={(e) => set("base_load_floor_kw", Number(e.currentTarget.value))} />
        </label>
      </div>
      {form.consumption_rule === "velander" && doc.data.velander_published && (
        <div className="answer-actions">
          {(["ej_elvarme", "elvarme"] as const).map((k) => (
            <button key={k} type="button" className="btn ghost" disabled={!can.ok}
              onClick={() => setForm({ ...form, velander_k1: doc.data!.velander_published![k][0], velander_k2: doc.data!.velander_published![k][1] })}>
              {t(`mp.k.${k}`)}
            </button>
          ))}
        </div>
      )}
      {form.pv_power_factor < 1 && <p className="caption-muted">{t("mp.pf.note")}</p>}
      <div className="mp-grid">
        <label className="mp-source">
          <span>{t("mp.source")}</span>
          <input value={form.source} maxLength={200} placeholder={t("mp.sourcePlaceholder")} disabled={!can.ok}
            onChange={(e) => set("source", e.currentTarget.value)} />
        </label>
      </div>
      <p className="caption-muted">{t("mp.inUse", { pv: f(Number(doc.data.in_use.static_pv_factor), 2),
        rule: t(`mp.rule.${String(doc.data.in_use.static_load_rule)}`) })}</p>
      <div className="answer-actions">
        <button className="btn" disabled={!can.ok || busy} title={can.reason} onClick={() => void save()}>{t("mp.save")}</button>
        <button className="btn ghost" disabled={!can.ok || busy} onClick={() => setForm(doc.data!.default)}>{t("mp.reset")}</button>
      </div>
      {saved && (
        <div className="stack">
          <p className="caption"><Icon name="check" size={14} /> {t("mp.later")}</p>
          {onRun
            ? <div className="answer-actions"><button className="btn" onClick={onRun}><Icon name="play" size={15} />{t("menu.study.run")}</button></div>
            : <CommandLine command={saved} />}
        </div>
      )}
      <RoleNote action="method_profile" />
    </section>
  );
}
