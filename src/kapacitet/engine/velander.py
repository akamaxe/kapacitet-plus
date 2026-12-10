"""A DSO's static study of consumption by Velander's formula, reproduced (task 2.5 of the technical
review of 14-11-2026 and V3 of the review of 8-12-2026: "compare with their method for real").

A Swedish DSO's network information system sizes a low-voltage network section by section: the peak
a section carries is Velander's estimate for the customers behind it,

    P = k1 · W + k2 · √W        (W: their annual energy, kWh; P: kW),

so a section that feeds many customers is credited with their diversity and a service cable with
none. The voltage drop at a connection point is then the sum of the drops of the sections on its
path, each at its own peak, and a new load is added on every section it passes at the share of its
rating the DSO counts (static_ev_coincidence for a charger). That sum is no power flow: the
sections' peaks do not happen in the same hour. It is the method as it is used, and it is the safe
side of one.

This module computes exactly that, on the network model's own cables and transformer, at nominal
voltage as such a system does:

- `sweep`: every section's and the transformer's peak, loading and the voltage at every connection
  point, for the customers' annual energies and any added load;
- `import_adopters`: how many new devices, house after house, the method admits before a section's
  loading, the transformer's or a point's voltage passes the limits the other studies hold too.

The constants are the DSO's (static_velander_k1 and _k2, which have no default); config/
assumptions.toml carries two published pairs for houses with and without electric heating
(velander_k1/_k2 and velander_elvarme_k1/_k2), which the interface offers as a starting point.
"""

from __future__ import annotations

import numpy as np

from ..config import A

RULES = ("hourly_peak", "velander")


def rule() -> str:
    """How the static study of consumption takes the existing load: the model's own peak hour
    ("hourly_peak", the default) or Velander's formula on the customers' annual energy."""
    r = str(A("static_consumption_rule"))
    if r not in RULES:
        raise ValueError(f"static_consumption_rule must be one of {RULES}, not {r!r}")
    return r


def constants() -> tuple[float, float]:
    """The DSO's Velander constants (kW/kWh and kW/√kWh); they have no default, so the rule without
    them is an error that says so."""
    k1, k2 = float(A("static_velander_k1")), float(A("static_velander_k2"))
    if k1 <= 0.0 and k2 <= 0.0:
        raise ValueError("the Velander rule needs the DSO's constants (static_velander_k1 and static_velander_k2): "
                         "they have no default")
    if k1 < 0.0 or k2 < 0.0:
        raise ValueError("Velander's constants cannot be negative")
    return k1, k2


def peak_kw(energy_kwh, k1: float, k2: float):
    """Velander's peak (kW) of a group with annual energy `energy_kwh` (a number or an array)."""
    w = np.clip(np.asarray(energy_kwh, dtype=float), 0.0, None)
    return k1 * w + k2 * np.sqrt(w)


def annual_energy(year: int | None = None, hp=None, ev=None) -> np.ndarray:
    """(C,) each customer's annual energy (kWh) with today's heat pumps and EVs and no solar, in the
    reference year: what a DSO reads off its billing."""
    from ..config import settings
    from . import hosting
    from .scenario import customers

    C = len(customers())
    if hp is None or ev is None:
        from .run import background_masks

        bg_hp, bg_ev = background_masks(C)
        hp, ev = (bg_hp if hp is None else hp), (bg_ev if ev is None else ev)
    y = settings().reference_year if year is None else int(year)
    p, _ = hosting.consumption_state(y, hp, ev)
    return (-p).sum(axis=1)


def _impedances(model) -> dict:
    """The sections' and the transformer's impedance as the drop they cause: pu of the nominal
    voltage per kW and per kvar through them."""
    net = model.net
    line = net.line
    r = (line["r_ohm_per_km"] * line["length_km"] / line["parallel"]).to_numpy(dtype=float)
    x = (line["x_ohm_per_km"] * line["length_km"] / line["parallel"]).to_numpy(dtype=float)
    vn2 = (model.line_vn_kv * 1000.0) ** 2
    t = net.trafo.iloc[0]
    sn_kva = float(t["sn_mva"]) * 1000.0
    vkr, vk = float(t["vkr_percent"]) / 100.0, float(t["vk_percent"]) / 100.0
    return {"r": r * 1000.0 / vn2, "x": x * 1000.0 / vn2,
            "rt": vkr / sn_kva, "xt": float(np.sqrt(max(vk * vk - vkr * vkr, 0.0))) / sn_kva}


def sweep(model, energy_kwh: np.ndarray, k1: float, k2: float, extra_kw: np.ndarray | None = None) -> dict:
    """The Velander study of `model`'s network for the customers' annual energies (C,) and, per
    column, an added load `extra_kw` (C,) or (C, n) in kW, which rides every section of its path
    at full value.

    Returns, with one column per case: "section_kw" (L, n) and "trafo_kw" (n,) the peaks,
    "section_loading_pct" (L, n) and "trafo_loading_pct" (n,) against the ratings, "v" (rows, n)
    the voltage (pu) at the model's check points, and "ok" (n,) whether every section is within
    its limit (its fuse's where it has one), the transformer within the loading limit and every
    point at or above its lower voltage limit."""
    energy = np.asarray(energy_kwh, dtype=float)
    extra = np.zeros((model.C, 1)) if extra_kw is None else np.asarray(extra_kw, dtype=float)
    extra = extra[:, None] if extra.ndim == 1 else extra
    phi = model.phi.astype(float)                                   # (L, C): customers behind each section
    section = peak_kw(phi @ energy, k1, k2)[:, None] + phi @ extra  # (L, n)
    trafo = peak_kw(energy.sum(), k1, k2) + extra.sum(axis=0)       # (n,)
    cosphi = float(A("load_power_factor"))
    tanphi = float(np.tan(np.arccos(cosphi)))
    z = _impedances(model)
    line_kva = np.sqrt(3) * model.line_vn_kv * model.pf.line_imax_ka * 1000.0
    section_pct = 100.0 * (section / cosphi) / line_kva[:, None]
    trafo_pct = 100.0 * (trafo / cosphi) / (model.pf.trafo_sn_mva * 1000.0)
    # the drop on each section at its own peak, summed along the path of each check point: the
    # sections on the path of a point are those behind which one of its customers sits
    drop_s = (z["r"] + z["x"] * tanphi)[:, None] * section          # (L, n) pu
    first = {int(row): i for i, row in reversed(list(enumerate(model.cust_bus_row)))}
    path = np.stack([phi[:, first[int(row)]] for row in model.check_rows])           # (rows, L)
    drop = path @ drop_s + ((z["rt"] + z["xt"] * tanphi) * trafo)[None, :]
    v = model.v_noload_unit[:, None] * float(model.vm_slack) - drop
    ok = ((section_pct <= model.line_limit_pct[:, None] + 1e-6).all(axis=0)
          & (trafo_pct <= model.thermal + 1e-6) & (v >= model.v_low[:, None] - 1e-9).all(axis=0))
    return {"section_kw": section, "trafo_kw": trafo, "section_loading_pct": section_pct,
            "trafo_loading_pct": trafo_pct, "v": v, "ok": ok}


def binding(model, result: dict, col: int) -> str | None:
    """What column `col` of a sweep breaks first in the order a planner reads them: the
    transformer, a cable (or its fuse), the voltage; None when it breaks nothing."""
    if result["trafo_loading_pct"][col] > model.thermal + 1e-6:
        return "transformer"
    if (result["section_loading_pct"][:, col] > model.line_limit_pct + 1e-6).any():
        return "cable"
    if (result["v"][:, col] < model.v_low - 1e-9).any():
        return "voltage"
    return None


def import_adopters(model, new: np.ndarray, device_kw: np.ndarray, energy_kwh: np.ndarray | None = None) -> dict:
    """How many of the houses `new`, one after another, the DSO's Velander study admits a device
    of `device_kw` (C,) kW at (the charger at the share of its rating the DSO counts; the caller
    applies it): {"adopters", "binding": what the next one breaks or None, "today_ok": whether
    the network passes with nobody added, "k1", "k2"}. -1 adopters when today's network already
    fails the method."""
    k1, k2 = constants()
    energy = annual_energy() if energy_kwh is None else np.asarray(energy_kwh, dtype=float)
    new = np.asarray(new, dtype=int)
    n = len(new)
    extra = np.zeros((model.C, n + 1))
    for m in range(1, n + 1):
        extra[new[:m], m] = np.asarray(device_kw, dtype=float)[new[:m]]
    res = sweep(model, energy, k1, k2, extra)
    bad = np.flatnonzero(~res["ok"])
    count = int(bad[0] - 1) if len(bad) else n
    return {"adopters": count, "today_ok": bool(res["ok"][0]),
            "binding": binding(model, res, int(bad[0])) if len(bad) else None, "k1": k1, "k2": k2}
