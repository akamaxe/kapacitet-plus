"""The margin under the lower voltage limit, measured point by point (finding P7 of the review of
8-12-2026).

The limit holds for 10-minute means and the studies compute hourly ones. The margin for the
difference was one figure everywhere; with the households' 10-minute profiles it is, at each
connection point, the largest drop their load causes inside an hour beyond that hour's mean. On the
tiny grid, without data: the 10-minute load is given by the test, as the pool gives it to a data
folder.
"""
from __future__ import annotations

import numpy as np
import pytest

from conftest import tiny_grid
from kapacitet.config import A, set_overrides


@pytest.fixture
def tiny(tiny_processed):
    from kapacitet import cache

    with tiny_grid(tiny_processed):
        try:
            yield
        finally:
            set_overrides(None, layer="study")
            cache.clear_all()


def _ten_minute_load(C: int, hours: int = 48, seed: int = 4) -> np.ndarray:
    """(C, 6·hours) kW: a flat kilowatt with a short peak in some 10-minute slots."""
    rng = np.random.default_rng(seed)
    load = np.ones((C, 6 * hours), dtype=np.float32)
    spikes = rng.random(load.shape) < 0.05
    load[spikes] += rng.uniform(2.0, 7.0, int(spikes.sum())).astype(np.float32)
    return load


def test_the_margin_is_the_largest_excess_of_the_ten_minute_drop_over_its_hours_mean(tiny, monkeypatch):
    from kapacitet.engine.netmodel import resolution_margin
    from kapacitet.profiles import household

    # two customers, two hours: the first has one 6 kW slot in a second hour of 1 kW mean
    first = np.array([1.0] * 6 + [0.0, 0.0, 0.0, 0.0, 0.0, 6.0], dtype=np.float32)
    load = np.vstack([first, np.full(12, 2.0, dtype=np.float32)])
    monkeypatch.setattr(household, "customer_base_load_10min", lambda n, seed=0: load)
    dv_dp = np.array([[1e-3, 0.0], [1e-3, 2e-3]])
    margin, basis = resolution_margin(dv_dp, np.zeros((2, 2)), 2)
    assert basis == "measured"
    # 5 kW above the hour's mean through 1e-3 pu/kW, at the limit's voltage; the flat customer adds nothing
    assert margin.tolist() == pytest.approx([5e-3 / A("v_min_pu")] * 2)
    # reactive power of the loads lowers the voltage through a positive sensitivity
    tanphi = float(np.tan(np.arccos(A("load_power_factor"))))
    margin_q, _ = resolution_margin(dv_dp, np.array([[1e-3, 0.0], [0.0, 0.0]]), 2)
    assert margin_q[0] == pytest.approx(5.0 * (1e-3 + 1e-3 * tanphi) / A("v_min_pu"))


def test_without_ten_minute_profiles_the_margin_is_the_fixed_one_and_says_so(tiny, monkeypatch):
    from kapacitet.engine.netmodel import NetModel
    from kapacitet.profiles import household

    monkeypatch.setattr(household, "customer_base_load_10min", lambda n, seed=0: None)
    m = NetModel()
    assert m.v_low_basis.startswith("fixed (no 10-minute")
    assert np.allclose(m.v_low, A("v_min_pu") + A("v_margin_pu")) and m.v_min == pytest.approx(m.v_low.min())


def test_the_model_gives_each_point_its_own_lower_limit(tiny, monkeypatch):
    from kapacitet.engine.netmodel import NetModel
    from kapacitet.profiles import household

    load = None

    def ten_minutes(n: int, seed: int = 0):
        nonlocal load
        load = _ten_minute_load(n)
        return load

    monkeypatch.setattr(household, "customer_base_load_10min", ten_minutes)
    m = NetModel()
    assert m.v_low_basis == "measured" and m.v_low.shape == (len(m.check_rows),)
    assert np.allclose(m.v_low, A("v_min_pu") + m.v_low_margin)
    assert m.v_min == pytest.approx(float(m.v_low.min()))
    assert m.v_low_margin.min() > 0.0
    # a point further out drops more for the same load, so its margin is larger
    reach = m.dv_dp.sum(axis=1)
    assert m.v_low_margin[np.argmax(reach)] > m.v_low_margin[np.argmin(reach)]
    # the unbalanced model has the same margin on each phase of the same bus
    from kapacitet.engine import netmodel
    from kapacitet.engine.netmodel3ph import NetModel3Ph

    monkeypatch.setattr(netmodel, "get_model", lambda **kw: m)
    m3 = NetModel3Ph()
    assert np.allclose(m3.v_low, np.repeat(m.v_low, 3)) and m3.v_low_basis == "measured"

    # asked for, the fixed margin stands at every point
    set_overrides({"voltage_resolution_margin": "fixed"}, layer="study")
    fixed = NetModel()
    assert fixed.v_low_basis == "fixed" and np.allclose(fixed.v_low, A("v_min_pu") + A("v_margin_pu"))
    set_overrides({"voltage_resolution_margin": "none"}, layer="study")
    with pytest.raises(ValueError, match="voltage_resolution_margin"):
        NetModel()


def test_a_point_below_its_own_limit_is_an_undervoltage_and_the_screen_keeps_the_hour(tiny):
    """Each point is held to its own limit, and the linear screen never skips an hour the nonlinear
    flow finds, with limits that differ from point to point as with one for all."""
    from kapacitet.engine.netmodel import NetModel

    m = NetModel(vm_slack=0.98)
    rng = np.random.default_rng(11)
    m.v_low = A("v_min_pu") + rng.uniform(0.0, 0.03, len(m.check_rows))
    m.v_min = float(m.v_low.min())
    H = 400
    # loads from light to far beyond what the grid carries, with their reactive power
    load = rng.uniform(0.0, 1.0, (m.C, H)) * rng.uniform(0.5, 14.0, H)[None, :]
    p, q = -load, -load * float(np.tan(np.arccos(A("load_power_factor"))))
    res = m.solve(p, q)
    v = m.violations(res, p)
    vm = np.abs(res.v[m.check_rows])
    under = (vm < m.v_low[:, None] - 1e-6).any(axis=0) & ~v.nonconverged
    assert under.any() and (~under).any(), "the case needs hours on both sides of the limits"
    assert np.array_equal(v.under_v & ~v.nonconverged, under)
    # some hour is inside the lowest limit of all and below a point's own: one figure would have passed it
    assert (under & (vm.min(axis=0) >= m.v_min)).any()
    broken = np.flatnonzero(v.import_side)
    assert set(broken.tolist()) <= set(m.screen_import(p, q).tolist())
    assert set(broken.tolist()) == set(m.import_critical_hours(p, q).tolist())
