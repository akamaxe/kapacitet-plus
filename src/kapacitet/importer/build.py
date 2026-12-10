"""Turn a validated network export into the tables the engine already runs on.

The target is not a new format: it is exactly what `grid/builder.py` writes for the
reference neighbourhood, so once an operator's network is in, every stage after it, the
profiles, the hosting capacity, the envelopes, the API and the map, works unchanged.

Fallbacks are applied here, never silently. Each one is counted and returned so the caller
can print it next to the capacity it produced.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandapower as pp
import pandas as pd
from pyproj import Transformer

from ..config import A, settings
from ..grid.builder import Network, save
from .validate import Report, read_export, validate

TO_M = Transformer.from_crs("EPSG:4326", "EPSG:3006", always_xy=True)
SUBSTATION_KINDS = {"substation"}
PHASE_ALIAS = {"l1": "a", "l2": "b", "l3": "c"}


class ImportError_(ValueError):
    """The export cannot support an answer. The report says why."""


def import_directory(directory: str | Path, save_to_disk: bool = True,
                     equipment: bool = True, default_cable: bool = False) -> tuple[Network, Report, dict]:
    """`equipment=False` leaves an equipment.csv in the folder out (a study's station takes its
    equipment in a step of its own). `default_cable`: build a cable type the library does not know
    as the site's default cable, as the user asked when the project was made (validate.validate)."""
    data = read_export(directory)
    if not equipment:
        data.pop("equipment", None)
    report = validate(data, default_cable=default_cable)
    if not report.usable:
        raise ImportError_(report.text())
    network, applied = build_from_export(data)
    if save_to_disk:
        save(network)
    return network, report, applied


def build_from_export(data: dict[str, pd.DataFrame]) -> tuple[Network, dict]:
    from .validate import degrees_from_sweref, lv_nominal_kv, tap_changer

    # SWEREF 99 TM metres for every bus are converted to degrees, as the check said they would be
    buses_in, converted, _ = degrees_from_sweref(data["buses"].copy())
    lines_in = data["lines"].copy()
    trafo_in = data["transformer"].iloc[0]
    cust_in = data["customers"].copy()
    applied: dict[str, int] = {}

    def note(key: str, n: int) -> None:
        if n:
            applied[key] = applied.get(key, 0) + int(n)

    note("coordinates converted from SWEREF 99 TM", converted)
    lv_id = str(trafo_in["lv_bus"])
    index = bus_index(buses_in, lv_id)
    ids = list(index)

    net = pp.create_empty_network()
    vn_lv = float(trafo_in["vn_lv_kv"])
    vn_hv = float(trafo_in["vn_hv_kv"])
    # the low-voltage network's own nominal voltage is the base of its buses, and so of the voltage
    # limits; the transformer keeps its rated one, which sets its ratio (a 0.42 kV unit on 400 V)
    vn_net = float(lv_nominal_kv(trafo_in))
    tap = tap_changer(trafo_in)
    if abs(vn_net - vn_lv) > 1e-9:
        note(f"transformer rated {vn_lv:g} kV on a {vn_net:g} kV network: limits on {vn_net:g} kV", 1)
    pp.create_bus(net, vn_kv=vn_hv, name="MV")
    pp.create_ext_grid(net, 0, vm_pu=1.0, s_sc_max_mva=A("mv_short_circuit_mva"),
                       rx_max=0.1, x0x_max=1.0, r0x0_max=0.1,
                       s_sc_min_mva=A("mv_short_circuit_mva") * A("mv_short_circuit_min_factor"),
                       rx_min=0.1, x0x_min=1.0, r0x0_min=0.1)
    by_id = buses_in.set_index(buses_in["bus_id"].astype(str))
    for b in ids:
        row = by_id.loc[b]
        pp.create_bus(net, vn_kv=vn_net, name=str(row.get("name") or b), type="n")
    pp.create_transformer_from_parameters(
        net, 0, index[lv_id], sn_mva=float(trafo_in["sn_mva"]), vn_hv_kv=vn_hv, vn_lv_kv=vn_lv,
        vk_percent=_get(trafo_in, "vk_percent", 4.0, note, "transformer vk assumed"),
        vkr_percent=_get(trafo_in, "vkr_percent", 1.325, note, "transformer vkr assumed"),
        pfe_kw=0.95, i0_percent=0.2375, shift_degree=150, name="T1",
        tap_side="hv", tap_neutral=int(tap["tap_neutral"]), tap_min=int(tap["tap_min"]),
        tap_max=int(tap["tap_max"]), tap_step_percent=float(tap["tap_step_percent"]),
        tap_changer_type="Ratio",                  # pandapower 3 applies no tap without one
        tap_pos=int(tap["tap_pos"]))

    assumed_cables: dict[str, int] = {}
    from .cables import translation

    line_rows = _create_lines(net, lines_in, index, note, assumed_cables, translation(data))
    lines = pd.DataFrame(line_rows).sort_values("line").reset_index(drop=True)
    feeder, depth, parent = _walk(index[lv_id], lines)

    bus_rows = _bus_table(buses_in, index, lv_id, feeder, depth, parent, note)
    buses = pd.DataFrame(bus_rows).sort_values("bus").reset_index(drop=True)
    for row in line_rows:
        row["feeder"] = feeder.get(row["to_bus"], 0)
    lines = pd.DataFrame(line_rows).sort_values("line").reset_index(drop=True)

    customers = _customer_table(net, cust_in, index, buses, feeder, depth, note)
    if "equipment" in data:
        customers, eq_applied = merge_equipment(customers, data["equipment"])
        for what, n in eq_applied.items():
            note(what, n)
    lines["downstream"] = [
        int(((customers["dist_m"] >= 0) & _downstream_mask(customers, lines, r.line, parent)).sum())
        for r in lines.itertuples()
    ]

    summary = {
        "site": "imported",
        "customers": int(len(customers)),
        "buildings": int(len(customers)),
        "feeders": int(len({f for f in feeder.values() if f >= 0})),
        "cabinets": int((buses["kind"] == "cabinet").sum()),
        "junctions": 0,
        "buses": int(len(net.bus)),
        "lines": int(len(net.line)),
        "main_cable_km": round(float(lines["length_m"].sum()) / 1000.0, 3),
        "service_cable_km": 0.0,
        "max_network_distance_m": round(float(customers["dist_m"].max()), 1) if len(customers) else 0.0,
        "trafo_type": f"{float(trafo_in['sn_mva'])} MVA {vn_hv:g}/{vn_lv:g} kV",
        "velander_peak_kw": 0.0,
        "root_real_position": None,
        "imported": True,
        "fallbacks": applied,
    }
    if assumed_cables:      # which type names became the default cable: the project's card names them
        summary["assumed_cable"] = {"type": str(A("service_cable_type")), "names": assumed_cables}
    if "existing_pv_kw_ac" in customers:
        summary["existing_pv_kw"] = round(float(customers["existing_pv_kw_ac"].sum()), 1)
    substation = {
        "osm_id": "", "real_position": None, "address": "",
        "lon": float(buses.loc[buses["bus"] == index[lv_id], "lon"].iloc[0]),
        "lat": float(buses.loc[buses["bus"] == index[lv_id], "lat"].iloc[0]),
        "polygon": None, "trafo_type": summary["trafo_type"],
        "trafo_sn_mva": float(trafo_in["sn_mva"]), "velander_peak_kw": 0.0,
        "other_mapped_substations": [],
    }
    return Network(net=net, buses=buses, lines=lines, customers=customers, context=[],
                   substation=substation, summary=summary), applied


# A medium-voltage supply transformer's short-circuit voltage and its resistive part where the export
# leaves them out: those of the CIGRE medium-voltage benchmark's 25 MVA 110/20 kV unit (pandapower's
# create_cigre_network_mv), each fallback said in the report
MV_VK_PERCENT = 12.04
MV_VKR_PERCENT = 0.16


def build_mv_from_export(data: dict[str, pd.DataFrame]) -> tuple[pp.pandapowerNet, list[dict], dict]:
    """A medium-voltage network from the contract's tables (validate.medium_voltage): the supply
    transformer between a high-voltage bus (bus 0, the grid behind it) and the network's busbar, the
    medium-voltage cables, and a load at each connection point's bus at its peak (the power flow models
    zero them and take each point's hourly load instead). Returns the network, the points
    ({bus, name, peak_kw, annual_kwh}, in customers.csv's order) and what the build assumed and where
    the buses are ({"applied", "trafo_type", "positions": {bus: (lon, lat)} or None}), for
    grid/mv_example.write_case."""
    from .cables import translation
    from .validate import MV_HOURS, degrees_from_sweref, lv_nominal_kv, tap_changer

    buses_in, converted, _ = degrees_from_sweref(data["buses"].copy())
    lines_in = data["lines"].copy()
    trafo_in = data["transformer"].iloc[0]
    cust_in = data["customers"].copy()
    applied: dict[str, int] = {}

    def note(key: str, n: int) -> None:
        if n:
            applied[key] = applied.get(key, 0) + int(n)

    note("coordinates converted from SWEREF 99 TM", converted)
    lv_id = str(trafo_in["lv_bus"])
    index = bus_index(buses_in, lv_id)
    net = pp.create_empty_network()
    vn_lv, vn_hv = float(trafo_in["vn_lv_kv"]), float(trafo_in["vn_hv_kv"])
    vn_net = float(lv_nominal_kv(trafo_in))
    if abs(vn_net - vn_lv) > 1e-9:
        note(f"transformer rated {vn_lv:g} kV on a {vn_net:g} kV network: limits on {vn_net:g} kV", 1)
    tap = tap_changer(trafo_in)
    pp.create_bus(net, vn_kv=vn_hv, name="HV")
    pp.create_ext_grid(net, 0, vm_pu=1.0)
    by_id = buses_in.set_index(buses_in["bus_id"].astype(str))
    for b in index:
        row = by_id.loc[b]
        name = row.get("name") if "name" in by_id.columns else None
        pp.create_bus(net, vn_kv=vn_net, name=str(name) if isinstance(name, str) and name.strip() else b, type="n")
    pp.create_transformer_from_parameters(
        net, 0, index[lv_id], sn_mva=float(trafo_in["sn_mva"]), vn_hv_kv=vn_hv, vn_lv_kv=vn_lv,
        vk_percent=_get(trafo_in, "vk_percent", MV_VK_PERCENT, note, "transformer vk assumed (CIGRE MV)"),
        vkr_percent=_get(trafo_in, "vkr_percent", MV_VKR_PERCENT, note, "transformer vkr assumed (CIGRE MV)"),
        pfe_kw=0.0, i0_percent=0.0, shift_degree=150, name="T1",
        tap_side="hv", tap_neutral=int(tap["tap_neutral"]), tap_min=int(tap["tap_min"]),
        tap_max=int(tap["tap_max"]), tap_step_percent=float(tap["tap_step_percent"]),
        tap_changer_type="Ratio", tap_pos=int(tap["tap_pos"]))
    _create_lines(net, lines_in, index, note, None, translation(data))
    points = []
    peaks = pd.to_numeric(cust_in["peak_kw"], errors="coerce")
    annual = (pd.to_numeric(cust_in["annual_kwh"], errors="coerce") if "annual_kwh" in cust_in.columns
              else pd.Series(float("nan"), index=cust_in.index))
    for k, r in enumerate(cust_in.itertuples()):
        peak = float(peaks.iloc[k])
        energy = float(annual.iloc[k]) if pd.notna(annual.iloc[k]) and float(annual.iloc[k]) > 0 else peak * MV_HOURS
        if not (pd.notna(annual.iloc[k]) and float(annual.iloc[k]) > 0):
            note(f"annual energy taken as peak_kw x {MV_HOURS:.0f} h", 1)
        bus = index[str(r.bus)]
        pp.create_load(net, bus, p_mw=peak / 1000.0, q_mvar=0.0, name=str(r.customer_id))
        points.append({"bus": bus, "name": str(r.customer_id), "peak_kw": peak, "annual_kwh": energy})
    lon = pd.to_numeric(by_id["lon"], errors="coerce") if "lon" in by_id.columns else None
    lat = pd.to_numeric(by_id["lat"], errors="coerce") if "lat" in by_id.columns else None
    positions = ({index[b]: (float(lon.loc[b]), float(lat.loc[b])) for b in index}
                 if lon is not None and lat is not None and lon.notna().all() and lat.notna().all() else None)
    return net, points, {"applied": applied, "positions": positions,
                         "trafo_type": f"{float(trafo_in['sn_mva']):g} MVA {vn_hv:g}/{vn_lv:g} kV"}


# ------------------------------------------------------------------------------- pieces
def _get(row, key, default, note, label):
    value = row.get(key)
    if value is None or (isinstance(value, float) and math.isnan(value)):
        note(label, 1)
        return default
    return float(value)


def bus_index(buses_in: pd.DataFrame, lv_bus: str) -> dict[str, int]:
    """The contract's bus_id -> the bus of the built network (pandapower's index, the row of a
    power-flow result): the transformer's LV bus first, at 1, then the others in file order; 0 is
    the MV bus. The lines keep the contract's row order, so line i is lines.csv's row i."""
    ids = [str(lv_bus)] + [b for b in buses_in["bus_id"].astype(str) if b != str(lv_bus)]
    return {b: i + 1 for i, b in enumerate(ids)}


def _create_lines(net, lines_in, index, note, assumed: dict[str, int] | None = None,
                  mapping: dict[str, dict] | None = None) -> list[dict]:
    """The sections as pandapower lines. A type name is looked up in the export's cable_types.csv
    (`mapping`), then in the catalogue of Swedish cables, then in pandapower's library. A section with
    neither a known type nor its r/x/c data is built as the default cable, counted in `note` and, by
    the name it had ("" for none), in `assumed`."""
    from .cables import resolve

    default_type = A("service_cable_type")
    rows = []
    electrical = ("r_ohm_per_km", "x_ohm_per_km", "c_nf_per_km", "max_i_ka")
    for r in lines_in.itertuples():
        f, t = index[str(r.from_bus)], index[str(r.to_bus)]
        km = float(r.length_m) / 1000.0
        parallel = int(getattr(r, "parallel", 1) or 1)
        std = getattr(r, "std_type", None)
        values = {c: getattr(r, c, None) for c in electrical}
        complete = all(v is not None and not (isinstance(v, float) and math.isnan(v))
                       for v in values.values())
        translated = resolve(std, mapping or {}) if isinstance(std, str) and std.strip() else None
        if translated is not None:
            used, data = translated
            li = pp.create_line_from_parameters(
                net, f, t, length_km=km, parallel=parallel, r_ohm_per_km=data["r_ohm_per_km"],
                x_ohm_per_km=data["x_ohm_per_km"], c_nf_per_km=data["c_nf_per_km"], max_i_ka=data["max_i_ka"])
        elif isinstance(std, str) and std in pp.available_std_types(net, "line").index:
            li = pp.create_line(net, f, t, length_km=km, std_type=std, parallel=parallel)
            used = std
        elif complete:
            li = pp.create_line_from_parameters(
                net, f, t, length_km=km, parallel=parallel,
                r_ohm_per_km=float(values["r_ohm_per_km"]), x_ohm_per_km=float(values["x_ohm_per_km"]),
                c_nf_per_km=float(values["c_nf_per_km"]), max_i_ka=float(values["max_i_ka"]))
            used = "from parameters"
        else:
            note("cable type assumed", 1)
            if assumed is not None:
                name = std.strip() if isinstance(std, str) else ""
                assumed[name] = assumed.get(name, 0) + 1
            li = pp.create_line(net, f, t, length_km=km, std_type=default_type, parallel=parallel)
            used = default_type
        row = dict(line=li, from_bus=f, to_bus=t, kind="main", std_type=used,
                   length_m=float(r.length_m), parallel=parallel, feeder=0,
                   downstream=0, coords=None)
        if "fuse_a" in lines_in.columns:
            # the fuse at the section's substation end, where the export records one: the section's
            # limit in every study where it is below the cable's rating (netmodel.line_limits)
            fuse = pd.to_numeric(pd.Series([getattr(r, "fuse_a", None)]), errors="coerce").iloc[0]
            row["fuse_a"] = float(fuse) if pd.notna(fuse) and float(fuse) > 0 else float("nan")
        rows.append(row)
    return rows


def _walk(root: int, lines: pd.DataFrame):
    """Feeder number, distance from the substation and parent bus, by walking the tree."""
    children: dict[int, list[tuple[int, float]]] = {}
    for r in lines.itertuples():
        children.setdefault(r.from_bus, []).append((r.to_bus, r.length_m))
        children.setdefault(r.to_bus, []).append((r.from_bus, r.length_m))
    feeder, depth, parent = {root: -1}, {root: 0.0}, {root: -1}
    for fid, (first, length) in enumerate(children.get(root, [])):
        stack = [(first, root, length)]
        while stack:
            node, came, dist = stack.pop()
            if node in depth:
                continue
            feeder[node], depth[node], parent[node] = fid, dist, came
            for nxt, step in children.get(node, []):
                if nxt != came and nxt not in depth:
                    stack.append((nxt, node, dist + step))
    return feeder, depth, parent


def _bus_table(buses_in, index, lv_id, feeder, depth, parent, note) -> list[dict]:
    rows = []
    missing_xy = 0
    for r in buses_in.itertuples():
        bid = str(r.bus_id)
        i = index[bid]
        lon, lat = getattr(r, "lon", None), getattr(r, "lat", None)
        if lon is None or lat is None or (isinstance(lon, float) and math.isnan(lon)):
            lon = lat = float("nan")
            missing_xy += 1
            x = y = float("nan")
        else:
            x, y = TO_M.transform(float(lon), float(lat))
        kind = str(getattr(r, "kind", "cabinet") or "cabinet")
        rows.append(dict(bus=i, name=str(getattr(r, "name", None) or bid),
                         kind="lv_busbar" if bid == lv_id else
                              ("customer" if kind == "service" else "cabinet"),
                         x=x, y=y, lon=lon, lat=lat, feeder=feeder.get(i, -1),
                         dist_m=depth.get(i, 0.0), parent_bus=parent.get(i, -1)))
    note("bus without coordinates", missing_xy)
    rows.append(dict(bus=0, name="MV", kind="mv", x=float("nan"), y=float("nan"),
                     lon=float("nan"), lat=float("nan"), feeder=-1, dist_m=0.0, parent_bus=-1))
    return rows


def _customer_table(net, cust_in, index, buses, feeder, depth, note) -> pd.DataFrame:
    levels = A("house_levels_default")
    by_bus = buses.set_index("bus")
    rows = []
    no_roof = 0
    for cid, r in enumerate(cust_in.itertuples()):
        bus = index[str(r.bus)]
        pp.create_load(net, bus, p_mw=0.0, q_mvar=0.0, name=f"load C{cid}")
        pp.create_sgen(net, bus, p_mw=0.0, q_mvar=0.0, name=f"pv C{cid}")
        footprint = getattr(r, "footprint_m2", None)
        if footprint is None or (isinstance(footprint, float) and math.isnan(footprint)):
            footprint = 0.0
            no_roof += 1
        fuse = int(round(float(r.fuse_a)))          # the check refuses a blank or a word
        b = by_bus.loc[bus]
        phase = getattr(r, "phase", None)
        phase = PHASE_ALIAS.get(str(phase).strip().lower(), str(phase).strip().lower()) if isinstance(phase, str) and phase.strip() else ""
        annual = getattr(r, "annual_kwh", None)
        annual = float(annual) if annual is not None and not (isinstance(annual, float) and math.isnan(annual)) else float("nan")
        rows.append(dict(
            cid=cid, bus=bus, osm_id=str(r.customer_id), building="imported", address="",
            unit=0, dwellings=1, footprint_m2=float(footprint), levels=float(levels),
            floor_m2=float(footprint) * float(levels), fuse_a=fuse,
            fuse_kva=round(3 * 230 * fuse / 1000.0, 2), lon=float(b["lon"]), lat=float(b["lat"]),
            x=float(b["x"]), y=float(b["y"]), feeder=int(feeder.get(bus, 0)),
            dist_m=round(float(depth.get(bus, 0.0)), 1),
            roof_shape="", roof_orientation="", polygon=None,
            phase=phase if phase in ("a", "b", "c") else "", annual_kwh=annual))
    note("customer without a roof area", no_roof)
    return pd.DataFrame(rows)


EXISTING = {             # the columns equipment.csv adds to customers.parquet, and their value without a row
    "existing_pv_kwp": 0.0, "existing_pv_kw_ac": 0.0, "existing_pv_phase": "",
    "existing_battery_kwh": 0.0, "existing_battery_kw": 0.0,
    "existing_ev_charger_kw": 0.0, "existing_ev_phases": 0,
    "existing_heat_pump": pd.NA, "existing_heat_pump_kw": float("nan"),
    "existing_source": "", "existing_connected_on": "",
}


def merge_equipment(customers: pd.DataFrame, equipment: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, int]]:
    """customers.parquet with equipment.csv's records as existing_* columns (EXISTING), matched on the
    contract's customer_id (`osm_id` here). Columns an earlier merge added are replaced, rows naming
    no customer of this network are left out, and the fallbacks are counted: a PV's AC rating taken
    from its kWp, a charger's phases taken as three, a battery with half its ratings not counted."""
    from .validate import equipment_frame

    out = customers.drop(columns=[c for c in EXISTING if c in customers.columns])
    f = equipment_frame(equipment[equipment["customer_id"].notna()]).drop_duplicates("customer_id")
    f = f[f["customer_id"].isin(set(out["osm_id"].astype(str)))].set_index("customer_id")
    applied: dict[str, int] = {}
    kwp = f["pv_kwp"].fillna(0.0)
    no_ac = (kwp > 0) & ~(f["pv_kw_ac"] > 0)
    applied["PV AC rating taken from its kWp"] = int(no_ac.sum())
    ac = f["pv_kw_ac"].where(~no_ac, kwp / float(A("pv_dc_ac_ratio"))).where(kwp > 0, 0.0).fillna(0.0)
    charger = f["ev_charger_kw"].fillna(0.0)
    single = out.set_index(out["osm_id"].astype(str))["phase"].reindex(f.index).fillna("").astype(str).str.strip() != ""         if "phase" in out.columns else pd.Series(False, index=f.index)
    blank = (charger > 0) & f["ev_phases"].isna()
    applied["EV charger phases taken as three"] = int((blank & ~single).sum())
    applied["EV charger phases taken as one (single-phase service)"] = int((blank & single).sum())
    phases = f["ev_phases"].where(f["ev_phases"].notna(), single.map({True: 1.0, False: 3.0})).where(charger > 0, 0.0).astype("int64")
    kwh, kw = f["battery_kwh"].fillna(0.0), f["battery_kw"].fillna(0.0)
    battery = (kwh > 0) & (kw > 0)
    applied["battery with only one rating not counted"] = int(((kwh > 0) ^ (kw > 0)).sum())
    cols = pd.DataFrame({
        "existing_pv_kwp": kwp, "existing_pv_kw_ac": ac, "existing_pv_phase": f["pv_phase"].where(kwp > 0, ""),
        "existing_battery_kwh": kwh.where(battery, 0.0), "existing_battery_kw": kw.where(battery, 0.0),
        "existing_ev_charger_kw": charger, "existing_ev_phases": phases,
        "existing_heat_pump": f["heat_pump"], "existing_heat_pump_kw": f["heat_pump_kw"],
        "existing_source": f["source"], "existing_connected_on": f["connected_on"],
    }, index=f.index)
    key = out["osm_id"].astype(str)
    for col, default in EXISTING.items():
        values = key.map(cols[col]) if len(cols) else pd.Series(default, index=out.index)
        if col == "existing_heat_pump":
            out[col] = pd.array(values.where(key.isin(cols.index), pd.NA), dtype="boolean")
        elif isinstance(default, str):
            out[col] = values.fillna(default).astype(str)
        elif isinstance(default, int):
            out[col] = values.fillna(default).astype("int64")
        else:
            out[col] = values.astype(float).where(key.isin(cols.index), default)
    return out, {k: v for k, v in applied.items() if v}


def _downstream_mask(customers: pd.DataFrame, lines: pd.DataFrame, line_id: int, parent: dict):
    """Customers fed through one section, found by walking up from each of them."""
    to_bus = int(lines.loc[lines["line"] == line_id, "to_bus"].iloc[0])
    out = np.zeros(len(customers), dtype=bool)
    for i, bus in enumerate(customers["bus"].to_numpy()):
        node = int(bus)
        while node in parent and node != -1:
            if node == to_bus:
                out[i] = True
                break
            node = parent[node]
    return pd.Series(out, index=customers.index)
