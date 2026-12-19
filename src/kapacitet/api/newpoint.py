"""A new connection point over HTTP (engine/newpoint.py; findings U13 and V4 of the review of 8-12-2026).

    GET    /newpoint/places        the buses a new point can be connected at, the cable types and the defaults
    POST   /newpoint               start an assessment in the evaluations' pool (api/jobs.py), against the
                                   situation a request meets; follow it with GET /newpoint/{id}/events (SSE).
                                   With `beside` (up to two other connections that want the same room) it also
                                   compares who is held back first under each rule (engine/sharing.py)
    GET    /newpoint               the connection studies kept, newest first
    GET    /newpoint/{id}          the answer: from the pool while it keeps it, then as it was kept
    GET    /newpoint/{id}/report.pdf, report.docx   the connection study's report (report/model.point_study)
    GET    /newpoint/{id}/hours.csv                 every hour a connection with conditions is held back
    DELETE /newpoint/{id}          stop a waiting or running one

An assessment solves every hour of the weather record at each end of the MV band with the new service
cable in the network, so it takes longer than a request: it has its own time allowed
(KAPACITET_NEWPOINT_TIMEOUT_S, 600 s by default) and takes one of the pool's slots. A finished one is
kept as a connection study: `data/requests/newpoints/<id>.json.gz`, with what it was computed against
(engine/newpoint.study_context: the project, the place's route, the limits, the years and the
fingerprint), a line of `index.jsonl`, and a seal in the chain of evidence (kind "newpoint"). It holds
no address and no person: a cabinet's name and the sizes asked. Its report and its hourly file are
read from what was kept, so a later computation of the project does not change them.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/v1", tags=["newpoint"])
TIMEOUT_S = float(os.environ.get("KAPACITET_NEWPOINT_TIMEOUT_S", "600"))
FOLDER = "newpoints"
_ID = re.compile(r"[0-9a-f]{12}")
log = logging.getLogger("kapacitet.newpoint")


class BesideIn(BaseModel):
    """Another connection with conditions that wants the same room as the one studied."""
    label: str = Field(..., min_length=1, max_length=60, description="what the comparison calls it")
    at_bus: int = Field(..., ge=0, description="the bus its service cable starts at")
    service_m: float = Field(20.0, gt=0, le=20_000, description="its service cable's length, m")
    service_type: str = Field("", max_length=60, description="its cable type; empty for the network's service cable")
    fuse_a: float = Field(25.0, ge=1, le=4000, description="its main fuse, A")
    pv_kw_ac: float = Field(0.0, ge=0, le=100_000, description="what it exports at most, kW AC (0: none)")
    load_kw: float = Field(0.0, ge=0, le=100_000, description="its new load at full power, kW (0: none)")
    export_profile: str = Field("solar", pattern="^(solar|flat)$", description="solar, or flat (a battery)")
    azimuth: float = Field(180.0, ge=0, lt=360)
    tilt: float = Field(35.0, ge=0, le=90)

    def engine_point(self):
        from ..engine.newpoint import NewPoint

        return NewPoint(annual_kwh=0.0, **self.model_dump(exclude={"label"}))


class NewPointIn(BaseModel):
    at_bus: int = Field(..., ge=0, description="the bus the new service cable starts at: a cabinet, a junction or the busbar")
    service_m: float = Field(20.0, gt=0, le=20_000, description="the new service cable's length, m")
    service_type: str = Field("", max_length=60, description="its cable type; empty for the network's service cable")
    fuse_a: float = Field(25.0, ge=1, le=4000, description="the new connection's main fuse, A: 10 to 400 A on a "
                                                         "low-voltage network, up to 4000 A on a medium-voltage one")
    pv_kw_ac: float = Field(0.0, ge=0, le=100_000, description="what it exports at most, kW AC: a solar inverter, or a "
                                                              "battery's discharge (export_profile); 0: none")
    load_kw: float = Field(0.0, ge=0, le=100_000, description="new load at full power beyond a household: a charger, a "
                                                             "heat pump, a charging point, a battery charging (0: none)")
    export_profile: str = Field("solar", pattern="^(solar|flat)$",
                                description="solar: the export follows the weather; flat: it may run at full power in "
                                            "any hour (a battery)")
    annual_kwh: float = Field(5000.0, ge=0, le=100_000, description="the household's annual energy, kWh (0: none)")
    azimuth: float = Field(180.0, ge=0, lt=360, description="the roof's orientation, degrees from north")
    tilt: float = Field(35.0, ge=0, le=90, description="the roof's slope, degrees")
    baseline: str = Field("", pattern="^(|static|existing|queue)$",
                          description="the grid it meets: static (the planning situation), existing (today's grid, "
                                      "where the equipment is on record), queue (with the approvals); empty for the "
                                      "one an application meets")
    beside: list[BesideIn] = Field(default_factory=list, max_length=2,
                                   description="other connections with conditions that want the same room: who is held "
                                               "back first is compared under each rule (newest first, equal shares)")

    def engine_point(self):
        from ..engine.newpoint import NewPoint

        return NewPoint(**self.model_dump(exclude={"baseline", "beside"}))


def _situation(body: NewPointIn) -> str:
    from .. import dso
    from . import main

    return body.baseline or main.published_situation(dso.load().inbox_baseline)


def _contexts(body: NewPointIn):
    """The grid the point meets at each MV voltage, and the models to meet it on (None: the band's own)."""
    from ..engine import newpoint
    from ..engine import queue as qu
    from . import main

    name = _situation(body)
    if name == "doe":
        name = "static"          # the envelope scenario is a request's question, not a new point's
    band = main.request_band()
    if band is not None:
        ends = sorted(set(band))
        if name == "queue":
            if main._queue_busy():
                raise main.api_error(409, "queue_busy")
            try:
                ctxs = qu.band_contexts(ends)
            except FileNotFoundError as exc:
                raise main.queue_refusal(409, qu.QueueError("band_states_missing")) from exc
            if not ctxs:
                raise main.api_error(409, "queue_empty")
            return ctxs, None, name
        return newpoint.contexts_for(name, ends, band=True), None, name
    model = main._engine()["model"]
    vm = float(model.vm_slack)
    if name == "queue":
        ctx = qu.context()
        if ctx is None:
            raise main.api_error(409, "queue_empty")
        return {vm: ctx}, {vm: model}, name
    return newpoint.contexts_for(name, [vm], band=False), {vm: model}, name


@router.get("/newpoint/places")
def places() -> dict:
    """Where a new point can be connected (every low-voltage bus without a customer of its own), the
    cable types its service cable can be (pandapower's low-voltage types and the Swedish catalogue),
    and the defaults of the form."""
    import pandapower as pp

    from ..config import A
    from ..engine import newpoint
    from ..importer.cables import catalogue
    from ..paths import processed_ro
    from . import main

    if not processed_ro("grid", "net.json").exists():
        raise main.not_computed("net.json")
    model = main._engine()["model"]
    lv = pp.available_std_types(model.net, "line")
    mv = main.medium_voltage()
    rating = "MV" if mv else "LV"
    types = sorted({str(t) for t, row in lv.iterrows() if str(row.get("voltage_rating", "")) == rating}
                   | (set() if mv else set(catalogue())))
    defaults = ({"service_type": MV_SERVICE, "service_m": 200.0, "fuse_a": 300.0, "annual_kwh": 0.0,
                 "azimuth": 180.0, "tilt": 25.0, "export_profile": "solar"} if mv else
                {"service_type": str(A("service_cable_type")), "service_m": 20.0, "fuse_a": 25.0,
                 "annual_kwh": float(A("household_kwh_per_year")), "azimuth": 180.0, "tilt": 35.0,
                 "export_profile": "solar"})
    return {"places": newpoint.candidates(model), "cable_types": types, "defaults": defaults,
            "medium_voltage": mv, "max_kw": max_kw(model),
            "situation": _situation(NewPointIn(at_bus=0))}


MV_SERVICE = "NA2XS2Y 1x240 RM/25 12/20 kV"
STUDIED = "This connection"      # the studied connection's name in a comparison; a report says it in its own language


def max_kw(model) -> float:
    """The largest size an assessment searches: the transformer's rating on a medium-voltage network
    (a connection of megawatts), the new point's own bound on a low-voltage one."""
    from ..engine import newpoint
    from . import main

    return float(model.pf.trafo_sn_mva) * 1000.0 if main.medium_voltage() else newpoint.MAX_KW


@router.post("/newpoint")
def start(body: NewPointIn) -> dict:
    """Start the assessment; follow it with GET /newpoint/{id}/events (SSE). A refusal of the point
    itself (an unknown bus, a customer's bus, a cable that is not known) comes back at once."""
    from ..engine import newpoint
    from . import jobs, main

    from ..engine import sharing

    eng = main._engine()
    point = body.engine_point()
    biggest = max_kw(eng["model"])
    others = [(f"other{i + 1}", o.label.strip(), o.engine_point()) for i, o in enumerate(body.beside)]
    try:
        for p in [point] + [o[2] for o in others]:
            newpoint.validate(eng["model"], p)
            if max(p.pv_kw_ac, p.load_kw) > biggest + 1e-9:
                raise newpoint.NewPointError("size", max=round(biggest))
        labels = [STUDIED] + [o[1] for o in others]
        if len(set(labels)) < len(labels):
            raise sharing.SharingError("keys", what=next(v for v in labels if labels.count(v) > 1))
    except (newpoint.NewPointError, sharing.SharingError) as exc:
        raise HTTPException(422, {"code": exc.code, "message": str(exc), "params": exc.params}) from exc
    ctxs, models, name = _contexts(body)

    def work(job: dict, check) -> list[dict]:
        held: list[dict] = []

        def emit(stage: str, payload: dict) -> None:
            ev = {"stage": stage, "payload": payload, "t": time.time()}
            (held if stage == "done" else job["events"]).append(ev)

        try:
            result = newpoint.assess(point, eng["hp"], eng["ev"], ctxs, models=models, emit=emit, check=check,
                                     max_kw=biggest)
        except newpoint.NewPointError as exc:
            job["refusal"] = {"code": exc.code, "message": str(exc), "params": exc.params}
            raise
        check()
        job["result"] = {**result, "situation": name}
        beside = None
        if others:
            # who is held back first, with the other connections beside it: after the study, which is kept
            # with it or without it
            try:
                members = [sharing.Member("studied", STUDIED, point)] + [sharing.Member(k, lab, p) for k, lab, p in others]
                places = {c["bus"]: c for c in newpoint.candidates(eng["model"])}
                cmp = sharing.compare(members, eng["hp"], eng["ev"], ctxs, models=models,
                                      emit=lambda stage, payload: stage == "sharing" and emit(stage, payload),
                                      check=check, max_kw=biggest)
                beside = {"studied": "studied",
                          "others": [{"key": k, "label": lab, "place": places.get(int(p.at_bus), {"bus": int(p.at_bus)})}
                                     for k, lab, p in others], "result": cmp}
                job["sharing"] = without_hours(beside)
            except (newpoint.NewPointError, sharing.SharingError) as exc:
                job["refusal"] = {"code": exc.code, "message": str(exc), "params": exc.params}
                raise
            check()
        try:
            context = newpoint.study_context(eng["model"], point, name, sorted(ctxs))
            job["record"] = make_record(job["id"], job.get("created") or time.time(), body.model_dump(),
                                        job["result"], context, sharing=beside)
            save(job["record"])
        except Exception as exc:  # noqa: BLE001 - an answer is never lost because it could not be kept
            log.warning("connection study %s not kept: %s", job["id"], exc)
        return held

    try:
        job = main.POOL.submit(uuid.uuid4().hex[:12], work, kind="newpoint", request=body.model_dump(),
                               timeout_s=max(TIMEOUT_S, main.JOB_TIMEOUT_S))
    except jobs.Busy as exc:
        raise HTTPException(429, {"code": "busy", "message": main.API_ERRORS["busy"].format(n=exc.waiting),
                                  "params": {"n": exc.waiting}}, headers={"Retry-After": "5"}) from exc
    jid = job["id"]
    return {"id": jid, "status": job["status"], "events": f"/api/v1/newpoint/{jid}/events",
            "result": f"/api/v1/newpoint/{jid}"}


def _job(job_id: str) -> dict:
    from . import main

    job = main.POOL.jobs.get(main._job_id(job_id))
    if job is None or job.get("kind") != "newpoint":
        raise HTTPException(404, "unknown assessment")
    return job


@router.get("/newpoint/{job_id}/events")
async def events(job_id: str):
    from . import main

    job = _job(job_id)
    return main._stream(main.POOL.jobs, job["id"], float(job.get("timeout_s") or main.JOB_TIMEOUT_S))


@router.get("/newpoint")
def listing(limit: int = Query(30, ge=1, le=200)) -> dict:
    """The connection studies kept, newest first: what each asked, where, and what it found."""
    rows = []
    for line in reversed(_index()):
        if _path(line["id"]).is_file():
            rows.append(line)
        if len(rows) >= limit:
            break
    return {"studies": rows}


@router.get("/newpoint/{job_id}")
def result(job_id: str, series: bool = Query(False)) -> JSONResponse:
    """The answer, from the pool while it holds it and as it was kept afterwards; the hours held back
    (`series`, thousands of rows) only when asked for: the hourly file is their own route."""
    from . import main

    job = main.POOL.jobs.get(main._job_id(job_id)) if _ID.fullmatch(job_id) else None
    if job is not None and job.get("kind") == "newpoint":
        if job["status"] in ("queued", "running"):
            raise HTTPException(202, job["status"])
        if job["status"] == "cancelled":
            raise main.api_error(409, "cancelled")
        if job["status"] == "error":
            if job.get("refusal"):
                raise HTTPException(422, job["refusal"])
            raise HTTPException(500, job.get("error", "failed"))
        rec = job.get("record") or {"id": job["id"], "request": job.get("request"), "result": job["result"],
                                    **({"sharing": job["sharing"]} if job.get("sharing") else {})}
    else:
        rec = load(job_id)
        if rec is None:
            raise HTTPException(404, "unknown assessment")
    res = rec["result"] if series else _without_series(rec["result"])
    out = {"id": rec["id"], "request": rec.get("request"), **res, "saved": _path(rec["id"]).is_file(),
           **({"created": rec["created"], "context": rec.get("context")} if rec.get("created") else {}),
           **({"sharing": rec["sharing"] if series else without_hours(rec["sharing"])} if rec.get("sharing") else {})}
    entry = _seal_of(rec["id"])
    if entry:
        out["seal"] = entry
    return JSONResponse(json.loads(json.dumps(out, default=main._json_default)))


@router.get("/newpoint/{job_id}/report.pdf")
def report_pdf(job_id: str, lang: str = Query("en", pattern="^(sv|en)$")) -> Response:
    """The connection study as a PDF report (report/model.point_study), from what was kept."""
    from ..report import build, pdf
    from . import main

    rec = _kept(job_id)
    if not pdf.available():
        raise main.api_error(501, "report_pdf_unavailable")
    data = build.point_pdf(rec, lang)
    return Response(data, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{_file_name(rec, lang)}.pdf"'})


@router.get("/newpoint/{job_id}/report.docx")
def report_docx(job_id: str, lang: str = Query("en", pattern="^(sv|en)$")) -> Response:
    """The same report as a DOCX document, its figures left as their captions beside the tables."""
    from ..report import build

    rec = _kept(job_id)
    return Response(build.point_docx(rec, lang).to_bytes(),
                    media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    headers={"Content-Disposition": f'attachment; filename="{_file_name(rec, lang)}.docx"'})


@router.get("/newpoint/{job_id}/hours.csv")
def hours_csv(job_id: str) -> Response:
    """Every hour of every weather year a connection with conditions is held back, at the size asked:
    what it would use, what the grid leaves it, what it is held back and the limit; an hour that is not
    listed holds it back in nothing. The study's clock is UTC+1 all year (no summer time)."""
    from ..report.model import point_hours_csv

    rec = _kept(job_id)
    text = point_hours_csv(rec)
    if text is None:
        raise HTTPException(404, {"code": "newpoint_no_conditions", "message": "this study holds nothing back",
                                  "params": {}})
    return Response(text, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{_file_name(rec, "hours")}.csv"'})


# ------------------------------------------------------------------------------ what is kept

def _folder():
    from .. import paths

    return paths.DATA / "requests" / FOLDER


def _path(job_id: str):
    from .. import paths

    if not _ID.fullmatch(str(job_id)):
        return _folder() / "-"
    return paths.inside(_folder(), f"{job_id}.json.gz")


def _without_series(result: dict) -> dict:
    """The answer without the hours held back, at every end and on both sides."""
    def strip(part):
        if isinstance(part, dict) and isinstance(part.get("conditional"), dict):
            return {**part, "conditional": {k: v for k, v in part["conditional"].items() if k != "series"}}
        return part

    out = {k: strip(v) for k, v in result.items()}
    if isinstance(result.get("by_end"), dict):
        out["by_end"] = {e: {k: strip(v) for k, v in end.items()} for e, end in result["by_end"].items()}
    return out


def make_record(job_id: str, created: float, request: dict, result: dict, context: dict,
                sharing: dict | None = None) -> dict:
    """What is kept of a connection study: the question, the full answer, what it was computed against;
    and, where other connections were set beside it, who is held back first (`sharing`:
    {"studied": its key, "others": [{"key", "label", "place"}], "result": engine/sharing.compare's})."""
    from .. import __version__
    from .records import json_default

    rec = {"id": job_id, "kind": "newpoint", "created": datetime.fromtimestamp(created, timezone.utc).isoformat(),
           "request": request, "result": json.loads(json.dumps(result, default=json_default)),
           "context": json.loads(json.dumps(context, default=json_default)), "version": __version__}
    if sharing:
        rec["sharing"] = json.loads(json.dumps(sharing, default=json_default))
    return rec


def without_hours(part):
    """A comparison (or any part of a study) without the hours held back, however deep they lie."""
    if isinstance(part, dict):
        return {k: without_hours(v) for k, v in part.items() if k != "series"}
    if isinstance(part, list):
        return [without_hours(v) for v in part]
    return part


def _summary(rec: dict) -> dict:
    """A kept study in one line of the index."""
    res, ctx = rec.get("result") or {}, rec.get("context") or {}
    p, c = res.get("production") or {}, res.get("consumption") or {}

    def held(part: dict) -> float | None:
        cond = part.get("conditional") or {}
        return (cond.get("share_pct") or {}).get("median") if cond else None

    return {"id": rec["id"], "created": rec["created"], "place": (ctx.get("place") or {}).get("name"),
            "project": (ctx.get("project") or {}).get("name"), "situation": res.get("situation"),
            "pv_kw_ac": (rec.get("request") or {}).get("pv_kw_ac"), "load_kw": (rec.get("request") or {}).get("load_kw"),
            "export_profile": (rec.get("request") or {}).get("export_profile"),
            "export_firm_kw": p.get("room_kw"), "import_firm_kw": c.get("room_with_household_kw"),
            "export_held_pct": held(p), "import_held_pct": held(c),
            # the other connections it was compared with (who is held back first), by the names they were given
            "beside": [str(o.get("label") or "") for o in (rec.get("sharing") or {}).get("others") or []]}


def save(rec: dict) -> None:
    """Keep a finished study (gzipped JSON, the same bytes for the same record), index it and seal it."""
    from .. import seals
    from ..atomic import append_line, gzip_json_atomic

    _folder().mkdir(parents=True, exist_ok=True)
    gzip_json_atomic(_path(rec["id"]), rec)
    append_line(_folder() / "index.jsonl", json.dumps(_summary(rec), ensure_ascii=False))
    seals.seal("newpoint", rec["id"], rec)


def load(job_id: str) -> dict | None:
    import gzip

    path = _path(job_id)
    if not path.is_file():
        return None
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        return json.load(fh)


def _index() -> list[dict]:
    path = _folder() / "index.jsonl"
    out = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
    except OSError:
        return []
    for line in lines:
        try:
            item = json.loads(line)
        except ValueError:
            continue                      # a line cut short by a crash
        if isinstance(item, dict) and _ID.fullmatch(str(item.get("id", ""))):
            out.append(item)
    return out


def _seal_of(job_id: str) -> dict | None:
    from .. import seals

    entry = seals.entry_for("newpoint", job_id)
    return {k: entry[k] for k in ("digest", "at", "seq") if k in entry} if entry else None


def _kept(job_id: str) -> dict:
    """A finished study as kept, with its seal; from the pool where it could not be kept."""
    from . import main

    rec = load(job_id) if _ID.fullmatch(job_id) else None
    if rec is None:
        job = main.POOL.jobs.get(main._job_id(job_id)) if _ID.fullmatch(job_id) else None
        if job is None or job.get("kind") != "newpoint":
            raise HTTPException(404, "unknown assessment")
        if job["status"] in ("queued", "running"):
            raise HTTPException(409, "still running")
        if not job.get("record"):
            raise HTTPException(404, "unknown assessment")
        rec = job["record"]
    seal = _seal_of(rec["id"])
    return {**rec, **({"seal": seal} if seal else {})}


def _file_name(rec: dict, what: str) -> str:
    return f"KAP-NP-{str(rec['id']).upper()}_{what}"


@router.delete("/newpoint/{job_id}")
def cancel(job_id: str) -> dict:
    from . import main

    job = _job(job_id)
    status = main.POOL.cancel(job["id"])
    if status != "cancelled":
        raise main.api_error(409, "already_finished")
    return {"id": job["id"], "status": status}
