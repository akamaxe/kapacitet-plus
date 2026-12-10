"""The studies of a medium-voltage project (V5 of the review of 8-12-2026: "medium voltage: yes it can
be done, this way").

A low-voltage project's studies add rooftop solar and home chargers house after house; on a 20 kV
feeder the questions are others: how much new generation and how much new load each 20 kV bus takes,
and, for a large connection above that, how many hours a year a connection with conditions would be
held back. This module answers the first for every bus of the network, with the machinery of a new
connection point (engine/newpoint.py): the largest solar farm and the largest constant load that every
hour of the weather record carries at that bus, verified with the nonlinear power flow at both ends of
the project's HV band, and what binds. The second is the new connection point itself, which the
application runs against the grid this module leaves (the "existing" situation at each end of the band).

The limits are the project's own (its study.toml's [assumptions], importer/templates.MV_LIMITS for the
example): written beside every figure. Writes results/mv_capacity.json and results/meta.json; nothing
of the low-voltage studies, which do not apply.
"""

from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timezone

log = logging.getLogger(__name__)

SERVICE = "NA2XS2Y 1x240 RM/25 12/20 kV"     # the short cable from a bus to its new connection
SERVICE_M = 10.0                               # m: the connection at the bus itself, as near as a cable allows
# the bus's own capacity: the connection's few metres carry whatever is asked (NewPoint.bus_itself), so
# no single cable's rating, the largest of pandapower's MV types 0.645 kA, caps a 25 MVA transformer's bus
FUSE_A = 4000.0                                # A: a connection's own protection is not what is asked here


def is_medium_voltage(processed_root=None) -> bool:
    """Whether the data folder holds a medium-voltage project (its grid/summary.json says so)."""
    from ..paths import processed_ro

    path = (processed_root / "grid" / "summary.json") if processed_root is not None else processed_ro("grid", "summary.json")
    try:
        return bool(json.loads(path.read_text(encoding="utf-8")).get("medium_voltage"))
    except (OSError, ValueError):
        return False


def limits() -> dict:
    """The limits the studies hold, as the results say them."""
    from ..config import A

    return {"v_min_pu": float(A("v_min_pu")), "v_max_pu": float(A("v_max_pu")), "v_margin_pu": float(A("v_margin_pu")),
            "mv_voltage_band_pu": [float(x) for x in A("mv_voltage_band_pu")],
            "thermal_limit_pct": float(A("thermal_limit_pct"))}


def compute(quick: bool = False) -> dict:
    """Every 20 kV bus's capacity for new generation (a solar farm) and new load (constant), verified
    on every hour of the record at both ends of the band; written to results/mv_capacity.json."""
    import warnings

    from ..config import settings
    from . import hosting, newpoint
    from . import request as rq
    from .run import _write, background_masks

    warnings.filterwarnings("ignore")
    t0 = time.perf_counter()
    cfg = settings()
    years = [cfg.reference_year] if quick else list(cfg.weather_years)
    ends = sorted({float(e) for e in hosting.band_ends()})
    for e in ends:
        m = rq.model_at(e)
        hp, ev = background_masks(m.C)
        rq.precompute(m, rq.band_name("existing", e), years, hp, ev)
    base = rq.model_at(ends[0])
    hp, ev = background_masks(base.C)
    trafo_kva = float(base.pf.trafo_sn_mva) * 1000.0
    contexts = newpoint.contexts_for("existing", ends, band=True)
    rows = []
    for place in newpoint.candidates(base):
        point = newpoint.NewPoint(at_bus=int(place["bus"]), service_m=SERVICE_M, service_type=SERVICE, fuse_a=FUSE_A,
                                  pv_kw_ac=1.0, load_kw=1.0, annual_kwh=0.0, export_profile="solar", bus_itself=True)
        out = newpoint.assess(point, hp, ev, contexts, max_kw=trafo_kva)
        p, c = out["production"], out["consumption"]

        def why(b: dict | None) -> dict | None:
            return None if not b else {k: b.get(k) for k in ("reason_code", "reason_value", "year", "hour", "utc")}

        rows.append({"bus": int(place["bus"]), "name": str(place.get("name") or place["bus"]),
                     "dist_m": float(place.get("dist_m") or 0.0),
                     "generation_kw": float(p["room_kw"]), "generation_static_kw": float(p["static_kw"]),
                     "generation_binding": why(p.get("binding")), "generation_mv_pu": float(p["mv_pu"]),
                     "load_kw": float(c["room_kw"]), "load_static_kw": float(c["static_kw"]),
                     "load_binding": why(c.get("binding"))})
        log.info("bus %s: generation %.0f kW, load %.0f kW", place["bus"], p["room_kw"], c["room_kw"])
    from ..paths import processed_ro

    summary = json.loads(processed_ro("grid", "summary.json").read_text(encoding="utf-8"))
    doc = {"what": "each 20 kV bus's capacity for new generation (a solar farm) and new load (constant), "
                   "every hour of the record at both ends of the HV band",
           "synthetic": bool(summary.get("synthetic")),
           # an imported network is the DSO's, its points' hourly load still the synthetic households' shape
           "load_synthetic": bool(summary.get("load_synthetic", summary.get("synthetic"))),
           "network": summary.get("site"), "trafo_kva": trafo_kva,
           "years": years, "mv_band_pu": ends, "limits": limits(), "buses": rows,
           "seconds": time.perf_counter() - t0}
    _write("mv_capacity.json", doc)
    _write("meta.json", {"computed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "quick": quick,
                         "years": years, "reference_year": cfg.reference_year, "medium_voltage": True})
    log.info("medium-voltage capacity of %d buses done (%.0f s)", len(rows), doc["seconds"])
    return doc
