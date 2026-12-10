"""Study › Run: the capacity of the network in use, computed again from the app.

    GET  /run           what the last run did, or what the running one is doing: the stages done,
                        how long it has run, how long the last one of its kind took, its last lines
    POST /run           start one: `kapacitet compute` in a process of its own, in this server's
                        data folder, with the criteria as they stand now
    POST /run/cancel    stop it

Changing the DSO's method used to end at a command to type (finding U10 of the review of
8-12-2026). A run is that command and nothing more: nothing is computed in the server's own process.
It computes the capacity part, and the envelope studies too where the folder has them, so that no
part is left behind an older capacity (as a project's own rebuild does, datasets.build). The network
and its profiles are not touched: a change of the network is a new build of the project.

Its record is data/requests/run.json and its log run.log, in the API's first place to write. The
server goes on answering from what it has read while the run writes (every result file is replaced
whole, atomic.py). When the run ends the server forgets what it had read: under the supervisor it
starts again, as after a bundle was loaded; without one it empties its caches. A run that fails or
is stopped half-way leaves the files of the stages it finished beside the older ones of the rest,
and its record says so (`incomplete`) until a run ends well.
"""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

from fastapi import APIRouter
from pydantic import BaseModel, Field

from .. import cache, procs
from .. import datasets as ds
from ..paths import ROOT
from . import records

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1", tags=["run"])

RECORD, LOG = "run.json", "run.log"
WORKERS = 2
STARTED = time.time()              # when this server process began: what it read is no older than this
# The stages a computation logs as done (engine/run.py: "<label> done (N s)"), by part and in the
# order it runs them. tests/test_run_api.py keeps them in step with the engine's own lines.
STAGES = {
    "capacity": ("nodal HC", "orders", "hourly deployment", "request baselines", "tornado", "consumption capacity",
                 "phase cost"),
    "envelopes": ("showcase", "curve", "risk", "2030 scenarios", "MV band", "foresight", "intraday replica",
                  "over-installation", "operation"),
}
DONE = re.compile(r"kapacitet\.engine\.run: (.+?) done \(\d+ s\)")
ERRORS = {
    "run_running": "a run of this project is already computing",
    "run_not_running": "no run of this project is computing",
    "run_building": "this project is being built: a run can start when its build has ended",
    "run_no_network": "this project has no network yet, so there is nothing to compute",
}
_LOCK = threading.Lock()


def slug(label: str) -> str:
    """A stage's key for the interface: "MV band" is mv_band."""
    return re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")


def _refusal(status: int, code: str, **params):
    from .main import api_error

    return api_error(status, code, **params)


def _folder() -> Path:
    return records.folder()


def _read() -> dict:
    path = _folder() / RECORD
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    except (OSError, ValueError):
        return {}


def _write(rec: dict) -> dict:
    _folder().mkdir(parents=True, exist_ok=True)
    procs.write_json(_folder() / RECORD, rec)
    return rec


def _log_text() -> str:
    path = _folder() / LOG
    try:
        return path.read_bytes()[-200_000:].decode("utf-8", errors="replace") if path.is_file() else ""
    except OSError:
        return ""


def parts_now() -> list[str]:
    """What a run computes: the capacity, and the envelope studies where the folder has them and the
    study criteria allow them (`envelopes_held`)."""
    from ..engine import run as engine

    return ["capacity"] + (["envelopes"] if "envelopes" in engine.parts_on_disk() and not envelopes_held() else [])


def envelopes_held() -> bool:
    """Whether the study criteria keep a run from the envelope studies: they are computed with the
    inverters at cos φ 1 only (engine/doe.py), so a profile that requires a power factor of them
    computes the capacity alone, and the folder's envelope studies stay as an earlier run left them.
    Read from the profile's file: the server's own values are those of its start."""
    from .. import method_profile as mp

    try:
        return mp.load().pv_power_factor < 1.0
    except (OSError, ValueError):
        return False


# both parts together, in the order engine/run.py runs them (compute_all, then compute_extra)
BOTH = ("nodal HC", "orders", "showcase", "curve", "risk", "hourly deployment", "request baselines", "2030 scenarios",
        "tornado", "MV band", "foresight", "intraday replica", "over-installation", "consumption capacity", "phase cost",
        "operation")


def stages_of(parts: list[str]) -> list[str]:
    """The stages of a run of `parts`, as keys, in the order the engine runs them."""
    return [slug(s) for s in (BOTH if "envelopes" in parts else STAGES["capacity"])]


def command(parts: list[str], quick: bool) -> list[str]:
    cmd = ["compute", "--workers", str(WORKERS)]
    if "envelopes" not in parts:
        cmd += ["--part", "capacity"]
    if quick:
        cmd.append("--quick")
    return cmd


def default_quick() -> bool:
    """A run is of the kind the project's results are: every weather year for the reference network
    and for a project built that way, one year for a project built in quick mode."""
    from .. import paths

    try:                                   # what the last computation here wrote of itself
        meta = json.loads(paths.processed_ro("results", "meta.json").read_text(encoding="utf-8"))
        if "quick" in meta:
            return bool(meta["quick"])
    except (OSError, ValueError):
        pass
    current = ds.current()
    if current == ds.REFERENCE:
        return False
    try:
        return bool(ds.record(current).get("quick"))
    except ds.DatasetError:
        return False


def _kind(rec: dict) -> str:
    return f"{'quick' if rec.get('quick') else 'full'}:{'+'.join(rec.get('parts') or ['capacity'])}"


def _refresh() -> None:
    """Forget what this process read of the results a run has just replaced: a restart under the
    supervisor (the record says "auto"), the caches emptied without one ("caches")."""
    if os.environ.get("KAPACITET_SUPERVISED") == "1":
        ds.restart_soon(1.0)
    else:
        cache.clear_all()


def _settle(rec: dict, code: int | None) -> dict:
    """The record of a run whose process has ended: how it ended, how long it took and what it
    left. `code` is the process's exit code when this server saw it end; None when it ended while no
    server was watching, and then the log says whether the computation finished."""
    text = _log_text()
    finished = "compute finished in" in text
    done = [slug(m) for m in DONE.findall(text)]
    state = rec.get("state")
    if state == "running":
        state = "done" if (code == 0 if code is not None else finished) else "failed"
    rec.update(state=state, pid=None, finished=procs.now(), exit=code,
               seconds=round(time.time() - float(rec.get("at") or time.time()), 1),
               incomplete=state != "done" and bool(done))
    if state == "done":
        rec.setdefault("took", {})[_kind(rec)] = rec["seconds"]
        try:
            from ..report import build as report

            kept = report.archived()
            rec["report"] = kept[0]["number"] if kept else None
        except Exception:                 # the report is a by-product: a run is not failed by it
            rec["report"] = None
        current = ds.current()
        if current != ds.REFERENCE:
            # the project's record says what its results are: how they were computed, and which parts
            try:
                own = ds.record(current)
                own.update(quick=bool(rec.get("quick")), parts=list(rec.get("parts") or ["capacity"]))
                ds._save(own)
            except ds.DatasetError:
                pass
    else:
        tail = [line for line in text.splitlines() if line.strip()][-1:]
        rec["error"] = tail[0][-300:] if tail and state == "failed" else None
    # what this server read before the run ended is older than the results now on disk; a server
    # that started after the run's last line has read nothing older
    try:
        ended = (_folder() / LOG).stat().st_mtime
    except OSError:
        ended = time.time()
    stale = state == "done" and STARTED < ended
    rec["refreshed"] = "auto" if stale and os.environ.get("KAPACITET_SUPERVISED") == "1" else "caches" if stale else None
    _write(rec)
    if stale:
        _refresh()
    return rec


def _watch(proc: subprocess.Popen) -> None:
    code = proc.wait()
    with _LOCK:
        rec = _read()
        if rec.get("pid") == proc.pid:
            _settle(rec, code)
            log.info("run ended with code %s", code)


def state() -> dict:
    """The run as GET /run gives it."""
    with _LOCK:
        rec = _read()
        if rec.get("state") == "running" and not procs.alive(int(rec.get("pid") or 0)):
            rec = _settle(rec, None)       # it ended while no server was watching
    parts = list(rec.get("parts") or parts_now())
    stages = stages_of(parts)
    running = rec.get("state") == "running"
    text = _log_text() if rec else ""
    done = [s for s in dict.fromkeys(slug(m) for m in DONE.findall(text)) if s in stages]
    quick = bool(rec.get("quick")) if rec else default_quick()
    kind = _kind({"quick": quick, "parts": parts})
    try:
        can_code = _why_not()
    except Exception:                      # a folder that cannot be read: the start says why
        can_code = "run_no_network"
    return {
        "state": rec.get("state") or "idle", "quick": quick, "parts": parts,
        "started": rec.get("started"), "finished": rec.get("finished"), "seconds": rec.get("seconds"),
        "elapsed_s": round(time.time() - float(rec["at"]), 1) if running and rec.get("at") else None,
        "expected_s": (rec.get("took") or {}).get(kind),
        "stages": {"all": stages, "done": done},
        "incomplete": bool(rec.get("incomplete")), "error": rec.get("error"), "report": rec.get("report"),
        "refreshed": rec.get("refreshed"),
        "log": [line for line in text.splitlines() if line.strip()][-8:] if running or rec.get("state") == "failed" else [],
        "command": "python -m kapacitet " + " ".join(command(parts_now(), default_quick())),
        "default_quick": default_quick(), "envelopes": "envelopes" in parts_now(),
        # the folder has envelope studies this run will not compute again (cos φ below 1)
        "envelopes_held": envelopes_held(),
        "can": {"ok": can_code is None, "code": can_code},
    }


def _why_not() -> str | None:
    """The code of what stops a run from starting now, or None."""
    from .. import paths

    rec = _read()
    if rec.get("state") == "running" and procs.alive(int(rec.get("pid") or 0)):
        return "run_running"
    current = ds.current()
    if current != ds.REFERENCE and ds.building(current):
        return "run_building"
    if not paths.processed_ro("grid", "customers.parquet").is_file():
        return "run_no_network"
    return None


class RunIn(BaseModel):
    quick: bool | None = Field(None, description="one weather year and fewer adoption orders; by default, as the "
                                                 "project's results are")


@router.get("/run")
def get_run() -> dict:
    return state()


@router.post("/run")
def start_run(body: RunIn | None = None) -> dict:
    """Compute the capacity of the network in use again, with the criteria as they stand now."""
    with _LOCK:
        code = _why_not()
        if code:
            raise _refusal(409, code)
        quick = default_quick() if body is None or body.quick is None else bool(body.quick)
        parts = parts_now()
        cmd = [sys.executable, "-m", "kapacitet", *command(parts, quick)]
        env = {**os.environ, "PYTHONUNBUFFERED": "1"}
        env.pop("KAPACITET_SUPERVISED", None)
        kwargs: dict = {}
        if sys.platform == "win32":
            kwargs["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]
        else:
            kwargs["start_new_session"] = True
        _folder().mkdir(parents=True, exist_ok=True)
        with open(_folder() / LOG, "wb") as out:           # a run's log is its own: the last one's goes
            proc = subprocess.Popen(cmd, cwd=str(ROOT), env=env, stdout=out, stderr=subprocess.STDOUT,
                                    stdin=subprocess.DEVNULL, **kwargs)
        took = (_read().get("took") or {})
        _write({"state": "running", "pid": proc.pid, "started": procs.now(), "at": time.time(), "quick": quick,
                "parts": parts, "took": took, "command": " ".join(cmd[1:])})
        threading.Thread(target=_watch, args=(proc,), name="kapacitet-run", daemon=True).start()
    return state()


@router.post("/run/cancel")
def cancel_run() -> dict:
    """Stop the run and every process it started. The stages it had finished stay written."""
    with _LOCK:
        rec = _read()
        pid = int(rec.get("pid") or 0)
        if rec.get("state") != "running" or not procs.alive(pid):
            raise _refusal(409, "run_not_running")
        rec["state"] = "cancelled"
        _write(rec)
        procs.kill_tree(pid)
        _settle(rec, None)
    return state()
