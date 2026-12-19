/**
 * A new connection point (POST /api/v1/newpoint; findings U13 and V4 of the review of 8-12-2026): a
 * house, a garage, a charging point or a small solar farm on a new service cable from a cabinet, the
 * request a DSO gets most after a fuse upgrade. The form asks what an installer's notice gives (where,
 * the cable, the main fuse, the household, the solar, the new load), the server solves every hour of
 * the weather record with the point in the network, and the answer says what the point takes by the
 * static and the hourly study, what limits it, and, for what does not fit in every hour, how many
 * hours and how much energy a connection with conditions would be held back in each weather year.
 * Every figure comes from the answer; the form holds only the request.
 */
import { useEffect, useRef, useState } from "react";
import { Status } from "./bits";
import { Icon } from "./Icon";
import { RoleNote } from "./RoleNote";
import { Term } from "./Term";
import { useQueryClient } from "@tanstack/react-query";
import { API, apiWrite, getJSON, useApi } from "../lib/api";
import { useCan } from "../lib/auth";
import { refusalOf, refusalText } from "../lib/errors";
import { follow, type Following } from "../lib/evaluate";
import { dateTime, hourLabel, useFmt } from "../lib/format";
import { useT } from "../lib/i18n";
import { log } from "../lib/log";
import { useStore } from "../lib/store";

interface Place { bus: number; name: string; kind: string; feeder: number; dist_m: number }
interface Places {
  places: Place[];
  cable_types: string[];
  defaults: { service_type: string; service_m: number; fuse_a: number; annual_kwh: number; azimuth: number; tilt: number };
  situation: string;
  /** a medium-voltage network (engine/mv.py): sizes in megawatts, a protection in amperes at its voltage */
  medium_voltage?: boolean;
  /** the largest size assessed: the transformer's rating on a medium-voltage network */
  max_kw?: number;
}
interface Form {
  at_bus: number;
  service_m: number;
  service_type: string;
  fuse_a: number;
  annual_kwh: number;
  pv_kw_ac: number;
  azimuth: number;
  tilt: number;
  load_kw: number;
  baseline: string;
  /** what it exports: solar, by the weather, or flat, at full power in any hour (a battery) */
  export_profile: "solar" | "flat";
}

/** Another connection with conditions that wants the same room: who is held back first is compared
 *  (engine/sharing.py). It takes the cable, its length and the protection of the connection studied. */
interface Beside {
  label: string;
  at_bus: number;
  pv_kw_ac: number;
  load_kw: number;
  export_profile: "solar" | "flat";
}

const FUSES = [16, 20, 25, 35, 50, 63, 80, 100, 125, 160, 200];
type Fmt = (x: number | null | undefined, d?: number) => string;
type T = (k: string, v?: Record<string, string | number>) => string;

export function NewPoint({ onClose, standalone = false }: {
  onClose: () => void;
  /** the screen itself (a medium-voltage project's request): its title is the screen's h1 */
  standalone?: boolean;
}) {
  const t = useT();
  const f = useFmt();
  const can = useCan("evaluate");
  const doc = useApi<Places>("/newpoint/places");
  const [form, setForm] = useState<Form | null>(null);
  const [beside, setBeside] = useState<Beside | null>(null);
  const [stage, setStage] = useState<string | null>(null);
  const [result, setResult] = useState<any>(null);
  const [error, setError] = useState<string | null>(null);
  const following = useRef<Following | null>(null);
  const began = useRef(0);
  const client = useQueryClient();

  useEffect(() => {
    const d = doc.data;
    if (!d || form) return;
    // the cabinet furthest out of the first feeder: a point worth asking about, and one the list starts at
    const first = d.places.find((p) => p.kind === "cabinet") ?? d.places[0];
    if (!first) return;
    setForm({ at_bus: first.bus, service_m: d.defaults.service_m, service_type: d.defaults.service_type,
      fuse_a: d.defaults.fuse_a, annual_kwh: d.defaults.annual_kwh, pv_kw_ac: 0, azimuth: d.defaults.azimuth,
      tilt: d.defaults.tilt, load_kw: 0, baseline: d.situation, export_profile: "solar" });
  }, [doc.data, form]);
  useEffect(() => () => following.current?.cancel(), []);

  if (!doc.data || !form) return <p className="caption">{t("ui.loading")}</p>;
  const places = doc.data.places;
  if (!places.length) return <p className="caption">{t("np.noPlaces")}</p>;
  const set = <K extends keyof Form>(k: K, v: Form[K]) => setForm({ ...form, [k]: v });
  const num = (v: string, lo: number, hi: number) => Math.min(hi, Math.max(lo, Number(v.replace(",", ".")) || 0));
  const feeders = [...new Set(places.map((p) => p.feeder))].sort((a, b) => a - b);
  const running = stage !== null && result === null && error === null;
  const mv = !!doc.data.medium_voltage;
  const biggest = doc.data.max_kw ?? 250;
  const longest = mv ? 20000 : 1000;
  const sizeStep = mv ? 100 : 0.5;

  const start = async () => {
    following.current?.cancel();
    setResult(null);
    setError(null);
    setStage("queued");
    began.current = performance.now();
    try {
      const others = beside && (beside.pv_kw_ac > 0 || beside.load_kw > 0)
        ? [{ ...beside, label: beside.label.trim() || t("np.beside.default"), service_m: form.service_m,
          service_type: form.service_type, fuse_a: form.fuse_a, azimuth: form.azimuth, tilt: form.tilt }]
        : [];
      const r = await apiWrite("/newpoint", { ...form, beside: others });
      if (!r.ok) {
        setStage(null);
        setError(refusalText(t, await refusalOf(r)));
        return;
      }
      const job = await r.json();
      log.info(t("np.log.started", { name: placeName(t, f, places, form.at_bus) }));
      following.current = follow(job.events, job.result, ["states", "production", "consumption", "conditional", "sharing"], {
        stage: (name, data) => setStage(name === "states" ? `states:${data?.mv_pu ?? ""}:${data?.years ?? ""}` : name),
        queued: (n) => setStage(`queued:${n}`),
        done: (res) => {
          setResult(res);
          setStage("done");
          void client.invalidateQueries({ queryKey: [KEPT] });
          // the whole of it as the person waited: the study, and the comparison where one was asked for
          log.ok(t("np.log.done", { s: f((performance.now() - began.current) / 1000, 0) }));
        },
        fail: (why) => {
          setStage(null);
          setError(t(why === "timeout" ? "np.fail.timeout" : "np.fail"));
        },
      }, `/newpoint/${job.id}`);
    } catch {
      setStage(null);
      setError(t("ui.offline"));
    }
  };

  return (
    <div className="stack new-point">
      <div className="row new-point-head">
        {standalone ? <h1 className="headline">{t("np.title")}</h1> : <h2 className="house-title">{t("np.title")}</h2>}
        <button type="button" className="btn ghost" onClick={() => { following.current?.cancel(); onClose(); }}>{t(mv ? "np.back.mv" : "np.back")}</button>
      </div>
      <p className="caption">{t(mv ? "np.lead.mv" : "np.lead")}</p>
      <Kept current={result?.id ?? null} disabled={running} onOpen={async (id) => {
        following.current?.cancel();
        setError(null);
        try {
          setResult(await getJSON(`/newpoint/${id}`));
          setStage("done");
        } catch {
          setError(t("np.kept.gone"));
        }
      }} />

      <fieldset className="stack form-group" disabled={running}>
        <legend>{t("np.sec.where")}</legend>
        <label className="req-row">
          <span>{t("np.place")}</span>
          <select value={form.at_bus} onChange={(e) => set("at_bus", Number(e.target.value))}>
            {feeders.map((fd) => (
              <optgroup key={fd} label={fd >= 0 ? t("np.feeder", { n: fd + 1 }) : t("np.busbar")}>
                {places.filter((p) => p.feeder === fd).map((p) => (
                  <option key={p.bus} value={p.bus}>{placeLabel(t, f, p)}</option>
                ))}
              </optgroup>
            ))}
          </select>
        </label>
        <div className="req-grid">
          <label>
            <span>{t("np.service.length")}</span>
            <span className="unit-input">
              <input type="number" inputMode="decimal" min={1} max={longest} step={mv ? 10 : 1} value={form.service_m}
                onChange={(e) => set("service_m", num(e.target.value, 1, longest))} />
              <span>m</span>
            </span>
          </label>
          <label>
            <span>{t("np.service.type")}</span>
            <select value={form.service_type} onChange={(e) => set("service_type", e.target.value)}>
              {doc.data.cable_types.map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
          </label>
        </div>
        {mv ? (
          // a medium-voltage connection's protection: its current at the network's own voltage
          <label className="req-row">
            <span>{t("np.fuse.mv")}</span>
            <span className="unit-input">
              <input type="number" inputMode="decimal" min={1} max={4000} step={10} value={form.fuse_a}
                onChange={(e) => set("fuse_a", num(e.target.value, 1, 4000))} />
              <span>A</span>
            </span>
          </label>
        ) : (
          <label className="req-row">
            <span>{t("np.fuse")}</span>
            <select value={form.fuse_a} onChange={(e) => set("fuse_a", Number(e.target.value))}>
              {FUSES.map((a) => <option key={a} value={a}>{t("req.fuse.other", { a: f(a), kva: f(3 * 230 * a / 1000, 1) })}</option>)}
            </select>
          </label>
        )}
      </fieldset>

      <fieldset className="stack form-group" disabled={running}>
        <legend>{t("np.sec.what")}</legend>
        {!mv && (
          <>
            <label className="req-row">
              <span>{t("np.household")}</span>
              <span className="unit-input">
                <input type="number" inputMode="decimal" min={0} max={100000} step={500} value={form.annual_kwh}
                  onChange={(e) => set("annual_kwh", num(e.target.value, 0, 100000))} />
                <span>{t("np.kwhYear")}</span>
              </span>
            </label>
            <p className="caption-muted">{t(form.annual_kwh > 0 ? "np.household.note" : "np.household.none")}</p>
          </>
        )}
        <div className="seg" role="group" aria-label={t("np.profile")}>
          {(["solar", "flat"] as const).map((k) => (
            <button key={k} type="button" aria-pressed={form.export_profile === k} onClick={() => set("export_profile", k)}>
              {t(`np.profile.${k}`)}
            </button>
          ))}
        </div>
        <div className="req-grid">
          <label>
            <span>{t(form.export_profile === "flat" ? "np.pv.flat" : "np.pv")}</span>
            <span className="unit-input">
              <input type="number" inputMode="decimal" min={0} max={biggest} step={sizeStep} value={form.pv_kw_ac}
                onChange={(e) => set("pv_kw_ac", num(e.target.value, 0, biggest))} />
              <span>kW</span>
            </span>
          </label>
          <label>
            <span>{t("np.azimuth")}</span>
            <span className="unit-input">
              <input type="number" inputMode="decimal" min={0} max={359} step={5} value={form.azimuth} disabled={form.pv_kw_ac === 0 || form.export_profile === "flat"}
                onChange={(e) => set("azimuth", num(e.target.value, 0, 359))} />
              <span>°</span>
            </span>
          </label>
          <label>
            <span>{t("np.tilt")}</span>
            <span className="unit-input">
              <input type="number" inputMode="decimal" min={0} max={90} step={5} value={form.tilt} disabled={form.pv_kw_ac === 0 || form.export_profile === "flat"}
                onChange={(e) => set("tilt", num(e.target.value, 0, 90))} />
              <span>°</span>
            </span>
          </label>
          <label>
            <span>{t("np.load")}</span>
            <span className="unit-input">
              <input type="number" inputMode="decimal" min={0} max={biggest} step={sizeStep} value={form.load_kw}
                onChange={(e) => set("load_kw", num(e.target.value, 0, biggest))} />
              <span>kW</span>
            </span>
          </label>
        </div>
        <p className="caption-muted">{t(mv ? "np.load.note.mv" : "np.load.note", { max: f(biggest) })}</p>
      </fieldset>

      <fieldset className="stack form-group" disabled={running}>
        <legend>{t("np.sec.beside")}</legend>
        <label className="new-assume">
          <input type="checkbox" checked={beside !== null}
            onChange={(e) => setBeside(e.target.checked ? { label: t("np.beside.default"), at_bus: form.at_bus, pv_kw_ac: 0,
              load_kw: 0, export_profile: form.export_profile } : null)} />
          <span>{t("np.beside.on")}</span>
        </label>
        <p className="caption-muted">{t("np.beside.note")}</p>
        {beside && (
          <>
            <label className="req-row">
              <span>{t("np.beside.name")}</span>
              <input type="text" maxLength={60} value={beside.label} onChange={(e) => setBeside({ ...beside, label: e.target.value })} />
            </label>
            <label className="req-row">
              <span>{t("np.place")}</span>
              <select value={beside.at_bus} onChange={(e) => setBeside({ ...beside, at_bus: Number(e.target.value) })}>
                {feeders.map((fd) => (
                  <optgroup key={fd} label={fd >= 0 ? t("np.feeder", { n: fd + 1 }) : t("np.busbar")}>
                    {places.filter((p) => p.feeder === fd).map((p) => (
                      <option key={p.bus} value={p.bus}>{placeLabel(t, f, p)}</option>
                    ))}
                  </optgroup>
                ))}
              </select>
            </label>
            <div className="seg" role="group" aria-label={t("np.profile")}>
              {(["solar", "flat"] as const).map((k) => (
                <button key={k} type="button" aria-pressed={beside.export_profile === k}
                  onClick={() => setBeside({ ...beside, export_profile: k })}>
                  {t(`np.profile.${k}`)}
                </button>
              ))}
            </div>
            <div className="req-grid">
              <label>
                <span>{t(beside.export_profile === "flat" ? "np.pv.flat" : "np.pv")}</span>
                <span className="unit-input">
                  <input type="number" inputMode="decimal" min={0} max={biggest} step={sizeStep} value={beside.pv_kw_ac}
                    onChange={(e) => setBeside({ ...beside, pv_kw_ac: num(e.target.value, 0, biggest) })} />
                  <span>kW</span>
                </span>
              </label>
              <label>
                <span>{t("np.load")}</span>
                <span className="unit-input">
                  <input type="number" inputMode="decimal" min={0} max={biggest} step={sizeStep} value={beside.load_kw}
                    onChange={(e) => setBeside({ ...beside, load_kw: num(e.target.value, 0, biggest) })} />
                  <span>kW</span>
                </span>
              </label>
            </div>
            <p className="caption-muted">{t("np.beside.same")}</p>
          </>
        )}
      </fieldset>

      <fieldset className="stack form-group" disabled={running}>
        <legend>{t("req.baseline")}</legend>
        <div className="seg" role="group" aria-label={t("req.baseline")}>
          {/* a medium-voltage project meets its grid as it is: it has no planning situation and no queue */}
          {(mv ? [doc.data.situation] : [...new Set([doc.data.situation, "static", "queue"])]).map((b) => (
            <button key={b} type="button" aria-pressed={form.baseline === b} onClick={() => set("baseline", b)}>
              {t(`req.base.${b}`)}
            </button>
          ))}
        </div>
      </fieldset>

      <div className="answer-actions">
        <button className="btn" disabled={!can.ok || running} title={can.reason} onClick={() => void start()}>
          <Icon name="play" size={15} />{t("np.assess")}
        </button>
        {running && <button className="btn ghost" onClick={() => { following.current?.cancel(); setStage(null); }}>{t("ui.cancel")}</button>}
      </div>
      <RoleNote action="evaluate" />
      {running && <p className="caption" role="status" aria-live="polite">{progressText(t, f, stage)}</p>}
      {error && <p className="caption warn" role="alert">{error}</p>}
      {result && <NewPointAnswer res={result} mv={mv} />}
    </div>
  );
}

function placeLabel(t: T, f: Fmt, p: Place): string {
  return t(p.kind === "lv_busbar" ? "np.place.busbar" : "np.place.option", { name: p.name, m: f(p.dist_m) });
}

function placeName(t: T, f: Fmt, places: Place[], bus: number): string {
  const p = places.find((x) => x.bus === bus);
  return p ? placeLabel(t, f, p) : String(bus);
}

function progressText(t: T, f: Fmt, stage: string | null): string {
  if (!stage) return "";
  if (stage.startsWith("queued")) return t("np.progress.queued");
  if (stage.startsWith("states:")) {
    const [, mv, years] = stage.split(":");
    return t("np.progress.states", { mv: f(Number(mv), 2), n: years });
  }
  return t(`np.progress.${stage}`);
}

/** What limits the point: the limit and the hour, from the answer's binding block. */
function limitText(t: T, f: Fmt, lang: string, b: any): string {
  if (!b?.reason_code) return t("np.binding.none");
  const pu = b.reason_code === "over_v" || b.reason_code === "under_v";
  const what = t(`np.limit.${b.reason_code}`, { v: b.reason_value == null ? "" : f(b.reason_value, pu ? 3 : 0) });
  return t("np.binding", { what, when: hourLabel(lang, b.year, b.hour) });
}

function sumHours(by: Record<string, number> | undefined): number {
  return Object.values(by ?? {}).reduce((s, n) => s + n, 0);
}

export function NewPointAnswer({ res, mv = false }: { res: any; mv?: boolean }) {
  const t = useT();
  const f = useFmt();
  // a battery's export: at its size in any hour, not the weather's solar
  const flat = res.point?.export_profile === "flat";
  const lang = useStore((s) => s.lang);
  const p = res.production;
  const c = res.consumption;
  // the weather years of the end consumption was checked at, as the answer lists them
  const low = Object.values(res.by_end ?? {}).find((e: any) => e.mv_pu === c.mv_pu) as { years?: number[] } | undefined;
  const years = (low?.years ?? []).length;
  return (
    <div className="stack result" data-newpoint>
      {p && (
        <section className="stack" aria-labelledby="np-prod">
          <h3 id="np-prod">{t(flat ? "np.prod.title.flat" : "np.prod.title", { kw: f(p.asked_kw, 1) })}</h3>
          <div className="verdicts">
            <div className="verdict">
              <span className="v-method"><Term id="static">{t("req.static")}</Term></span>
              {p.fits.static ? <Status kind="good">{t("np.fits")}</Status> : <Status kind="critical">{t("np.fitsNot")}</Status>}
              <span className="v-big">{f(p.static_kw, 1)} kW</span>
              <span className="v-basis">{t(flat ? "np.prod.static.flat" : "np.prod.static")}</span>
            </div>
            <div className="verdict">
              <span className="v-method"><Term id="hourly">{t("req.hourly")}</Term></span>
              {p.fits.hourly ? <Status kind="good">{t("np.fits")}</Status> : <Status kind="warning">{t("np.fitsNotFirm")}</Status>}
              <span className="v-big">{f(p.room_kw, 1)} kW</span>
              <span className="v-basis">{t(flat ? "np.prod.hourly.flat" : "np.prod.hourly", { n: years })}</span>
              <span className="v-detail">{limitText(t, f, lang, p.binding)}</span>
              {res.mv_band_pu?.length > 1 && <span className="caption-muted">{t(flat ? "np.band.prod.flat" : "np.band.prod", { at: f(p.mv_pu, 2) })}</span>}
            </div>
          </div>
          {p.inverter_over_fuse && <p className="caption warn">{t("np.prod.overFuse", { kva: f(c.fuse_kva, 1) })}</p>}
          {p.room_kw === 0 && sumHours(p.baseline_hours) > 0 && (
            <p className="caption warn">{t("np.already.export", { h: f(sumHours(p.baseline_hours)), n: years })}</p>
          )}
          {p.conditional && <Conditional c={p.conditional} side="export" firm={p.room_kw} />}
        </section>
      )}
      <section className="stack" aria-labelledby="np-cons">
        <h3 id="np-cons">{t("np.cons.title")}</h3>
        <div className="verdicts">
          <div className="verdict">
            <span className="v-method">{t(mv ? "np.cons.fuse.mv" : "np.cons.fuse", { a: f(res.point.fuse_a), kw: f(c.entitlement_kw, 1) })}</span>
            {c.entitlement_fits.hourly ? <Status kind="good">{t("np.fits")}</Status> : <Status kind="warning">{t("np.fitsNotFirm")}</Status>}
            <span className="v-big">{f(c.room_kw, 1)} kW</span>
            <span className="v-basis">{t("np.cons.alone", { n: years, st: f(c.static_kw, 1) })}</span>
          </div>
          {(c.asked_kw > 0 || res.point.annual_kwh > 0) && (
            <div className="verdict">
              <span className="v-method">{res.point.annual_kwh > 0
                ? t("np.cons.withHousehold", { kw: f(c.asked_kw, 1), kwh: f(res.point.annual_kwh) })
                : t("np.cons.load", { kw: f(c.asked_kw, 1) })}</span>
              {c.fits.hourly ? <Status kind="good">{t("np.fits")}</Status> : <Status kind="warning">{t("np.fitsNotFirm")}</Status>}
              <span className="v-big">{f(c.room_with_household_kw, 1)} kW</span>
              <span className="v-basis">{t("np.cons.onTop", { n: years, st: f(c.static_with_household_kw, 1) })}</span>
              <span className="v-detail">{limitText(t, f, lang, c.binding)}</span>
            </div>
          )}
        </div>
        {!c.household_fits && <p className="caption warn">{t("np.cons.householdNot")}</p>}
        {c.room_kw === 0 && sumHours(c.baseline_hours) > 0 && (
          <p className="caption warn">{t("np.already.import", { h: f(sumHours(c.baseline_hours)), n: years })}</p>
        )}
        {!c.fuse_carries && <p className="caption warn">{t(mv ? "np.cons.fuseSmall.mv" : "np.cons.fuseSmall", { peak: f(c.household_peak_kw, 1), kw: f(c.asked_kw, 1), ent: f(c.entitlement_kw, 1) })}</p>}
        {res.mv_band_pu?.length > 1 && <p className="caption-muted">{t("np.band.cons", { at: f(c.mv_pu, 2) })}</p>}
        {c.conditional && <Conditional c={c.conditional} side="import" firm={c.room_with_household_kw} />}
      </section>
      {res.sharing?.result && <Sharing sh={res.sharing} />}
      <p className="caption-muted">{t(res.point?.export_profile === "flat" ? "np.basis.flat" : "np.basis", { type: res.service_type, m: f(res.point.service_m), az: f(res.point.azimuth), tilt: f(res.point.tilt) })}</p>
      {res.id && <StudyFiles id={res.id} held={!!(p?.conditional || c.conditional)} seal={res.seal} />}
    </div>
  );
}

/** The connection study kept on the server: its report and its hours held back, as files. */
function StudyFiles({ id, held, seal }: { id: string; held: boolean; seal?: { seq: number; digest: string } }) {
  const t = useT();
  const lang = useStore((s) => s.lang);
  return (
    <div className="stack">
      <div className="answer-actions" role="group" aria-label={t("np.files")}>
        <a className="btn ghost small" href={`${API}/newpoint/${id}/report.pdf?lang=${lang}`} download>
          <Icon name="download" size={15} />{t("np.files.pdf")}
        </a>
        <a className="btn ghost small" href={`${API}/newpoint/${id}/report.docx?lang=${lang}`} download>
          <Icon name="download" size={15} />{t("np.files.docx")}
        </a>
        {held && (
          <a className="btn ghost small" href={`${API}/newpoint/${id}/hours.csv`} download>
            <Icon name="download" size={15} />{t("np.files.csv")}
          </a>
        )}
      </div>
      <p className="caption-muted">{seal ? t("np.files.sealed", { n: `KAP-NP-${id.toUpperCase()}`, seq: seal.seq })
        : t("np.files.kept", { n: `KAP-NP-${id.toUpperCase()}` })}</p>
    </div>
  );
}

const KEPT = "/newpoint?limit=12";

/** The connection studies kept on the server, newest first: each opens again exactly as it was
 *  answered, with its report and its hours, without computing anything. */
export function Kept({ current, disabled, onOpen }: { current: string | null; disabled: boolean; onOpen: (id: string) => void }) {
  const t = useT();
  const f = useFmt();
  const lang = useStore((s) => s.lang);
  const list = useApi<{ studies: any[] }>(KEPT);
  const items = list.data?.studies ?? [];
  if (!items.length) return null;
  const asked = (it: any) => {
    const parts: string[] = [];
    if (it.pv_kw_ac > 0) parts.push(t(it.export_profile === "flat" ? "np.kept.flat" : "np.kept.solar", { kw: f(it.pv_kw_ac) }));
    if (it.load_kw > 0) parts.push(t("np.kept.load", { kw: f(it.load_kw) }));
    const what = parts.join(t("np.kept.and")) || t("np.kept.nothing");
    return it.beside?.length ? t("np.kept.beside", { what, names: it.beside.join(", ") }) : what;
  };
  return (
    <details className="history" data-kept>
      <summary>{t("np.kept", { n: items.length })}</summary>
      <ul>
        {items.map((it) => (
          <li key={it.id}>
            <button className="history-item" disabled={disabled} aria-current={it.id === current ? "true" : undefined}
              onClick={() => onOpen(it.id)}>
              <span className="history-house">{it.place ?? "–"}</span>
              <span className="history-asked">{asked(it)}</span>
              <span className="history-when">{dateTime(lang, it.created)}</span>
            </button>
          </li>
        ))}
      </ul>
    </details>
  );
}

const RULES = ["first", "equal", "last"] as const;

/** Who is held back first with another connection beside this one (engine/sharing.py): each
 *  connection first in line, with equal shares and last in line, on the side they both ask for. */
function Sharing({ sh }: { sh: any }) {
  const t = useT();
  const f = useFmt();
  const me: string = sh.studied;
  const name = (k: string) => (k === me ? t("np.share.this")
    : String(sh.result.members?.find((m: any) => m.key === k)?.label ?? k));
  const sides = Object.entries(sh.result.sides ?? {}).filter(([, s]: [string, any]) => s.range?.[me]) as [string, any][];
  if (!sides.length) return null;
  const others = (sh.result.members ?? []).filter((m: any) => m.key !== me).map((m: any) => String(m.label)).join(", ");
  return (
    <section className="stack" aria-labelledby="np-share" data-sharing>
      <h3 id="np-share">{t("np.share.title")}</h3>
      <p className="caption">{t("np.share.lead", { other: others })}</p>
      {sides.map(([side, s]) => {
        const keys = [me, ...s.members.filter((k: string) => k !== me)];
        const held = keys.some((k) => RULES.some((r) => s.range[k][r].hours.max > 0));
        if (!held) return <p key={side} className="caption">{t("np.share.none", { side: t(`np.share.side.${side}`) })}</p>;
        const mine = s.range[me];
        const bad = [...(s.orders ?? []), s.equal].reduce((n: number, o: any) => n + (o?.verified?.violations ?? 0), 0);
        return (
          <div key={side} className="stack" data-sharing-side={side}>
            <h4>{t(`np.share.side.${side}`)}</h4>
            <table className="data">
              <thead><tr><th scope="col">{t("np.share.connection")}</th><th scope="col">{t("np.share.rule")}</th>
                <th scope="col" className="r">{t("np.share.firm")}</th><th scope="col" className="r">{t("np.share.hours")}</th>
                <th scope="col" className="r">{t("np.share.pct")}</th><th scope="col" className="r">{t("np.share.p90")}</th></tr></thead>
              <tbody>
                {keys.flatMap((k) => RULES.map((r) => {
                  const b = s.range[k][r];
                  return (
                    <tr key={`${k}-${r}`}>
                      <td>{r === "first" ? name(k) : ""}</td>
                      <td>{t(`np.share.rule.${r}`)}</td>
                      <td className="r">{f(b.firm_kw, 1)}</td>
                      <td className="r">{f(b.hours.median)}</td>
                      <td className="r">{f(b.share_pct.median, 1)} %</td>
                      <td className="r">{f(b.share_pct.p90, 1)} %</td>
                    </tr>
                  );
                }))}
              </tbody>
            </table>
            <p className="caption">{t("np.share.range", { first: f(mine.first.share_pct.median, 1),
              equal: f(mine.equal.share_pct.median, 1), last: f(mine.last.share_pct.median, 1) })}</p>
            <p className="caption-muted">{t("np.share.note", { bad: f(bad) })}</p>
          </div>
        );
      })}
    </section>
  );
}

/** A limit a connection with conditions meets, in words (engine/curtailment's cause, named by newpoint.limit_label). */
function causeText(t: T, f: Fmt, c: any): string {
  const side = c?.key?.[0];
  switch (c?.kind) {
    case "trafo": return t("np.cause.trafo");
    case "line": return c.new ? t("np.cause.service") : t("np.cause.line", { name: c.name ?? "" });
    case "bus": return t(side === "export" ? "np.cause.over" : "np.cause.under",
      { v: f(c.limit_pu, 2), where: c.new ? t("np.cause.here") : (c.name ?? "") });
    default: return t("np.cause.other");
  }
}

/** A connection with conditions: per weather year, how many hours and how much energy it is held back. */
function Conditional({ c, side, firm }: { c: any; side: "export" | "import"; firm: number }) {
  const t = useT();
  const f = useFmt();
  return (
    <div className="stack" data-conditional={side}>
      <h4>{t(`np.cond.title.${side}`, { kw: f(c.asked_kw, 1), firm: f(firm, 1) })}</h4>
      <p className="caption">{t("np.cond.lead", { h: f(c.hours.median), lo: f(c.hours.min), hi: f(c.hours.max),
        kwh: f(c.kwh.median), pct: f(c.share_pct.median, 1) })}</p>
      {c.share_pct?.p90 != null && <p className="caption">{t("np.cond.p90", { pct: f(c.share_pct.p90, 1), worst: f(c.share_pct.max, 1) })}</p>}
      {c.causes?.length > 0 && <p className="caption">{t("np.cond.cause", { what: causeText(t, f, c.causes[0]), h: f(c.causes[0].hours_per_year) })}</p>}
      {(() => {
        const one = (c.sizes?.for_loss ?? []).find((r: any) => r.loss_pct === 1);
        return one ? <p className="caption">{t("np.cond.size", { kw: f(one.median_kw, 1) })}</p> : null;
      })()}
      <table className="data">
        <thead><tr><th scope="col">{t("np.cond.year")}</th><th scope="col" className="r">{t("np.cond.hours")}</th>
          <th scope="col" className="r">{t("np.cond.kwh")}</th><th scope="col" className="r">{t("np.cond.share")}</th></tr></thead>
        <tbody>
          {c.years.map((r: any) => (
            <tr key={r.year}>
              <td>{r.year}{r.verified ? ` ${t("np.cond.verified")}` : ""}</td>
              <td className="r">{f(r.hours)}</td>
              <td className="r">{f(r.kwh)}</td>
              <td className="r">{f(r.share_pct, 1)} %</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="caption-muted">{t("np.cond.foresight", { year: c.reference_year })}</p>
    </div>
  );
}
