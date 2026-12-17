"""A connection with conditions summed up for its report (engine/curtailment.py) and drawn as one
(report/point.py), without data: hours made by hand, so every figure can be counted by hand too."""
from __future__ import annotations

import numpy as np
import pytest

from kapacitet.engine import curtailment as cu
from kapacitet.timeindex import year_index

YEARS = (2023, 2024)


def _year(year: int, side: str, cap: float, room_of) -> cu.YearRoom:
    """A weather year whose room is `room_of(hour_index)` kW (the size searched where it is None)."""
    H = len(year_index(year))
    hh = np.zeros(H)
    g = np.ones(H) if side == "export" else None
    want = np.full(H, cap)
    room = np.array([cap if room_of(h) is None else float(room_of(h)) for h in range(H)])
    cause = np.where(want - room > cu.TOL, 0, -1)
    return cu.YearRoom(year=year, want=want, room=room, cause=cause, g=g, hh=hh,
                       checks={"hours_checked": H, "violations_after": 0, "hours_searched": int((cause >= 0).sum()),
                               "hours_freed": 0})


def _summary(side: str = "import", asked: float = 100.0, cap: float = 125.0, firm: float = 40.0, price_of=None):
    # every day at 18:00 and 19:00 the grid leaves 60 kW, and on 1 January 00:00–05:00 nothing at all (the
    # firm size, verified in every hour, lifts that to 40 kW: curtailment.floor)
    def room_of(h: int):
        if h < 6:
            return 0.0
        return 60.0 if h % 24 in (18, 19) else None

    years = [_year(y, side, cap, room_of) for y in YEARS]
    for yr in years:
        cu.floor(yr, side, firm)
    causes = {(side, "trafo", -1): 0}
    out = cu.summarise(years, side, asked, cap, firm, 1.0, causes, YEARS[-1], flat=side == "export",
                       price_of=price_of, central=YEARS, labels=lambda key: {"kind": key[1], "name": "T1"})
    return out, years


def test_the_hours_and_the_energy_held_back_are_counted_hour_by_hour():
    out, years = _summary()
    for row, yr in zip(out["years"], years):
        H = len(yr.room)
        days = H // 24
        # two evening hours a day at 40 kW each, and six hours of 1 January at 60 kW (the firm 40 kW is never held)
        assert row["hours"] == 2 * days + 6
        assert row["kwh"] == pytest.approx(2 * days * 40.0 + 6 * 60.0)
        assert row["share_pct"] == pytest.approx(100.0 * row["kwh"] / (100.0 * H))
        assert row["stop_hours"] == 0 and row["longest_h"] == 6
        assert row["events"] == days + 1 and row["days"] == days
        assert sum(row["depth"]) == row["hours"]
        assert row["depth"][1] == 2 * days and row["depth"][2] == 6       # 40 % held back, and 60 %
    assert out["hours"]["median"] == pytest.approx(np.median([r["hours"] for r in out["years"]]))
    # the month and hour table: every evening hour, in every month, and 1 January's first hours
    grid = np.array(out["month_hour_pct"])
    assert grid.shape == (12, 24) and np.all(grid[:, 18] == 100.0) and np.all(grid[:, 19] == 100.0)
    assert 0 < grid[0, 0] < 100.0 and grid[5, 0] == 0.0
    assert out["causes"][0]["share_pct"] == pytest.approx(100.0) and out["causes"][0]["name"] == "T1"


def test_a_smaller_connection_is_held_back_less_and_the_firm_size_never():
    out, _ = _summary()
    curve = out["sizes"]["curve"]
    shares = [p["median_pct"] for p in curve]
    assert curve[0]["kw"] == pytest.approx(40.0) and shares[0] == 0.0
    assert all(b >= a - 1e-12 for a, b in zip(shares, shares[1:]))
    # 60 kW fits every evening hour: below it only 1 January's six hours hold it back
    row60 = next(r for r in out["sizes"]["rows"] if r["kw"] <= 60.0 + 1e-9 and r["kw"] > 40.0)
    assert row60["hours"]["median"] == 6
    targets = out["sizes"]["for_loss"]
    assert [t["loss_pct"] for t in targets] == list(cu.LOSS_TARGETS)
    assert all(b["median_kw"] >= a["median_kw"] - 1e-9 for a, b in zip(targets, targets[1:]))


def test_a_margin_kept_by_the_grid_company_holds_back_more_and_only_within_the_size_searched():
    out, _ = _summary()
    margins = out["margins"]
    assert [m["margin_pct"] for m in margins] == [0.0, 5.0, 10.0, 20.0]      # 100 of 125: up to 20 % is read
    shares = [m["share_pct"]["median"] for m in margins]
    assert shares[0] == pytest.approx(out["share_pct"]["median"])
    assert all(b > a for a, b in zip(shares, shares[1:]))
    tight, _ = _summary(cap=105.0)
    assert [m["margin_pct"] for m in tight["margins"]] == [0.0]             # 100 of 105 leaves under 5 %


def test_the_prices_of_the_hours_held_back():
    def price(year):
        H = len(year_index(year))
        p = np.full(H, 1.0)
        p[np.arange(H) % 24 == 18] = 3.0         # the evening's dearest hour
        return p

    out, years = _summary(side="export", price_of=price)
    pr = out["prices"]
    assert [r["year"] for r in pr["years"]] == list(YEARS)
    for r, row in zip(pr["years"], out["years"]):
        days = len(year_index(r["year"])) // 24
        assert r["value_sek"] == pytest.approx(days * 40.0 * 3.0 + days * 40.0 * 1.0 + 6 * 60.0 * 1.0)
        # an export held back in the evening is among its day's six dearest hours (18:00 is, and 19:00 ties the rest)
        assert r["trade_share_pct"] >= 100.0 * days / row["hours"] - 1e-9
    assert pr["central"]["value_sek"] == pytest.approx(np.mean([r["value_sek"] for r in pr["years"]]))


def test_the_hourly_file_lists_every_hour_held_back():
    from kapacitet.report.point import point_hours_csv

    out, years = _summary()
    out["series"] = cu.series(years, "import", 100.0, 1.0)
    rec = {"id": "abcdef012345", "result": {"consumption": {"asked_kw": 100.0, "room_with_household_kw": 40.0,
                                                             "conditional": out}}}
    text = point_hours_csv(rec)
    lines = text.strip().splitlines()
    assert lines[0] == "side,weather_year,hour_of_year,time_utc+1,use_kw,room_kw,held_kw,limit"
    assert len(lines) - 1 == sum(r["hours"] for r in out["years"])
    first = lines[1].split(",")
    assert first[:4] == ["import", "2023", "0", "2023-01-01 00:00"] and float(first[6]) == pytest.approx(60.0)
    assert point_hours_csv({"result": {}}) is None
