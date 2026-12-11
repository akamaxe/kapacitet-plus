/**
 * The start window: what one sees on entering, as in the tools a network planner works in every
 * day. The projects on this server as a table, the one picked as a data sheet, and one action to
 * open it. A project is a network with what was computed for it (lib/projects.ts); the one the
 * server is on opens at once, another one restarts the server on its folder and so asks first.
 */
import { lazy, Suspense, useEffect, useMemo, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Chip, Missing, Status } from "../components/bits";
import { DataTable, type Col } from "../components/DataTable";
import { Dialog } from "../components/Dialog";
import { Icon } from "../components/Icon";
import { ProjectFacts, isSynthetic, useKind } from "../components/ProjectFacts";
import { RoleNote } from "../components/RoleNote";
import { PageSkeleton } from "../components/Skeleton";
import { toast } from "../components/Toast";
import { useApi } from "../lib/api";
import type { StudySummary } from "../lib/studies";
import { useCan } from "../lib/auth";
import { responseRefusal } from "../lib/errors";
import { dateTime, useFmt } from "../lib/format";
import { MANUAL } from "../lib/links";
import { useT } from "../lib/i18n";
import { log } from "../lib/log";
import {
  assumptionText, buildProgress, enterWhenBack, forgetRecent, isAssumed, lastScreen, projectFileUrl, projectWrite,
  projectsOf, readRecents, sortProjects, touchRecent, useProjects, type Project,
} from "../lib/projects";
import { useStore, type NetworkDraft } from "../lib/store";
import { useFeatures } from "../lib/features";

const NewProject = lazy(() => import("../components/NewProject"));
const NewStudy = lazy(() => import("../components/NewStudy"));

/** A list this long gets a search field; a shorter one is read at a glance. */
const SEARCH_FROM = 6;

/** How the build stands, in words: the step running, or where and why it stopped. */
function useBuildLine() {
  const t = useT();
  const f = useFmt();
  return (p: Project): string => {
    const b = buildProgress(p.steps);
    if (p.state === "failed") {
      return b.failed ? t("proj.failedAt", { step: t(`proj.step.${b.failed.name}`), error: b.failed.error ?? p.error ?? "" }) : (p.error ?? "");
    }
    if (p.state === "building") {
      return b.running
        ? t("proj.steps", { done: f(b.done), of: f(b.total), step: t(`proj.step.${b.running.name}`) })
        : t("proj.stepsStarting", { of: f(b.total) });
    }
    return "";
  };
}

/** The last lines a build wrote, for a project that is being built or whose build stopped. */
function BuildLog({ id, live }: { id: string; live: boolean }) {
  const t = useT();
  const rec = useApi<{ log?: string[] }>(`/datasets/${id}`, { refetchMs: live ? 3000 : undefined });
  const lines = (rec.data?.log ?? []).filter((ln) => ln.trim()).slice(-8);
  if (lines.length === 0) return null;
  return (
    <details className="proj-log">
      <summary>{t("proj.log")}</summary>
      <pre className="payload" tabIndex={0}>{lines.join("\n")}</pre>
    </details>
  );
}

export default function Start({ onKeys, onAbout }: {
  /** opens the key sheet, which belongs to the frame */
  onKeys: () => void;
  /** opens what the program is, which belongs to the frame too */
  onAbout: () => void;
}) {
  const t = useT();
  const f = useFmt();
  const lang = useStore((s) => s.lang);
  const client = useQueryClient();
  const list = useProjects();
  const role = useCan("datasets");
  // the envelope studies are offered where the envelopes are on (lib/features.ts)
  const envelopesOn = useFeatures().envelopes;
  const kind = useKind();
  const buildLine = useBuildLine();
  const [selected, setSelected] = useState<string | null>(null);
  const [switchTo, setSwitchTo] = useState<Project | null>(null);
  const [switching, setSwitching] = useState(false);
  const [toDelete, setToDelete] = useState<Project | null>(null);
  const [error, setError] = useState<string | null>(null);
  // the list, or the steps that make a project (opened on a project file when one was chosen)
  const [making, setMaking] = useState<{ file: File | null; draft?: NetworkDraft } | null>(null);
  // the search found a project: it is the one picked on arriving
  const pick = useStore((st) => st.startPick);
  useEffect(() => {
    if (!pick) return;
    useStore.setState({ startPick: null });
    setMaking(null);
    setSelected(pick);
  }, [pick]);
  // the File menu asked for a new project, or for one from a file its reader chose: begin it once
  const intent = useStore((st) => st.startIntent);
  useEffect(() => {
    if (!intent) return;
    useStore.setState({ startIntent: null });
    if (intent.study) setMakingStudy(true);
    else if (role.ok) setMaking({ file: intent.file, draft: intent.draft });
  }, [intent, role.ok]);
  const [makingStudy, setMakingStudy] = useState(false);
  const studies = useApi<{ folder: string; items: StudySummary[] }>("/studies");
  const [studyPick, setStudyPick] = useState<string | null>(null);
  // projects or studies on show: both kinds of work above the fold (finding U17 of the review of 8-12-2026)
  const [tab, setTab] = useState<"projects" | "studies">("projects");
  const studyRole = useCan("studies");

  const projects = useMemo(() => (list.data ? sortProjects(projectsOf(list.data), readRecents()) : []), [list.data]);
  const picked = projects.find((p) => p.id === selected) ?? projects.find((p) => p.current) ?? projects[0] ?? null;
  const supervised = !!list.data?.supervised;

  // the server comes back on the other project: the workbench loads anew once /health says so
  useEffect(() => {
    if (!switching || !switchTo) return;
    return enterWhenBack(switchTo.id);
  }, [switching, switchTo]);

  const refresh = () => client.invalidateQueries({ queryKey: ["/datasets"] });

  // a build that ends while the list is on show says how it ended in the output window
  const states = useRef(new Map<string, string>());
  useEffect(() => {
    for (const p of projects) {
      const was = states.current.get(p.id);
      if (was === "building" && p.state === "ready") {
        log.ok(t(isAssumed(p.summary) ? "log.build.readyAssumed" : "log.build.ready", { name: p.name }));
        for (const a of p.summary.assumptions.filter((x) => x.weighty)) log.step(assumptionText(t, f, a));
        if (p.summary.report) log.step(t("log.build.report", { number: p.summary.report }));
      }
      if (was === "building" && p.state === "failed") log.error(buildLine(p) ? t("log.build.failed", { name: p.name, why: buildLine(p) }) : t("log.build.failedPlain", { name: p.name }));
      states.current.set(p.id, p.state);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projects]);

  const open = (p: Project) => {
    if (p.state !== "ready") return;
    if (p.current) {
      touchRecent(p.id);
      useStore.getState().setScreen(lastScreen());
      return;
    }
    if (!supervised || !role.ok) return;
    setError(null);
    setSwitchTo(p);
  };

  const confirmSwitch = async () => {
    if (!switchTo) return;
    setError(null);
    const r = await projectWrite(switchTo.id, "activate");
    if (!r) return setError(t("ui.offline"));
    if (!r.ok) return setError(await responseRefusal(t, r));
    log.info(t("log.switching", { name: switchTo.name }));
    setSwitching(true);
  };

  const act = async (p: Project, action: "build" | "cancel" | "envelopes") => {
    const r = await projectWrite(p.id, action);
    if (!r?.ok) return toast.error(r ? await responseRefusal(t, r) : t("ui.offline"));
    log.info(t(action === "build" ? "log.build.start" : action === "envelopes" ? "log.build.envelopes" : "log.build.stop", { name: p.name }));
    await refresh();
  };

  const confirmDelete = async () => {
    if (!toDelete) return;
    const p = toDelete;
    const r = await projectWrite(p.id, "delete");
    setToDelete(null);
    if (!r?.ok) return toast.error(r ? await responseRefusal(t, r) : t("ui.offline"));
    forgetRecent(p.id);
    if (selected === p.id) setSelected(null);
    await refresh();
    toast.info(t("proj.deleted", { name: p.name }));
  };

  const tour = () => {
    useStore.getState().setScreen(lastScreen());
    useStore.getState().setTour(0);
  };

  const cols: Col<Project>[] = [
    {
      key: "name",
      label: t("start.col.name"),
      value: (p) => p.name,
      cell: (p) => (
        <span className="proj-name">
          <strong>{p.name}</strong>
          {p.current && <Status kind="good">{t("proj.inUse")}</Status>}
          {isSynthetic(p) && <Chip kind="synthetic" />}
          {p.summary.medium_voltage && <span className="row-mark">{t("proj.mv")}</span>}
        </span>
      ),
    },
    { key: "customers", label: t("start.col.customers"), value: (p) => p.customers, numeric: true, cell: (p) => (p.customers === null ? "–" : f(p.customers)) },
    { key: "trafo", label: t("start.col.trafo"), value: (p) => p.summary.trafo_type },
    // what a project is opened for: the solar it takes by each study, medians over the adoption orders
    { key: "static", label: t("start.col.static"), unit: "kW", numeric: true, value: (p) => p.summary.static_kw,
      cell: (p) => (p.summary.static_kw == null ? "–" : f(p.summary.static_kw)) },
    { key: "hourly", label: t("start.col.hourly"), unit: "kW", numeric: true, value: (p) => p.summary.hourly_kw,
      cell: (p) => (p.summary.hourly_kw == null ? "–" : f(p.summary.hourly_kw)) },
    // the gain as the capacity screen says it: the median over the adoption orders, with their range
    { key: "gain", label: t("start.col.gain"), unit: "%", numeric: true, value: (p) => p.summary.gain_pct?.median ?? null,
      cell: (p) => {
        const g = p.summary.gain_pct;
        if (!g) return "–";
        const sign = (v: number) => (v > 0.05 ? "+" : "");
        return <span className="num" title={t("start.col.gainNote", { lo: f(g.lo), hi: f(g.hi), n: g.n })}>
          {sign(g.median)}{f(g.median)}<span className="caption-muted"> ({f(g.lo)}–{f(g.hi)})</span></span>;
      } },
    {
      key: "results",
      label: t("start.col.results"),
      value: (p) => p.summary.computed_at ?? p.state,
      cell: (p) =>
        p.state === "ready" ? (
          <span className="num">
            {p.summary.computed_at ? dateTime(lang, p.summary.computed_at, false) : t("proj.state.ready")}
            {p.quick ? <span className="caption-muted"> · {t("proj.quick")}</span> : null}
            {isAssumed(p.summary) ? <span className="caption-muted"> · {t("proj.assumedShort")}</span> : null}
          </span>
        ) : p.state === "failed" ? (
          <Status kind="critical">{t("proj.state.failed")}</Status>
        ) : (
          <span className="status measured">{t(`proj.state.${p.state}`)}</span>
        ),
    },
  ];

  const ready = picked?.state === "ready";
  const canSwitch = supervised && role.ok && !switching;

  return (
    <div className="start">
      <aside className="start-side" aria-label={t("start.side")}>
        <h2>{t("start.title")}</h2>
        <div className="start-actions">
          <button className="btn ghost" aria-pressed={making !== null} disabled={!role.ok} title={role.reason} onClick={() => { setMakingStudy(false); setMaking({ file: null }); }}>
            <Icon name="plus" size={16} />{t("start.new")}
          </button>
          <button className="btn ghost" aria-pressed={makingStudy} disabled={!studyRole.ok} title={studyRole.reason}
            onClick={() => { setMaking(null); setMakingStudy(true); }}>
            <Icon name="plus" size={16} />{t("start.newStudy")}
          </button>
          <label className="btn ghost" aria-disabled={!role.ok || undefined} title={role.reason}>
            <input type="file" accept=".zip,application/zip" className="sr-only" disabled={!role.ok}
              onChange={(e) => { const file = e.currentTarget.files?.[0] ?? null; e.currentTarget.value = ""; if (file) setMaking({ file }); }} />
            <Icon name="folder" size={16} />{t("start.openFile")}
          </label>
        </div>
        <nav aria-label={t("start.help")}>
          <h3>{t("start.help")}</h3>
          <ul className="start-links">
            {projects.some((p) => p.current && p.state === "ready") && (
              <li><button onClick={tour}>{t("tour.start")}</button></li>
            )}
            <li><button onClick={onKeys} aria-haspopup="dialog">{t("keys.title")}<kbd>?</kbd></button></li>
            <li><a href={MANUAL} target="_blank" rel="noopener noreferrer">{t("start.manual")}</a></li>
            <li><button onClick={onAbout} aria-haspopup="dialog">{t("menu.help.about")}</button></li>
          </ul>
        </nav>
      </aside>

      <div className="page">
        {makingStudy ? (
          <Suspense fallback={<PageSkeleton blocks={1} />}>
            <NewStudy onCancel={() => setMakingStudy(false)}
              onDone={(id) => { setMakingStudy(false); void studies.refetch(); useStore.getState().openStudy(id); }} />
          </Suspense>
        ) : making ? (
          <Suspense fallback={<PageSkeleton blocks={1} />}>
            <NewProject
              key={making.draft ? `draft:${making.draft.name}:${making.draft.files.lines?.length ?? 0}`
                : making.file ? `file:${making.file.name}:${making.file.size}` : "new"}
              initialFile={making.file}
              initialDraft={making.draft}
              onCancel={() => setMaking(null)}
              onDone={(rec) => { setMaking(null); setSelected(rec.id); void refresh(); }}
            />
          </Suspense>
        ) : (
        <div className="page-inner start-main">
          <header className="stack">
            <h1 className="headline">{t(tab === "studies" ? "start.studies" : "start.projects")}</h1>
            <p className="headline-sub">{t(tab === "studies" ? "start.studiesLead" : "start.lead")}</p>
            {/* both kinds of work above the fold: a project (one station) and a study (many) */}
            <div className="seg start-tabs" role="group" aria-label={t("start.tabs")}>
              <button type="button" aria-pressed={tab === "projects"} onClick={() => setTab("projects")}>
                {t("start.tab.projects", { n: f(projects.length) })}
              </button>
              <button type="button" aria-pressed={tab === "studies"} onClick={() => setTab("studies")}>
                {t("start.tab.studies", { n: studies.data ? f(studies.data.items.length) : "–" })}
              </button>
            </div>
          </header>

          {tab === "studies" ? (
            <StudyList data={studies.data} error={studies.isError} picked={studyPick} onPick={setStudyPick} bare />
          ) : list.isError ? <Missing of={[list]} /> : !list.data ? <PageSkeleton blocks={1} /> : (
            <>
              <DataTable
                className="start-table"
                rows={projects}
                cols={cols}
                rowKey={(p) => p.id}
                caption={t("start.caption", { n: f(projects.length) })}
                searchLabel={t("start.search")}
                search={projects.length > SEARCH_FROM}
                selected={picked?.id ?? null}
                onSelect={(p) => setSelected(p.id)}
                onOpen={open}
              />

              {picked && (
                <section className="block proj-detail" aria-labelledby="proj-title">
                  <div className="block-head">
                    <h2 id="proj-title">{picked.name}</h2>
                    <span className="proj-states">
                      {picked.current ? <Status kind="good">{t("proj.inUse")}</Status>
                        : picked.state === "failed" ? <Status kind="critical">{t("proj.state.failed")}</Status>
                        : picked.state === "ready" && isAssumed(picked.summary) ? null
                        : <span className="status measured">{t(`proj.state.${picked.state}`)}</span>}
                      {picked.state === "ready" && isAssumed(picked.summary) && (
                        <Status kind="warning">{t("proj.state.readyAssumed")}</Status>
                      )}
                    </span>
                  </div>
                  <p className="caption">{kind(picked)}</p>
                  {(picked.state === "building" || picked.state === "failed") && (
                    <p className={picked.state === "failed" ? "decision-error" : "caption"} role="status">
                      {picked.state === "failed" && <Icon name="alert" size={15} />}{buildLine(picked)}
                    </p>
                  )}
                  {!picked.reference && (picked.state === "building" || picked.state === "failed") && (
                    <BuildLog id={picked.id} live={picked.state === "building"} />
                  )}
                  <ProjectFacts p={picked} />

                  <div className="answer-actions proj-actions">
                    <button
                      className="btn"
                      disabled={!ready || (!picked.current && !canSwitch)}
                      title={!picked.current ? role.reason : undefined}
                      onClick={() => open(picked)}
                    >
                      {t("proj.open")}
                    </button>
                    {!picked.reference && (picked.state === "failed" || picked.state === "waiting") && (
                      <button className="btn ghost" disabled={switching || !role.ok} title={role.reason} onClick={() => void act(picked, "build")}>
                        {t("proj.rebuild")}
                      </button>
                    )}
                    {/* the second part of a build, where the envelopes are on: never the project in use,
                        whose folder the server reads */}
                    {envelopesOn && !picked.reference && picked.state === "ready" && picked.summary.envelopes === false && (
                      <button className="btn ghost" disabled={switching || picked.current || !role.ok}
                        title={picked.current ? t("proj.envelopesInUse") : role.reason}
                        aria-describedby={picked.current ? "envelopes-why" : undefined} onClick={() => void act(picked, "envelopes")}>
                        {t("proj.envelopes")}
                      </button>
                    )}
                    {picked.state === "building" && (
                      <button className="btn ghost" disabled={!role.ok} title={role.reason} onClick={() => void act(picked, "cancel")}>
                        {t("proj.stop")}
                      </button>
                    )}
                    {!picked.reference && picked.state !== "building" && (
                      <MeterUpload id={picked.id} disabled={switching || !role.ok} title={role.reason}
                        onDone={() => void refresh()} />
                    )}
                    {picked.state !== "empty" && (
                      <a className="btn ghost" href={projectFileUrl(picked.id)} download>
                        <Icon name="download" size={15} />{t("proj.export")}
                      </a>
                    )}
                    {!picked.reference && !picked.current && picked.state !== "building" && (
                      <button className="btn ghost danger" disabled={switching || !role.ok} title={role.reason} onClick={() => setToDelete(picked)}>
                        {t("proj.delete")}
                      </button>
                    )}
                  </div>
                  <RoleNote action="datasets" />
                  {envelopesOn && !picked.reference && picked.state === "ready" && picked.summary.envelopes === false && picked.current && (
                    <p className="caption-muted" id="envelopes-why">{t("proj.envelopesInUse")}</p>
                  )}
                  {!ready && picked.state !== "empty" && <p className="caption-muted">{t("proj.notReady")}</p>}
                  {ready && !picked.current && !supervised && <p className="caption-muted">{t("proj.unsupervised")}</p>}
                  {picked.current && !picked.reference && <p className="caption-muted">{t("proj.shared")}</p>}
                </section>
              )}
            </>
          )}

        </div>
        )}
      </div>

      <Dialog open={switchTo !== null} onClose={() => { if (!switching) setSwitchTo(null); }} labelledBy="proj-switch-title" width={480}>
        {switchTo && (
          <div className="sheet">
            <h2 id="proj-switch-title">{t("proj.switch.title", { name: switchTo.name })}</h2>
            <p>{t("proj.switch.body")}</p>
            {switching ? <p role="status">{t("proj.switching", { name: switchTo.name })}</p> : (
              <div className="decision-actions">
                <button className="btn ghost" onClick={() => setSwitchTo(null)}>{t("ui.cancel")}</button>
                <button className="btn" onClick={() => void confirmSwitch()}>{t("proj.open")}</button>
              </div>
            )}
            {error && <p className="decision-error" role="alert"><Icon name="alert" size={15} />{error}</p>}
          </div>
        )}
      </Dialog>

      <Dialog open={toDelete !== null} onClose={() => setToDelete(null)} labelledBy="proj-delete-title" width={460}>
        {toDelete && (
          <div className="sheet">
            <h2 id="proj-delete-title">{t("proj.delete.title", { name: toDelete.name })}</h2>
            <p>{t("proj.delete.body")}</p>
            <div className="decision-actions">
              <button className="btn ghost" onClick={() => setToDelete(null)}>{t("ui.cancel")}</button>
              <button className="btn ghost danger" onClick={() => void confirmDelete()}>{t("proj.delete.go")}</button>
            </div>
          </div>
        )}
      </Dialog>
    </div>
  );
}

/** The DSO's studies of many stations (GET /studies): each opens in the study view, read from its
 *  folder, so no server restart is needed. */
function StudyList({ data, error, picked, onPick, bare = false }: {
  data?: { folder: string; items: StudySummary[] }; error: boolean; picked: string | null; onPick: (id: string) => void;
  /** under the start window's own heading (its tab): no heading of its own */
  bare?: boolean;
}) {
  const t = useT();
  const f = useFmt();
  const open = (s: StudySummary) => useStore.getState().openStudy(s.id);
  const cols: Col<StudySummary>[] = [
    { key: "name", label: t("start.studies.col.name"), value: (s) => s.name, cell: (s) => <strong>{s.name}</strong> },
    { key: "stations", label: t("start.studies.col.stations"), value: (s) => s.stations, numeric: true,
      cell: (s) => f(s.stations ?? 0) },
    { key: "ready", label: t("start.studies.col.ready"), value: (s) => s.states?.ready ?? 0, numeric: true,
      cell: (s) => f(s.states?.ready ?? 0) },
    { key: "run", label: t("start.studies.col.run"), value: (s) => s.last_run ?? "",
      cell: (s) => (s.building ? <span className="status measured">{t("start.studies.building")}</span> : s.last_run ?? "–") },
  ];
  const chosen = data?.items.find((s) => s.id === picked) ?? null;
  return (
    <section className={bare ? "stack" : "block stack start-studies"} aria-labelledby={bare ? undefined : "studies-title"}
      aria-label={bare ? t("start.studies") : undefined}>
      {!bare && <div className="block-head"><h2 id="studies-title">{t("start.studies")}</h2></div>}
      {!bare && <p className="caption">{t("start.studiesLead")}</p>}
      {error ? <p className="caption-muted">{t("start.studies.unreadable")}</p> : !data ? null : data.items.length === 0 ? (
        <p className="caption-muted">{t("start.studies.none", { folder: data.folder })}</p>
      ) : (
        <>
          <DataTable className="start-table" rows={data.items} cols={cols} rowKey={(s) => s.id}
            caption={t("start.studies.caption", { n: f(data.items.length), folder: data.folder })}
            searchLabel={t("start.studies.search")} search={data.items.length > SEARCH_FROM}
            selected={picked} onSelect={(s) => onPick(s.id)} onOpen={open} />
          <div className="answer-actions">
            <button className="btn" disabled={!chosen || !!chosen.error} onClick={() => chosen && open(chosen)}>{t("start.studies.open")}</button>
          </div>
        </>
      )}
    </section>
  );
}

/** Meter readings for a project (PUT /datasets/{id}/meters): any shape the reader takes, checked at
 *  once; its next build uses them, so the card says to build it again. */
function MeterUpload({ id, disabled, title, onDone }: { id: string; disabled: boolean; title?: string; onDone: () => void }) {
  const t = useT();
  const f = useFmt();
  const upload = async (list: FileList | null) => {
    if (!list?.length) return;
    const { readCsvFile } = await import("../lib/decode");
    const { apiWrite } = await import("../lib/api");
    const { responseRefusal } = await import("../lib/errors");
    const files: Record<string, string> = {};
    for (const file of Array.from(list)) files[file.name] = (await readCsvFile(file)).text;
    const r = await apiWrite(`/datasets/${id}/meters`, { files }, "PUT");
    if (!r.ok) return toast.error(await responseRefusal(t, r));
    const out = (await r.json()) as { files: string[]; report: { usable: boolean; findings: { severity: string }[] } };
    const problems = out.report.findings.filter((x) => x.severity !== "note").length;
    (out.report.usable ? log.ok : log.error)(t(out.report.usable ? "proj.metersSaved" : "proj.metersRefused",
      { n: f(out.files.length), problems: f(problems) }));
    (out.report.usable ? toast.info : toast.error)(t(out.report.usable ? "proj.metersSaved" : "proj.metersRefused",
      { n: f(out.files.length), problems: f(problems) }));
    onDone();
  };
  return (
    <label className="btn ghost" aria-disabled={disabled || undefined} title={title}>
      <input type="file" accept=".csv,text/csv" multiple className="sr-only" disabled={disabled}
        onChange={(e) => { const list = e.currentTarget.files; void upload(list).finally(() => { e.target.value = ""; }); }} />
      <Icon name="upload" size={15} />{t("proj.metersAdd")}
    </label>
  );
}
