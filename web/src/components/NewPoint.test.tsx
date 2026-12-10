import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, describe, expect, it } from "vitest";
import { NewPointAnswer } from "./NewPoint";

// A new connection point's answer (POST /api/v1/newpoint) shows the figures it was given and none of
// its own: what the point takes by each study, the fuse against it, what limits it, and the hours a
// connection with conditions is held back in each weather year.
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

function answer(householdFits: boolean) {
  const cond = {
    asked_kw: 40, reference_year: 2025, foresight: "perfect",
    years: [{ year: 2024, hours: 61, kwh: 812, share_pct: 0.9, verified: false },
      { year: 2025, hours: 77, kwh: 1033, share_pct: 1.2, verified: true }],
    hours: { median: 69, min: 61, max: 77 }, kwh: { median: 922, min: 812, max: 1033 }, share_pct: { median: 1.05, min: 0.9, max: 1.2 },
  };
  return {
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
  });

  it("says when the household alone does not fit", async () => {
    const el = await render(answer(false));
    expect(el.textContent).toMatch(/household alone breaks a limit/);
  });
});
