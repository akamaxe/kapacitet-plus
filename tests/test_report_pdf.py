"""The capacity report as PDF (src/kapacitet/report/: model.py, figures.py, pdf.py, words.py; section 5
of the review of 8-12-2026).

One document model, drawn as PDF with ReportLab and written as DOCX. Without data, on the tiny grid
with its capacity computed: every figure of the report is the one in its file, the same computation
gives the same file byte for byte, the two languages hold the same texts and no code of the engine
reaches a page, a project with next to nothing still gives a report without gaps, and each
computation keeps its own report beside its results.
"""
from __future__ import annotations

import json
import re
import shutil

import pytest

from conftest import processed_at, synthetic_profiles
from kapacitet.report import build, model, pdf, words

YEARS = synthetic_profiles.YEARS
needs_reportlab = pytest.mark.skipif(not pdf.available(), reason='no ReportLab (pip install -e ".[report]")')


@pytest.fixture(scope="module")
def project(tiny_processed, tmp_path_factory):
    """A data folder of the tiny grid with what a capacity computation leaves: the capacity per
    order, the hourly deployment with the report's tables, and the computation's meta."""
    from kapacitet.engine import hourly, run

    folder = tmp_path_factory.mktemp("report") / "processed"
    shutil.copytree(tiny_processed, folder)
    with processed_at(folder, YEARS):
        _, summary = run.capacity(YEARS, 3, 3.0, workers=1, envelopes=False)
        doc, state = hourly.compute(summary)
        hourly.write(doc, state)
        run._write("meta.json", {"computed_at": "2026-12-08T21:48:29+00:00", "quick": True, "site": "Tiny",
                                 "years": list(YEARS), "parts": ["capacity"], "versions": {"numpy": "2"}})
        yield folder.parent


def _read(root, name: str) -> dict:
    return json.loads((root / "processed" / "results" / name).read_text(encoding="utf-8"))


def _texts(rep: model.Report) -> list[str]:
    """Every text of a report's blocks: paragraphs, headings, table cells, figure captions."""
    out = [rep.kicker, rep.subtitle, rep.footer, rep.status, rep.kind]
    for b in rep.blocks:
        if isinstance(b, (model.H, model.P)):
            out.append(b.text)
        elif isinstance(b, model.T):
            out += b.head + [c for row in b.rows for c in row]
        elif isinstance(b, model.K):
            out += [x for k in b.figures for x in (k.label, k.value, k.unit, k.note)]
        elif isinstance(b, model.F):
            out.append(b.caption)
        elif isinstance(b, model.S):
            out += b.roles + [b.line]
    return out


# ------------------------------------------------------------------ the words

def test_every_text_exists_in_both_languages_with_the_same_placeholders():
    for key, text in words.W.items():
        assert set(text) == set(words.LANGUAGES), key
        marks = [set(re.findall(r"\{(\w+)\}", text[lang])) for lang in words.LANGUAGES]
        assert marks[0] == marks[1], key
        assert all(text[lang].strip() for lang in words.LANGUAGES), key
    assert all(target in words.W for target in words.CODES.values())
    with pytest.raises(ValueError):
        words.t("es", "doc.kind")
    # a code there is no word for is a dash, never the code itself
    assert words.code("sv", "limit", "voltage") == "spänningen" and words.code("en", "val", "within") == "within tolerance"
    assert words.code("sv", "limit", "something_new") == "–" and words.code("sv", "val", None) == "–"


def test_numbers_are_written_as_each_language_writes_them():
    assert model.number(1234.5, 1, "sv") == build.sv(1234.5, 1)
    assert model.number(1234.5, 1, "en") == "1 234.5" and model.number(3.0, 2, "en") == "3"
    assert model.number(None, 1, "en") == "–" and model.number(float("nan"), 0, "sv") == "–"
    assert model.number(0.963, 3, "sv") == "0,963"


# ------------------------------------------------------------------ the figures are the files'

@pytest.mark.parametrize("lang", ["sv", "en"])
def test_every_figure_of_the_report_is_the_one_in_its_file(project, lang):
    rep = model.project(project, lang)
    hosting, hourly, data = _read(project, "hosting_summary.json"), _read(project, "hourly.json"), \
        _read(project, "report_data.json")
    cells = set(_texts(rep))

    def n(x, d=0):
        return model.number(x, d, lang)

    # the key figures and the table of the two studies
    figures = next(b for b in rep.blocks if isinstance(b, model.K)).figures
    for fig, key in zip(figures, ("static", "timeseries")):
        kw = hosting["measures"][key]["kw_ac"]
        assert fig.value == n(kw["median"]) and fig.unit == "kW"
        assert n(kw["median"]) in cells and f"{n(kw['p10'])}–{n(kw['p90'])}" in cells
        assert f"{n(kw['min'])}–{n(kw['max'])}" in cells
    # the verification: the whole record at both ends of the band, against the limits applied
    ver = next(b for b in rep.blocks if isinstance(b, model.T) and b.verdict is not None)
    rec = hourly["record"]
    assert ver.rows[0][1] == f"{n(rec['violation_hours'])} h" and n(rec["hours"]) in ver.rows[0][2]
    assert f"{n(rec['max_trafo_loading_pct'], 1)} %" in cells and f"{n(rec['max_voltage_pu'], 3)} pu" in cells
    assert f"{n(hourly['limits']['v_max_pu'], 2)} pu" in cells          # the limit applied, margin taken off
    assert ver.passed == [True] * len(ver.rows) and {r[3] for r in ver.rows} == {words.t(lang, "ver.pass")}
    # the feeders, the busiest hour, the most loaded sections and the highest voltages
    for f in data["feeders"]:
        assert n(f["hourly_kw_ac"]) in cells and n(f["max_voltage_pu"], 3) in cells
    busiest = data["transformer"]["busiest"]
    assert f"{n(busiest['loading_pct'], 1)} %" in cells and f"{n(busiest['pv_kw'])} kW" in cells
    assert n(data["sections"]["top"][0]["loading_pct"], 1) in cells
    assert n(data["voltages"]["top"][0]["voltage_pu"], 3) in cells
    # the criteria: the DSO's static method and the losses the capacity studies use
    from kapacitet.config import A

    assert words.t(lang, "crit.static_pv.value", v=n(hosting["static_definition"]["pv_factor"], 2)) in cells
    assert f"{n(A('pv_peak_losses_pct'), 2)} %" in cells and "–".join(n(v, 2) for v in A("mv_voltage_band_pu")) + " pu" in cells
    # its identity: the number is the computation's date and the fingerprint of its inputs
    assert rep.number == f"KAP-20261208-{rep.fingerprint[:8].upper()}" and rep.number in cells
    assert len(rep.fingerprint) == 64 and rep.fingerprint == model.fingerprint(project)
    from datetime import datetime, timezone

    assert rep.computed == "2026-12-08 21:48:29 UTC"
    assert rep.computed_epoch == int(datetime(2026, 12, 8, 21, 48, 29, tzinfo=timezone.utc).timestamp())


def test_the_figures_draw_what_the_tables_say(project):
    rep = model.project(project, "en")
    hosting, data = _read(project, "hosting_summary.json"), _read(project, "report_data.json")
    drawn = {b.kind: b.data for b in rep.blocks if isinstance(b, model.F)}
    assert {"bars", "orders", "heat", "duration", "plan"} <= set(drawn)
    assert [r["value"] for r in drawn["bars"]["rows"]] == [hosting["measures"][k]["kw_ac"]["median"]
                                                          for k in ("static", "timeseries")]
    assert sorted(o["order"] for o in drawn["orders"]["orders"]) == [r["order"] for r in hosting["per_order"]]
    assert drawn["heat"]["grid"] == data["transformer"]["loading_grid_pct"]
    assert drawn["duration"]["loading_pct"] == data["transformer"]["duration"]["loading_pct"]
    assert len(drawn["plan"]["houses"]) == hosting["customers"]
    assert {h["status"] for h in drawn["plan"]["houses"]} <= {"static", "hourly", "none"}


def test_no_code_of_the_engine_reaches_a_page(project):
    """Finding U5 of the review: the Swedish report carried an English sentence and codes such as
    "voltage" and "not_validated"."""
    codes = set(words.CODES) | {"draft", "ok", "baseline_violates", "team-assumption", "sourced"}
    spelled = {c for c in codes if "_" in c or "-" in c}       # codes no sentence holds by chance
    for lang in words.LANGUAGES:
        for text in _texts(model.project(project, lang)):
            assert text.strip() not in codes, (lang, text)
            assert not [c for c in spelled if c in text], (lang, text)
    sv = " ".join(_texts(model.project(project, "sv")))
    assert "Consumption is limited" not in sv and "every hour of every weather year" not in sv


# ------------------------------------------------------------------ the PDF

@needs_reportlab
def test_the_same_computation_gives_the_same_file_byte_for_byte(project):
    one = pdf.render(model.project(project, "sv"))
    two = pdf.render(model.project(project, "sv"))
    assert one == two and one.startswith(b"%PDF-") and one.rstrip().endswith(b"%%EOF")
    assert pdf.render(model.project(project, "en")) != one
    # the file's date is the computation's, not the day it was drawn
    assert b"D:20261208214829" in one
    pages = len(re.findall(rb"/Type\s*/Page\b", one))
    assert 4 <= pages <= 8
    # the brand's typeface is embedded, and nothing asks for a font the reader must have
    assert b"FamiljenGrotesk" in one and b"Helvetica" not in one


def test_a_project_made_in_the_app_is_reported_under_its_own_name(tmp_path):
    """Its grid's site is the word "imported": the report is titled with the name it was given."""
    assert model.project(tmp_path, "en").name == "Project"
    (tmp_path / "dataset.json").write_text(json.dumps({"id": "north-1", "name": "Norra stationen"}), encoding="utf-8")
    assert model.project(tmp_path, "en").name == model.project(tmp_path, "sv").name == "Norra stationen"


@needs_reportlab
def test_a_project_with_next_to_nothing_still_gets_a_report_without_gaps(tmp_path):
    rep = model.project(tmp_path, "sv")
    assert rep.fingerprint == "" and rep.number == "KAP-00000000-00000000" and rep.computed_epoch is None
    texts = _texts(rep)
    assert words.t("sv", "missing") in texts and words.t("sv", "doc.reference") in texts
    data = pdf.render(rep)
    assert data.startswith(b"%PDF-") and data == pdf.render(model.project(tmp_path, "sv"))
    assert not [b for b in rep.blocks if isinstance(b, model.F)]           # no figure without its data


@needs_reportlab
def test_the_logo_is_the_kits_own_paths():
    paths = pdf._logo_paths()
    assert len(paths) == 3 and all(fill.startswith("#") for fill, _ in paths)
    assert {c[0] for _, cmds in paths for c in cmds} <= {"M", "L", "C", "Z"}
    assert all(cmds[0][0] == "M" and cmds[-1][0] == "Z" for _, cmds in paths)


def test_the_docx_carries_the_same_headings_and_tables(project):
    from kapacitet.report.docx import text_of

    rep = model.project(project, "sv")
    lines = set(text_of(build.project_report(project).to_bytes()).splitlines())
    assert rep.title in lines and rep.subtitle in lines
    for b in rep.blocks:
        if isinstance(b, model.H):
            assert b.text in lines
        elif isinstance(b, model.T):
            assert set(b.head) - {""} <= lines and {c for row in b.rows for c in row} - {""} <= lines
    english = set(text_of(build.project_report(project, "en").to_bytes()).splitlines())
    assert words.t("en", "h.verification") in english and words.t("sv", "h.verification") not in english


# ------------------------------------------------------------------ kept with the computation

@needs_reportlab
def test_each_computation_keeps_its_report_beside_its_results(project):
    folder = build.archive(project)
    rep = model.project(project, "sv")
    assert folder == project / "processed" / "results" / "reports" / rep.number
    assert sorted(p.name for p in folder.iterdir()) == ["kapacitetsrapport_en.pdf", "kapacitetsrapport_sv.pdf", "report.json"]
    assert (folder / "kapacitetsrapport_sv.pdf").read_bytes() == pdf.render(rep)
    kept = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    assert kept["number"] == rep.number and kept["fingerprint"] == rep.fingerprint and kept["languages"] == ["sv", "en"]
    # a kept report is a study case: what it was computed with, and its three figures as numbers
    summary = json.loads((project / "processed" / "results" / "hosting_summary.json").read_text(encoding="utf-8"))
    assert kept["settings"] == {"method_profile": None, "years": summary["years"], "orders": summary["n_orders"],
                                "mv_band_pu": summary.get("mv_band_pu")}
    assert kept["headline"]["static_kw"] == summary["measures"]["static"]["kw_ac"]["median"]
    assert kept["headline"]["hourly_kw"] == summary["measures"]["timeseries"]["kw_ac"]["median"]
    assert [f["value"] for f in kept["figures"]][:2] == [k.value for k in next(
        b for b in rep.blocks if isinstance(b, model.K)).figures][:2]
    listed = build.archived(project)
    assert [r["folder"] for r in listed] == [rep.number] and listed[0]["files"] == [
        "kapacitetsrapport_en.pdf", "kapacitetsrapport_sv.pdf"]
    # the same computation again: the same folder, the same bytes; nothing to archive without results
    assert build.archive(project) == folder and (folder / "kapacitetsrapport_sv.pdf").read_bytes() == pdf.render(rep)
    assert build.archive(project / "nowhere") is None and build.archived(project / "nowhere") == []


@needs_reportlab
def test_the_api_and_the_command_give_the_pdf(project, tmp_path):
    from fastapi.testclient import TestClient

    from kapacitet.api.main import app
    from kapacitet.pipeline import main

    with processed_at(project / "processed", YEARS):
        client = TestClient(app)
        r = client.get("/api/v1/report.pdf")
        assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
        number = r.headers["x-report-number"]
        assert re.fullmatch(r"KAP-\d{8}-[0-9A-F]{8}", number) and r.content.startswith(b"%PDF-")
        assert r.content == pdf.render(model.project(project, "sv"))
        assert client.get("/api/v1/report.pdf?lang=en").content == pdf.render(model.project(project, "en"))
        bad = client.get("/api/v1/report.pdf?lang=fi")
        assert bad.status_code == 422 and bad.json()["detail"]["code"] == "report_language"
        assert client.get("/api/v1/report.docx?lang=en").status_code == 200
        # the reports kept with the computations, and one of their files
        build.archive(project)
        listed = client.get("/api/v1/reports").json()
        assert listed["pdf"] is True and [x["folder"] for x in listed["reports"]] == [number]
        kept = client.get(f"/api/v1/reports/{number}/kapacitetsrapport_sv.pdf")
        assert kept.status_code == 200 and kept.content == r.content
        assert client.get(f"/api/v1/reports/{number}/report.json").status_code == 404
        assert client.get("/api/v1/reports/KAP-00000000-0000000Z/kapacitetsrapport_sv.pdf").status_code == 404
        out = tmp_path / "report.pdf"
        main(["report", "--format", "pdf", "--lang", "en", "--out", str(out)])
        assert out.read_bytes() == pdf.render(model.project(project, "en"))


def test_without_reportlab_the_pdf_says_what_to_install(monkeypatch):
    monkeypatch.setattr(pdf, "available", lambda: False)
    with pytest.raises(pdf.ReportLabMissing, match="report"):
        pdf.render(model.project(lang="sv"))
    from fastapi.testclient import TestClient

    from kapacitet.api.main import app

    r = TestClient(app).get("/api/v1/report.pdf")
    assert r.status_code == 501 and r.json()["detail"]["code"] == "report_pdf_unavailable"

