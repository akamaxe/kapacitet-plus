"""A medium-voltage project in the app (V5 of the review of 8-12-2026), without data: made from its
example network through the API, built in two steps, its limits the project's own, and its studies
(engine/mv.py) each 20 kV bus's capacity, verified in every hour, which the API serves."""
from __future__ import annotations

import json

import numpy as np
import pytest

from conftest import processed_at, synthetic_profiles
from kapacitet.importer import templates

YEARS = synthetic_profiles.YEARS


@pytest.fixture()
def api(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from kapacitet import datasets as ds
    from kapacitet.api import main

    monkeypatch.setattr(ds, "DATASETS", tmp_path / "datasets")
    monkeypatch.setattr(ds, "HOME", tmp_path)
    monkeypatch.setattr(ds, "launch", lambda *a, **k: 0)      # no build process in a test
    with TestClient(main.app) as c:
        yield c, ds


def test_the_example_makes_a_medium_voltage_project_with_its_own_limits(api):
    from kapacitet.study.config import load

    c, ds = api
    listed = {t["id"]: t for t in c.get("/api/v1/templates").json()["templates"]}
    mv = listed[templates.MV_TEMPLATE]
    assert mv["medium_voltage"] is True and mv["kv"] == 20.0 and mv["trafo_kva"] == 25000.0
    assert c.get(f"/api/v1/templates/{templates.MV_TEMPLATE}").json()["files"] == {}
    r = c.post("/api/v1/datasets", json={"name": "Matarledning 20 kV", "files": {}, "quick": True,
                                         "origin": {"kind": "template", "template": templates.MV_TEMPLATE}})
    assert r.status_code == 200, r.text
    rec = r.json()
    assert rec["kind"] == "mv" and [s["name"] for s in rec["steps"]] == list(ds.MV_STEPS)
    assert rec["origin"]["medium_voltage"] is True and rec["origin"]["synthetic"] is True
    study = load(ds.folder(rec["id"]) / "study.toml")
    got = study.overrides()
    assert got["v_min_pu"] == 0.95 and got["v_max_pu"] == 1.05 and got["mv_voltage_band_pu"] == [1.02, 1.04]
    assert got["voltage_resolution_margin"] == "fixed" and got["v_margin_pu"] == 0.0
    assert all(o.source == templates.MV_LIMITS_SOURCE for o in study.assumptions.values())


def test_a_medium_voltage_build_has_two_steps_and_no_envelope_part(api):
    c, ds = api
    rec = ds.create_mv("MT", templates.MV_TEMPLATE)
    done = ds.build(rec["id"], steps={s: (lambda s=s: {"note": s}) for s in ds.MV_STEPS})
    assert done["status"] == "ready" and [s["name"] for s in done["steps"]] == ["import", "compute"]
    with pytest.raises(ds.DatasetError) as err:
        ds.build(rec["id"], part="envelopes")
    assert err.value.code == "not_for_mv"
    with pytest.raises(ds.DatasetError):
        ds.create_mv("x", "dickert-short")                    # a low-voltage example is no medium-voltage project


@pytest.fixture(scope="module")
def mv_folder(tiny_processed, tmp_path_factory):
    from kapacitet import cache
    from kapacitet.config import set_overrides
    from kapacitet.engine import mv
    from kapacitet.grid import mv_example

    folder = tmp_path_factory.mktemp("mvproject") / "data"
    mv_example.build(folder, tiny_processed.parent, list(YEARS), YEARS[-1])
    limits = {k: v for k, (v, _unit) in templates.MV_LIMITS.items()}
    with processed_at(folder / "processed", YEARS):
        set_overrides(limits, layer="study")
        cache.clear_all()
        try:
            doc = mv.compute(quick=False)
            yield folder, doc
        finally:
            set_overrides(None, layer="study")
            cache.clear_all()


def test_each_bus_capacity_holds_in_every_hour_and_a_little_more_does_not(mv_folder):
    from kapacitet.engine import mv, newpoint
    from kapacitet.engine import request as rq
    from kapacitet.engine.run import background_masks
    from test_newpoint import _worse_hours

    folder, doc = mv_folder
    assert mv.is_medium_voltage() and doc["years"] == list(YEARS) and doc["mv_band_pu"] == [1.02, 1.04]
    assert doc["limits"]["v_min_pu"] == 0.95 and doc["trafo_kva"] == 25000.0 and doc["synthetic"] is True
    rows = doc["buses"]
    base = rq.model_at(1.02)
    assert {r["bus"] for r in rows} == {c["bus"] for c in newpoint.candidates(base)} and len(rows) >= 9
    assert all(r["generation_kw"] >= 0 and r["load_kw"] >= 0 for r in rows)
    # the bus with the most room for load: what every hour takes, verified on its own, and 5 % more breaks
    row = max(rows, key=lambda r: r["load_kw"])
    hp, ev = background_masks(base.C)
    point = newpoint.NewPoint(at_bus=row["bus"], service_m=mv.SERVICE_M, service_type=mv.SERVICE, fuse_a=mv.FUSE_A,
                              load_kw=1.0, annual_kwh=0.0, bus_itself=True)
    ext = newpoint.extend(base, point)
    ctx = rq.Context(rq.band_name("existing", 1.02))

    def pq(y):
        return ctx.pq(base, y, hp, ev)

    assert _worse_hours(ext, "import", YEARS, pq, row["load_kw"], point, household_on=False) == 0
    if row["load_kw"] < 25_000.0 - 1:
        assert _worse_hours(ext, "import", YEARS, pq, row["load_kw"] * 1.05 + 1.0, point, household_on=False) > 0
    # the binding of a figure below the transformer's rating names a limit
    assert row["load_binding"] is None or row["load_binding"]["reason_code"]
    meta = json.loads((folder / "processed" / "results" / "meta.json").read_text(encoding="utf-8"))
    assert meta["medium_voltage"] is True and meta["years"] == list(YEARS)
    _ = np  # numpy is the engine's own


def test_the_server_reads_a_medium_voltage_folder_as_such(mv_folder):
    from fastapi.testclient import TestClient

    from kapacitet.api import main

    folder, doc = mv_folder
    with TestClient(main.app) as c:
        health = c.get("/api/v1/health").json()
        assert health["parts"]["results"]["ready"] is True and health["results_ready"] is True
        assert health["parts"]["envelopes"]["not_applicable"] is True
        assert c.get("/api/v1/meta").json()["dataset"]["medium_voltage"] is True
        served = c.get("/api/v1/mv-capacity").json()
        assert served["data"]["buses"] == doc["buses"] and served["provenance"]
        places = c.get("/api/v1/newpoint/places").json()
        assert places["medium_voltage"] is True and places["max_kw"] == 25000.0
        assert places["defaults"]["service_type"] == mv_service() and places["defaults"]["annual_kwh"] == 0.0


def mv_service() -> str:
    from kapacitet.api.newpoint import MV_SERVICE

    return MV_SERVICE
