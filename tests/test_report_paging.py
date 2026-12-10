"""How the report's pages come out, read back from the PDF: a study's run of 200 stations (criterion 4
of section 5.8 of the review of 8-12-2026), whose station table runs over pages with its header at the
top of each, and no station lost or doubled; and the foot of every page, whole and on one line.

The pages are read back with pdftotext (poppler) where it is installed; elsewhere the tests are skipped.
"""
from __future__ import annotations

import re
import shutil
import subprocess

import pandas as pd
import pytest

from kapacitet.report import build, pdf

pytestmark = pytest.mark.skipif(not pdf.available(), reason="ReportLab is not installed (the report extra)")

PDFTOTEXT = shutil.which("pdftotext")
STATIONS = 200


def _study(tmp_path):
    from kapacitet.study import init_study

    study = init_study(tmp_path / "study200", "Exempelnätet")
    limits = ["transformer", "line", "voltage", None]
    validation = ["validated", "not_validated", "outside", None]
    rows = [{"station_id": f"s{k + 1:03d}", "name": f"Nätstation {k + 1:03d} Exempelvägen {k % 40 + 1}",
             "customers": 10 + (k * 7) % 90, "published_generation_kw": 50 + (k * 37) % 500,
             "published_consumption_kw": 30 + (k * 23) % 300, "generation_limit": limits[k % 4],
             "validation_status": validation[k % 4]} for k in range(STATIONS)]
    folder = study.runs / "2026Q4"
    folder.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_parquet(folder / "stations.parquet", index=False)
    return study


def _pages(path) -> list[str]:
    """The text of each page: pdftotext ends every page with a form feed."""
    text = subprocess.run([PDFTOTEXT, "-enc", "UTF-8", "-raw", str(path), "-"], capture_output=True, encoding="utf-8",
                          timeout=60, check=True).stdout
    return text.split("\f")[:-1]


@pytest.mark.skipif(not PDFTOTEXT, reason="pdftotext (poppler) is not installed")
@pytest.mark.parametrize("lang,header", [("sv", "Nätstation Kunder"), ("en", "Substation Customers")])
def test_two_hundred_stations_run_over_pages_each_with_the_tables_header(tmp_path, lang, header):
    path = tmp_path / f"run_{lang}.pdf"
    path.write_bytes(build.study_pdf(_study(tmp_path), "2026Q4", lang))
    pages = _pages(path)
    seen: list[str] = []
    holding = 0
    for number, text in enumerate(pages, start=1):
        names = re.findall(r"Nätstation (\d{3}) Exempelvägen", text)
        if names:
            holding += 1
            assert text.count(header) == 1, (number, text[:300])       # the header, once, on every page of the table
        seen += names
    assert seen == [f"{k + 1:03d}" for k in range(STATIONS)]                # each station once, in order
    assert holding >= 3 and len(pages) > holding                             # over pages, then the method and signature


@pytest.mark.skipif(not PDFTOTEXT, reason="pdftotext (poppler) is not installed")
def test_the_foot_takes_the_short_note_whole_where_the_whole_note_does_not_fit(tmp_path):
    """A note too long for the foot's one line gives way to its short form, whole, never to a sentence cut
    with an ellipsis (each sentence of the long note is in the body in full)."""
    from kapacitet.language import NOT_REVIEWED_SV
    from kapacitet.report import model

    def foot(note: str, short: str) -> str:
        rep = model.Report(lang="sv", name="Exempel", number="KAP-20261210-00000000", kicker="KAPACITETSSTUDIE",
                           kind="Rapport", subtitle="", status="UTKAST, inte signerad", computed="2026-12-10 12:00 UTC",
                           computed_epoch=1797336000, method="1.4.0", version="0.1.0", fingerprint="0" * 64,
                           footer="KAP-20261210-00000000", note=note, note_short=short,
                           blocks=[model.P("Ett stycke.")])
        path = tmp_path / "foot.pdf"
        path.write_bytes(pdf.render(rep))
        return [line.strip() for line in _pages(path)[0].splitlines() if line.startswith("UTKAST")][-1]

    long_note = "Kabelnätets data och hushållens last är syntetiska i det här projektet. " + NOT_REVIEWED_SV
    short = "Syntetiskt nät och syntetisk last · Svenskan är inte granskad av någon med svenska som modersmål"
    assert foot(long_note, short) == f"UTKAST, inte signerad · {short}"
    assert foot(NOT_REVIEWED_SV, "kort") == f"UTKAST, inte signerad · {NOT_REVIEWED_SV}"       # the whole one where it fits
