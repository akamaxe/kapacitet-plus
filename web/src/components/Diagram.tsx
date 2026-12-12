import { forwardRef, useCallback, useEffect, useImperativeHandle, useMemo, useRef, type ReactNode } from "react";
import { Icon } from "./Icon";
import { useFmt } from "../lib/format";
import { useT } from "../lib/i18n";
import { SLD, layoutSld, shortLabel, sldInput } from "../lib/sld";
import { useStore, type MapTilt, type NetView } from "../lib/store";
import { feederVar } from "../lib/netstyle";

/**
 * The network as a single-line diagram: the same houses, cables and buses the map draws where they
 * are, drawn here by how they are connected (lib/sld.ts lays them out). It is the map's twin: it takes
 * the same colours for the hour on screen, selects the same house and shows the same cards.
 *
 * The hour changes many times a second during playback, so nothing here re-renders for it: `repaint`
 * writes the colours straight onto the marks, changing only those that changed, as the map does with
 * its feature state. Panning and zooming move one group's transform and nothing else.
 */
export interface DiagramTip { x: number; y: number; kind: "house" | "cable"; id: number }

/** What a planner points at while editing the network: a house, a cable, a bus's bar or the transformer. */
export interface DiagramPick { kind: "house" | "cable" | "bus" | "trafo"; id: number }

export interface DiagramHandle {
  /** take the colours again from the colour functions (the hour moved, or the scenario) */
  repaint: () => void;
  /** frame the whole network */
  fit: () => void;
}

interface Props {
  /** the API's /network answer */
  network: any;
  ariaLabel: string;
  selectedCid?: number | null;
  onSelect?: (cid: number) => void;
  onHover?: (tip: DiagramTip | null) => void;
  /** the colour of each mark now; null leaves it in its own ink */
  houseColor?: (cid: number, bus: number) => string | null;
  cableColor?: (line: number) => string | null;
  busColor?: (bus: number) => string | null;
  /** the transformer is above its rating now */
  trafoOver?: () => boolean;
  /** words written at a bus's bar once the view is near enough (what a medium-voltage bus takes) */
  busNote?: (bus: number) => string | null;
  /** the network editor: every mark can be picked (a click on the ground picks nothing), and the one
      that is picked is drawn in the selection's blue */
  picked?: DiagramPick | null;
  onPick?: (pick: DiagramPick | null) => void;
  /**
   * A diagram inside a page that scrolls: the wheel scrolls the page and zooms the drawing only with
   * Ctrl or Cmd held, and one finger pans the page, two the drawing. These are the words shown when a
   * plain wheel is held back, as the map shows its own.
   */
  gestureHelp?: string;
  /** overlays: the key, the view switch, the card under the pointer */
  children?: ReactNode;
}

/**
 * Words in the drawing, at their own size: the group stands at a point of the drawing and scales its
 * content back by the view's inverse (the --sld-inv the view writes), so inside it a unit is a pixel
 * on screen whatever the scale. `lod` hides them until the view is near enough to read them apart.
 */
function Words({ x, y, lod, children }: { x: number; y: number; lod?: "near" | "detail"; children: ReactNode }) {
  return (
    <g transform={`translate(${x} ${y})`} className={lod ? `lod-${lod}` : undefined}>
      <g className="sld-inv">{children}</g>
    </g>
  );
}

const MIN_K = 0.12;
/** The corner the zoom buttons take (.sld-tools: 10 px in, three buttons of 40 px), with air around it. */
const TOOLS = { w: 62, h: 146 };
const MAX_K = 4;
/** from this scale the house numbers are written, and from the next the cables and the buses */
const NEAR = 1.3;
const DETAIL = 2;
const STEP = 1.4;
const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));
const r2 = (v: number) => Math.round(v * 100) / 100;

export const Diagram = forwardRef<DiagramHandle, Props>(function Diagram(
  { network, ariaLabel, selectedCid = null, onSelect, onHover, houseColor, cableColor, busColor, trafoOver, busNote, picked = null, onPick, gestureHelp, children }, ref,
) {
  const t = useT();
  const f = useFmt();
  const box = useRef<HTMLDivElement>(null);
  const svg = useRef<SVGSVGElement>(null);
  const world = useRef<SVGGElement>(null);
  const trafo = useRef<SVGGElement>(null);
  const hint = useRef<HTMLParagraphElement>(null);
  const cooperative = !!gestureHelp;
  // the view: scale and offset of the drawing in the box; `fitted` until the reader moves it
  const view = useRef({ k: 1, x: 0, y: 0, fitted: true });
  const layout = useMemo(() => layoutSld(sldInput(network)), [network]);
  const { houses, cables, substation } = useMemo(() => {
    const hs = new Map<number, any>();
    const cs = new Map<number, any>();
    let sub: any = null;
    for (const ft of network?.features ?? []) {
      const p = ft.properties;
      if (p.layer === "house") hs.set(p.cid, p);
      else if (p.layer === "cable") cs.set(p.line, p);
      else if (p.layer === "substation") sub = p;
    }
    return { houses: hs, cables: cs, substation: sub };
  }, [network]);

  // ------------------------------------------------------------------ view
  const apply = useCallback(() => {
    const { k, x, y } = view.current;
    world.current?.setAttribute("transform", `translate(${r2(x)} ${r2(y)}) scale(${r2(k)})`);
    const el = svg.current;
    if (el) {
      el.dataset.lod = k >= DETAIL ? "detail" : k >= NEAR ? "near" : "far";
      // the words keep their size on screen whatever the scale
      el.style.setProperty("--sld-inv", String(Math.round(1000 / k) / 1000));
    }
  }, []);

  const fit = useCallback(() => {
    const el = box.current;
    if (!el || !el.clientWidth || !el.clientHeight) return;
    const margin = 16;
    const h = el.clientHeight - 2 * margin;
    const frame = (left: number) => {
      const w = el.clientWidth - 2 * margin - left;
      const k = clamp(Math.min(w / layout.width, h / layout.height), MIN_K, 2);
      // towards the top where there is room to spare: the key lies along the lower edge
      return { k, x: left + margin + (w - layout.width * k) / 2, y: margin + Math.max(0, (h - layout.height * k) * 0.3), fitted: true };
    };
    let framed = frame(0);
    // the zoom buttons stand in the top left corner: a drawing that would begin under them is framed
    // beside them, so its first feeder is not behind a button
    if (framed.x < TOOLS.w && framed.y < TOOLS.h) framed = frame(TOOLS.w - margin);
    view.current = framed;
    apply();
  }, [layout, apply]);

  const zoomAt = useCallback((factor: number, px?: number, py?: number) => {
    const el = box.current;
    if (!el) return;
    const v = view.current;
    // about the pointer; from a button or a key, about the middle of what is drawn in the box, so a
    // network that does not fill it is not zoomed out of sight
    const mid = (lo: number, hi: number, size: number) => {
      const a = Math.max(0, lo);
      const b = Math.min(size, hi);
      return b > a ? (a + b) / 2 : size / 2;
    };
    const cx = px ?? mid(v.x, v.x + layout.width * v.k, el.clientWidth);
    const cy = py ?? mid(v.y, v.y + layout.height * v.k, el.clientHeight);
    const k = clamp(v.k * factor, MIN_K, MAX_K);
    view.current = { k, x: cx - (cx - v.x) * (k / v.k), y: cy - (cy - v.y) * (k / v.k), fitted: false };
    apply();
  }, [apply, layout]);

  // ------------------------------------------------------------------ colours
  const fns = useRef({ houseColor, cableColor, busColor, trafoOver });
  fns.current = { houseColor, cableColor, busColor, trafoOver };
  const marks = useRef<{ houses: SVGElement[]; wires: SVGElement[]; bars: SVGElement[] }>({ houses: [], wires: [], bars: [] });
  const last = useRef(new WeakMap<Element, string>());
  const repaint = useCallback(() => {
    const now = fns.current;
    // a house's fill is its state's; a cable or a bar takes the state of the hour through `--paint`,
    // over its feeder's colour (`--feeder-c`, set where it is drawn), so a picked mark's accent, a
    // class rule, still wins over both
    const put = (el: SVGElement, prop: "fill" | "--paint", color: string | null | undefined) => {
      const want = color ?? "";
      if (last.current.get(el) === want) return;
      last.current.set(el, want);
      if (prop === "fill") el.style.fill = want;  // "" hands the mark back to its class's ink
      else if (want) el.style.setProperty(prop, want);
      else el.style.removeProperty(prop);         // its feeder's colour again, or the class's ink
    };
    for (const el of marks.current.houses) put(el, "fill", now.houseColor?.(Number(el.dataset.cid), Number(el.dataset.bus)));
    for (const el of marks.current.wires) put(el, "--paint", now.cableColor?.(Number(el.dataset.line)));
    for (const el of marks.current.bars) put(el, "--paint", now.busColor?.(Number(el.dataset.bus)));
    trafo.current?.classList.toggle("is-over", !!now.trafoOver?.());
  }, []);

  useImperativeHandle(ref, () => ({ repaint, fit }), [repaint, fit]);

  // a new network: its marks, framed whole, in the colours of now
  useEffect(() => {
    const root = world.current;
    if (!root) return;
    marks.current = {
      houses: [...root.querySelectorAll<SVGElement>("[data-paint='house']")],
      wires: [...root.querySelectorAll<SVGElement>("[data-paint='wire']")],
      bars: [...root.querySelectorAll<SVGElement>("[data-paint='bar']")],
    };
    last.current = new WeakMap();
    // framed whole until the reader moves the view; a network that changes under a view they set (the
    // editor's) keeps it
    if (view.current.fitted) fit();
    else apply();
    repaint();
  }, [layout, fit, apply, repaint]);

  // the editor's pick: the mark in the selection's blue
  useEffect(() => {
    const root = world.current;
    if (!root) return;
    root.querySelector(".is-picked")?.classList.remove("is-picked");
    if (!picked) return;
    const id = picked.kind === "trafo" ? "" : `[data-id="${picked.id}"]`;
    root.querySelector(`[data-pick="${picked.kind}"]${id}`)?.classList.add("is-picked");
  }, [picked, layout]);

  // the colour functions changed (another scenario, another way to colour): everything again
  useEffect(() => {
    repaint();
  }, [houseColor, cableColor, busColor, trafoOver, repaint]);

  // the box changed (the project tree opened, the window): a view nobody moved is framed again
  useEffect(() => {
    const el = box.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const seen = new ResizeObserver(() => {
      if (view.current.fitted) fit();
    });
    seen.observe(el);
    return () => seen.disconnect();
  }, [fit]);

  // the selected house: ringed, and brought into view when it was picked somewhere else
  useEffect(() => {
    const root = world.current;
    const el = box.current;
    if (!root || !el) return;
    root.querySelector(".sld-house.is-selected")?.classList.remove("is-selected");
    if (selectedCid == null) return;
    root.querySelector(`.sld-house[data-cid="${selectedCid}"]`)?.classList.add("is-selected");
    const leaf = layout.leaves.find((l) => l.cid === selectedCid);
    if (!leaf) return;
    const v = view.current;
    const sx = v.x + leaf.x * v.k;
    const sy = v.y + leaf.y * v.k;
    const pad = 40;
    if (sx < pad || sy < pad || sx > el.clientWidth - pad || sy > el.clientHeight - pad) {
      view.current = { ...v, x: el.clientWidth / 2 - leaf.x * v.k, y: el.clientHeight / 2 - leaf.y * v.k, fitted: false };
      apply();
    }
  }, [selectedCid, layout, apply]);

  // ------------------------------------------------------------------ pointer, wheel, keys
  const onHoverRef = useRef(onHover);
  onHoverRef.current = onHover;
  const onSelectRef = useRef(onSelect);
  onSelectRef.current = onSelect;
  const onPickRef = useRef(onPick);
  onPickRef.current = onPick;
  const pickable = !!onPick;
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const pointers = new Map<number, { x: number; y: number }>();
    let drag: { sx: number; sy: number; ox: number; oy: number; moved: boolean; cid: number | null; pick: DiagramPick | null } | null = null;
    let pinch: { d: number; k: number; mx: number; my: number } | null = null;
    let hintTimer = 0;
    let frame = 0;
    let hover: { x: number; y: number; target: Element | null } | null = null;
    const at = (e: { clientX: number; clientY: number }) => {
      const r = el.getBoundingClientRect();
      return { x: e.clientX - r.left, y: e.clientY - r.top };
    };
    const tell = () => {
      frame = 0;
      if (!hover) return onHoverRef.current?.(null);
      const mark = hover.target?.closest?.("[data-tip]") as SVGElement | null;
      if (!mark) return onHoverRef.current?.(null);
      const kind = mark.dataset.tip as "house" | "cable";
      onHoverRef.current?.({ x: hover.x, y: hover.y, kind, id: Number(kind === "house" ? mark.dataset.cid : mark.dataset.line) });
    };
    const down = (e: PointerEvent) => {
      if ((e.target as Element).closest?.("button, a, .map-legend, .net-switch")) return;      // an overlay's own control
      if (e.pointerType === "mouse" && e.button !== 0) return;
      try {
        el.setPointerCapture(e.pointerId);                 // the drag goes on outside the box
      } catch { /* a pointer the browser no longer knows: the drag ends at the box's edge */ }
      pointers.set(e.pointerId, at(e));
      if (pointers.size === 1) {
        const house = (e.target as Element).closest?.(".sld-house") as SVGElement | null;
        const mark = (e.target as Element).closest?.("[data-pick]") as SVGElement | null;
        const p = at(e);
        drag = { sx: p.x, sy: p.y, ox: view.current.x, oy: view.current.y, moved: false, cid: house ? Number(house.dataset.cid) : null,
          pick: mark ? { kind: mark.dataset.pick as DiagramPick["kind"], id: Number(mark.dataset.id ?? 0) } : null };
      } else if (pointers.size === 2) {
        const [a, b] = [...pointers.values()];
        pinch = { d: Math.hypot(a.x - b.x, a.y - b.y) || 1, k: view.current.k, mx: (a.x + b.x) / 2, my: (a.y + b.y) / 2 };
        drag = null;
      }
    };
    const move = (e: PointerEvent) => {
      const p = at(e);
      if (pointers.has(e.pointerId)) {
        pointers.set(e.pointerId, p);
        if (pinch && pointers.size === 2) {
          // two fingers: apart or together to zoom, moved together to carry the drawing
          const [a, b] = [...pointers.values()];
          const mx = (a.x + b.x) / 2;
          const my = (a.y + b.y) / 2;
          view.current = { ...view.current, x: view.current.x + mx - pinch.mx, y: view.current.y + my - pinch.my, fitted: false };
          pinch.mx = mx;
          pinch.my = my;
          const want = clamp(pinch.k * (Math.hypot(a.x - b.x, a.y - b.y) / pinch.d), MIN_K, MAX_K);
          zoomAt(want / view.current.k, mx, my);
          return;
        }
        if (drag) {
          const dx = p.x - drag.sx;
          const dy = p.y - drag.sy;
          if (!drag.moved && Math.abs(dx) + Math.abs(dy) < 5) return;
          if (!drag.moved) {
            drag.moved = true;
            el.classList.add("is-dragging");
            hover = null;
            onHoverRef.current?.(null);
          }
          view.current = { ...view.current, x: drag.ox + dx, y: drag.oy + dy, fitted: false };
          apply();
        }
        return;
      }
      if (e.pointerType !== "mouse") return;
      hover = { x: p.x, y: p.y, target: e.target as Element };
      if (!frame) frame = requestAnimationFrame(tell);
    };
    const up = (e: PointerEvent) => {
      if (!pointers.delete(e.pointerId)) return;
      if (pointers.size < 2) pinch = null;
      if (drag && pointers.size === 0) {
        if (!drag.moved && onPickRef.current) onPickRef.current(drag.pick);
        else if (!drag.moved && drag.cid != null) onSelectRef.current?.(drag.cid);
        // a touch has no hover: a tap on a cable shows its card, a tap on empty ground hides it
        if (!drag.moved && e.pointerType !== "mouse") {
          hover = { x: drag.sx, y: drag.sy, target: document.elementFromPoint(e.clientX, e.clientY) };
          tell();
        }
        drag = null;
        el.classList.remove("is-dragging");
      }
    };
    const leave = () => {
      hover = null;
      if (!frame) frame = requestAnimationFrame(tell);
    };
    const wheel = (e: WheelEvent) => {
      if ((e.target as Element).closest?.(".map-legend")) return;
      if (cooperative && !e.ctrlKey && !e.metaKey) {
        // the page's wheel: say how the drawing is zoomed, and let the page scroll
        const note = hint.current;
        if (note) {
          note.hidden = false;
          window.clearTimeout(hintTimer);
          hintTimer = window.setTimeout(() => { note.hidden = true; }, 1600);
        }
        return;
      }
      e.preventDefault();
      const p = at(e);
      // a mouse wheel steps, a touchpad glides: both through the same exponent
      zoomAt(Math.exp(-clamp(e.deltaY, -240, 240) * (e.ctrlKey ? 0.012 : 0.0022)), p.x, p.y);
    };
    el.addEventListener("pointerdown", down);
    el.addEventListener("pointermove", move);
    el.addEventListener("pointerup", up);
    el.addEventListener("pointercancel", up);
    el.addEventListener("pointerleave", leave);
    el.addEventListener("wheel", wheel, { passive: false });
    return () => {
      cancelAnimationFrame(frame);
      window.clearTimeout(hintTimer);
      el.removeEventListener("pointerdown", down);
      el.removeEventListener("pointermove", move);
      el.removeEventListener("pointerup", up);
      el.removeEventListener("pointercancel", up);
      el.removeEventListener("pointerleave", leave);
      el.removeEventListener("wheel", wheel);
    };
  }, [apply, zoomAt, cooperative]);

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.target !== box.current || e.ctrlKey || e.metaKey || e.altKey) return;
    const pan = (dx: number, dy: number) => {
      view.current = { ...view.current, x: view.current.x + dx, y: view.current.y + dy, fitted: false };
      apply();
    };
    const step = e.shiftKey ? 240 : 60;
    if (e.key === "ArrowLeft") pan(step, 0);
    else if (e.key === "ArrowRight") pan(-step, 0);
    else if (e.key === "ArrowUp") pan(0, step);
    else if (e.key === "ArrowDown") pan(0, -step);
    else if (e.key === "+" || e.key === "=") zoomAt(STEP);
    else if (e.key === "-") zoomAt(1 / STEP);
    else if (e.key === "Home") fit();
    else return;
    e.preventDefault();
    e.stopPropagation();
  };

  // ------------------------------------------------------------------ the drawing
  const half = SLD.leaf / 2;
  const drawing = useMemo(() => {
    const tr = layout.trafo;
    return (
      <>
        {layout.edges.map((e) => {
          const c = cables.get(e.line);
          const fuse: number | null = c?.fuse_a ?? null;
          // the words along a cable stand in its middle; below its fuse where it has one
          const mid = fuse != null ? (e.y1 + 32 + e.y2) / 2 : (e.y1 + e.y2) / 2;
          const to = layout.nodes.find((n) => n.bus === e.to);
          return (
            <g key={`e${e.line}`} className="sld-cable" data-tip="cable" data-line={e.line} data-pick="cable" data-id={e.line}>
              <line className="sld-wire" data-paint="wire" data-line={e.line} x1={e.x} y1={e.y1} x2={e.x} y2={e.y2}
                style={{ ["--feeder-c" as string]: feederVar(e.feeder) }} />
              {fuse != null && <rect className="sld-fuse" x={e.x - 4} y={e.y1 + 12} width={8} height={16} />}
              <line className="sld-hit" x1={e.x} y1={e.y1 + 3} x2={e.x} y2={e.y2 - 3} />
              {e.head && e.feeder != null && (
                // the feeder's tag, and beside it, near enough, the rating of its head fuse
                <Words x={e.x} y={e.y1}>
                  <text className="sld-tag" x={8} y={17}>
                    {t("sld.feederTag", { n: e.feeder + 1 })}
                    {fuse != null && <tspan className="sld-quiet lod-detail"> · {f(fuse)} A</tspan>}
                  </text>
                </Words>
              )}
              {!e.head && fuse != null && (
                <Words x={e.x} y={e.y1 + 20} lod="detail"><text className="sld-text sld-quiet" x={10} y={4}>{f(fuse)} A</text></Words>
              )}
              {c && (
                // along the cable, turned to read upward: its type and length on its left, the bus it reaches on its right
                <Words x={e.x} y={mid} lod="detail">
                  <text className="sld-text sld-quiet" transform="rotate(-90)" textAnchor="middle" y={-10}>
                    {c.std_type}{c.parallel > 1 ? ` ×${c.parallel}` : ""} · {f(c.length_m, 0)} m
                  </text>
                  {to?.name && <text className="sld-text sld-name" transform="rotate(-90)" textAnchor="middle" y={19}>{to.name}</text>}
                </Words>
              )}
            </g>
          );
        })}
        {layout.nodes.map((n) => {
          const note = busNote?.(n.bus);
          return (
            <g key={`n${n.bus}`} data-pick="bus" data-id={n.bus}>
              <line className={`sld-bar${n.root ? " is-root" : ""}`} data-paint="bar" data-bus={n.bus} x1={n.x} y1={n.y} x2={n.x2} y2={n.y}
                style={{ ["--feeder-c" as string]: feederVar(n.feeder) }} />
              {/* the node where the cable from the substation's side lands, as a network tool marks it */}
              {!n.root && <circle className="sld-node" cx={n.x} cy={n.y} r={4.5} style={{ ["--feeder-c" as string]: feederVar(n.feeder) }} />}

              {note && <Words x={n.x2} y={n.y} lod="near"><text className="sld-text sld-name" x={8} y={4}>{note}</text></Words>}
            </g>
          );
        })}
        {layout.leaves.map((l) => {
          const h = houses.get(l.cid);
          // the editor names a customer by its identifier; a screen, by its house number
          const label = (h?.label as string | undefined) ?? shortLabel(h?.address);
          return (
            <g key={`h${l.cid}`} className="sld-house" data-cid={l.cid}>
              {l.line != null ? (
                <g data-tip="cable" data-line={l.line} data-pick="cable" data-id={l.line}>
                  <line className="sld-wire" data-paint="wire" data-line={l.line} x1={l.x} y1={l.y0} x2={l.x} y2={l.y - half}
                    style={{ ["--feeder-c" as string]: feederVar(l.feeder) }} />
                  <line className="sld-hit" x1={l.x} y1={l.y0 + 3} x2={l.x} y2={l.y - half} />
                </g>
              ) : (
                <line className="sld-wire sld-tie" x1={l.x} y1={l.y0} x2={l.x} y2={l.y - half} />
              )}
              <g data-tip="house" data-cid={l.cid} data-pick="house" data-id={l.cid}>
                {/* a customer is a load, drawn as network tools draw one: an arrowhead off its service cable */}
                <path className="sld-mark" data-paint="house" data-cid={l.cid} data-bus={l.bus}
                  d={`M${l.x - half} ${l.y - half}H${l.x + half}L${l.x} ${l.y + half}Z`} />
                <rect className="sld-ring" x={l.x - half - 3} y={l.y - half - 3} width={SLD.leaf + 6} height={SLD.leaf + 6} />
                {/* seen from afar the mark is a few pixels: a ring of its own size on screen says which one is selected */}
                <Words x={l.x} y={l.y}><circle className="sld-ring sld-pin" r={9} /></Words>
                <rect className="sld-area" x={l.x - SLD.slot / 2} y={l.y - half - 2} width={SLD.slot} height={SLD.leaf + 18} />
              </g>
              {label && <Words x={l.x} y={l.y + half} lod="near"><text className="sld-text" textAnchor="middle" y={15}>{label}</text></Words>}
            </g>
          );
        })}
        {/* the editor picks a bar along its whole length: its hit line lies over the cables that leave it,
            whose own would otherwise take every click where a cable starts */}
        {pickable && layout.nodes.map((n) => (
          <line key={`h${n.bus}`} className="sld-hit" data-pick="bus" data-id={n.bus} x1={n.x} y1={n.y} x2={n.x2} y2={n.y} />
        ))}
        {tr && (
          <g className="sld-trafo" ref={trafo} data-pick="trafo">
            {pickable && <rect className="sld-area" x={tr.x - 22} y={tr.yGrid - 6} width={44} height={tr.yBar - tr.yGrid} />}
            <line className="sld-bar" x1={tr.x - 20} y1={tr.yGrid} x2={tr.x + 20} y2={tr.yGrid} />
            <line className="sld-wire" x1={tr.x} y1={tr.yGrid} x2={tr.x} y2={tr.yHv - 12} />
            <circle className="sld-winding" cx={tr.x} cy={tr.yHv} r={12} />
            <circle className="sld-winding" cx={tr.x} cy={tr.yLv} r={12} />
            <line className="sld-wire" x1={tr.x} y1={tr.yLv + 12} x2={tr.x} y2={tr.yBar} />
            {substation?.trafo_type && (
              <Words x={tr.x + 14} y={(tr.yHv + tr.yLv) / 2}><text className="sld-tag" x={6} y={4}>{substation.trafo_type}</text></Words>
            )}
          </g>
        )}
      </>
    );
  }, [layout, cables, houses, substation, busNote, pickable, t, f, half]);

  const lost = layout.unreached.lines.length;
  return (
    <div className={`map sld${cooperative ? " is-cooperative" : ""}${pickable ? " is-editable" : ""}`} ref={box} role="application" aria-label={ariaLabel} tabIndex={0} onKeyDown={onKeyDown}>
      <svg className="sld-svg" ref={svg} data-lod="far" aria-hidden="true">
        <g ref={world}>{drawing}</g>
      </svg>
      <div className="sld-tools" role="group" aria-label={t("sld.tools")}>
        <button type="button" className="icon-btn" aria-label={t("sld.zoomIn")} title={t("sld.zoomIn")} onClick={() => zoomAt(STEP)}><Icon name="plus" size={17} /></button>
        <button type="button" className="icon-btn" aria-label={t("sld.zoomOut")} title={t("sld.zoomOut")} onClick={() => zoomAt(1 / STEP)}><Icon name="minus" size={17} /></button>
        <button type="button" className="icon-btn" aria-label={t("sld.fit")} title={t("sld.fit")} onClick={fit}><Icon name="expand" size={17} /></button>
      </div>
      {children}
      {lost > 0 && <p className="map-notice" role="status">{t("sld.unreached", { n: lost })}</p>}
      {gestureHelp && <p className="map-notice sld-hint" ref={hint} hidden>{gestureHelp}</p>}
    </div>
  );
});

/**
 * Map or diagram: the two ways a screen draws the network, as one control on either of them; on the
 * map, beside it, the map in plan or tilted in 3D. Both choices are the person's and are kept
 * (lib/store.ts, `netView` and `mapTilt`); View > Network as… and Map angle, and the key V, do the same.
 */
export function NetSwitch() {
  const t = useT();
  const view = useStore((s) => s.netView);
  const set = useStore((s) => s.setNetView);
  const tilt = useStore((s) => s.mapTilt);
  const setTilt = useStore((s) => s.setMapTilt);
  return (
    <div className="net-switches">
      {view === "map" && (
        <div className="seg small net-switch" role="group" aria-label={t("net.tilt")}>
          {(["plan", "tilt"] as MapTilt[]).map((v) => (
            <button key={v} type="button" aria-pressed={tilt === v} onClick={() => setTilt(v)}>{t(`net.tilt.${v}`)}</button>
          ))}
        </div>
      )}
      <div className="seg small net-switch" role="group" aria-label={t("net.view")}>
        {(["map", "diagram"] as NetView[]).map((v) => (
          <button key={v} type="button" aria-pressed={view === v} onClick={() => set(v)}>{t(`net.view.${v}`)}</button>
        ))}
      </div>
    </div>
  );
}
