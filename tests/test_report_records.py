"""A request's record and a run's report from the one document model (phase 2 of the report, section
5.9 of the review of 8-12-2026), without data."""
from __future__ import annotations

import pytest

RECORD = {
    "id": "a1b2c3d4e5f6", "created": "2026-12-10T10:00:00+00:00", "request": {"cid": 7, "pv_kwp": 8.0, "ev_kw": 11.0},
    "result": {"request": {"cid": 7, "pv_kwp": 8.0, "ev_kw": 11.0, "baseline": "existing"},
               "customer": {"cid": 7, "address": "Smedslättsvägen 3", "fuse_a": 20, "feeder": 2, "dist_m": 180.0},
               "static": {"pv": {"approved": False}, "ev": {"approved": True}},
               "per_year": [{"year": 2024, "hours_limited": 0, "ev_hours_limited": 0},
                            {"year": 2025, "hours_limited": 4, "ev_hours_limited": 1}],
               "fuse": {"ok": True}, "verification": {"years_verified": [2025], "hours_checked": 312}},
    "seal": {"seq": 41, "digest": "9f3c0d1e2a4b5c6d7e8f", "at": "2026-12-10T10:00:01+00:00"},
}


def _text(rep) -> str:
    return repr(rep.blocks) + rep.title + rep.subtitle + rep.status


def test_a_requests_record_says_what_was_asked_each_verdict_and_its_seal():
    from kapacitet.report import model

    rep = model.request_record(RECORD, "en")
    text = _text(rep)
    assert rep.number == "KAP-REQ-A1B2C3D4E5F6" and rep.status == "SEALED"
    assert "Smedslättsvägen 3" in rep.title and "8 kWp solar" in text and "11 kW charger" in text
    assert "solar: no" in text and "charger: yes" in text
    assert "5 hours over a limit in 2 weather years" in text          # 4 + 1 over the record
    assert "line 41" in text and "9f3c0d1e2a4b5c6d" in text
    unsealed = model.request_record({**RECORD, "seal": None}, "sv")
    assert unsealed.status.startswith("UTKAST") and "inte förseglad" in _text(unsealed)


def test_the_record_and_a_run_draw_as_pdf_and_docx():
    from kapacitet.report import build, pdf
    from kapacitet.report.docx import text_of

    doc = build.to_docx(__import__("kapacitet.report.model", fromlist=["model"]).request_record(RECORD, "sv"))
    lines = set(text_of(doc.to_bytes()).splitlines())
    assert "Smedslättsvägen 3" in lines
    if not pdf.available():
        pytest.skip("ReportLab is not installed (the report extra)")
    data = build.request_pdf(RECORD, "en")
    assert data.startswith(b"%PDF") and build.request_pdf(RECORD, "en") == data      # the same record, the same file


def _png() -> bytes:
    """A small valid PNG: 4 × 2 pixels, grey."""
    import struct
    import zlib

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    raw = b"".join(b"\x00" + b"\x80" * 4 for _ in range(2))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 4, 2, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def test_a_dsos_report_carries_its_name_and_logo_and_says_what_computed_it(monkeypatch):
    from kapacitet.report import build, model, pdf
    from kapacitet.report.docx import text_of

    monkeypatch.setattr(model, "_brand", lambda: {"name": "Elnät AB", "logo": _png()})
    rep = model.request_record(RECORD, "en")
    assert rep.brand == {"name": "Elnät AB", "logo": _png()}
    import io
    import zipfile

    data = build.to_docx(rep).to_bytes()
    parts = zipfile.ZipFile(io.BytesIO(data))
    everything = b"".join(parts.read(name) for name in parts.namelist()).decode("utf-8", "replace")
    # the header and the foot are parts of their own (text_of reads the body)
    assert "Elnät AB" in everything and "computed with Kapacitet+" in everything
    assert "Smedslättsvägen 3" in text_of(data)
    if pdf.available():
        branded = pdf.render(rep)
        plain = pdf.render(model.request_record(RECORD, "en").__class__(**{**rep.__dict__, "brand": None}))
        assert branded.startswith(b"%PDF") and branded != plain
    # a name alone, without a logo, is drawn as text
    monkeypatch.setattr(model, "_brand", lambda: {"name": "Elnät AB", "logo": None})
    if pdf.available():
        assert pdf.render(model.request_record(RECORD, "sv")).startswith(b"%PDF")


def test_a_kept_report_is_sealed_once_and_listed_with_its_seal(tmp_path, monkeypatch):
    import hashlib
    import json

    from fastapi.testclient import TestClient

    from kapacitet import paths, seals
    from kapacitet.api import main

    monkeypatch.setattr(paths, "DATA", tmp_path)
    folder = tmp_path / "processed" / "results" / "reports" / "KAP-20261210-ABCDEF12"
    folder.mkdir(parents=True)
    (folder / "report.json").write_text(json.dumps({"number": "KAP-20261210-ABCDEF12", "computed": "2026-12-10"}),
                                        encoding="utf-8")
    (folder / "kapacitetsrapport_sv.pdf").write_bytes(b"%PDF-1.4 a report")
    client = TestClient(main.app)
    r = client.post("/api/v1/reports/KAP-20261210-ABCDEF12/seal", json={})
    assert r.status_code == 200, r.text
    seal = r.json()["seal"]
    assert seal["files"] == {"kapacitetsrapport_sv.pdf": hashlib.sha256(b"%PDF-1.4 a report").hexdigest()}
    assert seals.entry_for("report", "KAP-20261210-ABCDEF12")["digest"] == seal["digest"]
    listed = client.get("/api/v1/reports").json()["reports"]
    assert listed[0]["seal"]["digest"] == seal["digest"]
    # the report's own folder is the engine's: the API wrote only in data/requests
    assert sorted(p.name for p in folder.iterdir()) == ["kapacitetsrapport_sv.pdf", "report.json"]
    assert client.post("/api/v1/reports/KAP-20261210-ABCDEF12/seal", json={}).status_code == 409
    assert client.post("/api/v1/reports/KAP-20261210-00000000/seal", json={}).status_code == 404


def test_a_sealed_report_is_signed_inside_where_the_installation_has_a_key(tmp_path, monkeypatch):
    """With a report signing key, sealing a kept report also writes each PDF signed inside, in
    data/requests/signed-reports, the reason naming the seal's entry; the report's own folder stays as
    it was computed."""
    import json
    import shutil
    import subprocess

    from fastapi.testclient import TestClient

    from kapacitet import paths, seals
    from kapacitet.api import main
    from kapacitet.report import build, pdf, sign

    if not pdf.available():
        pytest.skip("ReportLab is not installed (the report extra)")
    monkeypatch.setattr(paths, "DATA", tmp_path)
    monkeypatch.setattr(seals, "key_dir", lambda: tmp_path / "keys")
    sign.make_certificate("Exempelnätet AB")
    number = "KAP-20261210-ABCDEF13"
    folder = tmp_path / "processed" / "results" / "reports" / number
    folder.mkdir(parents=True)
    (folder / "report.json").write_text(json.dumps({"number": number, "computed": "2026-12-10"}), encoding="utf-8")
    original = build.request_pdf(RECORD, "sv")
    (folder / "kapacitetsrapport_sv.pdf").write_bytes(original)
    client = TestClient(main.app)
    seal = client.post(f"/api/v1/reports/{number}/seal", json={}).json()["seal"]
    assert list(seal["signed"]) == ["kapacitetsrapport_sv.pdf"] and seal["signer"]["self_signed"] is True
    assert seal["levels"] == {"kapacitetsrapport_sv.pdf": "B-B"}           # PAdES B-B: no time-stamping authority set
    got = client.get(f"/api/v1/reports/{number}/signed/kapacitetsrapport_sv.pdf")
    assert got.status_code == 200 and got.content.startswith(original)
    assert f"post {seal['seq']}".encode("utf-16-be").hex().upper().encode() in got.content
    assert client.get("/api/v1/reports").json()["signer"]["source"] == "installation"
    assert (folder / "kapacitetsrapport_sv.pdf").read_bytes() == original
    sig = sign.signature_of(got.content)
    assert sig["covers_file"]
    if shutil.which("openssl"):
        (tmp_path / "s.der").write_bytes(sig["cms"])
        (tmp_path / "d.bin").write_bytes(sig["signed"])
        r = subprocess.run(["openssl", "cms", "-verify", "-binary", "-inform", "DER", "-in", str(tmp_path / "s.der"),
                            "-content", str(tmp_path / "d.bin"), "-noverify", "-out", str(tmp_path / "o.bin")],
                           capture_output=True, text=True, timeout=60)
        assert r.returncode == 0, r.stderr


def test_a_report_carries_pdf_a_2b_metadata_and_its_output_intent():
    """The XMP packet says PDF/A-2 conformance B and repeats the information dictionary; the catalog
    names an sRGB output intent; the update's cross-reference points at its objects; the same report is
    still the same file. (A PDF/A validator such as veraPDF is not run here.)"""
    import re

    from kapacitet.report import build, pdf, pdfa

    if not pdf.available():
        pytest.skip("ReportLab is not installed (the report extra)")
    data = build.request_pdf(RECORD, "en")
    assert build.request_pdf(RECORD, "en") == data
    assert b"<pdfaid:part>2</pdfaid:part><pdfaid:conformance>B</pdfaid:conformance>" in data
    assert b"/OutputIntents [" in data and b"/S /GTS_PDFA1" in data and b"/N 3 /Length" in data
    title = re.search(rb'<dc:title><rdf:Alt><rdf:li xml:lang="x-default">(.*?)</rdf:li>', data).group(1).decode()
    assert title == "Assessment of a request – Smedslättsvägen 3"
    assert b"<xmp:CreateDate>2026-12-10T10:00:00+00:00</xmp:CreateDate>" in data
    # the incremental update's cross-reference table points at each object it names
    xref = data[data.rfind(b"\nxref\n") + 1:]
    start = int(re.search(rb"startxref\s+(\d+)", xref).group(1))
    assert data[start:start + 4] == b"xref" and start == data.rfind(b"\nxref\n") + 1
    entries = re.findall(rb"(\d{10}) 00000 n ", xref)
    heads = [int(e) for e in entries]
    for at in heads:
        assert re.match(rb"\d+ 0 obj\n", data[at:at + 16]), data[at:at + 16]
    # the profile is the same bytes every time, version 4.2
    icc = pdfa.srgb_profile()
    assert icc == pdfa.srgb_profile() and icc[8:10] == b"\x04\x20" and icc[36:40] == b"acsp"
    # done once: a file that has them already is left as it is
    assert pdfa.make(data, "en") == data


def _cells(rep) -> list[str]:
    from kapacitet.report import model

    return [str(c) for b in rep.blocks if isinstance(b, model.T) for row in b.rows for c in row]


def test_the_record_names_the_grid_it_met_in_words_never_by_its_code():
    """The situation an assessment met is named as the screen names it, the queue with what it holds; a
    band end ("existing_mv098") is its baseline, and a name there is no word for is an en dash."""
    import copy

    from kapacitet.report import model

    def situation(baseline, lang="sv", queue=None):
        rec = copy.deepcopy(RECORD)
        rec["result"]["request"]["baseline"] = baseline
        rec["result"]["baseline"] = baseline
        if queue is not None:
            rec["result"]["queue"] = queue
        cells = _cells(model.request_record(rec, lang))
        return cells[cells.index(model.words(lang, "rec.situation")) + 1]

    assert situation("existing") == "Som anslutet i dag"
    assert situation("existing", "en") == "As connected today"
    assert situation("static_mv098") == "Statisk gräns nådd"
    assert situation("queue", "en", {"version": 4, "approved": 3, "baseline": "static"}) == \
        "Static limit reached plus 3 approved in the queue"
    assert situation("something_new") == "–"
