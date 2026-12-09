"""The hourly study's deployment (engine/hourly.py), which the capacity screen and the map show where
the envelopes are off: the order whose hourly capacity is the median, the houses each study connects,
its year without control and what the next house would break. On the tiny grid, without data."""

from __future__ import annotations

import json
import shutil

import pytest
from fastapi.testclient import TestClient

from conftest import processed_at, synthetic_profiles


@pytest.fixture(scope="module")
def deployment(tiny_processed, tmp_path_factory):
    """A copy of the tiny grid's folder with its capacity computed for three orders, and the
    hourly deployment of it; the copy keeps the shared folder as it was."""
    from kapacitet.config import A
    from kapacitet.engine import hourly, run

    folder = tmp_path_factory.mktemp("hourly") / "processed"
    shutil.copytree(tiny_processed, folder)
    with processed_at(folder, synthetic_profiles.YEARS):
        _, summary = run.capacity(synthetic_profiles.YEARS, 3, A("z_star_pct"), workers=1)
        doc, state = hourly.compute(summary)
        yield folder, summary, doc, state


def test_the_median_order_of_the_hourly_study_is_taken(deployment):
    from kapacitet.engine import hourly

    _, summary, doc, _ = deployment
    kws = sorted(r["timeseries"]["kw_ac"] for r in summary["per_order"])
    picked = next(r for r in summary["per_order"] if r["order"] == doc["order"])
    assert picked["timeseries"]["kw_ac"] == kws[len(kws) // 2]
    assert hourly.pick({"per_order": []}) is None


def test_the_deployment_names_each_studys_houses_and_breaks_no_limit(deployment):
    _, _, doc, _ = deployment
    ms, mts = doc["static_adopters"], doc["timeseries_adopters"]
    assert len(doc["static_cids"]) == ms and len(doc["hourly_cids"]) == mts - ms
    assert not set(doc["static_cids"]) & set(doc["hourly_cids"])
    # the hourly study's own count: no hour of the reference year above a limit, without control
    assert doc["verification"]["violation_hours"] == 0
    assert doc["timeseries_kw_ac"] >= doc["static_kw_ac"]


def test_the_next_house_says_the_limit_it_breaks(deployment):
    _, _, doc, _ = deployment
    nxt = doc["next"]
    if doc["timeseries_adopters"] >= doc["customers"]:
        assert nxt == {"fits_all": True}
    else:
        assert nxt["fits_all"] is False and nxt["adopters"] == doc["timeseries_adopters"] + 1
        assert nxt["hours"] > 0 and nxt["binding"] in ("trafo", "line", "voltage")
        assert nxt["counts"][nxt["binding"]] == max(nxt["counts"].values())


def test_it_is_written_where_asked(deployment, tmp_path):
    from kapacitet.engine import hourly

    folder, _, doc, state = deployment
    with processed_at(folder, synthetic_profiles.YEARS):
        where = hourly.write(doc, state, tmp_path / "cache")
    assert {p.name for p in where.values()} == {"hourly.json", "state_hourly.json", "state_hourly.bin",
                                                 "state_hourly_static.json", "state_hourly_static.bin",
                                                 "report_data.json"}
    written = json.loads(where["doc"].read_text(encoding="utf-8"))
    assert written["order"] == doc["order"] and "_report" not in written        # the report's tables: their own file
    assert json.loads(where["hourly.json"].read_text(encoding="utf-8"))["name"] == "hourly"
    assert json.loads(where["hourly_static.json"].read_text(encoding="utf-8"))["name"] == "hourly_static"
    assert doc["static_violation_hours"] == 0


def test_the_reports_tables_are_the_deployments_own_year(deployment):
    """results/report_data.json: what a capacity report prints of the deployment is computed with it,
    so the report computes nothing and each figure can be held against the state it came from."""
    import numpy as np

    from kapacitet.engine import hourly
    from kapacitet.timeindex import hours_in_year

    folder, _, doc, state = deployment
    (res, v, arr), _ = state
    rep = doc["_report"]
    H = hours_in_year(doc["year"])
    assert rep["year"] == doc["year"] and rep["hours"] == H and rep["mv_pu"] == doc["binding_mv_pu"]
    assert rep["timeseries_adopters"] == doc["timeseries_adopters"]
    trafo = np.asarray(res.trafo_loading, dtype=float)
    t = rep["transformer"]
    grid = np.asarray(t["loading_grid_pct"])
    assert grid.shape == (24, H // 24) and grid.max() == pytest.approx(trafo.max(), abs=0.01)
    assert t["busiest"]["hour"] == int(np.argmax(trafo)) and t["busiest"]["loading_pct"] == pytest.approx(trafo.max())
    assert t["busiest"]["pv_kw"] == pytest.approx(float(np.asarray(arr["pv"], dtype=float)[:, t["busiest"]["hour"]].sum()))
    curve = t["duration"]["loading_pct"]
    assert len(curve) == hourly.DURATION_POINTS and curve[0] == pytest.approx(trafo.max(), abs=0.01)
    assert all(a >= b - 1e-9 for a, b in zip(curve, curve[1:]))                 # a duration curve falls
    assert t["hours_above_pct"]["100"] == int((trafo > 100).sum()) == 0
    # the feeders hold every customer and every kilowatt each study connects
    assert sum(f["customers"] for f in rep["feeders"]) == doc["customers"]
    assert sum(f["hourly_kw_ac"] for f in rep["feeders"]) == pytest.approx(doc["timeseries_kw_ac"])
    assert sum(f["static_kw_ac"] for f in rep["feeders"]) == pytest.approx(doc["static_kw_ac"])
    assert sum(f["hourly_houses"] for f in rep["feeders"]) == doc["timeseries_adopters"]
    # the most loaded sections and the highest voltages, with the hour they were reached
    loading = np.asarray(res.line_loading, dtype=float)
    top = rep["sections"]["top"]
    assert top[0]["loading_pct"] == pytest.approx(loading.max()) and len(top) <= hourly.TOP_SECTIONS
    assert [s["loading_pct"] for s in top] == sorted((s["loading_pct"] for s in top), reverse=True)
    assert len(rep["sections"]["max_loading_pct"]) == loading.shape[0] == len(rep["sections"]["line"])
    assert rep["voltages"]["top"][0]["voltage_pu"] == pytest.approx(doc["verification"]["by_end"][f"{rep['mv_pu']:.2f}"]["max_voltage_pu"])
    assert max(f["max_voltage_pu"] for f in rep["feeders"]) == pytest.approx(rep["voltages"]["top"][0]["voltage_pu"])
    assert len(rep["voltages"]["max_pu"]) == doc["customers"]


def test_the_server_computes_it_once_and_keeps_it_in_its_cache(deployment):
    """The reference network's published results predate the module: the server computes the
    deployment the first time it is asked, into requests/cache/hourly/, never into processed/."""
    from kapacitet.api.main import app

    folder, _, doc, _ = deployment
    with processed_at(folder, synthetic_profiles.YEARS):
        client = TestClient(app)
        r = client.get("/api/v1/hourly")
        assert r.status_code == 200, r.text
        assert r.json()["data"]["order"] == doc["order"]
        cache = folder.parent / "requests" / "cache" / "hourly"
        assert (cache / "hourly.json").exists() and not (folder / "results" / "hourly.json").exists()
        assert client.get("/api/v1/state/hourly").json()["name"] == "hourly"
        assert client.get("/api/v1/state/hourly_static").json()["name"] == "hourly_static"
        houses = [f["properties"] for f in client.get("/api/v1/network").json()["features"]
                  if f["properties"].get("layer") == "house"]
        status = {h["cid"]: h["hourly_status"] for h in houses}
        assert {c for c, s in status.items() if s == "static"} == set(doc["static_cids"])
        assert {c for c, s in status.items() if s == "hourly"} == set(doc["hourly_cids"])
