import { describe, expect, it, vi } from "vitest";
import { tFor } from "./i18n";
import { SCREEN_MENU, buildMenus, menuActions, type MenuActions, type MenuState } from "./menus";
import { SCREENS } from "./store";

// The menus are one list: the bar draws it, a narrow window shows it as a sheet and the search
// lists its actions. What is in it, and what is disabled when, is decided here.

const t = tFor("en");

function actions(): MenuActions {
  return {
    screen: vi.fn(), start: vi.fn(), newProject: vi.fn(), newStudy: vi.fn(), report: vi.fn(), importFile: vi.fn(), exportProject: vi.fn(),
    properties: vi.fn(), print: vi.fn(), fullscreen: vi.fn(), theme: vi.fn(), lang: vi.fn(), computation: vi.fn(),
    runStudy: vi.fn(), criteria: vi.fn(), cases: vi.fn(),
    search: vi.fn(), networkCheck: vi.fn(), settings: vi.fn(), keys: vi.fn(), tour: vi.fn(), manual: vi.fn(),
    about: vi.fn(),
  };
}

const work: MenuState = { view: "work", screen: "compare", ready: true, canProjects: true, theme: "light", lang: "en" };
const start: MenuState = { ...work, view: "start" };
const ids = (menus: ReturnType<typeof buildMenus>) => menus.flatMap((m) => m.items.map((i) => i.id));

describe("the menus of a project", () => {
  const menus = buildMenus(t, work, actions());

  it("are the six of an engineering program, in their order", () => {
    expect(menus.map((m) => m.label)).toEqual(["File", "View", "Study", "Results", "Tools", "Help"]);
  });

  it("hold every screen once, under its own name and with its own key", () => {
    const screens = menus.flatMap((m) => m.items.filter((i) => i.id.startsWith("screen.")).map((i) => ({ ...i, menu: m.id })));
    expect(screens.map((s) => s.id).sort()).toEqual(SCREENS.map((s) => `screen.${s}`).sort());
    for (const s of screens) {
      const name = s.id.slice("screen.".length) as (typeof SCREENS)[number];
      expect(s.label).toBe(t(`tab.${name}`));
      expect(s.keys).toBe(String(SCREENS.indexOf(name) + 1));
      expect(s.menu).toBe(SCREEN_MENU[name]);
    }
  });

  it("mark the screen on show, and only that one", () => {
    const current = menus.flatMap((m) => m.items).filter((i) => i.current);
    expect(current.map((i) => i.id)).toEqual(["screen.compare"]);
  });

  it("name every entry, once", () => {
    const all = ids(menus);
    expect(new Set(all).size).toBe(all.length);
    for (const item of menus.flatMap((m) => m.items)) {
      expect(item.label.trim(), item.id).not.toBe("");
      // a key the dictionary does not have comes back as the key itself
      expect(item.label, item.id).not.toMatch(/^(menu|tab|shell|start|ui)\./);
    }
  });

  it("check exactly one theme and one language", () => {
    const view = menus.find((m) => m.id === "view")!;
    const checked = (prefix: string) => view.items.filter((i) => i.id.startsWith(prefix) && i.checked).map((i) => i.id);
    expect(checked("theme.")).toEqual(["theme.light"]);
    expect(checked("lang.")).toEqual(["lang.en"]);
    expect(view.items.filter((i) => i.radio).every((i) => i.checked !== undefined)).toBe(true);
  });

  it("run what they say", () => {
    const a = actions();
    const m = buildMenus(t, work, a);
    const run = (id: string) => m.flatMap((x) => x.items).find((i) => i.id === id)!.run();
    run("screen.twin");
    expect(a.screen).toHaveBeenCalledWith("twin");
    run("theme.dark");
    expect(a.theme).toHaveBeenCalledWith("dark");
    run("lang.sv");
    expect(a.lang).toHaveBeenCalledWith("sv");
    run("file.close");
    run("file.open");
    expect(a.start).toHaveBeenCalledTimes(2);
    run("study.status");
    expect(a.computation).toHaveBeenCalledTimes(1);
  });
});

describe("the menus of the start window", () => {
  const menus = buildMenus(t, start, actions());

  it("are the four that act on projects and on the program", () => {
    expect(menus.map((m) => m.id)).toEqual(["file", "view", "tools", "help"]);
    expect(ids(menus).some((id) => id.startsWith("screen."))).toBe(false);
  });

  it("cannot print or close a project that is not on show", () => {
    const file = menus.find((m) => m.id === "file")!;
    const off = file.items.filter((i) => i.disabled).map((i) => i.id);
    expect(off).toEqual(["file.print", "file.close"]);
  });
});

describe("what a menu cannot do now", () => {
  it("is there, disabled: nothing computed, so no screen, no export and no tour", () => {
    const menus = buildMenus(t, { ...work, ready: false }, actions());
    const off = new Set(menus.flatMap((m) => m.items).filter((i) => i.disabled).map((i) => i.id));
    for (const s of SCREENS) expect(off.has(`screen.${s}`), s).toBe(true);
    for (const id of ["file.export", "file.report", "file.print", "tools.check", "tools.settings", "help.tour"]) expect(off.has(id), id).toBe(true);
    // what does not need results stays
    for (const id of ["file.new", "file.open", "study.status", "tools.keys", "help.about"]) expect(off.has(id), id).toBe(false);
  });

  it("offers the run and the criteria to a project with a network, before its first results too", () => {
    const run = (s: MenuState) => buildMenus(t, s, actions()).flatMap((m) => m.items).find((i) => i.id === "study.run")!;
    expect(run({ ...work, ready: false, hasNetwork: true }).disabled).toBe(false);
    expect(run({ ...work, ready: false, hasNetwork: false }).disabled).toBe(true);
    expect(run(work).disabled).toBe(false);
    const menus = buildMenus(t, work, actions());
    const study = menus.find((m) => m.id === "study")!.items.map((i) => i.id);
    expect(study.slice(-3)).toEqual(["study.run", "study.criteria", "study.status"]);
    // the cases kept are results: they need some
    const cases = (s: MenuState) => buildMenus(t, s, actions()).flatMap((m) => m.items).find((i) => i.id === "results.cases")!;
    expect([cases(work).disabled, cases({ ...work, ready: false }).disabled]).toEqual([false, true]);
  });

  it("is there, disabled: a role that may not make projects", () => {
    const menus = buildMenus(t, { ...work, canProjects: false }, actions());
    const off = menus.flatMap((m) => m.items).filter((i) => i.disabled).map((i) => i.id);
    expect(off).toEqual(["file.new", "file.import"]);
  });
});

describe("the docks", () => {
  it("are listed only where the frame has them, with their state", () => {
    expect(ids(buildMenus(t, work, actions()))).not.toContain("view.tree");
    const a = { ...actions(), toggleTree: vi.fn(), toggleOutput: vi.fn() };
    const view = buildMenus(t, { ...work, treeOpen: true, outputOpen: false }, a).find((m) => m.id === "view")!;
    const tree = view.items.find((i) => i.id === "view.tree")!;
    const output = view.items.find((i) => i.id === "view.output")!;
    expect([tree.checked, tree.keys, output.checked, output.keys]).toEqual([true, "T", false, "O"]);
    // the tree belongs to a project: on the start window it is there and cannot be opened
    const onStart = buildMenus(t, { ...start, treeOpen: true, outputOpen: false }, a).find((m) => m.id === "view")!;
    expect(onStart.items.find((i) => i.id === "view.tree")!.disabled).toBe(true);
    expect(onStart.items.find((i) => i.id === "view.output")!.disabled).toBeFalsy();
  });
});

describe("the network editor's two entries", () => {
  const withEditor = (): MenuActions => ({ ...actions(), editNetwork: vi.fn(), drawNetwork: vi.fn() });
  const fileOf = (s: MenuState, a: MenuActions = withEditor()) => buildMenus(t, s, a).find((m) => m.id === "file")!.items;

  it("are in File where the frame has the editor: a new network with what is made, the open one's with what is its own", () => {
    const got = fileOf(work).map((i) => i.id);
    expect(got.slice(0, 3)).toEqual(["file.new", "file.newStudy", "file.draw"]);
    expect(got.indexOf("file.edit")).toBe(got.indexOf("file.export") + 1);
    expect(fileOf(work).find((i) => i.id === "file.edit")!.label).toBe("Edit network…");
    expect(fileOf(work).find((i) => i.id === "file.draw")!.label).toBe("Draw a new network…");
    // a frame without the editor lists neither, and its report keeps the rule above it
    const plain = fileOf(work, actions());
    expect(plain.some((i) => i.id === "file.edit" || i.id === "file.draw")).toBe(false);
    expect(plain.find((i) => i.id === "file.report")!.sep).toBe(true);
    expect(fileOf(work).find((i) => i.id === "file.report")!.sep).toBe(false);
  });

  it("do what they say, and are disabled where they cannot: no network to edit, no right to make a project", () => {
    const a = withEditor();
    const items = fileOf(work, a);
    items.find((i) => i.id === "file.edit")!.run();
    items.find((i) => i.id === "file.draw")!.run();
    expect(a.editNetwork).toHaveBeenCalledTimes(1);
    expect(a.drawNetwork).toHaveBeenCalledTimes(1);
    const off = (s: MenuState, id: string) => !!fileOf(s).find((i) => i.id === id)!.disabled;
    expect(off({ ...work, ready: false, hasNetwork: false }, "file.edit")).toBe(true);
    expect(off({ ...work, ready: false, hasNetwork: true }, "file.edit")).toBe(false);     // a network is enough: no results needed
    expect(off({ ...start, ready: false, hasNetwork: false }, "file.draw")).toBe(false);   // a new one needs no project at all
    expect(off({ ...work, canProjects: false }, "file.draw")).toBe(true);
    // while the editor is the view, the entry of what it has in hand is the current one
    const editing = fileOf({ ...work, view: "edit", editing: "new" });
    expect([editing.find((i) => i.id === "file.draw")!.current, editing.find((i) => i.id === "file.edit")!.current]).toEqual([true, false]);
    // and the search lists both as actions
    const found = menuActions(buildMenus(t, work, withEditor())).map((f) => f.id);
    expect(found).toEqual(expect.arrayContaining(["file.edit", "file.draw"]));
  });
});

describe("the actions the search lists", () => {
  it("are the menus' own, without the screens, the choices and what is disabled", () => {
    const found = menuActions(buildMenus(t, work, actions()));
    const got = found.map((f) => f.id);
    expect(got).toContain("file.new");
    expect(got).toContain("study.status");
    expect(got).toContain("help.about");
    expect(got.some((id) => id.startsWith("screen.") || id.startsWith("theme.") || id.startsWith("lang."))).toBe(false);
    // the search does not list itself, and the two ways to the start window are one
    expect(got).not.toContain("tools.search");
    expect(got.filter((id) => id === "file.open" || id === "file.close")).toEqual(["file.open"]);
    expect(found.find((f) => f.id === "file.new")!.menu).toBe("File");
    const none = menuActions(buildMenus(t, { ...start, ready: false, canProjects: false }, actions())).map((f) => f.id);
    expect(none).not.toContain("file.new");
    expect(none).not.toContain("help.tour");
  });
});

describe("how the network is drawn", () => {
  const drawing = (s: MenuState) => {
    const a = { ...actions(), netView: vi.fn(), mapTilt: vi.fn(), cableColor: vi.fn() };
    const view = buildMenus(t, s, a).find((m) => m.id === "view")!.items;
    return { a, view, item: (id: string) => view.find((i) => i.id === id)! };
  };

  it("offers the map in plan or tilted, plan unless the person chose 3D", () => {
    const { a, item } = drawing(work);
    expect([item("view.tilt.plan").checked, item("view.tilt.tilt").checked]).toEqual([true, false]);
    expect(item("view.tilt.plan").group).toBe(t("net.tilt"));
    item("view.tilt.tilt").run();
    expect(a.mapTilt).toHaveBeenCalledWith("tilt");
    expect(drawing({ ...work, mapTilt: "tilt" }).item("view.tilt.tilt").checked).toBe(true);
    // the start window draws no network
    expect(drawing(start).item("view.tilt.plan").disabled).toBe(true);
  });

  it("colours the cables by feeder, and by the hour's loading only where a screen has one", () => {
    const { item } = drawing(work);
    expect(item("view.cables.feeder").checked).toBe(true);
    expect(item("view.cables.loading").disabled).toBe(true);           // the capacity screen has no hour
    const twin = drawing({ ...work, screen: "twin", cableLoading: true, cableColor: "loading" });
    expect(twin.item("view.cables.loading").disabled).toBe(false);
    expect(twin.item("view.cables.loading").checked).toBe(true);
    twin.item("view.cables.feeder").run();
    expect(twin.a.cableColor).toHaveBeenCalledWith("feeder");
  });

  it("are choices, not actions: the search does not list them", () => {
    const got = menuActions(buildMenus(t, work, { ...actions(), netView: vi.fn(), mapTilt: vi.fn(), cableColor: vi.fn() })).map((f) => f.id);
    expect(got.some((id) => id.startsWith("view.tilt.") || id.startsWith("view.cables."))).toBe(false);
  });
});
