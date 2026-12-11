import { LANGS, LANG_NAMES, type Lang, type TFn } from "./i18n";
import { SCREENS, type CableColor, type MapTilt, type NetView, type Screen, type Theme, type View } from "./store";

/**
 * The menus, as data. One list feeds the menu bar, the sheet a narrow window shows in its place
 * and the actions the search finds, so the three cannot drift apart. Only what exists is listed:
 * an entry is something the program does, and one it cannot do now is there but disabled.
 */
export interface MenuItem {
  id: string;
  label: string;
  /** the keys that do the same, as the key sheet writes them */
  keys?: string;
  run: () => void;
  disabled?: boolean;
  /** a choice or a switch: its state. A plain action has none. */
  checked?: boolean;
  /** one of a group of which exactly one is checked */
  radio?: boolean;
  /** the screen on show */
  current?: boolean;
  /** a rule above this entry */
  sep?: boolean;
  /** the name of the group this entry begins, said above it */
  group?: string;
}

export interface Menu {
  id: "file" | "view" | "study" | "results" | "tools" | "help";
  label: string;
  items: MenuItem[];
}

/** What the menus depend on. */
export interface MenuState {
  view: View;
  screen: Screen;
  /** the project in use has results, so its screens have something to show */
  ready: boolean;
  /** the project in use has a network, so it can be computed (with or without results yet) */
  hasNetwork?: boolean;
  /** the signed-in role may make, open and change projects */
  canProjects: boolean;
  /** whether this role may make and build studies (undefined: it may) */
  canStudies?: boolean;
  theme: Theme;
  lang: Lang;
  /** the docks of the workbench; undefined where the frame has none */
  treeOpen?: boolean;
  outputOpen?: boolean;
  /** the screens this installation shows, in their order, and each one's name (lib/features.ts);
      all of them, under their own names, when left out */
  screens?: Screen[];
  label?: (s: Screen) => string;
  /** the envelopes are on: the DSO's settings, which live with their operation, are offered */
  envelopes?: boolean;
  /** the maps' background: whether it is drawn, and whether the installation offers one at all */
  basemap?: { on: boolean; offered: boolean };
  /** how the network is drawn where a screen draws it (lib/store.ts) */
  netView?: NetView;
  /** the maps in plan or tilted in 3D, and what colours the cables (lib/store.ts) */
  mapTilt?: MapTilt;
  cableColor?: CableColor;
  /** the screen on show has the hour's loading to colour its cables by (the neighbourhood) */
  cableLoading?: boolean;
  /** what the network editor has in hand while it is the view (lib/editor.ts) */
  editing?: "project" | "new";
}

/** What the menus do. The frame supplies these; the list only says which is where. */
export interface MenuActions {
  screen: (s: Screen) => void;
  start: () => void;
  newProject: () => void;
  newStudy: () => void;
  /** the network editor on the open project's network, or on one drawn from nothing (screens/NetworkEditor.tsx) */
  editNetwork?: () => void;
  drawNetwork?: () => void;
  /** the capacity report of the project in view: the PDF, or the same content as DOCX */
  report: (format: "pdf" | "docx") => void;
  importFile: () => void;
  exportProject: () => void;
  properties: () => void;
  print: () => void;
  toggleTree?: () => void;
  toggleOutput?: () => void;
  /** the maps' background off or on, for this person (lib/basemap.ts) */
  toggleBasemap?: () => void;
  /** the network on the map or as a single-line diagram (components/Diagram.tsx) */
  netView?: (v: NetView) => void;
  /** the maps in plan or tilted in 3D; the cables by their feeder or the hour's loading */
  mapTilt?: (v: MapTilt) => void;
  cableColor?: (v: CableColor) => void;
  fullscreen: () => void;
  theme: (t: Theme) => void;
  lang: (l: Lang) => void;
  computation: () => void;
  /** Study > Run, the study's criteria and the cases kept (components/RunStudy.tsx) */
  runStudy: () => void;
  criteria: () => void;
  cases: () => void;
  /** the DSO's recent decisions set against the hourly study (components/DecisionsSheet.tsx) */
  decisions?: () => void;
  /** a new connection point on a new service cable, on the request screen (components/NewPoint.tsx) */
  newPoint?: () => void;
  search: () => void;
  networkCheck: () => void;
  settings: () => void;
  keys: () => void;
  tour: () => void;
  manual: () => void;
  about: () => void;
}

/** Which menu each screen is found in: looking at the network, studying it, reading results. */
export const SCREEN_MENU: Record<Screen, "view" | "study" | "results"> = {
  national: "view",
  twin: "view",
  compare: "study",
  request: "study",
  operation: "study",
  scenarios: "study",
  report: "results",
  method: "results",
};

const THEMES: Theme[] = ["light", "dark", "system"];

export function buildMenus(t: TFn, s: MenuState, a: MenuActions): Menu[] {
  const work = s.view === "work";
  // a screen needs results to show
  const shown = s.screens ?? SCREENS;
  const screens = (menu: "view" | "study" | "results"): MenuItem[] =>
    shown.filter((sc) => SCREEN_MENU[sc] === menu).map((sc) => ({
      id: `screen.${sc}`,
      label: s.label ? s.label(sc) : t(`tab.${sc}`),
      keys: String(shown.indexOf(sc) + 1),
      run: () => a.screen(sc),
      disabled: !s.ready,
      current: work && s.screen === sc,
    }));

  const file: Menu = {
    id: "file",
    label: t("menu.file"),
    items: [
      { id: "file.new", label: t("start.new"), run: a.newProject, disabled: !s.canProjects },
      { id: "file.newStudy", label: t("menu.file.newStudy"), run: a.newStudy, disabled: s.canStudies === false },
      // the network editor on a network drawn from nothing but its transformer (screens/NetworkEditor.tsx)
      ...(a.drawNetwork ? [{ id: "file.draw", label: t("menu.file.draw"), run: a.drawNetwork, disabled: !s.canProjects,
        current: s.view === "edit" && s.editing === "new" }] : []),
      { id: "file.open", label: t("menu.file.open"), keys: "0", run: a.start },
      { id: "file.import", label: t("menu.file.import"), run: a.importFile, disabled: !s.canProjects },
      { id: "file.export", label: t("menu.file.export"), run: a.exportProject, disabled: !s.ready },
      // the same editor on the open project's network: what it draws is saved as a project of its own
      ...(a.editNetwork ? [{ id: "file.edit", label: t("menu.file.edit"), run: a.editNetwork, disabled: !(s.hasNetwork ?? s.ready),
        current: s.view === "edit" && s.editing === "project", sep: true }] : []),
      { id: "file.report", label: t("menu.file.reportPdf"), run: () => a.report("pdf"), disabled: !s.ready, sep: !a.editNetwork },
      { id: "file.reportDocx", label: t("menu.file.report"), run: () => a.report("docx"), disabled: !s.ready },
      { id: "file.properties", label: t("menu.file.properties"), run: a.properties },
      { id: "file.print", label: t("menu.file.print"), keys: "Ctrl P", run: a.print, disabled: !work || !s.ready, sep: true },
      { id: "file.close", label: t("menu.file.close"), run: a.start, disabled: s.view === "start", sep: true },
    ],
  };

  const docks: MenuItem[] = [];
  if (a.toggleTree) docks.push({ id: "view.tree", label: t("menu.view.tree"), keys: "T", run: a.toggleTree, checked: !!s.treeOpen, disabled: !work });
  if (a.toggleOutput) docks.push({ id: "view.output", label: t("menu.view.output"), keys: "O", run: a.toggleOutput, checked: !!s.outputOpen });
  // a background the installation does not offer cannot be turned on here; the entry says it is off
  if (a.toggleBasemap) docks.push({ id: "view.basemap", label: t("menu.view.basemap"), run: a.toggleBasemap,
    checked: !!s.basemap?.on, disabled: !s.basemap?.offered });
  // the two screens that look at the network; the start window has no study on show
  const looks = work ? screens("view") : [];
  const frame: MenuItem[] = [...docks, { id: "view.fullscreen", label: t("shell.fullscreen"), keys: "F", run: a.fullscreen }];
  if (looks.length && frame.length) frame[0] = { ...frame[0], sep: true };
  // the two ways a screen draws the network; the key V goes from one to the other
  const drawn: MenuItem[] = a.netView
    ? (["map", "diagram"] as NetView[]).map((v, i): MenuItem => ({
        id: `view.net.${v}`,
        label: t(`menu.view.net.${v}`),
        ...(v !== (s.netView ?? "map") ? { keys: "V" } : {}),
        run: () => a.netView!(v),
        checked: (s.netView ?? "map") === v,
        radio: true,
        disabled: !work,
        ...(i === 0 ? { sep: true, group: t("net.view") } : {}),
      }))
    : [];
  // the maps seen from straight above, as a network map is drawn, or tilted with the houses raised
  const tilted: MenuItem[] = a.mapTilt
    ? (["plan", "tilt"] as MapTilt[]).map((v, i): MenuItem => ({
        id: `view.tilt.${v}`,
        label: t(`menu.view.tilt.${v}`),
        run: () => a.mapTilt!(v),
        checked: (s.mapTilt ?? "plan") === v,
        radio: true,
        disabled: !work,
        ...(i === 0 ? { sep: true, group: t("net.tilt") } : {}),
      }))
    : [];
  // the cables by their feeder, as on every screen, or by the hour's loading where there is one
  const cables: MenuItem[] = a.cableColor
    ? (["feeder", "loading"] as CableColor[]).map((v, i): MenuItem => ({
        id: `view.cables.${v}`,
        label: t(`menu.view.cables.${v}`),
        run: () => a.cableColor!(v),
        checked: (s.cableColor ?? "feeder") === v,
        radio: true,
        disabled: !work || !s.cableLoading,
        ...(i === 0 ? { sep: true, group: t("net.cables") } : {}),
      }))
    : [];
  const view: Menu = {
    id: "view",
    label: t("menu.view"),
    items: [
      ...looks,
      ...frame,
      ...drawn,
      ...tilted,
      ...cables,
      ...THEMES.map((th, i): MenuItem => ({
        id: `theme.${th}`,
        label: t(`shell.theme.${th}`),
        run: () => a.theme(th),
        checked: s.theme === th,
        radio: true,
        ...(i === 0 ? { sep: true, group: t("ui.theme") } : {}),
      })),
      ...LANGS.map((l, i): MenuItem => ({
        id: `lang.${l}`,
        label: LANG_NAMES[l],
        run: () => a.lang(l),
        checked: s.lang === l,
        radio: true,
        ...(i === 0 ? { sep: true, group: t("shell.language") } : {}),
      })),
    ],
  };

  const study: Menu = {
    id: "study",
    label: t("menu.study"),
    items: [
      ...screens("study"),
      // a project with a network can be computed, with results on show or before its first ones
      { id: "study.run", label: t("menu.study.run"), run: a.runStudy, disabled: !(s.hasNetwork ?? s.ready), sep: true },
      { id: "study.criteria", label: t("menu.study.criteria"), run: a.criteria, disabled: !(s.hasNetwork ?? s.ready) },
      ...(a.newPoint ? [{ id: "study.newpoint", label: t("menu.study.newpoint"), run: a.newPoint, disabled: !s.ready }] : []),
      { id: "study.status", label: t("menu.study.status"), run: a.computation },
    ],
  };

  const results: Menu = {
    id: "results",
    label: t("menu.results"),
    items: [...screens("results"), { id: "results.cases", label: t("menu.results.cases"), run: a.cases, disabled: !s.ready, sep: true },
      ...(a.decisions ? [{ id: "results.decisions", label: t("menu.results.decisions"), run: a.decisions, disabled: !s.ready }] : [])],
  };

  const tools: Menu = {
    id: "tools",
    label: t("menu.tools"),
    items: [
      { id: "tools.search", label: t("menu.tools.search"), keys: "Ctrl K", run: a.search },
      { id: "tools.check", label: t("menu.tools.check"), run: a.networkCheck, disabled: !s.ready, sep: true },
      ...(s.envelopes === false ? [] : [{ id: "tools.settings", label: t("menu.tools.settings"), run: a.settings, disabled: !s.ready }]),
      { id: "tools.keys", label: t("menu.tools.keys"), keys: "?", run: a.keys, sep: true },
    ],
  };

  const help: Menu = {
    id: "help",
    label: t("menu.help"),
    items: [
      { id: "help.tour", label: t("menu.help.tour"), run: a.tour, disabled: !s.ready },
      { id: "help.manual", label: t("start.manual"), run: a.manual },
      { id: "help.about", label: t("menu.help.about"), run: a.about, sep: true },
    ],
  };

  // the start window has no study on show: its menus are the ones that act on projects and on
  // the program. Inside a project the studies and their results have their own.
  return work ? [file, view, study, results, tools, help] : [file, view, tools, help];
}

/** Every entry that is an action and not a screen, a theme or a language: what the search lists. */
export function menuActions(menus: Menu[]): (MenuItem & { menu: string })[] {
  const seen = new Set<string>();
  const out: (MenuItem & { menu: string })[] = [];
  for (const menu of menus) {
    for (const item of menu.items) {
      if (item.id.startsWith("screen.") || item.radio || item.disabled || item.id === "tools.search") continue;
      // "Open project…" and "Close project" both lead to the start window: one entry is enough
      const key = item.id === "file.close" ? "file.open" : item.id;
      if (seen.has(key)) continue;
      seen.add(key);
      out.push({ ...item, menu: menu.label });
    }
  }
  return out;
}
