"""A new connection point, and what a connection with conditions would cost there (findings U13 and
V4 of the review of 8-12-2026).

The request form assessed only the houses already in the network. The commonest request a DSO gets
after a fuse upgrade is a new connection: a house on an empty plot, a garage with a charger, a
charging point, a small solar farm, on a new service cable from the nearest cabinet. This module
assesses one, against the grid a request meets (the planning situation, or today's grid where the
equipment is on record, and the queue's approvals where asked), over the MV band as every request:

- **production** (at both ends of the band; the lower counts): the largest solar inverter, kW AC, the
  point takes in every hour of the weather record without breaking a limit the grid does not already
  break (the hourly study), and in the static summer snapshot (the static study), against the stated
  inverter;
- **consumption** (at the low end): the largest constant load the point takes in every hour of the
  record and in the static winter snapshot, on its own (what its main fuse is set against) and on
  top of its household (what the stated charger, heat pump or other load is set against);
- **a connection with conditions**: where what was asked is above what fits in every hour, the hours
  and the energy it would be held back in each weather year, with the hour-by-hour room known in
  advance (perfect foresight: the figure a promoter signs against, V4), every weather year verified
  with the nonlinear power flow, as an approval verifies a request. The closed-form room only gives
  each year's first estimate: it counts the point's active power alone, so it misses what the
  reactive power of a load does through a reactance, which on a medium-voltage feeder behind a
  110/20 kV transformer is most of the voltage drop; and where it is too low, each hour held back is
  searched upwards to the grid's own room (engine/curtailment.py, which also says when, how deep,
  why and at what price the connection is held back: the connection study's report).

The point is a new bus at the end of a new service cable from `at_bus`, in the network model's own
terms (netmodel.NetModel on an extended net). Its household load is the member of the synthetic pool
whose energy is nearest the stated annual energy, scaled to it; its solar a roof facing `azimuth` at
`tilt` on the project's weather, with the losses the capacity studies use. Each figure is checked
with the nonlinear power flow on every hour of the record before it is given (`_largest`): the
closed-form room names the hours to look at first, and a full screen of every year confirms.
"""

from __future__ import annotations

import contextvars
import copy
import dataclasses
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
import pandas as pd

from ..cache import on_clear
from ..config import A, settings
from . import hosting, request
from .netmodel import NetModel, conductor_factor

log = logging.getLogger(__name__)

MAX_KW = 250.0            # the largest size a search goes to on a low-voltage network, kW
NEW_POINT = "New connection point"   # what the point's bus and customer are called in the extended network
# the largest size of the assessment in hand (assess's `max_kw`): a medium-voltage connection is sized in MW
_MAX = contextvars.ContextVar("newpoint_max_kw", default=MAX_KW)


def _max() -> float:
    return float(_MAX.get())
FOCUS = 24                # hours of each year the closed form names for the first checks
ROUNDS = 6                # rounds of a search confirmed on the full record before it gives up
STEPS = 14                # halvings of a search: 250 kW / 2^14 = 0.015 kW


class NewPointError(ValueError):
    """A new point that cannot be assessed, with a code the API passes on (err.newpoint_<code>)."""

    def __init__(self, code: str, **params):
        self.code, self.params = f"newpoint_{code}", params
        super().__init__(MESSAGES[code].format(**params))


MESSAGES = {
    "bus_unknown": "bus {bus} is not a bus of this network",
    "bus_not_lv": "bus {bus} is not on the low-voltage side of the transformer",
    "bus_has_customers": "bus {bus} is a customer's connection point: connect the new point at a cabinet",
    "service_length": "the service cable is {m} m: give a length above 0 and at most {max} m",
    "cable_unknown": "the cable type {name} is neither a pandapower standard type nor in the Swedish catalogue",
    "fuse": "the main fuse is {fuse} A: give one between {lo} and {hi} A",
    "profile": "the export profile is {profile}: solar or flat",
    "size": "the largest size this network is assessed for is {max} kW: its transformer's rating, or the new point's bound on a low-voltage network",
    "no_baseline": "the grid {name} has no computed years to meet: compute the project's request baselines",
}


@dataclass
class NewPoint:
    at_bus: int                    # the existing bus the new service cable starts at (a cabinet)
    service_m: float = 20.0        # its length
    service_type: str = ""         # its cable; "" for the network's service cable (service_cable_type)
    fuse_a: float = 25.0           # the new connection's main fuse
    pv_kw_ac: float = 0.0          # the solar inverter asked for, kW AC (0: none)
    load_kw: float = 0.0           # new load at full power beyond the household (charger, heat pump, a hub)
    annual_kwh: float = 5000.0     # the household's annual energy (0: none, as a garage or a charging point)
    azimuth: float = 180.0         # the roof's orientation, degrees from north
    tilt: float = 35.0             # and its slope
    # the shape of what it exports: "solar" (a roof or a solar farm, by the weather), or "flat" (a
    # battery that may discharge at full power in any hour); `pv_kw_ac` is its size either way
    export_profile: str = "solar"
    # the bus's own capacity (engine/mv.py): the connection's few metres of cable carry whatever is asked,
    # so what binds is the network's, never the connection's own cable; not offered to a request
    bus_itself: bool = False


def service_type(point: NewPoint) -> str:
    return point.service_type.strip() or str(A("service_cable_type"))


def fuse_kva(point: NewPoint, vn_kv: float) -> float:
    """What the main fuse entitles the point to (kVA): three phases at 230 V on a low-voltage network,
    as every house's fuse is counted, and at the network's own phase voltage above 1 kV."""
    phase_v = 230.0 if vn_kv <= 1.0 else vn_kv * 1000.0 / np.sqrt(3.0)
    return 3.0 * phase_v * float(point.fuse_a) / 1000.0


def candidates(model: NetModel) -> list[dict]:
    """The buses a new point can be connected at, with where each is: on a low-voltage network every
    bus without a customer of its own (cabinets, junctions, the substation's busbar); above 1 kV every
    bus of the network's side, as a new connection there takes its own cable to a bus that may well
    serve others (a secondary substation's medium-voltage busbar)."""
    lv = model.net.bus["vn_kv"] < float(model.net.trafo["vn_hv_kv"].iloc[0]) - 1e-9
    taken = set(int(b) for b in model.cust["bus"])
    b = model.buses.set_index("bus")
    out = []
    for bus in model.net.bus.index[lv.to_numpy()]:
        bus = int(bus)
        low_voltage = float(model.net.bus.at[bus, "vn_kv"]) <= 1.0
        if (low_voltage and bus in taken) or bus not in b.index:
            continue
        row = b.loc[bus]
        out.append({"bus": bus, "name": str(row.get("name", bus)), "kind": str(row.get("kind", "")),
                    "feeder": int(row.get("feeder", -1)), "dist_m": float(row.get("dist_m", 0.0) or 0.0),
                    "lon": _num(row.get("lon")), "lat": _num(row.get("lat"))})
    return sorted(out, key=lambda r: (r["feeder"], r["dist_m"]))


def _num(v) -> float | None:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if np.isfinite(v) else None


def validate(model: NetModel, point: NewPoint) -> None:
    """Refuse what cannot be assessed, before any work."""
    from ..grid.design import cable_data

    if int(point.at_bus) not in set(int(b) for b in model.net.bus.index):
        raise NewPointError("bus_unknown", bus=point.at_bus)
    if not any(c["bus"] == int(point.at_bus) for c in candidates(model)):
        if int(point.at_bus) in set(int(b) for b in model.cust["bus"]):
            raise NewPointError("bus_has_customers", bus=point.at_bus)
        raise NewPointError("bus_not_lv", bus=point.at_bus)
    vn = float(model.net.bus.at[int(point.at_bus), "vn_kv"])
    longest = 1000.0 if vn <= 1.0 else 20_000.0                       # a medium-voltage cable runs for kilometres
    if not 0.0 < float(point.service_m) <= longest:
        raise NewPointError("service_length", m=point.service_m, max=int(longest))
    low, high = (10.0, 400.0) if vn <= 1.0 else (1.0, 4000.0)       # a medium-voltage connection's current
    if not low <= float(point.fuse_a) <= high:
        raise NewPointError("fuse", fuse=point.fuse_a, lo=int(low), hi=int(high))
    if point.export_profile not in ("solar", "flat"):
        raise NewPointError("profile", profile=point.export_profile)
    try:
        cable_data(model.net, service_type(point))
    except ValueError:
        raise NewPointError("cable_unknown", name=service_type(point)) from None


def extend(model: NetModel, point: NewPoint, name: str = NEW_POINT) -> NetModel:
    """`model`'s network with the new point: a bus at the end of a new service cable from
    `at_bus`, its resistance at the study's conductor temperature, and a customer there (the last
    one, index C), at the same MV voltage. `name` is what the bus and the customer are called: a
    study of several connections (engine/sharing.py) names each."""
    import pandapower as pp

    from ..grid.design import cable_data

    validate(model, point)
    net = copy.deepcopy(model.net)
    at = int(point.at_bus)
    cable = service_type(point)
    data = cable_data(net, cable)
    nb = int(pp.create_bus(net, vn_kv=float(net.bus.at[at, "vn_kv"]), name=name))
    nl = int(pp.create_line_from_parameters(
        net, at, nb, length_km=float(point.service_m) / 1000.0, r_ohm_per_km=float(data["r_ohm_per_km"]) * conductor_factor(),
        x_ohm_per_km=float(data["x_ohm_per_km"]), c_nf_per_km=float(data["c_nf_per_km"]),
        max_i_ka=1e6 if point.bus_itself else float(data["max_i_ka"]), name="New service cable"))
    net.line.loc[nl, "std_type"] = cable
    for col, ratio in (("r0_ohm_per_km", "cable_r0_r1_ratio"), ("x0_ohm_per_km", "cable_x0_x1_ratio")):
        if col in net.line.columns:
            net.line.loc[nl, col] = float(net.line.loc[nl, col.replace("0_", "_")]) * float(A(ratio))
    if "c0_nf_per_km" in net.line.columns:
        net.line.loc[nl, "c0_nf_per_km"] = float(data["c_nf_per_km"])
    b = model.buses.set_index("bus")
    at_row = b.loc[at] if at in b.index else pd.Series(dtype=object)
    feeder = int(at_row.get("feeder", -1)) if len(at_row) else -1
    dist = float(at_row.get("dist_m", 0.0) or 0.0) + float(point.service_m)
    lon, lat = _num(at_row.get("lon")), _num(at_row.get("lat"))
    buses = pd.concat([model.buses, pd.DataFrame([{
        "bus": nb, "name": name, "kind": "new_point", "lon": lon, "lat": lat,
        "feeder": feeder, "dist_m": dist, "parent_bus": at}])], ignore_index=True)
    lines = pd.concat([model.lines, pd.DataFrame([{
        "line": nl, "from_bus": at, "to_bus": nb, "kind": "service", "std_type": cable,
        "length_m": float(point.service_m), "parallel": 1, "feeder": feeder, "downstream": 1}])], ignore_index=True)
    C = model.C
    cust = pd.concat([model.cust, pd.DataFrame([{
        "cid": C, "bus": nb, "address": name, "fuse_a": float(point.fuse_a),
        "fuse_kva": round(fuse_kva(point, float(net.bus.at[at, "vn_kv"])), 2), "feeder": feeder, "dist_m": dist,
        "lon": lon, "lat": lat}])], ignore_index=True)
    return NetModel(vm_slack=float(model.vm_slack), net=net, tables=(buses, lines, cust))


# ------------------------------------------------------------------------------ the point's profiles

_PV: dict[tuple, np.ndarray] = {}
on_clear(_PV.clear)


def pv_per_kw(point: NewPoint, year: int) -> np.ndarray:
    """(H,) the point's solar output per kW of inverter (0..1) in `year`: a roof facing `azimuth`
    at `tilt`, on the project's weather, with the capacity studies' losses (profiles.pv.ac_per_kwp)."""
    from ..profiles.pv import ac_per_kwp, basis
    from ..profiles.weather import load_weather

    ilr = float(A("pv_dc_ac_ratio"))
    if point.export_profile == "flat":
        # a battery's discharge: its full size in any hour, the hardest case for the export side
        return np.ones(len(load_weather(int(year))))
    key = (int(year), round(float(point.azimuth), 1), round(float(point.tilt), 1), basis(), ilr)
    if key not in _PV:
        if len(_PV) >= 48:
            _PV.clear()
        _PV[key] = np.clip(ac_per_kwp(load_weather(int(year)), float(point.azimuth), float(point.tilt), False)
                           * ilr, 0.0, 1.0).astype(float)
    return _PV[key]


def household(point: NewPoint, year: int) -> np.ndarray:
    """(H,) the point's household load in `year` (kW): the pool member whose energy that year is
    nearest the stated annual energy, scaled to it, with the factor and the floor every household
    gets; zero without a household."""
    from ..profiles import household as hh

    kwh = float(point.annual_kwh)
    pool = hh.pool_hourly(int(year))
    if kwh <= 0.0:
        return np.zeros(pool.shape[1])
    energy = pool.sum(axis=1).astype(float)
    member = int(np.argmin(np.abs(energy - kwh)))
    own = float(energy[member])
    load = pool[member].astype(float) * (kwh / own if own > 0 else 0.0) * float(A("household_load_factor"))
    floor = float(A("household_base_load_floor_kw"))
    return np.maximum(load, floor) if floor > 0.0 else load


def _summer_min(point: NewPoint, years) -> float:
    """The point's household load in the static summer snapshot, by the static method's rule."""
    rule = hosting.static_load_rule()
    if float(point.annual_kwh) <= 0.0 or rule == "no_load":
        return 0.0
    if rule == "fixed_per_customer":
        return float(A("static_fixed_load_kw"))
    from ..timeindex import local_standard, year_index

    low = np.inf
    for y in years:
        idx = local_standard(year_index(y))
        m = ((idx.month >= hosting.SUMMER_MONTHS[0]) & (idx.month <= hosting.SUMMER_MONTHS[1])
             & (idx.hour >= hosting.DAYTIME_HOURS[0]) & (idx.hour < hosting.DAYTIME_HOURS[1]))
        low = min(low, float(household(point, y)[np.asarray(m)].min()))
    return low * float(A("static_min_load_factor"))


# ------------------------------------------------------------------------------ the searches

def _down(kw: float) -> float:
    """A size said to 0.01 kW, always down: a search ends at a limit, and rounding up would cross it."""
    return float(np.floor(float(kw) * 100.0 + 1e-9) / 100.0)


def _with(p0: np.ndarray, q0: np.ndarray, p_new: np.ndarray, q_new: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The grid's injections (C, H) with the point's row (H,) below them."""
    return np.vstack([p0, p_new[None, :]]), np.vstack([q0, q_new[None, :]])


def _q_of(load: np.ndarray, pv: np.ndarray) -> np.ndarray:
    """The point's reactive power: its loads at the load power factor, and what its inverter absorbs
    where the DSO requires a power factor of the inverters."""
    from .scenario import pv_tan_phi

    return -load * float(np.tan(np.arccos(A("load_power_factor")))) - pv * pv_tan_phi()


@dataclass
class _Year:
    """What one weather year of one end of the band holds for the searches."""
    year: int
    hh: np.ndarray
    g: np.ndarray | None = None
    room_export: np.ndarray | None = None      # closed-form room for the point's net export (kW)
    room_import: np.ndarray | None = None      # closed-form room for its net import (kW), with a 2 % margin
    focus: dict[str, np.ndarray] = dataclasses.field(default_factory=dict)
    cols: dict[str, tuple[np.ndarray, np.ndarray]] = dataclasses.field(default_factory=dict)


def _injection(side: str, y: _Year, size: float, idx, household_on: bool = True) -> tuple[np.ndarray, np.ndarray]:
    """The point's (p, q) in hours `idx` of year `y`: solar of `size` kW AC (export side), or a
    constant load of `size` kW (import side), with its household or without."""
    hh = y.hh[idx] if household_on else np.zeros(len(np.atleast_1d(y.hh[idx])))
    if side == "export":
        pv = y.g[idx] * size
        return pv - hh, _q_of(hh, pv)
    load = hh + size
    return -load, _q_of(load, np.zeros_like(load))


def _largest(ext: NetModel, side: str, years: dict[int, _Year], pq: Callable[[int], tuple[np.ndarray, np.ndarray]],
             start: float, check: Callable[[], None], household_on: bool = True) -> dict:
    """The largest size (kW) of the point's solar (side "export") or constant load ("import") that
    makes no hour of any year worse than the grid without the point (request._worse: no limit broken
    that the grid does not break, none deepened), every hour of every year checked.

    The closed form gives `start` and the hours to look at first. It is no bound either way (the
    linear sensitivities hold at 1 pu, and above it the same power is less current), so the search
    goes up from it while those hours hold and bisects where they stop; then every year is screened
    in full at that size and solved where the screen keeps an hour. An hour found there joins the
    first ones and the size is settled again. Returns {"kw", "rounds", "binding": {"year", "hour",
    "reason"...} or None}."""
    j = ext.C - 1
    key = f"{side}{'' if household_on else '_alone'}"

    def worse_on(size: float, y: _Year) -> np.ndarray:
        idx = y.focus[key]
        if not len(idx):
            return np.zeros(0, dtype=bool)
        p0, q0 = y.cols[key]
        pn, qn = _injection(side, y, size, idx, household_on)
        P, Q = np.vstack([p0, pn[None, :]]), np.vstack([q0, qn[None, :]])
        P0, Q0 = np.vstack([p0, np.zeros((1, len(idx)))]), np.vstack([q0, np.zeros((1, len(idx)))])
        return request._worse(ext, side, P, Q, P0, Q0)

    def ok(size: float) -> bool:
        for y in years.values():
            check()
            if worse_on(size, y).any():
                return False
        return True

    def settle(size: float) -> float:
        """The largest size the hours looked at take, searched from `size` up or down."""
        if ok(size):
            lo = hi = size
            while True:
                if hi >= _max():
                    return _max()
                hi = min(_max(), max(hi * 1.5, hi + 1.0))
                if not ok(hi):
                    break
                lo = hi
        else:
            if not ok(0.0):
                return 0.0
            lo, hi = 0.0, size
        for _ in range(STEPS):
            mid = (lo + hi) / 2.0
            lo, hi = (mid, hi) if ok(mid) else (lo, mid)
        return lo

    size = float(np.clip(start, 0.0, _max()))
    for rounds in range(1, ROUNDS + 1):
        size = settle(size)
        missed = False
        for y in years.values():
            check()
            p0, q0 = pq(y.year)
            all_h = np.arange(p0.shape[1])
            pn, qn = _injection(side, y, size, all_h, household_on)
            P, Q = _with(p0, q0, pn, qn)
            screen = ext.screen_export if side == "export" else ext.screen_import
            cand = np.setdiff1d(screen(P, Q), y.focus[key])
            if not len(cand):
                continue
            bad = cand[request._worse(ext, side, P[:, cand], Q[:, cand], np.vstack([p0[:, cand], np.zeros((1, len(cand)))]),
                                      np.vstack([q0[:, cand], np.zeros((1, len(cand)))]))]
            if len(bad):
                missed = True
                y.focus[key] = np.union1d(y.focus[key], bad).astype(int)
                y.cols[key] = (p0[:, y.focus[key]], q0[:, y.focus[key]])
        if not missed:
            # the point's own household, alone, breaks a limit in some hour: nothing fits on top of it
            zero_ok = bool(size > 0.0 or ok(0.0))
            return {"kw": _down(size), "rounds": rounds, "zero_fits": zero_ok,
                    "binding": _binding(ext, side, years, size, key, household_on)}
    raise RuntimeError(f"new point: the {side} search did not settle on the full record after {ROUNDS} rounds")


def _binding(ext: NetModel, side: str, years: dict[int, _Year], size: float, key: str, household_on: bool) -> dict | None:
    """What a little more than `size` breaks first among the hours looked at: the limit (as a
    request's reason), the year and the hour."""
    from ..timeindex import year_index

    more = size + max(0.5, 0.02 * size)
    if more > _max():
        return None
    for y in years.values():
        idx = y.focus[key]
        if not len(idx):
            continue
        p0, q0 = y.cols[key]
        pn, qn = _injection(side, y, more, idx, household_on)
        P, Q = np.vstack([p0, pn[None, :]]), np.vstack([q0, qn[None, :]])
        bad = request._worse(ext, side, P, Q, np.vstack([p0, np.zeros((1, len(idx)))]),
                             np.vstack([q0, np.zeros((1, len(idx)))]))
        if bad.any():
            c = int(np.flatnonzero(bad)[0])
            res = ext.solve(P[:, [c]], Q[:, [c]])
            v = ext.violations(res, P[:, [c]])
            h = int(idx[c])
            return {"year": int(y.year), "hour": h, "utc": year_index(int(y.year))[h].isoformat(),
                    **request._reason(v, res, 0, side)}
    return None


def _static_largest(ext: NetModel, side: str, p_s: np.ndarray, q_s: np.ndarray, own: float, factor: float) -> float:
    """The largest size the static snapshot (p_s, q_s), the grid's (C,), takes at the point: solar of
    `factor` × its rating on top of `own` kW of household (export), or a load on top of `own` (import)."""
    def column(size: float) -> tuple[np.ndarray, np.ndarray]:
        if side == "export":
            pv = np.array([factor * size])
            load = np.array([own])
            return np.append(p_s, pv - load)[:, None], np.append(q_s, _q_of(load, pv))[:, None]
        load = np.array([own + size])
        return np.append(p_s, -load)[:, None], np.append(q_s, _q_of(load, np.zeros(1)))[:, None]

    p_b, q_b = column(0.0)
    base_vm = np.abs(ext.solve(p_b, q_b).v[ext.cust_bus_row, 0])

    def ok(size: float) -> bool:
        P, Q = column(size)
        res = ext.solve(P, Q)
        if side == "export":
            return bool(hosting.static_ok(ext, res, P, base_vm)[0])
        return not bool(ext.violations(res, P).import_side[0])

    if ok(_max()):
        return _max()
    lo, hi = 0.0, _max()
    if not ok(0.0):
        return 0.0
    for _ in range(STEPS + 4):
        mid = (lo + hi) / 2.0
        lo, hi = (mid, hi) if ok(mid) else (lo, mid)
    return _down(lo)


def _static_grid(ext: NetModel, ctx: request.Context, hp: np.ndarray, ev: np.ndarray, side: str):
    """The static snapshot of the grid the point meets, as a request's static study builds it: the
    baseline's systems firm, and the queue's approvals counted (request._static)."""
    C = ext.C - 1
    base = request._baseline(ctx.name)
    firm = np.zeros(C, dtype=bool)
    firm[base["pv_cids"]] = True
    pv_kw = hosting.cap_kw().copy()
    hp_mask, extra = hp.copy(), np.zeros(C)
    for c, ov in ctx.overrides.items():
        if ov.get("pv_kw", 0) > 0:
            firm[c] = True
            pv_kw[c] = ov["pv_kw"]
        if ov.get("hp"):
            hp_mask[c] = True
        extra[c] += ov.get("ev_kw", 0.0)
    if side == "export":
        return hosting.summer_snapshot(firm, pv_kw)
    return hosting.winter_snapshot(hp_mask, ev, extra)


# ------------------------------------------------------------------------------ a connection with conditions

def _year_states(ext: NetModel, point: NewPoint, years_all, pq, sides, check: Callable[[], None]) -> tuple[dict, dict]:
    """What each weather year holds for the searches of the point (the last customer of `ext`) against
    the grid `pq(year)` gives without it: its household and solar, the closed-form room of each side
    and the hours to look at first. Also the hours the grid already breaks a limit in before the point
    (each side's): there, any production (or any load) of the point deepens it, so nothing fits, and
    the answer says why."""
    years: dict[int, _Year] = {}
    already: dict = {"export": {}, "import": {}}
    for y in years_all:
        check()
        p0, q0 = pq(y)
        H = p0.shape[1]
        P0, Q0 = _with(p0, q0, np.zeros(H), np.zeros(H))
        st = request.build_state(ext, P0, Q0)
        if "export" in sides:
            already["export"][int(y)] = int(len(ext.export_critical_hours(P0, Q0)))
        if "import" in sides:
            already["import"][int(y)] = int(len(ext.import_critical_hours(P0, Q0)))
        yr = _Year(year=y, hh=household(point, y))
        if "export" in sides:
            yr.g = pv_per_kw(point, y)
            yr.room_export = request.export_headroom(ext, st, ext.C - 1)
            ratio = np.where(yr.g > 1e-3, (yr.room_export + yr.hh) / np.maximum(yr.g, 1e-3), np.inf)
            yr.focus["export"] = np.argsort(ratio)[:FOCUS].astype(int)
        if "import" in sides:
            yr.room_import = request.import_headroom(ext, st, ext.C - 1)
            yr.focus["import"] = np.argsort(yr.room_import - yr.hh)[:FOCUS].astype(int)
            yr.focus["import_alone"] = np.argsort(yr.room_import)[:FOCUS].astype(int)
        for key, idx in yr.focus.items():
            yr.cols[key] = (p0[:, idx], q0[:, idx])
        years[y] = yr
    return years, already


def _conditional(ext: NetModel, side: str, years: dict[int, _Year], pq, asked: float, ref: int, firm: float = 0.0,
                 check: Callable[[], None] | None = None, flat: bool = False) -> dict:
    """What a connection of `asked` kW would be held back with conditions, from every hour of every
    weather year (engine/curtailment.py): the room each hour leaves it, verified with the nonlinear
    power flow and searched upwards where the linear room was too low, at a size a quarter above the
    one asked (`CAP_FACTOR`, within the largest size searched), so that smaller sizes and a margin
    kept by the grid company read from the same hours. Verifying only the reference year would leave
    the others on a linear estimate that, for a load with reactive power behind a reactance, can be far
    too kind (found on the first medium-voltage case, docs/mv-first-case.md); keeping the linear room
    where it is too low held a solar farm back more than the grid does. `ref` is still named in the
    answer: it is the year the request screen speaks of. `flat`: a battery's export, whose energy
    takes none of the solar losses. The hours held back are in `series`, for the hourly file."""
    from . import curtailment, economics

    rooms, cap, ef, causes = _rooms(ext, side, years, pq, asked, firm, check, flat)
    out = curtailment.summarise(rooms, side, float(asked), cap, float(firm), ef, causes, ref, flat=flat,
                                price_of=_price_of, central=economics.central_years(),
                                labels=lambda key: limit_label(ext, key))
    out["series"] = curtailment.series(rooms, side, float(asked), ef)
    return out


def _rooms(ext: NetModel, side: str, years: dict[int, _Year], pq, asked: float, firm: float = 0.0,
           check: Callable[[], None] | None = None, flat: bool = False) -> tuple[list, float, float, dict]:
    """The verified room of every hour of every weather year for a connection of `asked` kW at the
    point (the last customer of `ext`), searched at `cap`: (rooms, cap, the energy factor, the limits
    met). `_conditional` says them; a study of several connections also reads what each is left to
    use, hour by hour (engine/sharing.py)."""
    from ..profiles.pv import energy_factor
    from . import curtailment

    check = check or (lambda: None)
    cap = min(max(float(asked) * curtailment.CAP_FACTOR, float(asked)), max(_max(), float(asked)))
    ef = energy_factor() if side == "export" and not flat else 1.0
    causes: dict[tuple, int] = {}
    rooms = []
    for y in years.values():
        check()
        p0, q0 = pq(y.year)
        rooms.append(curtailment.room_year(ext, side, y.year, y.g if side == "export" else None, y.hh,
                                           y.room_export if side == "export" else y.room_import, p0, q0, cap, causes,
                                           check))
        curtailment.floor(rooms[-1], side, float(firm))
    return rooms, cap, ef, causes


def _price_of(year: int) -> np.ndarray | None:
    """The day-ahead price of each hour of `year` (SEK/kWh), or None for a year without prices."""
    from . import economics

    p = economics.hourly(int(year))
    return None if p is None else p["sek_kwh"].to_numpy(dtype=float)


def limit_label(ext: NetModel, key: tuple) -> dict:
    """A limit met by a new point (curtailment._cause's key) as the report names it: the element, its
    rating and its limit, read from the extended network."""
    side, kind, index = key
    out: dict = {"kind": kind}
    if kind == "trafo":
        tr = ext.net.trafo.iloc[0]
        out.update(name=str(tr.get("std_type") or tr.get("name") or "transformer"),
                   rating_kva=float(ext.pf.trafo_sn_mva) * 1000.0, limit_pct=float(ext.thermal))
    elif kind == "line":
        row = ext.lines.iloc[int(index)]
        names = ext.buses.set_index("bus")["name"] if "name" in ext.buses.columns else None

        def name(b) -> str:
            try:
                return str(names.loc[int(b)]) if names is not None else str(int(b))
            except (KeyError, ValueError):
                return str(b)

        fuse = row.get("fuse_a") if "fuse_a" in row.index else None
        fused = bool(ext.line_fused[int(index)])
        out.update(name=f"{name(row['from_bus'])} – {name(row['to_bus'])}", std_type=str(row.get("std_type") or ""),
                   length_m=float(row.get("length_m") or 0.0), feeder=int(row.get("feeder", -1)),
                   new=str(row.get("kind", "")) == "service" and int(index) == len(ext.lines) - 1,
                   limit_pct=float(ext.line_limit_pct[int(index)]),
                   rating_kw=float(ext.line_s_max_kw[int(index)]),
                   fuse_a=float(fuse) if fused and fuse is not None and np.isfinite(float(fuse)) else None)
    elif kind == "bus":
        bus = int(ext.net.bus.index[int(index)])
        b = ext.buses.set_index("bus")
        pos = int(np.searchsorted(ext.check_rows, int(index)))
        out.update(name=str(b.loc[bus, "name"]) if bus in b.index and "name" in b.columns else str(bus),
                   new=bus == int(ext.cust["bus"].iloc[-1]),
                   limit_pu=float(ext.v_max) if side == "export" else float(ext.v_low[pos]))
    return out


def study_context(model: NetModel, point: NewPoint, situation: str, ends: list[float]) -> dict:
    """What a connection study's report says about where it was computed, read when it is computed and
    kept with it: the project, the place and its route to the substation (each section's cable, length
    and rating), the limits and assumptions in force, the weather and price years, and the fingerprint
    of the network and assumptions. The report reads this, never the data folder of a later day."""
    from .. import __version__, paths
    from ..config import A, settings
    from ..grid.design import cable_data
    from ..paths import processed_ro
    from ..report.model import fingerprint
    from ..study.config import METHOD_VERSION
    from . import economics

    def read(*parts: str) -> dict:
        import json

        try:
            return json.loads(processed_ro(*parts).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    cfg = settings()
    summary = read("grid", "summary.json")
    site = read("site.json")
    try:
        import json

        dataset = json.loads((paths.DATA / "dataset.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        dataset = {}
    at = int(point.at_bus)
    place = next((c for c in candidates(model) if c["bus"] == at), {"bus": at, "name": str(at), "kind": "", "feeder": -1,
                                                                    "dist_m": 0.0})
    names = model.buses.set_index("bus")["name"] if "name" in model.buses.columns else None

    def name(b) -> str:
        try:
            return str(names.loc[int(b)]) if names is not None else str(int(b))
        except (KeyError, ValueError):
            return str(b)

    # the route: the new service cable, then every section from its cabinet to the transformer
    vn = float(model.net.bus.at[at, "vn_kv"])
    service = cable_data(model.net, service_type(point))
    thermal = float(model.thermal)
    route = [{"from": name(at), "to": "New connection point", "std_type": service_type(point),
              "length_m": float(point.service_m), "new": True,
              "rating_kw": float(np.sqrt(3) * vn * float(service["max_i_ka"]) * 1000.0 * thermal / 100.0),
              "limit_pct": thermal, "fuse_a": None, "line": len(model.lines)}]
    parent = {int(r.to_bus): i for i, r in enumerate(model.lines.itertuples())}
    x, seen = at, set()
    while x in parent and x not in seen:
        seen.add(x)
        i = parent[x]
        row = model.lines.iloc[i]
        fuse = row.get("fuse_a") if "fuse_a" in row.index else None
        fused = bool(model.line_fused[i])
        route.append({"from": name(row["from_bus"]), "to": name(row["to_bus"]), "std_type": str(row.get("std_type") or ""),
                      "length_m": float(row.get("length_m") or 0.0), "new": False, "line": i,
                      "rating_kw": float(model.line_s_max_kw[i]), "limit_pct": float(model.line_limit_pct[i]),
                      "fuse_a": float(fuse) if fused and fuse is not None and np.isfinite(float(fuse)) else None})
        x = int(row["from_bus"])
    tr = model.net.trafo.iloc[0]
    zone = (site.get("prices") or {}).get("zone") or cfg.site.bidding_zone
    try:
        priced = economics.price_years()
    except Exception:  # noqa: BLE001 - a study without prices says so; it is never refused for it
        priced = []
    keys = ("v_min_pu", "v_max_pu", "v_margin_pu", "voltage_resolution_margin", "thermal_limit_pct",
            "static_max_loading_pct", "mv_voltage_band_pu", "conductor_temperature_c", "pv_power_factor",
            "load_power_factor", "pv_dc_ac_ratio", "pv_peak_losses_pct", "pv_system_losses_pct", "static_pv_factor",
            "static_load_rule", "household_load_factor")
    limits = {}
    for k in keys:
        try:
            v = A(k)
        except KeyError:
            continue
        limits[k] = [float(x) for x in v] if isinstance(v, (list, tuple)) else v
    return {
        "project": {"name": dataset.get("name") or summary.get("site") or cfg.site.name, "id": dataset.get("id"),
                    "site": summary.get("site") or cfg.site.name, "customers": int(model.C),
                    "feeders": summary.get("feeders"), "trafo_type": summary.get("trafo_type") or str(tr.get("std_type") or ""),
                    "trafo_kva": float(model.pf.trafo_sn_mva) * 1000.0, "vn_hv_kv": float(tr["vn_hv_kv"]),
                    "vn_lv_kv": float(tr["vn_lv_kv"]), "medium_voltage": bool(summary.get("medium_voltage")),
                    "synthetic": bool(summary.get("synthetic") or (dataset.get("origin") or {}).get("synthetic")
                                      or not summary.get("imported")),
                    "imported": bool(summary.get("imported")), "existing_pv_kw": summary.get("existing_pv_kw"),
                    # reference: real buildings, designed cables and synthetic households; synthetic: a benchmark
                    # network; imported: a grid company's own export
                    "kind": ("synthetic" if summary.get("synthetic") or (dataset.get("origin") or {}).get("synthetic")
                             else "imported" if summary.get("imported") else "reference")},
        "place": {**place, "vn_kv": vn},
        "route": route,
        "transformer": {"name": str(tr.get("std_type") or tr.get("name") or ""), "rating_kva": float(model.pf.trafo_sn_mva) * 1000.0,
                        "limit_pct": thermal, "vn_hv_kv": float(tr["vn_hv_kv"]), "vn_lv_kv": float(tr["vn_lv_kv"])},
        "situation": situation, "mv_band_pu": [float(e) for e in ends], "limits": limits,
        "weather": {"years": [int(y) for y in cfg.weather_years], "reference_year": int(cfg.reference_year),
                    "lat": site.get("lat", cfg.site.strang_point[0]), "lon": site.get("lon", cfg.site.strang_point[1]),
                    "station": (site.get("station") or {}).get("name")},
        "prices": {"zone": zone, "years": [int(y) for y in priced], "central_years": [int(y) for y in economics.central_years()]},
        "fingerprint": fingerprint(paths.DATA), "method": METHOD_VERSION, "version": __version__,
    }


# ------------------------------------------------------------------------------ the assessment

def contexts_for(name: str, ends: list[float], band: bool) -> dict[float, request.Context]:
    """The grid the point meets at each end: the published situation `name` computed at that end of
    the band, or, on the one model, under its own name."""
    return {e: request.Context(request.band_name(name, e) if band else name) for e in ends}


def assess(point: NewPoint, hp: np.ndarray, ev: np.ndarray, contexts: dict[float, request.Context],
           models: dict[float, NetModel] | None = None, emit=None, check: Callable[[], None] | None = None,
           max_kw: float | None = None) -> dict:
    """`assess_` with the largest size searched set to `max_kw` (MAX_KW, 250 kW, by default; a
    medium-voltage connection is searched up to its transformer's rating, say)."""
    token = _MAX.set(float(max_kw) if max_kw else MAX_KW)
    try:
        return assess_(point, hp, ev, contexts, models=models, emit=emit, check=check)
    finally:
        _MAX.reset(token)


def assess_(point: NewPoint, hp: np.ndarray, ev: np.ndarray, contexts: dict[float, request.Context],
            models: dict[float, NetModel] | None = None, emit=None, check: Callable[[], None] | None = None) -> dict:
    """The new point against the grid of `contexts` (one per MV voltage: the band's ends, or one),
    production at every end and consumption at the lowest. `models` gives the network model at each
    end (request.model_at by default). `emit(stage, payload)` follows the work; `check()` is called
    in every loop (the API's job pool stops a job through it)."""
    emit = emit or (lambda *_: None)
    check = check or (lambda: None)
    t_all = time.perf_counter()
    ends = sorted(contexts)
    low = ends[0]
    want_pv = float(point.pv_kw_ac) > 0.0
    cfg = settings()
    ref = cfg.reference_year
    ilr = float(A("pv_dc_ac_ratio"))
    out: dict = {"point": dataclasses.asdict(point), "service_type": service_type(point), "mv_band_pu": ends,
                 "reference_year": ref}
    by_end: dict[str, dict] = {}
    for e in (ends if want_pv else [low]):
        check()
        base = (models or {}).get(e) or request.model_at(e)
        ext = extend(base, point)
        ctx = contexts[e]
        years_all = ctx.years(cfg.weather_years)
        if not years_all:
            raise NewPointError("no_baseline", name=ctx.name)
        sides = (["export"] if want_pv else []) + (["import"] if e == low else [])
        emit("states", {"mv_pu": e, "years": len(years_all), "sides": sides})
        t0 = time.perf_counter()
        pq_cache: dict[int, tuple[np.ndarray, np.ndarray]] = {}

        def pq(y: int, ctx=ctx, base=base) -> tuple[np.ndarray, np.ndarray]:
            if y not in pq_cache:
                if len(pq_cache) >= 2:
                    pq_cache.pop(next(iter(pq_cache)))
                pq_cache[y] = ctx.pq(base, y, hp, ev)
            return pq_cache[y]

        years, already = _year_states(ext, point, years_all, pq, sides, check)
        end: dict = {"mv_pu": e, "years": years_all, "seconds_states": time.perf_counter() - t0}
        if "export" in sides:
            check()
            start = min(float(np.min(np.where(y.g > 1e-3, (y.room_export + y.hh) / np.maximum(y.g, 1e-3), np.inf)))
                        for y in years.values())
            hourly = _largest(ext, "export", years, pq, start if np.isfinite(start) else _max(), check)
            p_s, q_s = _static_grid(ext, ctx, hp, ev, "export")
            end["production"] = {"room_kw": hourly["kw"], "binding": hourly["binding"], "rounds": hourly["rounds"],
                                 "baseline_hours": already["export"],
                                 "static_kw": _static_largest(ext, "export", p_s, q_s, _summer_min(point, years_all),
                                                              float(A("static_pv_factor")))}
            emit("production", {"mv_pu": e, **end["production"]})
        if "import" in sides:
            check()
            alone = _largest(ext, "import", years, pq, min(float(y.room_import.min()) for y in years.values()), check,
                             household_on=False)
            with_hh = alone if float(point.annual_kwh) <= 0.0 else _largest(
                ext, "import", years, pq, min(float((y.room_import - y.hh).min()) for y in years.values()), check)
            w = hosting.winter_design_load()
            # the point's household in the static winter snapshot's hour, as every house is counted there
            own = float(household(point, int(w["year"]))[int(w["hour"])])
            p_w, q_w = _static_grid(ext, ctx, hp, ev, "import")
            end["consumption"] = {"room_kw": alone["kw"], "room_with_household_kw": with_hh["kw"],
                                  "household_fits": bool(with_hh["zero_fits"]), "baseline_hours": already["import"],
                                  "binding": with_hh["binding"] or alone["binding"],
                                  "static_kw": _static_largest(ext, "import", p_w, q_w, 0.0, 1.0),
                                  "static_with_household_kw": _static_largest(ext, "import", p_w, q_w, own, 1.0),
                                  "household_design_kw": own}
            emit("consumption", {"mv_pu": e, **end["consumption"]})
        # a connection with conditions, where what was asked is above what every hour takes
        flat = point.export_profile == "flat"
        if "export" in sides and float(point.pv_kw_ac) > end["production"]["room_kw"] + 1e-6:
            emit("conditional", {"mv_pu": e, "side": "export"})
            end["production"]["conditional"] = _conditional(ext, "export", years, pq, float(point.pv_kw_ac), ref,
                                                            firm=end["production"]["room_kw"], check=check, flat=flat)
        if "import" in sides and float(point.load_kw) > end["consumption"]["room_with_household_kw"] + 1e-6:
            emit("conditional", {"mv_pu": e, "side": "import"})
            end["consumption"]["conditional"] = _conditional(ext, "import", years, pq, float(point.load_kw), ref,
                                                             firm=end["consumption"]["room_with_household_kw"],
                                                             check=check)
        by_end[f"{e:.2f}"] = end
    out["by_end"] = by_end

    # what counts: production at its lower end, consumption at the low end
    base_low = (models or {}).get(low) or request.model_at(low)
    kva = fuse_kva(point, float(base_low.net.bus.at[int(point.at_bus), "vn_kv"]))
    entitlement = kva * float(A("load_power_factor"))
    peak_hh = max(float(household(point, y).max()) for y in by_end[f"{low:.2f}"]["years"])
    if want_pv:
        gen = min((v for v in by_end.values() if "production" in v), key=lambda v: v["production"]["room_kw"])
        p = gen["production"]
        out["production"] = {**p, "mv_pu": gen["mv_pu"], "asked_kw": float(point.pv_kw_ac),
                             "static_kw": min(v["production"]["static_kw"] for v in by_end.values() if "production" in v),
                             "kwp": float(point.pv_kw_ac) * ilr,
                             "fits": {"hourly": float(point.pv_kw_ac) <= p["room_kw"] + 1e-6,
                                      "static": float(point.pv_kw_ac) <= min(v["production"]["static_kw"] for v in by_end.values()
                                                                             if "production" in v) + 1e-6},
                             "inverter_over_fuse": float(point.pv_kw_ac) > kva + 1e-6}
    c = by_end[f"{low:.2f}"]["consumption"]
    out["consumption"] = {**c, "mv_pu": low, "asked_kw": float(point.load_kw), "entitlement_kw": entitlement,
                          "fuse_kva": kva, "household_peak_kw": peak_hh,
                          "household_kwh": float(household(point, ref).sum()),
                          "entitlement_fits": {"hourly": entitlement <= c["room_kw"] + 1e-6,
                                               "static": entitlement <= c["static_kw"] + 1e-6},
                          "fits": {"hourly": c["household_fits"] and float(point.load_kw) <= c["room_with_household_kw"] + 1e-6,
                                   "static": float(point.load_kw) <= c["static_with_household_kw"] + 1e-6},
                          "fuse_carries": peak_hh + float(point.load_kw) <= entitlement + 1e-6}
    out["seconds"] = time.perf_counter() - t_all
    emit("done", {"seconds": out["seconds"]})
    return out
