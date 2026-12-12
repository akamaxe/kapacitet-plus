import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { GeoJSONSource, Map as MLMap, MapMouseEvent } from "maplibre-gl";
import { useApi } from "../lib/api";
import { tokens } from "../lib/colors";
import { useEnvelopeView } from "../lib/features";
import { houseStatus, statusColor, useHourly } from "../lib/houses";
import { useT } from "../lib/i18n";
import { useProjectKind, useProjectT } from "../lib/project";
import { useStore } from "../lib/store";
import { addNetworkMarks, cameraOf, feederExpression, houseHeight } from "../lib/netstyle";
import { Mark } from "./bits";
import { Icon } from "./Icon";
import { Term } from "./Term";
import { MapView, fitTo, housePoints, keepInView } from "./MapView";
import { Diagram, NetSwitch, type DiagramTip } from "./Diagram";
import { FeederKey, feedersOf } from "./FeederKey";

type Tip = { x: number; y: number; cid: number; address: string; status: string };

/**
 * The network on the real map, as a network tool draws it: in plan over a street map by default (or
 * tilted, with the houses raised by their floors), the synthetic cables and their cabinets in their
 * feeder's colour with each feeder's tag at its head, the houses OpenStreetMap maps coloured by how
 * their solar is connected, and the substation where OpenStreetMap places it. Drag to move and turn
 * it; the wheel zooms only with Ctrl held, so the page around it still scrolls. A house opens a
 * connection request for it.
 */
export function NetworkMap() {
  const t = useT();
  const pt = useProjectT();
  const kind = useProjectKind();
  const theme = useStore((s) => s.theme);
  const lang = useStore((s) => s.lang);
  const net = useApi<any>("/network");
  const meta = useApi<any>("/meta");
  // a house's colour is how it is connected: by the envelopes' deployment where they are on, by the
  // hourly study's where they are off (lib/houses.ts)
  const envelopes = useEnvelopeView();
  useHourly();
  const mapRef = useRef<MLMap | null>(null);
  const [tip, setTip] = useState<Tip | null>(null);

  const houses: any[] = net.data?.features.filter((x: any) => x.properties.layer === "house") ?? [];
  const feeders = new Set(houses.map((h) => h.properties.feeder)).size;
  const feederList = useMemo(() => feedersOf(net.data?.features), [net.data]);
  const tilt = useStore((s) => s.mapTilt);
  const camera = cameraOf(tilt);

  // the box holds the whole drawing; the houses read small, so the view steps in a little
  const frameView = (map: MLMap) => {
    if (!net.data?.bbox) return;
    fitTo(map, net.data.bbox, 24);
    map.setZoom(map.getZoom() + 0.35);
    keepInView(map, housePoints(net.data.features));
  };

  const setup = useCallback(
    (map: MLMap) => {
      if (!net.data) return;
      const tk = tokens();
      const fc = (features: any[]) => ({ type: "FeatureCollection", features });
      const of = (layer: string) => net.data.features.filter((x: any) => x.properties.layer === layer);
      const raised = of("house").map((h: any) => ({ ...h, properties: {
        ...h.properties, height: Math.max(1, h.properties.levels) * 3.2, status: houseStatus(h.properties, envelopes) } }));
      // a source already on the map takes the new data: the network is asked again once the hourly
      // study's deployment is known, and a map that only ever kept its first answer painted every
      // house grey until the page was loaded again (finding U1 of the review of 8-12-2026)
      const add = (id: string, data: any, promoteId?: string) => {
        const source = map.getSource(id) as GeoJSONSource | undefined;
        if (source) source.setData(data);
        else map.addSource(id, { type: "geojson", data, ...(promoteId ? { promoteId } : {}) } as any);
      };
      add("net-context", fc(of("context")));
      add("net-cables", fc(of("cable")));
      add("net-houses", fc(raised), "cid");
      add("net-sub", fc(of("substation")));
      const marks = () => addNetworkMarks(map, net.data.features, tk, { prefix: "net-", tag: (n) => t("sld.feederTag", { n }) });
      if (map.getLayer("net-houses")) { marks(); return; }
      map.addLayer({ id: "net-context", type: "fill", source: "net-context", paint: { "fill-color": tk.text2, "fill-opacity": 0.1 } });
      map.addLayer({
        id: "net-cables", type: "line", source: "net-cables",
        layout: { "line-cap": "round", "line-join": "round" },
        paint: {
          // every feeder in a colour of its own, as a network tool draws it (lib/netstyle.ts)
          "line-color": feederExpression(tk, tk.text2),
          "line-opacity": 0.95,
          // zoom must be the top-level input of interpolate; the cable kind is decided inside
          "line-width": ["interpolate", ["linear"], ["zoom"],
            14, ["case", ["==", ["get", "kind"], "main"], 1.6, 0.6],
            18, ["case", ["==", ["get", "kind"], "main"], 5, 1.6]],
        },
      });
      map.addLayer({
        id: "net-houses", type: "fill-extrusion", source: "net-houses",
        paint: {
          "fill-extrusion-color": ["match", ["get", "status"], "firm", tk.goodFill, "nonfirm", tk.warningFill,
            "hourly", tk.goodFill, "static", tk.neutralSeries, "static_only", tk.warningFill, tk.houseNone],
          // flat in plan, raised by their floors in 3D (lib/netstyle.ts)
          "fill-extrusion-height": houseHeight(useStore.getState().mapTilt),
          "fill-extrusion-opacity": 0.92,
        },
      });
      map.addLayer({
        id: "net-houses-hover", type: "line", source: "net-houses",
        paint: { "line-color": tk.text, "line-width": ["case", ["boolean", ["feature-state", "hover"], false], 2, 0] },
      });
      map.addLayer({
        id: "net-sub", type: "circle", source: "net-sub",
        paint: { "circle-radius": 8, "circle-color": tk.surface, "circle-stroke-width": 3.5, "circle-stroke-color": tk.accent },
      });
      marks();
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [net.data, theme, envelopes, t],
  );

  // the map calls `setup` when its style loads; data that arrives after that is put on it here
  useEffect(() => {
    const map = mapRef.current;
    // its own source being there says the style is in and `setup` has run once (slow tiles do not count)
    if (map && map.getSource("net-houses")) setup(map);
  }, [setup]);

  // Plan | 3D: the houses lie down or stand up where they are, nothing is rebuilt
  useEffect(() => {
    const map = mapRef.current;
    if (map?.getLayer("net-houses")) map.setPaintProperty("net-houses", "fill-extrusion-height", houseHeight(tilt));
  }, [tilt]);

  const onReady = useCallback(
    (map: MLMap) => {
      mapRef.current = map;
      frameView(map);
      map.on("click", "net-houses", (e: MapMouseEvent & { features?: any[] }) => {
        const cid = e.features?.[0]?.properties?.cid;
        if (cid == null) return;
        useStore.getState().select(Number(cid));
        useStore.getState().setScreen("request");
      });
      // hover is read once per frame, and touches feature state only when the house changes
      let hovered: number | null = null;
      let point: { x: number; y: number } | null = null;
      let frame = 0;
      const mark = (cid: number | null) => {
        if (cid === hovered) return;
        if (hovered !== null) map.setFeatureState({ source: "net-houses", id: hovered }, { hover: false });
        if (cid !== null) map.setFeatureState({ source: "net-houses", id: cid }, { hover: true });
        hovered = cid;
      };
      const read = () => {
        frame = 0;
        if (!point || !map.getLayer("net-houses")) return;
        const ft = map.queryRenderedFeatures([point.x, point.y], { layers: ["net-houses"] })[0];
        const cid = ft ? Number(ft.properties.cid) : null;
        mark(cid);
        map.getCanvas().style.cursor = ft ? "pointer" : "";
        setTip(ft && cid !== null ? { x: point.x, y: point.y, cid, address: ft.properties.address ?? "", status: ft.properties.status ?? "none" } : null);
      };
      map.on("mousemove", (e: MapMouseEvent) => {
        point = { x: e.point.x, y: e.point.y };
        if (!frame) frame = requestAnimationFrame(read);
      });
      map.on("mouseout", () => {
        point = null;
        mark(null);
        setTip(null);
      });
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [net.data, envelopes],
  );

  // the same network as a single-line diagram, in the same colours (View > Network as)
  const netView = useStore((s) => s.netView);
  useEffect(() => {
    if (netView !== "map") mapRef.current = null;          // the map is gone while the diagram is on show
  }, [netView]);
  const byCid = useMemo(() => new Map<number, any>(houses.map((h) => [h.properties.cid, h.properties])), [net.data]);
  const houseColor = useCallback(
    (cid: number) => statusColor(tokens(), houseStatus(byCid.get(cid) ?? {}, envelopes)),
    [byCid, envelopes],
  );
  const onDiagramHover = useCallback((at: DiagramTip | null) => {
    const h = at?.kind === "house" ? byCid.get(at.id) : null;
    setTip(at && h ? { x: at.x, y: at.y, cid: h.cid, address: h.address ?? "", status: houseStatus(h, envelopes) } : null);
  }, [byCid, envelopes]);
  const openRequest = useCallback((cid: number) => {
    useStore.getState().select(cid);
    useStore.getState().setScreen("request");
  }, []);
  const card = tip && (
    <div className="map-tooltip" style={{ transform: `translate(${tip.x + 14}px, ${tip.y + 14}px)` }}>
      <div className="tt-title">{tip.address || t("dt.unnamed", { id: tip.cid })}</div>
      <div className="tt-row"><span>{t("dt.status")}</span><b>{t(`twin.status.${tip.status}`)}</b></div>
      <div className="net-act">{t("net.test")}</div>
    </div>
  );

  const reset = () => {
    const map = mapRef.current;
    if (!map) return;
    map.jumpTo(camera);
    frameView(map);
  };

  return (
    <figure className="net-figure">
      <figcaption className="net-head">
        <strong>{t(netView === "diagram" ? "net.title.diagram" : "net.title")}</strong>
        <span>{t("net.sub", { n: houses.length || "–", f: feeders || "–" })}</span>
      </figcaption>
      <div className="net-map">
        {net.data && meta.data && netView === "diagram" ? (
          <Diagram network={net.data} ariaLabel={t("sld.title", { n: houses.length })} onSelect={openRequest} onHover={onDiagramHover}
            houseColor={houseColor} gestureHelp={t("sld.gesture")}>
            <NetSwitch />
            {card}
          </Diagram>
        ) : net.data && meta.data ? (
          // the gesture hint is written into the map when it is made, so a new language makes a new map
          <MapView
            key={lang}
            center={meta.data.center}
            zoom={16}
            pitch={camera.pitch}
            bearing={camera.bearing}
            network
            setup={setup}
            onReady={onReady}
            gestureHelp={{ windows: t("net.gestures.windows"), mac: t("net.gestures.mac"), mobile: t("net.gestures.mobile") }}
            // a schematic layout is no place: it is drawn on an empty ground, not over real streets
            basemap={net.data.drawing?.layout !== "schematic"}
            ariaLabel={pt("net.aria")}
          >
            <div className="map-toolbar">
              <button className="icon-btn" aria-label={t("twin.resetView")} title={t("twin.resetView")} onClick={reset}>
                <Icon name="reset" size={17} />
              </button>
            </div>
            <NetSwitch />
            {card}
          </MapView>
        ) : (
          <div className="net-empty">{t(net.isError || meta.isError ? "overview.mapUnavailable" : "ui.loading")}</div>
        )}
      </div>
      <div className="net-key">
        {envelopes ? (
          <>
            <span><i className="house-key firm" /><Term id="firm">{t("net.firm")}</Term></span>
            <span><i className="house-key nonfirm" /><Term id="nonfirm">{t("net.nonfirm")}</Term></span>
          </>
        ) : (
          <>
            <span><i className="house-key static" />{t("net.static")}</span>
            <span><i className="house-key hourly" />{t("net.hourly")}</span>
            {houses.some((h) => h.properties.hourly_status === "static_only") && (
              <span><i className="house-key static_only" />{t("net.staticOnly")}</span>
            )}
          </>
        )}
        <span><i className="house-key" />{t("twin.status.none")}</span>
        <FeederKey feeders={feederList} />
        {kind === "reference" ? (
          <>
            <span className="net-src"><Mark kind="real" />{t("net.srcReal")}</span>
            <span className="net-src"><Mark kind="synthetic" />{t("net.srcSyn")}</span>
          </>
        ) : (
          <span className="net-src"><Mark kind={kind === "imported" ? "real" : "synthetic"} />{t(`net.src.${kind}`)}</span>
        )}
      </div>
    </figure>
  );
}
