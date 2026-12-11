/**
 * A new project, in three steps: where its network comes from, what the check says of it, and how
 * to build it. The network comes from a DSO's export (the contract's CSV files), from one of the
 * example networks (pandapower's LV benchmarks, synthetic) or from a project file; whichever it
 * is, its tables go through POST /check and then POST /datasets, the one door there is.
 *
 * The build runs in its own process on the server and takes minutes or longer, so these steps end
 * when it starts: the project list shows how it goes, and it can be opened when it is done.
 */
import { useEffect, useRef, useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Chip } from "./bits";
import { CableNames } from "./CableNames";
import { CheckReport, type Report } from "./CheckReport";
import { Icon } from "./Icon";
import { RoleNote } from "./RoleNote";
import { toast } from "./Toast";
import { API, apiWrite, getJSON, useApi } from "../lib/api";
import { useCan } from "../lib/auth";
import { namesOf, withTranslations } from "../lib/cableTypes";
import { decodedAs, readCsvFile, type Encoding } from "../lib/decode";
import { refusalOf, refusalText, responseRefusal } from "../lib/errors";
import { useFmt } from "../lib/format";
import { useT } from "../lib/i18n";
import type { RawNet } from "../lib/projects";
import { useEditor } from "../lib/editor";
import { useStore, type NetworkDraft } from "../lib/store";

/** Where the network of a new project comes from, as POST /datasets takes it. */
export interface OriginIn {
  /** "edit": a network drawn or changed in the network editor, from the project `name` says */
  kind: "csv" | "template" | "project_file" | "edit";
  template?: string;
  name?: string;
  synthetic?: boolean;
}

type Files = Record<string, string>;

/** What the user chose about the export's shortcomings at the check (POST /check's `options`). */
export interface CheckOptions {
  /** build the cable types the library does not know as the site's default cable */
  default_cable?: boolean;
}

/**
 * The last step, also offered under a check on the method screen: name the project, choose how
 * much to compute, and start its build.
 */
export function CreateProjectForm({ files, origin, defaultName, onCreated, before, decoded, options, siteHint, mv }: {
  /** where the export puts its transformer (the check's site_hint): the site the form offers */
  siteHint?: { lat: number; lon: number } | null;
  /** a medium-voltage example: no site to place (it takes the reference site's weather), no tables */
  mv?: boolean;
  files: Files;
  origin: OriginIn;
  /** how each table was read (lib/decode.ts): the ones not in UTF-8 are said in the report */
  decoded?: Record<string, Encoding>;
  /** what the check was told: the build applies the same */
  options?: CheckOptions;
  defaultName?: string;
  onCreated?: (rec: RawNet) => void;
  /** an action that comes before the form's own in its row (the steps' Back) */
  before?: ReactNode;
}) {
  const t = useT();
  const client = useQueryClient();
  const [name, setName] = useState(defaultName ?? "");
  const [quick, setQuick] = useState(true);
  // where it is: the transformer's position when the export gives one, or typed; the bidding zone is
  // always chosen, never guessed. Left empty, the reference site's weather and prices, said so
  const [lat, setLat] = useState(siteHint ? String(Math.round(siteHint.lat * 1e5) / 1e5) : "");
  const [lon, setLon] = useState(siteHint ? String(Math.round(siteHint.lon * 1e5) / 1e5) : "");
  const [zone, setZone] = useState("");
  const placed = lat.trim() !== "" || lon.trim() !== "";
  const siteReady = !placed || (Number.isFinite(Number(lat)) && Number.isFinite(Number(lon)) && lat.trim() !== "" && lon.trim() !== "" && zone !== "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const role = useCan("datasets");

  const create = async () => {
    setBusy(true);
    setError(null);
    const r = await apiWrite("/datasets", {
      name: name.trim() || t("new.defaultName"), files, quick, origin,
      decoded_as: decodedAs(decoded ?? {}), options: options ?? {},
      site: placed && !mv ? { name: name.trim(), lat: Number(lat), lon: Number(lon), zone } : null,
    }).catch(() => null);
    setBusy(false);
    if (!r) return setError(t("ui.offline"));
    if (!r.ok) return setError(await responseRefusal(t, r));
    const rec = (await r.json()) as RawNet;
    await client.invalidateQueries({ queryKey: ["/datasets"] });
    toast.info(t("new.created", { name: rec.name }));
    onCreated?.(rec);
  };

  return (
    <div className="stack new-form">
      <label className="field-inline new-name">
        <span>{t("new.name")}</span>
        <input value={name} maxLength={80} placeholder={t("new.defaultName")} onChange={(e) => setName(e.target.value)} />
      </label>
      <div className="seg" role="group" aria-label={t("new.howMuch")}>
        <button type="button" aria-pressed={quick} onClick={() => setQuick(true)}>{t("new.quick")}</button>
        <button type="button" aria-pressed={!quick} onClick={() => setQuick(false)}>{t("new.full")}</button>
      </div>
      <p className="caption">{t(quick ? (mv ? "new.quickNote.mv" : "new.quickNote") : (mv ? "new.fullNote.mv" : "new.fullNote"))}</p>
      {mv ? <p className="caption-muted">{t("new.mv.site")}</p> : (
      <fieldset className="stack new-site">
        <legend>{t("new.site.title")}</legend>
        <p className="caption">{t(siteHint ? "new.site.fromExport" : "new.site.lead")}</p>
        <div className="new-site-row">
          <label className="field-inline"><span>{t("new.site.lat")}</span>
            <input inputMode="decimal" value={lat} placeholder="59.33" onChange={(e) => setLat(e.target.value)} /></label>
          <label className="field-inline"><span>{t("new.site.lon")}</span>
            <input inputMode="decimal" value={lon} placeholder="18.06" onChange={(e) => setLon(e.target.value)} /></label>
          <label className="field-inline"><span>{t("new.site.zone")}</span>
            <select value={zone} onChange={(e) => setZone(e.target.value)} aria-describedby="new-site-why">
              <option value="">{t("new.site.zoneChoose")}</option>
              {["SE1", "SE2", "SE3", "SE4"].map((z) => <option key={z} value={z}>{z}</option>)}
            </select></label>
        </div>
        <p className="caption-muted" id="new-site-why">{t(placed ? "new.site.note" : "new.site.reference")}</p>
      </fieldset>
      )}
      <div className="answer-actions">
        {before}
        <button className="btn" disabled={busy || !role.ok || (!mv && !siteReady)} title={role.reason} onClick={() => void create()}>
          {busy ? t("new.creating") : t("new.create")}
        </button>
      </div>
      <RoleNote action="datasets" />
      {error && <p className="decision-error" role="alert"><Icon name="alert" size={15} />{error}</p>}
    </div>
  );
}

interface Template {
  id: string;
  name: string;
  customers: number;
  trafo_kva: number;
  /** a medium-voltage network: built from pandapower directly, not through the low-voltage contract */
  medium_voltage?: boolean;
  kv?: number;
}

type Source = "csv" | "template" | "file" | "draw";
const SOURCES: Source[] = ["csv", "template", "file", "draw"];
const STEPS = ["source", "check", "build"] as const;

interface Draft {
  files: Files;
  /** how each table was read; a project file's and an example's are UTF-8 */
  decoded: Record<string, Encoding>;
  options: CheckOptions;
  origin: OriginIn;
  /** the name the project is offered, which the last step lets the user change */
  name: string;
  /** what the network is, said above its report */
  label: string;
  /** cable names translated at the check: name to catalogue type, written into cable_types.csv */
  cables: Record<string, string>;
  /** a medium-voltage example: no check (its network is not in the contract) and no site */
  mv?: boolean;
}

/** The tables as they are sent: the export's own, with the check's translation of cable names. */
function sent(d: Draft): Files {
  const table = withTranslations(d.files.cable_types, d.cables);
  return table === undefined ? d.files : { ...d.files, cable_types: table };
}

export default function NewProject({ onDone, onCancel, initialFile, initialDraft }: {
  /** the project was made and its build started */
  onDone: (rec: RawNet) => void;
  onCancel: () => void;
  /** a project file chosen from the start column: the steps open on it */
  initialFile?: File | null;
  /** a network from the editor: the steps open on its check, as on any export's */
  initialDraft?: NetworkDraft;
}) {
  const t = useT();
  const f = useFmt();
  const role = useCan("check");
  const contract = useApi<{ tables: { name: string }[] }>("/contract");
  const [source, setSource] = useState<Source>(initialFile ? "file" : "csv");
  const templates = useApi<{ templates: Template[] }>(source === "template" ? "/templates" : null);
  const [templateId, setTemplateId] = useState<string | null>(null);
  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [report, setReport] = useState<Report | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [ignored, setIgnored] = useState<string[]>([]);
  const heading = useRef<HTMLHeadingElement>(null);
  const names = (contract.data?.tables ?? []).map((tb) => tb.name);

  // each step is a new place: its heading takes the focus, so a screen reader says where it is
  useEffect(() => {
    heading.current?.focus({ preventScroll: true });
  }, [step]);

  const check = async (next: Draft) => {
    setBusy(true);
    setError(null);
    // at once, so a choice made on the report (the default cable) shows before the new report arrives
    setDraft(next);
    try {
      const r = await apiWrite("/check", { files: sent(next), decoded_as: decodedAs(next.decoded), options: next.options });
      const body = await r.json();
      if (!r.ok) {
        setError(refusalText(t, refusalOf(body), String(r.status)));
        return;
      }
      setReport(body as Report);
      setStep(2);
    } catch {
      setError(t("ui.offline"));
    } finally {
      setBusy(false);
    }
  };

  const fromCsv = async (list: FileList | null) => {
    if (!list?.length) return;
    const files: Files = {};
    const decoded: Record<string, Encoding> = {};
    const skipped: string[] = [];
    for (const file of Array.from(list)) {
      const name = file.name.toLowerCase().replace(/\.csv$/, "");
      if (names.includes(name)) {
        // as bytes: file.text() would read a Windows-1252 export as UTF-8 and lose å, ä and ö unsaid
        const read = await readCsvFile(file);
        files[name] = read.text;
        decoded[name] = read.encoding;
      } else skipped.push(file.name);
    }
    setIgnored(skipped);
    if (!Object.keys(files).length) return setError(t("met.imp.noneMatched"));
    await check({ files, decoded, options: {}, origin: { kind: "csv" }, name: "", label: t("new.from.csv"), cables: {} });
  };

  const fromTemplate = async () => {
    const picked = templates.data?.templates.find((x) => x.id === templateId);
    if (!picked) return;
    setBusy(true);
    setError(null);
    try {
      if (picked.medium_voltage) {
        // a medium-voltage network is built from pandapower when the project is made: nothing to check
        setDraft({ files: {}, decoded: {}, options: {}, origin: { kind: "template", template: picked.id }, name: picked.name,
          label: t("new.from.template.mv", { name: picked.name }), cables: {}, mv: true });
        setReport(null);
        setBusy(false);
        setStep(3);
        return;
      }
      const doc = await getJSON<{ files: Files }>(`/templates/${picked.id}`);
      await check({ files: doc.files, decoded: {}, options: {}, origin: { kind: "template", template: picked.id }, name: picked.name, label: t("new.from.template", { name: picked.name }), cables: {} });
    } catch {
      setBusy(false);
      setError(t("ui.offline"));
    }
  };

  const fromFile = async (file: File | null | undefined) => {
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const { readProjectFile, ZipError } = await import("../lib/zip");
      try {
        const doc = await readProjectFile(await file.arrayBuffer(), names);
        await check({
          files: doc.files,
          decoded: doc.decoded,
          options: {},
          origin: { kind: "project_file", name: file.name, synthetic: doc.synthetic },
          name: doc.name ?? file.name.replace(/\.zip$/i, ""),
          label: t("new.from.file", { name: file.name }),
          cables: {},
        });
      } catch (e) {
        setBusy(false);
        setError(e instanceof ZipError ? t(`new.zip.${e.code}`) : t("new.zip.corrupt"));
      }
    } catch {
      setBusy(false);
      setError(t("ui.offline"));
    }
  };

  // a network from the editor is checked as it arrives: its tables are the contract's already
  const drafted = useRef(false);
  useEffect(() => {
    if (!initialDraft || drafted.current) return;
    drafted.current = true;
    void check({ files: initialDraft.files, decoded: {}, options: {}, name: initialDraft.name, cables: {},
      origin: { kind: "edit", name: initialDraft.from, synthetic: initialDraft.synthetic },
      label: initialDraft.from ? t("new.from.edit", { name: initialDraft.from }) : t("new.from.draw") });
    // once, for the draft it was opened with
  }, [initialDraft]);

  // a project file chosen in the start column is read as soon as the contract's table names are in
  const opened = useRef(false);
  useEffect(() => {
    if (!initialFile || opened.current || names.length === 0) return;
    opened.current = true;
    void fromFile(initialFile);
    // once, when both are there
  }, [initialFile, names.length]);

  const back = () => {
    setError(null);
    setStep(1);
  };

  // The one shortcoming the check lets the user accept: cable types the library does not know,
  // built as the site's default cable. Offered only when nothing else stops the export, and kept on
  // view once chosen, so it can be taken back.
  const cables = report?.findings.find((x) => x.code === "cable_type_unknown" || x.code === "cable_type_unknown_assumed");
  const onlyCables = !!report && report.findings.filter((x) => x.severity === "error").every((x) => x.code === "cable_type_unknown");
  const offerCable = !!cables && !!draft && (draft.options.default_cable || (!report?.usable && onlyCables));
  // the names still untranslated, which the check lists with their sections
  const unknown = namesOf(cables?.params as Record<string, unknown> | undefined);

  return (
    <div className="page-inner start-main new-project">
      <header className="stack">
        <h1 className="headline" tabIndex={-1} ref={heading}>{t("new.title")}</h1>
        <ol className="new-steps" aria-label={t("new.steps")}>
          {STEPS.map((s, i) => (
            <li key={s} aria-current={step === i + 1 ? "step" : undefined} data-done={step > i + 1 || undefined}>
              <span className="num">{f(i + 1)}</span>{t(`new.step.${s}`)}
            </li>
          ))}
        </ol>
      </header>

      {step === 1 && (
        <section className="block stack" aria-labelledby="new-source">
          <div className="block-head"><h2 id="new-source">{t("new.source.title")}</h2></div>
          <div className="seg" role="group" aria-labelledby="new-source">
            {SOURCES.map((s) => (
              <button key={s} type="button" aria-pressed={source === s} onClick={() => { setSource(s); setError(null); }}>{t(`new.source.${s}`)}</button>
            ))}
          </div>

          {source === "csv" && (
            <div className="stack">
              <p className="caption">{t("new.csv.lead")}</p>
              <div className="answer-actions">
                <label className="btn" aria-disabled={busy || !role.ok || undefined} title={role.reason}>
                  <input type="file" accept=".csv,text/csv" multiple className="sr-only" disabled={busy || !role.ok}
                    onChange={(e) => { const list = e.currentTarget.files; void fromCsv(list).finally(() => { e.target.value = ""; }); }} />
                  {t("met.imp.choose")}
                </label>
                <a className="btn ghost" href={`${API}/contract/example.zip`} download><Icon name="download" size={15} />{t("met.imp.example")}</a>
              </div>
              <p className="caption-muted">{t("new.csv.tables", { tables: names.map((n) => `${n}.csv`).join(", ") })}</p>
              {ignored.length > 0 && <p className="caption-muted">{t("met.imp.ignored", { files: ignored.join(", ") })}</p>}
            </div>
          )}

          {source === "template" && (
            <div className="stack">
              <p className="caption">{t("new.template.lead")} <Chip kind="synthetic" /></p>
              <fieldset className="new-templates">
                <legend className="sr-only">{t("new.source.template")}</legend>
                {(templates.data?.templates ?? []).map((x) => (
                  <label key={x.id} data-picked={templateId === x.id || undefined}>
                    <input type="radio" name="template" value={x.id} checked={templateId === x.id} onChange={() => setTemplateId(x.id)} />
                    <span className="nt-name">{x.name}</span>
                    <span className="nt-fact num">{x.medium_voltage ? t("new.mv.points", { n: f(x.customers) }) : t("proj.d.customers", { n: f(x.customers) })}</span>
                    <span className="nt-fact num">{x.medium_voltage ? t("new.mv.trafo", { kv: f(x.kv ?? 20), mva: f(x.trafo_kva / 1000) }) : `${f(x.trafo_kva)} kVA`}</span>
                  </label>
                ))}
              </fieldset>
              <div className="answer-actions">
                <button className="btn" disabled={!templateId || busy || !role.ok} title={role.reason} onClick={() => void fromTemplate()}>
                  {t("new.template.use")}
                </button>
              </div>
            </div>
          )}

          {source === "file" && (
            <div className="stack">
              <p className="caption">{t("new.file.lead")}</p>
              <div className="answer-actions">
                <label className="btn" aria-disabled={busy || !role.ok || undefined} title={role.reason}>
                  <input type="file" accept=".zip,application/zip" className="sr-only" disabled={busy || !role.ok}
                    onChange={(e) => { const file = e.currentTarget.files?.[0]; e.currentTarget.value = ""; void fromFile(file); }} />
                  {t("new.file.choose")}
                </label>
              </div>
            </div>
          )}

          {source === "draw" && (
            <div className="stack">
              <p className="caption">{t("new.draw.lead")}</p>
              <div className="answer-actions">
                {/* the editor's own screen: what it saves comes back to these steps as their network */}
                <button type="button" className="btn" disabled={!role.ok} title={role.reason} onClick={() => {
                  useEditor.getState().setTarget("new");
                  useStore.getState().setView("edit");
                }}>{t("new.draw.open")}</button>
              </div>
            </div>
          )}

          <RoleNote action="check" />
          {busy && <p className="caption-muted" role="status">{t("met.imp.checking")}</p>}
          {error && <p className="decision-error" role="alert"><Icon name="alert" size={15} />{error}</p>}
        </section>
      )}

      {step === 2 && draft && report && (
        <section className="block stack" aria-labelledby="new-check">
          <div className="block-head"><h2 id="new-check">{t("new.check.title")}</h2></div>
          <p className="caption">{draft.label}</p>
          <CheckReport report={report} />
          {!report.usable && <p className="caption">{t("new.check.unusable")}</p>}
          {(unknown.length > 0 || Object.keys(draft.cables).length > 0) && (
            <CableNames names={unknown} chosen={draft.cables} busy={busy}
              onApply={(next) => void check({ ...draft, cables: next })} />
          )}
          {offerCable && cables && (
            <div className="stack">
              <label className="new-assume">
                <input type="checkbox" checked={!!draft.options.default_cable} disabled={busy}
                  onChange={(e) => void check({ ...draft, options: { ...draft.options, default_cable: e.currentTarget.checked } })} />
                <span>{t("new.check.defaultCable", { n: f(cables.count ?? 0), cable: String(cables.params?.cable ?? "") })}</span>
              </label>
              <p className="caption-muted">{t("new.check.defaultCableNote")}</p>
            </div>
          )}
          {error && <p className="decision-error" role="alert"><Icon name="alert" size={15} />{error}</p>}
          <div className="answer-actions">
            <button className="btn ghost" onClick={back}>{t("new.back")}</button>
            <button className="btn" disabled={!report.usable} onClick={() => setStep(3)}>{t("new.continue")}</button>
          </div>
        </section>
      )}

      {step === 3 && draft && (
        <section className="block stack" aria-labelledby="new-build">
          <div className="block-head"><h2 id="new-build">{t("new.build.title")}</h2></div>
          <p className="caption">{draft.label}</p>
          <CreateProjectForm files={sent(draft)} decoded={draft.decoded} options={draft.options} origin={draft.origin}
            defaultName={draft.name} onCreated={onDone} mv={draft.mv || !!report?.medium_voltage}
            // an example network is laid out around the reference site: its position is made up, so none is offered
            siteHint={draft.origin.kind === "template" || report?.medium_voltage ? null : report?.site_hint ?? null}
            before={<button className="btn ghost" onClick={() => setStep(draft.mv ? 1 : 2)}>{t("new.back")}</button>} />
        </section>
      )}

      <div>
        <button className="btn ghost small" onClick={onCancel}>{t("new.cancel")}</button>
      </div>
    </div>
  );
}
