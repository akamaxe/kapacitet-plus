"""The README's figures are read back from the published results, at the README's own rounding.

If a recompute moves a number, this fails until the README says the new one.
"""

from __future__ import annotations

import json
import re
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conftest import needs_results
from kapacitet.paths import processed

pytestmark = needs_results

# the README separates thousands with a space; read every kind of space as a plain one
TEXT = re.sub(r"[  ]", " ", (Path(__file__).resolve().parents[1] / "README.md").read_text(encoding="utf-8"))
API = "/api/v1"


def num(s: str) -> float:
    return float(s.replace(" ", "").replace(",", "."))


def find(pattern: str) -> tuple[str, ...]:
    m = re.search(pattern, TEXT, re.S)
    assert m, f"README no longer contains: {pattern}"
    return m.groups()


def rounded(x: float, digits: int = 0) -> float:
    return float(Decimal(str(x)).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP))


@pytest.fixture(scope="module")
def client():
    from kapacitet.api.main import app

    with TestClient(app) as c:
        yield c


def _row(d: dict, spread: bool) -> list[float]:
    """A measure as a table row states it: the median, its P10-P90 when the row gives it, the houses
    (a median over an even number of orders may end in a half, which the row keeps)."""
    want = [rounded(d["kw_ac"]["median"])]
    if spread:
        want += [rounded(d["kw_ac"]["p10"]), rounded(d["kw_ac"]["p90"])]
    return want + [rounded(d["adopters"]["median"], 1)]


def test_the_headline_table_is_the_capacity_over_the_mv_band(results):
    """The reference figures: the static and the hourly study, each the lower of the MV band's two
    ends (hosting_summary.measures), and which end binds."""
    hs = results("hosting_summary")
    m = hs["measures"]
    rows = {
        r"Static study, worst case \| \*\*(\d+) kW AC\*\* \(P10.P90 (\d+).(\d+)\) \| (\d+(?:\.\d)?)": m["static"],
        r"no control \(every hour of 11 years within limits\) \| (\d+) kW \((\d+).(\d+)\) \| (\d+(?:\.\d)?)": m["timeseries"],
    }
    for pattern, d in rows.items():
        assert [num(g) for g in find(pattern)] == _row(d, True), pattern
    lo, hi, n_lo, n_hi = find(r"the two ends of the planning band of the MV voltage, (\d\.\d+) and (\d\.\d+) pu; on\s+"
                              r"this network the low end binds in (\d+) orders and the high end in (\d+)\.")
    assert [num(lo), num(hi)] == hs["mv_band_pu"]
    ends = [f"{e:.2f}" for e in hs["mv_band_pu"]]
    assert [hs["binding_orders"].get(e, 0) for e in ends] == [int(n_lo), int(n_hi)]
    assert int(n_lo) + int(n_hi) == hs["n_orders"]
    # what the next house of the order the screens show would break (results/hourly.json)
    nx = results("hourly")["next"]
    pct, year = find(r"the next house would take the transformer to (\d+\.\d) % in one hour of (\d{4}), at the low end")
    assert nx["binding"] == "trafo" and nx["hours"] == 1 and nx["mv_pu"] == hs["mv_band_pu"][0]
    assert [num(pct), int(year)] == [rounded(nx["max_trafo_loading_pct"], 1), nx["year"]]


def test_the_gain_is_a_range_with_its_condition(results):
    """V1 of the review of 8-12-2026: the hourly study's gain as the median and the range over the
    adoption orders, and what is left of it against a static method that allows for coincidence."""
    rows = results("hosting_summary")["per_order"]
    pct = sorted((o["timeseries"]["kw_ac"] / o["static"]["kw_ac"] - 1) * 100 for o in rows)
    mid = len(pct) // 2
    median = pct[mid] if len(pct) % 2 else (pct[mid - 1] + pct[mid]) / 2
    med, lo, hi, n = find(r"connects \*\*(\d+) % more solar\*\* than the static study in the median adoption order,\s+"
                          r"and from (\d+) % to (\d+) % across the (\d+) orders")
    assert [int(med), int(lo), int(hi), int(n)] == [rounded(median), rounded(pct[0]), rounded(pct[-1]), len(pct)]
    t = results("tornado")

    def gain(case: dict) -> float:
        return rounded((case["timeseries_kw"] / case["static_kw"] - 1) * 100)

    by = {c["level"]: c for c in t["cases"] if c["key"] == "static_pv"}
    base, at09, at08 = find(r"the gain is (\d+) %, and it falls to (\d+) % with solar at 0\.9 × its rating in\s+"
                            r"the static study and to (\d+) % at 0\.8")
    assert [int(base), int(at09), int(at08)] == [gain(t["base"]), gain(by["×0.9"]), gain(by["×0.8"])]
    peak = results("validation")["pv_peak"]
    assert int(find(r"solar peaks at (\d+) % of the\s+fleet's AC rating")[0]) == rounded(peak["fleet_peak_share"] * 100)


def test_what_a_setting_gives(results):
    """V6 of the review of 8-12-2026: the inverters' power factor and brief overloads, on the
    sensitivity's order, as the Capacity screen's region states them (tornado.json)."""
    t = results("tornado")
    base = t["base"]["timeseries_kw"]
    pf = {c["level"]: c for c in t["cases"] if c["key"] == "pv_pf"}
    a, b = find(r"cos φ 0\.95 move the hourly study of the\s+sensitivity's order from (\d+) to (\d+) kW")
    assert [int(a), int(b)] == [rounded(base), rounded(pf["cos φ 0.95"]["timeseries_kw"])]
    assert t["base"]["binding_mv_pu"] == max(results("hosting_summary")["mv_band_pu"])     # "the high end ... binds"
    assert pf["cos φ 0.95"]["binding_mv_pu"] == min(results("hosting_summary")["mv_band_pu"])  # "the low end ... instead"
    over = [c for c in t["cases"] if c["key"] == "overload"]
    assert [c["level"] for c in over] == ["10 h/yr, up to 120 %", "50 h/yr, up to 120 %"]
    assert all(abs(c["timeseries_kw"] - base) < 1e-6 for c in over)                     # "changes nothing"


def test_the_chargers_are_said_per_charging_rule(results):
    c = results("consumption")
    by = {s["key"]: s["adopters"] for s in c["ev_charging"]["scenarios"]}
    assert int(find(r"every new charger at 11 kW in every hour \| (\d+) \|")[0]) == by["static_convention"]["median"]
    for label, key in ((r"each car starts when it is plugged in", "on_arrival"),
                       (r"every car starts at 01:00", "night_start"),
                       (r"each car starts between 23:00 and 03:00", "night_spread")):
        med, lo, hi = find(rf"{label} \| (\d+(?:\.\d)?) \((?:P10.P90 )?(\d+\.\d).(\d+\.\d)\)")
        a = by[key]
        assert [num(med), num(lo), num(hi)] == [rounded(a["median"], 1), rounded(a["p10"], 1), rounded(a["p90"], 1)], key
    night = c["ev_charging"]["night_load"]
    sim, real = find(r"draw (\d+) % of their mean load at\s+night where the area's measured profile draws (\d+) %")
    assert [int(sim), int(real)] == [rounded(night["simulated_share_of_mean"] * 100), rounded(night["measured_share_of_mean"] * 100)]
    hp = c["devices"]["hp"]["adopters"]
    assert [int(g) for g in find(r"heat\s+demand: (\d+) \(P10.P90 (\d+).(\d+)\)")] == [hp["median"], hp["p10"], hp["p90"]]
    assert c["mv_pu"] == results("hosting_summary")["mv_band_pu"][0]            # "at the low end of the MV band"


def test_the_envelope_table_stands_at_the_nominal_mv_voltage(results):
    """The envelope studies are computed at 1.00 pu: their table sets them against the static and
    the hourly study at that voltage (hosting_summary.nominal), never against the band's figures."""
    hs = results("hosting_summary")
    m, nominal = hs["measures"], hs["nominal"]["measures"]
    fs = results("foresight")
    rows = {
        r"Static study, worst case, at 1\.00 pu \| (\d+) kW \((\d+).(\d+)\) \| (\d+(?:\.\d)?)": nominal["static"],
        r"fixed export cap at 3 % curtailment \| (\d+) kW \| (\d+(?:\.\d)?)": m["fixed_cap"],
        r"Real hours, no control, at 1\.00 pu \| (\d+) kW \((\d+).(\d+)\) \| (\d+(?:\.\d)?)": nominal["timeseries"],
        r"3 % per installation \| (\d+) kW \((\d+).(\d+)\) \| (\d+(?:\.\d)?)": m["doe_installation"],
        r"3 % aggregate\*\* \| \*\*(\d+) kW\*\* \((\d+).(\d+)\) \| (\d+(?:\.\d)?)": m["doe"],
    }
    for pattern, d in rows.items():
        got = [num(g) for g in find(pattern)]
        assert got == _row(d, len(got) == 4), pattern
    assert hs["nominal"]["mv_pu"] == 1.0
    clim = fs["kw_ac_stats"]["climatological"]
    got = [int(g) for g in find(r"issued the day before, no forecast, 3 % aggregate \| (\d+) kW \((\d+).(\d+)\) \| (\d+)")]
    assert got == [rounded(clim["median"]), rounded(clim["p10"]), rounded(clim["p90"]),
                   rounded(fs["median_adopters"]["climatological"])]
    ratio = m["doe"]["kw_ac"]["median"] / nominal["static"]["kw_ac"]["median"]
    assert num(find(r"\*\*(\d\.\d)×\*\* the static")[0]) == rounded(ratio, 1)
    day, hourly, top = find(r"the day before, is \*\*(\d+) kW\*\*, less than the \*\*(\d+) kW\*\* the hourly\s+"
                            r"study connects with no control at all\. With perfect foresight the same grid carries up to\s+"
                            r"\*\*(\d+) kW\*\*")
    assert [int(day), int(hourly), int(top)] == [rounded(clim["median"]), rounded(nominal["timeseries"]["kw_ac"]["median"]),
                                                 rounded(m["doe"]["kw_ac"]["median"])]
    sc = results("showcase")
    assert int(find(r"the same (\d+) systems would push the")[0]) == sc["adopters"]


def test_uncontrolled_and_the_mv_band(results):
    ver = results("showcase")["verification"]
    assert int(find(r"above its rating in \*\*(\d+) hours\*\* of 2025")[0]) == ver["uncontrolled_violation_hours"]
    assert num(find(r"voltages stay at\s+(\d\.\d+) pu")[0]) == rounded(ver["uncontrolled_max_voltage_pu"], 3)
    levels = {lv["vm_pu"]: lv["published"] for lv in results("mv_band")["levels"]}
    low, high = find(r"overload the transformer in (\d+) hours \(to (\d+\.\d) %\)")
    assert int(low) == levels[0.98]["violation_hours"]
    assert num(high) == rounded(levels[0.98]["max_trafo_loading_pct"], 1)
    assert int(find(r"voltage binds in (\d+) hours")[0]) == levels[1.06]["violation_hours"]


def test_the_reinforcement_and_business_figures(client):
    r = client.get(f"{API}/reinforcement").json()["data"]
    assert int(find(r"transformer studied statically \((\d+) kW")[0]) == rounded(r["bigger"]["static_kw"])
    lo, hi, ylo, yhi = find(r"costs (\d+).(\d+) kSEK, as much as (\d+).(\d+) years")
    assert (int(lo), int(hi)) == tuple(rounded(x / 1000) for x in r["transformer_sek"])
    assert (int(ylo), int(yhi)) == tuple(rounded(x) for x in r["years_of_curtailment"]["transformer"])
    b = client.get(f"{API}/business").json()["data"]
    lo, hi = find(r"is worth (\d+).(\d+) kSEK after the curtailment")
    assert [int(lo), int(hi)] == [rounded(x["net_sek"] / 1000) for x in b["at_horizon"]["transformer"]]
    assert num(find(r"Ei's real rate for 2024.2027 \((\d\.\d+) %\)")[0]) == b["rate_pct"]
    assert num(find(r"(\d \d{3}) SEK a year")[0]) == rounded(b["curtailed_sek_per_year"])
    assert int(find(r"costs more than k/r, about (\d+) kSEK")[0]) == rounded(b["perpetual_curtailment_sek"] / 1000)
    a = b["at_rates"]
    assert num(find(r"\((\d\.\d+) % with the\s+proposed method")[0]) == a["ei_wacc_real_pct_2028_prelim"]["rate_pct"]
    assert num(find(r"proposed method, (\d\.\d+) % with the current")[0]) == a["ei_wacc_real_pct_2028_current_method"]["rate_pct"]


def test_fairness_is_free(results):
    pol = results("showcase")["policies"]
    assert num(find(r"same total energy \((\d\.\d+) % in the showcase year\)")[0]) == rounded(pol["maxmin"]["z_pct"], 2)
    lo, hi = find(r"Jain index (\d\.\d+) . (\d\.\d+)")
    jain = [p["jain_index"] for p in pol.values()]
    assert (num(lo), num(hi)) == (rounded(min(jain), 2), rounded(max(jain), 2))


def test_the_scheme_table_and_the_day_ahead_paragraph(results):
    fc = {r["scheme"]: r for r in results("forecast")["rows"]}
    clim = fc["climatological"]
    share, ref, limited, needed = find(
        r"curtails (\d+\.\d) % of the non-firm export instead of (\d\.\d+) %, in (\d \d{3}) hours of which only (\d+)")
    assert num(share) == rounded(clim["curtailed_share_pct"], 1)
    assert num(ref) == rounded(fc["foresight"]["curtailed_share_pct"], 2)
    assert num(limited) == clim["hours_limited"]
    issued = json.loads(processed("results", "operation", "dayahead", "maxmin", "issued.json").read_text("utf-8"))
    assert int(needed) == issued["necessary_hours"]
    for label, key in (("static worst case, no envelope", "static"), ("day ahead, no forecast", "climatological"),
                       ("day ahead, yesterday's weather", "persistence"), (r"perfect foresight \(published\)", "foresight")):
        row = re.search(rf"\| {label} \| ([^|]*) \| \**(\d+)\** \| (\d[\d ]*) kWh \| (\d+\.\d+) \|", TEXT)
        assert row, label
        r = fc[key]
        if key != "static":
            assert num(row.group(1).replace("h", "")) == r["hours_limited"], label
        assert int(row.group(2)) == r["violation_hours"], label
        assert num(row.group(3)) == rounded(r["curtailed_kwh"]), label
        assert num(row.group(4)) == rounded(r["curtailed_share_pct"], 2), label


def test_the_filed_exceedance_and_the_margins(results):
    issued = json.loads(processed("results", "operation", "dayahead", "maxmin", "issued.json").read_text("utf-8"))
    ex = issued["exceedance"]
    pv, load = find(r"exceptions, (\d+) customer-hours of generation above the bound and (\d+) of load")
    assert (int(pv), int(load)) == (ex["pv_customer_hours_over"], ex["load_customer_hours_under"])
    fx = results("foresight")["exceedance"]
    assert fx["pv_aggregate_hours_over"] == 0 and fx["load_aggregate_hours_under"] == 0
    past = find(r"would have gone (\d\.\d) % past it")[0]
    assert num(past) == rounded((fx["pv_worst_aggregate_ratio_unmargined"] - 1) * 100, 1)


def test_the_day_ahead_capacity_search(results):
    fs = results("foresight")
    m = fs["median_kw"]
    got = find(r"carries a median of (\d+) kW, against (\d+) kW for the\s+hourly study with no control at all, "
               r"(\d+) kW static and (\d+) kW with perfect foresight")
    assert [int(g) for g in got] == [rounded(m[k]) for k in ("climatological", "timeseries", "static", "doe")]
    assert fs["margins"] == {"pv_pct": 3.0, "load_pct": 3.0}


def test_the_intraday_replica_and_its_scorecard(results):
    """The README says the replica does not pass, with the scorecard's own lines."""
    d = results("intraday")
    assert d["headline_variant"] == "forecast" and d["scorecard"]["result"] == "fail"
    fc, wc = d["variants"]["forecast"], d["variants"]["worst_change"]
    hourly = d["median_kw_reference"]["timeseries"]
    sc = fc["scorecard"]
    kw, ref, gain, asked = find(r"it carries (\d+) kW against the hourly\s+study's (\d+) kW \(−(\d\.\d) %, where the "
                                r"scorecard asks for \+(\d+) %\)")
    assert (int(kw), int(ref)) == (rounded(fc["median_kw"]), rounded(hourly))
    assert num(gain) == rounded(-sc["gain_over_hourly_pct"]["value"], 1)
    assert int(asked) == sc["gain_over_hourly_pct"]["threshold"] and sc["gain_over_hourly_pct"]["result"] == "fail"
    assert fc["violation_hours"] == 0 == fc["installation"]["violation_hours"]      # "no hour goes above a limit"
    worst, z = find(r"only (\d+) % of the agreements stay within (\d) % per installation")
    assert int(worst) == rounded(sc["agreements_within_pct"]["value"]) and int(z) == d["z_star_pct"]
    assert sc["agreements_within_pct"]["result"] == "fail"
    inst = fc["installation"]
    kw_i, gain_i = find(r"Held to 3 % per installation it\s+carries (\d+) kW \(−(\d\.\d) %\)")
    assert int(kw_i) == rounded(inst["median_kw"])
    assert num(gain_i) == rounded(-inst["scorecard"]["gain_over_hourly_pct"]["value"], 1)
    kw_w, gain_w = find(r"largest-past-change variant carries (\d+) kW \(−(\d\.\d) %\)")
    assert int(kw_w) == rounded(wc["median_kw"])
    assert num(gain_w) == rounded(-wc["scorecard"]["gain_over_hourly_pct"]["value"], 1)
    limited, orders, years, needed = find(r"Of the\s+(\d+ \d{3}) hours the forecast variant limits over the (\d+) orders "
                                          r"and (\d+) years, (\d+) kept the grid inside")
    assert num(limited) == fc["hours_limited"] and int(needed) == fc["hours_limited"] - fc["unnecessary_hours"]
    assert (int(orders), int(years)) == (d["n_orders"], len(d["years"]))
    pv = fc["calibration"]["pv"]
    real, nominal = find(r"beaten in (\d\.\d+) % of the forecast customer-hours, twice the\s+nominal (\d\.\d+) %")
    assert num(real) == rounded(pv["realised_exceedance"] * 100, 2)
    assert num(nominal) == rounded(pv["nominal_exceedance"] * 100, 2) and pv["within_tolerance"] is False


def test_the_evidence_for_ei_names_the_hours_limited_and_needed():
    index = json.loads(processed("results", "operation", "index.json").read_text("utf-8"))
    limited, needed = find(r"says plainly that limiting (\d \d{3}) hours where (\d+) needed it does not meet")
    assert num(limited) == index["combos"]["dayahead"]["maxmin"]["hours_limited"]
    assert int(needed) == index["necessary_hours"]


def test_the_shadow_season(client):
    d = client.get(f"{API}/operation/shadow").json()["bases"]
    day, fore = d["dayahead"], d["foresight"]
    n, total, med, worst = find(r"fails the second: 0 hours above a limit, but only (\d+) of (\d+) agreements within 3 % "
                                r"\(median (\d+\.\d) %,\s+worst (\d+\.\d) %\)")
    assert (int(n), int(total)) == (day["within_level"], day["agreements"])
    assert (num(med), num(worst)) == (rounded(day["median_year_share_pct"], 1), rounded(day["worst_year_share_pct"], 1))
    assert day["violation_hours"] == 0
    n2, total2, worst2 = find(r"With perfect foresight (\d+) of (\d+) would be, worst (\d\.\d) %")
    assert (int(n2), int(total2), num(worst2)) == (fore["within_level"], fore["agreements"], rounded(fore["worst_year_share_pct"], 1))


def test_the_phase_figures(results):
    """The unbalanced model's paragraph, read back from phases.json and the roofs."""
    ph = results("phases")
    by = {c["key"]: c for c in ph["cases"]}
    a, kw = find(r"identical to the balanced answer, (\d+)\s+adopters and (\d+) kW on adoption order 0")
    assert [int(a), int(kw)] == [by["unbalanced"]["adopters"], rounded(by["unbalanced"]["kw_ac"])]
    assert by["unbalanced"]["adopters"] == by["balanced"]["adopters"]
    a, kw = find(r"(\d+) adopters and (\d+) kW when the phases are spread evenly")
    assert [int(a), int(kw)] == [by["single_spread"]["adopters"], rounded(by["single_spread"]["kw_ac"])]
    r = by["single_random"]
    med, lo, hi = find(r"a median of (\d+) kW over 20\s+random placements, anywhere between (\d+) and (\d+) kW")
    assert [int(med), int(lo), int(hi)] == [rounded(r["kw_ac_median"]), rounded(r["kw_ac_min"]), rounded(r["kw_ac_max"])]
    share = find(r"In the median placement (\d+) % of the static hosting capacity")[0]
    assert int(share) == rounded((1 - r["kw_ac_median"] / by["balanced"]["kw_ac"]) * 100)
    assert int(find(r"only (\d+) of the 120 villas fall below the")[0]) == ph["single_phase_as_built"]


def test_the_times_are_the_measured_ones():
    """V2 of the review of 8-12-2026: the times the README gives are docs/timings.json's medians,
    at the README's rounding (one decimal under 10 s, whole seconds above)."""
    t = json.loads((Path(__file__).resolve().parents[1] / "docs" / "timings.json").read_text(encoding="utf-8"))
    cases = t["cases"]
    rows = {"request_live": r"the reference year verified hour by hour \| (\d+(?:\.\d)?) s \|",
            "request_all_years": r"as its approval in the queue is \| (\d+(?:\.\d)?) s \|",
            "new_point": r"\(30 kW of solar, 22 kW of load\) \| (\d+(?:\.\d)?) s \|",
            "report_pdf": r"The capacity report as a PDF \| (\d+(?:\.\d)?) s \|"}
    for key, pattern in rows.items():
        s = cases[key]["median_s"]
        assert num(find(pattern)[0]) == (rounded(s, 1) if s < 10 else rounded(s)), key
    assert t["today_by_hand"] is None                       # no figure for the manual answer
    s = json.loads((Path(__file__).resolve().parents[1] / "docs" / "study-scale-2026-12-10.json").read_text(encoding="utf-8"))
    builds = [r["build_s"] for r in s["rows"]]
    custs = [r["customers"] for r in s["rows"]]
    c_lo, c_hi, b_lo, b_hi = find(r"One substation of (\d+).(\d+) customers built in full for a quarter's publication.*?\| (\d+).(\d+) s \|")
    assert [int(c_lo), int(c_hi), int(b_lo), int(b_hi)] == [min(custs), max(custs), rounded(min(builds)), rounded(max(builds))]
    assert s["wall"]["mode"] == "full"
    assert t["project"]["customers"] == 120 and t["project"]["weather_years"] == 11
