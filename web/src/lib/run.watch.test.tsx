import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useLog } from "./log";
import { useRunWatcher, type RunState } from "./run";

// When a run of Study > Run ends, the output window says so and names the report the run archived
// with its results (section 5.7 of the review of 8-12-2026: "Report KAP-… written").
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const RUNNING: RunState = {
  state: "running", quick: true, parts: ["capacity"], started: "2026-12-10T10:00:00Z", finished: null, seconds: null,
  elapsed_s: 12, expected_s: null, stages: { all: ["capacity"], done: [] }, incomplete: false, error: null, report: null,
  refreshed: null, log: [], command: "kapacitet compute --part capacity --quick", default_quick: true, envelopes: false,
  can: { ok: true, code: null },
};

function Watch() {
  useRunWatcher();
  return null;
}

let root: Root | null = null;
let host: HTMLElement | null = null;

afterEach(() => {
  act(() => root?.unmount());
  host?.remove();
  root = null;
  host = null;
  vi.unstubAllGlobals();
});

async function settle() {
  await act(async () => { await new Promise((r) => setTimeout(r, 30)); });
}

describe("the end of a run in the output window", () => {
  it("names the report the run left with its results", async () => {
    useLog.setState({ lines: [] });
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      const body = url.endsWith("/run") ? RUNNING : { boot: "b1" };
      return new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
    }));
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    host = document.createElement("div");
    document.body.appendChild(host);
    root = createRoot(host);
    await act(async () => {
      root!.render(<QueryClientProvider client={client}><Watch /></QueryClientProvider>);
    });
    await settle();
    await act(async () => {
      client.setQueryData(["/run"], { ...RUNNING, state: "done", finished: "2026-12-10T10:01:00Z", seconds: 60,
                                      report: "KAP-20261210-ABCD1234", refreshed: "caches" });
    });
    await settle();
    const texts = useLog.getState().lines.map((l) => l.text);
    expect(texts.some((t) => t.startsWith("The run has ended"))).toBe(true);
    expect(texts).toContain("Report KAP-20261210-ABCD1234 written with the new results.");
  });
});
