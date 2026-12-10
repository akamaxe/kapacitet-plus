"""The DSO's static method as a profile, over HTTP (method_profile.py, task 2.5 of the technical review).

    GET /method-profile     the profile of the network in use, the default one, the values the
                            computation reads now, and the fields' limits (from the model)
    PUT /method-profile     a new profile, written to data/requests/method_profile.json

A profile changes the static figures at the next computation of the capacity (and in this server
once it starts again), so the published figures and the live checks always come from one profile;
the answer says what to run. It writes only in data/requests/, the API's first place to write.
"""

from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException

from .. import method_profile as mp

router = APIRouter(prefix="/api/v1", tags=["method"])
KEYS = ("static_pv_factor", "static_load_rule", "static_min_load_factor", "static_fixed_load_kw",
        "static_v_rise_limit_pct", "static_max_loading_pct",
        # the DSO's options of a study and its static method for consumption
        "conductor_temperature_c", "pv_power_factor", "overload_hours_per_year", "overload_cap_pct",
        "line_overload_hours_per_year", "line_overload_cap_pct", "voltage_resolution_margin",
        "static_consumption_rule", "static_velander_k1", "static_velander_k2", "static_ev_coincidence",
        "household_base_load_floor_kw")


DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _lang(lang: str) -> str:
    from ..report.words import LANGUAGES

    if lang not in LANGUAGES:
        raise HTTPException(422, {"code": "report_language",
                                  "message": f"the report is written in one of: {', '.join(LANGUAGES)}",
                                  "params": {"languages": ", ".join(LANGUAGES)}})
    return lang


@router.get("/report.docx")
def project_report_docx(lang: str = "sv"):
    """The report of the project in use, as DOCX (report/build.py): the same headings, paragraphs
    and tables as the PDF, in Swedish or English."""
    from fastapi.responses import Response

    from ..report.build import project_report

    return Response(project_report(lang=_lang(lang)).to_bytes(), media_type=DOCX,
                    headers={"Content-Disposition": 'attachment; filename="kapacitetsrapport.docx"'})


@router.get("/report.pdf")
def project_report_pdf(lang: str = "sv"):
    """The capacity report of the project in use, as PDF (report/pdf.py): numbered by the date of the
    computation and the fingerprint of its inputs, and the same file, byte for byte, for the same
    computation. 501 with what to install where ReportLab is not there (the `report` extra)."""
    from fastapi.responses import Response

    from ..report import model, pdf

    lang = _lang(lang)
    if not pdf.available():
        raise HTTPException(501, {"code": "report_pdf_unavailable",
                                  "message": "the PDF report needs ReportLab, the report extra of the installation",
                                  "params": {}})
    rep = model.project(lang=lang)
    return Response(pdf.render(rep), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{rep.number}_{lang}.pdf"',
                             "X-Report-Number": rep.number})


@router.get("/reports")
def project_reports() -> dict:
    """The reports kept with this project's computations, newest first (results/reports/<number>/):
    each computation of the capacity leaves its own, so an earlier one is still there to open."""
    from ..report import build, pdf

    from ..report import sign

    sealed = report_seals()
    try:
        signer = sign.describe()
    except (ValueError, OSError):           # a key that cannot be read is no signer to name
        signer = None
    return {"reports": [{**r, **({"seal": sealed[r.get("number")]} if r.get("number") in sealed else {})}
                        for r in build.archived()], "pdf": pdf.available(), "signer": signer}


REPORT_SEALS = "report-seals.json"


def report_seals() -> dict:
    """The seals of the kept reports, by number (data/requests/report-seals.json): the API writes only
    in data/requests, so a report's seal is kept there and not beside the report."""
    from .. import paths

    p = paths.DATA / "requests" / REPORT_SEALS
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
    except (OSError, ValueError):
        return {}


@router.post("/reports/{number}/seal")
def seal_report(number: str) -> dict:
    """Seal a kept report (phase 3 of the report): the digest of each of its PDFs and of its
    report.json, chained and signed in data/requests/seals.jsonl, with who sealed it. The files stay as
    they were computed; the seal says these bytes are the report, and `kapacitet seals verify` with a
    file's sha256 checks it. A report is sealed once."""
    import hashlib
    import re

    from .. import actor, paths, seals
    from ..atomic import write_json_atomic

    if not re.fullmatch(r"KAP-\d{8}-[0-9A-F]{8}", number):
        raise HTTPException(404, "unknown report")
    folder = paths.inside(paths.DATA / "processed" / "results" / "reports", number)
    doc_path = folder / "report.json"
    if not doc_path.is_file():
        raise HTTPException(404, "unknown report")
    kept = report_seals()
    if number in kept:
        raise HTTPException(409, {"code": "report_sealed", "message": "the report is sealed already",
                                  "params": {"number": number}})
    doc = json.loads(doc_path.read_text(encoding="utf-8"))
    who = actor.current() or {}
    files = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.glob("kapacitetsrapport_*.pdf"))}
    record = {"number": number, "computed": doc.get("computed"), "fingerprint": doc.get("fingerprint"),
              "files": files, "report_json": hashlib.sha256(doc_path.read_bytes()).hexdigest(),
              "by": str(who.get("name") or who.get("sub") or ""), "roles": list(who.get("roles") or [])}
    entry = seals.seal("report", number, record)
    kept[number] = {"seq": entry.get("seq"), "digest": entry.get("digest"), "at": entry.get("at"), "by": record["by"],
                    "roles": record["roles"], "files": files}
    kept[number].update(_signed_copies(number, folder, kept[number]))
    out = paths.DATA / "requests" / REPORT_SEALS
    out.parent.mkdir(parents=True, exist_ok=True)
    write_json_atomic(out, kept)
    return {"number": number, "seal": kept[number]}


SIGNED = "signed-reports"


def _signed_copies(number: str, folder, seal: dict) -> dict:
    """With a report signing key (report/sign.py), each sealed PDF signed inside, in
    data/requests/signed-reports/<number>/ (the API writes only in data/requests): the reason names the
    seal's entry and who sealed it, in the file's language. {} without a key; a file that cannot be
    signed is said, and the seal stands."""
    import datetime as dt
    import hashlib

    from .. import dso, paths
    from ..atomic import write_bytes_atomic
    from ..report import sign

    try:
        s = sign.signer()
    except (ValueError, OSError) as err:
        return {"signed_error": f"the signing key cannot be read: {err}"}
    if s is None:
        return {}
    settings = dso.load()
    location, contact = str(getattr(settings, "brand_name", "") or ""), str(getattr(settings, "brand_contact", "") or "")
    when = dt.datetime.fromisoformat(str(seal["at"]).replace("Z", "+00:00")) if seal.get("at") else None
    who = seal.get("by") or "–"
    out_dir = paths.inside(paths.DATA / "requests" / SIGNED, number)
    signed, levels, errors = {}, {}, {}
    for p in sorted(folder.glob("kapacitetsrapport_*.pdf")):
        sv = p.name.endswith("_sv.pdf")
        reason = (f"Förseglad i beviskedjan, post {seal['seq']}, av {who}" if sv
                  else f"Sealed in the evidence chain, entry {seal['seq']}, by {who}")
        got: dict = {}
        try:
            data = sign.sign(p.read_bytes(), reason, when=when, location=location, contact=contact, s=s, report=got)
        except sign.SignError as err:
            errors[p.name] = str(err)
            continue
        out_dir.mkdir(parents=True, exist_ok=True)
        write_bytes_atomic(out_dir / p.name, data)
        signed[p.name] = hashlib.sha256(data).hexdigest()
        # PAdES B-B; B-T with a time-stamping authority's token; B-LT with the validation data as well
        levels[p.name] = got.get("level")
    return {"signed": signed, "levels": levels, "signer": sign.describe(s),
            **({"signed_error": errors} if errors else {})}


@router.get("/reports/{number}/signed/{name}")
def signed_report_file(number: str, name: str):
    """A sealed report's PDF with its digital signature inside (data/requests/signed-reports)."""
    import re

    from fastapi.responses import Response

    from .. import paths

    if not re.fullmatch(r"KAP-\d{8}-[0-9A-F]{8}", number) or not re.fullmatch(r"kapacitetsrapport_(sv|en)\.pdf", name):
        raise HTTPException(404, "unknown report")
    path = paths.inside(paths.DATA / "requests" / SIGNED, number, name)
    if not path.is_file():
        raise HTTPException(404, "unknown report")
    return Response(path.read_bytes(), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{number}_{name[-6:-4]}_signed.pdf"'})


@router.get("/reports/{number}/{name}")
def project_report_file(number: str, name: str):
    """One kept report's file (kapacitetsrapport_sv.pdf, kapacitetsrapport_en.pdf)."""
    import re

    from fastapi.responses import Response

    from .. import paths

    if not re.fullmatch(r"KAP-\d{8}-[0-9A-F]{8}", number) or not re.fullmatch(r"kapacitetsrapport_(sv|en)\.pdf", name):
        raise HTTPException(404, "unknown report")
    path = paths.inside(paths.DATA / "processed" / "results" / "reports", number, name)
    if not path.is_file():
        raise HTTPException(404, "unknown report")
    return Response(path.read_bytes(), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{number}_{name[-6:-4]}.pdf"'})


@router.get("/method-profile")
def get_profile() -> dict:
    from ..config import A

    try:
        profile = mp.load()
    except (OSError, ValueError):
        profile = None
    return {"profile": None if profile is None else profile.model_dump(mode="json"),
            "default": mp.MethodProfile().model_dump(mode="json"),
            "in_use": {k: A(k) for k in KEYS},
            # two published pairs of Velander's constants, to start from where the DSO has none at hand
            "velander_published": {"ej_elvarme": [A("velander_k1"), A("velander_k2")],
                                   "elvarme": [A("velander_elvarme_k1"), A("velander_elvarme_k2")]},
            "schema": mp.MethodProfile.model_json_schema()}


@router.put("/method-profile")
def put_profile(body: dict) -> dict:
    """The profile, checked by its model (a fixed load needs its figure, a change its source)."""
    try:
        profile = mp.MethodProfile.model_validate(body)
    except ValueError as err:
        detail = str(err).splitlines()[-1][:300] if str(err) else "invalid"
        raise HTTPException(422, {"code": "method_profile", "message": f"the method profile cannot be used: {detail}",
                                  "params": {"detail": detail}}) from err
    mp.save(profile)
    return {"profile": profile.model_dump(mode="json"), "changes": profile.overrides(),
            "command": "python -m kapacitet compute --part capacity"}
