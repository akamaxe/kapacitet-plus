/**
 * Study > Run (api/run.py): the capacity of the project in use computed again from the app, in a
 * process of its own. What the server says of a run, where it stands in one line, and the watcher
 * that tells the workbench when a run ends, whichever screen is on show.
 */
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { toast } from "../components/Toast";
import { useApi } from "./api";
import { duration } from "./format";
import { useT } from "./i18n";
import { log } from "./log";
import { useStore } from "./store";
import { reloadAfterRestart } from "./upload";

export interface RunState {
  state: "idle" | "running" | "done" | "failed" | "cancelled";
  quick: boolean;
  parts: string[];
  started: string | null;
  finished: string | null;
  seconds: number | null;
  elapsed_s: number | null;
  /** how long the last finished run of this kind (quick or full, the same parts) took */
  expected_s: number | null;
  /** the stages of the run, in the order the engine runs them, and those its log says are done */
  stages: { all: string[]; done: string[] };
  /** a run that failed or was stopped left some stages' files newer than the rest */
  incomplete: boolean;
  error: string | null;
  /** the number of the report the run left with its results */
  report: string | null;
  /** how the server forgot the older results: it restarted ("auto") or emptied its caches */
  refreshed: "auto" | "caches" | null;
  log: string[];
  command: string;
  default_quick: boolean;
  envelopes: boolean;
  can: { ok: boolean; code: string | null };
}

/** Where a run stands: the stages done of all, the one it is on, and about how long is left. */
export function runStanding(r: Pick<RunState, "state" | "stages" | "elapsed_s" | "expected_s">): {
  done: number; total: number; current: string | null; leftS: number | null;
} {
  const running = r.state === "running";
  const done = r.stages.all.filter((s) => r.stages.done.includes(s)).length;
  const current = running ? r.stages.all.find((s) => !r.stages.done.includes(s)) ?? null : null;
  // from the last run of its kind; none before one has finished, and never less than nothing
  const leftS = running && r.expected_s != null && r.elapsed_s != null ? Math.max(0, r.expected_s - r.elapsed_s) : null;
  return { done, total: r.stages.all.length, current, leftS };
}

/** The run of the project in use, asked again every few seconds while one is computing. */
export function useRun(fast = false) {
  const running = useRef(false);
  const q = useApi<RunState>("/run", { refetchMs: running.current ? (fast ? 2000 : 5000) : fast ? 10000 : undefined });
  running.current = q.data?.state === "running";
  return q;
}

/**
 * Mounted once by the workbench: when a run ends, say so (the output window, a toast) and bring
 * the page up to date with the new results. The server restarts under its supervisor, and the page
 * loads anew when it is back; without one it has emptied its caches, and the page asks again.
 */
export function useRunWatcher() {
  const t = useT();
  const qc = useQueryClient();
  const lang = useStore((s) => s.lang);
  const run = useRun().data;
  const health = useApi<any>("/health").data;
  const was = useRef<string | null>(null);
  useEffect(() => {
    const now = run?.state ?? null;
    const before = was.current;
    was.current = now;
    if (before !== "running" || !run || now === "running") return;
    if (now === "done") {
      const line = t("run.log.done", { time: duration(lang, run.seconds) });
      toast.info(line);            // a toast is also a line of the output window
      if (run.report) log.step(t("run.log.report", { number: run.report }));
      if (run.refreshed === "auto") void reloadAfterRestart(health?.boot).catch(() => void qc.invalidateQueries());
      else void qc.invalidateQueries();
    } else if (now === "failed") {
      const line = t("run.log.failed", { why: run.error ?? "" });
      toast.error(line);
    } else if (now === "cancelled") {
      log.info(t("run.log.cancelled"));
    }
  }, [run, health?.boot, lang, qc, t]);
}
