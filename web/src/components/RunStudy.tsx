/**
 * Study > Run, the study's criteria and the cases kept (findings U10 and U11 of the review of
 * 8-12-2026). A change of the DSO's method used to end at a command to type: here the criteria are
 * a dialog of their own, the run starts from a button and shows how far it is, and every run that
 * ends keeps its report and what it was computed with as a case to go back to.
 */
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Missing, Status } from "./bits";
import { Icon } from "./Icon";
import { MethodProfile } from "./MethodProfile";
import { RoleNote } from "./RoleNote";
import { Bar } from "./Skeleton";
import { toast } from "./Toast";
import { API, apiWrite, useApi } from "../lib/api";
import { useCan } from "../lib/auth";
import { responseRefusal } from "../lib/errors";
import { dateTime, duration, useFmt } from "../lib/format";
import { useT } from "../lib/i18n";
import { log } from "../lib/log";
import { runStanding, useRun } from "../lib/run";
import { useStore } from "../lib/store";

function Loading() {
  return <div className="stack" aria-busy="true"><Bar w="60%" /><Bar /><Bar w="80%" /></div>;
}

interface ProfileDoc {
  profile: Record<string, unknown> | null;
  default: Record<string, unknown>;
  in_use: Record<string, unknown>;
}

/** The criteria a run computes with, in a few rows: the static method and the limits of both studies. */
export function CriteriaSummary() {
  const t = useT();
  const f = useFmt();
  const doc = useApi<ProfileDoc>("/method-profile");
  const ass = useApi<any>("/assumptions");
  if (doc.isError || ass.isError) return <Missing of={[doc, ass]} />;
  if (!doc.data || !ass.data) return <Loading />;
  // the profile saved is what the next run reads; without one, the default method
  const p = (doc.data.profile ?? doc.data.default) as Record<string, any>;
  const a = (key: string): any => (ass.data.assumptions as any[]).find((x) => x.key === key)?.value;
  const band: number[] | undefined = a("mv_voltage_band_pu");
  return (
    <dl className="kv criteria-kv">
      <dt>{t("crit.static")}</dt>
      <dd>
        {t("crit.staticValue", { pv: f(Number(p.pv_factor), 2), rule: t(`mp.rule.${String(p.load_rule)}`) })}
        {p.source ? <span className="caption-muted"> · {String(p.source)}</span> : null}
      </dd>
      <dt>{t("crit.voltage")}</dt>
      <dd>{t("crit.voltageValue", { lo: f(a("v_min_pu"), 2), hi: f(a("v_max_pu"), 2), m: f(a("v_margin_pu"), 2) })}</dd>
      <dt>{t("crit.rise")}</dt>
      <dd>{p.v_rise_limit_pct == null ? t("crit.riseNone") : t("crit.riseValue", { pct: f(Number(p.v_rise_limit_pct), 1) })}</dd>
      <dt>{t("crit.loading")}</dt>
      <dd>{t("crit.loadingValue", { pct: f(Math.min(Number(p.max_loading_pct), Number(a("thermal_limit_pct") ?? 100)), 0) })}</dd>
      {band && band.length === 2 && (
        <><dt>{t("crit.band")}</dt><dd>{t("crit.bandValue", { lo: f(band[0], 2), hi: f(band[1], 2) })}</dd></>
      )}
    </dl>
  );
}

/** Study > Run: what a run computes with, its mode, and while it runs how far it is. */
export function RunSheet({ titleId, onClose, onCriteria, onCases }: {
  titleId: string; onClose: () => void; onCriteria: () => void; onCases: () => void;
}) {
  const t = useT();
  const f = useFmt();
  const lang = useStore((s) => s.lang);
  const qc = useQueryClient();
  const can = useCan("run");
  const q = useRun(true);
  const r = q.data;
  const [quick, setQuick] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);

  const post = async (path: string, body: unknown, started: boolean) => {
    setBusy(true);
    try {
      const res = await apiWrite(path, body);
      if (!res.ok) return toast.error(await responseRefusal(t, res));
      if (started) log.step(t("run.log.started"));
      await qc.invalidateQueries({ queryKey: ["/run"] });
    } catch {
      toast.error(t("ui.offline"));
    } finally {
      setBusy(false);
    }
  };

  if (q.isError) return <div className="sheet frame-sheet"><h2 id={titleId}>{t("run.title")}</h2><Missing of={[q]} /></div>;
  if (!r) return <div className="sheet frame-sheet"><h2 id={titleId}>{t("run.title")}</h2><Loading /></div>;
  const mode = quick ?? r.default_quick;
  const running = r.state === "running";
  const s = runStanding(r);

  return (
    <div className="sheet frame-sheet run-sheet">
      <h2 id={titleId}>{t("run.title")}</h2>
      <p className="caption">{t(r.envelopes ? "run.leadEnvelopes" : "run.lead")}</p>

      <section className="stack" aria-labelledby="run-criteria">
        <div className="row between">
          <h3 id="run-criteria">{t("run.criteria")}</h3>
          <button className="btn ghost small" onClick={onCriteria} disabled={running}>{t("run.changeCriteria")}</button>
        </div>
        <CriteriaSummary />
      </section>

      {running ? (
        <section className="stack" aria-labelledby="run-progress" aria-live="polite">
          <h3 id="run-progress">
            {s.current
              ? t("run.at", { n: f(s.done + 1), total: f(s.total), stage: t(`run.stage.${s.current}`) })
              : t("run.finishing")}
          </h3>
          <progress className="run-bar" value={s.done} max={s.total} aria-label={t("run.progress")} />
          <p className="caption">
            {t("run.elapsed", { time: duration(lang, r.elapsed_s), mode: t(r.quick ? "comp.mode.quick" : "comp.mode.full") })}{" "}
            {s.leftS !== null
              ? t("run.left", { time: duration(lang, s.leftS), last: duration(lang, r.expected_s) })
              : t("run.noEstimate")}
          </p>
          <ol className="run-stages">
            {r.stages.all.map((key) => {
              const done = r.stages.done.includes(key);
              return (
                <li key={key} data-state={done ? "done" : key === s.current ? "now" : "todo"}>
                  <span className="run-stage-mark" aria-hidden="true">{done ? <Icon name="check" size={12} /> : null}</span>
                  {t(`run.stage.${key}`)}
                </li>
              );
            })}
          </ol>
          {r.log.length > 0 && (
            <details className="study-log-more">
              <summary>{t("run.showLog")}</summary>
              <pre className="study-log">{r.log.join("\n")}</pre>
            </details>
          )}
        </section>
      ) : (
        <section className="stack" aria-labelledby="run-mode">
          <h3 id="run-mode">{t("run.mode")}</h3>
          <div className="run-modes" role="radiogroup" aria-labelledby="run-mode">
            {[false, true].map((isQuick) => (
              <label key={String(isQuick)} className="run-mode">
                <input type="radio" name="run-mode" checked={mode === isQuick} disabled={!can.ok}
                  onChange={() => setQuick(isQuick)} />
                <span>
                  <strong>{t(isQuick ? "run.mode.quick" : "run.mode.full")}</strong>
                  <span className="caption-muted">{t(isQuick ? "run.mode.quickNote" : "run.mode.fullNote")}</span>
                </span>
              </label>
            ))}
          </div>
          {r.state === "done" && r.finished && (
            <p className="caption">
              <Icon name="check" size={14} /> {t("run.last", { when: dateTime(lang, r.finished), time: duration(lang, r.seconds) })}
              {r.report && <> <button className="link-btn" onClick={onCases}>{t("run.lastReport", { number: r.report })}</button></>}
            </p>
          )}
          {(r.state === "failed" || r.state === "cancelled") && (
            <div className="stack">
              <Status kind="warning">{t(r.state === "failed" ? "run.failed" : "run.cancelled")}</Status>
              {r.error && <p className="caption"><code>{r.error}</code></p>}
              {r.incomplete && <p className="caption">{t("run.incomplete")}</p>}
              {r.log.length > 0 && (
                <details className="study-log-more">
                  <summary>{t("run.showLog")}</summary>
                  <pre className="study-log">{r.log.join("\n")}</pre>
                </details>
              )}
            </div>
          )}
          {!r.can.ok && r.can.code && <p className="decision-error" role="alert"><Icon name="alert" size={15} />{t(`err.${r.can.code}`)}</p>}
        </section>
      )}

      <div className="decision-actions">
        {running ? (
          <button className="btn ghost" disabled={busy || !can.ok} title={can.reason}
            onClick={() => void post("/run/cancel", {}, false)}>{t("run.stop")}</button>
        ) : (
          <button className="btn" disabled={busy || !can.ok || !r.can.ok} title={can.reason}
            onClick={() => void post("/run", { quick: mode }, true)}>
            <Icon name="play" size={15} />{t("run.start")}
          </button>
        )}
        <button className="btn ghost" onClick={onClose}>{t(running ? "run.closeRunning" : "ui.close")}</button>
      </div>
      <RoleNote action="run" />
    </div>
  );
}

/** The study's criteria: the DSO's static method, to change, and the limits both studies hold. */
export function CriteriaSheet({ titleId, onClose, onRun }: { titleId: string; onClose: () => void; onRun: () => void }) {
  const t = useT();
  return (
    <div className="sheet frame-sheet criteria-sheet">
      <h2 id={titleId}>{t("crit.title")}</h2>
      <p className="caption">{t("crit.lead")}</p>
      <CriteriaSummary />
      <MethodProfile onRun={onRun} />
      <div className="decision-actions">
        <button className="btn" onClick={onClose}>{t("ui.close")}</button>
      </div>
    </div>
  );
}

interface Case {
  number: string;
  computed: string | null;
  files: string[];
  settings?: { method_profile: Record<string, any> | null; years: number[]; orders: number | null; mv_band_pu: number[] | null };
  headline?: { static_kw: number | null; hourly_kw: number | null; chargers: number | null };
  /** the seal of the kept report: who sealed it and when (POST /reports/{number}/seal), and the PDFs
      signed inside where the installation has a report signing key (report/sign.py) */
  seal?: {
    seq: number; digest: string; at: string; by: string; signed?: Record<string, string>; signed_error?: unknown;
    /** each signed copy's PAdES level: "B-B", or "B-T" with a time stamp inside its signature */
    levels?: Record<string, string | null>;
  };
}

/** Who signs the reports inside the PDF: the certificate's subject, and whether it is self-signed. */
interface ReportSigner { subject: string; self_signed: boolean; source: string; not_after: string; sha256: string }

/** The cases kept: every computation of this project's capacity, with its report and its settings. */
export function CasesSheet({ titleId, onClose, onRun }: { titleId: string; onClose: () => void; onRun: () => void }) {
  const t = useT();
  const f = useFmt();
  const lang = useStore((s) => s.lang);
  const q = useApi<{ reports: Case[]; pdf: boolean; signer?: ReportSigner | null }>("/reports");
  const signer = q.data?.signer ?? null;
  const cases = q.data?.reports ?? [];
  const canSeal = useCan("seal_report");
  const seal = async (c: Case) => {
    const r = await apiWrite(`/reports/${c.number}/seal`, {});
    if (!r.ok) return toast.error(await responseRefusal(t, r));
    log.ok(t("case.sealed.log", { number: c.number }));
    await q.refetch();
  };
  const settings = (c: Case): string => {
    const s = c.settings;
    if (!s) return "–";
    const p = s.method_profile;
    const years = s.years?.length ? (s.years.length === 1 ? String(s.years[0]) : t("case.years", { n: f(s.years.length) })) : null;
    return [
      p ? t("case.profile", { pv: f(Number(p.pv_factor), 2), rule: t(`mp.rule.${String(p.load_rule)}`) }) : t("case.profileDefault"),
      years,
      s.orders != null ? t("case.orders", { n: f(s.orders) }) : null,
      s.mv_band_pu && s.mv_band_pu.length === 2 ? t("case.band", { lo: f(s.mv_band_pu[0], 2), hi: f(s.mv_band_pu[1], 2) }) : null,
    ].filter(Boolean).join(" · ");
  };
  return (
    <div className="sheet frame-sheet cases-sheet">
      <h2 id={titleId}>{t("case.title")}</h2>
      <p className="caption">{t("case.lead")}</p>
      {q.isError ? <Missing of={[q]} /> : !q.data ? <Loading /> : cases.length === 0 ? (
        <p className="caption">{t(q.data.pdf ? "case.none" : "case.noPdf")}</p>
      ) : (
        <div className="table-scroll">
          <table className="data cases-table">
            <thead>
              <tr>
                <th scope="col">{t("case.col.computed")}</th>
                <th scope="col" className="r">{t("case.col.static")} <span className="dt-unit">kW</span></th>
                <th scope="col" className="r">{t("case.col.hourly")} <span className="dt-unit">kW</span></th>
                <th scope="col" className="r">{t("case.col.chargers")}</th>
                <th scope="col">{t("case.col.settings")}</th>
                <th scope="col">{t("case.col.report")}</th>
              </tr>
            </thead>
            <tbody>
              {cases.map((c, i) => (
                <tr key={c.number} aria-current={i === 0 ? "true" : undefined}>
                  <th scope="row">
                    {c.computed ? dateTime(lang, c.computed) : "–"}
                    {i === 0 && <span className="row-mark">{t("case.current")}</span>}
                  </th>
                  <td className="r">{c.headline?.static_kw == null ? "–" : f(c.headline.static_kw)}</td>
                  <td className="r">{c.headline?.hourly_kw == null ? "–" : f(c.headline.hourly_kw)}</td>
                  <td className="r">{c.headline?.chargers == null ? "–" : f(c.headline.chargers, 1)}</td>
                  <td>{settings(c)}</td>
                  <td>
                    <span className="case-files">
                      <code>{c.number}</code>
                      {/* Swedish first: the language the report is filed in */}
                      {[...c.files].sort().reverse().map((name) => (
                        <a key={name} href={`${API}/reports/${c.number}/${name}`} download>
                          <Icon name="download" size={13} />{name.endsWith("_sv.pdf") ? "PDF SV" : "PDF EN"}
                        </a>
                      ))}
                    </span>
                    {/* sealed: these bytes are the report, said in the chain of evidence with who said it */}
                    {c.seal ? (
                      <>
                        <span className="caption-muted" title={c.seal.digest}>
                          {t("case.sealed", { by: c.seal.by || "–", when: dateTime(lang, c.seal.at), seq: c.seal.seq })}
                        </span>
                        {/* signed inside the PDF, where the installation had a report signing key */}
                        {c.seal.signed && Object.keys(c.seal.signed).length > 0 && (
                          <span className="case-files">
                            {Object.keys(c.seal.signed).sort().reverse().map((name) => (
                              <a key={name} href={`${API}/reports/${c.number}/signed/${name}`} download
                                title={c.seal?.levels?.[name] ? t("case.signedLevel", { level: c.seal.levels[name] }) : undefined}>
                                <Icon name="download" size={13} />{t(name.endsWith("_sv.pdf") ? "case.signedSv" : "case.signedEn")}
                                {c.seal?.levels?.[name] ? ` · ${c.seal.levels[name]}` : null}
                              </a>
                            ))}
                          </span>
                        )}
                      </>
                    ) : c.files.length > 0 && (
                      <button type="button" className="link-btn" disabled={!canSeal.ok} title={canSeal.reason}
                        onClick={() => void seal(c)}>{t("case.seal")}</button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="caption-muted">{signer
        ? t(signer.self_signed ? "case.signer.self" : "case.signer", { subject: signer.subject, until: dateTime(lang, signer.not_after, false) })
        : t("case.signer.none")}</p>
      <div className="decision-actions">
        <button className="btn ghost" onClick={onRun}><Icon name="play" size={15} />{t("menu.study.run")}</button>
        <button className="btn" onClick={onClose}>{t("ui.close")}</button>
      </div>
    </div>
  );
}
