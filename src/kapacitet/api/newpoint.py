"""A new connection point over HTTP (engine/newpoint.py; findings U13 and V4 of the review of 8-12-2026).

    GET    /newpoint/places        the buses a new point can be connected at, the cable types and the defaults
    POST   /newpoint               start an assessment in the evaluations' pool (api/jobs.py), against the
                                   situation a request meets; follow it with GET /newpoint/{id}/events (SSE)
    GET    /newpoint/{id}          the answer, while the pool keeps it (15 minutes)
    DELETE /newpoint/{id}          stop a waiting or running one

An assessment solves every hour of the weather record at each end of the MV band with the new service
cable in the network, so it takes longer than a request: it has its own time allowed
(KAPACITET_NEWPOINT_TIMEOUT_S, 600 s by default) and takes one of the pool's slots. It writes nothing:
the answer lives in the pool's memory, as the synchronous /evaluate's does.
"""

from __future__ import annotations

import os
import time
import uuid

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/v1", tags=["newpoint"])
TIMEOUT_S = float(os.environ.get("KAPACITET_NEWPOINT_TIMEOUT_S", "600"))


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

    def engine_point(self):
        from ..engine.newpoint import NewPoint

        return NewPoint(**self.model_dump(exclude={"baseline"}))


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

    eng = main._engine()
    point = body.engine_point()
    biggest = max_kw(eng["model"])
    try:
        newpoint.validate(eng["model"], point)
        if max(point.pv_kw_ac, point.load_kw) > biggest + 1e-9:
            raise newpoint.NewPointError("size", max=round(biggest))
    except newpoint.NewPointError as exc:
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


@router.get("/newpoint/{job_id}")
def result(job_id: str) -> JSONResponse:
    import json

    from . import main

    job = _job(job_id)
    if job["status"] in ("queued", "running"):
        raise HTTPException(202, job["status"])
    if job["status"] == "cancelled":
        raise main.api_error(409, "cancelled")
    if job["status"] == "error":
        if job.get("refusal"):
            raise HTTPException(422, job["refusal"])
        raise HTTPException(500, job.get("error", "failed"))
    out = {"id": job["id"], "request": job.get("request"), **job["result"]}
    return JSONResponse(json.loads(json.dumps(out, default=main._json_default)))


@router.delete("/newpoint/{job_id}")
def cancel(job_id: str) -> dict:
    from . import main

    job = _job(job_id)
    status = main.POOL.cancel(job["id"])
    if status != "cancelled":
        raise main.api_error(409, "already_finished")
    return {"id": job["id"], "status": status}
