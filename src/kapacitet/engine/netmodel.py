"""Network model for the engine: power flow, limits and linear sensitivities in one place."""

from __future__ import annotations

import logging
from dataclasses import dataclass

import numpy as np
import pandapower as pp
import pandas as pd

from ..cache import memo
from ..config import A
from ..grid.builder import load_net, load_tables
from .powerflow import PFResult, PowerFlowModel, require_finite

log = logging.getLogger(__name__)


@dataclass
class Violations:
    over_v: np.ndarray     # (H,) bool
    under_v: np.ndarray    # (H,) bool
    line: np.ndarray       # (H,) bool, any cable above its rating
    trafo: np.ndarray      # (H,) bool
    line_rev: np.ndarray   # (H,) bool, overload with power flowing towards the substation
    trafo_rev: np.ndarray  # (H,) bool, overload with reverse power through the transformer
    vmax: np.ndarray       # (H,) max customer voltage
    vmin: np.ndarray       # (H,) min customer voltage
    max_line_loading: np.ndarray   # (H,) %
    trafo_loading: np.ndarray      # (H,) %
    # (H,) bool: the power flow did not converge or its state is not finite. Such an hour has no
    # answer, so it counts as a violation on both sides: a NaN would otherwise compare False
    # with every limit and pass.
    nonconverged: np.ndarray
    # (H,) the highest current of a section held by its fuse, in % of the fuse's rating (0 where the
    # network has no such section); above 100, the cable overload of that hour is a fuse's
    fuse_pct: np.ndarray | None = None

    @property
    def any(self) -> np.ndarray:
        return self.over_v | self.under_v | self.line | self.trafo | self.nonconverged

    @property
    def export_side(self) -> np.ndarray:
        """Violations caused by generation: overvoltage and reverse-flow overloads."""
        return self.over_v | self.line_rev | self.trafo_rev | self.nonconverged

    @property
    def import_side(self) -> np.ndarray:
        """Violations caused by demand: undervoltage and forward-flow overloads."""
        return self.under_v | (self.line & ~self.line_rev) | (self.trafo & ~self.trafo_rev) | self.nonconverged


def unsolved(res) -> np.ndarray:
    """(H,) True where a power-flow result is no answer: not converged, or not finite anywhere.

    Works for the balanced and the unbalanced result alike; a result built by hand without
    convergence flags is judged on finiteness alone.
    """
    bad = ~np.isfinite(res.v).all(axis=0)
    for name in ("trafo_loading", "trafo_p_mw"):
        a = getattr(res, name, None)
        if a is not None and np.size(a):
            bad |= ~np.isfinite(a)
    lines = getattr(res, "line_loading", None)
    if lines is not None and np.size(lines):
        bad |= ~np.isfinite(lines).all(axis=0)
    converged = getattr(res, "converged", None)
    if converged is not None:
        bad |= ~np.asarray(converged, dtype=bool)
    if bad.any():
        log.debug("%d of %d operating points did not converge or are not finite; counted as violations",
                  int(bad.sum()), len(bad))
    return bad


def slack_per_hour(vm_slack, default: float, H: int) -> np.ndarray:
    """The MV voltage of each of H hours, from a scalar, an (H,) array or None (the model's own)."""
    return np.broadcast_to(np.asarray(default if vm_slack is None else vm_slack, dtype=float), (H,))


def at_hours(vm_slack, hours: np.ndarray):
    """`vm_slack` for a subset of hours: a scalar (or None) passes through, an array is indexed."""
    return vm_slack if vm_slack is None or np.ndim(vm_slack) == 0 else np.asarray(vm_slack)[hours]


# ------------------------------------------------------------------------------- the screens

IMPORT_SCREEN_V = 0.008    # pu, absolute margin of the import voltage screen
EXPORT_SCREEN_V = 0.006    # pu, absolute margin of the export voltage screen
SCREEN_FRAC = 0.06         # fraction of the rating, margin of both thermal screens
DROP_ALLOWANCE = 0.12      # relative margin on the import drop, for the second-order terms


def screen_bounds(v_noload_unit: np.ndarray, dv_dp: np.ndarray, dv_dp_cross: np.ndarray,
                  dv_dq: np.ndarray, v_min: float, p: np.ndarray, q: np.ndarray, vs: np.ndarray,
                  import_screen_v: float, drop_allowance: float = DROP_ALLOWANCE):
    """The linear bounds both screens judge an hour by, for a balanced or an unbalanced model.

    `v_noload_unit` (rows,) is the no-load voltage at 1 pu; `dv_dp` (rows, C) the sensitivity to
    active injection clipped at zero and `dv_dp_cross` its negative part (an injection that
    lowers a voltage: on the unbalanced model, the other phases of a single-phase house through
    the neutral); `dv_dq` (rows, C) the sensitivity to reactive injection; `p`/`q` (C, H) and
    `vs` (H,) the MV voltage. Returns `vs`, `v_hi` (rows, H) the export voltage bound, `v_lo`
    (rows, H) the import voltage bound and `k` (H,) = 1/V_low. A non-finite input gives NaN,
    which every comparison fails: the screens keep such hours by `_not_finite`.

    The bound, for any MV voltage of the band 0.98-1.06 pu. The nonlinear check flags a
    customer voltage past v_min/v_max by more than 1e-6 pu, a loading past the thermal limit by
    more than 1e-4 %, or an hour without a converged answer, on both sides; a screen has to keep
    every such hour. The sensitivities (Re Z, Im Z) and the kW ratings hold at 1 pu, the no-load
    voltage is exactly linear in vs, and a power S draws the current S/V, so every power term is
    divided by a voltage the hour cannot go below while it is inside the limits:

    - Import voltage: the drop of every injection that lowers a voltage (loads, generation
      through a negative coefficient, reactive power of the sign whose Im Z term is a drop)
      over v_min, not 1 pu. While no customer is below v_min no current is above S/v_min, and
      an hour that ends below v_min crosses v_min on the way, where the same holds. The drop is
      then raised by `drop_allowance` for what the first-order term leaves out (mostly the
      angle the drop itself opens, X sin(theta) on top of R cos(theta)), which the tests
      measure at up to 11 % of the drop near the limit; `import_screen_v` is a further absolute
      margin. The scale 1/min(vs, 1) used before was 1 above 1 pu, where the drop needed to
      reach v_min is the largest (0.09 pu at 1.00, 0.11 at 1.02, 0.15 at 1.06), so its error
      outgrew the 0.008 pu margin: the screen missed hours at 0.909999 pu.
    - V_low, the hour's lower voltage bound: the import bound's lowest customer voltage less
      `import_screen_v`, kept within [v_min, 1]. It holds only for an hour inside the lower
      limit, so both screens keep every hour the import bound cannot place there.
    - Export voltage: the rise of every injection that raises a voltage (generation, loads
      through a negative coefficient, reactive power of that sign; the screen used to leave the
      last two out, and an inverter injecting vars raises the voltage too) over V_low, as no
      current is above S/V_low. EXPORT_SCREEN_V is an absolute margin for the rest; the tests
      find the bound conservative without it. Both screens keep every hour the export bound
      cannot place inside the upper limit, as that is where a flow can fail to converge.
    - Thermal, both sides: the lossless apparent flow over V_low, against the 1 pu rating;
      SCREEN_FRAC covers the losses the lossless flow leaves out.

    Each term is at least the earlier screen's (which divided by min(vs, 1), left reactive
    power out of the rise and the negative coefficients out of both), so the candidates now
    hold the old ones: a result the nonlinear flow confirms changes only where the old screen
    missed an hour.
    """
    def pos(a):
        return np.clip(a, 0.0, None)

    gen, load = pos(p), pos(-p)
    dq_up, dq_down = pos(dv_dq), pos(-dv_dq)
    rise = dv_dp @ gen + dv_dp_cross @ load + dq_up @ pos(q) + dq_down @ pos(-q)
    drop = dv_dp @ load + dv_dp_cross @ gen + dq_up @ pos(-q) + dq_down @ pos(q)
    v0 = v_noload_unit[:, None] * vs[None, :]
    v_lo = v0 - drop * ((1.0 + drop_allowance) / v_min)
    v_low = np.clip(v_lo.min(axis=0) - import_screen_v, v_min, 1.0)
    k = 1.0 / v_low
    return vs, v0 + rise * k[None, :], v_lo, k


def outside_voltage_bounds(v_hi: np.ndarray, v_lo: np.ndarray, v_min, v_max: float,
                           import_screen_v: float, export_screen_v: float) -> np.ndarray:
    """(H,) the hours the linear bounds cannot place inside both voltage limits: both screens
    keep them, for an hour outside either limit may not converge (a violation on both sides)
    and below v_min V_low no longer holds. `v_min` is the lower limit, one figure or each check
    point's own (rows,)."""
    low = np.asarray(v_min, dtype=float)
    low = low[:, None] if low.ndim == 1 else low
    return ((v_lo - low).min(axis=0) < import_screen_v) | (v_hi.max(axis=0) > v_max - export_screen_v)


RESOLUTION_MARGINS = ("measured", "fixed")
MARGIN_CHUNK_HOURS = 24 * 30


def resolution_margin(dv_dp: np.ndarray, dv_dq: np.ndarray, n_customers: int) -> tuple[np.ndarray, str]:
    """(rows,) the margin (pu) kept above the lower voltage limit at each check point for what an
    hourly mean hides, and its basis ("measured", or "fixed" with the reason).

    The limit holds for 10-minute means and the studies compute hourly ones. The margin was one
    figure for every point (v_margin_pu); the households' own 10-minute profiles say what it is at
    each (finding P7 of the review of 8-12-2026). For every hour of the pool year, the drop the
    households' 10-minute load causes at the point, through the network's own sensitivities (the
    loads at their power factor), is compared with the drop of that hour's mean: the margin is the
    largest excess of any hour, taken at the lower limit's voltage, where the same power is the most
    current. A point near the transformer gets a small one and the far end of a long feeder a large
    one, as the drop itself is.

    It measures the households' appliances alone: a heat pump's cycling and a charger that starts
    inside an hour are not in the 10-minute pool, and there is no 10-minute solar, so the upper
    limit keeps the fixed margin. A data folder without the pool keeps the fixed margin and says so;
    `voltage_resolution_margin = "fixed"` asks for it."""
    rows = dv_dp.shape[0]
    fixed = np.full(rows, float(A("v_margin_pu")))
    rule = str(A("voltage_resolution_margin"))
    if rule not in RESOLUTION_MARGINS:
        raise ValueError(f"voltage_resolution_margin must be one of {RESOLUTION_MARGINS}, not {rule!r}")
    if rule == "fixed":
        return fixed, "fixed"
    from ..profiles import household

    try:
        load = household.customer_base_load_10min(n_customers)
    except (OSError, ValueError) as err:
        log.warning("the 10-minute household pool cannot be read (%s): the fixed voltage margin is used", err)
        load = None
    if load is None:
        return fixed, "fixed (no 10-minute household profiles in this data folder)"
    tanphi = float(np.tan(np.arccos(A("load_power_factor"))))
    drop = (np.clip(dv_dp, 0.0, None) + np.clip(dv_dq, 0.0, None) * tanphi) \
        * (float(A("household_load_factor")) / float(A("v_min_pu")))               # (rows, C) pu per kW
    hours = load.shape[1] // 6
    excess = np.zeros(rows)
    for h0 in range(0, hours, MARGIN_CHUNK_HOURS):
        h1 = min(h0 + MARGIN_CHUNK_HOURS, hours)
        x = (drop @ load[:, 6 * h0:6 * h1].astype(float)).reshape(rows, h1 - h0, 6)
        excess = np.maximum(excess, (x.max(axis=2) - x.mean(axis=2)).max(axis=1))
    return excess, "measured"


def planning_loading_limit() -> float:
    """The highest loading (%) of a cable or the transformer that every study holds: the rating's
    own limit (thermal_limit_pct), or the DSO's where its criteria keep a margin on the ratings
    (static_max_loading_pct, from its method profile or its study).

    The DSO's limit used to bind its static study alone, so the comparison mixed two things: looking
    hour by hour, and applying a laxer criterion. It is one criterion now (finding P4 of the review of
    8-12-2026), on the export and the import side alike."""
    return min(float(A("thermal_limit_pct")), float(A("static_max_loading_pct")))


def conductor_factor() -> float:
    """What a conductor's resistance at the study's temperature (conductor_temperature_c) is of the
    data sheet's 20 °C value: 1 at 20 °C, 1.16 for aluminium at 60 °C."""
    return 1.0 + float(A("conductor_alpha_per_k")) * (float(A("conductor_temperature_c")) - 20.0)


def study_net():
    """The network every study solves: the one on disk with its cable resistances at the study's
    conductor temperature (finding P9 of the review of 8-12-2026: the resistances were taken at
    20 °C, and where the voltage binds a warm cable carries less). The zero-sequence resistance
    follows, as the unbalanced model derives it from the same conductors. `load_net` reads the file
    each time, so the scaling never compounds; the protection check and the export of the network
    keep `load_net`, the data-sheet values."""
    net = load_net()
    f = conductor_factor()
    if f <= 0.0:
        raise ValueError(f"conductor_temperature_c {A('conductor_temperature_c')} gives a resistance factor of {f:g}")
    if abs(f - 1.0) > 1e-12:
        net.line["r_ohm_per_km"] = net.line["r_ohm_per_km"] * f
        if "r0_ohm_per_km" in net.line.columns:
            net.line["r0_ohm_per_km"] = net.line["r0_ohm_per_km"] * f
    return net


def planning_rise_limit() -> float:
    """The largest voltage rise (pu) new generation may cause at a connection point, over the same
    state without it; 0 when the DSO sets none (static_v_rise_limit_pct) and the voltage band alone
    decides."""
    return max(float(A("static_v_rise_limit_pct")), 0.0) / 100.0


@dataclass(frozen=True)
class Allowance:
    """The brief overloads a DSO admits in the hourly study: `trafo_hours` hours of each weather year
    with the transformer between its loading limit and `trafo_cap` (% of its rating), and
    `line_hours` hours per cable section up to `line_cap`."""
    trafo_hours: int = 0
    trafo_cap: float = 100.0
    line_hours: int = 0
    line_cap: float = 100.0

    @property
    def active(self) -> bool:
        return self.trafo_hours > 0 or self.line_hours > 0

    def as_dict(self) -> dict:
        return {"transformer_hours_per_year": self.trafo_hours, "transformer_cap_pct": self.trafo_cap,
                "cable_hours_per_year": self.line_hours, "cable_cap_pct": self.line_cap}


def overload_allowance() -> Allowance:
    """The DSO's allowance for brief overloads (overload_hours_per_year and its ceiling, and the
    cables' own pair); inactive by default: no hour above the limit.

    A transformer takes an hour a little above its rating without harm, and a criterion of "no hour
    above 100 %" lets one such hour of eleven years decide a connection (finding P8 of the review of
    8-12-2026). What to admit is the DSO's to say, so it is an option of the study and never ours."""
    t, lh = int(A("overload_hours_per_year")), int(A("line_overload_hours_per_year"))
    if t < 0 or lh < 0:
        raise ValueError("overload hours per year cannot be negative")
    return Allowance(t, float(A("overload_cap_pct")), lh, float(A("line_overload_cap_pct")))


class NotRadialError(ValueError):
    """The network has a loop: a section that closes a ring or runs in parallel with another."""


def require_radial(lines: pd.DataFrame) -> None:
    """Refuse a network whose cable table is not a tree. Every bus but the transformer's has one
    section leading to it (`to_bus`); a bus with two has a loop through it. The model takes each
    cable's direction of flow from the customers behind it (`phi`), and a section of a loop has
    none: an overload there would never count as the generation's, and the screens would not see
    it. The network check refuses such an export (importer/validate.py); this is the same rule for
    a network that reached the model another way."""
    to_bus = lines["to_bus"].to_numpy()
    _, first, counts = np.unique(to_bus, return_index=True, return_counts=True)
    if (counts > 1).any():
        twice = [str(to_bus[i]) for i in first[counts > 1]][:5]
        raise NotRadialError(f"the network is not radial: {int((counts - 1).sum())} cable sections close a loop or run "
                             f"in parallel (at bus {', '.join(twice)}). The engine computes radial feeders only: "
                             "open each ring at its normal open point and give cables laid in parallel as one "
                             "section with its `parallel` count (`kapacitet check` on the export says the same)")


def fuse_pct(line_loading: np.ndarray, limit_pct: np.ndarray, fused: np.ndarray) -> np.ndarray:
    """(H,) the highest loading of a section held by its fuse, in % of the fuse's rating: 0 where no
    section is. A fused section's limit is its fuse's share of the cable rating, so loading over
    limit is current over the fuse's."""
    H = line_loading.shape[1]
    if not fused.any():
        return np.zeros(H)
    return 100.0 * (line_loading[fused] / limit_pct[fused, None]).max(axis=0)


def line_limits(lines: pd.DataFrame, line_imax_ka: np.ndarray, thermal_pct: float) -> tuple[np.ndarray, np.ndarray]:
    """Per cable section (pandapower's line order): its loading limit in % of the cable's rating,
    and whether its fuse sets it. A section with a fuse at its sending end (`fuse_a` of the cable
    table: a feeder's head fuse at the substation) carries no more than the fuse's rated current,
    which is below the cable's wherever the fuse protects it; the study's own limit
    (`planning_loading_limit`) holds for every other section, and for a fused one where it is the
    lower of the two."""
    L = len(line_imax_ka)
    limit = np.full(L, float(thermal_pct))
    fused = np.zeros(L, dtype=bool)
    if "fuse_a" in lines.columns:
        for r in lines.itertuples():
            fuse = getattr(r, "fuse_a")
            if fuse is None or not np.isfinite(float(fuse)) or float(fuse) <= 0:
                continue
            i = int(r.line)
            by_fuse = 100.0 * float(fuse) / 1000.0 / float(line_imax_ka[i])
            if by_fuse < limit[i]:
                limit[i], fused[i] = by_fuse, True
    return limit, fused


class NetModel:
    def __init__(self, vm_slack: float | None = None, tap_pos: int | None = None,
                 trafo_type: str | None = None, net=None, tables=None):
        """The model of the data folder's network, or of `net` with its (buses, lines, customers)
        `tables` where both are given: a network the engine extends for a question of its own (a new
        connection point, engine/newpoint.py), already at the study's conductor temperature."""
        if (net is None) != (tables is None):
            raise ValueError("a network of one's own needs both its pandapower net and its tables")
        self.net = study_net() if net is None else net
        if tap_pos is not None:
            self.net.trafo["tap_pos"] = tap_pos
        if trafo_type is not None:
            pp.change_std_type(self.net, 0, trafo_type, element="trafo")
        self.buses, self.lines, self.cust = load_tables() if tables is None else tables
        require_radial(self.lines)
        self.C = len(self.cust)
        self.pf = PowerFlowModel(self.net, self.cust["bus"].to_numpy())
        self.vm_slack = A("mv_voltage_pu") if vm_slack is None else vm_slack
        self.v_max = A("v_max_pu") - A("v_margin_pu")
        self.thermal = planning_loading_limit()

        # Bus rows (pandapower order) used for voltage limits: customer connection points.
        bus_pos = pd.Series(np.arange(len(self.net.bus)), index=self.net.bus.index)
        self.cust_bus_row = bus_pos[self.cust["bus"]].to_numpy()
        self.check_rows = np.unique(self.cust_bus_row)

        # Voltage sensitivity per kW (rows: check buses, cols: customers).
        dv = np.zeros((len(self.net.bus), self.C))
        pos_ns = self.pf.pos_in_ns[self.pf.bus_ppc]
        mask = pos_ns >= 0
        dv[mask] = self.pf.dv_dp[pos_ns[mask]]
        self.dv_dp = np.clip(dv[self.check_rows], 0.0, None)   # negative coefficients clipped (conservative)
        self.dv_dp_cross = np.clip(-dv[self.check_rows], 0.0, None)   # what the clip drops, for the screens
        dq = np.zeros((len(self.net.bus), self.C))
        dq[mask] = self.pf.dv_dq[pos_ns[mask]]
        self.dv_dq = dq[self.check_rows]
        # The lower voltage limit of each check point: the regulation's, plus the margin for what an
        # hourly mean hides there (`resolution_margin`). `v_min` is the lowest of them: the voltage
        # no customer is below while every point is inside its own limit, which is what the screens
        # divide by; a check against the limit reads `v_low`, each point's own.
        self.v_low_margin, self.v_low_basis = resolution_margin(self.dv_dp, self.dv_dq, self.C)
        self.v_low = A("v_min_pu") + self.v_low_margin
        self.v_min = float(self.v_low.min())
        v_nl = np.zeros(len(self.net.bus))
        v_nl[mask] = np.abs(self.pf.w0[pos_ns[mask]])
        # No-load voltage at 1 pu on the MV side. It is exactly linear in the MV voltage (w0 is),
        # so the screens scale it by the voltage of each hour; v_noload is the model's own MV.
        self.v_noload_unit = v_nl[self.check_rows]
        self.v_noload = self.v_noload_unit * self.vm_slack

        # Downstream incidence of customers per line (radial network) and thermal limits in kW.
        parent_line = {int(r.to_bus): int(r.line) for r in self.lines.itertuples()}
        parent_bus = {int(r.to_bus): int(r.from_bus) for r in self.lines.itertuples()}
        L = len(self.lines)
        phi = np.zeros((L, self.C), dtype=np.float32)
        for i, b in enumerate(self.cust["bus"].to_numpy()):
            x = int(b)
            while x in parent_line:
                phi[parent_line[x], i] = 1.0
                x = parent_bus[x]
        self.phi = phi
        line_imax = self.pf.line_imax_ka
        # each cable's rating in kW at the nominal voltage of its own bus (the network's, which is
        # not always 0.4 kV; a figure written by hand here was finding P2 of the review of 8-12-2026)
        self.line_vn_kv = self.net.bus.loc[self.net.line["from_bus"], "vn_kv"].to_numpy(dtype=float)
        # each section's own loading limit, % of its cable's rating: the study's limit, or what its
        # fuse carries where the section has one below that (`line_fused`)
        self.line_limit_pct, self.line_fused = line_limits(self.lines, line_imax, self.thermal)
        self.line_s_max_kw = np.sqrt(3) * self.line_vn_kv * line_imax * 1000.0 * self.line_limit_pct / 100.0
        self.trafo_s_max_kw = self.pf.trafo_sn_mva * 1000.0 * self.thermal / 100.0
        self.dist_m = self.cust["dist_m"].to_numpy()

    @property
    def rise_limit(self) -> float:
        """The DSO's limit on the voltage rise new generation causes (pu), 0 without one; read when
        asked, as it belongs to no precomputed quantity of the model."""
        return planning_rise_limit()

    def _screen_bounds(self, p: np.ndarray, q: np.ndarray, vm_slack
                       ) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """The MV voltage of each hour, the linear bounds both screens judge it by, and 1/V_low:
        `screen_bounds` on this model's sensitivities (the bound is documented there)."""
        vs = slack_per_hour(vm_slack, self.vm_slack, p.shape[1])
        return screen_bounds(self.v_noload_unit, self.dv_dp, self.dv_dp_cross, self.dv_dq, self.v_min,
                             p, q, vs, IMPORT_SCREEN_V)

    @staticmethod
    def _not_finite(p: np.ndarray, q: np.ndarray, vs: np.ndarray) -> np.ndarray:
        """Hours a screen cannot judge, so it keeps them: a NaN passes every comparison."""
        return ~(np.isfinite(p).all(axis=0) & np.isfinite(q).all(axis=0) & np.isfinite(vs))

    def screen_export(self, p_kw: np.ndarray, q_kvar: np.ndarray, screen_v: float = EXPORT_SCREEN_V,
                      screen_frac: float = SCREEN_FRAC, vm_slack=None) -> np.ndarray:
        """Hours that *may* have an export-side violation (conservative linear screen).

        Voltage: no-load voltage plus the rise from every injection that raises it (export, and
        reactive power of the sign that raises the voltage; loads ignored, which can only
        overestimate the rise), over the hour's lower voltage bound. Thermal: apparent power
        from the linear (lossless) active and reactive flows over the same bound. Hours within
        the screening margins of a limit are returned for a full nonlinear check; the bound is
        documented in `screen_bounds` and tested across the MV band. `vm_slack` (scalar or per
        hour, default the model's) is the MV voltage the hours run at; hours with non-finite
        input are always returned.
        """
        p = np.asarray(p_kw, dtype=float)
        q = np.asarray(q_kvar, dtype=float)
        vs, v_hi, v_lo, k = self._screen_bounds(p, q, vm_slack)
        cand = v_hi.max(axis=0) > self.v_max - screen_v
        cand |= outside_voltage_bounds(v_hi, v_lo, self.v_low, self.v_max, IMPORT_SCREEN_V, EXPORT_SCREEN_V)
        pl = self.phi @ p
        ql = self.phi @ q
        sl = np.hypot(pl, ql) / self.line_s_max_kw[:, None] * k[None, :]
        cand |= ((sl > 1.0 - screen_frac) & (pl > 0)).any(axis=0)
        pt, qt = p.sum(axis=0), q.sum(axis=0)
        cand |= (np.hypot(pt, qt) / self.trafo_s_max_kw * k > 1.0 - screen_frac) & (pt > 0)
        cand |= self._not_finite(p, q, vs)
        return np.flatnonzero(cand)

    def _confirm(self, p_kw: np.ndarray, q_kvar: np.ndarray, cand: np.ndarray, vm_slack, side: str) -> np.ndarray:
        """The candidate hours the nonlinear flow confirms on `side`. Non-finite input raises
        ValueError naming the hours of the whole input, not their place among the candidates."""
        if len(cand) == 0:
            return cand
        require_finite(p_kw, q_kvar, vm_slack)
        res = self.solve(p_kw[:, cand], q_kvar[:, cand], at_hours(vm_slack, cand))
        return cand[getattr(self.violations(res, p_kw[:, cand]), side)]

    def export_critical_hours(self, p_kw: np.ndarray, q_kvar: np.ndarray, vm_slack=None) -> np.ndarray:
        """Hours with an export-side violation, found by screening + nonlinear confirmation."""
        return self._confirm(p_kw, q_kvar, self.screen_export(p_kw, q_kvar, vm_slack=vm_slack), vm_slack,
                             "export_side")

    def rise(self, p_kw: np.ndarray, q_kvar: np.ndarray, base_p_kw: np.ndarray, base_q_kvar: np.ndarray,
             vm_slack=None) -> np.ndarray:
        """(H,) the largest rise of a customer's voltage (pu) between two states of the same hours,
        both solved with the nonlinear flow: `p_kw`/`q_kvar` over `base_p_kw`/`base_q_kvar`. An hour
        without an answer in either state is +inf, which every limit fails."""
        a = self.solve(p_kw, q_kvar, vm_slack, flows=False)
        b = self.solve(base_p_kw, base_q_kvar, vm_slack, flows=False)
        d = (np.abs(a.v[self.check_rows]) - np.abs(b.v[self.check_rows])).max(axis=0)
        return np.where(unsolved(a) | unsolved(b) | ~np.isfinite(d), np.inf, d)

    def rise_critical_hours(self, p_kw: np.ndarray, q_kvar: np.ndarray, base_p_kw: np.ndarray,
                            base_q_kvar: np.ndarray, limit_pu: float | None = None, vm_slack=None,
                            screen_v: float = EXPORT_SCREEN_V) -> np.ndarray:
        """Hours in which the state (p, q) raises a customer's voltage more than `limit_pu` (by
        default the model's `rise_limit`) above the same hour of the base state: the DSO's criterion
        on the rise its connections cause, on the hourly record. Empty when there is no limit.

        A linear screen names the candidates: the rise of what the state adds to the base (more
        generation, less load, reactive power of either sign taken as raising), over the hour's lower
        voltage bound, within `screen_v` of the limit; and every hour the linear bounds cannot place
        inside the voltage limits or whose input is not finite. Only those are solved, in both
        states."""
        limit = self.rise_limit if limit_pu is None else float(limit_pu)
        p, q = np.asarray(p_kw, dtype=float), np.asarray(q_kvar, dtype=float)
        if limit <= 0.0:
            return np.zeros(0, dtype=int)
        p0, q0 = np.asarray(base_p_kw, dtype=float), np.asarray(base_q_kvar, dtype=float)
        vs, v_hi, v_lo, k = self._screen_bounds(p, q, vm_slack)
        added = self.dv_dp @ np.abs(p - p0) + np.abs(self.dv_dq) @ np.abs(q - q0)
        cand = (added * k[None, :]).max(axis=0) > limit - screen_v
        cand |= outside_voltage_bounds(v_hi, v_lo, self.v_low, self.v_max, IMPORT_SCREEN_V, EXPORT_SCREEN_V)
        cand |= self._not_finite(p, q, vs) | self._not_finite(p0, q0, vs)
        hours = np.flatnonzero(cand)
        if not len(hours):
            return hours
        require_finite(p, q, vm_slack)
        require_finite(p0, q0, vm_slack)
        rise = self.rise(p[:, hours], q[:, hours], p0[:, hours], q0[:, hours], at_hours(vm_slack, hours))
        return hours[rise > limit + 1e-9]

    def screen_import(self, p_kw: np.ndarray, q_kvar: np.ndarray, screen_v: float = IMPORT_SCREEN_V,
                      screen_frac: float = SCREEN_FRAC, vm_slack=None) -> np.ndarray:
        """Hours that *may* have an import-side violation (conservative linear screen).

        Voltage drop from every injection that lowers the voltage (consumption, and reactive
        power of the sign that lowers it; generation ignored, which can only deepen the drop),
        taken at the lower voltage limit (`screen_bounds`); thermal check on the forward
        (import) apparent power over the hour's lower voltage bound. `vm_slack` as in
        `screen_export`.
        """
        p = np.asarray(p_kw, dtype=float)
        q = np.asarray(q_kvar, dtype=float)
        vs, v_hi, v_lo, k = self._screen_bounds(p, q, vm_slack)
        cand = (v_lo - self.v_low[:, None]).min(axis=0) < screen_v
        cand |= outside_voltage_bounds(v_hi, v_lo, self.v_low, self.v_max, IMPORT_SCREEN_V, EXPORT_SCREEN_V)
        pl = self.phi @ p
        ql = self.phi @ q
        sl = np.hypot(pl, ql) / self.line_s_max_kw[:, None] * k[None, :]
        cand |= ((sl > 1.0 - screen_frac) & (pl < 0)).any(axis=0)
        pt, qt = p.sum(axis=0), q.sum(axis=0)
        cand |= (np.hypot(pt, qt) / self.trafo_s_max_kw * k > 1.0 - screen_frac) & (pt < 0)
        cand |= self._not_finite(p, q, vs)
        return np.flatnonzero(cand)

    def import_critical_hours(self, p_kw: np.ndarray, q_kvar: np.ndarray, vm_slack=None) -> np.ndarray:
        return self._confirm(p_kw, q_kvar, self.screen_import(p_kw, q_kvar, vm_slack=vm_slack), vm_slack,
                             "import_side")

    # --------------------------------------------------------------------------------- solving
    def solve(self, p_kw: np.ndarray, q_kvar: np.ndarray, vm_slack=None, flows: bool = True,
              strict: bool = False) -> PFResult:
        """Nonlinear power flow of H hours. Non-finite input raises ValueError naming the hours;
        `strict` raises PowerFlowNotConverged where an hour did not converge (the validation
        stage and the tests), otherwise such an hour is a violation in `violations`."""
        p = np.asarray(p_kw, dtype=float)
        q = np.asarray(q_kvar, dtype=float)
        vs = self.vm_slack if vm_slack is None else vm_slack
        require_finite(p, q, vs)
        return self.pf.solve_chunked(p, q, vs, flows=flows, strict=strict)

    def violations(self, res: PFResult, p_kw: np.ndarray | None = None, tol_v: float = 1e-6,
                   tol_pct: float = 1e-4) -> Violations:
        """Limit violations per operating point. `p_kw` (C, H) gives flow directions on cables.

        An hour without a converged, finite answer is a violation of every kind (`nonconverged`)."""
        vm = np.abs(res.v[self.check_rows])
        vmax, vmin = vm.max(axis=0), vm.min(axis=0)
        over_line = res.line_loading > self.line_limit_pct[:, None] + tol_pct            # (L, H)
        mll = res.line_loading.max(axis=0)
        if p_kw is not None:
            toward_sub = (self.phi @ np.asarray(p_kw, dtype=float)) > 0  # (L, H)
            line_rev = (over_line & toward_sub).any(axis=0)
        else:
            line_rev = over_line.any(axis=0) & (res.trafo_p_mw < 0)
        trafo_over = res.trafo_loading > self.thermal + tol_pct
        return Violations(
            over_v=vmax > self.v_max + tol_v,
            under_v=(vm < self.v_low[:, None] - tol_v).any(axis=0),
            line=over_line.any(axis=0),
            trafo=trafo_over,
            line_rev=line_rev,
            trafo_rev=trafo_over & (res.trafo_p_mw < 0),
            vmax=vmax, vmin=vmin, max_line_loading=mll, trafo_loading=res.trafo_loading,
            nonconverged=unsolved(res), fuse_pct=fuse_pct(res.line_loading, self.line_limit_pct, self.line_fused),
        )

    def side_elements(self, res: PFResult, p_kw: np.ndarray, side: str, tol_v: float = 1e-6,
                      tol_pct: float = 1e-4) -> dict:
        """Per element, the limits `side` ("export" or "import") breaks in each hour, and how far.

        Returns {"bus": (B, H) bool, "v": (B, H) pu, "line": (L, H) bool, "loading": (L, H) %,
        "trafo": (H,) bool, "trafo_loading": (H,) %, "nonconverged": (H,) bool}, with the same
        tolerances and flow directions as `violations` (the export side: overvoltage and overloads
        with power towards the substation; the import side: undervoltage and forward overloads)."""
        vm = np.abs(res.v[self.check_rows])
        over_line = res.line_loading > self.line_limit_pct[:, None] + tol_pct
        toward_sub = (self.phi @ np.asarray(p_kw, dtype=float)) > 0
        trafo_over = res.trafo_loading > self.thermal + tol_pct
        if side == "export":
            bus = vm > self.v_max + tol_v
            line = over_line & toward_sub
            trafo = trafo_over & (res.trafo_p_mw < 0)
        else:
            bus = vm < self.v_low[:, None] - tol_v
            line = over_line & ~toward_sub
            trafo = trafo_over & ~(res.trafo_p_mw < 0)
        return {"bus": bus, "v": vm, "line": line, "loading": res.line_loading, "trafo": trafo,
                "trafo_loading": res.trafo_loading, "nonconverged": unsolved(res)}

    def brief_overloads(self, res: PFResult, p_kw: np.ndarray, side: str,
                        allowance: Allowance | None = None) -> np.ndarray:
        """(H,) bool: the hours of `res` whose every breach on `side` is a brief overload the DSO
        admits (`overload_allowance`); all False without an allowance.

        `res` must hold every hour of ONE weather year that breaks a limit on that side (the whole
        year, or the hours a screen names): the hours are counted per element over it. An element
        whose hours above its limit are more than its allowance has none admitted; an hour above
        the ceiling, an hour that breaks the voltage, one without an answer and a section held by
        its fuse are never admitted."""
        al = overload_allowance() if allowance is None else allowance
        H = res.v.shape[1]
        if not al.active or H == 0:
            return np.zeros(H, dtype=bool)
        el = self.side_elements(res, p_kw, side)
        hard = el["bus"].any(axis=0) | el["nonconverged"]
        t_over = el["trafo"]
        t_admit = t_over & (el["trafo_loading"] <= al.trafo_cap + 1e-9) & (int(t_over.sum()) <= al.trafo_hours)
        l_over = el["line"]
        l_admit = (l_over & (el["loading"] <= al.line_cap + 1e-9) & ~self.line_fused[:, None]
                   & (l_over.sum(axis=1) <= al.line_hours)[:, None])
        breach = hard | (t_over & ~t_admit) | (l_over & ~l_admit).any(axis=0)
        return (t_over | l_over.any(axis=0)) & ~breach

    def beyond_allowance(self, p_kw: np.ndarray, q_kvar: np.ndarray, hours: np.ndarray, side: str,
                         vm_slack=None) -> np.ndarray:
        """Of `hours`, every hour of ONE weather year that breaks a limit on `side` ("export" or
        "import"), those that still count once the DSO's brief overloads are admitted: `hours`
        itself without an allowance."""
        al = overload_allowance()
        hours = np.asarray(hours, dtype=int)
        if not al.active or len(hours) == 0:
            return hours
        p, q = np.asarray(p_kw, dtype=float)[:, hours], np.asarray(q_kvar, dtype=float)[:, hours]
        ok = self.brief_overloads(self.solve(p, q, at_hours(vm_slack, hours)), p, side, al)
        return hours[~ok]

    def worsened(self, res: PFResult, p_kw: np.ndarray, ref: PFResult, ref_p_kw: np.ndarray, side: str,
                 tol_v: float = 1e-6, tol_pct: float = 1e-4, deeper_v: float = 1e-7,
                 deeper_pct: float = 1e-5) -> np.ndarray:
        """(H,) bool: the hours where the state `res` breaks a limit of `side` that the reference
        `ref` does not, or breaks one the reference already breaks by more (voltage further out,
        loading higher), element by element. An hour without an answer is always worse.

        An hour the reference already breaks is not exempt: an applicant who adds a violation at
        another bus or cable, or deepens the existing one, still fails it. `tol_v`/`tol_pct` are the
        limits' tolerances as in `violations`; `deeper_v`/`deeper_pct` how much further out counts
        as deeper, above the solver's own noise between two solves of one hour (`ACCEPT_TOL`)."""
        a = self.side_elements(res, p_kw, side, tol_v, tol_pct)
        b = self.side_elements(ref, ref_p_kw, side, tol_v, tol_pct)
        sign = 1.0 if side == "export" else -1.0         # export: higher voltage is worse
        dv = sign * (a["v"] - b["v"]) > deeper_v
        dl = a["loading"] - b["loading"] > deeper_pct
        dt = a["trafo_loading"] - b["trafo_loading"] > deeper_pct
        bus = a["bus"] & (~b["bus"] | dv)
        line = a["line"] & (~b["line"] | dl)
        trafo = a["trafo"] & (~b["trafo"] | dt)
        return bus.any(axis=0) | line.any(axis=0) | trafo | a["nonconverged"]


def standard_neighbours(net) -> dict[str, dict | None]:
    """pandapower's standard transformers just below and just above the network's own, for the same
    voltages: {"smaller": {"std_type", "sn_mva"} | None, "larger": ... | None}. Swapping in a unit
    of other voltages is not a rating change but another network, and its power flow has no
    solution."""
    import pandapower as pp

    t = net.trafo.iloc[0]
    try:
        types = pp.available_std_types(net, element="trafo")
    except Exception:  # noqa: BLE001 - a network without the standard library: nothing to compare with
        return {"smaller": None, "larger": None}
    same = types[(abs(types["vn_hv_kv"] - float(t["vn_hv_kv"])) < 1e-6)
                 & (abs(types["vn_lv_kv"] - float(t["vn_lv_kv"])) < 1e-6)].sort_values("sn_mva")
    own = float(t["sn_mva"])

    def unit(rows) -> dict | None:
        return None if rows.empty else {"std_type": str(rows.index[0]), "sn_mva": float(rows.iloc[0]["sn_mva"])}

    return {"smaller": unit(same[same["sn_mva"] < own - 1e-9].iloc[::-1]),
            "larger": unit(same[same["sn_mva"] > own + 1e-9])}


@memo(maxsize=4)
def get_model(vm_slack: float | None = None, tap_pos: int | None = None, trafo_type: str | None = None) -> NetModel:
    return NetModel(vm_slack=vm_slack, tap_pos=tap_pos, trafo_type=trafo_type)
