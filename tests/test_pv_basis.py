"""The solar profile of the capacity studies and the energy counted on it (finding P3 of the review
of 8-12-2026).

The hourly power every study of limits holds against the network uses the DC losses that hold at
the peak; a year's energy, and every value in SEK, uses the year's losses on top. Without data: the
factor between the two, where it is applied, what the profiles on disk say of themselves and how a
case of the sensitivity reads its own profile.
"""
from __future__ import annotations

import json

import numpy as np
import pytest

from conftest import synthetic_profiles, tiny_grid
from kapacitet.config import A, set_overrides

YEARS = synthetic_profiles.YEARS


def test_the_peak_losses_are_pvwatts_without_what_only_lowers_the_energy():
    import pvlib

    peak = pvlib.pvsystem.pvwatts_losses(soiling=0, shading=0, snow=0, availability=0, age=0)
    assert A("pv_peak_losses_pct") == pytest.approx(peak, abs=0.005)
    assert A("pv_system_losses_pct") == pytest.approx(pvlib.pvsystem.pvwatts_losses(), abs=0.005)
    assert A("pv_peak_losses_pct") < A("pv_system_losses_pct")


def test_energy_is_the_hourly_power_on_the_years_losses():
    from kapacitet.profiles import pv

    f = pv.energy_factor()
    assert f == pytest.approx((1 - 0.1408) / (1 - 0.0681)) and 0.9 < f < 0.95
    # the same losses for both: energy is the plain sum of the power
    set_overrides({"pv_system_losses_pct": A("pv_peak_losses_pct")})
    try:
        assert pv.energy_factor() == pytest.approx(1.0)
    finally:
        set_overrides(None)


def test_money_is_counted_on_the_energy(monkeypatch):
    import pandas as pd

    from kapacitet.engine import economics
    from kapacitet.profiles import pv

    prices = pd.DataFrame({"sek_kwh": [1.0, 2.0, -0.5, 0.0]})
    monkeypatch.setattr(economics, "hourly", lambda year, zone=None: prices)
    power = np.array([1.0, 1.0, 2.0, 5.0])
    v = economics.value_sek(power, 2025)
    f = pv.energy_factor()
    assert v["net_sek"] == pytest.approx(f * (1.0 + 2.0 - 1.0))
    assert v["gross_sek"] == pytest.approx(f * 3.0) and v["negative_price_kwh"] == pytest.approx(f * 2.0)
    # per customer and hour: summed over the customers first
    assert economics.value_sek(np.stack([power, power]), 2025)["net_sek"] == pytest.approx(2 * v["net_sek"])


def test_a_folder_says_what_its_profiles_were_computed_with(tiny_processed, tmp_path, monkeypatch):
    """The files on disk are read as they are while the inputs stand where they were written; a case
    of the sensitivity that moves the losses or the wind reads the profile computed again."""
    import shutil

    from conftest import processed_at
    from kapacitet.engine import scenario
    from kapacitet.profiles import pv

    folder = tmp_path / "processed"
    shutil.copytree(tiny_processed, folder)
    with processed_at(folder, YEARS):
        # written before the inputs were recorded: read as it is, whatever the inputs say now
        assert pv.stored_basis() is None
        on_disk = pv.load_ac_per_kwp(2025)
        set_overrides({"pv_peak_losses_pct": 0.0})
        try:
            assert np.array_equal(pv.load_ac_per_kwp(2025), on_disk)
        finally:
            set_overrides(None)

        (folder / "pv" / "basis.json").write_text(json.dumps({"peak_losses_pct": pv.basis()[0],
                                                              "wind_speed_ms": pv.basis()[1]}), encoding="utf-8")
        assert pv.stored_basis() == pv.basis()
        assert np.array_equal(pv.load_ac_per_kwp(2025), on_disk)

        calls = []

        def computed_again(roofs, year):
            calls.append((year, pv.basis()))
            return (on_disk * 1.05).astype(np.float32)

        monkeypatch.setattr(pv, "profile_for", computed_again)
        base = scenario.year_profiles(2025)["pv_per_kwp"]
        set_overrides({"pv_wind_speed_ms": 5.0})
        try:
            varied = scenario.year_profiles(2025)["pv_per_kwp"]
            assert calls == [(2025, (pv.basis()[0], 5.0))]
            assert np.allclose(varied, on_disk * 1.05) and not np.array_equal(varied, base)
            scenario.year_profiles(2025)                       # kept: not computed twice
            assert len(calls) == 1
        finally:
            set_overrides(None)
        assert np.array_equal(scenario.year_profiles(2025)["pv_per_kwp"], base)


def test_the_sensitivity_has_no_solar_cases_where_they_cannot_be_computed(tiny_processed):
    from kapacitet.engine import run_extra

    with tiny_grid(tiny_processed):
        assert run_extra.pv_profile_cases() == []              # no recorded inputs, no weather to compute from


def test_the_fleets_peak_is_said_against_what_the_static_study_assumes(tiny_processed):
    from kapacitet.engine import run_extra

    with tiny_grid(tiny_processed):
        peak = run_extra.pv_peak(YEARS)
        assert 0.0 < peak["fleet_peak_share"] <= 1.0 + 1e-9
        assert peak["fleet_peak_kw"] == pytest.approx(peak["fleet_peak_share"] * peak["fleet_ac_rating_kw"])
        assert peak["inverter_clip_kw_per_kwp"] == pytest.approx(1.0 / A("pv_dc_ac_ratio"))
        assert peak["hours"] == sum(8784 if y % 4 == 0 else 8760 for y in YEARS)
        assert 0 <= peak["hours_with_clipping"] <= peak["hours"]
        assert peak["peak_losses_pct"] == A("pv_peak_losses_pct")
