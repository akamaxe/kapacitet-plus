import { lazy, Suspense, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { AppBar, MenuSheet, StatusBar, toggleFullscreen } from "./components/Shell";
import { menuOpen } from "./components/Menu";
import type { FrameDialog } from "./components/FrameDialogs";
import { useT } from "./lib/i18n";
import { MANUAL } from "./lib/links";
import { useEditor } from "./lib/editor";
import { log, useLog } from "./lib/log";
import { responseRefusal } from "./lib/errors";
import { TREE_BESIDE, TREE_RAIL, useMedia } from "./lib/media";
import { buildMenus } from "./lib/menus";
import { useBasemap } from "./lib/basemap";
import { lastScreen, projectFileUrl } from "./lib/projects";
import { useRunWatcher } from "./lib/run";
import { settleOn, whenThere } from "./lib/scroll";
import { PageSkeleton, SplitSkeleton } from "./components/Skeleton";
import { Dialog, modalOpen } from "./components/Dialog";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { Palette } from "./components/Palette";
import { ProjectTree, TreeRail } from "./components/ProjectTree";
import { OutputPanel } from "./components/OutputPanel";
import { Shortcuts } from "./components/Shortcuts";
import { Toasts, toast } from "./components/Toast";
import { Setup } from "./components/Setup";
import { SignIn } from "./components/SignIn";
import { useCan, useMe } from "./lib/auth";
import { Tour, TourOffer, tourSeen } from "./components/Tour";
import { API, useApi } from "./lib/api";
import { OPENING, initUrlSync, scrollPositions, syncUrl, useStore, type Screen } from "./lib/store";
import { featuresOf, screenLabel, useEnvelopeView, useMediumVoltage, visibleScreens } from "./lib/features";

initUrlSync();

const National = lazy(() => import("./screens/National"));
const Twin = lazy(() => import("./screens/Twin"));
const Compare = lazy(() => import("./screens/Compare"));
const Request = lazy(() => import("./screens/Request"));
// a medium-voltage project's capacity and new connection point (engine/mv.py)
const MvCapacity = lazy(() => import("./screens/MediumVoltage").then((m) => ({ default: m.MvCapacity })));
const MvRequest = lazy(() => import("./screens/MediumVoltage").then((m) => ({ default: m.MvRequest })));
const Operation = lazy(() => import("./screens/Operation"));
const Report = lazy(() => import("./screens/Report"));
const Scenarios = lazy(() => import("./screens/Scenarios"));
const Method = lazy(() => import("./screens/Method"));
const Start = lazy(() => import("./screens/Start"));
const Study = lazy(() => import("./screens/Study"));
const NetworkEditor = lazy(() => import("./screens/NetworkEditor"));
const FrameDialogs = lazy(() => import("./components/FrameDialogs"));

/**
 * What a screen looks like while its code arrives: the same skeleton the screen shows while
 * its data arrives, so the first visit changes once, not twice.
 */
function ScreenSkeleton({ screen }: { screen: Screen }) {
  if (screen === "national") return <SplitSkeleton wide />;
  if (screen === "twin" || screen === "request") return <SplitSkeleton />;
  if (screen === "compare" || screen === "report" || screen === "operation") return <PageSkeleton bar hero blocks={2} />;
  if (screen === "method") return <PageSkeleton bar blocks={2} />;
  return <PageSkeleton blocks={1} />;
}

/**
 * With sign-in on (KAPACITET_AUTH=oidc), nothing but the sign-in page shows until someone with a
 * Kapacitet+ role is signed in; the screens' own requests would only be refused. With it off, or
 * on a server too old to say, the application opens as it always has.
 */
export default function App() {
  const me = useMe();
  if (me.isPending) return null;
  const gate = me.data?.enabled && (!!me.data.misconfigured || !(me.data.user && me.data.user.roles.length > 0));
  return gate ? <SignIn me={me.data!} /> : <Main />;
}

function Main() {
  const t = useT();
  const screen = useStore((s) => s.screen);
  // the start window (the projects), the workbench on `screen`, or a study of many stations
  const view = useStore((s) => s.view);
  const studyId = useStore((s) => s.study);
  // a fresh clone has no results: say how to make them instead of showing empty screens
  const health = useApi<any>("/health");
  const setupNeeded = health.data && health.data.parts && !health.data.parts.results?.ready;
  // the parts this installation shows: a screen of a part that is off is nowhere, and a link to it
  // opens the capacity screen (lib/features.ts)
  const features = featuresOf(health.data);
  // the open project's envelope view, for the capacity screen's name (lib/features.ts)
  const envView = useEnvelopeView();
  // a medium-voltage project shows its own screens (lib/features.ts MV_SCREENS)
  const mv = useMediumVoltage();
  const shown = visibleScreens(features, mv);
  const shownRef = useRef(shown);
  shownRef.current = shown;
  // the screen drawn: never one of a part that is off, not even for the moment the redirect takes
  const showing: Screen = !health.data || shown.includes(screen) ? screen : OPENING;
  useEffect(() => {
    if (!health.data || view !== "work" || shown.includes(screen)) return;
    toast.info(t("ui.screenOff", { name: t(`tab.${screen}`) }));
    useStore.getState().setScreen(OPENING);
    // the parts are known once /health has answered; until then nothing is redirected
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [health.data, view, screen]);
  // the project the server is on goes into every link; a link made on another one says so once
  const serverDataset: string | undefined = health.data?.dataset;
  // the project's name, once there is something computed to name
  const site: string | undefined = useApi<any>(health.data && !setupNeeded ? "/meta" : null).data?.site;
  useEffect(() => {
    if (!serverDataset) return;
    const st = useStore.getState();
    useStore.setState({ dataset: serverDataset });
    if (st.linkDataset && st.linkDataset !== serverDataset) {
      toast.info(t("proj.linkOther", { link: st.linkDataset, current: serverDataset }));
      useStore.setState({ linkDataset: null });
    }
    syncUrl();
  }, [serverDataset, t]);
  // the output window's first line of a project: which one is open. Once per project and session,
  // so it is also the line that follows the reload a change of project makes.
  useEffect(() => {
    if (!serverDataset || !site) return;
    let said: string | null = null;
    try {
      said = sessionStorage.getItem("kap.log.project");
      sessionStorage.setItem("kap.log.project", serverDataset);
    } catch {
      /* private mode: the line is written once per page instead */
    }
    if (said !== serverDataset) log.ok(t("log.project", { name: site }));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [serverDataset, site]);
  // only once /health has said there is something to draw: before it answers, asking would be a
  // guaranteed failure on a fresh clone
  const net = useApi<any>(health.data && !setupNeeded ? "/network" : null);
  const notFound = useStore((s) => s.notFound);
  const selectedCid = useStore((s) => s.selectedCid);

  // a link to a screen that does not exist opens the start window, and says so once
  useEffect(() => {
    if (!notFound) return;
    toast.info(t("ui.noScreen", { name: notFound }));
    useStore.setState({ notFound: null });
    syncUrl();
  }, [notFound, t]);

  // a link to a house number this neighbourhood does not have: say so and select nothing
  useEffect(() => {
    if (selectedCid === null || !net.data) return;
    const known = net.data.features.some((ft: any) => ft.properties?.layer === "house" && ft.properties.cid === selectedCid);
    if (!known) {
      toast.info(t("ui.noHouse", { id: selectedCid }));
      useStore.getState().select(null);
    }
  }, [selectedCid, net.data, t]);

  // each screen names the document; a change of screen hands the focus to the new screen's
  // heading, so a screen reader announces where it has arrived (not on the first load, and not
  // while the tour holds the focus on its own card)
  const firstScreen = useRef(true);
  const place = view === "start" ? t("start.title") : view === "study" ? t("study.place") : view === "edit" ? t("ed.place")
    : screenLabel(t, screen, features, envView);
  // The document is named for the screen and, inside a project, for the project. Installed with a
  // window of its own, that window already carries the program's name before the title.
  const titled = [place, view === "work" ? site : undefined, window.matchMedia?.("(display-mode: standalone)").matches ? undefined : "Kapacitet+"]
    .filter(Boolean).join(" · ");
  useEffect(() => {
    document.title = titled;
  }, [titled]);
  useEffect(() => {
    if (firstScreen.current) {
      firstScreen.current = false;
      return;
    }
    if (useStore.getState().tour !== null) return;
    let tries = 0;
    let raf = 0;
    const go = () => {
      const h = document.querySelector<HTMLElement>("main h1");
      if (h) {
        if (!h.hasAttribute("tabindex")) h.setAttribute("tabindex", "-1");
        h.focus({ preventScroll: true });
      } else if (++tries < 60) raf = requestAnimationFrame(go);
    };
    go();
    return () => cancelAnimationFrame(raf);
  }, [screen, view, place]);

  // a first visit to a project is offered the tour after a moment; it never starts by itself,
  // and not on the start window, where there is no project in view to tour
  useEffect(() => {
    if (view !== "work" || tourSeen()) return;
    const id = window.setTimeout(() => {
      if (!modalOpen() && useStore.getState().tour === null) useStore.setState({ tourOffered: true });
    }, 1500);
    return () => window.clearTimeout(id);
  }, [view]);
  const [palette, setPalette] = useState(false);
  const [keys, setKeys] = useState(false);
  const [menu, setMenu] = useState(false);
  const [attempt, setAttempt] = useState(0);
  // the frame's own dialogs (the project's properties, the computation's status, about); the
  // file loads when the first one opens, and stays
  const [dialog, setDialog] = useState<FrameDialog | null>(null);
  const [dialogsWanted, setDialogsWanted] = useState(false);
  const openDialog = (d: FrameDialog) => {
    setDialogsWanted(true);
    setDialog(d);
  };
  // a screen asks for one of them (the criteria from the capacity screen's header, say)
  const frameIntent = useStore((s) => s.frameIntent);
  useEffect(() => {
    if (!frameIntent) return;
    useStore.setState({ frameIntent: null });
    openDialog(frameIntent);
  }, [frameIntent]);
  // a dialog belongs to the view it was opened on: leaving for the start window or a study closes it
  useEffect(() => setDialog(null), [view]);
  // a run started from the app goes on while its dialog is closed: say when it ends (lib/run.ts)
  useRunWatcher();

  // The menus: one list for the bar, for the sheet a narrow window shows instead, and for the
  // actions the search finds (lib/menus.ts).
  const lang = useStore((s) => s.lang);
  const theme = useStore((s) => s.theme);
  const canProjects = useCan("datasets").ok;
  const ready = !!health.data && !setupNeeded;
  const hasNetwork = !!health.data?.parts?.network?.ready;
  // The project tree: beside the screen on a wide window, where it is the tree or its rail of
  // icons as the reader left it; a rail alone on a middling one; and on any window that cannot
  // hold it open, a drawer. It belongs to a project that has something to show.
  const treeOpen = useStore((s) => s.treeOpen);
  const beside = useMedia(TREE_BESIDE);
  const railFits = useMedia(TREE_RAIL);
  const [drawer, setDrawer] = useState(false);
  const hasTree = view === "work" && ready;
  // what the network editor has in hand, for the File menu's two entries
  const editing = useEditor((s) => s.target);
  const dock: "tree" | "rail" | null = !hasTree ? null : beside && treeOpen ? "tree" : railFits ? "rail" : null;
  useEffect(() => {
    if (!hasTree || beside) setDrawer(false);
  }, [hasTree, beside]);
  const besideRef = useRef(beside);
  besideRef.current = beside;
  const hasTreeRef = useRef(hasTree);
  hasTreeRef.current = hasTree;
  const toggleTree = () => {
    // with no project on show there is no tree to fold: the key must not change what is kept
    if (!hasTreeRef.current) return;
    const st = useStore.getState();
    if (besideRef.current) st.setTreeOpen(!st.treeOpen);
    else setDrawer((was) => !was);
  };
  const treeShown = hasTree && (beside ? treeOpen : drawer);
  // the output window: closed until asked for, on any view
  const outputOpen = useLog((s) => s.open);
  const toggleOutput = () => useLog.getState().setOpen(!useLog.getState().open);
  // the maps' background, as the installation offers it and this person wants it
  const bm = useBasemap();
  const netView = useStore((s) => s.netView);
  const mapTilt = useStore((s) => s.mapTilt);
  const cableColor = useStore((s) => s.cableColor);
  const menus = useMemo(() => {
    const st = () => useStore.getState();
    // a screen's section: the screen is lazy and its sections come with its data, so the place is
    // looked for until it is there, and held while what is above it arrives (lib/scroll.ts)
    const toSection = (to: Screen, id: string) => {
      scrollPositions.delete(to);
      st().setScreen(to);
      whenThere(id, (el) => settleOn(el, 72));
    };
    return buildMenus(t, { view, screen, ready, hasNetwork, canProjects, theme, lang, treeOpen: treeShown, outputOpen,
      screens: shown, label: (s) => screenLabel(t, s, features, envView), envelopes: features.envelopes,
      basemap: { on: !!bm.styles, offered: bm.offered !== "off" }, netView, editing, mapTilt, cableColor,
      // only the neighbourhood has the hour's loading to colour its cables by
      cableLoading: view === "work" && screen === "twin" }, {
      toggleBasemap: () => st().setBasemapOff(!st().basemapOff),
      netView: (v) => st().setNetView(v),
      mapTilt: (v) => st().setMapTilt(v),
      cableColor: (v) => st().setCableColor(v),
      screen: (s) => st().setScreen(s),
      start: () => { if (st().view !== "start") st().setView("start"); },
      newProject: () => {
        useStore.setState({ startIntent: { file: null } });
        if (st().view !== "start") st().setView("start");
      },
      report: (format) => {
        // the report of the project in view, from the server, in the language of the interface; it
        // is fetched first, so a server without the PDF writer says so instead of saving its refusal
        void (async () => {
          try {
            const r = await fetch(`${API}/report.${format}?lang=${st().lang}`);
            if (!r.ok) return toast.error(await responseRefusal(t, r));
            const number = r.headers.get("X-Report-Number");
            const a = document.createElement("a");
            a.href = URL.createObjectURL(await r.blob());
            a.download = `${number ?? "kapacitetsrapport"}.${format}`;
            a.click();
            URL.revokeObjectURL(a.href);
            log.ok(number ? t("menu.file.reportNumbered", { number }) : t("menu.file.reportLog"));
          } catch {
            toast.error(t("ui.offline"));
          }
        })();
      },
      newStudy: () => {
        useStore.setState({ startIntent: { file: null, study: true } });
        if (st().view !== "start") st().setView("start");
      },
      // the network editor: neither drawing loses the other (lib/editor.ts)
      editNetwork: () => {
        useEditor.getState().setTarget("project");
        if (st().view !== "edit") st().setView("edit");
      },
      drawNetwork: () => {
        useEditor.getState().setTarget("new");
        if (st().view !== "edit") st().setView("edit");
      },
      // The picker opens in the click itself: a browser shows it only from a press of the
      // reader's. Its input is made for the occasion and never joins the page, where it would be
      // one more file field for a reader of the page to find. The start window makes the project
      // from the file chosen.
      importFile: () => {
        const input = document.createElement("input");
        input.type = "file";
        input.accept = ".zip,application/zip";
        input.addEventListener("change", () => {
          const file = input.files?.[0];
          if (!file) return;
          useStore.setState({ startIntent: { file } });
          if (st().view !== "start") st().setView("start");
        });
        input.click();
      },
      exportProject: () => {
        const a = document.createElement("a");
        a.href = projectFileUrl(st().dataset ?? "reference");
        a.download = "";
        a.click();
      },
      properties: () => openDialog("properties"),
      print: () => window.print(),
      toggleTree,
      toggleOutput,
      fullscreen: toggleFullscreen,
      theme: (th) => st().setTheme(th),
      lang: (l) => void st().setLang(l),
      computation: () => openDialog("computation"),
      newPoint: () => {
        st().setScreen("request");
        useStore.setState({ newPoint: true });
      },
      decisions: () => openDialog("decisions"),
      runStudy: () => openDialog("run"),
      criteria: () => openDialog("criteria"),
      cases: () => openDialog("cases"),
      search: () => setPalette(true),
      networkCheck: () => toSection("method", "import"),
      settings: () => toSection("operation", "settings"),
      keys: () => setKeys(true),
      tour: () => {
        if (st().view !== "work") st().setScreen(lastScreen());
        // from a menu, so the card appears at once rather than rising in
        st().setTour(0, true);
      },
      manual: () => window.open(MANUAL, "_blank", "noopener,noreferrer"),
      about: () => openDialog("about"),
    });
  }, [t, view, screen, ready, hasNetwork, canProjects, theme, lang, treeShown, outputOpen, shown.join(), features.envelopes, envView,
    !!bm.styles, bm.offered, netView, editing, mapTilt, cableColor]);
  const toggleTreeRef = useRef(toggleTree);
  toggleTreeRef.current = toggleTree;

  // Keys: 0 is the start window, 1–8 jump to a screen, Ctrl+→/← step, ⌘K or / opens the
  // palette, ? the key sheet, F fullscreen. The sheet in Shortcuts.tsx lists the same set.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement;
      // closest() only exists on elements: a key event whose target is the document
      // itself would otherwise throw and take the whole handler with it.
      const typing = !!target?.closest?.("input, select, textarea, canvas, [contenteditable='true']");
      if (e.altKey) return;
      // under a dialog the keys belong to the dialog: a digit typed under the key sheet
      // must not change the screen behind it. An open menu keeps them too: a letter there
      // jumps to the entry that starts with it.
      if (modalOpen() || menuOpen()) return;
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        setPalette(true);
        e.preventDefault();
        return;
      }
      if (typing) return;
      const st = useStore.getState();
      const SCREENS = shownRef.current;
      const i = SCREENS.indexOf(st.screen);
      // a one-character shortcut answers only while they are on (the key sheet turns them off)
      const plain = !e.ctrlKey && !e.metaKey && e.key.length === 1;
      if (plain && !st.singleKeys) return;
      const digit = Number(e.key);
      if (e.key === "0" && !e.ctrlKey && !e.metaKey && !e.shiftKey) {
        if (st.view !== "start") st.setView("start");
        e.preventDefault();
      } else if (digit >= 1 && digit <= SCREENS.length && !e.ctrlKey && !e.metaKey && !e.shiftKey) {
        st.setScreen(SCREENS[digit - 1]);
        e.preventDefault();
      } else if (e.key === "/" ) {
        setPalette(true);
        e.preventDefault();
      } else if (e.key === "?") {
        setKeys(true);
        e.preventDefault();
      } else if (st.view === "work" && (e.key === "PageDown" || (e.ctrlKey && e.key === "ArrowRight"))) {
        st.setScreen(SCREENS[Math.min(SCREENS.length - 1, i + 1)]);
        e.preventDefault();
      } else if (st.view === "work" && (e.key === "PageUp" || (e.ctrlKey && e.key === "ArrowLeft"))) {
        st.setScreen(SCREENS[Math.max(0, i - 1)]);
        e.preventDefault();
      } else if (e.key.toLowerCase() === "f" && !e.ctrlKey && !e.metaKey) {
        toggleFullscreen();
      } else if (e.key.toLowerCase() === "t" && !e.ctrlKey && !e.metaKey && st.view === "work") {
        toggleTreeRef.current();
        e.preventDefault();
      } else if (e.key.toLowerCase() === "o" && !e.ctrlKey && !e.metaKey) {
        useLog.getState().setOpen(!useLog.getState().open);
        e.preventDefault();
      } else if (e.key.toLowerCase() === "v" && !e.ctrlKey && !e.metaKey && st.view === "work") {
        // the network on the map or as a single-line diagram, where a screen draws it
        st.setNetView(st.netView === "map" ? "diagram" : "map");
        e.preventDefault();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // Each screen owns its own scroller above 1100 px, so there is no single position to
  // keep: remember one per screen and put it back when the screen comes round again.
  const previous = useRef(screen);
  useLayoutEffect(() => {
    const leaving = previous.current;
    if (leaving !== screen) {
      scrollPositions.set(leaving, lastScroll.current);
      previous.current = screen;
      lastScroll.current = 0;
    }
    // The screen is lazy, so its scroller does not exist yet when this runs. Try for a
    // few frames and give up rather than hold a handle on a screen the viewer has left.
    const want = scrollPositions.get(screen) ?? 0;
    let tries = 0;
    let raf = 0;
    const put = () => {
      const el = document.querySelector<HTMLElement>("main .page");
      // The element appears before its charts and tables have height, so an early
      // assignment clamps to nothing. Keep asking until the position sticks.
      if (el) el.scrollTop = want;
      const settled = el && (want === 0 || Math.abs(el.scrollTop - want) < 2);
      if (!settled && ++tries < 60) raf = requestAnimationFrame(put);
    };
    put();
    return () => cancelAnimationFrame(raf);
  }, [screen, attempt]);

  const lastScroll = useRef(0);
  useEffect(() => {
    const onScroll = (e: Event) => {
      const t = e.target as HTMLElement;
      if (t?.classList?.contains("page")) lastScroll.current = t.scrollTop;
    };
    document.addEventListener("scroll", onScroll, true);
    return () => document.removeEventListener("scroll", onScroll, true);
  }, []);

  return (
    <div className="app" data-dock={dock ?? undefined}>
      <a className="skip" href="#main" onClick={(e) => { e.preventDefault(); document.getElementById("main")?.focus(); }}>{t("shell.skip")}</a>
      <AppBar menus={menus} onSearch={() => setPalette(true)} onMenu={() => setMenu(true)} onProject={() => openDialog("properties")} />
      {dock && (
        <aside className="tree-dock" data-dock={dock} aria-label={t("tree.title")}>
          {dock === "tree"
            ? <ProjectTree onFold={toggleTree} />
            : <TreeRail onOpen={toggleTree} />}
        </aside>
      )}
      <main id="main" tabIndex={-1} aria-label={place}>
        {setupNeeded ? <Setup health={health.data} /> : view === "start" ? (
        <ErrorBoundary where={place} onReset={() => setAttempt((a) => a + 1)} key={`start-${attempt}`}>
          <Suspense fallback={<PageSkeleton blocks={2} />}>
            <Start onKeys={() => setKeys(true)} onAbout={() => openDialog("about")} />
          </Suspense>
        </ErrorBoundary>
        ) : view === "edit" ? (
        <ErrorBoundary where={place} onReset={() => setAttempt((a) => a + 1)} key={`edit-${attempt}`}>
          <Suspense fallback={<PageSkeleton blocks={2} />}>
            <NetworkEditor />
          </Suspense>
        </ErrorBoundary>
        ) : view === "study" && studyId ? (
        <ErrorBoundary where={place} onReset={() => setAttempt((a) => a + 1)} key={`study-${studyId}-${attempt}`}>
          <Suspense fallback={<PageSkeleton blocks={2} />}>
            <div className="page"><Study id={studyId} /></div>
          </Suspense>
        </ErrorBoundary>
        ) : (
        <ErrorBoundary where={screenLabel(t, showing, features, envView)} onReset={() => setAttempt((a) => a + 1)} key={`${showing}-${attempt}`}>
          <Suspense fallback={<ScreenSkeleton screen={showing} />}>
            {showing === "national" && <National />}
            {showing === "twin" && <Twin />}
            {showing === "compare" && (mv ? <MvCapacity /> : <Compare />)}
            {showing === "request" && (mv ? <MvRequest /> : <Request />)}
            {showing === "operation" && <Operation />}
            {showing === "report" && <Report />}
            {showing === "scenarios" && <Scenarios />}
            {showing === "method" && <Method />}
          </Suspense>
        </ErrorBoundary>
        )}
      </main>
      {outputOpen && <OutputPanel />}
      <StatusBar onKeys={() => setKeys(true)} />
      {/* with nothing computed there is nothing to tour: no card and no offer until the data is in */}
      {!setupNeeded && view === "work" && <Tour />}
      {!setupNeeded && view === "work" && <TourOffer />}
      <Palette open={palette} onClose={() => setPalette(false)} menus={menus} />
      <Shortcuts open={keys} onClose={() => setKeys(false)} />
      <MenuSheet open={menu} onClose={() => setMenu(false)} menus={menus} />
      <Dialog open={drawer && hasTree && !beside} onClose={() => setDrawer(false)} title={t("tree.title")} width={320} side="left">
        <ProjectTree onFold={() => setDrawer(false)} onLeaf={() => setDrawer(false)} />
      </Dialog>
      {dialogsWanted && (
        <Suspense fallback={null}>
          <FrameDialogs which={dialog} onClose={() => setDialog(null)} onStart={() => useStore.getState().setView("start")}
            onOpen={(d) => setDialog(d)} />
        </Suspense>
      )}
      <Toasts />
    </div>
  );
}
