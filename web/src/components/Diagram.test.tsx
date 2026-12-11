import { act, createRef } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it } from "vitest";
import { Diagram, NetSwitch, type DiagramHandle } from "./Diagram";
import { useStore } from "../lib/store";

// The network as a single-line diagram: the marks it draws from the API's /network answer, the
// colours it takes from the screen that hosts it, the house it rings, and the switch between it and
// the map.
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

/** A busbar with one feeder: a cabinet with two houses on service cables, and a second cabinet beyond it. */
const NETWORK = {
  features: [
    { properties: { layer: "cable", line: 0, from_bus: 1, to_bus: 2, kind: "main", feeder: 0, std_type: "AXQJ 4x240/72", length_m: 115, parallel: 1, fuse_a: 200 } },
    { properties: { layer: "cable", line: 1, from_bus: 2, to_bus: 3, kind: "service", feeder: 0, std_type: "N1XV 4x10", length_m: 18, parallel: 1 } },
    { properties: { layer: "cable", line: 2, from_bus: 2, to_bus: 4, kind: "service", feeder: 0, std_type: "N1XV 4x10", length_m: 22, parallel: 1 } },
    { properties: { layer: "cable", line: 3, from_bus: 2, to_bus: 5, kind: "main", feeder: 0, std_type: "AXQJ 4x150/41", length_m: 60, parallel: 2 } },
    { properties: { layer: "house", cid: 10, bus: 3, address: "Smedslättsvägen 71A" } },
    { properties: { layer: "house", cid: 11, bus: 4, address: "Smedslättsvägen 73" } },
    { properties: { layer: "house", cid: 12, bus: 5, address: "Alviksvägen 4" } },
    { properties: { layer: "substation", trafo_type: "0.4 MVA 10/0.4 kV" } },
  ],
  topology: {
    root: 1,
    buses: [{ bus: 1, kind: "lv_busbar", name: "LV busbar" }, { bus: 2, kind: "cabinet", name: "F1 cabinet 12" },
      { bus: 3, kind: "customer", name: null }, { bus: 4, kind: "customer", name: null }, { bus: 5, kind: "cabinet", name: "F1 cabinet 14" }],
  },
};

let root: Root | null = null;
let host: HTMLElement | null = null;

afterEach(() => {
  act(() => root?.unmount());
  host?.remove();
  root = null;
  host = null;
});

async function mount(node: React.ReactNode): Promise<HTMLElement> {
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root!.render(node); });
  return host;
}

describe("Diagram", () => {
  it("draws the busbar, the cabinets, the cables and the houses of the network", async () => {
    const el = await mount(<Diagram network={NETWORK} ariaLabel="Single-line diagram" selectedCid={11} />);
    expect(el.querySelector("[role='application']")!.getAttribute("aria-label")).toBe("Single-line diagram");
    // three bars: the busbar and the two cabinets; the service points are no bars
    expect([...el.querySelectorAll(".sld-bar[data-bus]")].map((b) => b.getAttribute("data-bus"))).toEqual(["1", "2", "5"]);
    expect(el.querySelector(".sld-bar.is-root")!.getAttribute("data-bus")).toBe("1");
    expect([...el.querySelectorAll(".sld-house")].map((h) => h.getAttribute("data-cid")).sort()).toEqual(["10", "11", "12"]);
    // the two cables between bars, and a service cable for each house that has one
    expect(el.querySelectorAll(".sld-cable")).toHaveLength(2);
    expect(el.querySelectorAll(".sld-house [data-tip='cable']")).toHaveLength(2);
    expect(el.querySelector(".sld-fuse")).not.toBeNull();                         // the feeder's head fuse
    const text = (el.textContent ?? "").replace(/\s/g, " ");
    expect(text).toContain("F1");                                                  // the feeder's tag
    expect(text).toContain("0.4 MVA 10/0.4 kV");
    expect(text).toContain("AXQJ 4x150/41 ×2 · 60 m");                             // a cable's type and length
    expect(text).toContain("F1 cabinet 14");
    expect(text).toContain("71A");                                                 // a house by its number
    expect(el.querySelector(".sld-house.is-selected")!.getAttribute("data-cid")).toBe("11");
  });

  it("takes each mark's colour from its host, again when asked", async () => {
    const handle = createRef<DiagramHandle>();
    let hour = 0;
    const el = await mount(
      <Diagram ref={handle} network={NETWORK} ariaLabel="d"
        houseColor={(cid) => (cid === 10 ? `rgb(${hour}, 0, 0)` : null)}
        cableColor={(line) => (line === 0 ? "rgb(0, 9, 0)" : null)}
        trafoOver={() => hour > 0} />,
    );
    const mark = el.querySelector<SVGElement>(".sld-mark[data-cid='10']")!;
    const other = el.querySelector<SVGElement>(".sld-mark[data-cid='11']")!;
    const wire = el.querySelector<SVGElement>(".sld-cable[data-line='0'] .sld-wire")!;
    expect(mark.style.fill).toBe("rgb(0, 0, 0)");
    expect(other.style.fill).toBe("");                                             // its own ink
    // a cable's state goes over its feeder's colour, which it always carries (lib/netstyle.ts)
    expect(wire.style.getPropertyValue("--paint")).toBe("rgb(0, 9, 0)");
    expect(wire.style.getPropertyValue("--feeder-c")).toMatch(/^var\(--feeder-\d\)$/);
    const quiet = el.querySelector<SVGElement>(".sld-cable:not([data-line='0']) .sld-wire")!;
    expect(quiet.style.getPropertyValue("--paint")).toBe("");                     // no state: its feeder's colour
    expect(el.querySelector(".sld-trafo")!.classList.contains("is-over")).toBe(false);
    hour = 7;
    act(() => handle.current!.repaint());
    expect(mark.style.fill).toBe("rgb(7, 0, 0)");
    expect(el.querySelector(".sld-trafo")!.classList.contains("is-over")).toBe(true);
  });

  it("writes what a bus takes at its bar", async () => {
    const el = await mount(<Diagram network={NETWORK} ariaLabel="d" busNote={(bus) => (bus === 5 ? "2.28 MW generation" : null)} />);
    expect(el.textContent).toContain("2.28 MW generation");
  });
});

describe("NetSwitch", () => {
  const groups = (el: HTMLElement) => [...el.querySelectorAll<HTMLElement>(".net-switch")];

  it("goes between the map and the diagram, and keeps the choice", async () => {
    useStore.getState().setNetView("map");
    const el = await mount(<NetSwitch />);
    // on the map, the map's angle stands before map or diagram
    expect(groups(el).map((g) => g.getAttribute("aria-label"))).toEqual(["Map angle", "Network as"]);
    const [map, diagram] = [...groups(el)[1].querySelectorAll("button")];
    expect(map.getAttribute("aria-pressed")).toBe("true");
    await act(async () => { diagram.click(); });
    expect(useStore.getState().netView).toBe("diagram");
    expect(diagram.getAttribute("aria-pressed")).toBe("true");
    expect(localStorage.getItem("kap.netview")).toBe("diagram");
    // the diagram has no angle to choose
    expect(groups(el).map((g) => g.getAttribute("aria-label"))).toEqual(["Network as"]);
    useStore.getState().setNetView("map");
  });

  it("sees the map in plan or tilted, and keeps the choice", async () => {
    useStore.getState().setNetView("map");
    useStore.getState().setMapTilt("plan");
    const el = await mount(<NetSwitch />);
    const [plan, tilt] = [...groups(el)[0].querySelectorAll("button")];
    expect(plan.getAttribute("aria-pressed")).toBe("true");
    await act(async () => { tilt.click(); });
    expect(useStore.getState().mapTilt).toBe("tilt");
    expect(localStorage.getItem("kap.maptilt")).toBe("tilt");
    useStore.getState().setMapTilt("plan");
  });
});
