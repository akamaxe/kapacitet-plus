import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it } from "vitest";
import { LeversRegion } from "./Levers";

// The region reads every figure from the two results it is given and types none: with them mocked,
// it shows the mocked figures, with the sign the data gives, and nothing at all when neither is there.
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const tornado = {
  order: 7,
  base: { timeseries_kw: 512, binding_mv_pu: 1.06 },
  cases: [
    { key: "pv_pf", level: "cos φ 0.95", timeseries_kw: 498, binding_mv_pu: 0.98 },
    { key: "overload", level: "10 h/yr, up to 120 %", timeseries_kw: 512, binding_mv_pu: 1.06 },
  ],
};
const consumption = { ev_charging: { scenarios: [
  { key: "on_arrival", adopters: { median: 21 } }, { key: "night_spread", adopters: { median: 83.5 } }] } };

let root: Root | null = null;
let host: HTMLElement | null = null;

function render(t: unknown, c: unknown): HTMLElement {
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  act(() => root!.render(<LeversRegion tornado={t as never} consumption={c as never} />));
  return host;
}

afterEach(() => {
  act(() => root?.unmount());
  host?.remove();
  root = null;
  host = null;
});

describe("LeversRegion", () => {
  it("shows each setting with the figures it was given, a loss as a loss", () => {
    const el = render(tornado, consumption);
    const rows = [...el.querySelectorAll("tbody tr")].map((r) => [...r.querySelectorAll("td")].map((d) => d.textContent ?? ""));
    expect(rows).toHaveLength(3);
    expect(rows[0][0]).toContain("cos φ 0.95");
    expect(rows[0].slice(1, 4).map((s) => s.replace(/\s/g, " "))).toEqual(["512 kW", "498 kW", "−2.7 %"]);
    expect(rows[0][4].replace(/\s/g, " ")).toBe("1.06 → 0.98 pu");
    expect(rows[1][3].replace(/\s/g, " ")).toBe("0.0 %");
    expect(rows[2].slice(1, 4).map((s) => s.replace(/\s/g, " "))).toEqual(["21.0 chargers", "83.5 chargers", "+297.6 %"]);
    expect(el.textContent).toContain("order 7");
  });

  it("is not there when neither result is", () => {
    expect(render(undefined, undefined).querySelector("#levers")).toBeNull();
  });
});
