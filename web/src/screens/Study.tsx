/**
 * A study of many stations, in the workbench (task 2.1 of the technical review of 14-11-2026): its
 * stations with their state, the capacity each can take for generation and consumption, the limit
 * that binds and the margin; the build with its progress; and a run taken through its steps, collect,
 * review, sign, publish and compare, with the files each writes to download. Everything is the study
 * module's own work (api/studies.py), so the command line and this screen write the same files.
 */
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import { Status } from "../components/bits";
import { CheckReport, type Report } from "../components/CheckReport";
import { readCsvFile } from "../lib/decode";
import { DataTable, type Col } from "../components/DataTable";
import { Icon } from "../components/Icon";
import { RoleNote } from "../components/RoleNote";
import { toast } from "../components/Toast";
import { PageSkeleton } from "../components/Skeleton";
import { API, apiWrite, useApi } from "../lib/api";
import { useCan } from "../lib/auth";
import { responseRefusal } from "../lib/errors";
import { useFmt } from "../lib/format";
import { useT } from "../lib/i18n";
import { log } from "../lib/log";
import { buildStanding, RUN_STEPS, runChoices, stepDone, stepReady, type RunStep, type StationRow, type StudyDetail } from "../lib/studies";
import { useStore } from "../lib/store";

const STATE_KIND: Record<string, "good" | "warning" | "critical" | undefined> = { ready: "good", failed: "critical" };

export default function Study({ id }: { id: string }) {
  const t = useT();
  const lang = useStore((s) => s.lang);
  const f = useFmt();
  const qc = useQueryClient();
  const can = useCan("studies");
  const canSign = useCan("sign_study");
  const canOpen = useCan("datasets");
  const [busy, setBusy] = useState<string | null>(null);
  const [picked, setPicked] = useState<string | null>(null);
  const [runId, setRunId] = useState<string | null>(null);
  const [signer, setSigner] = useState("");
  const [findings, setFindings] = useState<string[]>([]);
  const [building, setBuilding] = useState(false);
  const detail = useApi<StudyDetail>(`/studies/${id}`, { refetchMs: building ? 2000 : undefined });
  const d = detail.data;
  const isBuilding = !!d?.study.building;
  if (isBuilding !== building) setBuilding(isBuilding);
  const run = runId ?? d?.runs[0]?.run ?? d?.current_run ?? null;
  const files = useApi<{ files: { path: string; bytes: number }[] }>(
    run && d?.runs.some((r) => r.run === run) ? `/studies/${id}/runs/${run}/files` : null);
  const state = d?.runs.find((r) => r.run === run);
  const ready = d ? d.stations.filter((s) => s.status === "ready").length : 0;

  const refresh = async () => {
    await qc.invalidateQueries({ queryKey: [`/studies/${id}`] });
    if (run) await qc.invalidateQueries({ queryKey: [`/studies/${id}/runs/${run}/files`] });
  };

  // the build runs on its own: say in the output window when it ends, and how it went
  const was = useRef(isBuilding);
  useEffect(() => {
    if (was.current && !isBuilding && d) {
      const failed = d.stations.filter((s) => s.status === "failed").length;
      const built = d.stations.filter((s) => s.status === "ready").length;
      (failed ? log.error : log.ok)(t("study.log.buildEnded", { name: d.study.name, built: f(built), failed: f(failed) }));
    }
    was.current = isBuilding;
  }, [isBuilding, d, t, f]);

  const act = async (what: string, path: string, body: unknown = {}, method: "POST" | "PUT" = "POST", done = true) => {
    setBusy(what);
    try {
      const r = await apiWrite(`/studies/${id}${path}`, body, method);
      if (!r.ok) {
        const why = await responseRefusal(t, r);
        log.error(t("study.log.failed", { step: t(`study.step.${what}`), why }));
        toast.error(why);
        return null;
      }
      const out = await r.json();
      setFindings(Array.isArray(out.findings) ? out.findings : []);
      if (done) log.ok(t("study.log.done", { step: t(`study.step.${what}`), name: d?.study.name ?? id }));
      await refresh();
      return out;
    } catch {
      toast.error(t("ui.offline"));
      return null;
    } finally {
      setBusy(null);
    }
  };

  const [meterReport, setMeterReport] = useState<Report | null>(null);
  const uploadMeters = async (list: FileList | null) => {
    if (!list?.length) return;
    const files: Record<string, string> = {};
    for (const file of Array.from(list)) files[file.name] = (await readCsvFile(file)).text;
    const out = await act("meters", "/meters", { files }, "PUT");
    if (out) setMeterReport(out.report as Report);
  };

  const uploadStatic = async (file: File | undefined) => {
    if (!file) return;
    const out = await act("dsoStatic", "/dso-static", { csv: (await readCsvFile(file)).text }, "PUT");
    if (out) toast.info(t("study.dso.saved", { n: f(out.rows) }));
  };

  const build = async (quick: boolean) => {
    if (await act("build", "/build", { quick, force: false }, "POST", false)) {
      log.step(t("study.log.buildStarted", { name: d?.study.name ?? id }));
      setBuilding(true);
    }
  };

  // a station of a study is opened as a project of its own: its map, its feeders, its requests.
  // The first time its network is kept as a project and built; after that the same project is found.
  const openStation = async (s: StationRow) => {
    setBusy("open");
    try {
      const r = await apiWrite(`/studies/${id}/stations/${s.id}/project`, { quick: s.quick ?? true });
      if (!r.ok) {
        const why = await responseRefusal(t, r);
        log.error(t("study.station.failed", { name: s.name, why }));
        toast.error(why);
        return;
      }
      const out = await r.json();
      log.ok(t(out.created ? "study.station.made" : "study.station.found", { name: s.name }));
      await refresh();
      // the start window has the project's build, its facts and the way in
      useStore.setState({ startPick: out.project.id });
      useStore.getState().setView("start");
    } catch {
      toast.error(t("ui.offline"));
    } finally {
      setBusy(null);
    }
  };

  // a figure and, under it, the limit that binds it: one column where there were two
  const withLimit = (kw: number | null, limit: string | null, more?: string | null) => (kw === null ? "–" : (
    <span className="cell-2">
      <span>{f(kw)}</span>
      {(limit || more) && <small>{[more, limit ? t(`study.limit.${limit}`) : null].filter(Boolean).join(" · ")}</small>}
    </span>
  ));
  const units = (s: StationRow): string | null => {
    const u = s.consumption_units;
    if (!u) return null;
    return t(u.device === "ev" || u.device === "hp" ? `study.units.${u.device}` : "study.units.flat",
      { n: f(u.count), kw: f(u.kw_each, Number.isInteger(u.kw_each) ? 0 : 1) });
  };

  const cols: Col<StationRow>[] = useMemo(() => [
    { key: "name", label: t("study.col.station"), value: (s) => s.name, cell: (s) => <strong>{s.name}</strong> },
    { key: "customers", label: t("study.col.customers"), value: (s) => s.customers, numeric: true,
      cell: (s) => (s.customers === null ? "–" : f(s.customers)) },
    { key: "status", label: t("study.col.state"), value: (s) => s.status, cell: (s) => <StationState s={s} /> },
    { key: "static", label: t("study.col.static"), value: (s) => s.static_kw, numeric: true, unit: "kW",
      cell: (s) => (s.static_kw === null || s.static_kw === undefined ? "–" : f(s.static_kw)) },
    { key: "dso", label: t("study.col.dso"), value: (s) => s.dso_static?.gen_bias_kw ?? null, numeric: true, unit: "kW",
      cell: (s) => (s.dso_static?.gen_bias_kw == null ? "–" : f(s.dso_static.gen_bias_kw, 1)) },
    { key: "gen", label: t("study.col.generation"), value: (s) => s.generation_kw, numeric: true, unit: "kW",
      cell: (s) => withLimit(s.generation_kw, s.generation_limit) },
    { key: "cons", label: t("study.col.consumption"), value: (s) => s.consumption_kw, numeric: true, unit: "kW",
      cell: (s) => withLimit(s.consumption_kw, s.consumption_limit, units(s)) },
    { key: "margin", label: t("study.col.margin"), value: (s) => s.margin_kw, numeric: true, unit: "kW",
      cell: (s) => (s.margin_kw === null ? "–" : f(s.margin_kw)) },
    { key: "seconds", label: t("study.col.seconds"), value: (s) => s.steps.seconds, numeric: true, unit: "s",
      cell: (s) => (s.steps.seconds === null ? "–" : f(Math.round(s.steps.seconds))) },
  ], [t, f]);           // withLimit and units read nothing but t and f

  if (detail.isError) {
    return (
      <div className="page-inner study">
        <p className="decision-error" role="alert"><Icon name="alert" size={15} />{t("study.missing", { id })}</p>
        <button className="btn ghost" onClick={() => useStore.getState().setView("start")}>{t("study.toStart")}</button>
      </div>
    );
  }
  if (!d) return <PageSkeleton blocks={2} />;

  const states = Object.entries(d.study.states).map(([k, n]) => t(`study.state.${k}`, { n: f(n) })).join(" · ");

  return (
    <div className="page-inner study">
      <header className="stack">
        <h1 className="headline">{d.study.name}</h1>
        <p className="headline-sub">
          {t("study.lead", { n: f(d.study.stations) })} {states && <span className="caption-muted">{states}</span>}
        </p>
        <p className="caption-muted">{t("study.where", { folder: d.folder, method: d.study.method_version })}</p>
      </header>

      <div className="study-actions">
        <section className="block stack" aria-labelledby="study-build">
          <div className="block-head">
            <h2 id="study-build">{t("study.build.title")}</h2>
            {isBuilding && <span className="status measured" role="status">{t("study.build.running")}</span>}
          </div>
          <p className="caption">{t("study.build.lead")}</p>
          <div className="answer-actions">
            <button className="btn" disabled={!can.ok || isBuilding || !!busy || d.stations.length === 0} title={can.reason}
              onClick={() => void build(true)}>{t("study.build.quick")}</button>
            <button className="btn ghost" disabled={!can.ok || isBuilding || !!busy || d.stations.length === 0} title={can.reason}
              onClick={() => void build(false)}>{t("study.build.full")}</button>
            {isBuilding && (
              <button className="btn ghost" disabled={!can.ok || !!busy} title={can.reason}
                onClick={() => void act("cancel", "/cancel")}>{t("study.build.stop")}</button>
            )}
            <button className="btn ghost" disabled={!can.ok || isBuilding || !!busy} title={can.reason}
              onClick={() => void act("import", "/import")}>{t("study.build.check")}</button>
          </div>
          {isBuilding && <BuildStanding stations={d.stations} />}
          {d.log.length > 0 && isBuilding && (
            <details className="study-log-more">
              <summary>{t("study.build.log")}</summary>
              <pre className="study-log">{d.log.slice(-8).join("\n")}</pre>
            </details>
          )}
          <RoleNote action="studies" />
        </section>

        <section className="block stack" aria-labelledby="study-meters">
          <div className="block-head"><h2 id="study-meters">{t("study.meters.title")}</h2></div>
          <p className="caption">{t("study.meters.lead")}</p>
          <div className="answer-actions">
            <label className="btn ghost" aria-disabled={!can.ok || isBuilding || !!busy || undefined} title={can.reason}>
              <input type="file" accept=".csv,text/csv" multiple className="sr-only" disabled={!can.ok || isBuilding || !!busy}
                onChange={(e) => { const list = e.currentTarget.files; void uploadMeters(list).finally(() => { e.target.value = ""; }); }} />
              <Icon name="upload" size={15} />{t("study.meters.add")}
            </label>
          </div>
          {meterReport && <CheckReport report={meterReport} />}
        </section>

        <section className="block stack" aria-labelledby="study-dso">
          <div className="block-head"><h2 id="study-dso">{t("study.dso.title")}</h2></div>
          <p className="caption">{t("study.dso.lead")}</p>
          <div className="answer-actions">
            <label className="btn ghost" aria-disabled={!can.ok || isBuilding || !!busy || undefined} title={can.reason}>
              <input type="file" accept=".csv,text/csv" className="sr-only" disabled={!can.ok || isBuilding || !!busy}
                onChange={(e) => { const file = e.currentTarget.files?.[0]; e.currentTarget.value = ""; void uploadStatic(file); }} />
              <Icon name="upload" size={15} />{t("study.dso.add")}
            </label>
          </div>
        </section>
      </div>

      <section className="block stack" aria-labelledby="study-stations">
        <div className="block-head"><h2 id="study-stations">{t("study.stations.title")}</h2></div>
        {d.stations.length === 0 ? (
          <p className="caption">{t("study.stations.none")}</p>
        ) : (
          <>
            <DataTable className="study-table" rows={d.stations} cols={cols} rowKey={(s) => s.id}
              caption={t("study.stations.caption", { n: f(d.stations.length) })} searchLabel={t("study.stations.search")}
              search={d.stations.length > 8} selected={picked} onSelect={(s) => setPicked(s.id)}
              onOpen={(s) => { if (canOpen.ok && !busy) void openStation(s); }} />
            <StationSheet s={d.stations.find((s) => s.id === picked) ?? null} busy={!!busy} can={canOpen}
              onOpen={(s) => void openStation(s)} />
          </>
        )}
        <p className="caption-muted">{t("study.stations.note")}</p>
      </section>

      <section className="block stack" aria-labelledby="study-run">
        <div className="block-head">
          <h2 id="study-run">{t("study.run.title")}</h2>
          <label className="study-run-pick">
            <span>{t("study.run.pick")}</span>
            <select value={run ?? ""} onChange={(e) => setRunId(e.currentTarget.value)}>
              {runChoices(d).map((r) => <option key={r} value={r}>{r}</option>)}
            </select>
          </label>
        </div>
        <ol className="study-steps">
          {RUN_STEPS.map((step) => (
            <RunStepRow key={step} step={step} done={stepDone(state, step)}
              ready={stepReady(state, step, ready, d.runs.filter((r) => r.run !== run && r.collected).length)}
              busy={busy === step} disabled={!!busy || isBuilding || !run || (step === "sign" ? !canSign.ok : !can.ok)}
              title={step === "sign" ? canSign.reason : can.reason} signer={signer} onSigner={setSigner}
              onRun={() => {
                if (!run) return;
                if (step === "sign") void act("sign", `/runs/${run}/sign`, { by: signer.trim() });
                else void act(step, `/runs/${run}/${step}`);
              }} />
          ))}
        </ol>
        {state?.published && (
          <p className="caption">{state.published === "signerad" ? t("study.run.signed") : t("study.run.draft")}</p>
        )}
        {findings.length > 0 && (
          <ul className="study-findings" aria-label={t("study.run.findings")}>
            {findings.map((x, i) => <li key={i}>{x}</li>)}
          </ul>
        )}
        <RoleNote action="sign_study" />
        {files.data && files.data.files.length > 0 && run && (
          <div className="stack">
            <h3>{t("study.files.title")}</h3>
            {state?.collected && (
              <p className="row">
                <a className="btn ghost small" href={`${API}/studies/${id}/runs/${run}/report.pdf?lang=${lang}`} download>
                  <Icon name="download" size={14} />{t("study.reportPdf")}
                </a>
                <a className="btn ghost small" href={`${API}/studies/${id}/runs/${run}/report.docx?lang=${lang}`} download>
                  <Icon name="download" size={14} />{t("study.report")}
                </a>
              </p>
            )}
            <ul className="study-files">
              {files.data.files.map((x) => (
                <li key={x.path}>
                  <a href={`${API}/studies/${id}/runs/${run}/files/${x.path}`} download>
                    <Icon name="download" size={14} />{x.path}
                  </a>
                  <span className="caption-muted num">{f(Math.max(1, Math.round(x.bytes / 1024)))} kB</span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </section>
    </div>
  );
}

/** The build in one line: how many substations are built, which is being built and at what step. */
function BuildStanding({ stations }: { stations: StationRow[] }) {
  const t = useT();
  const f = useFmt();
  const b = buildStanding(stations);
  return (
    <p className="study-standing" role="status">
      <strong>{t("study.build.standing", { done: f(b.done), total: f(b.total) })}</strong>
      {b.current.map((s) => (
        <span key={s.id}>
          {s.steps.running
            ? t("study.build.at", { name: s.name, step: t(`study.buildStep.${s.steps.running}`), done: f(s.steps.done + 1), total: f(s.steps.total) })
            : t("study.build.starting", { name: s.name })}
        </span>
      ))}
      {b.failed > 0 && <span className="danger-text">{t("study.build.failedSoFar", { n: f(b.failed) })}</span>}
      {b.etaS !== null && <span className="caption-muted">{t("study.build.eta", { min: f(Math.max(1, Math.round(b.etaS / 60))) })}</span>}
    </p>
  );
}

/** The substation picked in the table: what opening it does, and the way in. */
function StationSheet({ s, busy, can, onOpen }: {
  s: StationRow | null; busy: boolean; can: { ok: boolean; reason?: string }; onOpen: (s: StationRow) => void;
}) {
  const t = useT();
  if (!s) return <p className="caption-muted">{t("study.station.pick")}</p>;
  const p = s.project;
  const state = !p ? "none" : p.building || p.status === "building" || p.status === "uploaded" ? "building"
    : p.status === "ready" ? "ready" : p.status === "failed" ? "failed" : "building";
  return (
    <div className="station-sheet" role="region" aria-label={s.name}>
      <div className="station-sheet-text">
        <h3>{s.name}</h3>
        <p className="caption">{t(`study.station.lead.${state}`)}</p>
      </div>
      <button className="btn" disabled={busy || !can.ok} title={can.reason} onClick={() => onOpen(s)}>
        <Icon name="twin" size={15} />{t(p ? "study.station.openExisting" : "study.station.open")}
      </button>
    </div>
  );
}

function StationState({ s }: { s: StationRow }) {
  const t = useT();
  const f = useFmt();
  const kind = STATE_KIND[s.status];
  const label = s.status === "building" && s.steps.running
    ? t("study.state.step", { step: t(`study.buildStep.${s.steps.running}`), done: f(s.steps.done), total: f(s.steps.total) })
    : t(`study.state.${s.status}`, { n: "" }).trim();
  return (
    <span className="study-state" title={s.error ?? undefined}>
      {kind ? <Status kind={kind}>{label}</Status> : <span className="status measured">{label}</span>}
    </span>
  );
}

function RunStepRow({ step, done, ready, busy, disabled, title, signer, onSigner, onRun }: {
  step: RunStep; done: boolean; ready: boolean; busy: boolean; disabled: boolean; title?: string;
  signer: string; onSigner: (v: string) => void; onRun: () => void;
}) {
  const t = useT();
  const signerOk = step !== "sign" || /\S.*,\s*\S/.test(signer);
  return (
    <li className="study-step" data-done={done || undefined}>
      <span className="study-step-mark" aria-hidden="true">{done ? <Icon name="check" size={14} /> : null}</span>
      <div className="study-step-body">
        <strong>{t(`study.step.${step}`)}</strong>
        <span className="caption-muted">{t(`study.stepNote.${step}`)}</span>
        {step === "sign" && (
          <label className="study-signer">
            <span>{t("study.sign.by")}</span>
            <input value={signer} onChange={(e) => onSigner(e.currentTarget.value)} placeholder={t("study.sign.placeholder")}
              autoComplete="name" />
          </label>
        )}
      </div>
      <button className={done ? "btn ghost" : "btn"} disabled={disabled || !ready || !signerOk || busy} title={title} onClick={onRun}>
        {busy ? t("study.step.busy") : done ? t("study.step.again") : t(`study.step.${step}`)}
      </button>
    </li>
  );
}
