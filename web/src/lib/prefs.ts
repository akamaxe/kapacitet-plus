/**
 * A choice of the user's that outlasts the visit: whether a panel is folded, say. Kept in
 * localStorage under its own key; where the browser refuses storage (a private window) the choice
 * holds for the page and is forgotten with it.
 */
import { useCallback, useState } from "react";

export function readPref(key: string, fallback: string): string {
  try {
    return localStorage.getItem(key) ?? fallback;
  } catch {
    return fallback;
  }
}

export function usePref(key: string, fallback: string): [string, (value: string) => void] {
  const [value, setValue] = useState(() => readPref(key, fallback));
  const set = useCallback((next: string) => {
    setValue(next);
    try {
      localStorage.setItem(key, next);
    } catch {
      /* private mode: the page keeps it */
    }
  }, [key]);
  return [value, set];
}
