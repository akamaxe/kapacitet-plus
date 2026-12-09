/**
 * A screen's own sections, stuck to the top of its scroller (DESIGN.md).
 *
 * Two long screens were a stack of identical cards with no way to tell where you were in
 * them or to get back to a part you had seen. This is the console's answer: the sections
 * on the left, the basis of the screen's figures on the right.
 *
 * The buttons are buttons, not links: `#capacity` in the address bar is a screen name to
 * this application's router, so an anchor would navigate away from the screen it belongs to.
 */
import { useEffect, useRef, useState, type ReactNode } from "react";
import { useT } from "../lib/i18n";

export interface Section {
  id: string;
  label: string;
  /** what this section's figures rest on, when that is not the screen's own basis */
  basis?: ReactNode;
}

export function SectionBar({ sections, basis }: { sections: Section[]; basis?: ReactNode }) {
  const t = useT();
  const bar = useRef<HTMLDivElement>(null);
  // nothing is current until a section reaches the line under the bar: at the top of the
  // screen the reader is looking at its answer, which is not one of the sections
  const [here, setHere] = useState<string | undefined>(undefined);
  // the section the reader asked for by its button. A section near the end of a page cannot reach
  // the reading line, so the line alone marked the one before it: pressing "Verification" lit
  // "Consumption" (finding U4 of the review of 8-12-2026). The pressed one stays current while it
  // is on screen and until the reader scrolls by hand.
  const asked = useRef<string | undefined>(undefined);

  // The array is rebuilt on every render, so the effect keys off the ids themselves —
  // otherwise it would tear the scroll listener down and set it up again each time.
  const ids = sections.map((s) => s.id).join(" ");
  useEffect(() => {
    const page = bar.current?.closest<HTMLElement>(".page");
    if (!page) return;
    const names = ids.split(" ");
    let raf = 0;
    const read = () => {
      raf = 0;
      // a third of the way down the scroller, and never above the sticky bar: the section
      // crossing it is the one being read (a line right under the bar lagged a screen behind)
      const line = page.getBoundingClientRect().top + Math.max((bar.current?.offsetHeight ?? 0) + 12, page.clientHeight / 3);
      let cur: string | undefined;
      for (const id of names) {
        const el = document.getElementById(id);
        if (el && el.getBoundingClientRect().top <= line) cur = id;
      }
      // the last section is often too short to ever reach that line
      if (page.scrollTop + page.clientHeight >= page.scrollHeight - 4) cur = names[names.length - 1];
      if (asked.current) {
        const el = document.getElementById(asked.current);
        const box = page.getBoundingClientRect();
        const top = el?.getBoundingClientRect().top;
        if (el && top !== undefined && top < box.bottom && el.getBoundingClientRect().bottom > box.top) cur = asked.current;
        else asked.current = undefined;
      }
      setHere(cur);
    };
    const onScroll = () => {
      if (!raf) raf = requestAnimationFrame(read);
    };
    // the reader's own wheel, finger or key takes the bar back to following the page
    const byHand = () => {
      asked.current = undefined;
    };
    const hand = ["wheel", "touchstart", "keydown"] as const;
    page.addEventListener("scroll", onScroll, { passive: true });
    for (const ev of hand) page.addEventListener(ev, byHand, { passive: true });
    read();
    return () => {
      page.removeEventListener("scroll", onScroll);
      for (const ev of hand) page.removeEventListener(ev, byHand);
      cancelAnimationFrame(raf);
    };
  }, [ids]);

  const go = (id: string) => {
    const el = document.getElementById(id);
    const page = bar.current?.closest<HTMLElement>(".page");
    if (!el || !page) return;
    const still = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    asked.current = id;
    setHere(id);
    // scrollIntoView moves every scrollable ancestor, the window included, which lifts
    // the whole frame off the top of the screen. Only this screen's scroller should move.
    const top = page.scrollTop + el.getBoundingClientRect().top - page.getBoundingClientRect().top
      - (bar.current?.offsetHeight ?? 0);
    page.scrollTo({ top: Math.max(0, top), behavior: still ? "auto" : "smooth" });
  };

  const shown = sections.find((s) => s.id === here)?.basis ?? basis;
  return (
    <div className="screen-bar" ref={bar}>
      <nav className="screen-sections" aria-label={t("shell.sections")}>
        {sections.map((s) => (
          <button key={s.id} onClick={() => go(s.id)} aria-current={here === s.id ? "true" : undefined}>
            {s.label}
          </button>
        ))}
      </nav>
      {shown ? <div className="screen-basis">{shown}</div> : null}
    </div>
  );
}
