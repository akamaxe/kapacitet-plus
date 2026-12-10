"""Precompute every result served by the API (python -m kapacitet compute)."""

from __future__ import annotations

import json
import logging
import time
import warnings
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

from ..atomic import atomic_file, write_bytes_atomic, write_json_atomic, write_text_atomic
from ..cache import on_clear
from ..config import A, settings
from ..paths import processed
from ..timeindex import day_of_year, hour_of_day, year_index
from . import compliance, doe, economics, hosting
from .delivery import share_pct
from .netmodel import NetModel
from .scenario import Scenario, adoption_order, customers, mask_from_share
from .stamp import stamped, versions
from .stateblob import encode_state

log = logging.getLogger(__name__)
REF_POLICY = "maxmin"
N_ORDERS = 20
_MODEL: NetModel | None = None


# ------------------------------------------------------------------------------------ helpers

def background_masks(C: int) -> tuple[np.ndarray, np.ndarray]:
    """Heat pumps and EVs present today (fixed seeds; independent of PV adoption).

    Without equipment records (the reference network) both are the shares of today_hp_share and
    today_ev_share. With them (scenario.existing), a customer has a heat pump where the records
    say so, and an EV where they record a charger; where the records say nothing of a heat pump,
    the share's draw stands, except for a metered customer, whose meter already holds whatever
    they have (scenario.in_meter), so no synthetic device is put on top of it."""
    from .scenario import existing, in_meter

    hp = mask_from_share(adoption_order(101, C), A("today_hp_share"))
    ev = mask_from_share(adoption_order(202, C), A("today_ev_share"))
    ex = existing()
    if not ex["recorded"] or len(ex["hp"]) != C:
        return hp, ev
    metered = in_meter(settings().reference_year)
    known = np.array([v is not None for v in ex["hp"]], dtype=bool)
    hp = np.where(known, ex["hp"] == True, hp & ~metered).astype(bool)      # noqa: E712 (object array)
    return hp, ex["ev"].astype(bool).copy()


def pv_mask(order: np.ndarray, k: int, C: int) -> np.ndarray:
    m = np.zeros(C, dtype=bool)
    m[order[:k]] = True
    return m


def band_models() -> dict[float, NetModel]:
    """The network model at each end of the MV band (hosting.band_ends), kept for the process: what
    the capacity of a project is computed on (hosting.order_capacity)."""
    from .netmodel import get_model

    return {e: get_model(vm_slack=e) for e in hosting.band_ends()}


def at_nominal(row: dict) -> dict:
    """The static and the hourly study of one order's row at the nominal MV voltage (mv_voltage_pu),
    which the envelope studies are computed at and compared with: the row's `nominal` block, or the
    row itself where it was written before the capacity moved to the band."""
    return row.get("nominal", row)


def firm_of(row: dict) -> int:
    """The houses of one order's row (hosting_summary.json) that an envelope study treats as firm:
    the static study's, or the hourly study's where the static method admits more than every hour
    carries (finding P1 of the review of 8-12-2026). A row from before that has no `firm_adopters`,
    and its static count never exceeded the hourly one."""
    return int(row.get("firm_adopters", row["static"]["adopters"]))


def largest_true(pred, lo: int, hi: int) -> int:
    """Largest k in [lo, hi] with pred(k) True, assuming pred(lo) and monotone."""
    if pred(hi):
        return hi
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if pred(mid):
            lo = mid
        else:
            hi = mid
    return lo


def _write(name: str, obj) -> None:
    """One results file, replaced whole (kapacitet.atomic): the server, which rereads a file when
    its date changes, never reads one half written. It carries the block of the run that wrote it
    (engine/stamp.py): when, by which commit and with which libraries."""
    write_json_atomic(processed("results", name), stamped(obj), indent=1, default=_default)


def save_npy(path, array: np.ndarray) -> None:
    """np.save, replacing the file whole."""
    with atomic_file(path) as fh:
        np.save(fh, array)


def spread(values) -> dict:
    """Median, 10th and 90th percentile, minimum and maximum: how a figure spreads over the
    adoption orders, in the shape every summary of them uses."""
    v = np.asarray(values, dtype=float)
    return {"median": float(np.median(v)), "p10": float(np.percentile(v, 10)),
            "p90": float(np.percentile(v, 90)), "min": float(v.min()), "max": float(v.max())}


def _default(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, np.ndarray):
        return o.tolist()
    raise TypeError(type(o))


# ------------------------------------------------------------------------------------ worker side

def _init_worker() -> None:
    global _MODEL
    warnings.filterwarnings("ignore")
    try:
        from threadpoolctl import threadpool_limits
        threadpool_limits(2)
    except Exception:  # pragma: no cover
        pass
    _MODEL = NetModel()


@on_clear
def _forget_model() -> None:
    global _MODEL
    _MODEL = None


def model() -> NetModel:
    global _MODEL
    if _MODEL is None:
        _MODEL = NetModel()
    return _MODEL


def curtailment(order: np.ndarray, ms: int, k: int, years, hp, ev, *, method: str = "doe",
                policy: str = REF_POLICY, verify: str = "full") -> dict:
    """Curtailment of the non-firm adopters order[ms:k] summed over `years`.

    `verify` goes to doe.compute: the bisections pass "critical", the points they publish are
    verified in full and report `full_year_violations` (None when not checked).

    Both bases of the budget come from the same run: `z_pct` is the aggregate share (all their
    curtailed energy over all their solar energy), `z_customer_max_pct` the highest share of any
    one installation over the years, and `z_customer_year_max_pct` its highest in a single year.
    `per_customer` holds the energies behind them, in the order of order[ms:k].
    """
    m = model()
    C = m.C
    nf = order[ms:k]
    pvm = pv_mask(order, k, C)
    curt = pot = 0.0
    per_year = []
    kappa = None
    full = 0 if method == "doe" and verify == "full" else None
    cust_curt, cust_pot, year_max = np.zeros(len(nf)), np.zeros(len(nf)), np.zeros(len(nf))
    for y in years:
        arr = Scenario(year=y, pv=pvm, hp=hp, ev=ev).arrays()
        pot_y = float(arr["pv"][nf].sum())
        if len(nf) == 0:
            per_year.append({"year": y, "curtailed_kwh": 0.0, "potential_kwh": pot_y})
            continue
        if method == "doe":
            r = doe.compute(m, arr, nf, policy=policy, verify=verify)
            c_y = float(r.curtailed.sum())
            c_c = r.curtailed.astype(float).sum(axis=1)
            if full is not None:
                full += r.full_year_violations
        else:
            if kappa is None:
                p_s, q_s = hosting.summer_snapshot(pv_mask(order, ms, C))
                kappa, _ = doe.fixed_cap(m, arr, nf, p_s, q_s)
            cap = doe.customer_caps()[nf]
            cut = np.maximum(np.clip(arr["p_net"][nf], 0, None) - kappa * cap[:, None], 0)
            c_y = float(cut.sum())
            c_c = cut.astype(float).sum(axis=1)
        p_c = arr["pv"][nf].astype(float).sum(axis=1)
        year_max = np.maximum(year_max, share_pct(c_c, p_c))
        cust_curt += c_c
        cust_pot += p_c
        curt += c_y
        pot += pot_y
        per_year.append({"year": y, "curtailed_kwh": c_y, "potential_kwh": pot_y})
    cust_share = share_pct(cust_curt, cust_pot)
    return {"curtailed_kwh": curt, "potential_kwh": pot, "z_pct": 100.0 * curt / pot if pot > 0 else 0.0,
            "z_customer_max_pct": float(cust_share.max()) if len(nf) else 0.0,
            "z_customer_year_max_pct": float(year_max.max()) if len(nf) else 0.0,
            "kappa": kappa, "per_year": per_year, "full_year_violations": full,
            "per_customer": {"curtailed_kwh": cust_curt, "potential_kwh": cust_pot, "share_pct": cust_share,
                             "year_max_pct": year_max}}


def within_pct(c: dict, z_star: float) -> float:
    """The share (%) of a curtailment's installations whose own share over the years is inside
    the budget (all of them when there are none)."""
    share = c["per_customer"]["share_pct"]
    return float(100.0 * np.mean(share <= z_star + 1e-9)) if len(share) else 100.0


def analyze_order(args: tuple) -> dict:
    """The capacity of one adoption order by every method: `(order, years, z_star)`, and a fourth
    item False for the capacity part alone (the static and the hourly study, no curtailment search).

    The envelope capacity is searched on both bases of the budget, on one memo of the runs:
    `doe` holds the aggregate share to `z_star` (the headline), `doe_installation` every
    installation's own share over the years. The second can only be lower, so it is searched
    between the time-series capacity and the first. `z_doe_*` and `customers_within_pct`
    describe the `doe` point; `z_doe_installation` the other one, verified in full the same way.
    """
    o, years, z_star = args[:3]
    envelopes = bool(args[3]) if len(args) > 3 else True
    m = model()
    C = m.C
    hp, ev = background_masks(C)
    order = adoption_order(o, C)
    cap = doe.customer_caps()
    kwp = customers()["kwp"].to_numpy()
    t0 = time.perf_counter()

    def kw(k):
        return {"adopters": int(k), "kw_ac": float(cap[order[:k]].sum()), "kwp": float(kwp[order[:k]].sum())}

    # the capacity: the static and the hourly study over the MV band, each the lower of its two ends
    band = hosting.order_capacity(band_models(), order, hp, ev, years)
    row = {"order": o, "static": kw(band["static"]), "timeseries": kw(band["timeseries"]),
           "binding_mv_pu": band["binding_mv_pu"],
           "by_end": {f"{e:.2f}": {k: kw(n) for k, n in r.items()} for e, r in band["by_end"].items()}}
    if "static_violation_hours" in band:
        # the static method admits more than the record carries (finding P1): said in hours, never
        # published as the hourly figure
        row.update(static_violation_hours=band["static_violation_hours"],
                   static_violation_mv_pu=band["static_violation_mv_pu"])
    if not envelopes:
        return {**row, "seconds": time.perf_counter() - t0}
    # the envelope studies are an experimental module computed at the nominal MV voltage, so they
    # are searched from, and compared with, the two studies at that voltage (`nominal`)
    at = band["by_end"].get(round(float(m.vm_slack), 4))
    if at is None:
        ms_n = max(hosting.static_adopters(m, order, hp, ev), 0)
        at = {"static": ms_n, "timeseries": hosting.ts_adopters(m, order, hp, ev, years, lo=ms_n)}
    row["nominal"] = {"mv_pu": float(m.vm_slack), "static": kw(at["static"]), "timeseries": kw(at["timeseries"])}
    mts = at["timeseries"]
    ms = min(at["static"], mts)        # the envelopes' firm houses are the ones every hour carries
    yf = largest_true(lambda k: curtailment(order, ms, k, years, hp, ev, method="fixed")["z_pct"] <= z_star, ms, C)
    runs: dict[int, dict] = {}

    def searched(k: int) -> dict:
        if k not in runs:
            runs[k] = curtailment(order, ms, k, years, hp, ev, verify="critical")
        return runs[k]

    yd = largest_true(lambda k: searched(k)["z_pct"] <= z_star, mts, C)
    yd_i = largest_true(lambda k: searched(k)["z_customer_max_pct"] <= z_star, mts, yd)
    z_at_yd = curtailment(order, ms, yd, years, hp, ev)
    z_at_ydi = z_at_yd if yd_i == yd else curtailment(order, ms, yd_i, years, hp, ev)
    z_at_yf = curtailment(order, ms, yf, years, hp, ev, method="fixed")
    doe.require_verified(z_at_yd["full_year_violations"], f"order {o}, {yd} adopters (aggregate budget)")
    doe.require_verified(z_at_ydi["full_year_violations"], f"order {o}, {yd_i} adopters (per-installation budget)")

    return {**row, "firm_adopters": int(ms), "fixed_cap": kw(yf), "doe": kw(yd),
            "doe_installation": kw(yd_i),
            "z_doe_pct": z_at_yd["z_pct"], "z_fixed_pct": z_at_yf["z_pct"], "kappa": z_at_yf["kappa"],
            "z_doe_customer_max_pct": z_at_yd["z_customer_max_pct"],
            "z_doe_customer_year_max_pct": z_at_yd["z_customer_year_max_pct"],
            "customers_within_pct": within_pct(z_at_yd, z_star),
            "z_doe_installation": {"z_pct": z_at_ydi["z_pct"], "customer_max_pct": z_at_ydi["z_customer_max_pct"],
                                   "customer_year_max_pct": z_at_ydi["z_customer_year_max_pct"],
                                   "full_year_violations": z_at_ydi["full_year_violations"]},
            # beyond the firm state (DoeResult.full_year_violations), unlike the showcase's
            # verification.doe_full_year_violations, which counts every export-side hour
            "doe_full_year_violations_beyond_firm": z_at_yd["full_year_violations"],
            "seconds": time.perf_counter() - t0}


def _curve_point(args) -> dict:
    o, ms, k, years = args
    m = model()
    hp, ev = background_masks(m.C)
    order = adoption_order(o, m.C)
    d = curtailment(order, ms, k, years, hp, ev)
    doe.require_verified(d["full_year_violations"], f"curve point of order {o}, {k} adopters")
    f = curtailment(order, ms, k, years, hp, ev, method="fixed")
    cap = doe.customer_caps()
    return {"adopters": k, "kw_ac": float(cap[order[:k]].sum()), "z_doe_pct": d["z_pct"],
            "z_doe_customer_max_pct": d["z_customer_max_pct"],
            "z_doe_customer_year_max_pct": d["z_customer_year_max_pct"],
            "z_fixed_pct": f["z_pct"], "kappa": f["kappa"], "full_year_violations": d["full_year_violations"],
            "z_doe_by_year": [100 * p["curtailed_kwh"] / p["potential_kwh"] if p["potential_kwh"] else 0
                              for p in d["per_year"]]}


def _risk_case(args) -> dict:
    o, ms, k, year, seed = args
    m = model()
    hp, ev = background_masks(m.C)
    order = adoption_order(o, m.C)
    nf = order[ms:k]
    arr = Scenario(year=year, pv=pv_mask(order, k, m.C), hp=hp, ev=ev, load_seed=seed).arrays()
    r = doe.compute(m, arr, nf, policy=REF_POLICY)
    doe.require_verified(r.full_year_violations, f"risk case of {year}, seed {seed}")
    pot = arr["pv"][nf].sum(axis=1)
    return {"year": year, "seed": seed, "curtailed_kwh": r.curtailed.sum(axis=1).astype(float).tolist(),
            "potential_kwh": pot.astype(float).tolist(), "critical_hours": r.info.get("critical_hours", 0),
            "verified_violations": r.verified_violations, "full_year_violations": r.full_year_violations}


# ------------------------------------------------------------------------------------ orchestration


def _versions() -> dict[str, str]:
    """Library versions behind the numbers, for reproducibility (engine/stamp.py)."""
    return versions()

# The two parts of a computation (task 1.7 of the technical review of 14-11-2026). What is sold, the
# hourly capacity and the requests, is the first; the envelopes, an experimental module, the second.
PARTS = ("capacity", "envelopes")
# the extra stages of each part. "requests" and "tornado" are in both: the capacity part writes the
# static baseline and the sensitivity of the static and the hourly study, and the envelopes part the
# envelope baseline too and the sensitivity with envelopes.
CAPACITY_STAGES = ("requests", "hourly", "tornado", "consumption", "phases", "validation", "protection")
ENVELOPE_STAGES = ("national", "requests", "scenarios", "tornado", "mvband", "foresight", "intraday",
                   "overinstallation", "operation")


def parts_on_disk() -> list[str]:
    """The parts whose results are in this data folder: the capacity's capacity per order, hourly
    deployment and consumption capacity; the envelopes' showcase."""
    have = []
    if all(processed("results", n).exists() for n in ("hosting_summary.json", "hourly.json", "consumption.json")):
        have.append("capacity")
    if processed("results", "showcase.json").exists():
        have.append("envelopes")
    return have


def compute_all(quick: bool = False, workers: int = 6, parts=PARTS) -> None:
    """The whole computation, or the parts of it named in `parts` (PARTS). `workers` processes run the
    parallel stages: six for the reference network on a 16 GB machine, two for a network built while
    the server is running. The envelopes part searches every order's envelope capacity again (it
    needs the static and the hourly study of each, which come back the same), so it runs as well
    after the capacity part as with it."""
    from . import mv

    if mv.is_medium_voltage():
        # a medium-voltage project: its studies are each bus's capacity (engine/mv.py); the low-voltage
        # ones, house after house, do not apply, and it has no envelope studies
        if set(parts) == {"envelopes"}:
            raise ValueError("a medium-voltage project has no envelope studies")
        mv.compute(quick=quick)
        return
    parts = tuple(p for p in PARTS if p in set(parts))
    if "envelopes" in parts:
        from .scenario import pv_tan_phi

        if pv_tan_phi() > 0.0:
            raise ValueError("the envelope studies are computed with the inverters at cos φ 1: set pv_power_factor "
                             "to 1 in the study criteria, or compute the capacity alone (compute --part capacity)")
    if not parts:
        raise ValueError(f"no part to compute: name one of {', '.join(PARTS)}")
    envelopes = "envelopes" in parts
    warnings.filterwarnings("ignore")
    cfg = settings()
    years = cfg.weather_years if not quick else (cfg.reference_year,)
    n_orders = N_ORDERS if not quick else 4
    z_star = A("z_star_pct")
    C = model().C
    t0 = time.perf_counter()

    # 1) nodal hosting capacity maps, 2) hosting capacity per adoption order (parallel)
    per_order, _summary = capacity(years, n_orders, z_star, workers, t0=t0, envelopes=envelopes)
    if "capacity" in parts:
        write_series(cfg.reference_year)
    stages = set(CAPACITY_STAGES if "capacity" in parts else ()) | set(ENVELOPE_STAGES if envelopes else ())
    if not envelopes:
        compute_extra(quick, t0=t0, only=stages, workers=min(workers, 4), envelopes=False)
        write_meta(quick, years, t0)
        return

    # 3) showcase: the order whose DOE capacity is the median
    yd = np.array([r["doe"]["kw_ac"] for r in per_order])
    best = per_order[int(np.argsort(yd)[len(yd) // 2])]
    o = best["order"]
    ms, mts, k = firm_of(best), at_nominal(best)["timeseries"]["adopters"], best["doe"]["adopters"]
    showcase(o, ms, mts, k, years, quick)
    log.info("showcase done (%.0f s)", time.perf_counter() - t0)

    # 4) curve of curtailment vs deployment for the showcase order
    ks = sorted(set(list(range(ms, C + 1, 4 if not quick else 12))
                    + [C, mts, k, best["doe_installation"]["adopters"]]))
    with ProcessPoolExecutor(max_workers=workers, initializer=_init_worker) as ex:
        pts = list(ex.map(_curve_point, [(o, ms, kk, tuple(years)) for kk in ks]))
    _write("zcurve.json", {"order": o, "static_adopters": ms, "timeseries_adopters": mts, "doe_adopters": k,
                           "doe_installation_adopters": best["doe_installation"]["adopters"],
                           "z_star_pct": z_star, "years": list(years), "points": pts})
    log.info("curve done (%.0f s)", time.perf_counter() - t0)

    # 5) risk: every weather year × load seeds for the showcase deployment
    seeds = (0, 1, 2) if not quick else (0,)
    cases = [(o, ms, k, y, s) for y in years for s in seeds]
    with ProcessPoolExecutor(max_workers=workers, initializer=_init_worker) as ex:
        risk = list(ex.map(_risk_case, cases))
    write_risk(risk, o, ms, k)
    log.info("risk done (%.0f s)", time.perf_counter() - t0)

    compute_extra(quick, t0=t0, only=stages, workers=min(workers, 4), envelopes=True)
    write_meta(quick, years, t0)


def write_meta(quick: bool, years, t0: float) -> None:
    """results/meta.json, the end of a computation: when, how, and the parts now on disk. Then the
    computation's report is kept beside its results (report/build.archive), where ReportLab is
    installed: every study leaves the document that states it, as a planning tool's does."""
    cfg = settings()
    _write("meta.json", {"computed_at": pd.Timestamp.now(tz="UTC").isoformat(), "quick": quick,
                         "seconds": time.perf_counter() - t0, "site": cfg.site.name,
                         "reference_year": cfg.reference_year, "policy": REF_POLICY,
                         "years": list(years), "parts": parts_on_disk(), "versions": _versions()})
    log.info("compute finished in %.0f s", time.perf_counter() - t0)
    try:
        from ..report import build

        build.archive()
    except Exception as exc:  # noqa: BLE001 - the report never costs a finished computation its results
        log.warning("the report of this computation was not written: %s", exc)


def capacity(years, n_orders: int, z_star: float, workers: int = 1, t0: float | None = None,
             extra: dict | None = None, envelopes: bool = True) -> tuple[list[dict], dict]:
    """The first two stages of the computation, written to results/: the nodal maps (nodal.json)
    and the capacity of every adoption order with their spread (hosting_summary.json, with the
    fields of `extra` added). `workers` > 1 runs the orders in that many processes; with one,
    they run in this process (a study's station). `envelopes` False measures the static and the
    hourly study alone, and the summary holds only those. Returns the orders and the summary."""
    t0 = t0 if t0 is not None else time.perf_counter()
    m = model()
    C = m.C
    hp, ev = background_masks(C)
    # each house alone, over the MV band: generation at the end that leaves it the least room,
    # consumption at the low end, where the voltage drop and the currents are both at their worst
    models = band_models()
    nodal_pv = np.minimum.reduce([hosting.nodal_pv_hc(mm) for mm in models.values()])
    nodal_imp = hosting.nodal_import_hc(models[min(models)], hp, ev)
    cust = customers()
    _write("nodal.json", {
        "customers": cust["cid"].tolist(),
        "pv_kw": np.round(nodal_pv, 2), "import_kw": np.round(nodal_imp, 2),
        "fuse_kva": cust["fuse_kva"].tolist(), "cap_kw": np.round(doe.customer_caps(), 2),
        "winter_design": {k: v for k, v in hosting.winter_design_load().items()
                          if k in ("year", "hour", "t_air", "peak_kw")},
    })
    log.info("nodal HC done (%.0f s)", time.perf_counter() - t0)

    jobs = [(o, tuple(years), z_star, envelopes) for o in range(n_orders)]
    if workers > 1:
        with ProcessPoolExecutor(max_workers=min(workers, n_orders), initializer=_init_worker) as ex:
            per_order = list(ex.map(analyze_order, jobs))
    else:
        per_order = [analyze_order(job) for job in jobs]
    log.info("orders done (%.0f s)", time.perf_counter() - t0)

    def stats(key: str, field: str) -> dict:
        return spread([r[key][field] for r in per_order])

    # only the measures computed: the envelope ones only with the envelopes
    keys = ("static", "timeseries") + (("fixed_cap", "doe", "doe_installation") if envelopes else ())
    binding = [r["binding_mv_pu"] for r in per_order]
    summary = {
        **(extra or {}),
        "z_star_pct": z_star, "years": list(years), "n_orders": n_orders, "customers": C,
        # the capacity is the lower of the two ends of the MV band, order by order; `binding_orders`
        # counts the orders each end binds (a tie counts for the high end)
        "mv_band_pu": list(hosting.band_ends()),
        "binding_orders": {f"{e:.2f}": int(sum(1 for b in binding if b == e)) for e in hosting.band_ends()},
        "total_cap_kw": float(doe.customer_caps().sum()), "total_kwp": float(cust["kwp"].sum()),
        "static_definition": hosting.static_definition(m),
        "parts": ["capacity", "envelopes"] if envelopes else ["capacity"],
        **({"budget_basis": {"doe": "aggregate", "doe_installation": "installation"}} if envelopes else {}),
        "measures": {k: {"kw_ac": stats(k, "kw_ac"), "kwp": stats(k, "kwp"), "adopters": stats(k, "adopters")}
                     for k in keys},
        "per_order": per_order,
    }
    if envelopes:
        # the two studies at the nominal MV voltage: what the envelope measures are compared with
        summary["nominal"] = {
            "mv_pu": float(m.vm_slack),
            "measures": {k: {f: spread([r["nominal"][k][f] for r in per_order]) for f in ("kw_ac", "kwp", "adopters")}
                         for k in ("static", "timeseries")}}
    _write("hosting_summary.json", summary)
    return per_order, summary


EXTRA_STAGES = ("national", "hourly", "requests", "scenarios", "tornado", "mvband", "foresight", "intraday",
                "overinstallation", "consumption", "phases", "validation", "protection", "operation")


def compute_extra(quick: bool = False, t0: float | None = None, only: set[str] | None = None,
                  workers: int = 4, envelopes: bool | None = None) -> None:
    """Stages that build on the capacity per order: request baselines, the hourly deployment, 2030
    scenarios, tornado, MV band, foresight, the intraday replica, over-installation, consumption
    capacity, validation. `only` runs a subset of EXTRA_STAGES and leaves meta.json alone.
    `envelopes` says whether the sensitivity searches the envelopes too and the requests get the
    envelope baseline; by default, whether the showcase is on disk. The stages that build on the
    showcase (scenarios, mvband, ...) need it. A medium-voltage project has none of them (ValueError).

    Heavy stages use `workers` processes (4 fits next to a desktop session in 16 GB).
    """
    from . import national, run_extra

    from . import mv

    if mv.is_medium_voltage():
        raise ValueError("a medium-voltage project has no extra stages: `kapacitet compute` runs its studies")
    warnings.filterwarnings("ignore")
    cfg = settings()
    t0 = t0 if t0 is not None else time.perf_counter()
    years = cfg.weather_years if not quick else (cfg.reference_year,)
    z_star = A("z_star_pct")
    if envelopes is None:
        envelopes = processed("results", "showcase.json").exists()
    whole = only is None
    if whole and not envelopes:
        # a data folder with the capacity alone: the stages that build on the showcase have nothing to
        # build on, so the capacity part's are the run
        log.info("no showcase.json: the capacity part's stages only (the envelope ones need compute --part envelopes)")
        only = set(CAPACITY_STAGES)
    want = (lambda name: True) if only is None else (lambda name: name in only)

    def showcase_order() -> tuple[dict, int, int]:
        sc = json.loads(processed("results", "showcase.json").read_text(encoding="utf-8"))
        return sc, sc["order"], sc["firm"]

    def sensitivity_order() -> int:
        """The showcase's order with the envelopes; without them, the hourly study's median order."""
        if envelopes:
            return showcase_order()[1]
        from . import hourly
        chosen = hourly.pick(json.loads(processed("results", "hosting_summary.json").read_text(encoding="utf-8")))
        if chosen is None:
            raise RuntimeError("hosting_summary.json has no adoption order: compute the capacity first")
        return chosen["order"]
    if want("national"):
        national.build()
    if want("hourly"):
        # first: without a showcase, the request's static baseline is this deployment's static houses
        # the hourly study's deployment of the median order, verified, and what the next house breaks
        from . import hourly
        doc, state = hourly.compute(json.loads(processed("results", "hosting_summary.json").read_text(encoding="utf-8")))
        hourly.write(doc, state)
        log.info("hourly deployment done (%.0f s)", time.perf_counter() - t0)
    if want("requests"):
        run_extra.request_baselines(years, envelopes=envelopes)
        log.info("request baselines done (%.0f s)", time.perf_counter() - t0)
    if want("scenarios"):
        _, o, ms = showcase_order()
        run_extra.scenarios_2030(o, ms, cfg.reference_year, quick, workers=workers)
        log.info("2030 scenarios done (%.0f s)", time.perf_counter() - t0)
    if want("tornado"):
        run_extra.tornado(sensitivity_order(), years, z_star, workers=workers, envelopes=envelopes)
        log.info("tornado done (%.0f s)", time.perf_counter() - t0)
    if want("mvband"):
        sc, o, ms = showcase_order()
        run_extra.mv_band(o, ms, sc["adopters"], years, z_star, workers=workers)
        log.info("MV band done (%.0f s)", time.perf_counter() - t0)
    if want("foresight"):
        run_extra.foresight(years, z_star, workers=workers)
        log.info("foresight done (%.0f s)", time.perf_counter() - t0)
    if want("intraday"):
        run_extra.intraday(years, z_star, workers=workers)
        log.info("intraday replica done (%.0f s)", time.perf_counter() - t0)
    if want("overinstallation"):
        run_extra.overinstallation(workers=workers)
        log.info("over-installation done (%.0f s)", time.perf_counter() - t0)
    if want("consumption"):
        run_extra.consumption(years, N_ORDERS if not quick else 4, workers=workers)
        log.info("consumption capacity done (%.0f s)", time.perf_counter() - t0)
    if want("phases"):
        run_extra.phase_cost()
        log.info("phase cost done (%.0f s)", time.perf_counter() - t0)
    if want("validation"):
        run_extra.validation()
    if want("protection"):
        from . import protection
        protection.write()
    if want("operation"):
        from . import operation
        operation.build()
        log.info("operation done (%.0f s)", time.perf_counter() - t0)
    if not whole:
        log.info("stages %s finished in %.0f s", ",".join(sorted(only)), time.perf_counter() - t0)
        return
    write_meta(quick, years, t0)


def showcase(o: int, ms: int, mts: int, k: int, years, quick: bool) -> None:
    """Detailed results for one representative deployment in the reference year."""
    cfg = settings()
    y = cfg.reference_year
    m = model()
    C = m.C
    hp, ev = background_masks(C)
    order = adoption_order(o, C)
    nf = order[ms:k]
    firm = order[:ms]
    pvm = pv_mask(order, k, C)
    arr = Scenario(year=y, pv=pvm, hp=hp, ev=ev).arrays()
    idx = year_index(y)
    H = len(idx)
    cust = customers()

    policies = {}
    results = {}
    for pol in ("maxmin", "prorata", "propfair", "maxtotal"):
        t0 = time.perf_counter()
        r = doe.compute(m, arr, nf, policy=pol)
        doe.require_verified(r.full_year_violations, f"showcase, policy {pol}, {y}")
        results[pol] = r
        pot = arr["pv"][nf].sum(axis=1)
        curt = r.curtailed.sum(axis=1)
        limited_h = (r.curtailed > 1e-3).sum(axis=1)
        frac = np.divide(curt, pot, out=np.zeros_like(curt), where=pot > 0)
        jain = float(frac.sum() ** 2 / (len(frac) * (frac ** 2).sum())) if (frac ** 2).sum() > 0 else 1.0
        econ = economics.value_sek(r.curtailed, y)
        dist = m.dist_m[nf]
        policies[pol] = {
            "curtailed_kwh": float(curt.sum()), "potential_kwh": float(pot.sum()),
            "z_pct": float(100 * curt.sum() / pot.sum()) if pot.sum() else 0.0,
            "z_all_pct": float(100 * curt.sum() / arr["pv"].sum()),
            "intervention_hours": int((r.curtailed.sum(axis=0) > 1e-3).sum()),
            "critical_hours": int(r.info.get("critical_hours", 0)),
            "customer_hours_limited": int(limited_h.sum()),
            "max_customer_z_pct": float(100 * frac.max()) if len(frac) else 0.0,
            "jain_index": jain,
            "corr_distance_curtailment": float(np.corrcoef(dist, frac)[0, 1]) if frac.std() > 0 else 0.0,
            "economics": econ, "iterations": r.iterations, "backoff_hours": r.backoff_hours,
            "verified_violations": r.verified_violations, "full_year_violations": r.full_year_violations,
            "seconds": time.perf_counter() - t0,
            "per_customer": {"cid": cust["cid"].to_numpy()[nf].tolist(), "curtailed_kwh": np.round(curt, 1),
                             "z_pct": np.round(100 * frac, 3), "hours_limited": limited_h,
                             "dist_m": np.round(dist, 1)},
        }
        log.info("showcase %s: Z=%.2f%% critical h=%d (%.1f s)", pol, policies[pol]["z_pct"],
                 policies[pol]["critical_hours"], policies[pol]["seconds"])

    r = results[REF_POLICY]
    # Full-year nonlinear verification with the envelopes applied, kept for the map.
    full = doe.verify_full_year(m, arr, r, keep_state=True)
    doe.require_verified(full["violation_hours"], f"showcase state, policy {REF_POLICY}, {y}",
                         nonconverged_hours=full["nonconverged_hours"])
    p_doe, res_doe, v_doe = full["p"], full["result"], full["violations"]
    res_unc = m.solve(arr["p_net"], arr["q"])
    v_unc = m.violations(res_unc, arr["p_net"])
    p_static = Scenario(year=y, pv=pv_mask(order, ms, C), hp=hp, ev=ev).arrays()
    res_st = m.solve(p_static["p_net"], p_static["q"])
    v_st = m.violations(res_st, p_static["p_net"])

    # Screen validation: every hour the full nonlinear run flags must be in the linear screen.
    screened = set(m.screen_export(arr["p_net"], arr["q"]).tolist())
    missed = int(sum(1 for h in np.flatnonzero(v_unc.export_side) if h not in screened))

    hod, doy = hour_of_day(idx), day_of_year(idx)
    n_days = H // 24

    def grid(values: np.ndarray) -> list:
        g = np.zeros((24, n_days))
        g[hod, doy] = values
        return np.round(g, 3).tolist()

    heat = {
        "limited_customers": grid((r.curtailed > 1e-3).sum(axis=0)),
        "curtailed_kw": grid(r.curtailed.sum(axis=0)),
        "uncontrolled_violation": grid(v_unc.export_side.astype(float)),
        "uncontrolled_vmax": grid(v_unc.vmax),
        "uncontrolled_trafo_loading": grid(v_unc.trafo_loading),
    }
    _write("heatmaps.json", {"year": y, "days": n_days, "tz": "UTC+1", **heat})

    showcase_obj = {
        "year": y, "order": o, "adopters": k, "firm": ms, "timeseries_adopters": mts,
        "firm_cids": cust["cid"].to_numpy()[firm].tolist(), "nonfirm_cids": cust["cid"].to_numpy()[nf].tolist(),
        "pv_cids": cust["cid"].to_numpy()[order[:k]].tolist(),
        "kw_ac_firm": float(doe.customer_caps()[firm].sum()), "kw_ac_total": float(doe.customer_caps()[order[:k]].sum()),
        "policies": {pol: {kk: vv for kk, vv in d.items()} for pol, d in policies.items()},
        "verification": {
            # every export-side violation hour of the year with the envelopes held, the hours the
            # firm customers alone break included; `_beyond_firm` leaves those out, as every
            # DoeResult.full_year_violations does, and `doe_firm_violation_hours` counts them
            "doe_full_year_violations": full["export_violation_hours"],
            "doe_full_year_violations_beyond_firm": full["violation_hours"],
            "doe_firm_violation_hours": full["firm_violation_hours"],
            "doe_max_voltage_pu": float(v_doe.vmax.max()), "doe_max_trafo_loading_pct": float(v_doe.trafo_loading.max()),
            "doe_max_line_loading_pct": float(v_doe.max_line_loading.max()),
            "uncontrolled_violation_hours": int(v_unc.export_side.sum()),
            "uncontrolled_overvoltage_hours": int(v_unc.over_v.sum()),
            "uncontrolled_trafo_overload_hours": int(v_unc.trafo_rev.sum()),
            "uncontrolled_line_overload_hours": int(v_unc.line_rev.sum()),
            "uncontrolled_max_voltage_pu": float(v_unc.vmax.max()),
            "uncontrolled_max_trafo_loading_pct": float(v_unc.trafo_loading.max()),
            "static_violation_hours": int(v_st.export_side.sum()),
            "screen_missed_hours": missed, "screen_candidate_hours": len(screened),
            "pf_iterations": full["pf_iterations"],
            "pf_nonconverged_hours": full["nonconverged_hours"],
            "pf_max_mismatch": full["pf_max_mismatch"],
        },
        "energy": {
            "pv_kwh": float(arr["pv"].sum()), "load_kwh": float(arr["load"].sum()),
            "curtailed_kwh": float(r.curtailed.sum()),
        },
    }
    _write("showcase.json", showcase_obj)

    # The paperwork the agreement leaves behind: one row per curtailment with the component
    # that was out of room, and the annual filing derived from it.
    trail = compliance.audit_trail(m, r, arr, y, cids=cust["cid"].to_numpy())
    write_text_atomic(processed("results", "audit_trail.csv"), trail.events.to_csv(index=False))
    report = compliance.annual_report(trail, r, cids=cust["cid"].to_numpy())
    _write("compliance.json", report)
    write_text_atomic(processed("results", "compliance.txt"), compliance.report_text(report))
    log.info("compliance: %d events in %d hours, %.0f kWh",
             len(trail.events), trail.hours_with_curtailment, trail.energy_kwh)

    # State payloads for the time slider (uint8, time-major) and per-hour aggregates.
    write_state("static", res_st, v_st, p_static["p_net"], p_static["pv"], p_static["load"], None)
    write_state("uncontrolled", res_unc, v_unc, arr["p_net"], arr["pv"], arr["load"], None)
    pv_real = arr["pv"].astype(float).copy()
    pv_real[nf] -= r.curtailed
    write_state("doe", res_doe, v_doe, p_doe, pv_real, arr["load"], r.curtailed.sum(axis=0))
    # envelopes of the non-firm customers (kW, float16) for the request / customer views
    env = r.envelope(H).astype(np.float16)
    save_npy(processed("ui", "envelopes_doe.npy"), env)
    _write("envelopes_index.json", {"cids": cust["cid"].to_numpy()[nf].tolist(), "hours": H})


def write_state(name: str, res, viol, p_net, pv, load, curtailed_total, folder: tuple[str, ...] = ("ui",)) -> None:
    """One scenario's year for the map (the contract is engine/stateblob.py)."""
    header, blob = state_blob(name, res, viol, p_net, pv, load, curtailed_total)
    write_bytes_atomic(processed(*folder, f"state_{name}.bin"), blob)
    write_json_atomic(processed(*folder, f"state_{name}.json"), header, indent=None, default=_default)


def state_blob(name: str, res, viol, p_net, pv, load, curtailed_total) -> tuple[dict, bytes]:
    """One scenario's year for the map as its header and its blob, wherever they are written."""
    m = model()
    agg = {
        "trafo_loading": np.round(res.trafo_loading, 2), "trafo_p_kw": np.round(res.trafo_p_mw * 1000, 2),
        "vmax": np.round(viol.vmax, 4), "vmin": np.round(viol.vmin, 4),
        "max_line_loading": np.round(viol.max_line_loading, 2),
        "violation": viol.export_side.astype(int) | viol.import_side.astype(int),
        "pv_kw": np.round(np.asarray(pv).sum(axis=0), 2), "load_kw": np.round(np.asarray(load).sum(axis=0), 2),
        "curtailed_kw": np.round(curtailed_total, 2) if curtailed_total is not None else None,
    }
    return encode_state(name, np.abs(res.v), res.line_loading, np.asarray(p_net),
                        m.net.bus.index.tolist(), m.net.line.index.tolist(), agg)


def write_risk(risk: list[dict], o: int, ms: int, k: int) -> None:
    rows = []
    for r in risk:
        c, p = np.array(r["curtailed_kwh"]), np.array(r["potential_kwh"])
        rows.append({"year": r["year"], "seed": r["seed"], "z_pct": 100 * c.sum() / p.sum() if p.sum() else 0.0,
                     "curtailed_kwh": float(c.sum()), "potential_kwh": float(p.sum()),
                     "critical_hours": r["critical_hours"], "verified_violations": r["verified_violations"],
                     "full_year_violations": r.get("full_year_violations")})
    z = np.array([row["z_pct"] for row in rows])
    full = [row["full_year_violations"] for row in rows]
    for row in rows:
        doe.require_verified(row["full_year_violations"], f"risk case of {row['year']}, seed {row['seed']}")
    tail = np.sort(z)[-max(1, int(np.ceil(0.05 * len(z)))):]
    # per-customer annual curtailment share across all cases
    cust_z = np.array([np.divide(np.array(r["curtailed_kwh"]), np.array(r["potential_kwh"]),
                                 out=np.zeros(len(r["potential_kwh"])), where=np.array(r["potential_kwh"]) > 0)
                       for r in risk]) * 100
    ghi = {}
    from ..profiles.weather import load_weather
    for y in sorted({row["year"] for row in rows}):
        ghi[y] = float(load_weather(y)["ghi"].sum() / 1000.0)
    _write("risk.json", {
        "order": o, "firm": ms, "adopters": k, "cases": rows,
        "stats": {"mean_z_pct": float(z.mean()), "p90_z_pct": float(np.percentile(z, 90)),
                  "worst_z_pct": float(z.max()), "cvar95_z_pct": float(tail.mean()), "n_cases": int(len(z)),
                  # every case verified in every hour with the envelopes held (doe.verify_full_year)
                  "full_year_violations": int(sum(full))},
        "customer_z_pct": {"mean": np.round(cust_z.mean(axis=0), 3), "p90": np.round(np.percentile(cust_z, 90, axis=0), 3),
                           "max": np.round(cust_z.max(axis=0), 3)},
        "ghi_kwh_m2": ghi,
    })


def write_series(year: int) -> None:
    from ..profiles.weather import load_weather
    w = load_weather(year)
    p = economics.hourly(year)
    idx = year_index(year)
    _write(f"series_{year}.json", {
        "year": year, "start_utc": idx[0].isoformat(), "hours": len(idx), "tz_display": "UTC+1",
        "ghi": np.round(w["ghi"].to_numpy(), 1), "t_air": np.round(w["t_air"].to_numpy(), 1),
        "price_sek_kwh": np.round(p["sek_kwh"].to_numpy(), 4) if p is not None else None,
    })
