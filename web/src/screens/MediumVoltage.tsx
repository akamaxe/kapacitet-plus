/**
 * The screens of a medium-voltage project (V5 of the review of 8-12-2026; engine/mv.py): what each
 * 20 kV bus takes of new generation and new load in every hour of the weather record, at both ends of
 * the project's HV band, and a new connection point, where a large connection above that is assessed
 * with the hours a connection with conditions would be held back. A low-voltage project's screens add
 * rooftop solar house after house, which does not apply here. Every figure is read from
 * results/mv_capacity.json and the new point's answer; the limits are the project's own, said beside
 * them.
 */
import { useCallback, useMemo } from "react";
import { Chip, Missing } from "../components/bits";
import { Diagram } from "../components/Diagram";
import { NewPoint } from "../components/NewPoint";
import { PageSkeleton } from "../components/Skeleton";
import { useApi } from "../lib/api";
import { useFmt } from "../lib/format";
import { useT } from "../lib/i18n";
import { useStore } from "../lib/store";

interface Binding { reason_code?: string | null; reason_value?: number | null; year?: number | null }
interface MvBus {
  bus: number;
  name: string;
  dist_m: number;
  generation_kw: number;
  generation_static_kw: number;
  generation_binding: Binding | null;
  load_kw: number;
  load_static_kw: number;
  load_binding: Binding | null;
}
interface MvDoc {
  synthetic: boolean;
  /** the points' hourly load is the synthetic households' shape scaled to each peak (also on a DSO's network) */
  load_synthetic?: boolean;
  network: string;
  trafo_kva: number;
  years: number[];
  mv_band_pu: number[];
  limits: { v_min_pu: number; v_max_pu: number; v_margin_pu: number; thermal_limit_pct: number };
  buses: MvBus[];
}

const BINDINGS = ["over_v", "under_v", "line", "line_rev", "trafo", "trafo_rev", "fuse", "fuse_rev", "nonconverged"];

export function MvCapacity() {
  const t = useT();
  const f = useFmt();
  const q = useApi<{ data: MvDoc }>("/mv-capacity");
  const net = useApi<any>("/network");
  const setScreen = useStore((s) => s.setScreen);
  // the same figures on the network's drawing: what each bus takes, written at its bar
  const byBus = useMemo(() => new Map((q.data?.data.buses ?? []).map((b) => [b.bus, b])), [q.data]);
  const busNote = useCallback((bus: number) => {
    const b = byBus.get(bus);
    return b ? t("mv.net.note", { gen: f(b.generation_kw / 1000, 2), load: f(b.load_kw / 1000, 2) }) : null;
  }, [byBus, t, f]);
  if (q.isLoading) return <PageSkeleton blocks={1} />;
  if (!q.data) return <Missing of={[q]} />;
  const d = q.data.data;
  const mw = (kw: number) => t("mv.mw", { v: f(kw / 1000, 2) });
  const atRating = (kw: number) => kw >= d.trafo_kva - 1;
  const why = (b: Binding | null, kw: number) => {
    if (atRating(kw) || !b?.reason_code) return t("mv.bind.none");
    const code = String(b.reason_code);
    return t(BINDINGS.includes(code) ? `mv.bind.${code}` : "mv.bind.other", { year: b.year ?? "–" });
  };
  const years = d.years.length === 1 ? String(d.years[0]) : `${d.years[0]}–${d.years[d.years.length - 1]}`;
  return (
    <div className="page">
      <div className="page-inner">
        <section className="region">
          <div className="region-head">
            <div className="region-title">
              <h1 className="headline">{t("mv.title")}</h1>
              <p className="caption">{t("mv.lead", { n: f(d.buses.length), years, lo: f(d.mv_band_pu[0], 2), hi: f(d.mv_band_pu[d.mv_band_pu.length - 1], 2) })}</p>
              {d.synthetic && <p className="caption-muted"><Chip kind="synthetic" /> {t("mv.synthetic")}</p>}
              {!d.synthetic && d.load_synthetic && <p className="caption-muted"><Chip kind="synthetic" /> {t("mv.syntheticLoad")}</p>}
            </div>
          </div>
          {net.data && (
            <figure className="net-figure mv-net">
              <figcaption className="net-head">
                <strong>{t("net.title.diagram")}</strong>
                <span>{t("mv.net.sub")}</span>
              </figcaption>
              <div className="net-map">
                <Diagram network={net.data} ariaLabel={t("net.title.diagram")} busNote={busNote} gestureHelp={t("sld.gesture")} />
              </div>
            </figure>
          )}
          <div className="table-scroll">
            <table className="data mv-table">
              <caption className="sr-only">{t("mv.title")}</caption>
              <thead>
                <tr>
                  <th scope="col">{t("mv.col.bus")}</th>
                  <th scope="col" className="r">{t("mv.col.dist")}</th>
                  <th scope="col" className="r">{t("mv.col.gen")}</th>
                  <th scope="col" className="r">{t("mv.col.genStatic")}</th>
                  <th scope="col">{t("mv.col.genBinds")}</th>
                  <th scope="col" className="r">{t("mv.col.load")}</th>
                  <th scope="col" className="r">{t("mv.col.loadStatic")}</th>
                  <th scope="col">{t("mv.col.loadBinds")}</th>
                </tr>
              </thead>
              <tbody>
                {d.buses.map((r) => (
                  <tr key={r.bus}>
                    <th scope="row">{r.name}</th>
                    <td className="r">{t("mv.km", { v: f(r.dist_m / 1000, 1) })}</td>
                    <td className="r">{mw(r.generation_kw)}</td>
                    <td className="r">{mw(r.generation_static_kw)}</td>
                    <td>{why(r.generation_binding, r.generation_kw)}</td>
                    <td className="r">{mw(r.load_kw)}</td>
                    <td className="r">{mw(r.load_static_kw)}</td>
                    <td>{why(r.load_binding, r.load_kw)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="caption">{t("mv.limits", {
            vlo: f(d.limits.v_min_pu, 2), vhi: f(d.limits.v_max_pu, 2), lo: f(d.mv_band_pu[0], 2),
            hi: f(d.mv_band_pu[d.mv_band_pu.length - 1], 2), pct: f(d.limits.thermal_limit_pct),
            trafo: t("mv.mva", { v: f(d.trafo_kva / 1000) }),
          })}</p>
          <p className="caption-muted mv-what">{t("mv.what")}</p>
          <div className="answer-actions">
            <button className="btn" onClick={() => setScreen("request")}>{t("mv.newPoint")}</button>
          </div>
        </section>
      </div>
    </div>
  );
}

export function MvRequest() {
  const setScreen = useStore((s) => s.setScreen);
  return (
    <div className="page">
      <div className="page-inner mv-request">
        <NewPoint onClose={() => setScreen("compare")} standalone />
      </div>
    </div>
  );
}
