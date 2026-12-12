import { memo, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import type { ExpressionSpecification, Map as MLMap, MapMouseEvent } from "maplibre-gl";
import { MapView, fitTo, housePoints, keepInView } from "../components/MapView";
import { Diagram, NetSwitch } from "../components/Diagram";
import { Chart, axisStyle } from "../components/Chart";
import { Icon } from "../components/Icon";
import { toast } from "../components/Toast";
import { SplitSkeleton } from "../components/Skeleton";
import { CommandLine, ChartOrTable, Legend, Missing, Status, Tile } from "../components/bits";
import { Term } from "../components/Term";
import { AssessmentRecord } from "../components/AssessmentRecord";
import { DecisionBlock, QueueList, type QueueState } from "../components/Queue";
import { ApplyBlock } from "../components/Inbox";
import { OwnerCase } from "../components/OwnerCase";
import { HouseSearch } from "../components/HouseSearch";
import { NewPoint } from "../components/NewPoint";
import { copyText } from "../lib/clipboard";
import { describeRequest, faultText, fuseText, fuseUpgradeText, phaseText, phaseVerdict, reasonText, requestBody, sameRequest, staticNumbers } from "../lib/reasons";
import { API, apiWrite, useApi } from "../lib/api";
import { useCan } from "../lib/auth";
import { RoleNote } from "../components/RoleNote";
import { follow, type Following } from "../lib/evaluate";
import { tokens, type Tokens } from "../lib/colors";
import { dateTime, hourLabel, monthNames, pct1, round, useFmt } from "../lib/format";
import { useT } from "../lib/i18n";
import { log } from "../lib/log";
import { refusalOf, refusalText } from "../lib/errors";
import { scrollToInScroller } from "../lib/scroll";
import { useStore } from "../lib/store";
import { hourlyVerdict, staticNoteKey } from "../lib/verdicts";
import { useEnvelopeView, useFeatures } from "../lib/features";
import { situationStatus, statusColor } from "../lib/houses";
import { addNetworkMarks, cameraOf, feederExpression, houseHeight } from "../lib/netstyle";
import { FeederKey, feedersOf } from "../components/FeederKey";

/** A house's height standing (in 3D): by its floors, and the one the answer is for higher still. */
const RAISED: ExpressionSpecification = ["case", ["boolean", ["feature-state", "sel"], false], ["*", ["get", "height"], 1.8], ["get", "height"]];

type Stage = "static" | "envelope" | "verify" | "risk" | "economics" | "done";
const STAGES: Stage[] = ["static", "envelope", "verify", "risk", "economics"];

interface Job {
  id: string;
  stages: Partial<Record<Stage, number>>;
  result: any | null;
  /** what went wrong, in words for the viewer */
  error: string | null;
  /** the technical detail behind it, kept for whoever reports it */
  detail?: string;
  /** its place in the server's line while every slot is taken (lib/evaluate.ts says the same) */
  queued?: number | null;
}

/** The grid situation a request meets: a published one, or the queue built on one. */
type Situation = "static" | "doe" | "queue" | "existing";

/** The name of a published situation, as the form and a record say it. */
const situationKey = (base: string | null | undefined): string =>
  base === "doe" ? "req.base.doe" : base === "existing" ? "req.base.existing" : "req.base.static";

/** A figure typed into the form, held inside what the engine takes (and 0 for what is not a number). */
const clamp = (v: number, lo: number, hi: number) => (Number.isFinite(v) ? Math.min(hi, Math.max(lo, v)) : lo);

export default function Request() {
  const t = useT();
  // the envelope scenario is a baseline only where the envelopes are on (lib/features.ts), and
  // applying for a connection belongs to the applicant's portal
  const feats = useFeatures();
  // the envelope view: the switch on and the envelopes part computed for this project
  const envelopes = useEnvelopeView();
  const f = useFmt();
  const lang = useStore((s) => s.lang);
  const theme = useStore((s) => s.theme);
  const cid = useStore((s) => s.selectedCid);
  const select = useStore((s) => s.select);
  // a new connection point's form in the panel, in place of a house's (Study > New connection point)
  const newPoint = useStore((s) => s.newPoint);
  // the saved assessment the address bar points at (#/request?cid=&job=)
  const urlJob = useStore((s) => s.job);
  const setUrlJob = useStore((s) => s.setJob);
  const queryClient = useQueryClient();
  const meta = useApi<any>("/meta");
  // the network's protection check, when it has been computed: one fact per house
  const prot = useApi<any>("/protection");
  const net = useApi<any>("/network");
  // the envelope deployment's figures, for the example house; only where the envelopes are on
  const show = useApi<any>(envelopes ? "/showcase?heatmaps=false" : null);
  // who is connected in each grid situation a request meets: the map paints these (GET /baselines)
  const bases = useApi<any>("/baselines");
  // the request form's limits and choices are model inputs, read like every other figure
  const asm = useApi<any>("/assumptions");
  const A = useMemo(() => {
    const m = new Map<string, number>();
    (asm.data?.assumptions ?? []).forEach((a: any) => typeof a.value === "number" && m.set(a.key, a.value));
    return m;
  }, [asm.data]);
  const pvMin = A.get("pv_min_kwp") ?? 0;
  // the fuse subscriptions a house can ask for (a list, so not in the map of numbers above)
  const fuseSizes: number[] = useMemo(() => {
    const v = (asm.data?.assumptions ?? []).find((a: any) => a.key === "main_fuse_sizes_a")?.value;
    return Array.isArray(v) ? v.map(Number) : [];
  }, [asm.data]);
  const ratio = A.get("pv_dc_ac_ratio") ?? 1.2;
  const evOptions = [0, A.get("ev_charger_single_phase_kw"), A.get("ev_charger_kw")].filter((v): v is number => v !== undefined);
  // the queue of decisions: once it holds approvals, requests are evaluated against it by default
  const queueQ = useApi<QueueState>("/queue");
  const health = useApi<any>("/health");
  const queue = queueQ.data;
  const queueRef = useRef<QueueState | undefined>(undefined);
  queueRef.current = queue;
  const [baseline, setBaseline] = useState<Situation>("static");
  const [pv, setPv] = useState(10);
  const [ev, setEv] = useState(0);
  const [hp, setHp] = useState(false);
  const [bat, setBat] = useState(0);
  // what an installer's notice states beside the sizes: the inverter's own rating and its phases,
  // the charger's phases, and the main fuse asked for (null: the house's own)
  const [inverter, setInverter] = useState<number | null>(null);
  const [pvPhases, setPvPhases] = useState(0);
  const [evPhases, setEvPhases] = useState(0);
  const [fuse, setFuse] = useState<number | null>(null);
  // a battery stores what an envelope curtails: its inputs are listed only where the envelopes are
  // on (GET /assumptions), so elsewhere none is offered and none is ever sent
  const batMax = A.get("battery_max_kwh") ?? 0;
  const [job, setJob] = useState<Job | null>(null);
  // with sign-in on, an evaluation takes a planner (or an approver, or an admin); an auditor reads
  const role = useCan("evaluate");
  const jobRef = useRef<Job | null>(null);
  jobRef.current = job;
  const mapRef = useRef<MLMap | null>(null);
  // the evaluation being followed, and a counter that tells a later one from it: a running
  // evaluation is stopped on the server when another one starts, the house changes or the page is left
  const watchRef = useRef<Following | null>(null);
  const runRef = useRef(0);
  const stopRunning = () => {
    runRef.current += 1;
    watchRef.current?.cancel();
    watchRef.current = null;
  };
  const resultRef = useRef<HTMLDivElement>(null);
  // set when the answer's own button changes the fuse: the form is evaluated again as soon as it holds it
  const againRef = useRef(false);
  // the stages as this installation names them: where the envelopes are off the second one is the
  // hourly study, and the two that spread and price curtailment are not shown
  const shownStages = envelopes ? STAGES : STAGES.filter((s) => s !== "risk" && s !== "economics");
  const stageLabel = (s: Stage) => t(!envelopes && s === "envelope" ? "req.stage.envelopeCapacity" : `req.stage.${s}`,
    { n: meta.data?.weather_years?.length ?? "–" });

  const houses = useMemo(() => net.data?.features.filter((x: any) => x.properties.layer === "house") ?? [], [net.data]);
  const feederList = useMemo(() => feedersOf(net.data?.features), [net.data]);
  // the map in plan or tilted (View > Map angle), the person's choice
  const tilt = useStore((s) => s.mapTilt);
  const camera = cameraOf(tilt);
  const S = show.data?.data?.showcase;
  const B = bases.data?.data as Record<string, { firm_cids: number[]; nonfirm_cids: number[] }> | undefined;
  const status = useMemo(() => {
    // the grid the request meets: a published situation, or the queue built on one
    const base = baseline === "queue" ? queue?.baseline ?? "static" : baseline;
    return situationStatus(houses.map((h: any) => h.properties.cid as number), B?.[base] ?? B?.static,
      baseline === "queue" ? (queue?.items ?? []) as { cid: number; decision: string; basis?: string | null }[] : [], envelopes,
      base === "existing" && !!B?.existing);
  }, [B, houses, baseline, queue, envelopes]);
  // the tree beside the screen keys its houses as this map does, while this screen is on show
  useEffect(() => {
    useStore.setState({ houseStatus: status });
    return () => useStore.setState({ houseStatus: null });
  }, [status]);
  // the key names what the map paints, whichever grid the request meets
  const shown = useMemo(() => new Set(status.values()), [status]);

  // a queue with approvals is the grid as it now stands, so that is what a request meets; an
  // emptied queue sends the form back to the published situation it started from
  // a network that came with its equipment records is met as it is today (finding U8): that is the
  // situation the form opens on, unless a saved answer or the queue says otherwise
  const todaySeen = useRef(false);
  useEffect(() => {
    if (!B || todaySeen.current) return;
    todaySeen.current = true;
    if (B.existing && !urlJob && !queueRef.current?.approved) setBaseline("existing");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [B]);
  const queueSeen = useRef(false);
  useEffect(() => {
    if (!queue) return;
    if (queue.approved > 0 && !queueSeen.current && !urlJob) setBaseline("queue");
    if (queue.approved === 0 && baseline === "queue") setBaseline((queue.baseline as Situation | null) ?? (B?.existing ? "existing" : "static"));
    queueSeen.current = true;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [queue]);

  const house = houses.find((h: any) => h.properties.cid === cid)?.properties;
  // the question as it is sent, and as an answer on screen is compared with it (lib/reasons.ts)
  const body = house && cid !== null
    ? requestBody({ pv, inverter, pvPhases, ev, evPhases, hp, bat: batMax > 0 ? bat : 0, fuse }, cid, Number(house.fuse_a), baseline)
    : null;
  // the slider ends where the roof does, so the value shown is always the value sent
  const pvMax = house ? Math.max(pvMin, Math.ceil(house.kwp)) : 0;

  // A different house is a different question: its answer, finished or running, goes
  // (the palette and the map both change the house without leaving this screen).
  useEffect(() => {
    // ...unless the answer on screen is this house's, opened from a link or the history
    if (house && jobRef.current?.result?.request?.cid === house.cid) return;
    stopRunning();
    setJob(null);
    if (house) setPv(Math.min(pvMax, Math.max(pvMin, Math.round(house.kwp))));
    if (house?.has_hp) setHp(false);
    setFuse(null);
    setInverter(null);
    // the next question meets the grid as the queue has left it
    if (queueRef.current?.approved) setBaseline("queue");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [house?.cid]);

  // A saved assessment named in the address bar: fetch it and put its question back in the form.
  useEffect(() => {
    if (!urlJob || jobRef.current?.id === urlJob) return;
    // another saved answer opened while one is running: the running one stops
    stopRunning();
    let cancelled = false;
    fetch(`${API}/requests/${urlJob}`)
      .then(async (r) => {
        if (cancelled) return;
        if (!r.ok) {
          toast.error(t("req.gone"));
          setUrlJob(null);
          return;
        }
        const res = await r.json();
        if (cancelled) return;
        const q = res.request ?? {};
        jobRef.current = { id: urlJob, stages: {}, result: res, error: null };
        setJob(jobRef.current);
        setPv(q.pv_kwp ?? 0);
        setEv(q.ev_kw ?? 0);
        setHp(!!q.hp);
        setBat(q.bat_kwh ?? 0);
        setInverter(q.pv_kw_ac > 0 ? q.pv_kw_ac : null);
        setPvPhases(q.pv_phases ?? 0);
        setEvPhases(q.ev_phases ?? 0);
        setFuse(q.fuse_a > 0 ? q.fuse_a : null);
        // an answer on the envelope scenario, opened where the envelopes are off: the form meets
        // today's grid, so the answer shows as one to ask again
        if (q.baseline === "doe" && !envelopes) setBaseline("static");
        else if (q.baseline === "static" || q.baseline === "doe" || q.baseline === "queue" || q.baseline === "existing") setBaseline(q.baseline);
        if (typeof q.cid === "number" && q.cid !== useStore.getState().selectedCid) useStore.setState({ selectedCid: q.cid });
      })
      .catch(() => !cancelled && toast.error(t("req.gone")));
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [urlJob]);

  // the house the published year curtails most under the DSO's rule: the one worth seeing first
  const rules = useApi<any>("/settings");
  const exampleCid = useMemo(() => {
    // where the envelopes are off, the first house the hourly study adds: one the static study turns away
    if (!envelopes) {
      const firm = new Set<number>(B?.static?.firm_cids ?? []);
      return houses.map((h: any) => h.properties.cid as number).find((c: number) => !firm.has(c)) ?? null;
    }
    const pc = S?.policies?.[rules.data?.settings?.allocation_policy ?? meta.data?.run?.policy ?? ""]?.per_customer;
    if (!pc?.cid?.length) return null;
    let best = 0;
    pc.curtailed_kwh.forEach((v: number, i: number) => { if (v > pc.curtailed_kwh[best]) best = i; });
    return pc.cid[best] as number;
  }, [S, B, houses, envelopes, meta.data, rules.data]);

  // the answer arrives below the fold: bring it into view inside whichever box scrolls (the
  // panel on a laptop, the main column on a phone) and hand it the focus
  const answered = job?.result ?? null;
  useEffect(() => {
    const el = resultRef.current;
    if (!answered || !el) return;
    scrollToInScroller(el);
    el.focus({ preventScroll: true });
  }, [answered]);

  // ------------------------------------------------------------------ map
  // setup/onReady run from map events, so they call the latest painter through this ref
  const paintRef = useRef<(map: MLMap | null) => void>(() => {});
  const setup = useCallback((map: MLMap) => {
    if (!net.data) return;
    const tk = tokens();
    const fc = (features: any[]) => ({ type: "FeatureCollection", features });
    const ctx = net.data.features.filter((x: any) => x.properties.layer === "context");
    const cables = net.data.features.filter((x: any) => x.properties.layer === "cable");
    const hs = houses.map((h: any) => ({ ...h, properties: { ...h.properties, height: Math.max(1, h.properties.levels) * 3.2 } }));
    if (!map.getSource("houses")) {
      map.addSource("context", { type: "geojson", data: fc(ctx) } as any);
      map.addSource("mains", { type: "geojson", data: fc(cables) } as any);
      map.addSource("houses", { type: "geojson", data: fc(hs), promoteId: "cid" } as any);
    }
    if (!map.getLayer("houses")) {
      map.addLayer({ id: "context", type: "fill", source: "context", paint: { "fill-color": tk.border, "fill-opacity": 0.7 } });
      // the cables in their feeder's colour, main cables heavier than service cables (lib/netstyle.ts)
      map.addLayer({
        id: "mains", type: "line", source: "mains",
        layout: { "line-cap": "round", "line-join": "round" },
        paint: {
          "line-color": feederExpression(tk, tk.text2),
          "line-opacity": 0.9,
          "line-width": ["interpolate", ["linear"], ["zoom"],
            14, ["case", ["==", ["get", "kind"], "main"], 1.6, 0.6],
            18, ["case", ["==", ["get", "kind"], "main"], 5, 1.6]],
        },
      });
      map.addLayer({
        id: "houses", type: "fill-extrusion", source: "houses",
        paint: {
          "fill-extrusion-color": ["coalesce", ["feature-state", "color"], tk.houseNone],
          // flat in plan, raised by their floors in 3D, the chosen house the most (lib/netstyle.ts)
          "fill-extrusion-height": houseHeight(useStore.getState().mapTilt, RAISED),
          "fill-extrusion-opacity": 0.95,
        },
      });
    }
    // the cabinets as dots in their feeder's colour, their names from near, each feeder's tag at its head
    addNetworkMarks(map, net.data.features, tk, { prefix: "rq-", tag: (n) => t("sld.feederTag", { n }) });
    paintRef.current(map);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [net.data, theme, t]);

  const paintHouses = useCallback((map: MLMap | null) => {
    if (!map || !map.getSource("houses")) return;
    const tk = tokens();
    houses.forEach((h: any) => {
      const c = h.properties.cid;
      const s = status.get(c);
      // each status in the colour every screen gives it (lib/houses.ts)
      const color = c === cid ? tk.accent : statusColor(tk, s);
      map.setFeatureState({ source: "houses", id: c }, { color, sel: c === cid });
    });
  }, [houses, status, cid]);

  paintRef.current = paintHouses;
  useEffect(() => paintHouses(mapRef.current), [paintHouses]);
  // Plan | 3D: the houses lie down or stand up where they are, nothing is rebuilt
  useEffect(() => {
    const map = mapRef.current;
    if (map?.getLayer("houses")) map.setPaintProperty("houses", "fill-extrusion-height", houseHeight(tilt, RAISED));
  }, [tilt]);
  // the same network as a single-line diagram, in the same colours (View > Network as)
  const netView = useStore((s) => s.netView);
  useEffect(() => {
    if (netView !== "map") mapRef.current = null;          // the map is gone while the diagram is on show
  }, [netView]);
  const houseColor = useCallback((c: number) => (c === cid ? tokens().accent : statusColor(tokens(), status.get(c))), [status, cid]);

  const onReady = useCallback((map: MLMap) => {
    mapRef.current = map;
    if (net.data?.bbox) {
      fitTo(map, net.data.bbox, 50);
      keepInView(map, housePoints(net.data.features));
    }
    map.on("click", "houses", (e: MapMouseEvent & { features?: any[] }) => {
      const c = e.features?.[0]?.properties?.cid;
      if (c !== undefined) select(Number(c));
    });
    map.on("mouseenter", "houses", () => (map.getCanvas().style.cursor = "pointer"));
    map.on("mouseleave", "houses", () => (map.getCanvas().style.cursor = ""));
    paintRef.current(map);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [net.data]);

  // ------------------------------------------------------------------ evaluation
  // `message` is a refusal the server explained (a coded 4xx); anything else reads as a failure
  const fail = (detail: string, message?: string) => {
    const error = message || t("req.failedPlain");
    setJob((j) => ({ id: j?.id ?? "", stages: j?.stages ?? {}, result: null, error, detail }));
    toast.error(error);
  };

  const evaluate = async () => {
    if (cid === null || !body) return;
    stopRunning();
    const run = runRef.current;
    setUrlJob(null);
    setJob({ id: "", stages: {}, result: null, error: null });
    let r: Response;
    try {
      r = await apiWrite("/requests", body);
    } catch {
      if (run === runRef.current) fail(t("req.dropped"));
      return;
    }
    if (run !== runRef.current) {
      // left, or asked again, while the server was accepting it: stop it before it takes a slot
      if (r.ok) {
        const started = await r.json().catch(() => null);
        if (started?.id) void apiWrite(`/requests/${started.id}`, {}, "DELETE").catch(() => null);
      }
      return;
    }
    if (!r.ok) {
      const refusal = refusalOf(await r.json().catch(() => null));
      fail(`${r.status} ${refusal.message ?? ""}`.trim(), refusal.code ? refusalText(t, refusal) : undefined);
      return;
    }
    const { id } = await r.json();
    const current = () => run === runRef.current;
    // the output window keeps what the stages said, which the panel shows for a moment only
    const asked = body;
    const where = houses.find((h: any) => h.properties.cid === cid)?.properties.address || t("dt.unnamed", { id: cid });
    log.info(t("log.req.start", { house: where, what: describeRequest(t, f, asked) }));
    let spent = 0;
    watchRef.current = follow(`${API}/requests/${id}/events`, `${API}/requests/${id}`, STAGES, {
      stage: (stage, p) => {
        if (!current()) return;
        setJob((j) => (j ? { ...j, id, stages: { ...j.stages, [stage]: p?.ms ?? 0 } } : j));
        spent += p?.ms ?? 0;
        log.step(t("log.req.stage", { stage: stageLabel(stage as Stage), s: f((p?.ms ?? 0) / 1000, 1) }));
      },
      queued: (n) => current() && setJob((j) => (j ? { ...j, id, queued: n } : j)),
      started: () => current() && setJob((j) => (j ? { ...j, queued: null } : j)),
      done: (res) => {
        if (!current()) return;
        watchRef.current = null;
        setJob((j) => (j ? { ...j, id, stages: { ...j.stages, done: 0 }, result: res } : j));
        jobRef.current = { id, stages: {}, result: res, error: null };
        setUrlJob(id);
        void queryClient.invalidateQueries({ queryKey: ["/requests?limit=12"] });
        const approved = Object.values(res.static ?? {}).every((v: any) => v?.approved);
        // the check is for a request the static study approves; one it does not is said plainly,
        // without a mark that could read as an approval
        log[approved ? "ok" : "info"](t(approved ? "log.req.firm" : "log.req.beyond", { id, s: f(spent / 1000, 1) }));
      },
      fail: (why, detail) => {
        if (!current()) return;
        watchRef.current = null;
        // the engine's own failure says why; a stream that ended or dropped without an answer, or
        // an answer never stored, stops the spinner with what happened
        if (why === "failed") fail(detail ?? "");
        else if (why === "timeout") fail(t("req.timeout"));
        else setJob((j) => (j && !j.result && !j.error ? { ...j, error: t("req.failedPlain"), detail: t(why === "dropped" ? "req.dropped" : "req.ended") } : j));
      },
    }, `/requests/${id}`);
  };

  // leaving the screen stops the evaluation on the server, so it does not hold a slot of the pool
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => () => stopRunning(), []);

  // the answer's own "ask again with the fuse it needs": the form holds that fuse now, so it is asked
  useEffect(() => {
    if (!againRef.current) return;
    againRef.current = false;
    void evaluate();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fuse]);

  if (net.isError || meta.isError) return <Missing of={[net, meta]} />;
  if (!net.data || !meta.data || asm.isLoading) return <SplitSkeleton wide />;
  const year = meta.data.reference_year;
  const res = job?.result;
  const running = !!job && !job.result && !job.error;
  // an answer to a request that has since changed is cancelled, not removed
  const asked = res?.request;
  const stale = !!asked && (!body || !sameRequest(asked, body));
  const evLabel = (v: number) => (v === 0 ? t("req.none") : `${f(v, v % 1 ? 1 : 0)} kW`);
  const nothing = !body || (body.pv_kwp === 0 && body.ev_kw === 0 && !body.hp && body.fuse_a === 0);
  // a lite data bundle shows every result but cannot evaluate: say so instead of failing
  const live = health.data?.parts?.requests;
  const liveOff = live?.ready === false;

  return (
    <div className="split wide-panel">
      <div className="map-col">
        <div className="map-wrap">
          {netView === "diagram" ? (
            <Diagram network={net.data} ariaLabel={t("sld.title", { n: houses.length })} selectedCid={cid} onSelect={select} houseColor={houseColor}>
              <NetSwitch />
            <div className="map-legend fit">
              <Legend items={[
                ...(shown.has("firm") ? [{ key: "firm", color: tokens().dynamic, label: <Term id="firm">{t("twin.status.firm")}</Term> }] : []),
                ...(shown.has("nonfirm") ? [{ key: "nonfirm", color: tokens().warningFill, label: <Term id="nonfirm">{t("twin.status.nonfirm")}</Term> }] : []),
                ...(shown.has("existing") ? [{ key: "existing", color: tokens().neutralSeries, label: t("twin.status.existing") }] : []),
                ...(shown.has("static") ? [{ key: "static", color: tokens().neutralSeries, label: t("twin.status.static") }] : []),
                ...(shown.has("hourly") ? [{ key: "hourly", color: tokens().goodFill, label: t("twin.status.hourly") }] : []),
                ...(shown.has("none") ? [{ color: tokens().houseNone, label: t("twin.status.none") }] : []),
                { color: tokens().accent, label: t("req.house") },
              ]} />
            </div>
            </Diagram>
          ) : (
          <MapView center={meta.data.center} zoom={16} pitch={camera.pitch} bearing={camera.bearing} setup={setup} onReady={onReady} network
            basemap={net.data.drawing?.layout !== "schematic"} ariaLabel={t("req.title")}>
            <NetSwitch />
            <div className="map-legend fit">
              <Legend items={[
                ...(shown.has("firm") ? [{ key: "firm", color: tokens().dynamic, label: <Term id="firm">{t("twin.status.firm")}</Term> }] : []),
                ...(shown.has("nonfirm") ? [{ key: "nonfirm", color: tokens().warningFill, label: <Term id="nonfirm">{t("twin.status.nonfirm")}</Term> }] : []),
                ...(shown.has("existing") ? [{ key: "existing", color: tokens().neutralSeries, label: t("twin.status.existing") }] : []),
                ...(shown.has("static") ? [{ key: "static", color: tokens().neutralSeries, label: t("twin.status.static") }] : []),
                ...(shown.has("hourly") ? [{ key: "hourly", color: tokens().goodFill, label: t("twin.status.hourly") }] : []),
                ...(shown.has("none") ? [{ color: tokens().houseNone, label: t("twin.status.none") }] : []),
                { color: tokens().accent, label: t("req.house") },
              ]} />
              <FeederKey feeders={feederList} />
            </div>
          </MapView>
          )}
        </div>
      </div>

      <aside className="panel">
        <h1 className="panel-title">{t("req.title")}</h1>
        <HouseSearch houses={houses.map((h: any) => ({ cid: h.properties.cid, address: h.properties.address }))}
          onPick={(c) => { useStore.setState({ newPoint: false }); select(c); }} />

        {newPoint ? (
          <NewPoint onClose={() => useStore.setState({ newPoint: false })} />
        ) : !house ? (
          <div className="blank">
            <h2 className="blank-title">{t("req.blank.title")}</h2>
            <p className="caption">{t("req.pick")}</p>
            <div className="row">
              <button
                className="btn"
                onClick={() => {
                  // the most curtailed non-firm house in the published year: the one
                  // whose answer is worth seeing, rather than an arbitrary roof
                  const h = houses.find((x: any) => x.properties.cid === exampleCid) ?? houses[0];
                  if (h) {
                    // the PV size follows the roof: an effect above sizes it from the
                    // house's own potential, which beats any number written here
                    select(h.properties.cid);
                    setEv(evOptions[evOptions.length - 1] ?? 0);
                  }
                }}
              >
                {t("req.blank.example")}
              </button>
              <button className="btn ghost" onClick={() => useStore.setState({ newPoint: true })}>
                {t("np.open")}
              </button>
            </div>
          </div>
        ) : (
          <>
            <div className="stack">
              <h2 className="house-title">{house.address || t("dt.unnamed", { id: house.cid })}</h2>
              <dl className="kv">
                <dt><Term id="kwp">{t("req.roof")}</Term></dt><dd>{f(house.kwp, 1)} kWp</dd>
                <dt>{t("req.orientation")}</dt><dd>{house.east_west ? t("req.eastWest") : `${f(house.azimuth)}°`}, {f(house.tilt)}°</dd>
                <dt>{t("req.fuse")}</dt><dd>{house.fuse_a} A ({f(house.fuse_kva, 1)} kVA)</dd>
                <dt><Term id="feeder">{t("req.feeder")}</Term></dt><dd>{house.feeder + 1}</dd>
                <dt>{t("req.distance")}</dt><dd>{f(house.dist_m)} m</dd>
                {house.nodal_import_kw != null && (
                  <>
                    <dt>{t("dt.import")}</dt>
                    <dd>{house.nodal_import_kw_ts != null
                      ? t("req.importValue", { ts: f(house.nodal_import_kw_ts, 1), st: f(house.nodal_import_kw, 1) })
                      : t("req.importStatic", { st: f(house.nodal_import_kw, 1) })}</dd>
                  </>
                )}
                {(() => {
                  const h = (prot.data?.data?.houses as any[] | undefined)?.find((x) => x.cid === house.cid);
                  return h ? <><dt>{t("req.fault")}</dt><dd>{faultText(t, f, h, prot.data.data.criterion.disconnect_s)}</dd></> : null;
                })()}
              </dl>
              {status.get(house.cid) !== "none" && <p className="caption-muted">{t("req.hadpv")}</p>}
            </div>

            {/* in the order of an installer's notice: the connection's fuse, what is produced, what is consumed */}
            <fieldset className="stack form-group">
              <legend>{t("req.sec.fuse")}</legend>
              <div className="req-row">
                <label htmlFor="fuse">{t("req.fuse.asked")}</label>
                <select id="fuse" value={fuse ?? Number(house.fuse_a)} onChange={(e) => {
                  const a = Number(e.target.value);
                  setFuse(a === Number(house.fuse_a) ? null : a);
                }}>
                  {[...new Set([Number(house.fuse_a), ...fuseSizes])].sort((x, y) => x - y).map((a) => (
                    <option key={a} value={a}>
                      {a === Number(house.fuse_a) ? t("req.fuse.own", { a: f(a) }) : t("req.fuse.other", { a: f(a), kva: f(3 * 230 * a / 1000, 1) })}
                    </option>
                  ))}
                </select>
              </div>
              {fuse !== null && (
                <p className="caption-muted">{t(fuse > Number(house.fuse_a) ? "req.fuse.up" : "req.fuse.down", { from: f(Number(house.fuse_a)), to: f(fuse) })}</p>
              )}
            </fieldset>

            <fieldset className="stack form-group">
              <legend>{t("req.sec.production")}</legend>
              <div className="req-grid">
                <label htmlFor="pv">
                  <span>{t("req.pv.panels")}</span>
                  <span className="unit-input">
                    <input id="pv" type="number" inputMode="decimal" min={0} max={40} step={0.5} value={pv}
                      aria-describedby="pv-note" onChange={(e) => setPv(clamp(Number(e.target.value), 0, 40))} />
                    <span>kWp</span>
                  </span>
                </label>
                <label htmlFor="inv">
                  <span>{t("req.pv.inverter")}</span>
                  <span className="unit-input">
                    <input id="inv" type="number" inputMode="decimal" min={0} max={40} step={0.1} disabled={pv === 0}
                      value={inverter ?? ""} placeholder={pv > 0 ? f(pv / ratio, 1) : ""}
                      onChange={(e) => setInverter(e.target.value === "" ? null : clamp(Number(e.target.value), 0, 40) || null)} />
                    <span>kW</span>
                  </span>
                </label>
                <label htmlFor="pv-phases">
                  <span>{t("req.phases")}</span>
                  <select id="pv-phases" value={pvPhases} disabled={pv === 0} onChange={(e) => setPvPhases(Number(e.target.value))}>
                    <option value={0}>{t("req.phases.auto")}</option>
                    <option value={1}>{t("req.phases.one")}</option>
                    <option value={3}>{t("req.phases.three")}</option>
                  </select>
                </label>
              </div>
              <p className="caption-muted" id="pv-note">
                {pv === 0 ? t("req.pv.none")
                  : pv > house.kwp + 0.5 ? t("req.pv.aboveRoof", { k: f(house.kwp, 1) })
                    : inverter !== null && inverter > pv / ratio + 0.05 ? t("req.pv.inverterAbove", { kw: f(pv / ratio, 1), r: f(ratio, 2) })
                      : t("req.pv.note", { k: f(house.kwp, 1), kw: f(inverter ?? pv / ratio, 1) })}
              </p>
              {batMax > 0 && (
                <div className="field">
                  <label htmlFor="bat">{t("req.bat")}</label>
                  <output htmlFor="bat">{bat > 0 ? `${f(bat)} kWh` : t("req.none")}</output>
                  <input id="bat" type="range" min={0} max={batMax} step={1} value={bat} disabled={pv === 0}
                    aria-describedby="bat-note" onChange={(e) => setBat(Number(e.target.value))} />
                  <span className="field-ends"><span>0</span><span>{f(batMax)} kWh</span></span>
                  <p className="caption-muted field-note" id="bat-note">{pv === 0 ? t("req.bat.needPv") : t("req.bat.note")}</p>
                </div>
              )}
            </fieldset>

            <fieldset className="stack form-group">
              <legend>{t("req.sec.consumption")}</legend>
              <div className="stack">
                <span className="field-label" id="ev-label">{t("req.ev")}</span>
                <div className="seg" role="group" aria-labelledby="ev-label">
                  {evOptions.map((v) => (
                    <button key={v} aria-pressed={ev === v} onClick={() => setEv(v)}>{evLabel(v)}</button>
                  ))}
                </div>
                <div className="req-grid">
                  <label htmlFor="ev-kw">
                    <span>{t("req.ev.power")}</span>
                    <span className="unit-input">
                      <input id="ev-kw" type="number" inputMode="decimal" min={0} max={22} step={0.1} value={ev}
                        onChange={(e) => setEv(clamp(Number(e.target.value), 0, 22))} />
                      <span>kW</span>
                    </span>
                  </label>
                  <label htmlFor="ev-phases">
                    <span>{t("req.phases")}</span>
                    <select id="ev-phases" value={evPhases} disabled={ev === 0} onChange={(e) => setEvPhases(Number(e.target.value))}>
                      <option value={0}>{t("req.phases.auto")}</option>
                      <option value={1}>{t("req.phases.one")}</option>
                      <option value={3}>{t("req.phases.three")}</option>
                    </select>
                  </label>
                </div>
              </div>
              <div className="stack">
                <span className="field-label" id="hp-label">{t("req.hp")}</span>
                <div className="seg" role="group" aria-labelledby="hp-label" aria-describedby={house.has_hp ? "hp-has" : undefined}>
                  <button aria-pressed={!hp} onClick={() => setHp(false)}>{t("req.none")}</button>
                  <button aria-pressed={hp} disabled={!!house.has_hp} onClick={() => setHp(true)}>{t("req.hp.add")}</button>
                </div>
                {house.has_hp && <p className="caption-muted" id="hp-has">{t("req.hp.has")}</p>}
              </div>
            </fieldset>

            <fieldset className="stack form-group">
              <legend>{t("req.baseline")}</legend>
              <div className="seg" role="group" aria-label={t("req.baseline")}>
                {B?.existing && <button aria-pressed={baseline === "existing"} onClick={() => setBaseline("existing")}>{t("req.base.existing")}</button>}
                <button aria-pressed={baseline === "static"} onClick={() => setBaseline("static")}>{t("req.base.static")}</button>
                {envelopes && <button aria-pressed={baseline === "doe"} onClick={() => setBaseline("doe")}>{t("req.base.doe")}</button>}
                {!!queue?.approved && (
                  <button aria-pressed={baseline === "queue"} disabled={queue.updating} onClick={() => setBaseline("queue")}>
                    {t("req.base.queue", { n: f(queue.approved) })}
                  </button>
                )}
              </div>
              {B?.static && (
                <p className="caption-muted">
                  {baseline === "static"
                    ? t(staticNoteKey(B.static.firm_cids.length, meta.data?.grid?.customers), { n: f(B.static.firm_cids.length) })
                    : baseline === "existing" && B.existing
                      ? t(B.existing.firm_cids.length ? "req.base.existingNote" : "req.base.existingNoteNone", { n: f(B.existing.firm_cids.length) })
                      : baseline === "doe" && B.doe
                        ? t("req.base.doeNote", { n: f(B.doe.firm_cids.length), m: f(B.doe.nonfirm_cids.length) })
                        : t("req.base.queueNote", { n: f(queue?.approved ?? 0), base: t(situationKey(queue?.baseline)) })}
                </p>
              )}
            </fieldset>

            {/* the screen's one action: kept at the foot of the panel so a short screen never hides it */}
            <div className="action-bar">
              <div className="action-row">
                <button className="btn" disabled={running || nothing || liveOff || !role.ok} onClick={evaluate}
                  aria-describedby={nothing || liveOff ? "why-disabled" : !role.ok ? "role-why" : undefined}>
                  {running ? t("req.running") : t("req.evaluate")}
                </button>
                {/* a running evaluation holds a slot on the server: it can be stopped, which frees it */}
                {running && <button className="btn ghost" onClick={() => { stopRunning(); setJob(null); }}>{t("req.stop")}</button>}
              </div>
              <RoleNote action="evaluate" id="role-why" />
              {nothing && !liveOff && <p className="caption-muted" id="why-disabled">{t("req.needSize")}</p>}
              {liveOff && (
                <div id="why-disabled" className="stack">
                  <p className="caption-muted">{t("req.liveOff")}</p>
                  {live?.command && <CommandLine command={live.command} />}
                </div>
              )}
            </div>
          </>
        )}

        <History current={job?.id ?? null} onOpen={(item) => {
          select(item.request.cid);
          setUrlJob(item.id);
        }} />
        {queue && <QueueList queue={queue} />}

        {job && (
          <div className="steps" aria-live="polite">
            {running && job.queued != null && <p className="caption-muted">{t("req.queued", { n: f(job.queued) })}</p>}
            {shownStages.map((s, i) => {
              const done = job.stages[s] !== undefined;
              const active = !done && shownStages.slice(0, i).every((p) => job.stages[p] !== undefined) && running;
              return (
                <div key={s} className={`step ${done ? "done" : active ? "active" : ""}`}>
                  <span className="dot" />
                  <span>{stageLabel(s)}</span>
                  <span className="ms">{done ? `${f(job.stages[s]!, 0)} ms` : ""}</span>
                </div>
              );
            })}
            {res && <p className="caption-muted">{t("req.seconds", { s: f(res.seconds, 2) })}</p>}
            {job.error && (
              <div className="step-error" role="alert">
                <Icon name="alert" size={15} />
                <span>{job.error}</span>
                <button className="btn ghost small" onClick={evaluate}>{t("ui.retry")}</button>
                {job.detail && (
                  <details className="error-detail">
                    <summary>{t("ui.details")}</summary>
                    <p>{job.detail}</p>
                  </details>
                )}
              </div>
            )}
          </div>
        )}

        {res && (
          <div ref={resultRef} tabIndex={-1} className={`answer${stale ? " stale" : ""}`} aria-label={t("req.answer")}>
            {stale && (
              <div className="stale-note" role="status">
                <span>{t("req.stale", { what: describeRequest(t, f, res.request) })}</span>
                <button className="btn ghost small" onClick={evaluate} disabled={running || nothing}>{t("req.again")}</button>
              </div>
            )}
            <AnswerActions id={res.id ?? job?.id ?? ""} seal={res.seal} />
            <Result res={res} year={year} lang={lang} envelopes={envelopes}
              onFuse={stale || running ? undefined : (a) => { setFuse(a); againRef.current = true; }} />
            {/* connect now on an envelope or wait for the reinforcement: a case only the envelopes make */}
            {envelopes && !stale && res.id && res.request?.pv_kwp > 0 && !Object.values(res.static ?? {}).every((v: any) => v?.approved) && <OwnerCase id={res.id} />}
            {!stale && res.id && queue && (
              <>
                {feats.portal && <ApplyBlock res={res} queue={queue} />}
                <DecisionBlock res={res} queue={queue} />
              </>
            )}
            <AssessmentRecord res={res} baselineLabel={
              res.request?.baseline === "queue"
                ? t("req.base.queueRecord", { n: f(res.queue?.approved ?? 0), base: t(situationKey(res.queue?.baseline)) })
                : t(situationKey(res.request?.baseline))
            } />
            {envelopes && res.profiles?.curtailed_kw && (
              <div className="hero-actions">
                <button
                  className="btn ghost"
                  onClick={() => {
                    const curt: number[] = res.profiles.curtailed_kw;
                    let worst = -1;
                    let at = -1;
                    curt.forEach((v, i) => { if (v > worst) { worst = v; at = i; } });
                    if (worst > 0) useStore.getState().setHour(at);
                    useStore.getState().setScreen("twin");
                  }}
                >
                  {t("req.seeInTwin")}
                </button>
                <p className="caption-muted">{t("req.seeInTwinNote")}</p>
              </div>
            )}
          </div>
        )}
      </aside>
    </div>
  );
}

/** Keep the answer: print or save it as a PDF, download its hours or its record, copy its link. */
/** The answer's seal: its digest, and a check that the kept record still hashes to it. */
function SealLine({ id, seal }: { id: string; seal: { digest: string; seq: number } }) {
  const t = useT();
  const [checking, setChecking] = useState(false);
  const verify = async () => {
    setChecking(true);
    try {
      const r = await fetch(`${API}/seals/verify?kind=assessment&id=${id}`);
      const v = r.ok ? await r.json() : null;
      if (v?.ok) toast.info(t("seal.ok", { n: v.seq, total: v.chain_length }));
      else toast.error(t("seal.broken"));
    } catch {
      toast.error(t("ui.offline"));
    } finally {
      setChecking(false);
    }
  };
  return (
    <p className="seal-line">
      <Icon name="check" size={14} />
      <span>{t("seal.sealed")} <code title={seal.digest}>{seal.digest.slice(0, 12)}</code></span>
      <button className="link-btn" onClick={verify} disabled={checking}>{t("seal.verify")}</button>
    </p>
  );
}

function AnswerActions({ id, seal }: { id: string; seal?: { digest: string; seq: number } }) {
  const t = useT();
  if (!id) return null;
  const copy = () =>
    copyText(window.location.href)
      .then(() => toast.info(t("pal.copied")))
      .catch(() => toast.error(t("req.copyFailed")));
  return (
    <div className="answer-actions" role="group" aria-label={t("req.keep")}>
      <button className="btn ghost small" onClick={() => window.print()}>{t("req.print")}</button>
      <a className="btn ghost small" href={`${API}/requests/${id}/record.pdf?lang=${useStore.getState().lang}`} download>
        <Icon name="download" size={15} />{t("req.recordPdf")}
      </a>
      <a className="btn ghost small" href={`${API}/requests/${id}/hourly.csv`} download>
        <Icon name="download" size={15} />{t("req.csv")}
      </a>
      <a className="btn ghost small" href={`${API}/requests/${id}?download=true`} download>
        <Icon name="download" size={15} />{t("req.json")}
      </a>
      <button className="btn ghost small" onClick={copy}><Icon name="copy" size={15} />{t("req.copyLink")}</button>
      {seal && <SealLine id={id} seal={seal} />}
    </div>
  );
}

/** The assessments already made, newest first: each one opens again exactly as it was answered. */
function History({ current, onOpen }: { current: string | null; onOpen: (item: any) => void }) {
  const t = useT();
  const f = useFmt();
  const lang = useStore((s) => s.lang);
  const list = useApi<any>("/requests?limit=12");
  const items: any[] = list.data?.items ?? [];
  if (!items.length) return null;
  const asked = (q: any) => describeRequest(t, f, q);
  return (
    <details className="history">
      <summary>{t("req.history", { n: items.length })}</summary>
      <ul>
        {items.map((it) => (
          <li key={it.id}>
            <button className="history-item" aria-current={it.id === current ? "true" : undefined} onClick={() => onOpen(it)}>
              <span className="history-house">{it.address || t("dt.unnamed", { id: it.request.cid })}</span>
              <span className="history-asked">{asked(it.request)}</span>
              <span className="history-when">{dateTime(lang, it.created)}</span>
            </button>
          </li>
        ))}
      </ul>
    </details>
  );
}


// memo: the form above re-renders on every step of the PV slider, the answer does not change
const Result = memo(function Result({ res, year, lang, envelopes, onFuse }: {
  res: any; year: number; lang: string; envelopes: boolean;
  /** ask again with this main fuse: offered where the house's own is too small for what was asked */
  onFuse?: (a: number) => void;
}) {
  const t = useT();
  const f = useFmt();
  const sum = res.summary;
  const pvReq = res.request.pv_kwp > 0;
  const evReq = res.request.ev_kw > 0;
  const hpReq = !!res.static?.hp;
  const batReq = (res.request.bat_kwh ?? 0) > 0 && !!res.profiles?.battery;
  const refYear = res.per_year.find((e: any) => e.year === year);
  const prof = res.profiles;
  // does the envelope ever go below the system's own export capacity in the reference year?
  const everLimited = !!prof?.envelope_min_month_hour &&
    (prof.envelope_min_month_hour as number[][]).some((row) => row.some((v) => v < prof.cap_kw - 0.05));
  // the sample behind the risk figures, read from the answer rather than written here
  const resampled: number = (res.risk?.histogram?.counts ?? []).reduce((s: number, c: number) => s + c, 0);
  const weatherYears: number[] = (res.risk?.by_year ?? []).map((e: any) => e.year);
  // the years whose prices the money figures average, read from the answer
  const priceYears: number[] = (res.economics?.by_year ?? []).map((e: any) => e.year).sort((a: number, b: number) => a - b);
  // of the curtailed energy, what fell in hours with a negative price (worth nothing to export)
  const negRows: any[] = res.economics?.by_year ?? [];
  const negKwh = negRows.length ? negRows.reduce((s, e) => s + (e.negative_price_kwh_curtailed ?? 0), 0) / negRows.length : 0;
  const importMin: number | null = prof?.import_envelope_kw?.length ? Math.min(...prof.import_envelope_kw) : null;
  // where the envelopes are off the second verdict is the hourly study's, over every weather year and
  // every device, and the devices' tiles count the hours over the same record
  const hv = hourlyVerdict(res.per_year);
  const overYears = (k: string) => (res.per_year as any[]).reduce((s, e) => s + (e[k] ?? 0), 0);
  const yearsNote = t(res.per_year.length === 1 ? "req.weatherYears.one" : "req.weatherYears", { n: res.per_year.length });

  return (
    <div className="stack result">
      {!envelopes && (
        <div className="verdicts">
          {pvReq && (
            <div className="verdict">
              <span className="v-method"><Term id="static">{t("req.static")}</Term></span>
              {sum.pv_static_approved ? <Status kind="good">{t("req.approved")}</Status> : <Status kind="critical">{t("req.rejected")}</Status>}
              <span className="v-detail">{reasonText(t, f, res.static.pv)}</span>
              <span className="caption-muted">{staticNumbers(t, f, res.static.pv)}</span>
            </div>
          )}
          <div className="verdict">
            <span className="v-method"><Term id="hourly">{t("req.hourly")}</Term></span>
            {hv.fits ? <Status kind="good">{t("req.hourly.firm")}</Status> : <Status kind="warning">{t("req.hourly.notFirm")}</Status>}
            <span className="v-big">{f(hv.hours)} h</span>
            <span className="v-basis">{t("req.hourly.basis", { n: hv.years })}</span>
            <span className="v-detail">
              {hv.fits ? t("req.hourly.fits", { n: hv.years })
                : t("req.hourly.over", { h: f(hv.hours), n: hv.years, year: hv.worst?.year ?? "–", hy: f(hv.worst?.hours ?? 0) })}
            </span>
            {res.verification?.hours_checked !== undefined && (
              <span className="caption-muted">
                {res.verification.hours_checked > 0 ? t("req.hourly.checked", { n: f(res.verification.hours_checked), year }) : t("req.verifiedNone")}
              </span>
            )}
            {/* checked as the published capacity is: generation at both ends of the MV band,
                consumption at the low one; the end that gives the answer is said */}
            {Array.isArray(res.mv_band_pu) && (
              <span className="caption-muted" data-band>
                {pvReq && res.binding_mv_pu?.envelope != null
                  ? t("req.band.generation", { lo: f(res.mv_band_pu[0], 2), hi: f(res.mv_band_pu[1], 2), at: f(res.binding_mv_pu.envelope, 2) })
                  : t("req.band.consumption", { lo: f(res.mv_band_pu[0], 2), hi: f(res.mv_band_pu[1], 2) })}
              </span>
            )}
          </div>
        </div>
      )}
      {envelopes && pvReq && (
        <div className="verdicts">
          <div className="verdict">
            <span className="v-method"><Term id="static">{t("req.static")}</Term></span>
            {sum.pv_static_approved ? <Status kind="good">{t("req.approved")}</Status> : <Status kind="critical">{t("req.rejected")}</Status>}
            <span className="v-detail">{reasonText(t, f, res.static.pv)}</span>
            <span className="caption-muted">{staticNumbers(t, f, res.static.pv)}</span>
          </div>
          <div className="verdict">
            <span className="v-method"><Term id="envelope">{t("req.doe")}</Term></span>
            {sum.pv_curtailment_ref_pct > 0.005 ? <Status kind="warning">{t("req.approvedLimits")}</Status> : <Status kind="good">{t("req.approved")}</Status>}
            <span className="v-big">{f(sum.pv_curtailment_ref_pct, 1)} %</span>
            <span className="v-basis">{t("req.basis.ref", { year })}</span>
            <span className="v-detail">
              {refYear?.hours_limited ? t("req.hoursLimited", { h: f(refYear.hours_limited) }) : t("req.noLimit", { year })}
            </span>
            {res.verification?.hours_checked !== undefined && (
              <span className="caption-muted">
                {res.verification.hours_checked > 0
                  ? t("req.verified", { n: res.verification.hours_checked, v: res.verification.violations_after })
                  : t("req.verifiedNone")}
                {res.verification.hours_tightened > 0 ? ` ${t("req.tightened", { n: f(res.verification.hours_tightened) })}` : ""}
              </span>
            )}
          </div>
        </div>
      )}

      {evReq && (
        <div className="tiles">
          <Tile label={t("req.ev.static")} value={res.static.ev.approved ? <Status kind="good">{t("req.approved")}</Status> : <Status kind="critical">{t("req.rejected")}</Status>} note={reasonText(t, f, res.static.ev)} />
          {envelopes ? (
            <>
              <Tile label={t("req.ev.unmet")} value={pct1(f, sum.ev_unmet_pct)} unit="%" note={yearsNote} />
              <Tile label={t("req.ev.limited")} value={f(sum.ev_hours_limited_ref)} unit="h" note={`${year}`} />
            </>
          ) : (
            <Tile label={t("req.overLimit")} value={f(overYears("ev_hours_limited"))} unit="h" note={yearsNote} />
          )}
          <Tile label={t("req.ev.energy")} value={f(res.per_year.reduce((s: number, e: any) => s + (e.ev_requested_kwh ?? 0), 0) / Math.max(1, res.per_year.length))} unit="kWh" note={t("req.ev.energyNote")} />
          {envelopes && importMin != null && <Tile label={t("req.importMin")} value={f(importMin, 1)} unit="kW" note={t("req.importMinNote", { year })} />}
        </div>
      )}
      {evReq && <p className="caption-muted">{staticNumbers(t, f, res.static.ev)}</p>}

      {hpReq && (
        <section className="stack">
          <h3>{t("req.hp.title")}</h3>
          <div className="tiles">
            <Tile label={t("req.hp.static")} value={res.static.hp.approved ? <Status kind="good">{t("req.approved")}</Status> : <Status kind="critical">{t("req.rejected")}</Status>} note={reasonText(t, f, res.static.hp)} />
            {envelopes ? (
              <>
                <Tile label={t("req.hp.unmet")} value={pct1(f, sum.hp_unmet_pct)} unit="%" note={yearsNote} />
                <Tile label={t("req.hp.limited")} value={f(sum.hp_hours_limited_ref)} unit="h" note={`${year}`} />
              </>
            ) : (
              <Tile label={t("req.overLimit")} value={f(overYears("hp_hours_limited"))} unit="h" note={yearsNote} />
            )}
            <Tile label={t("req.hp.energy")} value={f(sum.hp_kwh_mean)} unit="kWh" note={t("req.hp.energyNote", { kw: f(res.static.hp.design_kw, 1) })} />
          </div>
          {!evReq && <p className="caption-muted">{staticNumbers(t, f, res.static.hp)}</p>}
          <p className="caption-muted">{t(envelopes ? "req.hp.caption" : "req.hp.captionCapacity")}</p>
        </section>
      )}

      {res.phases && (
        <div className="verdicts">
          {(res.phases.devices as any[]).map((d) => {
            const v = phaseVerdict(t, d);
            return (
              <div className="verdict" key={d.device}>
                <span className="v-method">{t("req.phase.title")}</span>
                <Status kind={v.kind}>{v.text}</Status>
                <span className="v-detail">{phaseText(t, f, d, res.phases.limit_pct)}</span>
              </div>
            );
          })}
          <p className="caption-muted">{t("req.phase.caption")}</p>
        </div>
      )}

      {(res.fuse || res.fuse_upgrade) && (
        <div className="verdicts">
          {res.fuse && (
            <div className="verdict">
              <span className="v-method">{t("req.fuse.title")}</span>
              {res.fuse.ok ? <Status kind="good">{t("req.fuse.ok")}</Status> : <Status kind="warning">{t("req.fuse.over")}</Status>}
              <span className="v-detail">{fuseText(t, f, res.fuse)}</span>
              <span className="caption-muted">{t("req.fuse.caption", { year })}</span>
              {/* the answer need not end here: the same request with the fuse it needs is one press away */}
              {!res.fuse.ok && res.fuse.fuse_needed_a != null && onFuse && (
                <button className="btn ghost small" data-again-fuse onClick={() => onFuse(res.fuse.fuse_needed_a)}>
                  {t("req.fuse.again", { a: f(res.fuse.fuse_needed_a) })}
                </button>
              )}
            </div>
          )}
          {res.fuse_upgrade && (
            <div className="verdict">
              <span className="v-method">{t("req.upgrade.title")}</span>
              {res.fuse_upgrade.added_kva <= 0 || res.fuse_upgrade.entitlement_fits_hourly
                ? <Status kind="good">{t("req.upgrade.ok")}</Status>
                : res.fuse_upgrade.entitlement_fits_hourly === false
                  ? <Status kind="warning">{t("req.upgrade.beyond")}</Status>
                  : <span className="status measured">{t("req.upgrade.unknown")}</span>}
              <span className="v-big">{f(res.fuse_upgrade.from_a)} → {f(res.fuse_upgrade.to_a)} A</span>
              <span className="v-detail">{fuseUpgradeText(t, f, res.fuse_upgrade)}</span>
              <span className="caption-muted">{t("req.upgrade.caption")}</span>
            </div>
          )}
        </div>
      )}

      {batReq && (
        <section className="stack">
          <h3>{t("req.bat.title")}</h3>
          {sum.bat_captured_ref_pct == null ? (
            <Status kind="good">{t("req.bat.nothing", { year })}</Status>
          ) : (
            <div className="tiles">
              <Tile label={t("req.bat.captured")} value={pct1(f, sum.bat_captured_ref_pct)} unit="%" note={t("req.bat.capturedNote", { year })} />
              <Tile label={t("req.bat.returned")} value={f(sum.bat_discharged_ref_kwh)} unit="kWh" note={`${year}`} />
              <Tile label={t("req.bat.after")} value={f(sum.curtailment_after_battery_ref_pct, 1)} unit="%" note={t("req.bat.afterNote", { z: f(sum.pv_curtailment_ref_pct, 1) })} />
              <Tile label={t("req.bat.value")} value={f(res.economics?.battery_sek_mean)} unit={t("unit.sekYr")} note={t("req.bat.valueNote")} />
            </div>
          )}
          <p className="caption-muted">{t("req.bat.caption", { kwh: f(prof.battery.kwh), kw: f(prof.battery.kw, 1), rte: f(100 * prof.battery.round_trip) })}</p>
        </section>
      )}

      {envelopes && pvReq && prof?.envelope_min_month_hour && (
        <section className="stack">
          <h3>{t("req.envMap")}</h3>
          {everLimited ? (
            <>
              <p className="caption-muted">{t("req.envMap.caption", { year })}</p>
              <ChartOrTable
                chart={<Chart ariaLabel={t("req.envMap")} height={230} deps={[res, lang]} build={(tk, _w, fm) => envOption(tk, prof, lang, t, fm)} />}
                table={
                  <div className="table-window">
                    <table className="data">
                      <thead><tr><th>{t("tbl.hour")}</th>{monthNames(lang).map((m) => <th key={m} className="r">{m}</th>)}</tr></thead>
                      <tbody>{(prof.envelope_min_month_hour as number[][]).map((row, h) => (
                        <tr key={h}><td>{String(h).padStart(2, "0")}</td>{row.map((v, m) => <td key={m} className="r">{f(v, 1)}</td>)}</tr>
                      ))}</tbody>
                    </table>
                  </div>
                }
              />
            </>
          ) : (
            <Status kind="good">{t("req.fullCap", { year })}</Status>
          )}
        </section>
      )}

      {envelopes && pvReq && prof?.envelope_kw && <WeekChart prof={prof} year={year} lang={lang} />}

      {envelopes && pvReq && res.risk?.histogram && (
        <section className="stack">
          <h3>{t("req.risk")}</h3>
          <p className="caption-muted">{t("req.risk.caption", { n: f(resampled), from: weatherYears[0], to: weatherYears[weatherYears.length - 1] })}</p>
          <div className="tiles cols-3">
            <Tile label={t("cmp.risk.mean")} value={pct1(f, res.risk.mean_pct)} unit="%" />
            <Tile label={t("cmp.risk.p90")} value={pct1(f, res.risk.p90_pct)} unit="%" />
            <Tile label={<Term id="cvar">{t("cmp.risk.cvar")}</Term>} value={pct1(f, res.risk.cvar95_pct)} unit="%" />
          </div>
          <p className="caption-muted">{t("req.risk.range", { best: pct1(f, res.risk.best_year_pct), worst: pct1(f, res.risk.worst_year_pct) })}</p>
          {/* with no curtailment at all, every year falls in one bin centred on zero and the
              axis would show negative shares, so the answer is said instead of drawn */}
          {res.risk.cvar95_pct > 0 ? (
            <ChartOrTable
              chart={<Chart ariaLabel={t("req.risk")} height={170} deps={[res, lang]} build={(tk, _w, fm) => histOption(tk, res.risk.histogram, t, fm)} />}
              table={
                <table className="data">
                  <thead><tr><th>{t("tbl.curtailment")}</th><th className="r">{t("req.tt.years")}</th></tr></thead>
                  <tbody>{(res.risk.histogram.counts as number[]).map((c, i) => c > 0 && (
                    <tr key={i}><td>{f(res.risk.histogram.edges[i], 2)}–{f(res.risk.histogram.edges[i + 1], 2)} %</td><td className="r">{f(c)}</td></tr>
                  ))}</tbody>
                </table>
              }
            />
          ) : (
            <Status kind="good">{t("req.risk.none", { n: f(resampled) })}</Status>
          )}
        </section>
      )}

      {envelopes && pvReq && res.economics?.by_year && (
        <section className="stack">
          <h3>{t("req.money")}</h3>
          <div className="tiles">
            <Tile label={t("req.money.curtailed")} value={f(res.economics.curtailed_sek_mean)} unit={t("unit.sekYr")} />
            <Tile label={t("req.money.export")} value={f(res.economics.export_sek_mean)} unit={t("unit.sekYr")} />
            <Tile label={t("req.money.self")} value={f(res.economics.self_use_spot_sek_mean)} unit={t("unit.sekYr")} />
          </div>
          <p className="caption-muted">{t("req.money.note", { from: priceYears[0] ?? "–", to: priceYears[priceYears.length - 1] ?? "–" })}</p>
          {negKwh > 0.5 && <p className="caption-muted">{t("req.money.negative", { kwh: f(negKwh) })}</p>}
        </section>
      )}
    </div>
  );
});

function WeekChart({ prof, year, lang }: { prof: any; year: number; lang: string }) {
  const t = useT();
  const f = useFmt();
  // the week (7-day blocks from 1 January) with the most curtailment; with none at all, the
  // week with the most sun, where an envelope would have acted first
  const weekOf = (xs: number[]) => {
    let best = 0;
    let bestSum = -1;
    for (let w = 0; w < 52; w++) {
      let s = 0;
      for (let h = w * 168; h < (w + 1) * 168; h++) s += xs[h] ?? 0;
      if (s > bestSum) {
        bestSum = s;
        best = w;
      }
    }
    return { best, bestSum };
  };
  const byCurtailment = weekOf(prof.curtailed_kw);
  const anyCurtailed = byCurtailment.bestSum > 0;
  const best = anyCurtailed ? byCurtailment.best : weekOf(prof.pv_kw).best;
  const a = best * 168;
  const hours = Array.from({ length: 168 }, (_, i) => a + i);
  return (
    <section className="stack">
      <h3>{anyCurtailed ? t("req.week") : t("req.weekNone")}</h3>
      <p className="caption-muted">{hourLabel(lang, year, a)}</p>
      <Legend items={[
        { color: "var(--series-main)", label: t("req.week.pv") },
        { color: "var(--series-dynamic)", label: t("req.week.limit"), line: true },
        { color: "var(--warning-fill)", label: t("req.week.curtailed") },
      ]} />
      <ChartOrTable
        chart={<Chart ariaLabel={t("req.week")} height={220} deps={[prof, lang]} build={(tk, _w, fm) => weekOption(tk, prof, hours, year, lang, t, fm)} />}
        table={
          <div className="table-window">
            <table className="data">
              <thead><tr><th>{t("tbl.hour")}</th><th className="r">{t("req.week.pv")}, kW</th><th className="r">{t("req.week.limit")}, kW</th><th className="r">{t("req.week.curtailed")}, kW</th></tr></thead>
              <tbody>
                {hours.filter((h) => prof.pv_kw[h] > 0).map((h) => (
                  <tr key={h}><td>{hourLabel(lang, year, h)}</td><td className="r">{f(prof.pv_kw[h], 1)}</td><td className="r">{f(prof.envelope_kw[h], 1)}</td><td className="r">{f(prof.curtailed_kw[h], 1)}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        }
      />
    </section>
  );
}

function envOption(tk: Tokens, prof: any, lang: string, t: (k: string) => string, f: (v: number | null | undefined, d?: number) => string) {
  const grid: number[][] = prof.envelope_min_month_hour;
  const cap = prof.cap_kw;
  const data: [number, number, number][] = [];
  for (let h = 0; h < 24; h++) for (let m = 0; m < 12; m++) {
    const v = grid[h][m];
    if (v < cap - 0.05) data.push([m, h, round(v, 2)]);
  }
  return {
    grid: { left: 44, right: 70, top: 6, bottom: 26 },
    xAxis: { type: "category", data: monthNames(lang), ...axisStyle(tk), splitLine: { show: false } },
    yAxis: { type: "category", data: Array.from({ length: 24 }, (_, i) => `${String(i).padStart(2, "0")}`), inverse: true, ...axisStyle(tk), splitLine: { show: false }, axisLabel: { color: tk.muted, interval: 3 } },
    visualMap: {
      min: 0, max: cap, orient: "vertical", right: 0, top: "middle", itemHeight: 120, itemWidth: 10,
      textStyle: { color: tk.muted, fontFamily: tk.font }, text: [`${f(cap, 1)} kW`, f(0)],
      // one amber ramp: the lower the limit, the stronger the amber (DESIGN.md heatmap palette);
      // an alpha ramp, so a limit just under capacity still shows on the white
      inRange: { color: [tk.warningFill], colorAlpha: [1, 0.3] },
    },
    tooltip: { formatter: (p: any) => `${monthNames(lang)[p.value[0]]} ${String(p.value[1]).padStart(2, "0")}:00<br/>${t("req.tt.lowest")} <b>${f(p.value[2], 1)} kW</b>` },
    series: [{ type: "heatmap", data, itemStyle: { borderColor: tk.surface, borderWidth: 2, borderRadius: 0 } }],
  };
}

function weekOption(tk: Tokens, prof: any, hours: number[], year: number, lang: string, t: (k: string) => string, f: (v: number | null | undefined, d?: number) => string) {
  const x = hours.map((h) => hourLabel(lang, year, h));
  return {
    grid: { left: 40, right: 12, top: 12, bottom: 30 },
    xAxis: { type: "category", data: x, ...axisStyle(tk), splitLine: { show: false }, axisLabel: { color: tk.muted, interval: 23, formatter: (v: string) => v.split(",")[0].replace(/\s\d{4}$/, "") } },
    yAxis: { type: "value", ...axisStyle(tk), name: "kW" },
    tooltip: { trigger: "axis", valueFormatter: (v: number) => `${f(v, 1)} kW` },
    series: [
      { type: "line", name: t("req.week.pv"), data: hours.map((h) => prof.pv_kw[h]), symbol: "none", lineStyle: { width: 2, color: tk.main }, areaStyle: { color: tk.main, opacity: 0.1 } },
      { type: "line", name: t("req.week.limit"), data: hours.map((h) => prof.envelope_kw[h]), symbol: "none", step: "middle", lineStyle: { width: 2, color: tk.dynamic } },
      { type: "bar", name: t("req.week.curtailed"), data: hours.map((h) => prof.curtailed_kw[h]), itemStyle: { color: tk.warningFill, borderRadius: [tk.size.radius, tk.size.radius, 0, 0] }, barWidth: 3 },
    ],
  };
}

function histOption(tk: Tokens, hist: { counts: number[]; edges: number[] }, t: (k: string) => string, f: (v: number | null | undefined, d?: number) => string) {
  const mids = hist.counts.map((_, i) => (hist.edges[i] + hist.edges[i + 1]) / 2);
  return {
    grid: { left: 40, right: 12, top: 10, bottom: 28 },
    xAxis: { type: "category", data: mids.map((m) => String(round(m, 2))), ...axisStyle(tk), splitLine: { show: false }, axisLabel: { color: tk.muted, interval: 5, formatter: (v: string) => `${f(Number(v), 1)} %` } },
    yAxis: { type: "value", ...axisStyle(tk), axisLabel: { show: false } },
    tooltip: { trigger: "item", formatter: (p: any) => `${f(Number(p.name), 2)} %<br/><b>${f(p.value)}</b> ${t("req.tt.years")}` },
    series: [{ type: "bar", data: hist.counts, itemStyle: { color: tk.main, borderRadius: [tk.size.radius, tk.size.radius, 0, 0] }, barCategoryGap: "12%" }],
  };
}
