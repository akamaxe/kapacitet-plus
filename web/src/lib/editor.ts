/**
 * The network editor's session (screens/NetworkEditor.tsx): the network being drawn, what is picked on
 * it, and the networks before and after it, for undo and redo. Kept outside the screen so that leaving
 * the editor for another screen and coming back finds the drawing as it was; a reload of the page starts
 * again from the project's own network. Nothing is saved from here: saving hands the network to the
 * new-project steps (lib/store.ts, `NetworkDraft`).
 *
 * There are two things to draw on, and neither loses the other: the open project's network (File >
 * Edit network…) and one drawn from nothing but its transformer (File > Draw a new network…). The one
 * not in hand is put aside under its key and taken up again when it is asked for.
 */
import { create } from "zustand";
import type { Net, Pick } from "./netedit";

const KEPT = 100;      // the changes undo goes back through

/** The key of a network drawn from nothing; a project's drawing goes under the project's id. */
export const NEW = "new";

interface Drawing { from: string; synthetic: boolean; net: Net; past: Net[]; future: Net[] }

interface EditorState {
  /** what the editor is asked to show: the open project's network, or a new one */
  target: "project" | "new";
  /** which network the drawing in hand started from: a project's id, or `NEW` */
  key: string | null;
  /** that project's name, and whether it was a made-up network (its origin, carried to the new one) */
  from: string;
  synthetic: boolean;
  net: Net | null;
  past: Net[];
  future: Net[];
  pick: Pick | null;
  /** the drawings put aside, by key */
  aside: Record<string, Drawing>;
  setTarget: (target: "project" | "new") => void;
  /** take up the drawing kept under `key`; false where there is none (the screen then opens one) */
  resume: (key: string) => boolean;
  /** a drawing begins: the network it starts from */
  open: (key: string, from: string, synthetic: boolean, net: Net) => void;
  /** a change: the network after it, and what is picked now */
  commit: (net: Net, pick?: Pick | null) => void;
  undo: () => void;
  redo: () => void;
  setPick: (pick: Pick | null) => void;
}

/** The drawing in hand, put aside under its key. */
function kept(s: EditorState): Record<string, Drawing> {
  if (!s.key || !s.net) return s.aside;
  return { ...s.aside, [s.key]: { from: s.from, synthetic: s.synthetic, net: s.net, past: s.past, future: s.future } };
}

export const useEditor = create<EditorState>((set, get) => ({
  target: "project",
  key: null,
  from: "",
  synthetic: false,
  net: null,
  past: [],
  future: [],
  pick: null,
  aside: {},
  setTarget: (target) => set({ target }),
  resume: (key) => {
    const s = get();
    if (s.key === key && s.net) return true;
    const aside = kept(s);
    const back = aside[key];
    if (!back) {
      set({ aside, key: null, net: null, past: [], future: [], pick: null });
      return false;
    }
    const { [key]: _taken, ...rest } = aside;
    set({ aside: rest, key, ...back, pick: null });
    return true;
  },
  open: (key, from, synthetic, net) => set((s) => ({ aside: s.key === key ? s.aside : kept(s), key, from, synthetic, net, past: [], future: [], pick: null })),
  commit: (net, pick) => set((s) => ({
    net,
    past: s.net ? [...s.past, s.net].slice(-KEPT) : s.past,
    future: [],
    ...(pick !== undefined ? { pick } : {}),
  })),
  // what was picked may not be there in the network gone back to: nothing is picked after either
  undo: () => set((s) => (s.past.length && s.net ? { net: s.past[s.past.length - 1], past: s.past.slice(0, -1), future: [s.net, ...s.future], pick: null } : s)),
  redo: () => set((s) => (s.future.length && s.net ? { net: s.future[0], future: s.future.slice(1), past: [...s.past, s.net], pick: null } : s)),
  setPick: (pick) => set({ pick }),
}));
