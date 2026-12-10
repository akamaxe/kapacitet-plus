import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MvCapacity } from "./MediumVoltage";

// A medium-voltage project's capacity screen reads every figure from /mv-capacity and types none: with
// it mocked, the table shows the mocked buses in MW, what binds each, and the project's own limits.
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const DOC = {
  synthetic: true, network: "Synthetic medium-voltage feeder", trafo_kva: 25000, years: [2024, 2025], mv_band_pu: [1.02, 1.04],
  limits: { v_min_pu: 0.95, v_max_pu: 1.05, v_margin_pu: 0, thermal_limit_pct: 100 },
  buses: [
    { bus: 1, name: "Bus 1", dist_m: 0, generation_kw: 25000, generation_static_kw: 25000, generation_binding: null,
      load_kw: 1917.4, load_static_kw: 1900, load_binding: { reason_code: "under_v", year: 2015 } },
    { bus: 11, name: "Bus 11", dist_m: 7340, generation_kw: 2277, generation_static_kw: 2180,
      generation_binding: { reason_code: "over_v", year: 2020 }, load_kw: 137, load_static_kw: 137, load_binding: { reason_code: "under_v", year: 2015 } },
  ],
};

let root: Root | null = null;
let host: HTMLElement | null = null;

async function render(): Promise<HTMLElement> {
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    expect(url).toBe("/api/v1/mv-capacity");
    return new Response(JSON.stringify({ data: DOC, provenance: {} }), { status: 200, headers: { "Content-Type": "application/json" } });
  }));
  host = document.createElement("div");
  document.body.appendChild(host);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  root = createRoot(host);
  await act(async () => {
    root!.render(<QueryClientProvider client={client}><MvCapacity /></QueryClientProvider>);
  });
  await act(async () => { await new Promise((r) => setTimeout(r, 30)); });
  return host;
}

afterEach(() => {
  act(() => root?.unmount());
  host?.remove();
  root = null;
  host = null;
  vi.unstubAllGlobals();
});

describe("MvCapacity", () => {
  it("shows each bus in MW with what binds it, and the project's limits beside them", async () => {
    const el = await render();
    const rows = [...el.querySelectorAll("tbody tr")].map((r) => [...r.querySelectorAll("th, td")].map((c) => (c.textContent ?? "").replace(/\s/g, " ")));
    expect(rows).toHaveLength(2);
    expect(rows[0][0]).toBe("Bus 1");
    expect(rows[0][2]).toBe("25.00 MW");
    expect(rows[0][4]).toBe("Nothing up to the transformer's rating");    // at the transformer's rating
    expect(rows[0][5]).toBe("1.92 MW");
    expect(rows[0][7]).toBe("A voltage too low (2015)");
    expect(rows[1][1]).toBe("7.3 km");
    expect(rows[1][4]).toBe("A voltage too high (2020)");
    const text = (el.textContent ?? "").replace(/\s/g, " ");
    expect(text).toContain("0.95–1.05 pu");
    expect(text).toContain("between 1.02 and 1.04 pu");
    expect(text).toContain("placeholders");
  });
});

describe("a DSO's medium-voltage network", () => {
  it("says its load shapes are synthetic though its network is the DSO's", async () => {
    const own = { ...DOC, synthetic: false, load_synthetic: true, network: "Nätbolagets 20 kV" };
    vi.stubGlobal("fetch", vi.fn(async () =>
      new Response(JSON.stringify({ data: own, provenance: {} }), { status: 200, headers: { "Content-Type": "application/json" } })));
    host = document.createElement("div");
    document.body.appendChild(host);
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    root = createRoot(host);
    await act(async () => {
      root!.render(<QueryClientProvider client={client}><MvCapacity /></QueryClientProvider>);
    });
    await act(async () => { await new Promise((r) => setTimeout(r, 30)); });
    const text = host.textContent ?? "";
    expect(text).toContain("The network is the DSO's");
    expect(text).not.toContain("A synthetic network");
  });
});
