"""Unbalanced network model: the same contract as `NetModel`, one voltage per phase.

`hosting.py` only asks a model for `C`, `solve`, `violations` and `export_critical_hours`,
so this class is a drop-in replacement and the capacity calculation can be run either way
and the two compared. Everything the balanced model checks on one voltage per bus is
checked here on three, and the limits that matter per conductor are checked per conductor.

The screens keep the invariant of the balanced ones: they may return an hour that turns out
fine, never skip one that violates. Each phase is screened on its own, counting only the
terms that can push that phase towards its limit, and `tests/test_network_model3ph.py`
hunts for a counterexample over random adoption patterns.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandapower as pp
import pandas as pd

from ..cache import memo
from ..config import A
from ..grid.builder import load_tables
from ..paths import processed
from .netmodel import (Violations, at_hours, fuse_pct, line_limits, outside_voltage_bounds, planning_loading_limit,
                       screen_bounds, slack_per_hour, study_net, unsolved)
from .phases import THREE_PHASE, phase_of
from .powerflow import require_finite
from .powerflow3ph import A_OP, PF3Result, PowerFlow3Ph


# The unbalanced screens keep wider margins than the balanced ones: one phase can carry a
# single-phase house's whole current, and the neutral shift moves the other phases.
IMPORT_SCREEN_V_3PH = 0.012    # pu, absolute margin of the import voltage screen
EXPORT_SCREEN_V_3PH = 0.010    # pu, absolute margin of the export voltage screen


def inverter_kw() -> np.ndarray | None:
    """AC rating of each customer's PV, or None when the profiles have not been built."""
    path = processed("pv", "roofs.parquet")
    if not path.exists():
        return None
    roofs = pd.read_parquet(path).sort_values("cid")
    return roofs["inverter_kw"].to_numpy()


@dataclass
class Unbalance:
    """What only the unbalanced model can say."""

    worst_pct: np.ndarray        # (H,) voltage unbalance factor, percent
    neutral_a: np.ndarray        # (H,) largest neutral current, amperes
    over_limit: np.ndarray       # (H,) bool, above the EN 50160 unbalance limit


class NetModel3Ph:
    def __init__(self, phase: np.ndarray | None = None, rule: str | None = None,
                 vm_slack: float | None = None, tap_pos: int | None = None,
                 trafo_type: str | None = None):
        self.net = study_net()
        if tap_pos is not None:
            self.net.trafo["tap_pos"] = tap_pos
        if trafo_type is not None:
            pp.change_std_type(self.net, 0, trafo_type, element="trafo")
        self.buses, self.lines, self.cust = load_tables()
        self.C = len(self.cust)
        self.pf = PowerFlow3Ph(self.net, self.cust["bus"].to_numpy())
        self.phase = phase_of(self.cust, inverter_kw(), rule) if phase is None else np.asarray(phase)
        if len(self.phase) != self.C:
            raise ValueError("one phase per customer is required")

        self.vm_slack = A("mv_voltage_pu") if vm_slack is None else vm_slack
        self.v_max = A("v_max_pu") - A("v_margin_pu")
        self.thermal = planning_loading_limit()
        self.unbalance_limit = A("vuf_limit_pct")      # negative over positive sequence

        # Voltage is checked on all three phases of every customer bus.
        bus_pos = pd.Series(np.arange(len(self.net.bus)), index=self.net.bus.index)
        self.cust_bus_row = bus_pos[self.cust["bus"]].to_numpy()
        buses = np.unique(self.cust_bus_row)
        self.check_buses = buses
        self.check_rows = (3 * buses[:, None] + np.arange(3)).ravel()
        # each check point's own lower limit, as the balanced model has it (netmodel.resolution_margin):
        # the margin of a bus, on each of its three phases. The margin comes from sensitivities at
        # 1 pu, so the balanced model at any MV voltage has it.
        from .netmodel import get_model

        balanced = get_model(tap_pos=tap_pos, trafo_type=trafo_type)
        by_bus = dict(zip(balanced.check_rows.tolist(), balanced.v_low_margin.tolist()))
        self.v_low_margin = np.repeat([by_bus[int(b)] for b in buses], 3)
        self.v_low_basis = balanced.v_low_basis
        self.v_low = A("v_min_pu") + self.v_low_margin
        self.v_min = float(self.v_low.min())

        self._build_sensitivities()
        self._build_incidence()
        self.dist_m = self.cust["dist_m"].to_numpy()

    # ---------------------------------------------------------------------- linear model
    def _customer_columns(self) -> np.ndarray:
        """Column of Z for each customer, in the frame of each row's own phase, averaged over
        phases for three-phase services.

        A kW injected on phase a draws a current in phase with a's voltage; the voltage it moves
        on phase b is Z_ba times that current, read along b's voltage. So the column is turned by
        the angle between the two no-load voltages (120 degrees across phases, plus the
        transformer's shift on both): the real part is then the change in b's voltage magnitude
        per kW, the imaginary part per kvar. Without the turn, the real part of a cross-phase
        entry is the wrong projection, and the neutral shift a single-phase house causes on the
        other two phases (a rise under load, a drop under generation) is lost from the screens."""
        pf = self.pf
        w = -(pf.Z @ (pf.Yns @ np.array([1.0, A_OP ** 2, A_OP])))      # no-load voltage at 1 pu
        turn = np.exp(1j * np.angle(w))
        cols = np.zeros((len(pf.ns), self.C), dtype=complex)
        single = self.phase >= 0
        if single.any():
            rows = pf.pos_in_ns[3 * pf.customer_ppc[single] + self.phase[single]]
            cols[:, single] = pf.Z[:, rows] * turn[rows][None, :]
        if (~single).any():
            idx = np.flatnonzero(~single)
            for ph in range(3):
                rows = pf.pos_in_ns[3 * pf.customer_ppc[idx] + ph]
                cols[:, idx] += pf.Z[:, rows] * turn[rows][None, :] / 3.0
        return cols / turn[:, None]

    def _build_sensitivities(self) -> None:
        pf = self.pf
        cols = self._customer_columns() / (1000.0 * pf.base_mva)
        n = 3 * pf.n_bus
        dv = np.zeros((n, self.C))
        dq = np.zeros((n, self.C))
        rows_ns = pf.ns
        dv[rows_ns] = cols.real
        dq[rows_ns] = cols.imag
        # map from ppc rows to pandapower bus rows, then keep the checked ones
        order = (3 * pf.bus_ppc[:, None] + np.arange(3)).ravel()
        self.dv_dp = np.clip(dv[order][self.check_rows], 0.0, None)   # conservative
        self.dv_dp_cross = np.clip(-dv[order][self.check_rows], 0.0, None)   # the neutral shift, for the screens
        self.dv_dq = dq[order][self.check_rows]

        self.v_noload = self._no_load_voltage()
        self.v_noload_unit = self.v_noload / self.vm_slack

    def _no_load_voltage(self) -> np.ndarray:
        """Voltage magnitude with nothing connected, per checked bus and phase."""
        res = self.pf.solve(np.zeros((self.C, 1)), None, self.phase, self.vm_slack, flows=False)
        return res.vm[self.check_rows, 0]

    def _build_incidence(self) -> None:
        """Downstream customers per line, split by the phase they sit on."""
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
        # share of each customer's power that lands on each phase
        share = np.zeros((3, self.C))
        for ph in range(3):
            share[ph] = (self.phase == ph).astype(float)
        share += (self.phase == THREE_PHASE).astype(float) / 3.0
        self.phase_share = share
        self.phi_phase = np.stack([phi * share[ph] for ph in range(3)])      # (3, L, C)

        imax = self.pf.line_imax_ka
        # at the nominal voltage of each cable's own bus, as netmodel.NetModel rates them
        line_vn_kv = self.net.bus.loc[self.net.line["from_bus"], "vn_kv"].to_numpy(dtype=float)
        # each section's own limit: the study's, or its fuse's where it has one (netmodel.line_limits);
        # a fuse is per phase, as the loading of this model is
        self.line_limit_pct, self.line_fused = line_limits(self.lines, imax, self.thermal)
        three_phase_kva = np.sqrt(3) * line_vn_kv * imax * 1000.0 * self.line_limit_pct / 100.0
        self.line_s_max_kw = three_phase_kva
        self.line_s_max_phase_kw = three_phase_kva / 3.0
        self.trafo_s_max_kw = self.pf.trafo_sn_mva * 1000.0 * self.thermal / 100.0
        self.trafo_s_max_phase_kw = self.trafo_s_max_kw / 3.0

    # ------------------------------------------------------------------------- screening
    def _phase_flows(self, p: np.ndarray, q: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Linear per-phase line flows, shape (3, L, H)."""
        return (np.einsum("plc,ch->plh", self.phi_phase, p),
                np.einsum("plc,ch->plh", self.phi_phase, q))

    def _screen_bounds(self, p: np.ndarray, q: np.ndarray, vm_slack):
        """As `NetModel._screen_bounds`, per phase: `netmodel.screen_bounds` on the per-phase
        sensitivities, with this model's own import margin in V_low."""
        vs = slack_per_hour(vm_slack, self.vm_slack, p.shape[1])
        return screen_bounds(self.v_noload_unit, self.dv_dp, self.dv_dp_cross, self.dv_dq, self.v_min,
                             p, q, vs, IMPORT_SCREEN_V_3PH)

    @staticmethod
    def _not_finite(p: np.ndarray, q: np.ndarray, vs: np.ndarray) -> np.ndarray:
        return ~(np.isfinite(p).all(axis=0) & np.isfinite(q).all(axis=0) & np.isfinite(vs))

    def screen_export(self, p_kw: np.ndarray, q_kvar: np.ndarray, screen_v: float = EXPORT_SCREEN_V_3PH,
                      screen_frac: float = 0.08, vm_slack=None) -> np.ndarray:
        """Hours that may have an export-side violation. Never skips one that has; keeps every
        hour with non-finite input. `vm_slack` (scalar or per hour) as in `NetModel.screen_export`."""
        p = np.asarray(p_kw, dtype=float)
        q = np.asarray(q_kvar, dtype=float)
        vs, v_hi, v_lo, k = self._screen_bounds(p, q, vm_slack)
        cand = v_hi.max(axis=0) > self.v_max - screen_v
        cand |= outside_voltage_bounds(v_hi, v_lo, self.v_low, self.v_max, IMPORT_SCREEN_V_3PH,
                                       EXPORT_SCREEN_V_3PH)
        pl, ql = self._phase_flows(p, q)
        sl = np.hypot(pl, ql) / self.line_s_max_phase_kw[None, :, None] * k[None, None, :]
        cand |= ((sl > 1.0 - screen_frac) & (pl > 0)).any(axis=(0, 1))
        pt = self.phase_share @ p
        qt = self.phase_share @ q
        st = np.hypot(pt, qt) / self.trafo_s_max_phase_kw * k[None, :]
        cand |= ((st > 1.0 - screen_frac) & (pt > 0)).any(axis=0)
        cand |= self._not_finite(p, q, vs)
        return np.flatnonzero(cand)

    def screen_import(self, p_kw: np.ndarray, q_kvar: np.ndarray, screen_v: float = IMPORT_SCREEN_V_3PH,
                      screen_frac: float = 0.08, vm_slack=None) -> np.ndarray:
        p = np.asarray(p_kw, dtype=float)
        q = np.asarray(q_kvar, dtype=float)
        vs, v_hi, v_lo, k = self._screen_bounds(p, q, vm_slack)
        cand = (v_lo - self.v_low[:, None]).min(axis=0) < screen_v
        cand |= outside_voltage_bounds(v_hi, v_lo, self.v_low, self.v_max, IMPORT_SCREEN_V_3PH,
                                       EXPORT_SCREEN_V_3PH)
        pl, ql = self._phase_flows(p, q)
        sl = np.hypot(pl, ql) / self.line_s_max_phase_kw[None, :, None] * k[None, None, :]
        cand |= ((sl > 1.0 - screen_frac) & (pl < 0)).any(axis=(0, 1))
        pt = self.phase_share @ p
        qt = self.phase_share @ q
        st = np.hypot(pt, qt) / self.trafo_s_max_phase_kw * k[None, :]
        cand |= ((st > 1.0 - screen_frac) & (pt < 0)).any(axis=0)
        cand |= self._not_finite(p, q, vs)
        return np.flatnonzero(cand)

    def _confirm(self, p_kw: np.ndarray, q_kvar: np.ndarray, cand: np.ndarray, vm_slack, side: str) -> np.ndarray:
        """As `NetModel._confirm`: the candidates the nonlinear flow confirms on `side`."""
        if len(cand) == 0:
            return cand
        require_finite(p_kw, q_kvar, vm_slack)
        res = self.solve(p_kw[:, cand], q_kvar[:, cand], at_hours(vm_slack, cand))
        return cand[getattr(self.violations(res, p_kw[:, cand]), side)]

    def export_critical_hours(self, p_kw: np.ndarray, q_kvar: np.ndarray, vm_slack=None) -> np.ndarray:
        return self._confirm(p_kw, q_kvar, self.screen_export(p_kw, q_kvar, vm_slack=vm_slack), vm_slack,
                             "export_side")

    def import_critical_hours(self, p_kw: np.ndarray, q_kvar: np.ndarray, vm_slack=None) -> np.ndarray:
        return self._confirm(p_kw, q_kvar, self.screen_import(p_kw, q_kvar, vm_slack=vm_slack), vm_slack,
                             "import_side")

    # --------------------------------------------------------------------------- solving
    def solve(self, p_kw: np.ndarray, q_kvar: np.ndarray, vm_slack=None, flows: bool = True,
              strict: bool = False) -> PF3Result:
        """As `NetModel.solve`: non-finite input raises ValueError, `strict` raises on an hour
        that did not converge."""
        p = np.asarray(p_kw, dtype=float)
        q = np.asarray(q_kvar, dtype=float)
        vs = self.vm_slack if vm_slack is None else vm_slack
        require_finite(p, q, vs)
        return self.pf.solve_chunked(p, q, self.phase, vs, flows=flows, strict=strict)

    def violations(self, res: PF3Result, p_kw: np.ndarray | None = None, tol_v: float = 1e-6,
                   tol_pct: float = 1e-4) -> Violations:
        vm = res.vm[self.check_rows]
        vmax, vmin = vm.max(axis=0), vm.min(axis=0)
        over_line = res.line_loading > self.line_limit_pct[:, None] + tol_pct
        if p_kw is not None:
            toward_sub = (self.phi @ np.asarray(p_kw, dtype=float)) > 0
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
            vmax=vmax, vmin=vmin,
            max_line_loading=res.line_loading.max(axis=0),
            trafo_loading=res.trafo_loading,
            nonconverged=unsolved(res), fuse_pct=fuse_pct(res.line_loading, self.line_limit_pct, self.line_fused),
        )

    def unbalance(self, res: PF3Result) -> Unbalance:
        """Unbalance factor and neutral current, which the balanced model cannot report."""
        worst = res.unbalance_pct[self.check_buses].max(axis=0)
        return Unbalance(worst_pct=worst,
                         neutral_a=res.i_neutral_ka.max(axis=0) * 1000.0,
                         over_limit=worst > self.unbalance_limit)


@memo(maxsize=4)
def get_model3ph(rule: str | None = None, vm_slack: float | None = None,
                 tap_pos: int | None = None, trafo_type: str | None = None) -> NetModel3Ph:
    return NetModel3Ph(rule=rule, vm_slack=vm_slack, tap_pos=tap_pos, trafo_type=trafo_type)
