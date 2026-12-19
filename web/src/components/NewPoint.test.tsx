import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Kept, NewPointAnswer } from "./NewPoint";

// A new connection point's answer (POST /api/v1/newpoint) shows the figures it was given and none of
// its own: what the point takes by each study, the fuse against it, what limits it, and the hours a
// connection with conditions is held back in each weather year.
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

function answer(householdFits: boolean) {
  const cond = {
    asked_kw: 40, reference_year: 2025, foresight: "perfect",
    years: [{ year: 2024, hours: 61, kwh: 812, share_pct: 0.9, verified: false },
      { year: 2025, hours: 77, kwh: 1033, share_pct: 1.2, verified: true }],
    hours: { median: 69, min: 61, max: 77 }, kwh: { median: 922, min: 812, max: 1033 },
    share_pct: { median: 1.05, min: 0.9, max: 1.2, p90: 1.17 },
    causes: [{ key: ["import", "bus", 7], kind: "bus", name: "Cabinet 3", new: false, limit_pu: 0.9, hours_per_year: 69 }],
    sizes: { for_loss: [{ loss_pct: 1, median_kw: 33.4, p90_kw: 32.1 }] },
  };
  return {
    id: "a1b2c3d4e5f6", seal: { seq: 12, digest: "9f3c0d1e2a4b5c6d" },
    point: { at_bus: 27, service_m: 40, fuse_a: 35, pv_kw_ac: 60, load_kw: 40, annual_kwh: 6000, azimuth: 180, tilt: 35 },
    service_type: "NAYY 4x50 SE", mv_band_pu: [0.98, 1.06], reference_year: 2025,
    by_end: { "0.98": { mv_pu: 0.98, years: [2024, 2025] } },
    production: { asked_kw: 60, room_kw: 17.91, static_kw: 12.5, mv_pu: 1.06, fits: { hourly: false, static: false },
      inverter_over_fuse: true, baseline_hours: { 2024: 0, 2025: 0 },
      binding: { year: 2025, hour: 4692, reason_code: "over_v", reason_value: 1.09 }, conditional: { ...cond, asked_kw: 60 } },
    consumption: { asked_kw: 40, room_kw: 31.2, room_with_household_kw: householdFits ? 26.4 : 0, static_kw: 22.1,
      static_with_household_kw: 19.8, entitlement_kw: 22.9, fuse_kva: 24.15, household_peak_kw: 4.1, household_fits: householdFits,
      entitlement_fits: { hourly: true, static: true }, fits: { hourly: false, static: false }, fuse_carries: false, mv_pu: 0.98,
      baseline_hours: { 2024: 0, 2025: 0 }, binding: { year: 2024, hour: 211, reason_code: "under_v", reason_value: 0.906 },
      conditional: cond },
  };
}

let root: Root | null = null;
let host: HTMLElement | null = null;

async function render(res: unknown): Promise<HTMLElement> {
  host = document.createElement("div");
  document.body.appendChild(host);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  await act(async () => {
    root = createRoot(host as HTMLElement);
    root.render(<QueryClientProvider client={client}><NewPointAnswer res={res} /></QueryClientProvider>);
  });
  return host;
}

afterEach(() => {
  act(() => root?.unmount());
  host?.remove();
  root = null;
  host = null;
  vi.unstubAllGlobals();
});

describe("the connection studies kept", () => {
  it("lists each with what it asked and what was set beside it, and opens the one picked", async () => {
    const studies = [
      { id: "9ba7a22e1c0d", created: "2026-12-19T20:30:08+00:00", place: "Bus 1", pv_kw_ac: 10000, load_kw: 10000,
        export_profile: "flat", beside: ["Second battery, 5 MW"] },
      { id: "0123456789ab", created: "2026-12-18T09:00:00+00:00", place: "Bus 6", pv_kw_ac: 5000, load_kw: 0, export_profile: "solar" },
    ];
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ studies }), { status: 200,
      headers: { "Content-Type": "application/json" } })));
    const opened: string[] = [];
    host = document.createElement("div");
    document.body.appendChild(host);
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    await act(async () => {
      root = createRoot(host as HTMLElement);
      root.render(<QueryClientProvider client={client}><Kept current="0123456789ab" disabled={false} onOpen={(id) => opened.push(id)} /></QueryClientProvider>);
    });
    await act(async () => { await new Promise((r) => setTimeout(r, 0)); });
    const el = host.querySelector("[data-kept]") as HTMLElement;
    expect(el.querySelector("summary")?.textContent).toBe("Connection studies kept (2)");
    const rows = [...el.querySelectorAll("button.history-item")] as HTMLButtonElement[];
    expect(rows).toHaveLength(2);
    expect(rows[0].textContent).toMatch(/Bus 1.*10\s000\skW of export in any hour and 10\s000\skW of load; beside Second battery, 5\sMW/);
    expect(rows[1].textContent).toMatch(/Bus 6.*5\s000\skW of solar/);
    expect(rows[1].getAttribute("aria-current")).toBe("true");
    act(() => rows[0].click());
    expect(opened).toEqual(["9ba7a22e1c0d"]);
  });
});

describe("a new connection point's answer", () => {
  it("shows each study's figure, the fuse, what limits it and the years held back", async () => {
    const el = await render(answer(true));
    const text = el.textContent ?? "";
    expect(text).toContain("17.9 kW");          // the hourly study's solar
    expect(text).toContain("12.5 kW");          // the static study's
    expect(text).toContain("26.4 kW");          // the load on top of the household
    expect(text).toContain("35 A");             // the fuse
    expect(text).toMatch(/1\.090\spu/);         // what stops more solar (the unit after a no-break space)
    expect(text).toMatch(/0\.906\spu/);         // what stops more load
    const tables = el.querySelectorAll("[data-conditional] table tbody tr");
    expect(tables).toHaveLength(4);             // two years for each side
    expect(text).toContain("(verified)");
    expect(text).toMatch(/larger than the main fuse carries/);
    expect(text).toMatch(/smaller than the household's peak hour/);
    expect(text).not.toMatch(/household alone breaks a limit/);
    // the connection study: the worst year in ten, what holds it back, the size that loses 1 %, and its files
    expect(text).toMatch(/worst year in ten, 1\.2\s%/);
    expect(text).toMatch(/voltage below 0\.90\spu at Cabinet 3, 69 hours a year/);
    expect(text).toMatch(/Up to 33\.4\skW it would lose at most 1\s%/);
    const links = [...el.querySelectorAll("a[download]")].map((a) => a.getAttribute("href"));
    expect(links).toEqual(["/api/v1/newpoint/a1b2c3d4e5f6/report.pdf?lang=en", "/api/v1/newpoint/a1b2c3d4e5f6/report.docx?lang=en",
      "/api/v1/newpoint/a1b2c3d4e5f6/hours.csv"]);
    expect(text).toContain("KAP-NP-A1B2C3D4E5F6");
  });

  it("says who is held back first where another connection was set beside it", async () => {
    const spread = (v: number) => ({ median: v, min: v, max: v, p90: v });
    const rule = (firm: number, hours: number, pct: number) => ({ firm_kw: firm, hours: spread(hours), kwh: spread(hours * 10),
      share_pct: { ...spread(pct), p90: pct + 0.2 } });
    const quiet = rule(60, 0, 0);
    const res = { ...answer(true), sharing: { studied: "studied", others: [{ key: "other1", label: "Load B" }], result: {
      members: [{ key: "studied", label: "This connection" }, { key: "other1", label: "Load B" }],
      sides: {
        export: { mv_pu: 1.06, members: ["studied", "other1"],
          range: { studied: { first: quiet, equal: quiet, last: quiet }, other1: { first: quiet, equal: quiet, last: quiet } } },
        import: { mv_pu: 0.98, members: ["studied", "other1"],
          orders: [{ order: ["studied", "other1"], verified: { violations: 0 } }, { order: ["other1", "studied"], verified: { violations: 0 } }],
          equal: { verified: { violations: 0 } },
          range: { studied: { first: rule(26.4, 69, 1.1), equal: rule(18.2, 240, 4.3), last: rule(0, 240, 7.9) },
            other1: { first: rule(26.4, 12, 0.3), equal: rule(13.7, 240, 4.3), last: rule(0, 240, 11.6) } } },
      } } } };
    const el = await render(res);
    const text = el.querySelector("[data-sharing]")?.textContent ?? "";
    expect(text).toContain("Who is held back first");
    expect(text).toContain("Load B");
    // a side nobody is held back on is one line; the other is a row per connection and rule
    expect(text).toMatch(/Export: every connection fits in every hour under either rule/);
    const rows = [...el.querySelectorAll("[data-sharing-side='import'] tbody tr")].map((r) => r.textContent ?? "");
    expect(rows).toHaveLength(6);
    expect(rows[0]).toMatch(/This connection.*First in line.*26\.4.*69.*1\.1\s%.*1\.3\s%/);
    expect(rows[2]).toMatch(/Last in line.*240.*7\.9\s%/);
    expect(rows[3]).toMatch(/Load B.*First in line/);
    expect(text).toMatch(/1\.1\s% of its energy held back first in line, 4\.3\s% with equal shares and 7\.9\s% last in line/);
    expect(text).toMatch(/0 hours worse than the grid without the connections/);
  });

  it("says when the household alone does not fit", async () => {
    const el = await render(answer(false));
    expect(el.textContent).toMatch(/household alone breaks a limit/);
  });
});
