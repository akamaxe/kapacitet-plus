/**
 * Where the maps' background comes from (finding U16 of the review of 8-12-2026): the installation
 * says it in /meta (`map`: OpenFreeMap by default, off, or the DSO's own style through
 * KAPACITET_MAP_TILES), and a person may turn it off for themselves (View > Map background). Until
 * /meta has answered, nothing is known, and a map waits rather than ask a tile server it may not be
 * allowed to ask.
 */
import { useApi } from "./api";
import { useStore } from "./store";

export interface MapConfig {
  basemap: "openfreemap" | "off" | "custom";
  styles: { light: string; dark: string } | null;
  attribution: string | null;
  error?: string;
}

export interface Basemap {
  /** /meta has answered (or failed): a map can be made */
  known: boolean;
  /** the styles to draw on, or null for a plain ground */
  styles: { light: string; dark: string } | null;
  /** what the installation offers, before the person's own choice */
  offered: MapConfig["basemap"];
  /** the credit of a style of the DSO's own, as plain text; OpenFreeMap's is the map's own */
  attribution: string | null;
  userOff: boolean;
}

/** The background as the installation offers it and the person wants it (pure, for the tests). */
export function resolveBasemap(config: MapConfig | undefined, known: boolean, userOff: boolean): Basemap {
  const offered = config?.basemap ?? (known ? "off" : "openfreemap");
  const styles = !known || userOff || !config?.styles ? null : config.styles;
  return { known, styles, offered, attribution: config?.attribution ?? null, userOff };
}

export function useBasemap(): Basemap {
  const meta = useApi<any>("/meta");
  const userOff = useStore((s) => s.basemapOff);
  const known = meta.data !== undefined || meta.isError;
  return resolveBasemap(meta.data?.map, known, userOff);
}
