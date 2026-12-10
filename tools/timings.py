"""How long the program takes to answer (V2 of the review of 8-12-2026), measured, never estimated.

    python tools/timings.py [--repeat 3] [--out docs/timings.json]

On the open project's data, writing nothing there but the engine's own cache of baseline injections
(data/requests/cache, which a running server writes too), it times what a DSO's handläggare waits for:

- a connection request (solar, a charger and a heat pump at one house) checked across the MV band as
  the application checks it (engine/request.check), the reference year verified hour by hour: the
  live answer;
- the same request verified in every weather year, which is what an approval in the queue verifies;
- a new connection point next to the substation (engine/newpoint.py): what every hour takes and,
  for the part above it, the hours a connection with conditions would be held back;
- the capacity report as a PDF (report/build.project_pdf), the archivable document of a study.

Each is run `--repeat` times after one warm-up (the models and baselines read once, as a running
server holds them) and the median is kept, with the machine it ran on. How long the same answers take
by hand today is the interviews' question (respuestas_formulario_gsj: "how long a connection
assessment takes"): it is not measured here and no figure for it is written.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]


def _machine() -> dict:
    sys.path.insert(0, str(HERE / "src"))
    from kapacitet import machine

    mem = machine.free_memory()
    total_gb = round(mem["total_gb"], 1) if mem else None
    return {"system": platform.system(), "release": platform.release(), "processor": platform.processor(),
            "cpus": os.cpu_count(), "memory_gb": total_gb, "python": platform.python_version()}


def _time(fn, repeat: int) -> dict:
    fn()                                           # warm-up: the models and baselines read once
    runs = []
    for _ in range(repeat):
        t0 = time.perf_counter()
        fn()
        runs.append(time.perf_counter() - t0)
    return {"median_s": statistics.median(runs), "min_s": min(runs), "max_s": max(runs), "runs": len(runs)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repeat", type=int, default=3)
    ap.add_argument("--out", default=str(HERE / "docs" / "timings.json"))
    args = ap.parse_args(argv)
    os.environ.setdefault("KAPACITET_WARM", "0")
    import warnings

    warnings.filterwarnings("ignore")
    sys.path.insert(0, str(HERE / "src"))
    from kapacitet.config import settings
    from kapacitet.engine import hosting, newpoint
    from kapacitet.engine import request as rq
    from kapacitet.engine.run import background_masks
    from kapacitet.paths import processed_ro
    from kapacitet.report import build

    cfg = settings()
    ends = [float(e) for e in hosting.band_ends()]
    band = (min(ends), max(ends))
    # the situation an application meets: the grid as it is today where the network came with its
    # equipment records, else the static limit reached (api/main.published_situation)
    name = "existing" if processed_ro("request", f"{rq.band_name('existing', band[0])}.json").exists() else "static"
    base = rq.model_at(band[0])
    hp, ev = background_masks(base.C)
    years = list(rq.Context(rq.band_name(name, band[0])).years(cfg.weather_years))
    # the house furthest from the substation: the hardest answer to give
    pick = base.cust.sort_values("dist_m").iloc[-1]
    req = rq.Request(cid=int(pick["cid"]), pv_kwp=10.0, ev_kw=11.0, hp=True, baseline=name)

    def live():
        rq.check(req, hp, ev, band, name=name)

    def approval():
        rq.check(req, hp, ev, band, name=name, verify_years=years)

    busbar = int(base.net.trafo["lv_bus"].iloc[0])
    point = newpoint.NewPoint(at_bus=busbar, service_m=30.0, fuse_a=63.0, pv_kw_ac=30.0, load_kw=22.0, annual_kwh=5000.0)

    def new_point():
        newpoint.assess(point, hp, ev, newpoint.contexts_for(name, ends, band=True))

    def report():
        build.project_pdf(lang="sv")

    cases = [("request_live", "A request (10 kWp of solar, an 11 kW charger, a heat pump) checked across the MV band, "
                              "the reference year verified", live),
             ("request_all_years", f"The same request verified in all {len(years)} weather years (what an approval verifies)",
              approval),
             ("new_point", "A new connection point at the substation's busbar (30 kW of solar, 22 kW of load)", new_point),
             ("report_pdf", "The capacity report as a PDF, in Swedish", report)]
    out = {"what": "how long the program takes to answer, measured by tools/timings.py",
           "at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "machine": _machine(),
           "project": {"customers": int(base.C), "weather_years": len(years), "situation": name,
                       "mv_band_pu": list(band), "request_cid": int(pick["cid"])},
           "repeat": args.repeat, "cases": {}}
    for key, label, fn in cases:
        r = _time(fn, args.repeat)
        out["cases"][key] = {"label": label, **{k: (round(v, 2) if isinstance(v, float) else v) for k, v in r.items()}}
        print(f"{key:18s} median {r['median_s']:7.2f} s  (min {r['min_s']:.2f}, max {r['max_s']:.2f})  {label}")
    out["today_by_hand"] = None
    out["today_note"] = ("How long the same answers take by hand today is a question for the interviews with DSOs; "
                         "no figure for it is written here.")
    Path(args.out).write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"written {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
