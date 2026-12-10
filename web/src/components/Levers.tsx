/**
 * What a setting gives without building anything (V6 of the review of 8-12-2026): the power factor a
 * DSO requires of new inverters, the brief overloads of the transformer its criteria admit, and timers
 * that spread the night charging. A result only this kind of study gives cheaply, so it stands as a
 * region of its own instead of two lines of the sensitivity table; every figure is read from
 * results/tornado.json and results/consumption.json (lib/levers.ts), with the data's own sign.
 */
import { levers, tornadoLevel, type ChargingDoc, type Lever, type TornadoDoc } from "../lib/levers";
import { useFmt } from "../lib/format";
import { useT } from "../lib/i18n";

export function LeversRegion({ tornado, consumption }: { tornado: TornadoDoc | null | undefined; consumption: ChargingDoc | null | undefined }) {
  const t = useT();
  const f = useFmt();
  const rows = levers(tornado, consumption);
  if (!rows.length) return null;
  const value = (r: Lever, v: number) => (r.unit === "kw" ? t("lev.kw", { v: f(v) }) : t("lev.chargers", { v: f(v, 1) }));
  const change = (r: Lever) => {
    if (r.pct == null) return "–";
    const sign = r.pct > 0.05 ? "+" : r.pct < -0.05 ? "−" : "";
    return t("lev.pct", { v: `${sign}${f(Math.abs(r.pct), 1)}` });
  };
  const end = (r: Lever) => {
    if (r.end == null) return "–";
    if (r.baseEnd != null && Math.abs(r.baseEnd - r.end) > 1e-9) return t("lev.endMoves", { a: f(r.baseEnd, 2), b: f(r.end, 2) });
    return t("lev.end", { v: f(r.end, 2) });
  };
  return (
    <section className="region" id="levers">
      <div className="region-head">
        <div className="region-title">
          <h2>{t("lev.title")}</h2>
          <p className="caption">{t("lev.lead", { order: tornado?.order ?? "–" })}</p>
        </div>
      </div>
      <table className="data">
        <caption className="sr-only">{t("lev.title")}</caption>
        <thead>
          <tr>
            <th>{t("lev.col.setting")}</th><th className="r">{t("lev.col.without")}</th>
            <th className="r">{t("lev.col.with")}</th><th className="r">{t("lev.col.change")}</th>
            <th className="r">{t("lev.col.end")}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={`${r.key}-${r.level ?? ""}`}>
              <td>{t(`lev.row.${r.key}`, { level: r.level ? tornadoLevel(t, r.level, f) : "" })}</td>
              <td className="r">{value(r, r.base)}</td>
              <td className="r">{value(r, r.value)}</td>
              <td className="r">{change(r)}</td>
              <td className="r">{end(r)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="caption-muted">{t("lev.why")}</p>
    </section>
  );
}
