/**
 * The network editor (File > Edit network…, `#/edit`): the open project's network on the single-line
 * diagram, where a planner changes it as in the network programs they know. A bus, a cable, a customer
 * or the transformer is picked on the diagram and its data are set beside it; a cabinet, a customer on
 * a service cable or a whole feeder is added from the bus that is picked, a cabinet is put into a
 * cable, and anything is removed with what lies beyond it. Every change can be undone.
 *
 * The editor draws a network and computes nothing. What it holds are the contract's tables (GET
 * /network/tables, lib/netedit.ts): "Check" sends them to the same check an export gets, and "Save as
 * a new project…" hands them to the new-project steps, which check and build them as any other
 * export. The open project and its results are never changed: an edited network is a project of its
 * own.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Diagram, type DiagramPick } from "../components/Diagram";
import { CheckReport, type Report } from "../components/CheckReport";
import { Icon } from "../components/Icon";
import { Missing } from "../components/bits";
import { SplitSkeleton } from "../components/Skeleton";
import { apiWrite, useApi } from "../lib/api";
import { useCan } from "../lib/auth";
import type { CableType } from "../lib/cableTypes";
import { NEW, useEditor } from "../lib/editor";
import { refusalOf, refusalText } from "../lib/errors";
import { useFmt } from "../lib/format";
import { useT, type TFn } from "../lib/i18n";
import { log } from "../lib/log";
import { addBus, addService, beyond, busOf, customerOf, drawingOf, emptyNet, filesOf, hangFrom, incoming, insertBus, isMediumVoltage, lineOf, netOf,
  removeBus, removeCustomer, rootOf, setCell, type Net, type Pick, type Table } from "../lib/netedit";
import { useStore } from "../lib/store";

interface TablesAnswer { name: string; synthetic: boolean; medium_voltage: boolean; tables: Record<string, Table> }

/** A field of the picked thing: the column it sets, its unit, its choices where it has them, and
 * the values it may be offered while it is typed (a cable's type: the catalogue's and the network's). */
interface Field { column: string; unit?: string; choices?: string[]; numeric?: boolean; suggest?: string[];
  /** its name's key where the column's own would mislead (a customer's fuse is its main fuse) */
  label?: string }

const BUS_FIELDS: Field[] = [{ column: "name" }, { column: "kind", choices: ["cabinet", "service"] }, { column: "lon", numeric: true }, { column: "lat", numeric: true }];
const ROOT_FIELDS: Field[] = [{ column: "name" }, { column: "lon", numeric: true }, { column: "lat", numeric: true }];
const LINE_FIELDS: Field[] = [{ column: "std_type" }, { column: "length_m", unit: "m", numeric: true }, { column: "parallel", numeric: true },
  { column: "fuse_a", unit: "A", numeric: true }];
/** a cable's own electrical data: shown where the table has them, for a type no library knows */
const LINE_DATA: Field[] = [{ column: "r_ohm_per_km", unit: "Ω/km", numeric: true }, { column: "x_ohm_per_km", unit: "Ω/km", numeric: true },
  { column: "c_nf_per_km", unit: "nF/km", numeric: true }, { column: "max_i_ka", unit: "kA", numeric: true }];
const CUSTOMER_FIELDS: Field[] = [{ column: "fuse_a", unit: "A", numeric: true, label: "ed.f.main_fuse" }, { column: "phase", choices: ["", "a", "b", "c"] },
  { column: "footprint_m2", unit: "m²", numeric: true }, { column: "annual_kwh", unit: "kWh", numeric: true }];
const POINT_FIELDS: Field[] = [{ column: "peak_kw", unit: "kW", numeric: true }, { column: "annual_kwh", unit: "kWh", numeric: true }];
const TRAFO_FIELDS: Field[] = [{ column: "sn_mva", unit: "MVA", numeric: true }, { column: "vn_hv_kv", unit: "kV", numeric: true },
  { column: "vn_lv_kv", unit: "kV", numeric: true }, { column: "vk_percent", unit: "%", numeric: true }, { column: "vkr_percent", unit: "%", numeric: true },
  { column: "tap_pos", numeric: true }];

export default function NetworkEditor() {
  const t = useT();
  const f = useFmt();
  const role = useCan("check");
  const meta = useApi<any>("/meta");
  const projectKey: string = meta.data?.dataset?.id ?? "reference";
  const { target, key, net: held, past, future, pick, from, synthetic } = useEditor();
  // what is asked for: the open project's network, or one drawn from nothing but its transformer
  const wanted = target === "new" ? NEW : meta.data ? projectKey : null;
  const net = key === wanted ? held : null;
  // the drawing kept for it is taken up again; a new network begins as its transformer and its busbar
  useEffect(() => {
    if (!wanted) return;
    const s = useEditor.getState();
    if (!s.resume(wanted) && wanted === NEW) s.open(NEW, "", false, emptyNet());
  }, [wanted]);
  // the project's own network, where no drawing of it is in hand
  const tables = useApi<TablesAnswer>(wanted && wanted !== NEW && !net ? "/network/tables" : null);
  useEffect(() => {
    const s = useEditor.getState();
    if (!tables.data || !wanted || wanted === NEW || (s.key === wanted && s.net)) return;
    s.open(wanted, tables.data.name, tables.data.synthetic, netOf(tables.data.tables));
  }, [wanted, tables.data]);

  const [report, setReport] = useState<Report | null>(null);
  const [checking, setChecking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // a check is of one network: any change puts it out of date
  useEffect(() => {
    setReport(null);
    setError(null);
  }, [net]);

  const drawing = useMemo(() => (net ? drawingOf(net) : null), [net]);
  const picked: DiagramPick | null = useMemo(() => {
    if (!pick || !drawing) return null;
    if (pick.kind === "transformer") return { kind: "trafo", id: 0 };
    const list = pick.kind === "bus" ? drawing.buses : pick.kind === "line" ? drawing.lines : drawing.customers;
    const at = list.indexOf(pick.id);
    return at < 0 ? null : { kind: pick.kind === "bus" ? "bus" : pick.kind === "line" ? "cable" : "house", id: at };
  }, [pick, drawing]);
  const onPick = useCallback((p: DiagramPick | null) => {
    const d = drawing;
    const next: Pick | null = !p || !d ? null
      : p.kind === "trafo" ? { kind: "transformer" }
      : p.kind === "bus" ? { kind: "bus", id: d.buses[p.id] }
      : p.kind === "cable" ? { kind: "line", id: d.lines[p.id] }
      : { kind: "customer", id: d.customers[p.id] };
    useEditor.getState().setPick(next);
  }, [drawing]);

  // ------------------------------------------------------------------ what can be done now
  const root = net ? rootOf(net) : "";
  // A cabinet or a customer is added from the bus that is picked, from the transformer's bus where
  // nothing is. With a cable picked it is the bus the cable reaches; with a customer, the bus its
  // service cable leaves, so that "Add customer" pressed again puts the next one beside it.
  const base = useMemo(() => {
    if (!net || !pick || pick.kind === "transformer") return root;
    if (pick.kind === "bus") return pick.id;
    if (pick.kind === "line") return hangFrom(net, lineOf(net, pick.id)?.to_bus ?? root);
    return hangFrom(net, customerOf(net, pick.id)?.bus ?? root);
  }, [net, pick, root]);
  const act = useMemo(() => ({
    cabinet: () => {
      const s = useEditor.getState();
      if (!s.net) return;
      const a = addBus(s.net, base);
      s.commit(a.net, { kind: "bus", id: a.bus });
      log.info(t(base === root ? "ed.log.feeder" : "ed.log.cabinet", { bus: a.bus, from: nameOf(s.net, base, t) }));
    },
    customer: () => {
      const s = useEditor.getState();
      if (!s.net) return;
      const a = addService(s.net, base);
      s.commit(a.net, { kind: "customer", id: a.customer });
      log.info(t("ed.log.customer", { id: a.customer, from: nameOf(s.net, base, t) }));
    },
    insert: () => {
      const s = useEditor.getState();
      if (!s.net || s.pick?.kind !== "line") return;
      const a = insertBus(s.net, s.pick.id);
      s.commit(a.net, { kind: "bus", id: a.bus });
      log.info(t("ed.log.insert", { bus: a.bus, line: s.pick.id }));
    },
    remove: () => {
      const s = useEditor.getState();
      const p = s.pick;
      if (!s.net || !p || p.kind === "transformer") return;
      if (p.kind === "customer") {
        s.commit(removeCustomer(s.net, p.id), null);
        return log.info(t("ed.log.removedCustomer", { id: p.id }));
      }
      const bus = p.kind === "line" ? lineOf(s.net, p.id)?.to_bus : p.id;
      if (!bus || bus === rootOf(s.net)) return;
      const gone = beyond(s.net, bus);
      s.commit(removeBus(s.net, bus), null);
      log.info(t("ed.log.removed", { name: nameOf(s.net, bus, t), buses: gone.buses.size, customers: gone.customers.size }));
    },
  }), [base, root, t]);
  const canRemove = !!pick && pick.kind !== "transformer" && !(pick.kind === "bus" && pick.id === root);

  // Ctrl+Z and Ctrl+Y (or Shift+Ctrl+Z), and Delete for what is picked; never while a field is being typed in
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement | null;
      if (el?.closest?.("input, select, textarea, [contenteditable='true']")) return;
      const mod = e.ctrlKey || e.metaKey;
      if (mod && e.key.toLowerCase() === "z") {
        if (e.shiftKey) useEditor.getState().redo();
        else useEditor.getState().undo();
        e.preventDefault();
      } else if (mod && e.key.toLowerCase() === "y") {
        useEditor.getState().redo();
        e.preventDefault();
      } else if (e.key === "Delete" && canRemove) {
        act.remove();
        e.preventDefault();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [act, canRemove]);

  const check = async () => {
    if (!net) return;
    setChecking(true);
    setError(null);
    try {
      const r = await apiWrite("/check", { files: filesOf(net), decoded_as: {}, options: {} });
      const body = await r.json();
      if (!r.ok) setError(refusalText(t, refusalOf(body), String(r.status)));
      else setReport(body as Report);
    } catch {
      setError(t("ui.offline"));
    } finally {
      setChecking(false);
    }
  };

  const save = () => {
    if (!net) return;
    // the new-project steps take it from here: its check, its site, its build
    const name = key === NEW ? t("ed.newName.blank") : t("ed.newName", { name: from });
    useStore.setState({ startIntent: { file: null, draft: { files: filesOf(net), name, from, synthetic } } });
    useStore.getState().setView("start");
  };

  if (tables.isError || meta.isError) return <Missing of={[tables, meta]} />;
  if (!net || !drawing) return <SplitSkeleton />;

  const mv = isMediumVoltage(net);
  const edited = past.length > 0;
  return (
    <div className="split wide-panel">
      <div className="map-col editor-col">
        <div className="editor-bar" role="toolbar" aria-label={t("ed.tools")}>
          <button type="button" className="icon-btn" disabled={!past.length} onClick={() => useEditor.getState().undo()}>
            <Icon name="undo" size={16} />{t("ed.undo")}
          </button>
          <button type="button" className="icon-btn" disabled={!future.length} onClick={() => useEditor.getState().redo()}>
            <Icon name="redo" size={16} />{t("ed.redo")}
          </button>
          <span className="editor-gap" aria-hidden="true" />
          <button type="button" className="icon-btn" onClick={act.cabinet}>
            <Icon name="plus" size={16} />{t(base === root ? "ed.addFeeder" : "ed.addCabinet")}
          </button>
          <button type="button" className="icon-btn" onClick={act.customer}>
            <Icon name="plus" size={16} />{t(mv ? "ed.addPoint" : "ed.addCustomer")}
          </button>
          <button type="button" className="icon-btn" disabled={pick?.kind !== "line"} onClick={act.insert}>
            <Icon name="plus" size={16} />{t("ed.insert")}
          </button>
          <button type="button" className="icon-btn" disabled={!canRemove} onClick={act.remove}>
            <Icon name="trash" size={16} />{t("ed.remove")}
          </button>
        </div>
        <div className="map-wrap">
          <Diagram network={drawing.network} ariaLabel={t("ed.diagram")} picked={picked} onPick={onPick} />
        </div>
      </div>

      <aside className="panel">
        <h1 className="panel-title">{t("ed.title")}</h1>
        <p className="caption">{t(key === NEW ? "ed.lead.new" : "ed.lead", { name: from })}</p>
        <PickList net={net} pick={pick} mv={mv} />
        <Picked net={net} pick={pick} mv={mv} />
        <div className="stack">
          <h2 className="inspector-title">{t("ed.network")}</h2>
          <p className="caption">{t(mv ? "ed.counts.mv" : "ed.counts", { buses: f(net.buses.rows.length), lines: f(net.lines.rows.length),
            customers: f(net.customers.rows.length) })}{edited ? ` ${t("ed.changes", { n: f(past.length) })}` : ""}</p>
          <div className="decision-actions">
            <button type="button" className="btn" disabled={!role.ok || !net.lines.rows.length} title={role.reason} onClick={save}>{t("ed.save")}</button>
            <button type="button" className="btn ghost" disabled={!role.ok || checking} title={role.reason} onClick={() => void check()}>
              {t(checking ? "met.imp.checking" : "ed.check")}
            </button>
            <button type="button" className="btn ghost" onClick={() => useStore.getState().setView("work")}>{t("ed.close")}</button>
          </div>
          <p className="caption-muted">{t("ed.saveNote")}</p>
          {error && <p className="decision-error" role="alert"><Icon name="alert" size={15} />{error}</p>}
          {report && <CheckReport report={report} />}
        </div>
      </aside>
    </div>
  );
}

/** A bus by its name where it has one, else by what it is and its identifier. */
function nameOf(net: Net, bus: string, t: TFn): string {
  const b = busOf(net, bus);
  if (b?.name) return b.name;
  return bus === rootOf(net) ? t("ed.kind.busbar") : `${t(b?.kind === "service" ? "ed.kind.service" : "ed.kind.cabinet")} ${bus}`;
}

/**
 * What is picked, as a list to choose from: the keyboard's way to everything the pointer picks on the
 * diagram, and the sure way to a mark too small to hit. The transformer, then every bus, cable and
 * customer under the name the panel gives it.
 */
function PickList({ net, pick, mv }: { net: Net; pick: Pick | null; mv: boolean }) {
  const t = useT();
  const options = useMemo(() => {
    const names = new Map(net.buses.rows.map((b) => [b.bus_id, nameOf(net, b.bus_id, t)]));
    return (
      <>
        <option value="">{t("ed.pick.none")}</option>
        <option value="transformer">{t("ed.kind.transformer")}</option>
        <optgroup label={t("ed.pick.buses")}>
          {net.buses.rows.map((b) => <option key={b.bus_id} value={`bus:${b.bus_id}`}>{names.get(b.bus_id)}</option>)}
        </optgroup>
        <optgroup label={t("ed.pick.cables")}>
          {net.lines.rows.map((l) => (
            <option key={l.line_id} value={`line:${l.line_id}`}>
              {t("ed.pick.cable", { id: l.line_id, a: names.get(l.from_bus) ?? l.from_bus, b: names.get(l.to_bus) ?? l.to_bus })}
            </option>
          ))}
        </optgroup>
        <optgroup label={t(mv ? "ed.pick.points" : "ed.pick.customers")}>
          {net.customers.rows.map((c) => <option key={c.customer_id} value={`customer:${c.customer_id}`}>{c.customer_id}</option>)}
        </optgroup>
      </>
    );
  }, [net, mv, t]);
  const value = !pick ? "" : pick.kind === "transformer" ? "transformer" : `${pick.kind}:${pick.id}`;
  const choose = (v: string) => {
    const at = v.indexOf(":");
    useEditor.getState().setPick(!v ? null : v === "transformer" ? { kind: "transformer" }
      : { kind: v.slice(0, at) as "bus" | "line" | "customer", id: v.slice(at + 1) });
  };
  return (
    <label className="ed-field">
      <span>{t("ed.pick")}</span>
      <span className="ed-input"><select value={value} onChange={(e) => choose(e.target.value)}>{options}</select></span>
    </label>
  );
}

/** What is picked on the diagram, with the data it can be given. */
function Picked({ net, pick, mv }: { net: Net; pick: Pick | null; mv: boolean }) {
  const t = useT();
  const f = useFmt();
  // the cable types a section may be given: those the network uses already, then the catalogue of
  // Swedish cables (GET /cable-types); any other name can still be typed, and the check says if it is unknown
  const catalogue = useApi<{ types: CableType[] }>("/cable-types");
  const cableTypes = useMemo(() => {
    const used = net.lines.rows.map((l) => l.std_type ?? "").filter(Boolean);
    return [...new Set([...used, ...(catalogue.data?.types ?? []).map((c) => c.type)])];
  }, [net.lines, catalogue.data]);
  if (!pick) return <p className="caption-muted">{t("ed.pickHint")}</p>;
  const root = rootOf(net);
  if (pick.kind === "transformer") {
    const row = net.transformer.rows[0] ?? {};
    return (
      <div className="stack inspector">
        <h2 className="inspector-title">{t("ed.kind.transformer")}</h2>
        <Fields table="transformer" id="" row={row} fields={TRAFO_FIELDS.filter((x) => x.column in row || x.column !== "tap_pos")} />
      </div>
    );
  }
  if (pick.kind === "bus") {
    const row = busOf(net, pick.id);
    if (!row) return null;
    const isRoot = pick.id === root;
    const gone = isRoot ? null : beyond(net, pick.id);
    const here = net.customers.rows.filter((c) => c.bus === pick.id).length;
    return (
      <div className="stack inspector">
        <h2 className="inspector-title">{isRoot ? t("ed.kind.busbar") : `${t(row.kind === "service" ? "ed.kind.service" : "ed.kind.cabinet")} ${pick.id}`}</h2>
        <p className="caption">{gone
          ? t("ed.beyond", { buses: f(gone.buses.size - 1), customers: f(gone.customers.size) })
          : t("ed.feeders", { n: f(net.lines.rows.filter((l) => l.from_bus === root).length) })}{here ? ` ${t("ed.here", { n: f(here) })}` : ""}</p>
        <Fields table="buses" id={pick.id} row={row} fields={isRoot ? ROOT_FIELDS : BUS_FIELDS} />
      </div>
    );
  }
  if (pick.kind === "line") {
    const row = lineOf(net, pick.id);
    if (!row) return null;
    return (
      <div className="stack inspector">
        <h2 className="inspector-title">{t("ed.kind.cable")} {pick.id}</h2>
        <p className="caption">{t("ed.between", { a: nameOf(net, row.from_bus, t), b: nameOf(net, row.to_bus, t) })}</p>
        <Fields table="lines" id={pick.id} row={row} fields={[
          ...LINE_FIELDS.map((x) => (x.column === "std_type" ? { ...x, suggest: cableTypes } : x)),
          ...LINE_DATA.filter((x) => net.lines.columns.includes(x.column))]} />
      </div>
    );
  }
  const row = customerOf(net, pick.id);
  if (!row) return null;
  const service = incoming(net, row.bus);
  return (
    <div className="stack inspector">
      <h2 className="inspector-title">{t(mv ? "ed.kind.point" : "ed.kind.customer")} {pick.id}</h2>
      <p className="caption">{t("ed.at", { bus: nameOf(net, row.bus, t) })}{busOf(net, row.bus)?.kind === "service" && service
        ? ` ${t("ed.onCable", { type: service.std_type || "–", m: service.length_m || "–" })}` : ""}</p>
      <Fields table="customers" id={pick.id} row={row} fields={mv ? POINT_FIELDS : CUSTOMER_FIELDS} />
    </div>
  );
}

/**
 * The data of one row, a line each as a data sheet's: the label, the field, its unit. A field is
 * written into the network when it is left (or on Enter), so undo goes back a value at a time and not a
 * keystroke; one that is not a number where a number is asked for is said so and is not written.
 */
function Fields({ table, id, row, fields }: { table: "buses" | "lines" | "customers" | "transformer"; id: string; row: Record<string, string>; fields: Field[] }) {
  const t = useT();
  const [bad, setBad] = useState<string | null>(null);
  const write = (field: Field, raw: string) => {
    const value = raw.trim().replace(",", field.numeric ? "." : ",");
    if (value === (row[field.column] ?? "")) return setBad(null);
    if (field.numeric && value !== "" && !Number.isFinite(Number(value))) return setBad(field.column);
    setBad(null);
    const s = useEditor.getState();
    if (s.net) s.commit(setCell(s.net, table, id, field.column, value));
  };
  return (
    <div className="ed-fields">
      {fields.map((field) => {
        const name = `${table}-${id}-${field.column}`;
        return (
          <label className="ed-field" key={name}>
            <span>{t(field.label ?? `ed.f.${field.column}`)}</span>
            <span className="ed-input">
              {field.choices ? (
                // a value the export wrote that is none of the contract's stays as it is, under its own name
                <select value={row[field.column] ?? ""} onChange={(e) => write(field, e.target.value)}>
                  {!field.choices.includes(row[field.column] ?? "") && <option value={row[field.column]}>{row[field.column]}</option>}
                  {field.choices.map((c) => <option key={c} value={c}>{t(`ed.choice.${field.column}.${c || "none"}`)}</option>)}
                </select>
              ) : (
                // keyed by its value: an undo, or another row picked, shows the network's own value again
                <input key={`${name}:${row[field.column] ?? ""}`} defaultValue={row[field.column] ?? ""} inputMode={field.numeric ? "decimal" : undefined}
                  list={field.suggest ? `ed-suggest-${field.column}` : undefined}
                  aria-invalid={bad === field.column || undefined}
                  onBlur={(e) => write(field, e.target.value)}
                  onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); }} />
              )}
              {field.suggest && <datalist id={`ed-suggest-${field.column}`}>{field.suggest.map((v) => <option key={v} value={v} />)}</datalist>}
              {field.unit && <span className="ed-unit">{field.unit}</span>}
            </span>
            {bad === field.column && <span className="ed-bad" role="alert">{t("ed.notNumber")}</span>}
          </label>
        );
      })}
    </div>
  );
}
