"""A first medium-voltage case (V5 of the review of 8-12-2026), without data: pandapower's CIGRE MV
benchmark, feeder 1, built as a data folder (grid/mv_example.py) on the tiny grid's synthetic weather and
household pool, and a large connection assessed there as a new connection point is."""
from __future__ import annotations

import numpy as np
import pytest

from conftest import processed_at, synthetic_profiles
from kapacitet.config import set_overrides

YEARS = synthetic_profiles.YEARS
LIMITS = {"v_min_pu": 0.95, "v_max_pu": 1.05, "v_margin_pu": 0.0, "voltage_resolution_margin": "fixed",
          "mv_voltage_band_pu": [1.02, 1.04], "thermal_limit_pct": 100.0}


@pytest.fixture(scope="module")
def mv(tiny_processed, tmp_path_factory):
    from kapacitet import cache
    from kapacitet.engine import request as rq
    from kapacitet.engine.run import background_masks
    from kapacitet.grid import mv_example

    folder = tmp_path_factory.mktemp("mv") / "data"
    summary = mv_example.build(folder, tiny_processed.parent, list(YEARS), YEARS[-1])
    with processed_at(folder / "processed", YEARS):
        set_overrides(LIMITS, layer="study")
        cache.clear_all()
        try:
            for e in (1.02, 1.04):
                m = rq.model_at(e)
                hp, ev = background_masks(m.C)
                rq.precompute(m, rq.band_name("existing", e), YEARS, hp, ev)
            yield {"summary": summary, "hp": hp, "ev": ev, "base": rq.model_at(1.02)}
        finally:
            set_overrides(None, layer="study")
            cache.clear_all()


def test_the_benchmark_feeder_is_radial_at_20_kv_and_its_points_peak_where_the_benchmark_says(mv):
    from kapacitet.grid import mv_example
    from kapacitet.paths import processed_ro

    s, m = mv["summary"], mv["base"]
    assert s["synthetic"] and s["medium_voltage"] and s["customers"] == 9 and s["lines"] == 10
    assert set(m.net.bus["vn_kv"].round(1)) == {110.0, 20.0} and len(m.net.trafo) == 1
    assert float(m.pf.trafo_sn_mva) == 25.0
    # each point's highest hour of the reference year is the benchmark's peak there
    net = mv_example.network()
    peaks = net.load.groupby("bus")["p_mw"].sum() * 1000.0
    metered = np.load(processed_ro("households", f"metered_{YEARS[-1]}.npy"))
    for c, b in enumerate(m.cust["bus"]):
        assert metered[c].max() == pytest.approx(peaks[int(b)], rel=1e-5)


def test_a_large_connection_is_assessed_in_megawatts_and_holds_in_every_hour(mv):
    from kapacitet.engine import newpoint
    from kapacitet.engine import request as rq
    from test_newpoint import _worse_hours

    m = mv["base"]
    names = {str(m.net.bus.at[b, "name"]): int(b) for b in m.net.bus.index}
    # above 1 kV a new connection may share a bus that serves others
    assert names["Bus 11"] in {c["bus"] for c in newpoint.candidates(m)}
    point = newpoint.NewPoint(at_bus=names["Bus 11"], service_m=200.0, service_type="NA2XS2Y 1x240 RM/25 12/20 kV",
                              fuse_a=63.0, load_kw=2000.0, annual_kwh=0.0, export_profile="flat")
    out = newpoint.assess(point, mv["hp"], mv["ev"], newpoint.contexts_for("existing", [1.02, 1.04], band=True),
                          max_kw=25_000.0)
    c = out["consumption"]
    # a 63 A connection at 20 kV: its own phase voltage, not 230 V
    assert c["fuse_kva"] == pytest.approx(3 * 20_000 / np.sqrt(3) * 63.0 / 1000.0)
    ext = newpoint.extend(rq.model_at(1.02), point)
    ctx = rq.Context(rq.band_name("existing", 1.02))

    def pq(y):
        return ctx.pq(rq.model_at(1.02), y, mv["hp"], mv["ev"])

    room = c["room_kw"]
    assert _worse_hours(ext, "import", YEARS, pq, room, point, household_on=False) == 0
    if room < 25_000.0 - 1:
        assert _worse_hours(ext, "import", YEARS, pq, room + max(1.0, 0.05 * room), point, household_on=False) > 0
    if 2000.0 > c["room_with_household_kw"] + 1e-6:
        assert c["conditional"]["asked_kw"] == 2000.0 and len(c["conditional"]["years"]) == len(YEARS)
    # a flat export (a battery) is its size in every hour, whatever the weather
    assert np.all(newpoint.pv_per_kw(point, YEARS[0]) == 1.0)
