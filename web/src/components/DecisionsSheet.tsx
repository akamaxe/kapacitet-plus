/**
 * The DSO's recent decisions set against the hourly study (POST/GET /api/v1/decisions; V3 of the
 * review of 8-12-2026). A DSO judges a new tool by its own cases: it hands over the requests it
 * decided lately, each is assessed as the application assesses one today, and the sheet says where
 * the two meet and where they do not: requests it refused that every hour of the record carries, and
 * requests it approved that break a limit in some hour. Every figure comes from the answer.
 */
import { useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { Missing, Status } from "./bits";
import { Icon } from "./Icon";
import { RoleNote } from "./RoleNote";
import { API, apiWrite, useApi } from "../lib/api";
import { useCan } from "../lib/auth";
import { readCsvFile } from "../lib/decode";
import { refusalOf, refusalText } from "../lib/errors";
import { follow, type Following } from "../lib/evaluate";
import { dateTime, useFmt } from "../lib/format";
import { useT } from "../lib/i18n";
import { log } from "../lib/log";
import { useStore } from "../lib/store";

type Agreement = "both_yes" | "both_no" | "dso_no_hourly_yes" | "dso_yes_hourly_no";
interface Row {
  line: number;
  cid: number;
  customer_id: string;
  address?: string;
  reference: string;
  decided_on: string;
  decision: "approved" | "refused" | "conditions";
  request: { pv_kwp: number; pv_kw_ac: number; ev_kw: number; hp: boolean; fuse_a: number };
  app?: { outcome: string; static: boolean; hourly: boolean; held_hours: number; reasons: string[] };
  agreement?: Agreement;
  error?: string;
}
interface Doc {
  rows: Row[];
  counts: Record<Agreement, number>;
  assessed: number;
  failed: number;
  static_yes: number;
  hourly_yes: number;
  dso_yes: number;
  problems: { line: number; code: string; detail: string }[];
  situation: string;
  file: string;
  compared_at: string;
}

export function DecisionsSheet({ titleId, onClose }: { titleId: string; onClose: () => void }) {
  const t = useT();
  const f = useFmt();
  const lang = useStore((s) => s.lang);
  const can = useCan("evaluate");
  const qc = useQueryClient();
  const last = useApi<Doc>("/decisions");
  const [progress, setProgress] = useState<{ i: number; n: number } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const following = useRef<Following | null>(null);
  const input = useRef<HTMLInputElement>(null);

  const upload = async (file: File) => {
    setError(null);
    const { text } = await readCsvFile(file);
    const r = await apiWrite("/decisions", { csv: text, name: file.name });
    if (!r.ok) return setError(refusalText(t, await refusalOf(r)));
    const job = await r.json();
    setProgress({ i: 0, n: job.rows });
    log.info(t("dec.log.started", { n: f(job.rows), name: file.name }));
    following.current = follow(job.events, `${API}/decisions`, ["request"], {
      stage: (_name, data) => setProgress({ i: Number(data?.i ?? 0), n: Number(data?.n ?? job.rows) }),
      done: async () => {
        setProgress(null);
        await qc.invalidateQueries({ queryKey: ["/decisions"] });
        log.ok(t("dec.log.done"));
      },
      fail: () => {
        setProgress(null);
        setError(t("dec.fail"));
      },
    });
  };

  const doc = last.data;
  return (
    <div className="sheet frame-sheet decisions-sheet">
      <h2 id={titleId}>{t("dec.title")}</h2>
      <p className="caption">{t("dec.lead")}</p>
      <p className="caption-muted">{t("dec.columns")}</p>
      <div className="answer-actions">
        <input ref={input} type="file" accept=".csv,text/csv" hidden onChange={(e) => {
          const file = e.currentTarget.files?.[0];
          e.currentTarget.value = "";
          if (file) void upload(file);
        }} />
        <button className="btn" disabled={!can.ok || progress !== null} title={can.reason} onClick={() => input.current?.click()}>
          <Icon name="upload" size={15} />{t("dec.upload")}
        </button>
        {progress && <button className="btn ghost" onClick={() => { following.current?.cancel(); setProgress(null); }}>{t("ui.cancel")}</button>}
      </div>
      <RoleNote action="evaluate" />
      {progress && <p className="caption" role="status" aria-live="polite">{t("dec.progress", { i: f(progress.i), n: f(progress.n) })}</p>}
      {error && <p className="caption warn" role="alert">{error}</p>}

      {last.isError && (last.error as any)?.status !== 404 ? <Missing of={[last]} /> : !doc ? (
        <p className="caption-muted">{t("dec.none")}</p>
      ) : (
        <div className="stack">
          <p className="caption">{t("dec.summary", { n: f(doc.assessed), dso: f(doc.dso_yes), st: f(doc.static_yes), h: f(doc.hourly_yes),
            when: dateTime(lang, doc.compared_at), file: doc.file || "–", situation: t(`req.base.${doc.situation}`) })}</p>
          <ul className="dec-counts">
            {(["dso_no_hourly_yes", "dso_yes_hourly_no", "both_yes", "both_no"] as Agreement[]).map((k) => (
              <li key={k} data-agreement={k}><strong>{f(doc.counts[k])}</strong> {t(`dec.agree.${k}`)}</li>
            ))}
          </ul>
          {doc.problems.length > 0 && (
            <p className="caption-muted">{t("dec.problems", { n: f(doc.problems.length), lines: doc.problems.map((p) => p.line).join(", ") })}</p>
          )}
          <div className="table-scroll">
            <table className="data">
              <thead>
                <tr>
                  <th scope="col">{t("dec.col.case")}</th>
                  <th scope="col">{t("dec.col.house")}</th>
                  <th scope="col">{t("dec.col.asked")}</th>
                  <th scope="col">{t("dec.col.dso")}</th>
                  <th scope="col">{t("req.static")}</th>
                  <th scope="col">{t("req.hourly")}</th>
                </tr>
              </thead>
              <tbody>
                {doc.rows.map((r) => (
                  <tr key={r.line} data-agreement={r.agreement ?? "error"}>
                    <td>{r.reference || t("dec.line", { n: r.line })}{r.decided_on ? <span className="caption-muted"> · {r.decided_on}</span> : null}</td>
                    <td>{r.address || r.customer_id || `#${r.cid}`}</td>
                    <td>{asked(t, f, r.request)}</td>
                    <td>{t(`dec.decision.${r.decision}`)}</td>
                    <td>{r.app ? (r.app.static ? <Status kind="good">{t("np.fits")}</Status> : <Status kind="critical">{t("np.fitsNot")}</Status>) : "–"}</td>
                    <td>{r.error ? <span className="caption warn">{t("dec.rowFailed")}</span> : r.app
                      ? (r.app.hourly ? <Status kind="good">{t("np.fits")}</Status>
                        : <span><Status kind="warning">{t("np.fitsNotFirm")}</Status>{r.app.held_hours > 0 ? <span className="caption-muted"> {t("dec.held", { h: f(r.app.held_hours) })}</span> : null}</span>)
                      : "–"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="caption-muted">
            <a href={`${API}/decisions.csv`} download>{t("dec.download")}</a> · {t("dec.note")}
          </p>
        </div>
      )}
      <div className="answer-actions"><button className="btn ghost" onClick={onClose}>{t("ui.close")}</button></div>
    </div>
  );
}

function asked(t: (k: string, v?: Record<string, string | number>) => string, f: (x: number | null | undefined, d?: number) => string,
  r: Row["request"]): string {
  const parts: string[] = [];
  if (r.pv_kwp > 0) parts.push(t("dec.ask.pv", { kwp: f(r.pv_kwp, 1) }));
  if (r.ev_kw > 0) parts.push(t("dec.ask.ev", { kw: f(r.ev_kw, 1) }));
  if (r.hp) parts.push(t("dec.ask.hp"));
  if (r.fuse_a > 0) parts.push(t("dec.ask.fuse", { a: f(r.fuse_a) }));
  return parts.join(", ");
}
