"""The report a DSO files: a project's capacity, as PDF or DOCX, and a study's run as DOCX.

A project's report is one document model (report/model.py), built from the files the engine wrote
and drawn twice: as PDF with ReportLab (report/pdf.py, the optional `report` extra), with its
figures, and as DOCX with the standard library (report/docx.py), which carries the same headings,
paragraphs and tables. Nothing is computed here. Every computation of a project's capacity keeps
its report beside its results (`archive`): results/reports/<number>/, so a later computation does
not take the report of an earlier one with it.

A run's report states each station's published figures, its validation, and who signed the run.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from ..language import NOT_REVIEWED_SV
from . import model
from .docx import Document
from .words import code, t as words

log = logging.getLogger(__name__)


def sv(x, decimals: int = 0) -> str:
    """A number as Swedish text (study/publish.sv): a decimal comma, trailing zeros dropped."""
    from ..study.publish import sv as publish_sv

    return publish_sv(x, decimals)


def _read(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    except (OSError, ValueError):
        return {}


# ------------------------------------------------------------------------------ a project

def project_report(data_dir: Path | None = None, lang: str = "sv") -> Document:
    """The report of the project whose data folder is `data_dir` (the one in use by default), as a
    DOCX document: the model's headings, paragraphs and tables. A figure leaves its caption, as the
    tables beside it hold its numbers; the PDF draws it."""
    rep = model.project(data_dir, lang)
    doc = Document(rep.title, header=f"Kapacitet+ · {rep.name} · {rep.number} · {rep.computed}",
                   footer=" · ".join(x for x in (rep.footer, rep.status, rep.note) if x),
                   language="sv-SE" if lang == "sv" else "en-GB")
    doc.paragraph(rep.subtitle, italic=True)
    for b in rep.blocks:
        if isinstance(b, model.H):
            doc.heading(b.text, 1 if b.level <= 2 else 2)
        elif isinstance(b, model.P):
            doc.paragraph(b.text, italic=b.style == "note", bold=b.style == "warn")
        elif isinstance(b, model.T):
            doc.table(b.head, b.rows)
        elif isinstance(b, model.K):
            doc.table([words(lang, "t.measure"), words(lang, "t.value"), ""],
                      [[k.label, f"{k.value} {k.unit}".strip(), k.note] for k in b.figures])
        elif isinstance(b, model.F) and b.caption:
            doc.paragraph(b.caption, italic=True)
        elif isinstance(b, model.S):
            doc.table(b.roles, [[b.line] * len(b.roles)])
    return doc


def project_pdf(data_dir: Path | None = None, lang: str = "sv") -> bytes:
    """The same report as a PDF file (needs the `report` extra; pdf.ReportLabMissing without it)."""
    from . import pdf

    return pdf.render(model.project(data_dir, lang))


def archive(data_dir: Path | None = None, languages: tuple[str, ...] = ("sv", "en")) -> Path | None:
    """Keep the report of the computation now in `data_dir` beside its results:
    results/reports/<number>/kapacitetsrapport_<lang>.pdf, and what it was computed from
    (report.json: the number, the fingerprint, the method and the key figures). The number holds the
    computation's date and the fingerprint of its inputs, so a new computation writes a new folder
    and the earlier report stays. Returns the folder, or None where there is nothing to report yet or
    ReportLab is not installed (said in the log, never an error of the computation)."""
    from .. import paths
    from ..atomic import write_bytes_atomic, write_json_atomic
    from . import pdf

    root = Path(data_dir or paths.DATA)
    if not (root / "processed" / "results" / "hosting_summary.json").is_file():
        return None
    if not pdf.available():
        log.info("no report archived: %s", pdf.INSTALL)
        return None
    first = model.project(root, languages[0])
    folder = root / "processed" / "results" / "reports" / first.number
    folder.mkdir(parents=True, exist_ok=True)
    for lang in languages:
        rep = first if lang == languages[0] else model.project(root, lang)
        write_bytes_atomic(folder / f"kapacitetsrapport_{lang}.pdf", pdf.render(rep))
    figures = next((b.figures for b in first.blocks if isinstance(b, model.K)), [])
    write_json_atomic(folder / "report.json", {
        "number": first.number, "name": first.name, "computed": first.computed, "method": first.method,
        "version": first.version, "fingerprint": first.fingerprint, "status": "draft",
        "languages": list(languages), "settings": model.settings_of(root), "headline": model.headline(root),
        "figures": [{"label": k.label, "value": k.value, "unit": k.unit} for k in figures]}, indent=1)
    log.info("report %s written to %s", first.number, folder)
    return folder


def archived(data_dir: Path | None = None) -> list[dict]:
    """The reports kept in a data folder, newest first: each report.json with its folder's name."""
    from .. import paths

    base = Path(data_dir or paths.DATA) / "processed" / "results" / "reports"
    out = []
    for folder in base.glob("KAP-*") if base.is_dir() else []:
        doc = _read(folder / "report.json")
        if doc:
            out.append({**doc, "folder": folder.name,
                        "files": sorted(p.name for p in folder.glob("kapacitetsrapport_*.pdf"))})
    # by when each was computed: a number sorts by its day, and two of one day by nothing that means anything
    return sorted(out, key=lambda d: (str(d.get("computed") or ""), d["folder"]), reverse=True)


# ------------------------------------------------------------------------------ a study's run

def study_report(study, run: str, lang: str = "sv") -> Document:
    """The report of a study's run: each station's published figures, the run's signature. The
    limits and the validation are said in words, never as the engine's codes."""
    import pandas as pd

    from .. import __version__
    from ..study.config import METHOD_VERSION

    folder = study.runs / run
    stations = folder / "stations.parquet"
    if not stations.is_file():
        from ..study import StudyError

        raise StudyError("not_collected", quarter=run, path=str(study.root))
    rows = pd.read_parquet(stations).to_dict("records")
    signoff = _read(folder / "signoff.json")
    manifest = _read(folder / "publication" / "manifest.json")
    name = study.config.dso.name or study.id
    doc = Document(f"Kapacitetsstudie {run} – {name}", header=f"Kapacitet+ · {name} · körning {run}",
                   footer=f"Metod {study.config.dso.method_version} · Kapacitet+ {__version__} · {NOT_REVIEWED_SV}")
    doc.heading("Nätstationer")
    doc.paragraph(f"{sv(len(rows))} nätstationer, {sv(sum(int(r.get('customers') or 0) for r in rows))} kunder.")
    doc.table(["Nätstation", "Kunder", "Produktion (kW)", "Förbrukning (kW)", "Begränsar", "Validering"], [
        [r.get("name") or r["station_id"], sv(r.get("customers")), sv(r.get("published_generation_kw")),
         sv(r.get("published_consumption_kw")), code("sv", "limit", r.get("generation_limit")),
         code("sv", "val", r.get("validation_status"))]
        for r in rows])
    doc.heading("Metod")
    doc.paragraph(f"Metodversion {study.config.dso.method_version} (programmet räknar med {METHOD_VERSION}); "
                  f"percentil {sv(study.config.method.percentile)}; banden på mellanspänningssidan "
                  f"{sv(study.config.mv.band_low_pu, 2)}–{sv(study.config.mv.band_high_pu, 2)} pu.")
    doc.heading("Signatur")
    if signoff:
        doc.paragraph(f"Signerad av {signoff.get('by', '–')} {str(signoff.get('signed_at', ''))[:19].replace('T', ' ')}; "
                      f"förseglad som {((signoff.get('seal') or {}).get('id')) or '–'} i studiens beviskedja.")
    else:
        doc.paragraph("Körningen är inte signerad.")
    status = {"draft": "utkast", "signed": "signerad", "published": "publicerad"}.get(str(manifest.get("status")), None)
    doc.paragraph(f"Publiceringen: {status or 'inte publicerad'}.")
    doc.paragraph(NOT_REVIEWED_SV, italic=True)
    return doc
