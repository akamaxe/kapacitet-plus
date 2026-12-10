"""The Swedish of Kapacitet+ in one sheet, for a native speaker to read.

No native speaker has read the product's Swedish (language.NOT_REVIEWED_SV, docs/glossary.md), and a
DSO reads it first: the report it files, the applicant's portal, the documents it sends, the screens,
the manual. This writes every Swedish text of those in one table, each beside the English it renders
and where it lives, with two empty columns for the reviewer:

    python tools/sv_review.py [--out sv-review.csv] [--dialect sv-excel|rfc4180]

Rows come in the order a DSO meets the texts: the report (report/words.py), the applicant's portal
(`apply.*` in web/src/lib/i18n/sv.ts), the documents sent out (the Swedish templates of a study and of
the method dossier, by paragraph), the published map (embed.js), the evidence notes (seals and
metrics), the screens (the rest of sv.ts), the manual (docs/manual_sv.md, by paragraph) and the
assumptions' labels (config/assumptions.toml). Placeholders such as {n} stay as they are: the tests
refuse a translation whose placeholders differ from the English. Nothing is changed here; the
corrections come back as this sheet and are applied to the sources by hand.

The default dialect is Swedish Excel's (semicolons, a byte order mark), so the file opens in Excel as
it is.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COLUMNS = ["n", "source", "key", "context", "english", "swedish", "corrected", "comment"]
ORDER = ["report", "portal", "document", "map", "evidence", "screen", "manual", "assumption"]
_ENTRY = re.compile(r'^  "([^"]+)": "((?:[^"\\]|\\.)*)",\s*(//.*)?$')
_JS_PAIR = re.compile(r'(\w+):\s*"((?:[^"\\]|\\.)*)"')


def _dictionary(lang: str) -> dict[str, str]:
    """The interface's dictionary of `lang`: one `"key": "text",` per line (web/src/lib/i18n)."""
    out = {}
    for line in (ROOT / "web" / "src" / "lib" / "i18n" / f"{lang}.ts").read_text(encoding="utf-8").splitlines():
        m = _ENTRY.match(line)
        if m:
            out[m.group(1)] = json.loads('"' + m.group(2) + '"')
    return out


def _paragraphs(path: Path) -> list[tuple[str, str]]:
    """(the heading above, the paragraph) for each paragraph of a Markdown text; code blocks, tables'
    rules and lines without letters are left out."""
    out, heading, block, fence = [], "", [], False

    def flush():
        text = " ".join(x.strip() for x in block).strip()
        if text and re.search(r"[A-Za-zÅÄÖåäö]", text) and not re.fullmatch(r"[|\-: ]+", text):
            out.append((heading, text))
        block.clear()

    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip().startswith("```"):
            flush()
            fence = not fence
            continue
        if fence:
            continue
        if line.startswith("#"):
            flush()
            heading = line.lstrip("#").strip()
            out.append((heading, heading))
            continue
        if not line.strip():
            flush()
            continue
        block.append(line)
    flush()
    return out


def _js_block(text: str, lang: str) -> dict[str, str]:
    """The `lang: { … }` block of the published map's texts (embed.js)."""
    start = text.find(f"{lang}: {{")
    if start < 0:
        return {}
    depth, i = 0, text.index("{", start)
    for j in range(i, len(text)):
        depth += {"{": 1, "}": -1}.get(text[j], 0)
        if depth == 0:
            return {k: json.loads('"' + v + '"') for k, v in _JS_PAIR.findall(text[i:j])}
    return {}


def rows() -> list[dict]:
    sys.path.insert(0, str(ROOT / "src"))
    from kapacitet import metrics, seals
    from kapacitet.report.words import W

    out: list[dict] = []

    def add(source: str, key: str, english: str, swedish: str, context: str = "") -> None:
        if swedish and swedish.strip():
            out.append({"source": source, "key": key, "context": context, "english": english, "swedish": swedish})

    for key, pair in W.items():
        add("report", key, pair.get("en", ""), pair.get("sv", ""))
    en, sv = _dictionary("en"), _dictionary("sv")
    for key, text in sv.items():
        add("portal" if key.startswith("apply.") else "screen", key, en.get(key, ""), text)
    templates = sorted((ROOT / "src" / "kapacitet" / "study" / "templates").rglob("*.md")) + \
        sorted((ROOT / "src" / "kapacitet" / "templates").glob("*.sv.md"))
    for path in templates:
        if not (path.name.endswith(("_sv.md", ".sv.md")) or path.parent.name.endswith("_sv")):
            continue
        rel = path.relative_to(ROOT).as_posix()
        for k, (heading, text) in enumerate(_paragraphs(path), start=1):
            add("document", f"{rel} §{k}", "", text, context=heading if heading != text else "")
    embed = (ROOT / "src" / "kapacitet" / "study" / "templates" / "embed" / "embed.js").read_text(encoding="utf-8")
    js_en, js_sv = _js_block(embed, "en"), _js_block(embed, "sv")
    for key, text in js_sv.items():
        add("map", f"embed.js:{key}", js_en.get(key, ""), text)
    add("evidence", "seals.HOW_TO_VERIFY", seals.HOW_TO_VERIFY["en"], seals.HOW_TO_VERIFY["sv"])
    def nested(prefix: str, sv_part, en_part) -> None:
        """A dictionary of texts with dictionaries inside, flattened to dotted keys."""
        if isinstance(sv_part, dict):
            for k, v in sv_part.items():
                nested(f"{prefix}.{k}", v, en_part.get(k, "") if isinstance(en_part, dict) else "")
        elif isinstance(sv_part, str):
            add("evidence", prefix, en_part if isinstance(en_part, str) else "", sv_part)

    nested("metrics.WORDS", metrics.WORDS["sv"], metrics.WORDS["en"])
    manual = ROOT / "docs" / "manual_sv.md"
    for k, (heading, text) in enumerate(_paragraphs(manual), start=1):
        add("manual", f"docs/manual_sv.md §{k}", "", text, context=heading if heading != text else "")
    assumptions = tomllib.loads((ROOT / "config" / "assumptions.toml").read_text(encoding="utf-8"))
    for name, entry in assumptions.items():
        if isinstance(entry, dict):
            add("assumption", f"{name}.label_sv", str(entry.get("label", "")), str(entry.get("label_sv", "")))
            add("assumption", f"{name}.note_sv", str(entry.get("note", "")), str(entry.get("note_sv", "")))
    out.sort(key=lambda r: ORDER.index(r["source"]))                  # stable: each source keeps its order
    for n, r in enumerate(out, start=1):
        r.update(n=n, corrected="", comment="")
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", default="sv-review.csv", help="the sheet to write (default: sv-review.csv)")
    parser.add_argument("--dialect", default="sv-excel", choices=["sv-excel", "rfc4180"])
    args = parser.parse_args(argv)
    sys.path.insert(0, str(ROOT / "src"))
    from kapacitet.study.csvio import render

    table = rows()
    Path(args.out).write_bytes(render(table, COLUMNS, args.dialect))
    words = {s: 0 for s in ORDER}
    count = {s: 0 for s in ORDER}
    for r in table:
        words[r["source"]] += len(re.findall(r"\w+", r["swedish"]))
        count[r["source"]] += 1
    print(f"{len(table)} Swedish texts in {args.out}, {sum(words.values())} words:")
    for s in ORDER:
        print(f"  {s:<10} {count[s]:>5} texts {words[s]:>7} words")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
