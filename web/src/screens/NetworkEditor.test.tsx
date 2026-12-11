import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import NetworkEditor from "./NetworkEditor";
import { useEditor } from "../lib/editor";
import { useStore } from "../lib/store";

// The network editor: the open project's network (GET /network/tables) on the single-line diagram,
// changed with the bar's actions and the fields of what is picked, checked by POST /check and handed to
// the new-project steps as their network. It writes nothing itself.
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const row = (columns: string[], values: string[]) => Object.fromEntries(columns.map((c, i) => [c, values[i] ?? ""]));
const table = (columns: string[], rows: string[][]) => ({ columns, rows: rows.map((r) => row(columns, r)) });

/** A busbar (1) with one feeder: a cabinet (2) with two customers on service cables (3, 4). */
const TABLES = {
  name: "Smedslätten", origin: { kind: "reference" }, synthetic: false, medium_voltage: false,
  tables: {
    buses: table(["bus_id", "kind", "name", "lon", "lat"], [["1", "substation", "LV busbar", "17.96", "59.32"], ["2", "cabinet", "K12", "17.961", "59.321"],
      ["3", "service", "", "17.962", "59.322"], ["4", "service", "", "17.963", "59.323"]]),
    lines: table(["line_id", "from_bus", "to_bus", "length_m", "std_type", "parallel", "fuse_a"], [["0", "1", "2", "115", "AXQJ 4x240/72", "1", "200"],
      ["1", "2", "3", "18", "N1XV 4x10", "1", ""], ["2", "2", "4", "22", "N1XV 4x10", "1", ""]]),
    transformer: table(["lv_bus", "sn_mva", "vn_hv_kv", "vn_lv_kv", "vk_percent", "vkr_percent"], [["1", "0.4", "10", "0.4", "4", "1.325"]]),
    customers: table(["customer_id", "bus", "fuse_a"], [["10", "3", "20"], ["11", "4", "20"]]),
  },
};

let root: Root | null = null;
let host: HTMLElement | null = null;
let posted: { url: string; body: any }[] = [];

beforeEach(() => {
  useEditor.setState({ target: "project", key: null, from: "", synthetic: false, net: null, past: [], future: [], pick: null, aside: {} });
  useStore.setState({ view: "edit", startIntent: null });
  posted = [];
});

afterEach(() => {
  act(() => root?.unmount());
  host?.remove();
  root = null;
  host = null;
  vi.unstubAllGlobals();
});

/** A 20 kV busbar (1) with one section to a bus (2) that has a connection point: a peak, no fuse. */
const MV_TABLES = {
  name: "Matarledning 20 kV", origin: { kind: "template" }, synthetic: true, medium_voltage: true,
  tables: {
    buses: table(["bus_id", "kind", "name"], [["1", "substation", "Bus 1"], ["2", "cabinet", "Bus 2"]]),
    lines: table(["line_id", "from_bus", "to_bus", "length_m", "std_type", "parallel"], [["0", "1", "2", "2820", "NA2XS2Y 1x240 RM/25 12/20 kV", "1"]]),
    transformer: table(["lv_bus", "sn_mva", "vn_hv_kv", "vn_lv_kv"], [["1", "25", "110", "20"]]),
    customers: table(["customer_id", "bus", "peak_kw", "annual_kwh"], [["P2", "2", "400", ""]]),
  },
};

async function render(tables: unknown = TABLES): Promise<HTMLElement> {
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const path = String(url).replace("/api/v1", "");
    const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
    if (init?.method === "POST") {
      posted.push({ url: path, body: JSON.parse(String(init.body)) });
      return json({ usable: true, score: 70, tables: { buses: 5, lines: 4, transformer: 1, customers: 2 }, findings: [] });
    }
    if (path === "/meta") return json({ site: "Smedslätten", dataset: { id: "reference", imported: false } });
    if (path === "/network/tables") return json(tables);
    if (path === "/cable-types") return json({ types: [{ type: "AXQJ 4x150/41" }] });
    if (path === "/auth/me") return json({ enabled: false, user: null, can: {}, needs: {} });
    throw new Error(`unexpected request ${path}`);
  }));
  host = document.createElement("div");
  document.body.appendChild(host);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  root = createRoot(host);
  await act(async () => {
    root!.render(<QueryClientProvider client={client}><NetworkEditor /></QueryClientProvider>);
  });
  await act(async () => { await new Promise((r) => setTimeout(r, 30)); });
  return host;
}

const button = (el: HTMLElement, name: RegExp) => [...el.querySelectorAll("button")].find((b) => name.test(b.textContent ?? ""))!;
const press = async (el: HTMLElement, name: RegExp) => { await act(async () => { button(el, name).click(); }); };
/** A press and a release on a mark of the diagram, as a click without a drag between. */
async function pickMark(mark: Element) {
  await act(async () => {
    for (const type of ["pointerdown", "pointerup"]) {
      const event = new MouseEvent(type, { bubbles: true, clientX: 10, clientY: 10, button: 0 });
      // jsdom has no PointerEvent: a mouse's press, so that no touch's hover is looked up
      Object.defineProperty(event, "pointerType", { value: "mouse" });
      Object.defineProperty(event, "pointerId", { value: 1 });
      mark.dispatchEvent(event);
    }
  });
}

describe("the network editor", () => {
  it("opens on the project's network, drawn as a single-line diagram", async () => {
    const el = await render();
    expect(el.querySelector(".panel-title")!.textContent).toBe("Edit the network");
    expect([...el.querySelectorAll(".sld-bar[data-bus]")]).toHaveLength(2);          // the busbar and the cabinet
    expect([...el.querySelectorAll(".sld-house")]).toHaveLength(2);
    expect(el.textContent).toContain("4 buses, 3 cables and 2 customers.");
    expect(button(el, /^Undo$/).disabled).toBe(true);
    expect(button(el, /Insert cabinet in cable/).disabled).toBe(true);
    expect(button(el, /^Remove$/).disabled).toBe(true);
    // every action of the bar carries its word
    for (const b of el.querySelectorAll(".editor-bar button")) expect(b.textContent!.trim().length).toBeGreaterThan(3);
  });

  it("adds from the bus that is picked, shows what is picked with its data, and undoes", async () => {
    const el = await render();
    // nothing picked: a feeder leaves the busbar
    await press(el, /Add feeder/);
    expect(el.textContent).toContain("5 buses, 4 cables and 2 customers. 1 changes since it was opened.");
    expect(el.querySelector(".inspector-title")!.textContent).toBe("Cabinet 5");
    expect(el.querySelector(".is-picked")).not.toBeNull();
    // a customer on a service cable from that cabinet, and another beside it: the cable is the kind the
    // network's service cables are
    await press(el, /Add customer/);
    await press(el, /Add customer/);
    const net = useEditor.getState().net!;
    expect(net.customers.rows.map((c) => c.customer_id)).toEqual(["10", "11", "12", "13"]);
    expect(net.lines.rows.slice(-2).map((l) => [l.from_bus, l.std_type])).toEqual([["5", "N1XV 4x10"], ["5", "N1XV 4x10"]]);
    expect(el.querySelector(".inspector-title")!.textContent).toBe("Customer 13");
    await press(el, /^Undo$/);
    expect(useEditor.getState().net!.customers.rows).toHaveLength(3);
    await press(el, /^Redo$/);
    expect(useEditor.getState().net!.customers.rows).toHaveLength(4);
  });

  it("picks a cable on the diagram, sets its length and puts a cabinet into it", async () => {
    const el = await render();
    await pickMark(el.querySelector(".sld-cable[data-line='0'] .sld-hit")!);
    expect(el.querySelector(".inspector-title")!.textContent).toBe("Cable 0");
    const length = [...el.querySelectorAll<HTMLInputElement>(".ed-field input")].find((i) => i.defaultValue === "115")!;
    await act(async () => {
      length.value = "not a number";
      length.dispatchEvent(new FocusEvent("focusout", { bubbles: true }));
    });
    expect(el.querySelector(".ed-bad")).not.toBeNull();                                // said, and not written
    expect(useEditor.getState().net!.lines.rows[0].length_m).toBe("115");
    const again = [...el.querySelectorAll<HTMLInputElement>(".ed-field input")].find((i) => i.defaultValue === "115")!;
    await act(async () => {
      again.value = "120,5";                                                           // a Swedish decimal comma
      again.dispatchEvent(new FocusEvent("focusout", { bubbles: true }));
    });
    expect(useEditor.getState().net!.lines.rows[0].length_m).toBe("120.5");
    await press(el, /Insert cabinet in cable/);
    const lines = useEditor.getState().net!.lines.rows;
    expect(lines).toHaveLength(4);
    expect(lines.filter((l) => l.length_m === "60.25")).toHaveLength(2);
    // the bar of a bus is picked along its whole length, over the cables that leave it
    await pickMark(el.querySelector("line.sld-hit[data-pick='bus'][data-id='1']")!);
    expect(el.querySelector(".inspector-title")!.textContent).toBe("Cabinet 2");
    await press(el, /^Remove$/);
    expect(useEditor.getState().net!.buses.rows.map((b) => b.bus_id)).toEqual(["1", "5"]);
    expect(useEditor.getState().net!.customers.rows).toHaveLength(0);
  });

  it("picks anything from a list too, so the keyboard reaches what the pointer does", async () => {
    const el = await render();
    const list = el.querySelector<HTMLSelectElement>(".panel select")!;
    expect([...list.querySelectorAll("optgroup")].map((g) => g.label)).toEqual(["Buses", "Cables", "Customers"]);
    expect(list.querySelectorAll("option")).toHaveLength(2 + 4 + 3 + 2);            // nothing, the transformer, and every row
    expect([...list.querySelectorAll("option")].find((o) => o.value === "line:1")!.textContent).toBe("1: K12 to Service point 3");
    const choose = async (value: string) => {
      await act(async () => {
        list.value = value;
        list.dispatchEvent(new Event("change", { bubbles: true }));
      });
    };
    await choose("customer:11");
    expect(el.querySelector(".inspector-title")!.textContent).toBe("Customer 11");
    expect(el.querySelector(".sld-house .is-picked, .sld-house.is-picked, [data-pick='house'].is-picked")).not.toBeNull();
    await choose("transformer");
    expect(el.querySelector(".inspector-title")!.textContent).toBe("Transformer");
    expect(el.querySelector(".sld-trafo.is-picked")).not.toBeNull();
    await choose("");
    expect(el.querySelector(".inspector-title")!.textContent).toBe("The network");   // no picked thing's sheet above it
    expect(el.querySelector(".is-picked")).toBeNull();
  });

  it("checks the network with the server and hands it to the new-project steps, writing nothing itself", async () => {
    const el = await render();
    await press(el, /Add feeder/);
    await press(el, /Check the network/);
    await act(async () => { await new Promise((r) => setTimeout(r, 20)); });
    expect(posted.map((p) => p.url)).toEqual(["/check"]);
    expect(el.textContent).toContain("Usable");
    expect(Object.keys(posted[0].body.files).sort()).toEqual(["buses", "customers", "lines", "transformer"]);
    expect(posted[0].body.files.buses.split("\n")).toHaveLength(7);                    // the header, five buses and the last line's end
    await press(el, /Save as a new project/);
    const { view, startIntent } = useStore.getState();
    expect(view).toBe("start");
    expect(startIntent!.draft).toMatchObject({ name: "Smedslätten, edited", from: "Smedslätten", synthetic: false });
    expect(startIntent!.draft!.files.lines.split("\n")[0]).toBe("line_id,from_bus,to_bus,length_m,std_type,parallel,fuse_a");
    expect(posted).toHaveLength(1);                                                    // the save posted nothing: the steps do
  });

  it("edits a medium-voltage network as one: connection points with a peak, and no fuse of the editor's", async () => {
    const el = await render(MV_TABLES);
    expect(el.textContent).toContain("2 buses, 1 cables and 1 connection points.");
    expect(button(el, /Add connection point/)).toBeTruthy();
    expect([...el.querySelectorAll("optgroup")].map((g) => (g as HTMLOptGroupElement).label)).toEqual(["Buses", "Cables", "Connection points"]);
    await pickMark(el.querySelector("line.sld-hit[data-pick='bus'][data-id='1']")!);
    await press(el, /Add connection point/);
    const net = useEditor.getState().net!;
    expect(net.customers.columns).toEqual(["customer_id", "bus", "peak_kw", "annual_kwh"]);      // no fuse column is made up
    expect(net.customers.rows.at(-1)).toMatchObject({ customer_id: "C2", peak_kw: "100" });
    expect(net.lines.rows.at(-1)).toMatchObject({ from_bus: "2", std_type: "NA2XS2Y 1x240 RM/25 12/20 kV" });
    expect(el.querySelector(".inspector-title")!.textContent).toBe("Connection point C2");
    expect([...el.querySelectorAll(".ed-field > span:first-child")].map((x) => x.textContent)).toEqual(
      expect.arrayContaining(["Peak load", "Annual consumption"]));
    await press(el, /Save as a new project/);
    expect(useStore.getState().startIntent!.draft).toMatchObject({ from: "Matarledning 20 kV", synthetic: true });
  });

  it("draws a new network from its transformer when that is what is asked for", async () => {
    useEditor.getState().setTarget("new");
    const el = await render();
    expect(el.textContent).toContain("1 buses, 0 cables and 0 customers.");
    expect(button(el, /Save as a new project/).disabled).toBe(true);                   // nothing to build on yet
    await press(el, /Add feeder/);
    await press(el, /Add customer/);
    expect(useEditor.getState().net!.customers.rows[0]).toMatchObject({ customer_id: "C1", fuse_a: "16" });
    await press(el, /Save as a new project/);
    expect(useStore.getState().startIntent!.draft).toMatchObject({ name: "New network", from: "" });
  });
});
