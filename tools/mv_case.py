"""The first medium-voltage case (V5 of the review of 8-12-2026), synthetic and labelled so.

    python tools/mv_case.py [--source ../data] [--out ../../tmp/mv-case] [--quick]

Makes a data folder of pandapower's CIGRE medium-voltage benchmark (feeder 1, 20 kV, grid/mv_example.py)
with the weather and the household pool of `--source`, computes its grid as it is today at both ends of
an HV band, and assesses three large new connections there as the application assesses a new
connection point (engine/newpoint.py): a 10 MW battery at the substation's busbar, a 2 MW charging hub
at the far end of the feeder and a 5 MW solar farm halfway. For each, what every hour of the weather
record takes and, for what it does not, the hours and the energy a connection with conditions would be
held back in each year: the question product B answers before a promoter signs.

The limits are a medium-voltage planning band of our own (MV_LIMITS), not a DSO's: they are written in
the results beside every figure. Writes docs/mv-first-case.json and docs/mv-first-case.md; the data
folder (`--out`) is a working copy and stays outside the repository.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]

# our placeholders for a medium-voltage study, said in its results: the DSO's own replace them
# (the HV source held between 1.02 and 1.04 pu stands in for the substation's on-load tap changer, which
# holds its 20 kV busbar there: the benchmark's transformer has no tap changer of its own)
MV_LIMITS = {"v_min_pu": 0.95, "v_max_pu": 1.05, "v_margin_pu": 0.0, "voltage_resolution_margin": "fixed",
             "mv_voltage_band_pu": [1.02, 1.04], "thermal_limit_pct": 100.0}
CASES = [
    {"key": "battery", "label": "A 10 MW battery at the substation's 20 kV busbar", "bus_name": "Bus 1",
     "pv_kw_ac": 10000.0, "export_profile": "flat", "load_kw": 10000.0, "fuse_a": 300.0, "service_m": 50.0},
    {"key": "charging", "label": "A 2 MW charging hub at the far end of the feeder", "bus_name": "Bus 11",
     "pv_kw_ac": 0.0, "export_profile": "flat", "load_kw": 2000.0, "fuse_a": 63.0, "service_m": 200.0},
    {"key": "solar", "label": "A 5 MW solar farm halfway along the feeder", "bus_name": "Bus 6",
     "pv_kw_ac": 5000.0, "export_profile": "solar", "load_kw": 0.0, "fuse_a": 150.0, "service_m": 500.0},
]
SERVICE = "NA2XS2Y 1x240 RM/25 12/20 kV"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--source", default=str(HERE / "data"), help="a data folder with weather and the household pool")
    ap.add_argument("--out", default=str(HERE.parent / "tmp" / "mv-case"), help="the case's data folder (a working copy)")
    ap.add_argument("--quick", action="store_true", help="the reference year alone")
    args = ap.parse_args(argv)
    out = Path(args.out).resolve()
    # the engine reads its data folder when it is imported: the case's, before anything is imported
    os.environ["KAPACITET_DATA_DIR"] = str(out)
    os.environ.setdefault("KAPACITET_WARM", "0")
    sys.path.insert(0, str(HERE / "src"))
    import warnings

    warnings.filterwarnings("ignore")
    from kapacitet import paths
    from kapacitet.cache import clear_all
    from kapacitet.config import set_overrides, settings
    from kapacitet.engine import newpoint
    from kapacitet.engine import request as rq
    from kapacitet.engine.run import background_masks
    from kapacitet.grid import mv_example

    assert Path(paths.DATA).resolve() == out, (paths.DATA, out)
    set_overrides(MV_LIMITS, layer="study")
    cfg = settings()
    src = Path(args.source).resolve()
    # the profiles of every weather year (the static snapshot reads them all); the grid as it is today,
    # and so the assessment, of the reference year alone with --quick
    every = [y for y in cfg.weather_years if (src / "processed" / "weather" / f"weather_{y}.parquet").exists()]
    years = [cfg.reference_year] if args.quick else every
    t0 = time.perf_counter()
    summary = mv_example.build(out, src, every, cfg.reference_year)
    clear_all()
    ends = sorted({float(e) for e in MV_LIMITS["mv_voltage_band_pu"]})
    for e in ends:
        m = rq.model_at(e)
        hp, ev = background_masks(m.C)
        rq.precompute(m, rq.band_name("existing", e), years, hp, ev)
    base = rq.model_at(ends[0])
    hp, ev = background_masks(base.C)
    by_name = {str(base.net.bus.at[b, "name"]): int(b) for b in base.net.bus.index}
    trafo_kva = float(base.pf.trafo_sn_mva) * 1000.0
    results = []
    for case in CASES:
        point = newpoint.NewPoint(at_bus=by_name[case["bus_name"]], service_m=case["service_m"], service_type=SERVICE,
                                  fuse_a=case["fuse_a"], pv_kw_ac=case["pv_kw_ac"], load_kw=case["load_kw"],
                                  annual_kwh=0.0, export_profile=case["export_profile"])
        res = newpoint.assess(point, hp, ev, newpoint.contexts_for("existing", ends, band=True), max_kw=trafo_kva)
        results.append({**case, "result": json.loads(json.dumps(res, default=float))})
        print(f"{case['key']}: done in {res['seconds']:.0f} s")
    doc = {"what": "a first medium-voltage case, synthetic: pandapower's CIGRE MV benchmark, feeder 1",
           "network": summary, "limits": MV_LIMITS, "years": years, "trafo_kva": trafo_kva, "cases": results,
           "seconds": time.perf_counter() - t0}
    (HERE / "docs" / "mv-first-case.json").write_text(json.dumps(doc, indent=1, default=float), encoding="utf-8")
    (HERE / "docs" / "mv-first-case.md").write_text(markdown(doc), encoding="utf-8")
    print(f"written docs/mv-first-case.json and .md ({doc['seconds']:.0f} s)")
    return 0


def _kw(x) -> str:
    return f"{float(x) / 1000.0:,.2f} MW".replace(",", " ")


def markdown(doc: dict) -> str:
    """The case in words, every figure from the results."""
    net, lim = doc["network"], doc["limits"]
    lines = ["# A first medium-voltage case (synthetic)", "",
             "Written by `tools/mv_case.py` from `docs/mv-first-case.json`; every figure below is from that file.",
             "This is V5 of the review of 8 December 2026 at its smallest useful size: the engine on a 20 kV",
             "network, with large connections assessed as the application assesses a new connection point.", "",
             "## The network and what is assumed", "",
             f"- **Network:** {net['site']}: {net['buses']} buses and {net['lines']} cable sections behind one "
             f"{net['trafo_type']} transformer, radial as CIGRE leaves its switches. A reference network, not a DSO's.",
             f"- **Load:** {net['customers']} medium-voltage points, each the benchmark's peak there; its hourly load "
             "is a sum of the synthetic households of the pool, as many as an annual energy of peak × "
             f"{net['placeholders']['residential_hours']:.0f} h (residential) or × {net['placeholders']['commercial_hours']:.0f} h "
             f"(commercial), scaled so that its highest hour of {net['reference_year']} is the benchmark's peak. Commercial "
             "load takes the households' shape: a simplification.",
             f"- **Limits (our placeholders, not a DSO's):** customer voltages {lim['v_min_pu']}–{lim['v_max_pu']} pu at the "
             f"20 kV points, the HV source between {lim['mv_voltage_band_pu'][0]} and {lim['mv_voltage_band_pu'][1]} pu (each end "
             "checked; it stands in for the substation's on-load tap changer holding its 20 kV busbar, as the benchmark's "
             f"transformer has none), cables and transformer at {lim['thermal_limit_pct']:.0f} % of their ratings.",
             "- **The transformer** serves this feeder alone: the load the benchmark puts on its busbar, which stands for its "
             "other feeders, is left out, so the busbar is free for a new connection.",
             f"- **Weather years:** {len(doc['years'])} ({doc['years'][0]}–{doc['years'][-1]}).", "",
             "## Three large connections", "",
             "| Connection | Asked | Every hour takes | Static snapshot | Held back with conditions (median year, range) | What stops more |",
             "|---|---|---|---|---|---|"]
    for c in doc["cases"]:
        r = c["result"]
        for side, part, asked in (("export", r.get("production"), c["pv_kw_ac"]), ("import", r.get("consumption"), c["load_kw"])):
            if part is None or asked <= 0:
                continue
            room = part["room_kw"] if side == "export" else part["room_with_household_kw"]
            static = part["static_kw"] if side == "export" else part["static_with_household_kw"]
            cond = part.get("conditional")
            mwh = f"{cond['kwh']['median'] / 1000.0:,.0f}".replace(",", " ") if cond else ""
            held = (f"{cond['hours']['median']:.0f} h ({cond['hours']['min']:.0f}–{cond['hours']['max']:.0f}), "
                    f"{mwh} MWh") if cond else "nothing: it fits every hour"
            b = part.get("binding") or {}
            stop = f"{b.get('reason_code', '–')} ({b.get('year', '–')})" if b else "–"
            what = "export" if side == "export" else "import"
            lines.append(f"| {c['label']} ({what}) | {_kw(asked)} | {_kw(room)} | {_kw(static)} | {held} | {stop} |")
    lines += ["", "Every weather year of a connection with conditions is verified with the nonlinear power flow. The",
              "closed-form room alone counts the point's active power, and here the reactive power of a load through the",
              "110/20 kV transformer's reactance is most of the voltage drop: left to it, the battery's charging was held",
              "back in one year of eleven instead of in every one, which is why the new point verifies every year.",
              "", "## What this shows, and what it does not", "",
              "- The engine needs nothing of low voltage to answer a medium-voltage question: the same power flow, the",
              "  same screens and the same verification, on a network at 20 kV behind a 110/20 kV transformer.",
              "- The far end of the feeder sits close to the lower voltage limit at peak load, so little new load fits",
              "  there firm; the busbar takes much more, and its limit is the far end's voltage too.",
              "- The answer a promoter of a battery or a charging hub signs against is the last two columns: the hours a",
              "  year a connection above what every hour takes would be held back, with the weather years' spread.",
              "- The same network is an example project in the app (*New project…*), with each bus's capacity and the new",
              "  connection point on its screens, and a DSO's own medium-voltage network comes in through the same contract",
              "  (docs/network-export-contract.md). Not done: the DSO's own limits and load profiles of large customers,",
              "  and validation against a DSO's network.",
              "  Each figure here is from a synthetic network and stays one until it is run on a DSO's."]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    raise SystemExit(main())
