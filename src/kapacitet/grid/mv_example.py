"""A first medium-voltage case, synthetic and labelled so (V5 of the review of 8-12-2026: "medium
voltage: yes it can be done, this way").

The engine solves any radial network with one source; nothing in the power flow is low-voltage. What
a medium-voltage study needs besides is its own network, its own customers and its own limits. This
module makes the first two from a published reference network, pandapower's CIGRE medium-voltage
benchmark (its feeder 1: a 110/20 kV transformer of 25 MVA and ten 20 kV buses, the feeder radial with
its switches open as CIGRE leaves them), and writes them as a data folder the engine reads:

- each 20 kV bus with load on the feeder becomes a medium-voltage connection point (a "customer"); the
  load the benchmark puts on the substation's busbar stands for the transformer's other feeders and is
  left out, so the transformer serves this feeder alone (said in the summary);
- each point's hourly load is a sum of the synthetic households of the pool, as many as its share of
  annual energy suggests (its peak times RESIDENTIAL_HOURS or COMMERCIAL_HOURS: our placeholders),
  scaled so that its highest hour of the reference year is the benchmark's peak there, and written as
  the engine's metered load; commercial load takes the households' shape too, a simplification said
  in the summary;
- no point has solar, heat pumps or chargers of its own; the network's limits are set by the caller
  (tools/mv_case.py sets a medium-voltage planning band), as a DSO's study sets its own.

Weather and the household pool are borrowed from another data folder (`source`). Everything written
is labelled synthetic in grid/summary.json.

A DSO's own medium-voltage network comes through the same writer (`build_imported`): the contract's four
files with a supply transformer, its cables and its connection points with their peak_kw
(importer/validate.medium_voltage, importer/build.build_mv_from_export). Its network is the DSO's; each
point's hourly load is the synthetic households' shape scaled to its peak, which its summary says.
`contract_tables` writes the benchmark's feeder as those files, so the two paths can be held to the same
answer.
"""

from __future__ import annotations

import json
import logging
import shutil
from collections import deque
from pathlib import Path

import numpy as np
import pandas as pd

log = logging.getLogger(__name__)

RESIDENTIAL_HOURS = 4500.0      # h/yr: a residential point's annual energy over its peak (our placeholder)
COMMERCIAL_HOURS = 3500.0       # h/yr: a commercial one's (our placeholder)
HOUSEHOLD_KWH = 5000.0          # kWh/yr of one synthetic household of the pool
SOURCE_CABLE = "NA2XS2Y 1x240 RM/25 12/20 kV"   # the short cable to the busbar's own load
FEEDER_BUSES = (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11)
# the drawing: a schematic around the reference site, each section at a tenth of its length, so a feeder of
# several kilometres fits a map of the neighbourhood's size; it is a sketch and says so (drawing.layout)
DRAW_SCALE = 0.1


def network():
    """The benchmark's feeder 1, radial: pandapower's CIGRE MV network without feeder 2, without the
    lines its open switches leave out, and with the busbar's load moved to a bus of its own."""
    import pandapower as pp
    import pandapower.networks as pn
    import pandapower.toolbox as tb

    net = pn.create_cigre_network_mv(with_der=False)
    open_lines = set(net.switch.loc[(net.switch["et"] == "l") & ~net.switch["closed"], "element"].astype(int))
    keep = set(FEEDER_BUSES)
    lines = [i for i in net.line.index if i not in open_lines
             and int(net.line.at[i, "from_bus"]) in keep and int(net.line.at[i, "to_bus"]) in keep]
    tb.drop_lines(net, [i for i in net.line.index if i not in lines])
    tb.drop_trafos(net, [i for i in net.trafo.index if int(net.trafo.at[i, "lv_bus"]) not in keep])
    net.load = net.load[net.load["bus"].isin(keep)]
    tb.drop_buses(net, [b for b in net.bus.index if b not in keep])
    net.switch = net.switch.iloc[0:0]
    # the busbar's own load stands for the transformer's other feeders: left out, the transformer is
    # this feeder's alone, and the busbar is free for a new connection
    net.load = net.load[net.load["bus"] != int(net.trafo["lv_bus"].iloc[0])]
    return net


def _oriented(net, root: int) -> list[tuple[int, int, int]]:
    """(line, from, to) with every line pointing away from `root` (the radial tables' convention)."""
    adj: dict[int, list[tuple[int, int]]] = {}
    for i, r in net.line.iterrows():
        a, b = int(r["from_bus"]), int(r["to_bus"])
        adj.setdefault(a, []).append((int(i), b))
        adj.setdefault(b, []).append((int(i), a))
    seen, out, todo = {root}, [], deque([root])
    while todo:
        a = todo.popleft()
        for i, b in adj.get(a, []):
            if b not in seen:
                seen.add(b)
                out.append((i, a, b))
                todo.append(b)
    return out


def example_points(net) -> list[dict]:
    """The benchmark's connection points: each bus with load, its peak the sum of its loads, its annual
    energy its residential peak times RESIDENTIAL_HOURS and its commercial one times COMMERCIAL_HOURS."""
    names = {int(b): str(net.bus.at[b, "name"]) for b in net.bus.index}
    rows = []
    for bus, group in net.load.groupby("bus"):
        res = float(group.loc[group["name"].str.contains(" R"), "p_mw"].sum()) * 1000.0
        com = float(group.loc[~group["name"].str.contains(" R"), "p_mw"].sum()) * 1000.0
        rows.append({"bus": int(bus), "name": names[int(bus)], "peak_kw": res + com,
                     "annual_kwh": res * RESIDENTIAL_HOURS + com * COMMERCIAL_HOURS})
    return rows


def build(folder: Path, source: Path, years: list[int], reference_year: int | None = None) -> dict:
    """Write the case into `folder` (a data folder: folder/processed/...), borrowing the weather and
    the household pool of the data folder `source`. Returns what grid/summary.json says."""
    net = network()
    return write_case(folder, source, years, net, example_points(net), reference_year,
                      title="Synthetic medium-voltage feeder (CIGRE MV benchmark, feeder 1)",
                      trafo_type="25 MVA 110/20 kV (CIGRE)", synthetic=True,
                      placeholders={"residential_hours": RESIDENTIAL_HOURS, "commercial_hours": COMMERCIAL_HOURS,
                                    "household_kwh": HOUSEHOLD_KWH,
                                    "note": "the transformer serves this feeder alone; commercial load takes the "
                                            "households' shape; each point's highest hour of the reference year is "
                                            "the benchmark's peak"})


def build_imported(folder: Path, source: Path, years: list[int], reference_year: int | None = None,
                   import_dir: Path | None = None, title: str = "Imported medium-voltage network") -> dict:
    """A DSO's medium-voltage network from the contract's files in `import_dir`, written as `build`
    writes the benchmark (the weather and the household pool of `source`). Its network is the DSO's; each
    point's hourly load is the synthetic households' shape, as many as its annual energy suggests, scaled
    to its peak_kw, which the summary says."""
    from ..importer.build import build_mv_from_export
    from ..importer.validate import MV_HOURS, read_export, validate

    data = read_export(import_dir)
    report = validate(data)
    if not (report.usable and report.medium_voltage):
        raise ValueError("not a usable medium-voltage network: " + "; ".join(f.message for f in report.errors)[:300]
                         if report.errors else "not a medium-voltage network")
    net, points, info = build_mv_from_export(data)
    return write_case(folder, source, years, net, points, reference_year, title=title,
                      trafo_type=info["trafo_type"], synthetic=False, positions=info["positions"],
                      applied=info["applied"],
                      placeholders={"household_kwh": HOUSEHOLD_KWH, "hours_without_annual_kwh": MV_HOURS,
                                    "note": "the network is the DSO's; each point's hourly load is the synthetic "
                                            "households' shape scaled to its peak_kw in the reference year"})


def contract_tables() -> dict[str, pd.DataFrame]:
    """The benchmark's feeder as the contract's four tables (a medium-voltage network: its supply
    transformer, its cables by their electrical data, its points with peak_kw and annual_kwh), the files
    a DSO would send; importing them gives what `build` writes."""
    net = network()
    root = int(net.trafo["lv_bus"].iloc[0])
    oriented = _oriented(net, root)
    lv = [int(b) for b in net.bus.index if b != int(net.trafo["hv_bus"].iloc[0])]
    buses = pd.DataFrame([{"bus_id": str(b), "kind": "substation" if b == root else "cabinet",
                           "name": str(net.bus.at[b, "name"])} for b in lv])
    lines = pd.DataFrame([{"line_id": f"L{i}", "from_bus": str(a), "to_bus": str(b),
                           "length_m": float(net.line.at[i, "length_km"]) * 1000.0,
                           "std_type": str(net.line.at[i, "std_type"]),
                           "r_ohm_per_km": float(net.line.at[i, "r_ohm_per_km"]),
                           "x_ohm_per_km": float(net.line.at[i, "x_ohm_per_km"]),
                           "c_nf_per_km": float(net.line.at[i, "c_nf_per_km"]),
                           "max_i_ka": float(net.line.at[i, "max_i_ka"])} for i, a, b in oriented])
    t = net.trafo.iloc[0]
    transformer = pd.DataFrame([{"lv_bus": str(root), "sn_mva": float(t["sn_mva"]), "vn_hv_kv": float(t["vn_hv_kv"]),
                                 "vn_lv_kv": float(t["vn_lv_kv"]), "vk_percent": float(t["vk_percent"]),
                                 "vkr_percent": float(t["vkr_percent"]), "vector_group": "Dyn"}])
    customers = pd.DataFrame([{"customer_id": f"P{r['bus']}", "bus": str(r["bus"]), "peak_kw": round(r["peak_kw"], 3),
                               "annual_kwh": round(r["annual_kwh"], 1)} for r in example_points(net)])
    return {"buses": buses, "lines": lines, "transformer": transformer, "customers": customers}


def write_case(folder: Path, source: Path, years: list[int], net, points: list[dict],
               reference_year: int | None = None, *, title: str, trafo_type: str, synthetic: bool,
               placeholders: dict, positions: dict | None = None, applied: dict | None = None) -> dict:
    """A medium-voltage network and its connection points (`points`: {bus, name, peak_kw, annual_kwh})
    written as a data folder the engine reads, borrowing the weather and the household pool of `source`;
    the buses where `positions` ({bus: (lon, lat)}) puts them, else drawn as a schematic around the
    reference site. Returns what grid/summary.json says."""
    import pandapower as pp

    from ..profiles.household import POOL_YEAR

    proc = Path(folder) / "processed"
    src = Path(source) / "processed"
    for sub in ("grid", "weather", "households", "pv", "heatpump", "ev"):
        (proc / sub).mkdir(parents=True, exist_ok=True)
    root = int(net.trafo["lv_bus"].iloc[0])
    oriented = _oriented(net, root)
    for i, a, b in oriented:                     # the pandapower net with the same orientation as the tables
        net.line.at[i, "from_bus"], net.line.at[i, "to_bus"] = a, b
    dist = {root: 0.0}
    parent = {root: -1}
    for i, a, b in oriented:
        dist[b] = dist[a] + float(net.line.at[i, "length_km"]) * 1000.0
        parent[b] = a
    hv_bus = int(net.trafo["hv_bus"].iloc[0])
    lv = [int(b) for b in net.bus.index if int(b) != hv_bus]
    names = {int(b): str(net.bus.at[b, "name"]) for b in net.bus.index}
    if positions:
        lonlat = {int(b): (float(x), float(y)) for b, (x, y) in positions.items()}
    else:
        from ..config import settings
        from ..importer.templates import layout

        site = settings().site
        drawn = layout({"buses": pd.DataFrame({"bus_id": [str(b) for b in lv]}),
                        "lines": pd.DataFrame([{"from_bus": str(a), "to_bus": str(b),
                                                "length_m": float(net.line.at[i, "length_km"]) * 1000.0 * DRAW_SCALE}
                                               for i, a, b in oriented]),
                        "transformer": pd.DataFrame({"lv_bus": [str(root)]})}, site.center_lat, site.center_lon)
        lonlat = {int(r.bus_id): (float(r.lon), float(r.lat)) for r in drawn.itertuples()}
    buses = pd.DataFrame([{"bus": b, "name": names[b], "kind": "busbar" if b == root else "junction", "x": float(b),
                           "y": 0.0, "lon": lonlat[b][0], "lat": lonlat[b][1], "feeder": 0 if b != root else -1,
                           "dist_m": dist.get(b, 0.0), "parent_bus": parent.get(b, -1)} for b in lv])
    downstream: dict[int, int] = {}
    load_buses = set(int(r["bus"]) for r in points)
    for i, a, b in reversed(oriented):
        downstream[i] = (1 if b in load_buses else 0) + sum(downstream[j] for j, up, _b in oriented if up == b)
    lines = pd.DataFrame([{"line": i, "from_bus": a, "to_bus": b, "kind": "main", "std_type": str(net.line.at[i, "std_type"]),
                           "length_m": float(net.line.at[i, "length_km"]) * 1000.0, "parallel": 1, "feeder": 0,
                           "downstream": downstream[i], "coords": None} for i, a, b in oriented])
    rows = [{**r, "bus": int(r["bus"]), "rated_kva": float(r["peak_kw"]) / 0.95} for r in points]
    one_per_bus = len({r["bus"] for r in rows}) == len(rows)
    cust = pd.DataFrame([{"cid": c, "bus": r["bus"],
                          "osm_id": f"MV-{r['bus']}" if one_per_bus else f"MV-{r['bus']}-{c}",
                          "building": "medium-voltage point",
                          "address": f"MV point at {r['name']}", "unit": "", "dwellings": 0, "footprint_m2": 0.0,
                          "levels": 0, "floor_m2": 0.0,
                          # the connection's rated power, kept as the engine's fuse_kva (3 x 230 V x fuse_a)
                          "fuse_a": round(r["rated_kva"] * 1000.0 / (3 * 230.0), 1), "fuse_kva": round(r["rated_kva"], 1),
                          "lon": lonlat[r["bus"]][0], "lat": lonlat[r["bus"]][1], "x": float(r["bus"]), "y": 0.0, "feeder": 0,
                          "dist_m": dist.get(r["bus"], 0.0), "roof_shape": "", "roof_orientation": "", "polygon": None,
                          "existing_pv_kwp": 0.0, "existing_pv_kw_ac": 0.0, "existing_heat_pump": False,
                          "existing_ev_charger_kw": 0.0} for c, r in enumerate(rows)])
    C = len(cust)
    # the household pool and the weather, borrowed
    for name in (f"pool_hourly_{POOL_YEAR}.npy", "pool_info.json", "pool_meta.parquet"):
        if (src / "households" / name).exists():
            shutil.copy2(src / "households" / name, proc / "households" / name)
    pool = np.load(proc / "households" / f"pool_hourly_{POOL_YEAR}.npy").astype(float)
    from ..profiles.household import day_alignment

    def aggregate(y: int) -> tuple[np.ndarray, int]:
        days = day_alignment(y)
        year_pool = pool.reshape(pool.shape[0], 365, 24)[:, days, :].reshape(pool.shape[0], -1)
        total, n_pool = year_pool.sum(axis=0), year_pool.shape[0]
        out = np.zeros((C, year_pool.shape[1]))
        for c, r in enumerate(rows):
            n = max(1, int(round(r["annual_kwh"] / HOUSEHOLD_KWH)))
            out[c] = (n // n_pool) * total + year_pool[: n % n_pool].sum(axis=0)
        return out, year_pool.shape[1]

    # one scale per point, from the reference year: its highest hour there is the benchmark's peak
    ref = reference_year if reference_year in years else years[-1]
    ref_shape, _ = aggregate(ref)
    scale = np.array([r["peak_kw"] for r in rows]) / np.maximum(ref_shape.max(axis=1), 1e-9)
    for y in years:
        shutil.copy2(src / "weather" / f"weather_{y}.parquet", proc / "weather" / f"weather_{y}.parquet")
        shape, H = aggregate(y)
        metered = shape * scale[:, None]
        np.save(proc / "households" / f"metered_{y}.npy", metered.astype(np.float32))
        np.save(proc / "heatpump" / f"hp_el_{y}.npy", np.zeros((C, H), dtype=np.float32))
        np.save(proc / "ev" / f"ev_uncontrolled_{y}.npy", np.zeros((C, H), dtype=np.float32))
        np.save(proc / "pv" / f"ac_per_kwp_{y}.npy", np.zeros((C, H), dtype=np.float32))
    pd.DataFrame({"cid": range(C), "kwp": 0.0, "azimuth": 180.0, "tilt": 0.0, "east_west": False,
                  "usable_area_m2": 0.0, "inverter_kw": 0.0}).to_parquet(proc / "pv" / "roofs.parquet", index=False)
    from ..profiles.pv import basis

    losses, wind = basis()
    (proc / "pv" / "basis.json").write_text(json.dumps({"peak_losses_pct": losses, "wind_speed_ms": wind}), encoding="utf-8")
    pp.to_json(net, str(proc / "grid" / "net.json"))
    buses.to_parquet(proc / "grid" / "buses.parquet", index=False)
    lines.to_parquet(proc / "grid" / "lines.parquet", index=False)
    cust.to_parquet(proc / "grid" / "customers.parquet", index=False)
    substation = {"osm_id": "", "real_position": bool(positions), "address": "", "lon": lonlat[root][0],
                  "lat": lonlat[root][1], "polygon": None, "trafo_type": trafo_type,
                  "trafo_sn_mva": float(net.trafo["sn_mva"].iloc[0]),
                  "velander_peak_kw": None, "other_mapped_substations": [], "medium_voltage": True}
    (proc / "grid" / "substation.json").write_text(json.dumps(substation, indent=1), encoding="utf-8")
    # no buildings around it to draw: a synthetic feeder has no neighbourhood (an imported network's is empty too)
    (proc / "grid" / "context.json").write_text("[]", encoding="utf-8")
    summary = {"site": title, "customers": C, "feeders": 1,
               "buses": len(buses), "lines": len(lines), "trafo_type": trafo_type, "imported": True,
               "synthetic": synthetic, "load_synthetic": True, "medium_voltage": True,
               "drawing": "map" if positions else "schematic", "draw_scale": None if positions else DRAW_SCALE,
               "points": [{"bus": r["bus"], "name": r["name"], "peak_kw": round(r["peak_kw"], 1),
                           "annual_kwh_ref": round(float(ref_shape[c].sum() * scale[c]))} for c, r in enumerate(rows)],
               "reference_year": ref, "placeholders": placeholders, "fallbacks": dict(applied or {})}
    (proc / "grid" / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    log.info("medium-voltage case: %d points on a %d-bus feeder in %s", C, len(buses), folder)
    return summary
