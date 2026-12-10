"""tools/sv_review.py: the product's Swedish in one sheet for a native speaker (the review
language.NOT_REVIEWED_SV says is missing). Every Swedish text of the interface and of the report is a
row beside its English, the documents and the manual by paragraph, and the sheet opens in Excel."""
from __future__ import annotations

import csv
import importlib.util
import io
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "sv_review.py"


def _load():
    spec = importlib.util.spec_from_file_location("sv_review", TOOL)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["sv_review"] = mod
    spec.loader.exec_module(mod)
    return mod


def _dictionary(lang: str) -> dict[str, str]:
    entry = re.compile(r'^  "([^"]+)": "((?:[^"\\]|\\.)*)",\s*(//.*)?$')
    out = {}
    for line in (ROOT / "web" / "src" / "lib" / "i18n" / f"{lang}.ts").read_text(encoding="utf-8").splitlines():
        m = entry.match(line)
        if m:
            out[m.group(1)] = json.loads('"' + m.group(2) + '"')
    return out


def test_every_swedish_text_of_the_interface_and_the_report_is_a_row_beside_its_english():
    from kapacitet.report.words import W

    m = _load()
    rows = m.rows()
    by_key = {(r["source"], r["key"]): r for r in rows}
    sv, en = _dictionary("sv"), _dictionary("en")
    interface = [r for r in rows if r["source"] in ("portal", "screen")]
    assert sorted(r["key"] for r in interface) == sorted(sv)                 # each key once
    assert all(r["english"] == en[r["key"]] and r["swedish"] == sv[r["key"]] for r in interface)
    assert all(by_key[("portal", k)] for k in sv if k.startswith("apply."))
    assert all(by_key[("report", k)]["swedish"] == p["sv"] for k, p in W.items() if p.get("sv"))
    manual = [r for r in rows if r["source"] == "manual"]
    assert manual and manual[0]["swedish"].startswith("Kort handbok")
    assert all(r["swedish"].strip() for r in rows)
    assert [r["n"] for r in rows] == list(range(1, len(rows) + 1))
    order = [m.ORDER.index(r["source"]) for r in rows]
    assert order == sorted(order) and rows[0]["source"] == "report"          # what a DSO files first


def test_the_sheet_opens_in_swedish_excel_with_empty_columns_for_the_reviewer(tmp_path, capsys):
    m = _load()
    out = tmp_path / "sv-review.csv"
    assert m.main(["--out", str(out)]) == 0
    raw = out.read_bytes()
    assert raw.startswith("\ufeff".encode("utf-8"))                          # Excel reads it as UTF-8
    table = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig")), delimiter=";"))
    assert list(table[0]) == m.COLUMNS
    assert all(r["corrected"] == "" and r["comment"] == "" for r in table)
    assert "Swedish texts" in capsys.readouterr().out
