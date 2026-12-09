"""The capacity for new chargers by when they charge (findings P6 and P10 of the review of 8-12-2026).

"24.5 chargers against 3" compared a behaviour, cars that start on arrival at scattered hours, with a
convention, every charger at full power in the peak hour. The count is about the behaviour assumed
as much as about the network, so it is published per charging rule, with the rule written out, and
with how low the synthetic households' night is. Without data, on the tiny grid and on a hand-made
set of sessions.
"""
from __future__ import annotations

import json
import shutil

import numpy as np
import pytest

from conftest import processed_at, synthetic_profiles, tiny_grid
from kapacitet.config import A, set_overrides

YEARS = synthetic_profiles.YEARS


def _sessions():
    from kapacitet.profiles.ev import EvSessions

    # three cars: home at 17:00 until 07:00 next day; at 23:00 until 06:00; and a short stop 12:00-15:00
    return EvSessions(customer=np.array([0, 1, 2], dtype=np.int32), start=np.array([17, 23, 36], dtype=np.int32),
                      end=np.array([31, 30, 39], dtype=np.int32), energy_kwh=np.array([20.0, 30.0, 5.0], dtype=np.float32))


def test_the_same_energy_is_delivered_whatever_the_rule():
    from kapacitet.profiles import ev

    s = _sessions()
    for rule in ("night_start", "night_spread"):
        power = ev.scheduled(s, 3, 48, rule, seed=1)
        assert power.shape == (3, 48) and power.max() <= A("ev_charger_kw") + 1e-6
        assert np.allclose(power.sum(axis=1), s.energy_kwh, atol=1e-4)
        for c in range(3):                               # never outside its own plug-in window
            on = np.flatnonzero(power[c] > 0)
            assert on.min() >= s.start[c] and on.max() < s.end[c]


def test_a_night_start_waits_for_its_hour_and_a_stop_that_never_sees_it_charges_on_arrival():
    from kapacitet.profiles import ev

    s = _sessions()
    power = ev.scheduled(s, 3, 48, "night_start")
    assert np.flatnonzero(power[0] > 0)[0] == 25         # 01:00 of the next day
    assert np.flatnonzero(power[1] > 0)[0] == 25
    assert np.flatnonzero(power[2] > 0)[0] == 36         # a midday stop: no 01:00 in it
    spread = ev.scheduled(s, 3, 48, "night_spread", seed=3)
    for c in (0, 1):
        assert int(np.flatnonzero(spread[c] > 0)[0]) % 24 in ev.NIGHT_SPREAD_H
    assert np.array_equal(spread, ev.scheduled(s, 3, 48, "night_spread", seed=3))      # seeded
    with pytest.raises(ValueError):
        ev.scheduled(s, 3, 48, "on_arrival")             # that one is the profile on disk
    with pytest.raises(ValueError):
        ev.scheduled(s, 3, 48, "whenever")


def test_each_rule_names_itself():
    from kapacitet.profiles import ev

    assert set(ev.CHARGING_RULES) == {"on_arrival", "night_start", "night_spread"}
    assert all(len(text) > 20 for text in ev.CHARGING_RULES.values())


def _write_sessions(folder, C: int) -> None:
    """Every customer plugs in each evening and needs a day's energy, on both years of the tiny grid."""
    from kapacitet.timeindex import hours_in_year

    for y in YEARS:
        days = hours_in_year(y) // 24
        cust = np.repeat(np.arange(C), days - 1).astype(np.int32)
        day = np.tile(np.arange(days - 1), C)
        np.savez(folder / "ev" / f"ev_sessions_{y}.npz", customer=cust, start=(day * 24 + 18).astype(np.int32),
                 end=(day * 24 + 31).astype(np.int32), energy_kwh=np.full(len(cust), 8.0, dtype=np.float32))


@pytest.fixture(scope="module")
def with_sessions(tiny_processed, tmp_path_factory):
    folder = tmp_path_factory.mktemp("charging") / "processed"
    shutil.copytree(tiny_processed, folder)
    return folder


def test_the_count_of_new_chargers_follows_the_rule_and_holds_in_every_hour(with_sessions):
    from kapacitet.engine import hosting, run
    from kapacitet.engine.netmodel import get_model
    from kapacitet.engine.scenario import adoption_order, customers, ev_charging

    with processed_at(with_sessions, YEARS):
        C = len(customers())
        _write_sessions(with_sessions, C)
        # the search is the model's own: here the tiny grid at an MV voltage its long feeder carries
        # today's load at (at the low end of the band it already breaks a limit, and every count is 0)
        m = get_model(vm_slack=1.04)
        hp, ev = run.background_masks(C)
        order = adoption_order(0, C)
        assert not any(hosting.import_baseline_violations(m, hp, ev, YEARS).values())
        assert ev_charging(2025).shape == ev_charging(2025, "night_start").shape
        assert ev_charging(2025) is ev_charging(2025)             # the profile on disk, kept
        got = {rule: hosting.verified_import_adopters(m, order, "ev", hp, ev, YEARS, charging=rule)
               for rule in ("on_arrival", "night_start", "night_spread")}
        counts = {rule: n for rule, (n, _) in got.items()}
        assert max(counts.values()) > 0
        flat, _ = hosting.verified_import_adopters(m, order, "flat", hp, ev, YEARS)
        # every car starting in the same hour is the hardest of the night rules; spread, the easiest
        assert counts["night_start"] <= counts["night_spread"]
        assert flat <= max(counts.values())
        new = hosting.new_devices(order, "ev", hp, ev)
        assert list(new) == [c for c in order if not ev[c]]
        for rule in ("night_start", "night_spread"):
            k, stepped = got[rule]
            # the published count holds on every hour of the record, each solved; the search's own
            # count is that or a little above it, where its screen missed an hour at a deep drop
            for y in YEARS:
                p, q = hosting.import_state(y, new[:k], "ev", hp, ev, charging=rule)
                assert not m.violations(m.solve(p, q), p).import_side.any(), (rule, y)
            assert hosting.ts_import_adopters(m, order, "ev", hp, ev, YEARS, charging=rule) == k + stepped
            if k < len(new):
                assert any(m.violations(m.solve(*hosting.import_state(y, new[:k + 1], "ev", hp, ev, charging=rule)),
                                        hosting.import_state(y, new[:k + 1], "ev", hp, ev, charging=rule)[0]
                                        ).import_side.any() for y in YEARS), rule
        # the new cars are an extra load on their rule; today's EVs stay as they are
        p_rule, _ = hosting.import_state(2025, new[:2], "ev", hp, ev, charging="night_start")
        p_base, _ = hosting.import_state(2025, new[:0], "ev", hp, ev)
        assert np.allclose(p_base[new[:2]] - p_rule[new[:2]], ev_charging(2025, "night_start")[new[:2]], atol=1e-4)
        with pytest.raises(ValueError):
            hosting.ts_import_adopters(m, order, "ev", hp, ev, YEARS, charging="whenever")


def test_a_floor_under_the_household_load_is_the_dsos_and_off_by_default(tiny_processed):
    from kapacitet.engine import scenario

    with tiny_grid(tiny_processed):
        assert A("household_base_load_floor_kw") == 0.0
        base = scenario.year_profiles(2025)["base"]
        floor = float(np.percentile(base, 60))
        set_overrides({"household_base_load_floor_kw": floor})
        try:
            raised = scenario.year_profiles(2025)["base"]
            assert raised.min() >= floor - 1e-6 and (raised >= base - 1e-6).all() and raised.sum() > base.sum()
        finally:
            set_overrides(None)
        assert np.array_equal(scenario.year_profiles(2025)["base"], base)


def test_the_night_of_the_synthetic_households_is_said_beside_the_counts(tiny_processed, tmp_path):
    from kapacitet.engine import run_extra

    folder = tmp_path / "processed"
    shutil.copytree(tiny_processed, folder)
    with processed_at(folder, YEARS):
        assert run_extra.night_load_note() is None                # no measured profile to compare with
        (folder / "validation").mkdir(exist_ok=True)
        sim = [0.2, 0.15, 0.15, 0.15, 0.15, 0.2] + [1.2] * 17 + [0.3]
        real = [0.75, 0.72, 0.70, 0.70, 0.70, 0.75] + [1.1] * 17 + [0.78]
        (folder / "validation" / "household_shape.json").write_text(
            json.dumps({"hour_of_day_sim": sim, "hour_of_day_real": real}), encoding="utf-8")
        note = run_extra.night_load_note()
        assert note["hours"] == [23, 0, 1, 2, 3, 4]
        assert note["simulated_share_of_mean"] == pytest.approx(np.mean([0.3, 0.2, 0.15, 0.15, 0.15, 0.15]))
        assert note["measured_share_of_mean"] == pytest.approx(np.mean([0.78, 0.75, 0.72, 0.70, 0.70, 0.70]))
        assert note["simulated_share_of_mean"] < note["measured_share_of_mean"] and note["floor_kw"] == 0.0
