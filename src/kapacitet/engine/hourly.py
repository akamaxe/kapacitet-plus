"""The hourly study's deployment, for the map and the capacity screen.

Where the envelopes are off (kapacitet/features.py), the capacity screen shows the hourly study's
own answer: how many houses of an adoption order connect, firm, with no limit exceeded in any hour
of any weather year. This module takes the order whose hourly capacity is the median, as the
showcase takes the envelopes' median, and writes what the screens read of its deployment:

- which houses the static study connects and which the hourly study adds; and, where the static
  method admits more than every hour carries (a solar factor below 1 in the DSO's profile), the
  houses it admits that the hourly study does not (`static_only_cids`) and the hours of the record
  in which that deployment breaks a limit (`static_violation_hours_record`);
- the reference year on the map, the same houses with no control (`state_hourly`, the contract of
  engine/stateblob.py), at the end of the MV band the order binds at; its verification at every end
  of the band: the hours above a limit (none, by the search's own construction), the highest
  voltage and the highest loadings; the same check on every hour of every weather year (`record`),
  which is what the claim is about; and the static study's houses of the same order
  (`state_hourly_static`), so the map's two scenarios are one order seen two ways;
- what the next house of the order would break, in the first weather year it breaks anything: the
  transformer, a cable or the voltage, and in how many hours (`next`). That is the limit that binds.

A build writes it with the capacity (results/hourly.json, ui/state_hourly.*). A network computed
before this module has only hosting_summary.json: the server computes the deployment the first time
it is asked and keeps it in data/requests/cache/hourly/, where the API writes, never in
data/processed.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from ..atomic import write_bytes_atomic, write_json_atomic
from ..config import settings
from ..timeindex import year_index


def pick(summary: dict) -> dict | None:
    """The adoption order whose hourly capacity is the median of hosting_summary.json's orders, with
    how many houses the static and the hourly study connect in it and the end of the MV band its
    hourly count binds at; None without orders."""
    per = summary.get("per_order") or []
    if not per:
        return None
    kw = [float(r["timeseries"]["kw_ac"]) for r in per]
    r = per[sorted(range(len(per)), key=kw.__getitem__)[len(per) // 2]]
    return {"order": int(r["order"]), "static": int(r["static"]["adopters"]),
            "timeseries": int(r["timeseries"]["adopters"]),
            "binding_mv_pu": r.get("binding_mv_pu"),
            "static_violation_hours": r.get("static_violation_hours")}


def _counts(v, hours: np.ndarray | None = None) -> dict[str, int]:
    """Hours of each export-side limit broken (a transformer, a cable, the voltage); with `hours`
    (a mask), among those hours only."""
    def n(mask) -> int:
        mask = np.asarray(mask, dtype=bool)
        return int((mask if hours is None else mask & hours).sum())
    return {"trafo": n(v.trafo_rev), "line": n(v.line_rev), "voltage": n(v.over_v)}


def study_options(model=None) -> dict:
    """The DSO's options a study was computed with, as its results state them beside the limits: the
    conductor temperature, the inverters' power factor, the brief overloads admitted (None: none)
    and, with a model, how many cable sections are held by their fuse."""
    from ..config import A
    from .netmodel import overload_allowance

    al = overload_allowance()
    out = {"conductor_temperature_c": float(A("conductor_temperature_c")),
           "pv_power_factor": float(A("pv_power_factor")),
           "overload": al.as_dict() if al.active else None}
    if model is not None and hasattr(model, "line_fused"):
        out["fused_sections"] = int(np.asarray(model.line_fused).sum())
    if model is not None and hasattr(model, "v_low_margin"):
        # the margin under the lower voltage limit, point by point, and what it comes from
        margin = np.asarray(model.v_low_margin, dtype=float)
        out["v_low_margin"] = {"basis": str(model.v_low_basis), "min_pu": float(margin.min()),
                               "median_pu": float(np.median(margin)), "max_pu": float(margin.max())}
    return out


def models_of(summary: dict) -> dict[float, object]:
    """The network model at each MV voltage `summary`'s capacity was computed at: the ends of its
    band (`mv_band_pu`), or, for a summary written before the capacity moved to the band, the one
    voltage it says (`static_definition.mv_voltage_pu`)."""
    from .netmodel import get_model
    from .run import model

    ends = summary.get("mv_band_pu")
    if ends:
        return {round(float(e), 4): get_model(vm_slack=float(e)) for e in ends}
    m = model()
    return {round(float(m.vm_slack), 4): m}


def next_house(model, order: np.ndarray, k: int, years, hp: np.ndarray, ev: np.ndarray) -> dict:
    """What the (k+1)-th house of `order` would break at `model`'s MV voltage, in the first of
    `years` it breaks anything.

    The linear screen is conservative, so the hours it does not name break nothing, and only the
    hours it names are run through the nonlinear flow. Every house fitting is said as such."""
    from .run import pv_mask
    from .scenario import Scenario

    C = model.C
    if k >= len(order):
        return {"fits_all": True}
    mask = pv_mask(order, k + 1, C)
    for y in years:
        arr = Scenario(year=int(y), pv=mask, hp=hp, ev=ev).arrays()
        hours = np.asarray(model.screen_export(arr["p_net"], arr["q"]), dtype=int)
        if not len(hours):
            continue
        p, q = arr["p_net"][:, hours], arr["q"][:, hours]
        res = model.solve(p, q)
        v = model.violations(res, p)
        broken = np.asarray(v.export_side, dtype=bool)
        if broken.any():        # the screen's hours hold every breaking hour of the year
            broken = broken & ~model.brief_overloads(res, p, "export")
        if broken.any():
            counts = _counts(v)
            binding = max(counts, key=counts.get)
            return {"fits_all": False, "adopters": k + 1, "year": int(y), "hours": int(broken.sum()),
                    "binding": binding, "counts": counts, "mv_pu": float(model.vm_slack),
                    "max_voltage_pu": float(np.max(v.vmax)), "max_trafo_loading_pct": float(np.max(v.trafo_loading))}
    # the search found k the largest that fits every year, so k+1 breaks one; a screen this
    # optimistic would be a fault of the screen, said rather than hidden
    return {"fits_all": False, "adopters": k + 1, "year": None, "hours": 0, "binding": None, "counts": {},
            "mv_pu": float(model.vm_slack)}


def next_house_band(models: dict, order: np.ndarray, k: int, years, hp: np.ndarray, ev: np.ndarray,
                    first: float | None = None) -> dict:
    """`next_house` over the MV band: at the end the order binds at (`first`) and, if the next house
    breaks nothing there, at the other end."""
    ends = sorted(models, key=lambda e: (e != first, -e))
    out: dict = {}
    for e in ends:
        out = next_house(models[e], order, k, years, hp, ev)
        if out.get("fits_all") or out.get("binding"):
            return out
    return out


def record_check(models: dict, order: np.ndarray, k: int, years, hp: np.ndarray, ev: np.ndarray) -> dict:
    """The deployment of the first `k` houses of `order` in every hour of every weather year at every
    end of the MV band, each hour solved with the nonlinear flow: the claim "no hour above a limit"
    is about the whole record, so this is the check that stands beside it (finding P16 of the review
    of 8-12-2026: the screen showed one year's hours under an eleven-year claim).

    {"years", "ends", "hours": hours solved (years' hours x ends), "violation_hours", "counts",
    "max_voltage_pu", "max_trafo_loading_pct", "max_line_loading_pct", each with where it was
    reached ("worst": {"voltage"|"trafo"|"line": {"value", "year", "hour", "mv_pu"}}), and
    "nonconverged_hours"}."""
    from .run import pv_mask
    from .scenario import Scenario

    C = next(iter(models.values())).C
    mask = pv_mask(order, k, C)
    total = bad = nonconv = admitted = 0
    counts = {"trafo": 0, "line": 0, "voltage": 0}
    worst = {key: {"value": -np.inf} for key in ("voltage", "trafo", "line")}
    for y in years:
        arr = Scenario(year=int(y), pv=mask, hp=hp, ev=ev).arrays()
        p, q = arr["p_net"].astype(float), arr["q"].astype(float)
        for e, m in models.items():
            res = m.solve(p, q)
            v = m.violations(res, p)
            total += p.shape[1]
            broken = np.asarray(v.export_side, dtype=bool)
            brief = m.brief_overloads(res, p, "export") if broken.any() else np.zeros_like(broken)
            admitted += int(brief.sum())        # the brief overloads the DSO admits are no violation
            bad += int((broken & ~brief).sum())
            nonconv += int(np.asarray(v.nonconverged, dtype=bool).sum())
            for key, n in _counts(v, ~brief).items():
                counts[key] += n
            for key, series in (("voltage", v.vmax), ("trafo", v.trafo_loading), ("line", v.max_line_loading)):
                series = np.nan_to_num(np.asarray(series, dtype=float), nan=-np.inf)
                h = int(np.argmax(series))
                if series[h] > worst[key]["value"]:
                    worst[key] = {"value": float(series[h]), "year": int(y), "hour": h, "mv_pu": float(e)}
    return {"years": [int(y) for y in years], "ends": [float(e) for e in models], "hours": total,
            "violation_hours": bad, "admitted_overload_hours": admitted, "nonconverged_hours": nonconv,
            "counts": counts,
            "max_voltage_pu": worst["voltage"]["value"], "max_trafo_loading_pct": worst["trafo"]["value"],
            "max_line_loading_pct": worst["line"]["value"], "worst": worst}


def compute(summary: dict, record: bool = True) -> tuple[dict, tuple]:
    """(the document, the map's state) for the deployment `pick(summary)` names.

    The map shows the reference year at the end of the MV band the order binds at, the state in
    which the next house would break a limit. `verification` is that year at every end of the band;
    `record`, every hour of every weather year at every end (`record_check`), left out with
    `record=False` (the server's first answer for a network computed before this module: seconds
    instead of minutes)."""
    from . import doe
    from .run import background_masks, pv_mask
    from .scenario import Scenario, adoption_order, customers

    sel = pick(summary)
    if sel is None:
        raise ValueError("hosting_summary.json has no adoption orders")
    cfg = settings()
    y = cfg.reference_year
    models = models_of(summary)
    ends = sorted(models)
    binding = sel.get("binding_mv_pu")
    binding = round(float(binding), 4) if binding is not None and round(float(binding), 4) in models else ends[-1]
    m = models[binding]
    C = m.C
    hp, ev = background_masks(C)
    order = adoption_order(sel["order"], C)
    ms, mts = sel["static"], sel["timeseries"]
    arr = Scenario(year=y, pv=pv_mask(order, mts, C), hp=hp, ev=ev).arrays()
    arr_s = Scenario(year=y, pv=pv_mask(order, ms, C), hp=hp, ev=ev).arrays()
    solved = {e: models[e].solve(arr["p_net"], arr["q"]) for e in ends}
    viol = {e: models[e].violations(solved[e], arr["p_net"]) for e in ends}
    res, v = solved[binding], viol[binding]
    res_s = m.solve(arr_s["p_net"], arr_s["q"])
    v_s = m.violations(res_s, arr_s["p_net"])
    static_hours = max(int(np.asarray(models[e].violations(models[e].solve(arr_s["p_net"], arr_s["q"]),
                                                             arr_s["p_net"]).export_side, dtype=bool).sum())
                       for e in ends)
    cids = customers()["cid"].to_numpy()
    caps = doe.customer_caps()
    years = summary.get("years") or list(cfg.weather_years)
    # the brief overloads the DSO admits are no violation of the study (netmodel.overload_allowance)
    brief = {e: models[e].brief_overloads(solved[e], arr["p_net"], "export") for e in ends}
    by_end = {f"{e:.2f}": {"violation_hours": int((np.asarray(viol[e].export_side, dtype=bool) & ~brief[e]).sum()),
                           "admitted_overload_hours": int(brief[e].sum()),
                           "counts": _counts(viol[e], ~brief[e]),
                           "max_voltage_pu": float(np.max(viol[e].vmax)),
                           "max_trafo_loading_pct": float(np.max(viol[e].trafo_loading)),
                           "max_line_loading_pct": float(np.max(viol[e].max_line_loading))} for e in ends}
    doc = {
        "year": y, "order": sel["order"], "customers": C, "years": list(years),
        "mv_band_pu": [float(e) for e in ends], "binding_mv_pu": float(binding),
        "static_adopters": ms, "timeseries_adopters": mts,
        "static_cids": cids[order[:ms]].tolist(), "hourly_cids": cids[order[ms:mts]].tolist(),
        # the static method admits these and some hour of the record does not carry them
        "static_only_cids": cids[order[mts:ms]].tolist(),
        "static_violation_hours_record": (sum(sel["static_violation_hours"].values())
                                          if sel.get("static_violation_hours") else 0),
        "static_kw_ac": float(caps[order[:ms]].sum()), "timeseries_kw_ac": float(caps[order[:mts]].sum()),
        # the limits the studies apply (the planning margin taken off the voltage band, the DSO's
        # loading limit where its criteria set one): what the figures below are held against
        "limits": {"v_max_pu": float(m.v_max), "v_min_pu": float(m.v_min), "loading_pct": float(m.thermal),
                   "rise_pu": float(m.rise_limit) or None, **study_options(m)},
        "verification": {
            # the reference year at every end of the band: the worst of them, and each (`by_end`)
            "hours": len(year_index(y)),
            "violation_hours": int(sum(r["violation_hours"] for r in by_end.values())),
            "admitted_overload_hours": int(sum(r["admitted_overload_hours"] for r in by_end.values())),
            "counts": {key: int(sum(r["counts"][key] for r in by_end.values())) for key in ("trafo", "line", "voltage")},
            "max_voltage_pu": max(r["max_voltage_pu"] for r in by_end.values()),
            "max_trafo_loading_pct": max(r["max_trafo_loading_pct"] for r in by_end.values()),
            "max_line_loading_pct": max(r["max_line_loading_pct"] for r in by_end.values()),
            "by_end": by_end,
        },
        "static_violation_hours": static_hours,
        "next": next_house_band(models, order, mts, years, hp, ev, first=binding),
    }
    if record:
        doc["record"] = record_check(models, order, mts, years, hp, ev)
    doc["_report"] = report_data(m, res, v, arr, order, ms, mts, y)
    return doc, ((res, v, arr), (res_s, v_s, arr_s))


TOP_SECTIONS = 8
TOP_VOLTAGES = 5
DURATION_POINTS = 101


def report_data(model, res, v, arr, order: np.ndarray, ms: int, mts: int, year: int) -> dict:
    """What a capacity report prints of the hourly study's deployment in the reference year, at the
    end of the MV band the order binds at: computed here, with the study, so that the report itself
    computes nothing and every figure it prints can be checked against this file
    (results/report_data.json; section 5.5 of the review of 8-12-2026).

    - `transformer`: its loading in every hour as a day-by-hour grid (the heat map) and as a duration
      curve of DURATION_POINTS points, and its busiest hour with what the street did in it;
    - `feeders`: per feeder, the customers, the main cable's length, the solar each study connects,
      the highest loading of any of its sections and the highest and lowest customer voltage;
    - `sections`: every cable section's highest loading of the year (in the network's own order, for
      the plan) and the TOP_SECTIONS most loaded, with their hour;
    - `voltages`: every customer's highest and lowest voltage of the year and the TOP_VOLTAGES
      highest, with their hour."""
    from .doe import customer_caps

    idx = year_index(year)
    H = len(idx)
    from ..timeindex import day_of_year, hour_of_day

    hod, doy = hour_of_day(idx), day_of_year(idx)
    n_days = H // 24
    trafo = np.nan_to_num(np.asarray(res.trafo_loading, dtype=float))
    grid = np.zeros((24, n_days))
    grid[hod, doy] = trafo
    busiest = int(np.argmax(trafo))
    pv, load = np.asarray(arr["pv"], dtype=float), np.asarray(arr["load"], dtype=float)
    vm = np.abs(res.v[model.cust_bus_row])                       # (C, H) at each customer's connection point
    loading = np.nan_to_num(np.asarray(res.line_loading, dtype=float))      # (L, H)
    lines, cust = model.lines, model.cust
    caps = customer_caps()
    static_mask = np.zeros(model.C, dtype=bool)
    static_mask[order[:ms]] = True
    hourly_mask = np.zeros(model.C, dtype=bool)
    hourly_mask[order[:mts]] = True

    def when(h: int) -> dict:
        return {"hour": int(h), "utc": idx[int(h)].isoformat()}

    line_max, line_at = loading.max(axis=1), loading.argmax(axis=1)
    vmax, vmax_at = vm.max(axis=1), vm.argmax(axis=1)
    vmin = vm.min(axis=1)
    feeders = []
    for f in sorted(int(x) for x in set(cust["feeder"].to_numpy()) if int(x) >= 0):
        mine = cust["feeder"].to_numpy() == f
        on = lines["feeder"].to_numpy() == f
        main = on & (lines["kind"].to_numpy() == "main") if "kind" in lines.columns else on
        top = int(np.flatnonzero(on)[np.argmax(line_max[on])]) if on.any() else None
        fuses = lines.loc[on, "fuse_a"].dropna() if "fuse_a" in lines.columns else []
        feeders.append({
            "feeder": f, "customers": int(mine.sum()),
            "main_cable_m": float(lines.loc[main, "length_m"].sum()),
            # the feeder's main cable and its head fuse, where the network has one on record
            "main_cable": ", ".join(sorted(set(lines.loc[main, "std_type"].astype(str)))) if "std_type" in lines.columns else "",
            "fuse_a": float(max(fuses)) if len(fuses) else None,
            "farthest_m": float(cust.loc[mine, "dist_m"].max()) if mine.any() else 0.0,
            "static_kw_ac": float(caps[mine & static_mask].sum()), "hourly_kw_ac": float(caps[mine & hourly_mask].sum()),
            "static_houses": int((mine & static_mask).sum()), "hourly_houses": int((mine & hourly_mask).sum()),
            "max_section_loading_pct": float(line_max[top]) if top is not None else None,
            "max_section": int(lines["line"].iloc[top]) if top is not None else None,
            "max_voltage_pu": float(vmax[mine].max()) if mine.any() else None,
            "min_voltage_pu": float(vmin[mine].min()) if mine.any() else None,
        })
    top_l = np.argsort(-line_max)[:TOP_SECTIONS]
    top_v = np.argsort(-vmax)[:TOP_VOLTAGES]
    quant = np.linspace(0.0, 100.0, DURATION_POINTS)
    return {
        "year": int(year), "mv_pu": float(model.vm_slack), "hours": H, "days": n_days, "tz": "UTC+1",
        "static_adopters": int(ms), "timeseries_adopters": int(mts),
        "transformer": {
            "sn_kva": float(model.pf.trafo_sn_mva * 1000.0),
            "loading_grid_pct": np.round(grid, 2).tolist(),
            "duration": {"share_of_hours_pct": np.round(quant, 2).tolist(),
                         "loading_pct": np.round(np.percentile(trafo, 100.0 - quant), 2).tolist()},
            "busiest": {**when(busiest), "loading_pct": float(trafo[busiest]),
                        "p_kw": float(res.trafo_p_mw[busiest] * 1000.0), "pv_kw": float(pv[:, busiest].sum()),
                        "load_kw": float(load[:, busiest].sum()), "max_voltage_pu": float(vm[:, busiest].max()),
                        "min_voltage_pu": float(vm[:, busiest].min()),
                        "max_section_loading_pct": float(loading[:, busiest].max())},
            "hours_above_pct": {str(t): int((trafo > t).sum()) for t in (50, 80, 90, 100)},
        },
        "feeders": feeders,
        "sections": {
            "line": [int(x) for x in lines["line"].to_numpy()],
            "max_loading_pct": np.round(line_max, 2).tolist(),
            "top": [{"line": int(lines["line"].iloc[i]), "feeder": int(lines["feeder"].iloc[i]),
                     "kind": str(lines["kind"].iloc[i]) if "kind" in lines.columns else "",
                     "std_type": str(lines["std_type"].iloc[i]) if "std_type" in lines.columns else "",
                     "length_m": float(lines["length_m"].iloc[i]), "loading_pct": float(line_max[i]),
                     **when(line_at[i])} for i in top_l],
        },
        "voltages": {
            "cid": [int(c) for c in cust["cid"].to_numpy()],
            "max_pu": np.round(vmax, 4).tolist(), "min_pu": np.round(vmin, 4).tolist(),
            "top": [{"cid": int(cust["cid"].iloc[i]), "feeder": int(cust["feeder"].iloc[i]),
                     "dist_m": float(cust["dist_m"].iloc[i]), "voltage_pu": float(vmax[i]), **when(vmax_at[i])}
                    for i in top_v],
        },
    }


def write(doc: dict, state: tuple, folder: Path | None = None) -> dict[str, Path]:
    """The document and the map's state: in results/ and ui/ of the data folder by default, or all
    three files in `folder` (the server's cache). Returns where each went."""
    from ..paths import processed
    from .run import _default, state_blob

    (res, v, arr), (res_s, v_s, arr_s) = state
    doc = dict(doc)
    report = doc.pop("_report", None)        # a file of its own: the report's tables, not the screens'
    blobs = {"hourly": state_blob("hourly", res, v, arr["p_net"], arr["pv"], arr["load"], None),
             "hourly_static": state_blob("hourly_static", res_s, v_s, arr_s["p_net"], arr_s["pv"], arr_s["load"], None)}
    if folder is None:
        where = {"doc": processed("results", "hourly.json"), "report": processed("results", "report_data.json")}
        for name in blobs:
            where[f"{name}.json"] = processed("ui", f"state_{name}.json")
            where[f"{name}.bin"] = processed("ui", f"state_{name}.bin")
    else:
        folder.mkdir(parents=True, exist_ok=True)
        where = {"doc": folder / "hourly.json", "report": folder / "report_data.json"}
        for name in blobs:
            where[f"{name}.json"] = folder / f"state_{name}.json"
            where[f"{name}.bin"] = folder / f"state_{name}.bin"
    for name, (header, blob) in blobs.items():
        write_bytes_atomic(where[f"{name}.bin"], blob)
        write_json_atomic(where[f"{name}.json"], header, indent=None, default=_default)
    write_json_atomic(where["doc"], doc, default=_default)
    if report is not None:
        write_json_atomic(where["report"], report, default=_default)
    else:
        where.pop("report")
    return where
