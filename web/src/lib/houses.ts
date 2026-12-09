/**
 * A house's connection as the screens show it. Where the envelopes are on: by the envelope
 * deployment of the showcase, firm, on an envelope, or no solar. Where they are off: by the hourly
 * study's deployment (GET /hourly, src/kapacitet/engine/hourly.py), firm by the static study, added
 * by the hourly study, or no solar. The map, the tree, the search and the panels all read it here.
 */
import { useEffect, useRef } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useApi } from "./api";
import { useEnvelopeView, useFeaturesKnown } from "./features";

/**
 * "static_only": the static method admits the house and some hour of the record does not carry it,
 * which a static method less strict than the record gives (a solar factor below 1).
 */
export type HouseStatus = "firm" | "nonfirm" | "static" | "hourly" | "static_only" | "existing" | "none";

/** What a /network house says of itself, as far as its status goes. */
export interface HouseProps {
  pv_status?: string | null;
  hourly_status?: string | null;
}

/** The status a house shows on this installation. Pure. */
export function houseStatus(p: HouseProps, envelopes: boolean): HouseStatus {
  if (envelopes) return p.pv_status === "firm" || p.pv_status === "nonfirm" ? p.pv_status : "none";
  return p.hourly_status === "static" || p.hourly_status === "hourly" || p.hourly_status === "static_only"
    ? p.hourly_status : "none";
}

/** The colour tokens a status is painted with (lib/colors.ts): one meaning per colour on every screen. */
export interface StatusColors {
  dynamic: string;
  goodFill: string;
  warningFill: string;
  neutralSeries: string;
  houseNone: string;
}

/**
 * The colour of a house's status, the same on the capacity map, the request map and the tree:
 * grey is what the static study connects, green what the hourly study adds (or, with the envelopes,
 * a firm connection), amber a connection with a condition, and a light grey no solar.
 */
export function statusColor(tk: StatusColors, status: string | undefined): string {
  switch (status) {
    case "firm": return tk.dynamic;
    case "hourly": return tk.goodFill;
    case "static":
    case "existing": return tk.neutralSeries;
    case "nonfirm":
    case "static_only": return tk.warningFill;
    default: return tk.houseNone;
  }
}

/**
 * The status of each house in the grid situation a request meets. Where the envelopes are on: firm
 * or on an envelope, as the situation and the queue have them. Where they are off: connected by the
 * static study (the situation's houses) or by the hourly study (the queue's approvals), in the
 * words and colours of the capacity screen; and where the situation is today's grid, the houses
 * that have solar today.
 */
export function situationStatus(cids: number[], base: { firm_cids: number[]; nonfirm_cids?: number[] } | undefined,
  queued: { cid: number; decision: string; basis?: string | null }[], envelopes: boolean, today = false): Map<number, HouseStatus> {
  const m = new Map<number, HouseStatus>();
  if (!base) return m;
  const firm = new Set<number>(base.firm_cids);
  const nonfirm = new Set<number>(base.nonfirm_cids ?? []);
  const approved = new Set<number>(queued.filter((q) => q.decision === "firm").map((q) => q.cid));
  // a firm approval is the static study's unless the queue says the hourly study gave it
  const byHourly = new Set<number>(queued.filter((q) => q.decision === "firm" && q.basis === "hourly").map((q) => q.cid));
  queued.filter((q) => q.decision === "nonfirm").forEach((q) => nonfirm.add(q.cid));
  cids.forEach((c) => {
    if (envelopes) m.set(c, firm.has(c) || approved.has(c) ? "firm" : nonfirm.has(c) ? "nonfirm" : "none");
    // `today`: the situation is the grid as the equipment records have it, so its houses are the
    // ones with solar today, not the ones a static study would connect
    else m.set(c, firm.has(c) ? (today ? "existing" : "static") : byHourly.has(c) ? "hourly" : approved.has(c) ? "static" : "none");
  });
  return m;
}

/**
 * The hourly study's deployment, asked where the envelopes are off. The server computes it the first
 * time (seconds), and once it is there /network is asked again, so each house carries its place.
 */
export function useHourly() {
  const known = useFeaturesKnown();
  const envelopes = useEnvelopeView();
  const q = useApi<any>(known && !envelopes ? "/hourly" : null);
  const client = useQueryClient();
  const asked = useRef(false);
  useEffect(() => {
    if (!q.data || asked.current) return;
    asked.current = true;
    const net = client.getQueryData<any>(["/network"]);
    const lacks = (net?.features ?? []).some((f: any) => f?.properties?.layer === "house" && f.properties.hourly_status == null);
    if (lacks) void client.invalidateQueries({ queryKey: ["/network"] });
  }, [q.data, client]);
  return q;
}
