import { useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Dialog } from "./Dialog";
import { Icon } from "./Icon";
import { toast } from "./Toast";
import { API, apiWrite } from "../lib/api";
import { useCan } from "../lib/auth";
import { RoleNote } from "./RoleNote";
import { dateTime, useFmt } from "../lib/format";
import { useT } from "../lib/i18n";
import { responseRefusal } from "../lib/errors";
import { fuseText, fuseUpgradeText } from "../lib/reasons";
import { useStore } from "../lib/store";
import { useEnvelopeView } from "../lib/features";
import { hourlyVerdict } from "../lib/verdicts";
import type { TFn } from "../lib/i18n";

export interface QueueState {
  version: number;
  baseline: "static" | "doe" | "existing" | null;
  items: any[];
  approved: number;
  updating: boolean;
}

type Decision = "firm" | "nonfirm" | "declined" | "hourly";

/** A decision as the queue lists it: a firm connection the hourly study gave says so. */
export function itemLabel(t: TFn, it: { decision: string; basis?: string }): string {
  return it.decision === "firm" && it.basis === "hourly" ? t("queue.item.firmHourly") : t(`queue.item.${it.decision}`);
}

/** Why an answer can or cannot be decided on in the queue as it stands. */
function decidable(res: any, q: QueueState): { ok: boolean; why?: string } {
  const asked = res.request?.baseline;
  if (asked === "queue") return res.queue?.version === q.version ? { ok: true } : { ok: false, why: "changed" };
  if (q.approved > 0) return { ok: false, why: "queue" };
  if (q.baseline && q.baseline !== asked) return { ok: false, why: "base" };
  return { ok: true };
}

/**
 * The planner's decision on the answer on screen: connect it firm (only when the static study
 * agrees), connect it with its envelope, or decline it, with a reason kept beside it. Where the
 * envelopes are off there is no envelope to connect on: firm by the static study, firm by the hourly
 * study (no hour of any weather year over a limit with all it asks for), or decline. Approving
 * re-verifies every weather year and puts the house into the grid the next request meets.
 */
export function DecisionBlock({ res, queue }: { res: any; queue: QueueState }) {
  const t = useT();
  const f = useFmt();
  const lang = useStore((s) => s.lang);
  const client = useQueryClient();
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState<Decision | null>(null);
  const [progress, setProgress] = useState("");
  const [error, setError] = useState<string | null>(null);
  const esRef = useRef<EventSource | null>(null);
  // with sign-in on, deciding takes the approver role: anyone else sees the buttons, disabled, and why
  const role = useCan("decide");
  const envelopes = useEnvelopeView();

  const decided = queue.items.find((it) => it.assessment === res.id);
  if (decided) {
    const when = dateTime(lang, decided.decided);
    return (
      <section className="decision" aria-labelledby="decision-title">
        <h3 id="decision-title">{t("req.decide.title")}</h3>
        <p className="decision-done"><Icon name="check" size={16} />{itemLabel(t, decided)} · {when}</p>
        {decided.actor && (
          <p className="caption-muted">{t("req.decide.byActor", { name: decided.actor.name, role: t(`auth.role.${decided.actor.role}`) })}</p>
        )}
        {decided.note && <p className="caption-muted">{decided.note}</p>}
        {decided.decision !== "declined" && <p className="caption-muted">{t("req.decide.next")}</p>}
      </section>
    );
  }
  const can = decidable(res, queue);
  const firmOk = Object.values(res.static ?? {}).every((v: any) => v?.approved);
  // a limit on what the house exchanges with the grid cannot protect the house's own main fuse: when
  // the fuse cannot carry the request, neither connection is offered and declining comes first
  const fuseShort = res.fuse?.ok === false;
  // another main fuse whose whole entitlement is more than this connection point takes: the devices
  // may fit, the fuse asked for does not, so the request is not connected as it stands
  const fuseBeyond = (res.fuse_upgrade?.added_kva ?? 0) > 0 && res.fuse_upgrade?.entitlement_fits_hourly === false;
  const fuseBlock = fuseShort || fuseBeyond;
  // where the envelopes are off, firm is the static study's or, failing it, the hourly study's
  const hv = hourlyVerdict(res.per_year);
  const firmBy: Decision | null = firmOk ? "firm" : !envelopes && hv.fits ? "hourly" : null;
  const running = busy !== null;
  const locked = running || !role.ok;

  const decide = async (decision: Decision) => {
    setError(null);
    setBusy(decision);
    setProgress(decision === "declined" ? "" : t("req.decide.verifying"));
    let r: Response;
    try {
      r = await apiWrite("/queue", { assessment: res.id, decision, note });
    } catch {
      setBusy(null);
      setError(t("req.dropped"));
      return;
    }
    if (!r.ok) {
      setBusy(null);
      setError(await responseRefusal(t, r));
      return;
    }
    const { id } = await r.json();
    const es = new EventSource(`${API}/queue/jobs/${id}/events`);
    esRef.current = es;
    es.addEventListener("state", (e: MessageEvent) => {
      const p = JSON.parse(e.data);
      setProgress(t("req.decide.updating", { done: p.done, of: p.of }));
    });
    const finish = async () => {
      es.close();
      const res2 = await fetch(`${API}/queue/jobs/${id}`);
      setBusy(null);
      setProgress("");
      if (!res2.ok) {
        setError(await responseRefusal(t, res2));
        return;
      }
      await client.invalidateQueries({ queryKey: ["/queue"] });
      toast.info(t(decision === "declined" ? "req.decide.declinedDone" : "req.decide.approvedDone"));
    };
    es.addEventListener("end", finish);
    es.addEventListener("error", () => {
      es.close();
      setBusy(null);
      setError(t("req.dropped"));
    });
  };

  return (
    <section className="decision" aria-labelledby="decision-title" aria-busy={running}>
      <h3 id="decision-title">{t("req.decide.title")}</h3>
      {!can.ok ? (
        <p className="caption-muted">{t(`req.decide.why.${can.why}`)}</p>
      ) : (
        <>
          <p className="caption-muted">{t("req.decide.lead")}</p>
          <div className="field decision-note">
            <label htmlFor="decision-note">{t("req.decide.note")}</label>
            <textarea id="decision-note" rows={2} maxLength={500} value={note} disabled={locked}
              aria-describedby="decision-note-hint" onChange={(e) => setNote(e.target.value)} />
            <p id="decision-note-hint" className="caption-muted">{t("req.decide.noteHint")}</p>
          </div>
          <div className="decision-actions">
            {fuseShort && (
              <button className="btn" disabled={locked} title={role.reason} onClick={() => decide("declined")}>
                {busy === "declined" ? t("req.decide.working") : t("req.decide.declined")}
              </button>
            )}
            {envelopes ? (
              <>
                <button className={fuseBlock ? "btn ghost" : "btn"} disabled={locked || fuseBlock} title={role.reason}
                  aria-describedby={fuseBlock ? "fuse-why" : undefined} onClick={() => decide("nonfirm")}>
                  {busy === "nonfirm" ? t("req.decide.working") : t("req.decide.nonfirm")}
                </button>
                <button className="btn ghost" disabled={locked || !firmOk || fuseBlock} title={role.reason}
                  aria-describedby={fuseBlock ? "fuse-why" : firmOk ? undefined : "firm-why"} onClick={() => decide("firm")}>
                  {busy === "firm" ? t("req.decide.working") : t("req.decide.firm")}
                </button>
              </>
            ) : (
              <button className={fuseBlock || !firmBy ? "btn ghost" : "btn"} disabled={locked || !firmBy || fuseBlock} title={role.reason}
                aria-describedby={fuseBlock ? "fuse-why" : firmBy === "firm" ? undefined : "firm-why"} onClick={() => firmBy && decide(firmBy)}>
                {busy === "firm" || busy === "hourly" ? t("req.decide.working") : t(firmBy === "hourly" ? "req.decide.hourly" : "req.decide.firm")}
              </button>
            )}
            {!fuseBlock && (
              <button className="btn ghost" disabled={locked} title={role.reason} onClick={() => decide("declined")}>
                {busy === "declined" ? t("req.decide.working") : t("req.decide.declined")}
              </button>
            )}
          </div>
          <RoleNote action="decide" />
          {fuseShort && <p className="caption-muted" id="fuse-why">{fuseText(t, f, res.fuse)} {t(envelopes ? "req.decide.fuseNo" : "req.decide.fuseNoCapacity")}</p>}
          {!fuseShort && fuseBeyond && <p className="caption-muted" id="fuse-why">{fuseUpgradeText(t, f, res.fuse_upgrade)} {t("req.decide.fuseBeyond")}</p>}
          {!firmOk && !fuseBlock && (envelopes
            ? <p className="caption-muted" id="firm-why">{t("req.decide.firmNo")}</p>
            : firmBy === "hourly"
              ? <p className="caption-muted" id="firm-why">{t("req.decide.hourlyNote", { n: hv.years })}</p>
              : <p className="caption-muted" id="firm-why">{t("req.decide.firmNoCapacity", { h: f(hv.hours), n: hv.years })}</p>)}
          {progress && <p className="caption-muted" role="status">{progress}</p>}
        </>
      )}
      {error && <p className="decision-error" role="alert"><Icon name="alert" size={15} />{error}</p>}
    </section>
  );
}

/** The decisions so far, and the way back to the published grid. */
export function QueueList({ queue }: { queue: QueueState }) {
  const t = useT();
  const f = useFmt();
  const envelopes = useEnvelopeView();
  const lang = useStore((s) => s.lang);
  const client = useQueryClient();
  const [confirm, setConfirm] = useState(false);
  const role = useCan("reset_queue");
  if (!queue.items.length) return null;
  const declined = queue.items.length - queue.approved;
  const empty = async () => {
    setConfirm(false);
    const r = await apiWrite("/queue", {}, "DELETE").catch(() => null);
    if (!r?.ok) {
      toast.error(t("queue.emptyFailed"));
      return;
    }
    await client.invalidateQueries({ queryKey: ["/queue"] });
    toast.info(t("queue.emptied"));
  };
  return (
    <details className="queue-list" open>
      <summary>{t("queue.summary", { a: f(queue.approved), d: f(declined) })}</summary>
      <ol>
        {queue.items.map((it) => (
          <li key={it.assessment}>
            <a className="queue-house" href={`#/request?cid=${it.cid}&job=${it.assessment}`} title={t("queue.open")}>
              {it.address || t("dt.unnamed", { id: it.cid })}
            </a>
            <span className={`queue-decision ${it.decision}`}>
              {itemLabel(t, it)}{it.by === "rule" ? ` · ${t("inbox.by.rule")}` : ""}
            </span>
            <span className="queue-when">{dateTime(lang, it.decided)}</span>
            {it.note && <span className="queue-note">{it.note}</span>}
          </li>
        ))}
      </ol>
      <p className="caption-muted">{t(envelopes ? "queue.basis" : "queue.basisCapacity", { base: t(queue.baseline === "doe" ? "req.base.doe" : queue.baseline === "existing" ? "req.base.existing" : "req.base.static") })}</p>
      <p className="caption-muted">{t("queue.sealed")}</p>
      <div className="row">
        <a className="btn ghost small" href={`${API}/queue/log.csv`} download>
          <Icon name="download" size={15} />{t("queue.log")}
        </a>
        <button className="btn ghost small" disabled={queue.updating || !role.ok} title={role.reason} onClick={() => setConfirm(true)}>{t("queue.empty")}</button>
      </div>
      <RoleNote action="reset_queue" />
      <Dialog open={confirm} onClose={() => setConfirm(false)} labelledBy="queue-confirm-title" width={440}>
        <div className="sheet">
          <h2 id="queue-confirm-title">{t("queue.confirm.title")}</h2>
          <p>{t("queue.confirm.body")}</p>
          <div className="decision-actions">
            <button className="btn ghost" onClick={() => setConfirm(false)}>{t("ui.cancel")}</button>
            <button className="btn ghost danger" onClick={empty}>{t("queue.empty")}</button>
          </div>
        </div>
      </Dialog>
    </details>
  );
}
