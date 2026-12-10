"""The DSO's options of a study (findings P8, P9, P13 and P14 of the review of 8-12-2026).

Each is off by default, and the study is then the one published before them. On the tiny grid,
without data:

- the conductor temperature the cable resistances are taken at (20 °C on a data sheet; a warm cable
  has more resistance, so the same power moves the voltage further);
- the power factor the DSO requires of solar inverters (absorbing reactive power lowers the voltage
  rise and adds current);
- the brief overloads it admits in the hourly study (a number of hours a year, up to a ceiling,
  per element), which no voltage breach and no hour above the ceiling ever passes as;
- a feeder's head fuse, which is the limit of its head section where it is below the cable's rating.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from conftest import synthetic_profiles, tiny_grid
from kapacitet.config import set_overrides

YEARS = synthetic_profiles.YEARS


@pytest.fixture
def under(tiny_processed):
    """Sets a study layer on the tiny grid and gives the model built under it."""
    from kapacitet import cache
    from kapacitet.engine.netmodel import get_model

    with tiny_grid(tiny_processed):
        def build(overrides: dict, **model_kw):
            set_overrides(overrides, layer="study")
            cache.clear_all()                 # the model reads the options when it is built
            return get_model(**model_kw)

        try:
            yield build
        finally:
            set_overrides(None, layer="study")
            cache.clear_all()


def _arrays(m, k: int, year: int) -> dict:
    from kapacitet.engine import run
    from kapacitet.engine.scenario import Scenario, adoption_order

    hp, ev = run.background_masks(m.C)
    return Scenario(year=year, pv=run.pv_mask(adoption_order(0, m.C), k, m.C), hp=hp, ev=ev).arrays()


def _counts(m) -> tuple[int, int]:
    from kapacitet.engine import hosting, run
    from kapacitet.engine.scenario import adoption_order

    hp, ev = run.background_masks(m.C)
    order = adoption_order(0, m.C)
    ms = max(hosting.static_adopters(m, order, hp, ev), 0)
    return ms, hosting.ts_adopters(m, order, hp, ev, YEARS, lo=ms)


# ------------------------------------------------------------------ the conductor temperature (P9)

def test_a_warm_conductor_has_more_resistance_and_never_more_capacity(under):
    from kapacitet.engine.netmodel import conductor_factor

    cold = under({})
    assert conductor_factor() == 1.0
    ms0, mts0 = _counts(cold)
    arr = _arrays(cold, mts0, YEARS[0])
    p, q = arr["p_net"].astype(float), arr["q"].astype(float)
    v_cold = np.abs(cold.solve(p, q).v[cold.check_rows]).max()

    warm = under({"conductor_temperature_c": 60.0})
    factor = 1.0 + 0.00403 * 40.0
    assert conductor_factor() == pytest.approx(factor)
    # the resistance of every cable, and its zero sequence with it; the reactance stays
    assert np.allclose(warm.net.line["r_ohm_per_km"], cold.net.line["r_ohm_per_km"] * factor)
    assert np.allclose(warm.net.line["r0_ohm_per_km"], cold.net.line["r0_ohm_per_km"] * factor)
    assert np.allclose(warm.net.line["x_ohm_per_km"], cold.net.line["x_ohm_per_km"])
    # the same export raises the voltage further, and neither study connects more
    assert np.abs(warm.solve(p, q).v[warm.check_rows]).max() > v_cold
    ms1, mts1 = _counts(warm)
    assert ms1 <= ms0 and mts1 <= mts0


def test_the_network_on_disk_and_the_protection_check_keep_the_data_sheet_values(under):
    from kapacitet.grid.builder import load_net

    under({"conductor_temperature_c": 60.0})
    from kapacitet.engine.netmodel import study_net

    assert np.allclose(study_net().line["r_ohm_per_km"], load_net().line["r_ohm_per_km"] * (1.0 + 0.00403 * 40.0))


# ------------------------------------------------------------------ the inverters' power factor (P13)

def test_inverters_absorbing_reactive_power_enter_both_studies(under):
    from kapacitet.engine import hosting, run
    from kapacitet.engine.scenario import adoption_order, pv_tan_phi

    m = under({})
    assert pv_tan_phi() == 0.0
    _, k = _counts(m)
    assert k > 0
    y = YEARS[0]
    unity = _arrays(m, k, y)
    mask = run.pv_mask(adoption_order(0, m.C), k, m.C)
    p_s, q_s = hosting.summer_snapshot(mask)
    v_unity = np.abs(m.solve(unity["p_net"], unity["q"]).v[m.check_rows]).max()

    m = under({"pv_power_factor": 0.95})
    tan = float(np.tan(np.arccos(0.95)))
    assert pv_tan_phi() == pytest.approx(tan)
    arr = _arrays(m, k, y)
    # the same active power; every inverter absorbs tan φ of what it produces, hour by hour
    assert np.array_equal(arr["p_net"], unity["p_net"])
    assert np.allclose(arr["q"], unity["q"] - unity["pv"] * tan, atol=1e-5)
    assert np.abs(m.solve(arr["p_net"], arr["q"]).v[m.check_rows]).max() < v_unity
    # the static snapshot carries it too: its solar at the snapshot's share of the rating
    p_s2, q_s2 = hosting.summer_snapshot(mask)
    assert np.allclose(p_s2, p_s)
    pv_snapshot = np.where(mask, hosting.cap_kw(), 0.0) * 1.0
    assert np.allclose(q_s2, q_s - pv_snapshot * tan)


def test_a_power_factor_outside_its_range_is_refused(under):
    from kapacitet.engine.scenario import pv_tan_phi

    under({"pv_power_factor": 1.2})
    with pytest.raises(ValueError, match="pv_power_factor"):
        pv_tan_phi()


def test_the_envelope_studies_are_refused_below_cos_phi_1(under):
    """An envelope limits the active power, and the reactive power an inverter absorbs then falls
    with it: a limit verified on the full output's absorption would count on what is not there."""
    from kapacitet.engine import doe, run
    from kapacitet.engine.scenario import adoption_order

    m = under({"pv_power_factor": 0.95})
    order = adoption_order(0, m.C)
    arr = _arrays(m, m.C, YEARS[0])
    with pytest.raises(ValueError, match="cos φ 1"):
        doe.compute(m, arr, order[-2:], verify="critical")
    with pytest.raises(ValueError, match="cos φ 1"):
        run.compute_all(parts=("envelopes",))
    # with nobody to limit there is nothing to refuse
    assert len(doe.compute(m, arr, np.zeros(0, dtype=int), verify="critical").nonfirm) == 0


# ------------------------------------------------------------------ brief overloads (P8)

def _export_at(m, target_pct: float, hours: int = 1) -> tuple[np.ndarray, np.ndarray]:
    """A uniform export of every customer that loads the transformer to `target_pct`, in `hours`
    identical columns (no reactive power)."""
    lo, hi = 0.0, 50.0
    for _ in range(50):
        mid = (lo + hi) / 2.0
        load = float(m.solve(np.full((m.C, 1), mid), np.zeros((m.C, 1))).trafo_loading[0])
        lo, hi = (mid, hi) if load < target_pct else (lo, mid)
    return np.full((m.C, hours), hi), np.zeros((m.C, hours))


def _year(m, levels: list[float]) -> tuple[np.ndarray, np.ndarray]:
    """One "year" of len(levels) hours, the transformer at each level (%)."""
    cols = [_export_at(m, lv)[0] for lv in levels]
    p = np.concatenate(cols, axis=1)
    return p, np.zeros_like(p)


def test_a_brief_overload_is_admitted_only_within_its_hours_and_its_ceiling(under):
    from kapacitet.engine.netmodel import Allowance, overload_allowance

    # a low MV voltage, where the transformer binds before the voltage does
    m = under({}, vm_slack=0.98)
    assert not overload_allowance().active
    p, q = _year(m, [60.0, 104.0, 80.0, 108.0, 99.0])
    res = m.solve(p, q)
    v = m.violations(res, p)
    assert v.export_side.tolist() == [False, True, False, True, False], "the case needs the transformer to bind alone"
    assert not v.over_v.any() and not v.line.any()
    # nothing is admitted without an allowance
    assert not m.brief_overloads(res, p, "export").any()
    assert m.beyond_allowance(p, q, np.array([1, 3]), "export").tolist() == [1, 3]

    two = Allowance(trafo_hours=2, trafo_cap=120.0)
    assert m.brief_overloads(res, p, "export", two).tolist() == [False, True, False, True, False]
    # one hour too many: the criterion is broken, and none of its hours is admitted
    assert not m.brief_overloads(res, p, "export", Allowance(trafo_hours=1, trafo_cap=120.0)).any()
    # an hour above the ceiling is never admitted; the other one still is
    assert m.brief_overloads(res, p, "export", Allowance(trafo_hours=2, trafo_cap=106.0)).tolist() == \
        [False, True, False, False, False]
    # it is the export side's overload: nothing of it on the import side
    assert not m.brief_overloads(res, p, "import", two).any()


def test_the_allowance_reaches_the_hourly_study_through_the_options(under):
    from kapacitet.engine.netmodel import overload_allowance

    m = under({"overload_hours_per_year": 2, "overload_cap_pct": 120.0}, vm_slack=0.98)
    al = overload_allowance()
    assert al.active and al.trafo_hours == 2 and al.trafo_cap == 120.0 and al.line_hours == 0
    p, q = _year(m, [60.0, 104.0, 80.0, 108.0, 99.0])
    assert m.export_critical_hours(p, q).tolist() == [1, 3]                 # the limit itself is unchanged
    assert m.beyond_allowance(p, q, np.array([1, 3]), "export").tolist() == []
    p, q = _year(m, [104.0, 104.0, 108.0])                                 # three hours: over the allowance
    assert m.beyond_allowance(p, q, np.array([0, 1, 2]), "export").tolist() == [0, 1, 2]


def test_a_voltage_breach_is_never_a_brief_overload(under):
    from kapacitet.engine.netmodel import Allowance

    # a high MV voltage: the export that overloads the transformer breaks the voltage first
    m = under({}, vm_slack=1.06)
    p, q = _export_at(m, 104.0)
    res = m.solve(p, q)
    v = m.violations(res, p)
    assert v.over_v[0] and v.trafo_rev[0], "the case needs both limits broken in the hour"
    assert not m.brief_overloads(res, p, "export", Allowance(trafo_hours=10, trafo_cap=120.0)).any()


def test_admitting_brief_overloads_never_lowers_the_hourly_count(under):
    m = under({}, vm_slack=0.98)
    _, strict = _counts(m)
    m = under({"overload_hours_per_year": 20, "overload_cap_pct": 130.0}, vm_slack=0.98)
    _, lenient = _counts(m)
    assert lenient >= strict


# ------------------------------------------------------------------ the head fuse (P14)

def test_a_fuse_below_the_cable_rating_is_the_limit_of_its_section():
    from kapacitet.engine.netmodel import fuse_pct, line_limits

    lines = pd.DataFrame({"line": [0, 1, 2], "fuse_a": [160.0, np.nan, 400.0]})
    imax = np.array([0.27, 0.27, 0.27])
    limit, fused = line_limits(lines, imax, 100.0)
    assert limit.tolist() == pytest.approx([100.0 * 160.0 / 270.0, 100.0, 100.0])
    assert fused.tolist() == [True, False, False]          # a fuse above the cable's rating limits nothing
    # where the DSO's loading limit is the lower of the two, it stays the limit
    limit, fused = line_limits(lines, imax, 50.0)
    assert limit.tolist() == [50.0, 50.0, 50.0] and not fused.any()
    # a table without the column: the study's limit everywhere
    limit, fused = line_limits(pd.DataFrame({"line": [0, 1, 2]}), imax, 100.0)
    assert limit.tolist() == [100.0] * 3 and not fused.any()
    # the fuse's own loading: the fused section's current over the fuse's rating
    loading = np.array([[30.0, 70.0], [90.0, 95.0], [10.0, 10.0]])
    limit, fused = line_limits(lines, imax, 100.0)
    assert fuse_pct(loading, limit, fused).tolist() == pytest.approx([100.0 * 30.0 / (16000.0 / 270.0),
                                                                    100.0 * 70.0 / (16000.0 / 270.0)])


def test_the_model_holds_a_fused_head_section_to_its_fuse(under, tiny_processed, monkeypatch):
    """A fuse at the head of the tiny grid's first cable, a fifth below the current an export puts
    on it: the cable carries that export, the fuse does not, and the model says which it is."""
    import kapacitet.engine.netmodel as nm

    m = under({}, vm_slack=0.98)
    head = int(m.lines.iloc[0]["line"])
    assert not m.line_fused.any()
    p, q = _export_at(m, 85.0)
    res = m.solve(p, q)
    amps = float(res.i_line_ka[head, 0]) * 1000.0
    rated = float(m.pf.line_imax_ka[head]) * 1000.0
    assert 10.0 < amps < rated
    assert not m.violations(res, p).line.any()
    fuse = amps / 1.25

    real = nm.load_tables

    def fused_tables():
        buses, lines, cust = real()
        lines = lines.copy()
        lines["fuse_a"] = np.where(lines["line"] == head, fuse, np.nan)
        return buses, lines, cust

    monkeypatch.setattr(nm, "load_tables", fused_tables)
    f = nm.NetModel(vm_slack=0.98)
    assert f.line_fused.tolist().count(True) == 1 and f.line_fused[head]
    assert f.line_limit_pct[head] == pytest.approx(100.0 * fuse / rated)
    v = f.violations(f.solve(p, q), p)
    assert v.line_rev[0] and v.export_side[0]
    assert v.fuse_pct[0] == pytest.approx(125.0, rel=1e-6)          # the fuse's own loading, not the cable's
    # the linear screen keeps the hour too
    assert f.export_critical_hours(p, q).tolist() == [0]
    # and a section held by its fuse is never admitted above it
    assert not f.brief_overloads(f.solve(p, q), p, "export", nm.Allowance(line_hours=10, line_cap=200.0)).any()


def test_the_clearing_fuse_protects_the_cable_and_melts_in_time():
    from kapacitet.config import A
    from kapacitet.engine.protection import clearing_fuse, feeder_fuse

    ratings, imax = list(A("fuse_gg_ratings_a")), list(A("fuse_gg_imax_5s_a"))
    conv, over = float(A("fuse_conventional_factor")), float(A("cable_overload_factor"))
    # a 270 A cable takes 200 A at most; a far-end fault of 1 000 A melts a 160 A fuse in time, not a 200 A one
    assert feeder_fuse(270.0, ratings, conv, over) == 200.0
    assert clearing_fuse(270.0, 2000.0, ratings, imax, conv, over) == 200.0
    assert clearing_fuse(270.0, 1000.0, ratings, imax, conv, over) == 160.0
    assert clearing_fuse(270.0, 800.0, ratings, imax, conv, over) == 125.0
    assert clearing_fuse(270.0, 50.0, ratings, imax, conv, over) is None          # nothing melts in time
