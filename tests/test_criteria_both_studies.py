"""The DSO's criteria bind both studies (finding P4 of the review of 8-12-2026).

A DSO's method profile can keep a margin on the ratings (a highest loading below 100 %) and limit
the voltage rise its connections cause. Both used to bind its static study alone, so with a profile
of 80 % loading the static figure fell and the hourly one stayed at 100 %: the gain shown mixed
looking hour by hour with applying a laxer criterion. On the tiny grid, without data: the hourly
deployment holds the same two criteria in every hour.
"""
from __future__ import annotations

import numpy as np
import pytest

from conftest import synthetic_profiles, tiny_grid
from kapacitet.config import set_overrides

YEARS = synthetic_profiles.YEARS


@pytest.fixture
def criteria(tiny_processed):
    """Sets a study layer on the tiny grid and gives the model built under it."""
    from kapacitet.engine.netmodel import get_model

    with tiny_grid(tiny_processed):
        def under(overrides: dict):
            from kapacitet import cache

            set_overrides(overrides, layer="study")
            cache.clear_all()                 # the model reads its loading limit when it is built
            return get_model()

        try:
            yield under
        finally:
            set_overrides(None, layer="study")


def _deployment(m, k: int, year: int):
    from kapacitet.engine import run
    from kapacitet.engine.scenario import Scenario, adoption_order

    hp, ev = run.background_masks(m.C)
    order = adoption_order(0, m.C)
    arr = Scenario(year=year, pv=run.pv_mask(order, k, m.C), hp=hp, ev=ev).arrays()
    return arr["p_net"].astype(float), arr["q"].astype(float)


def _counts(m) -> tuple[int, int]:
    from kapacitet.engine import hosting, run
    from kapacitet.engine.scenario import adoption_order

    hp, ev = run.background_masks(m.C)
    order = adoption_order(0, m.C)
    ms = max(hosting.static_adopters(m, order, hp, ev), 0)
    return ms, hosting.ts_adopters(m, order, hp, ev, YEARS, lo=ms)


def test_with_a_loading_limit_of_80_percent_no_hour_of_the_hourly_deployment_passes_it(criteria):
    m = criteria({})
    _, free = _counts(m)
    assert m.thermal == 100.0
    worst = max(float(np.nanmax(m.solve(*_deployment(m, free, y)).trafo_loading)) for y in YEARS)
    assert worst > 80.0, "the tiny grid no longer loads its transformer above 80 %: the case shows nothing"

    m = criteria({"static_max_loading_pct": 80.0})
    assert m.thermal == 80.0
    ms, mts = _counts(m)
    assert mts < free                      # the hourly study gives up houses for the margin, as the static does
    for y in YEARS:
        res = m.solve(*_deployment(m, mts, y))
        assert float(np.nanmax(res.trafo_loading)) <= 80.0 + 1e-3
        assert float(np.nanmax(res.line_loading)) <= 80.0 + 1e-3
    # one house more breaks the margin in some hour
    assert any(float(np.nanmax(m.solve(*_deployment(m, mts + 1, y)).trafo_loading)) > 80.0 or
               float(np.nanmax(m.solve(*_deployment(m, mts + 1, y)).line_loading)) > 80.0 or
               (np.abs(m.solve(*_deployment(m, mts + 1, y)).v[m.check_rows]).max() > m.v_max) for y in YEARS)


def test_a_rise_limit_holds_in_every_hour_of_the_hourly_deployment(criteria):
    m = criteria({})
    _, free = _counts(m)
    rise_free = max(float(m.rise(*_deployment(m, free, y), *_deployment(m, 0, y)).max()) for y in YEARS)
    limit_pct = round(100.0 * rise_free * 0.6, 2)          # a limit the free deployment breaks
    assert limit_pct > 0.1

    m = criteria({"static_v_rise_limit_pct": limit_pct})
    assert m.rise_limit == pytest.approx(limit_pct / 100.0)
    ms, mts = _counts(m)
    assert mts < free
    for y in YEARS:
        p, q = _deployment(m, mts, y)
        p0, q0 = _deployment(m, 0, y)
        assert float(m.rise(p, q, p0, q0).max()) <= limit_pct / 100.0 + 1e-9      # every hour, solved
        assert len(m.rise_critical_hours(p, q, p0, q0)) == 0
        # the screen misses no hour the two flows find
        p, q = _deployment(m, mts + 1, y)
        found = set(np.flatnonzero(m.rise(p, q, p0, q0) > limit_pct / 100.0 + 1e-9).tolist())
        assert found == set(m.rise_critical_hours(p, q, p0, q0).tolist())
    # one house more is over the limit in some hour of the record
    assert any(len(m.rise_critical_hours(*_deployment(m, mts + 1, y), *_deployment(m, 0, y))) for y in YEARS) or \
        any(len(m.export_critical_hours(*_deployment(m, mts + 1, y))) for y in YEARS)


def test_a_stations_published_figure_is_verified_against_the_rise_limit_too(criteria):
    from kapacitet.engine import run, station
    from kapacitet.engine.scenario import adoption_order

    m = criteria({})
    _, free = _counts(m)
    rise_free = max(float(m.rise(*_deployment(m, free, y), *_deployment(m, 0, y)).max()) for y in YEARS)
    m = criteria({"static_v_rise_limit_pct": round(100.0 * rise_free * 0.6, 2)})
    hp, ev = run.background_masks(m.C)
    order = adoption_order(0, m.C)
    states = lambda n: station._pv_states(order, n, m.C, hp, ev, YEARS)      # noqa: E731
    # the free count is stepped down until the rise holds as well, and the check says what failed
    over = station.verify(m, states(free), "export", states(0))
    assert over["rise_violations"] > 0 and over["full_year_violations"] >= over["rise_violations"]
    k, check, stepped = station.verified_count(m, free, states, "export")
    assert k < free and stepped == free - k and check["full_year_violations"] == 0 and check["rise_violations"] == 0
    assert k == _counts(m)[1]


def test_without_criteria_of_its_own_a_dso_gets_todays_studies(criteria):
    m = criteria({})
    assert m.thermal == 100.0 and m.rise_limit == 0.0
    p, q = _deployment(m, m.C, YEARS[0])
    assert len(m.rise_critical_hours(p, q, *_deployment(m, 0, YEARS[0]))) == 0
