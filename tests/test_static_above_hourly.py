"""A static method that admits more than the hourly record carries (finding P1 of the review of 8-12-2026).

The hourly search starts at the static study's count. That count was also its floor, so a static
method less strict than the record (a solar factor below 1 in the DSO's profile) had its own figure
published as the hourly one, with the hours it breaks a limit in. On the tiny grid, without data:
the search goes down from such a start, the hourly figure holds in every hour, and the order's row
and the deployment say what the static figure costs in hours.
"""
from __future__ import annotations

import pytest

from conftest import synthetic_profiles, tiny_grid
from kapacitet.config import set_overrides

YEARS = synthetic_profiles.YEARS
LENIENT = {"static_pv_factor": 0.6}     # the static snapshot counts each system at 60 % of its rating


@pytest.fixture
def lenient(tiny_processed):
    """The tiny grid read with a static method that counts solar at 60 %: (model, hp, ev, order)."""
    from kapacitet.engine import run
    from kapacitet.engine.netmodel import get_model
    from kapacitet.engine.scenario import adoption_order

    with tiny_grid(tiny_processed):
        set_overrides(LENIENT, layer="study")
        try:
            m = get_model()
            hp, ev = run.background_masks(m.C)
            yield m, hp, ev, adoption_order(0, m.C)
        finally:
            set_overrides(None, layer="study")


def test_the_hourly_figure_is_below_a_lenient_static_one_and_holds_in_every_hour(lenient):
    from kapacitet.engine import hosting, run

    m, hp, ev, order = lenient
    ms = hosting.static_adopters(m, order, hp, ev)
    mts = hosting.ts_adopters(m, order, hp, ev, YEARS, lo=ms)
    assert 0 < mts < ms, "the tiny grid no longer shows the case: lower the factor"
    # every hour of the record, solved: the hourly figure breaks nothing, one house more does
    assert sum(hosting.export_violation_hours(m, run.pv_mask(order, mts, m.C), hp, ev, YEARS).values()) == 0
    assert sum(hosting.export_violation_hours(m, run.pv_mask(order, mts + 1, m.C), hp, ev, YEARS).values()) > 0
    # the static figure is the one with hours above a limit
    assert sum(hosting.export_violation_hours(m, run.pv_mask(order, ms, m.C), hp, ev, YEARS).values()) > 0
    # and the search is the same wherever it starts
    assert hosting.ts_adopters(m, order, hp, ev, YEARS, lo=0) == mts
    assert hosting.ts_adopters(m, order, hp, ev, YEARS, lo=m.C) == mts


def test_the_orders_row_says_what_the_static_figure_costs_in_hours(lenient):
    from kapacitet.engine import hosting, run

    m, hp, ev, order = lenient
    row = run.analyze_order((0, YEARS, 3.0, False))
    assert row["timeseries"]["adopters"] < row["static"]["adopters"]
    hours = row["static_violation_hours"]
    assert set(hours) == set(YEARS) and sum(hours.values()) > 0
    assert hours == hosting.export_violation_hours(m, run.pv_mask(order, row["static"]["adopters"], m.C), hp, ev, YEARS)
    # with the envelopes, the firm houses are the hourly study's: no envelope can mend a firm house
    full = run.analyze_order((0, YEARS, 3.0, True))
    assert full["firm_adopters"] == full["timeseries"]["adopters"] == row["timeseries"]["adopters"]
    assert run.firm_of(full) == full["firm_adopters"] and full["doe"]["adopters"] >= full["firm_adopters"]
    assert run.firm_of({"static": {"adopters": 7}}) == 7        # a row written before this finding


def test_the_deployment_names_the_houses_only_the_static_method_admits(lenient):
    from kapacitet.engine import hourly

    m, hp, ev, order = lenient
    from kapacitet.engine import run

    rows = [run.analyze_order((o, YEARS, 3.0, False)) for o in range(3)]
    doc, _ = hourly.compute({"per_order": rows, "years": list(YEARS)})
    ms, mts = doc["static_adopters"], doc["timeseries_adopters"]
    assert doc["verification"]["violation_hours"] == 0
    if mts < ms:
        assert len(doc["static_only_cids"]) == ms - mts and doc["hourly_cids"] == []
        assert not set(doc["static_only_cids"]) - set(doc["static_cids"])
        assert doc["static_violation_hours_record"] > 0 and doc["static_violation_hours"] > 0
    else:
        assert doc["static_only_cids"] == [] and doc["static_violation_hours_record"] == 0


def test_with_the_strict_static_method_nothing_changes(tiny_processed):
    from kapacitet.engine import hosting, run
    from kapacitet.engine.netmodel import get_model
    from kapacitet.engine.scenario import adoption_order

    with tiny_grid(tiny_processed):
        m = get_model()
        hp, ev = run.background_masks(m.C)
        for o in range(3):
            order = adoption_order(o, m.C)
            ms = hosting.static_adopters(m, order, hp, ev)
            mts = hosting.ts_adopters(m, order, hp, ev, YEARS, lo=ms)
            assert mts >= ms and hosting.ts_adopters(m, order, hp, ev, YEARS, lo=0) == mts
            assert "static_violation_hours" not in run.analyze_order((o, YEARS, 3.0, False))
