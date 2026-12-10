"""The protection design of the synthetic network: each feeder's head fuse and, where the fuse that
clears a fault cannot carry the feeder, a larger main cable.

The builder lays every feeder in one cable and left its head fuse to the protection check, which took
the largest rating the cable allows. On the long feeders that fuse does not melt within the
disconnection time at a far-end fault, so the reference network failed the check a planner makes
first (finding P14 of the review of 8-12-2026: five feeders of eleven passed). A planner sizes the
two together, and so does this step, feeder by feeder:

1. the head fuse is the largest standard gG rating that protects the main cable against overload
   (IEC 60364-4-43) and melts within the disconnection time at the feeder's lowest single-phase
   fault current (`protection.clearing_fuse`);
2. it must carry the feeder's peak with the builder's own margin: the highest current today's load
   draws at the feeder's head in any hour of the weather record, at the low end of the MV band, over
   `cable_design_utilisation`. Where it does not, the feeder's main cable is laid in the next type of
   `main_cable_upgrade_types` (lower impedance, a higher fault current, so a larger fuse clears) and
   the two rules are applied again;
3. a feeder no type satisfies keeps its first cable and the fuse of rule 1, and says so
   (`carries_peak` False): the protection check and the studies then show it as it is.

The fuse is written on the feeder's head section (`fuse_a` of the cable table) and the network model
holds that section to it (netmodel.line_limits): a fuse below the cable's rating is the limit of its
feeder. The peak needs the profiles, so the step runs after them (`kapacitet design`, and inside
`kapacitet all`); before them it uses the builder's Velander peak of the feeder's households.

Only for a network this package built: an imported network keeps the DSO's cables and fuses.

The design starts from the network as the builder laid it, so running it again gives the same
network and the same record: grid/design.json keeps the cable of every main section as it was built
(`built_sections`), and a second run lays it back before it sizes anything. A network with fuses on
record and no such record was designed elsewhere, or by hand, and is refused.
"""

from __future__ import annotations

import json
import logging

import numpy as np
import pandapower as pp
import pandas as pd

from ..config import A
from ..paths import processed
from .builder import add_zero_sequence, load_tables, safe_load_net, velander_kw

log = logging.getLogger(__name__)

FILE = "design.json"


def _lowest_fault(net, lines: pd.DataFrame) -> dict[int, float]:
    """The lowest single-phase fault current (A) on each feeder's main cable."""
    import copy

    from ..engine import protection

    # on a copy: the fault calculation writes its own columns, which are not the network's
    ik = protection.fault_currents(add_zero_sequence(copy.deepcopy(net)))
    out = {}
    for f, group in lines[lines["kind"] == "main"].groupby("feeder"):
        buses = pd.unique(group[["from_bus", "to_bus"]].to_numpy().ravel())
        out[int(f)] = float(ik.reindex(buses).dropna().min())
    return out


def velander_peaks(lines: pd.DataFrame, head: dict[int, int]) -> dict[int, float]:
    """Each feeder's head current (A) at the builder's Velander peak of its households: what the
    design uses before the profiles exist."""
    cosphi = float(A("load_power_factor"))
    by_line = lines.set_index("line")
    out = {}
    for f, li in head.items():
        row = by_line.loc[li]
        p_kw = velander_kw(float(row["downstream"]) * float(A("household_kwh_per_year")))
        out[f] = p_kw / (np.sqrt(3) * 0.4 * cosphi)
    return out


def simulated_peaks(head: dict[int, int]) -> dict[int, float] | None:
    """Each feeder's highest head current (A) with today's load and no solar, over every hour of the
    weather record at the low end of the MV band (where the same power is the most current); None
    where the profiles are not there yet."""
    from ..config import settings
    from ..engine import hosting
    from ..engine.netmodel import NetModel
    from ..engine.run import background_masks

    try:
        model = NetModel(vm_slack=hosting.band_ends()[0])
        hp, ev = background_masks(model.C)
        peak = np.zeros(len(model.net.line))
        for y in settings().weather_years:
            p, q = hosting.consumption_state(y, hp, ev)
            peak = np.maximum(peak, model.solve(p, q).i_line_ka.max(axis=1) * 1000.0)
    except (FileNotFoundError, OSError) as err:
        log.info("no profiles yet (%s): the design uses the Velander peak of each feeder", err)
        return None
    return {f: float(peak[li]) for f, li in head.items()}


def _lay(net, idx: list[int], name: str, cable: dict) -> None:
    """Lay the sections `idx` in a catalogue cable: its electrical data and its name."""
    for key in ("r_ohm_per_km", "x_ohm_per_km", "c_nf_per_km", "max_i_ka"):
        net.line.loc[idx, key] = float(cable[key])
    net.line.loc[idx, "std_type"] = name


def cable_data(net, name: str) -> dict:
    """A cable type's electrical data by name: pandapower's standard library, or the Swedish
    catalogue (config/cable_types_se.toml)."""
    from ..importer.cables import catalogue

    if name in pp.available_std_types(net, "line").index:
        row = pp.load_std_type(net, name, "line")
        return {k: float(row[k]) for k in ("r_ohm_per_km", "x_ohm_per_km", "c_nf_per_km", "max_i_ka")}
    cables = catalogue()
    if name in cables:
        return cables[name]
    raise ValueError(f"cable type {name!r} is neither a pandapower standard type nor in config/cable_types_se.toml")


def built_sections(net, lines: pd.DataFrame) -> list[dict]:
    """Every main section's cable as it stands, for the record: what a later run lays back."""
    main = lines[lines["kind"] == "main"]
    return [{"line": int(li), "std_type": str(net.line.loc[int(li), "std_type"])} for li in main["line"]]


def restore_built(net, lines: pd.DataFrame, record: dict) -> pd.DataFrame:
    """Lay every main section back in the cable it was built with (`built_sections` of an earlier
    design's record), in `net` and in the cable table, which comes back without its fuses."""
    lines = lines.drop(columns=["fuse_a"]) if "fuse_a" in lines.columns else lines.copy()
    sections = record.get("built_sections")
    if not sections:
        raise ValueError("grid/design.json does not say how the network was built (built_sections): build the "
                         "network again (kapacitet build) before designing it")
    by_type: dict[str, list[int]] = {}
    for s in sections:
        by_type.setdefault(str(s["std_type"]), []).append(int(s["line"]))
    for name, idx in by_type.items():
        _lay(net, idx, name, cable_data(net, name))
        lines.loc[lines["line"].isin(idx), "std_type"] = name
    return lines


def design(net, lines: pd.DataFrame, peaks: dict[int, float], peak_basis: str) -> tuple[pd.DataFrame, list[dict]]:
    """The designed network: `net` is changed in place where a feeder's cable is, and the cable table
    comes back with `fuse_a` on every head section and the new `std_type` of an upgraded feeder; the
    list says what was decided for each feeder."""
    from ..engine import protection
    from ..importer.cables import catalogue

    ratings, imax = list(A("fuse_gg_ratings_a")), list(A("fuse_gg_imax_5s_a"))
    conv, over = float(A("fuse_conventional_factor")), float(A("cable_overload_factor"))
    util = float(A("cable_design_utilisation"))
    upgrades = [str(t) for t in A("main_cable_upgrade_types")]
    cables = catalogue()
    unknown = [t for t in upgrades if t not in cables]
    if unknown:
        raise ValueError(f"main_cable_upgrade_types names {', '.join(unknown)}, not in config/cable_types_se.toml")
    lines = lines.copy()
    lines["fuse_a"] = np.nan
    main = lines[lines["kind"] == "main"]
    busbar = int(net.trafo["lv_bus"].iloc[0])
    decided = []
    for f, group in main.groupby("feeder"):
        f = int(f)
        idx = [int(i) for i in group["line"]]
        heads = [int(r.line) for r in group.itertuples() if int(r.from_bus) == busbar]
        if len(heads) != 1:
            raise ValueError(f"feeder {f} has {len(heads)} sections at the busbar; the design expects one")
        need = peaks[f] / util
        first = {key: net.line.loc[idx, key].copy() for key in ("r_ohm_per_km", "x_ohm_per_km", "c_nf_per_km",
                                                                 "max_i_ka", "std_type")}

        def rated() -> float:
            return float((net.line.loc[idx, "max_i_ka"] * net.line.loc[idx, "parallel"]).min()) * 1000.0

        def choose() -> tuple[float | None, float, float]:
            ik = _lowest_fault(net, lines)[f]
            return protection.clearing_fuse(rated(), ik, ratings, imax, conv, over), ik, rated()

        fuse, ik, i_z = choose()
        built = ", ".join(sorted(set(first["std_type"].astype(str))))
        cable, upgraded = built, False
        if fuse is None or fuse < need:
            for name in upgrades:
                _lay(net, idx, name, cables[name])
                fuse2, ik2, i_z2 = choose()
                if fuse2 is not None and fuse2 >= need:
                    fuse, ik, i_z, cable, upgraded = fuse2, ik2, i_z2, name, True
                    break
            else:
                for key, col in first.items():     # no type carries it: the feeder as it was built
                    net.line.loc[idx, key] = col
                fuse, ik, i_z = choose()
        if fuse is None:
            # nothing clears the fault: the largest fuse the cable allows, and the check says it fails
            fuse = protection.feeder_fuse(i_z, ratings, conv, over)
        if upgraded:
            lines.loc[lines["line"].isin(idx), "std_type"] = cable
        if fuse is not None:
            lines.loc[lines["line"] == heads[0], "fuse_a"] = float(fuse)
        gate = protection.gate_5s(fuse, ratings, imax)[0] if fuse is not None else None
        decided.append({"feeder": f, "built_cable": built, "cable": cable, "upgraded": upgraded, "i_z_a": round(i_z, 1),
                        "fuse_a": fuse, "ik1_min_a": round(ik, 1), "gate_5s_a": gate,
                        "clears": bool(gate is not None and ik >= gate),
                        "peak_a": round(peaks[f], 1), "peak_basis": peak_basis, "needed_a": round(need, 1),
                        "carries_peak": bool(fuse is not None and fuse >= need)})
    return lines, decided


def design_and_save() -> dict:
    """Design the built network of the data folder in use and write it back: net.json, the cable
    table and grid/design.json (what was decided, feeder by feeder)."""
    from ..atomic import write_json_atomic
    from ..cache import clear_all

    net = safe_load_net()
    buses, lines, cust = load_tables()
    earlier = processed("grid", FILE)
    if earlier.is_file():
        # designed before: back to the builder's cables, so the design sizes the same network again
        lines = restore_built(net, lines, json.loads(earlier.read_text(encoding="utf-8")))
        pp.to_json(net, str(processed("grid", "net.json")))
    elif "fuse_a" in lines.columns and lines["fuse_a"].notna().any():
        raise ValueError("this network already has fuses on its cable table and no design record (grid/design.json): "
                         "its fuses were set elsewhere, and the design is for a network as the builder laid it "
                         "(kapacitet build, then kapacitet design)")
    elif "fuse_a" in lines.columns:
        lines = lines.drop(columns=["fuse_a"])
    built = built_sections(net, lines)
    busbar = int(net.trafo["lv_bus"].iloc[0])
    head = {int(r.feeder): int(r.line) for r in lines[lines["kind"] == "main"].itertuples()
            if int(r.from_bus) == busbar}
    # the peak is read on the network as it stands, without a fuse limit in the way
    lines.to_parquet(processed("grid", "lines.parquet"), index=False)
    clear_all()
    peaks = simulated_peaks(head)
    basis = "simulated" if peaks is not None else "velander"
    if peaks is None:
        peaks = velander_peaks(lines, head)
    lines, decided = design(net, lines, peaks, basis)
    pp.to_json(net, str(processed("grid", "net.json")))
    lines.to_parquet(processed("grid", "lines.parquet"), index=False)
    out = {"rule": {"disconnect_s": float(A("protection_max_disconnect_s")),
                    "utilisation": float(A("cable_design_utilisation")),
                    "upgrade_types": [str(t) for t in A("main_cable_upgrade_types")], "peak_basis": basis},
           "feeders": decided,
           "built_sections": built,
           "summary": {"feeders": len(decided), "clear": sum(d["clears"] for d in decided),
                       "carry_peak": sum(d["carries_peak"] for d in decided),
                       "upgraded": sum(d["upgraded"] for d in decided)}}
    write_json_atomic(processed("grid", FILE), out, indent=1)
    summary_path = processed("grid", "summary.json")
    if summary_path.exists():
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
        summary["protection_design"] = out["summary"]
        summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    clear_all()
    log.info("protection design: %d of %d feeders clear a far-end fault, %d carry their peak, %d laid in a larger cable",
             out["summary"]["clear"], len(decided), out["summary"]["carry_peak"], out["summary"]["upgraded"])
    return out
