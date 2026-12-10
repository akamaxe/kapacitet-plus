/**
 * The opening answer of Static vs envelopes (DESIGN.md, "The opening answer"): three stops read
 * from /hosting, each a published median.
 *
 * 1. the static study, the worst hour;
 * 2. what can be issued today, the screen's display figure: a range from the hourly study and the
 *    envelopes issued the day before (foresight.json); with only the hourly study published, that
 *    one figure;
 * 3. the perfect-foresight bound, which nobody can issue, marked with the budget it is held to,
 *    and the per-installation figure beside it.
 *
 * Each stop draws its length against the bound under its figure, so the distances are seen as well
 * as said. The ratio line under them is what can be issued over the static study, never the bound's.
 *
 * It reads /hosting itself, so the screen and a test get the same answer from the same request.
 */
import { Term } from "./Term";
import { useApi } from "../lib/api";
import { useFmt } from "../lib/format";
import { useT } from "../lib/i18n";
import { useStore } from "../lib/store";
import { studyOptions } from "../lib/studyOptions";
import { gainKind, hourlyGain, staticIsStrict } from "../lib/verdicts";

export interface Stops {
  staticKw: number;
  /** the issuable range, low and high; equal when only the hourly study is published */
  issuable: [number, number];
  /** the houses with solar at each end of the issuable range, when published */
  issuableHouses: [number, number] | null;
  /** the day-ahead median, when foresight.json is published */
  dayAheadKw: number | null;
  boundKw: number;
  /** the same search held to the budget per installation, when published */
  perInstallationKw: number | null;
  zStar: number;
  /** what the bound's budget counts: "aggregate" (the neighbourhood's energy) or "installation" */
  budget: string;
}

/** The three stops from a /hosting payload, or null while the payload lacks the headline. */
export function heroStops(H: any): Stops | null {
  // the envelope studies stand at the nominal MV voltage, and so do the two studies they are set
  // against here (`nominal`); a summary from before the capacity moved to the MV band has one set
  const m = H?.summary?.measures ? { ...H.summary.measures, ...(H.summary.nominal?.measures ?? {}) } : null;
  if (!m?.static || !m?.doe) return null;
  const ts: number = m.timeseries?.kw_ac?.median ?? m.static.kw_ac.median;
  const audited = H.foresight?.violation_hours === 0 && H.foresight?.planning_full_year_violations === 0;
  const da: number | null = audited ? H.foresight.median_kw?.climatological ?? null : null;
  const lo = da == null ? ts : Math.min(ts, da);
  const hi = da == null ? ts : Math.max(ts, da);
  const tsHouses: number | null = m.timeseries?.adopters?.median ?? null;
  const daHouses: number | null = da == null ? null : H.foresight.median_adopters?.climatological ?? null;
  const houses = [tsHouses, daHouses].filter((n): n is number => n != null);
  return {
    staticKw: m.static.kw_ac.median,
    issuable: [lo, hi],
    issuableHouses: houses.length ? [Math.min(...houses), Math.max(...houses)] : null,
    dayAheadKw: da,
    boundKw: m.doe.kw_ac.median,
    perInstallationKw: m.doe_installation?.kw_ac?.median ?? null,
    zStar: H.summary.z_star_pct,
    budget: H.summary.budget_basis?.doe ?? "aggregate",
  };
}

/**
 * The opening answer where the envelopes are off: the static study and the hourly study, each a
 * published median, and how many times the one is the other. The hourly figure is the headline, as
 * what can be issued is where the envelopes are on.
 */
export function CapacityStops() {
  const t = useT();
  const f = useFmt();
  const hosting = useApi<any>("/hosting");
  // the options the study was computed with, as the hourly deployment states them beside its limits
  const hourly = useApi<any>("/hourly");
  const summary = hosting.data?.data?.summary;
  const m = summary?.measures;
  if (!m?.static || !m?.timeseries) return null;
  const options = studyOptions(t, f, hourly.data?.data?.limits);
  const s: number = m.static.kw_ac.median;
  const h: number = m.timeseries.kw_ac.median;
  const top = Math.max(s, h) || 1;
  // the gain as a range over the adoption orders, with the static method it is measured against
  const gain = hourlyGain(summary.per_order);
  const def = summary.static_definition;
  const pct = (v: number) => f(Math.abs(v));
  const band: number[] | undefined = summary.mv_band_pu;
  // the orders the high end of the band binds (the summary keys them by the voltage, as text)
  const high = band && band.length > 1 ? band[band.length - 1] : null;
  const highBinds: number = high == null ? 0
    : Number(Object.entries(summary.binding_orders ?? {}).find(([k]) => Math.abs(Number(k) - high) < 1e-9)?.[1] ?? 0);
  return (
    <>
      <ol className="answer-stops" aria-label={t("cmp.stopsHourly")}>
        <li className="as-stop as-static">
          <span className="as-value" data-stop="static">{f(s)}<small>kW</small></span>
          <i aria-hidden="true" className="as-bar" style={{ width: `${(s / top) * 100}%` }} />
          <span className="as-label"><Term id="static">{t("cmp.fig.static")}</Term></span>
        </li>
        <li className="as-stop as-issuable">
          <span className="as-value" data-stop="hourly">{f(h)}<small>kW</small></span>
          <i aria-hidden="true" className="as-bar" style={{ width: `${(h / top) * 100}%`, ["--lo" as string]: "100%" }} />
          <span className="as-label">{t("cmp.stop.hourly")}</span>
          <span className="as-note">{t("cmp.stop.hourlyNote")}</span>
        </li>
      </ol>
      {gain && (
        <p className={gainKind(gain) === "less" ? "answer-ratio is-less" : gainKind(gain) === "same" ? "answer-ratio is-same" : "answer-ratio"} data-stop="ratio">
          {t(gainKind(gain) === "more" ? "cmp.gain" : gainKind(gain) === "less" ? "cmp.gain.less" : "cmp.gain.same",
            { med: pct(gain.median), lo: f(gain.lo), hi: f(gain.hi), n: gain.n })}
        </p>
      )}
      <p className="answer-basis" data-stop="basis">
        {staticIsStrict(def) ? t("cmp.gain.strict") : t("cmp.gain.profile", { pv: f(def?.pv_factor ?? 1, 2) })}
        {" "}
        {band && band.length > 1
          ? t("cmp.band", { lo: f(band[0], 2), hi: f(band[band.length - 1], 2), a: highBinds, n: summary.n_orders })
          : band && band.length === 1 ? t("cmp.band.single", { v: f(band[0], 2) }) : null}
        {options ? <>{" "}<span data-stop="options">{options}</span></> : null}
        {" "}
        {/* the criteria are the lever that moves this comparison most: one press away, not a page away */}
        <button type="button" className="link-btn" data-stop="criteria" onClick={() => useStore.setState({ frameIntent: "criteria" })}>
          {t("menu.study.criteria")}
        </button>
      </p>
    </>
  );
}

export function AnswerStops() {
  const t = useT();
  const f = useFmt();
  const hosting = useApi<any>("/hosting");
  const s = heroStops(hosting.data?.data);
  if (!s) return null;
  const [lo, hi] = s.issuable;
  const range = Math.abs(hi - lo) < 0.5 ? f(lo) : `${f(lo)}–${f(hi)}`;
  const pct = (v: number) => `${(v / s.boundKw) * 100}%`;
  // what can be issued over the static study, at each end of the range, to one decimal
  const [rLo, rHi] = [f(lo / s.staticKw, 1), f(hi / s.staticKw, 1)];
  const ratio = rLo === rHi ? rLo : `${rLo}–${rHi}`;
  return (
    <>
      {/* each stop carries its own length against the bound, so the line reads as figures and as
          distances at once; the words are said once, beside the figure */}
      <ol className="answer-stops" aria-label={t("cmp.stops")}>
        <li className="as-stop as-static">
          <span className="as-value" data-stop="static">{f(s.staticKw)}<small>kW</small></span>
          <i aria-hidden="true" className="as-bar" style={{ width: pct(s.staticKw) }} />
          <span className="as-label"><Term id="static">{t("cmp.fig.static")}</Term></span>
        </li>
        <li className="as-stop as-issuable">
          <span className="as-value" data-stop="issuable">{range}<small>kW</small></span>
          <i aria-hidden="true" className="as-bar" style={{ width: pct(hi), ["--lo" as string]: `${(lo / hi) * 100}%` }} />
          <span className="as-label">{t("cmp.stop.issuable")}</span>
          <span className="as-note">{t(s.dayAheadKw == null ? "cmp.stop.issuableNoteTs" : "cmp.stop.issuableNote")}</span>
        </li>
        <li className="as-stop as-bound">
          <span className="as-value" data-stop="bound">{f(s.boundKw)}<small>kW</small></span>
          <i aria-hidden="true" className="as-bar" />
          <span className="as-label">
            <Term id="foresight">{t("cmp.stop.bound")}</Term>
            <span className="basis-mark">{t(`cmp.stop.basis.${s.budget}`, { z: f(s.zStar) })}</span>
          </span>
          {s.perInstallationKw != null && (
            <span className="as-note" data-stop="installation">{t("cmp.stop.perInstallation", { kw: f(s.perInstallationKw), z: f(s.zStar) })}</span>
          )}
        </li>
      </ol>
      <p className="answer-ratio" data-stop="ratio">{t("cmp.ratioLine", { r: ratio })}</p>
    </>
  );
}
