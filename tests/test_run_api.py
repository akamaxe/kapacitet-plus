"""Study > Run (api/run.py, finding U10 of the review of 8-12-2026): the capacity of the network in
use computed again from the app, in a process of its own.

Nothing is computed here: the process is a stand-in, and its log is written by the test. What is
checked is what the server does around it: the command it starts, the record it keeps, the stages
it reads from the log, how it ends a run, and what it refuses.
"""
from __future__ import annotations

import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

API = "/api/v1"


@pytest.fixture(scope="module")
def client():
    from kapacitet.api.main import app

    return TestClient(app)


class Proc:
    """A process that ends when the test says so."""

    pid = 4242

    def __init__(self):
        self.ended = threading.Event()
        self.code = 0

    def wait(self):
        self.ended.wait(10)
        return self.code


@pytest.fixture
def run(tmp_path, monkeypatch):
    """The run module writing in this test's folder, with a network to compute and a stand-in process."""
    from kapacitet import paths
    from kapacitet.api import run as mod

    grid = tmp_path / "processed" / "grid"
    grid.mkdir(parents=True)
    (grid / "customers.parquet").write_bytes(b"x")
    monkeypatch.setattr(mod, "_folder", lambda: tmp_path / "requests")
    monkeypatch.setattr(paths, "processed_ro", lambda *parts: (tmp_path / "processed").joinpath(*parts))
    monkeypatch.setattr(mod, "parts_now", lambda: ["capacity"])
    monkeypatch.delenv("KAPACITET_SUPERVISED", raising=False)
    started: dict = {"proc": Proc(), "cleared": 0}

    def popen(cmd, **kwargs):
        started.update(cmd=cmd, cwd=kwargs.get("cwd"), env=kwargs.get("env"))
        return started["proc"]

    monkeypatch.setattr(mod.subprocess, "Popen", popen)
    monkeypatch.setattr(mod.procs, "alive", lambda pid: pid == 4242 and not started["proc"].ended.is_set())
    monkeypatch.setattr(mod.cache, "clear_all", lambda: started.__setitem__("cleared", started["cleared"] + 1))
    started["log"] = tmp_path / "requests" / mod.LOG
    yield started
    started["proc"].ended.set()


def _wait(client, state: str) -> dict:
    import time

    for _ in range(200):
        out = client.get(f"{API}/run").json()
        if out["state"] == state:
            return out
        time.sleep(0.02)
    raise AssertionError(f"the run never became {state}: {out}")


def test_the_stages_read_from_the_log_are_the_engines_own_lines():
    """The progress is read from the lines the engine logs: a label renamed there must fail here,
    not leave the progress standing still."""
    from kapacitet.api import run as mod
    from kapacitet.engine import run as engine

    source = Path(engine.__file__).read_text(encoding="utf-8")
    for part, labels in mod.STAGES.items():
        for label in labels:
            assert f'"{label} done (' in source, (part, label)
    assert mod.stages_of(["capacity"]) == ["nodal_hc", "orders", "hourly_deployment", "request_baselines", "tornado",
                                           "consumption_capacity", "phase_cost"]
    both = mod.stages_of(["capacity", "envelopes"])
    assert both[:5] == ["nodal_hc", "orders", "showcase", "curve", "risk"] and both[-1] == "operation"
    assert len(both) == len(set(both)) == 16
    # every stage of either part, once, and in the order the engine's own source runs them
    assert set(mod.BOTH) == set(mod.STAGES["capacity"]) | set(mod.STAGES["envelopes"])
    extra = [label for label in mod.BOTH if label not in ("nodal HC", "orders", "showcase", "curve", "risk")]
    at = [source.index(f'"{label} done (') for label in extra]
    assert at == sorted(at), "the extra stages are listed in another order than engine/run.py runs them"


def test_a_run_is_the_command_in_its_own_process_and_says_how_far_it_is(client, run):
    idle = client.get(f"{API}/run").json()
    assert idle["state"] == "idle" and idle["can"] == {"ok": True, "code": None}
    assert idle["command"] == "python -m kapacitet compute --workers 2 --part capacity"
    r = client.post(f"{API}/run", json={"quick": True})
    assert r.status_code == 200, r.text
    assert run["cmd"][1:] == ["-m", "kapacitet", "compute", "--workers", "2", "--part", "capacity", "--quick"]
    assert "KAPACITET_SUPERVISED" not in run["env"]
    out = r.json()
    assert out["state"] == "running" and out["quick"] and out["stages"]["done"] == [] and out["elapsed_s"] is not None
    again = client.post(f"{API}/run", json={})
    assert again.status_code == 409 and again.json()["detail"]["code"] == "run_running"
    # the engine's own lines say which stages are done
    run["log"].write_text(
        "03:32:08 INFO kapacitet.engine.run: nodal HC done (3 s)\n"
        "03:40:00 INFO kapacitet.engine.run: orders done (475 s)\n"
        "03:40:10 INFO kapacitet.engine.run_extra: request baseline static (2 s)\n", encoding="utf-8")
    out = client.get(f"{API}/run").json()
    assert out["stages"]["done"] == ["nodal_hc", "orders"] and len(out["stages"]["all"]) == 7
    assert out["log"][-1].endswith("request baseline static (2 s)")
    # it ends well: the record says so, keeps how long this kind of run took, and the server forgets
    # what it had read of the older results
    with run["log"].open("a", encoding="utf-8") as f:
        f.write("03:50:00 INFO kapacitet.engine.run: compute finished in 1077 s\n")
    run["proc"].ended.set()
    done = _wait(client, "done")
    assert done["seconds"] is not None and done["expected_s"] == done["seconds"] and not done["incomplete"]
    assert done["refreshed"] == "caches" and run["cleared"] == 1 and done["log"] == []
    assert client.get(f"{API}/run").json()["can"]["ok"]


def test_a_run_that_fails_or_is_stopped_says_its_results_are_incomplete(client, run, monkeypatch):
    from kapacitet.api import run as mod

    client.post(f"{API}/run", json={})
    assert run["cmd"][-1] == "capacity"                              # the reference network: every weather year
    run["log"].write_text("03:32:08 INFO kapacitet.engine.run: nodal HC done (3 s)\nMemoryError\n", encoding="utf-8")
    run["proc"].code = 1
    run["proc"].ended.set()
    failed = _wait(client, "failed")
    assert failed["incomplete"] and failed["error"] == "MemoryError" and run["cleared"] == 0
    assert failed["log"][-1] == "MemoryError"
    # stopped by hand: every process it started is killed, and nothing is refreshed
    run["proc"] = Proc()
    client.post(f"{API}/run", json={})
    killed = []
    monkeypatch.setattr(mod.procs, "kill_tree", lambda pid: killed.append(pid) or run["proc"].ended.set() or True)
    stopped = client.post(f"{API}/run/cancel", json={})
    assert stopped.status_code == 200 and killed == [4242] and stopped.json()["state"] == "cancelled"
    assert run["cleared"] == 0
    gone = client.post(f"{API}/run/cancel", json={})
    assert gone.status_code == 409 and gone.json()["detail"]["code"] == "run_not_running"


def test_a_folder_without_a_network_has_nothing_to_run(client, run, tmp_path):
    (tmp_path / "processed" / "grid" / "customers.parquet").unlink()
    out = client.get(f"{API}/run").json()
    assert out["can"] == {"ok": False, "code": "run_no_network"}
    r = client.post(f"{API}/run", json={})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "run_no_network" and "cmd" not in run


def test_with_the_envelope_studies_on_disk_a_run_computes_both_parts(client, run, monkeypatch):
    from kapacitet.api import run as mod

    monkeypatch.setattr(mod, "parts_now", lambda: ["capacity", "envelopes"])
    out = client.post(f"{API}/run", json={"quick": False}).json()
    assert run["cmd"][1:] == ["-m", "kapacitet", "compute", "--workers", "2"]
    assert out["parts"] == ["capacity", "envelopes"] and len(out["stages"]["all"]) == 16
