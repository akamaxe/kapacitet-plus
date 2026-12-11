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
    # its files are the contract's of a medium-voltage network, which check as one
    files = c.get(f"/api/v1/templates/{templates.MV_TEMPLATE}").json()["files"]
    assert sorted(files) == ["buses", "customers", "lines", "transformer"] and "peak_kw" in files["customers"]
    assert c.post("/api/v1/check", json={"files": files}).json()["medium_voltage"] is True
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


def test_the_network_editor_reads_a_medium_voltage_project_as_the_contracts_tables(api, monkeypatch):
    """The medium-voltage example is built from pandapower and has no files of its own: the network
    editor still gets it as the contract's tables (GET /network/tables), its connection points with a
    peak and no fuse, so what it draws is checked as a medium-voltage network."""
    c, ds = api
    rec = ds.create_mv("Matarledning 20 kV", templates.MV_TEMPLATE)
    monkeypatch.setenv("KAPACITET_DATASET", rec["id"])
    got = c.get("/api/v1/network/tables")
    assert got.status_code == 200, got.text
    doc = got.json()
    assert doc["medium_voltage"] is True and doc["synthetic"] is True and doc["name"] == "Matarledning 20 kV"
    tables = doc["tables"]
    assert float(tables["transformer"]["rows"][0]["vn_lv_kv"]) == 20.0
    assert "peak_kw" in tables["customers"]["columns"] and "fuse_a" not in tables["customers"]["columns"]
    assert all(float(row["peak_kw"]) > 0 for row in tables["customers"]["rows"])
    # written back as files they are the template's own, which the check reads as medium voltage
    files = c.get(f"/api/v1/templates/{templates.MV_TEMPLATE}").json()["files"]
    assert {name: len(t["rows"]) for name, t in tables.items()} == {
        name: len(text.strip().splitlines()) - 1 for name, text in files.items()}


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


# ------------------------------------------------------------------------------ a DSO's network, by the contract

def test_a_medium_voltage_network_is_checked_as_one():
    """The contract's four files with a supply transformer (secondary 1 kV or more): a medium-voltage
    network, whose points need their peak_kw and no fuse, and whose cables have no default."""
    import copy

    from kapacitet.grid import mv_example
    from kapacitet.importer.validate import validate

    tables = mv_example.contract_tables()
    report = validate(tables)
    assert report.usable and report.medium_voltage, report.text()
    codes = {f.code for f in report.findings}
    assert "medium_voltage_network" in codes and not codes & {"fuse_rating", "phase_not_recorded", "footprint_column"}
    assert report.to_dict()["medium_voltage"] is True

    def errors(change, **kwargs) -> set[str]:
        bad = copy.deepcopy(tables)
        change(bad)
        return {f.code for f in validate(bad, **kwargs).errors}

    assert "required_blank" in errors(lambda t: t["customers"].__setitem__("peak_kw", [None] + list(t["customers"]["peak_kw"][1:])))
    assert "mv_peak_not_positive" in errors(lambda t: t["customers"].__setitem__("peak_kw", [0.0] + list(t["customers"]["peak_kw"][1:])))
    no_data = ["r_ohm_per_km", "x_ohm_per_km", "c_nf_per_km", "max_i_ka"]
    assert "cable_type_unknown_mv" in errors(lambda t: t.__setitem__("lines", t["lines"].drop(columns=no_data)),
                                             default_cable=True)
    # voltages written in volts: still a medium-voltage network, told its units, not that its points lack a fuse
    volts = copy.deepcopy(tables)
    volts["transformer"]["vn_lv_kv"], volts["transformer"]["vn_hv_kv"] = 20000.0, 110000.0
    r = validate(volts)
    assert r.medium_voltage and {f.code for f in r.errors} == {"transformer_voltage_units"}


def test_an_imported_medium_voltage_network_is_written_as_the_example_is(tiny_processed, tmp_path):
    """The benchmark written as the contract's files and imported gives what the example's own build
    writes: the same points, peaks and hourly load; its network is said to be the DSO's, its load shapes
    synthetic."""
    from kapacitet.grid import mv_example

    imp = tmp_path / "import"
    imp.mkdir()
    for name, df in mv_example.contract_tables().items():
        df.to_csv(imp / f"{name}.csv", index=False)
    example = mv_example.build(tmp_path / "example", tiny_processed.parent, list(YEARS), YEARS[-1])
    imported = mv_example.build_imported(tmp_path / "imported", tiny_processed.parent, list(YEARS), YEARS[-1], imp,
                                         title="Nätbolagets 20 kV")
    assert imported["medium_voltage"] and imported["synthetic"] is False and imported["load_synthetic"] is True
    assert example["synthetic"] is True and imported["site"] == "Nätbolagets 20 kV"
    assert (imported["customers"], imported["lines"], imported["buses"]) == (example["customers"], example["lines"], example["buses"])
    assert sorted(p["peak_kw"] for p in imported["points"]) == pytest.approx(sorted(p["peak_kw"] for p in example["points"]))
    for y in YEARS:
        a = np.load(tmp_path / "example" / "processed" / "households" / f"metered_{y}.npy")
        b = np.load(tmp_path / "imported" / "processed" / "households" / f"metered_{y}.npy")
        assert a.shape == b.shape and np.allclose(np.sort(a.sum(axis=1)), np.sort(b.sum(axis=1)), rtol=1e-5)


def test_a_medium_voltage_contract_makes_a_medium_voltage_project(api):
    from kapacitet.grid import mv_example
    from kapacitet.study.config import load

    c, ds = api
    files = {name: df.to_csv(index=False) for name, df in mv_example.contract_tables().items()}
    checked = c.post("/api/v1/check", json={"files": files}).json()
    assert checked["usable"] and checked["medium_voltage"] is True
    r = c.post("/api/v1/datasets", json={"name": "Nätbolagets 20 kV", "files": files, "quick": True, "origin": {"kind": "csv"}})
    assert r.status_code == 200, r.text
    rec = r.json()
    assert rec["kind"] == "mv" and [s["name"] for s in rec["steps"]] == list(ds.MV_STEPS)
    assert rec["report"]["medium_voltage"] is True and sorted(p.name for p in (ds.folder(rec["id"]) / "import").iterdir()) == [
        "buses.csv", "customers.csv", "lines.csv", "transformer.csv"]
    got = load(ds.folder(rec["id"]) / "study.toml").overrides()
    assert got["v_min_pu"] == 0.95 and got["mv_voltage_band_pu"] == [1.02, 1.04]
    done = ds.build(rec["id"], steps={s: (lambda s=s: {"note": s}) for s in ds.MV_STEPS})
    assert done["status"] == "ready"


def test_an_imported_network_takes_the_same_capacity_at_each_bus_as_the_example(mv_folder, tiny_processed, tmp_path):
    """The benchmark imported by the contract: each bus takes the same new generation and load in every
    hour as the example's own build (the same network, from its cables' electrical data)."""
    from kapacitet import cache
    from kapacitet.config import set_overrides
    from kapacitet.engine import mv
    from kapacitet.grid import mv_example

    _, example = mv_folder
    imp = tmp_path / "import"
    imp.mkdir()
    for name, df in mv_example.contract_tables().items():
        df.to_csv(imp / f"{name}.csv", index=False)
    folder = tmp_path / "data"
    mv_example.build_imported(folder, tiny_processed.parent, list(YEARS), YEARS[-1], imp)
    limits = {k: v for k, (v, _unit) in templates.MV_LIMITS.items()}
    with processed_at(folder / "processed", YEARS):
        set_overrides(limits, layer="study")
        cache.clear_all()
        try:
            doc = mv.compute(quick=False)
        finally:
            set_overrides(None, layer="study")
            cache.clear_all()
    assert doc["synthetic"] is False and doc["trafo_kva"] == example["trafo_kva"]

    def by_distance(rows):
        return sorted((round(r["dist_m"]), r["generation_kw"], r["load_kw"]) for r in rows)

    for a, b in zip(by_distance(doc["buses"]), by_distance(example["buses"]), strict=True):
        assert a[0] == b[0] and a[1] == pytest.approx(b[1], rel=0.01, abs=5.0) and a[2] == pytest.approx(b[2], rel=0.01, abs=5.0)
