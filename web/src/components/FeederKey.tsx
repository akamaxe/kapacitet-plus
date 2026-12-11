import { useT } from "../lib/i18n";
import { feederSlot, feederVar } from "../lib/netstyle";

/** The feeders a network has (numbered from 0, as the network numbers them), from its cables. */
export function feedersOf(features: any[] | undefined): number[] {
  const seen = new Set<number>();
  for (const ft of features ?? []) {
    const p = ft?.properties;
    if (p?.layer === "cable" && feederSlot(p.feeder) !== null) seen.add(Number(p.feeder));
  }
  return [...seen].sort((a, b) => a - b);
}

/**
 * The feeders' colours as a key: each feeder's tag beside a short stroke of its cables' colour, so the
 * colour is never read alone (from the ninth feeder the palette repeats; lib/netstyle.ts). `note`
 * adds the sentence that says so, where the key has room for words.
 */
export function FeederKey({ feeders, note = false }: { feeders: number[]; note?: boolean }) {
  const t = useT();
  if (!feeders.length) return null;
  return (
    <span className="feeder-key">
      <span className="feeder-key-label">{t("net.feeders")}</span>
      {feeders.map((f) => (
        <span key={f} className="feeder-key-item">
          <i className="feeder-swatch" aria-hidden="true" style={{ ["--feeder-c" as string]: feederVar(f) }} />
          {t("sld.feederTag", { n: f + 1 })}
        </span>
      ))}
      {note && <span className="caption-muted feeder-key-note">{t("net.feeders.note")}</span>}
    </span>
  );
}
