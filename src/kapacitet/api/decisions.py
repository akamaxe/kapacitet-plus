"""The DSO's recent decisions set against the hourly study, over HTTP (engine/decisions.py; V3 of the
review of 8-12-2026).

    POST /decisions          a decisions file (CSV text): checked at once, then each request assessed as
                             the application assesses one today, in the evaluations' pool; follow it
                             with GET /decisions/job/{id}/events (SSE)
    GET  /decisions          the last comparison kept for this project (data/requests/decisions.json)
    GET  /decisions.csv      the same as a table, in Excel's Swedish dialect

It writes in data/requests/ only, the API's first place to write: the last comparison, replaced by the
next. Each request takes a few seconds, so a comparison has a time allowed by its size.
"""

from __future__ import annotations

import json
import time
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/v1", tags=["decisions"])
FILE = "decisions.json"
SECONDS_PER_REQUEST = 30.0


class DecisionsIn(BaseModel):
    csv: str = Field(..., min_length=1, max_length=500_000, description="the decisions file, as CSV text")
    name: str = Field("", max_length=200, description="the file's name, kept with the comparison")


def _path():
    from .. import paths

    return paths.DATA / "requests" / FILE


@router.post("/decisions")
def start(body: DecisionsIn) -> dict:
    from ..engine import decisions
    from ..engine.scenario import customers
    from .. import dso
    from . import jobs, main

    try:
        rows, problems = decisions.read(body.csv, customers())
    except decisions.DecisionsError as exc:
        raise HTTPException(422, {"code": exc.code, "message": str(exc), "params": exc.params}) from exc
    situation = main.published_situation(dso.load().inbox_baseline)

    def assess(d) -> dict:
        r = d.request
        req = main.RequestIn(cid=d.cid, pv_kwp=r["pv_kwp"], pv_kw_ac=r["pv_kw_ac"], ev_kw=r["ev_kw"], hp=r["hp"],
                             fuse_a=r["fuse_a"], baseline=situation)
        return main.evaluate_request(req, None)

    def work(job: dict, check) -> list[dict]:
        def emit(stage: str, payload: dict) -> None:
            job["events"].append({"stage": stage, "payload": payload, "t": time.time()})

        out = decisions.compare(rows, assess, emit=emit, check=check)
        check()
        doc = {**out, "problems": problems, "situation": situation, "file": body.name,
               "compared_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        from ..atomic import write_json_atomic

        p = _path()
        p.parent.mkdir(parents=True, exist_ok=True)
        write_json_atomic(p, doc)
        job["result"] = doc
        return [{"stage": "done", "payload": {"assessed": out["assessed"]}, "t": time.time()}]

    try:
        job = main.POOL.submit(uuid.uuid4().hex[:12], work, kind="decisions", request={"rows": len(rows)},
                               timeout_s=max(main.JOB_TIMEOUT_S, 60.0 + SECONDS_PER_REQUEST * len(rows)))
    except jobs.Busy as exc:
        raise HTTPException(429, {"code": "busy", "message": main.API_ERRORS["busy"].format(n=exc.waiting),
                                  "params": {"n": exc.waiting}}, headers={"Retry-After": "5"}) from exc
    return {"id": job["id"], "rows": len(rows), "problems": problems,
            "events": f"/api/v1/decisions/job/{job['id']}/events", "result": "/api/v1/decisions"}


@router.get("/decisions/job/{job_id}/events")
async def events(job_id: str):
    from . import main

    job = main.POOL.jobs.get(main._job_id(job_id))
    if job is None or job.get("kind") != "decisions":
        raise HTTPException(404, "unknown comparison")
    return main._stream(main.POOL.jobs, job["id"], float(job.get("timeout_s") or main.JOB_TIMEOUT_S))


@router.get("/decisions")
def last() -> JSONResponse:
    p = _path()
    if not p.is_file():
        raise HTTPException(404, {"code": "decisions_none", "message": "no comparison with the DSO's decisions yet",
                                  "params": {}})
    return JSONResponse(json.loads(p.read_text(encoding="utf-8")))


@router.get("/decisions.csv")
def last_csv() -> Response:
    from ..engine import decisions

    p = _path()
    if not p.is_file():
        raise HTTPException(404, "no comparison yet")
    return Response(decisions.table_bytes(json.loads(p.read_text(encoding="utf-8"))), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="decisions_compared.csv"'})
