"""The DSO's static method as a profile, over HTTP (method_profile.py, task 2.5 of the technical review).

    GET /method-profile     the profile of the network in use, the default one, the values the
                            computation reads now, and the fields' limits (from the model)
    PUT /method-profile     a new profile, written to data/requests/method_profile.json

A profile changes the static figures at the next computation of the capacity (and in this server
once it starts again), so the published figures and the live checks always come from one profile;
the answer says what to run. It writes only in data/requests/, the API's first place to write.
"""

from __future__ import annotations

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

    return {"reports": build.archived(), "pdf": pdf.available()}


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
