"""A DSO's static study of consumption by Velander's formula, reproduced (V3 of the review of
8-12-2026, and what task 2.5 of the technical review left open).

On the tiny grid, without data: the section-by-section study of engine/velander.py against the
network model's own power flow where the two must agree (one customer, no diversity to credit), its
diversity where they must not, and the count of new chargers it admits.
"""
from __future__ import annotations

import numpy as np
import pytest

from conftest import synthetic_profiles, tiny_grid
from kapacitet.config import A, set_overrides

YEARS = synthetic_profiles.YEARS
K1, K2 = 0.000332, 0.052119          # the published pair for houses with electric heating


@pytest.fixture
def model(tiny_processed):
    from kapacitet import cache
    from kapacitet.engine.netmodel import NetModel

    with tiny_grid(tiny_processed):
        try:
            yield NetModel(vm_slack=1.0)
        finally:
            set_overrides(None, layer="study")
            cache.clear_all()


def test_velanders_peak_credits_a_group_with_its_diversity():
    from kapacitet.engine.velander import peak_kw

    one = float(peak_kw(15_000.0, K1, K2))
    assert one == pytest.approx(K1 * 15_000.0 + K2 * np.sqrt(15_000.0))
    twenty = float(peak_kw(20 * 15_000.0, K1, K2))
    assert one < twenty < 20 * one                     # more than one house, less than twenty peaks at once
    assert peak_kw(np.array([0.0, -5.0]), K1, K2).tolist() == [0.0, 0.0]


def test_with_one_customer_the_sweep_is_the_power_flow(model):
    """Nothing to credit with diversity: the customer's peak on every section of its path, and the
    voltage the nonlinear flow gives for that load (the sweep is linear, at nominal voltage)."""
    from kapacitet.engine import velander

    m = model
    j = int(np.argmax(m.dist_m))                       # the house furthest out
    energy = np.zeros(m.C)
    energy[j] = 18_000.0
    res = velander.sweep(m, energy, K1, K2)
    peak = float(velander.peak_kw(18_000.0, K1, K2))
    on_path = m.phi[:, j] > 0
    assert np.allclose(res["section_kw"][on_path, 0], peak) and np.allclose(res["section_kw"][~on_path, 0], 0.0)
    assert res["trafo_kw"][0] == pytest.approx(peak)
    p = np.zeros((m.C, 1))
    p[j, 0] = -peak
    q = p * float(np.tan(np.arccos(A("load_power_factor"))))
    flow = m.solve(p, q)
    assert np.abs(res["v"][:, 0] - np.abs(flow.v[m.check_rows, 0])).max() < 2e-3
    # the flow's transformer also carries its own magnetising current and the cables' losses
    assert res["trafo_loading_pct"][0] == pytest.approx(float(flow.trafo_loading[0]), abs=2.0)
    assert res["trafo_loading_pct"][0] <= float(flow.trafo_loading[0])
    # at nominal voltage: the flow, at the voltage the drop leaves, draws a few per cent more current
    assert res["section_loading_pct"][on_path, 0].max() == pytest.approx(float(flow.line_loading[on_path, 0].max()), rel=0.06)
    assert bool(res["ok"][0])


def test_a_shared_section_carries_less_than_the_sum_of_its_customers_peaks(model):
    from kapacitet.engine import velander

    m = model
    energy = np.full(m.C, 12_000.0)
    res = velander.sweep(m, energy, K1, K2)
    behind = m.phi.sum(axis=1)                         # customers behind each section
    each = float(velander.peak_kw(12_000.0, K1, K2))
    shared = behind > 1
    assert shared.any()
    assert (res["section_kw"][shared, 0] < behind[shared] * each).all()
    assert np.allclose(res["section_kw"][behind == 1, 0], each)
    # and the sum of the sections' drops is at least the drop of any one hour: the method's safe side
    load = np.full((m.C, 1), -float(velander.peak_kw(m.C * 12_000.0, K1, K2)) / m.C)   # the group's peak, shared out
    flow = m.solve(load, load * float(np.tan(np.arccos(A("load_power_factor")))))
    assert (res["v"][:, 0] <= np.abs(flow.v[m.check_rows, 0]) + 2e-3).all()


def test_an_added_load_rides_every_section_of_its_path_at_full_value(model):
    from kapacitet.engine import velander

    m = model
    energy = np.full(m.C, 8_000.0)
    j = int(np.argmax(m.dist_m))
    extra = np.zeros((m.C, 2))
    extra[j, 1] = 11.0
    res = velander.sweep(m, energy, K1, K2, extra)
    on_path = m.phi[:, j] > 0
    assert np.allclose(res["section_kw"][on_path, 1] - res["section_kw"][on_path, 0], 11.0)
    assert np.allclose(res["section_kw"][~on_path, 1], res["section_kw"][~on_path, 0])
    assert res["trafo_kw"][1] - res["trafo_kw"][0] == pytest.approx(11.0)
    assert (res["v"][:, 1] <= res["v"][:, 0] + 1e-12).all() and res["v"][:, 1].min() < res["v"][:, 0].min()


def test_the_rule_needs_the_dsos_constants(model):
    from kapacitet.engine import velander

    assert velander.rule() == "hourly_peak"
    set_overrides({"static_consumption_rule": "velander"}, layer="study")
    assert velander.rule() == "velander"
    with pytest.raises(ValueError, match="no default"):
        velander.constants()
    set_overrides({"static_consumption_rule": "velander", "static_velander_k1": K1, "static_velander_k2": K2},
                  layer="study")
    assert velander.constants() == (K1, K2)
    set_overrides({"static_consumption_rule": "peak"}, layer="study")
    with pytest.raises(ValueError, match="static_consumption_rule"):
        velander.rule()


def test_the_count_of_new_chargers_follows_the_share_of_the_rating_the_dso_counts(model):
    from kapacitet.engine import hosting, run, station, velander
    from kapacitet.engine.scenario import adoption_order

    m = model
    set_overrides({"static_consumption_rule": "velander", "static_velander_k1": K1, "static_velander_k2": K2},
                  layer="study")
    hp, ev = run.background_masks(m.C)
    energy = velander.annual_energy(hp=hp, ev=ev)
    assert energy.shape == (m.C,) and (energy > 0).all()
    new = hosting.new_devices(adoption_order(0, m.C), "ev", hp, ev)
    full = velander.import_adopters(m, new, np.full(m.C, float(A("ev_charger_kw"))), energy)
    half = velander.import_adopters(m, new, np.full(m.C, 0.5 * float(A("ev_charger_kw"))), energy)
    assert full["today_ok"] and 0 <= full["adopters"] <= half["adopters"] <= len(new)
    assert full["adopters"] < len(new), "the tiny grid takes every charger at full power: the case shows nothing"
    assert full["binding"] in ("transformer", "cable", "voltage")
    # the count is the last column that passes: one charger more breaks what it names
    extra = np.zeros((m.C, 2))
    extra[new[:full["adopters"]], 0] = float(A("ev_charger_kw"))
    extra[new[:full["adopters"] + 1], 1] = float(A("ev_charger_kw"))
    ok = velander.sweep(m, energy, K1, K2, extra)["ok"]
    assert ok.tolist() == [True, False]
    # a study's station takes the DSO's method as its static reference, the charger at the share it counts
    assert station.static_import_adopters(m, new, "ev", hp, ev) == full["adopters"]
    set_overrides({"static_consumption_rule": "velander", "static_velander_k1": K1, "static_velander_k2": K2,
                   "static_ev_coincidence": 0.5}, layer="study")
    assert station.static_import_adopters(m, new, "ev", hp, ev) == half["adopters"]
