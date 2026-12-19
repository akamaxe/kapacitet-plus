"""A connection with conditions: the room each hour leaves it, what holds it back there, and what that
comes to over the weather record (the connection study a developer and its lender read).

engine/newpoint.py finds the largest size a new connection point takes in every hour of the weather
record: its firm size. Above it a connection can still be offered with conditions, the grid company
limiting it in the hours the grid has no room for it. How much it would be held back is the figure a
lender asks for before it finances the project, so it is found here hour by hour and verified:

- `room_year`: one weather year at one end of the MV band. The linear room is the first estimate;
  request._verify_export / _verify_import check every hour the screens keep with the nonlinear power
  flow and cut the room where it breaks a limit; then every hour still held back is searched upwards
  (`REFINE` halvings) to the largest power that breaks nothing the grid without the point does not
  break. The linear room is no bound either way: on the 20 kV example it held a 5 MW solar farm back
  12 % more energy than the grid does (2025, at 1.04 pu), and three to four times more at the other
  end of the band. The search starts from a state that holds and only keeps states that hold, so the room
  it gives is never above the grid's. It also says, for each hour held back, the limit a little more
  power would break first (`cause`).
- `summarise`: those hours as the report says them: per weather year, how many hours and how much
  energy, the worst year in ten, when in the year and the day, how deep and how long, what limits it,
  how much a smaller connection or a margin kept by the grid company changes it, and what the energy
  held back is worth at the day-ahead prices of the years that have them.

The room of an hour is what the point may use at the size searched (`cap`, above the size asked, so
the sizes up to it and a margin can be read from the same hours). A smaller connection is held back
only in the hours a larger one is, and by no more than the room leaves it, so every size up to `cap`
is read from the same verified hours.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

REFINE = 10          # halvings of the search upwards in an hour held back: (want − room) / 1024
TOL = 1e-3           # kW: below this nothing is held back
CAP_FACTOR = 1.25    # the size searched, over the size asked: sizes and margins up to it are read
MARGINS = (5.0, 10.0, 20.0)                 # % of the room the grid company might keep back
LOSS_TARGETS = (0.5, 1.0, 2.0, 5.0, 10.0)   # % of the energy: the largest size that loses no more
DEPTH_EDGES = (25.0, 50.0, 75.0)            # % of what it would use, held back
EVENT_EDGES = ((1, 1), (2, 3), (4, 6), (7, 12), (13, 24), (25, 10_000))   # hours in a row
PRICE_HOURS = 6      # the cheapest (or dearest) hours of a day a battery would trade in


@dataclass
class YearRoom:
    """One weather year of one end of the band: what the point would use at the size searched, what
    the grid leaves it, and why it is held back."""
    year: int
    want: np.ndarray            # (H,) kW the point would use at `cap` (net export, or new load)
    room: np.ndarray            # (H,) kW it may use, verified; equal to `want` where nothing holds it back
    cause: np.ndarray           # (H,) int: the limit (an index of the causes' list), -1 where none
    g: np.ndarray | None        # (H,) export: output per kW of size (solar 0..1, a battery 1); None on import
    hh: np.ndarray              # (H,) the point's household, kW
    checks: dict                # what the verification did
    q: np.ndarray | None = None  # (H,) export: the reactive power of the states the room was verified in


def _key(side: str, kind: str, index: int = -1) -> tuple:
    return (side, kind, int(index))


def _cause(ext, res, P, ref, P0, side: str) -> list[tuple]:
    """For each hour of `res` (a state that breaks a limit), the element it breaks that the grid
    without the point does not, or breaks further: the transformer first, then the section furthest
    over its limit, then the point furthest outside its voltage limit; an hour without an answer is
    said as one. As NetModel.worsened, element by element, with no tolerance (request._STRICT)."""
    a = ext.side_elements(res, P, side, 0.0, 0.0)
    b = ext.side_elements(ref, P0, side, 0.0, 0.0)
    sign = 1.0 if side == "export" else -1.0
    dv = sign * (a["v"] - b["v"]) > 1e-7
    bus = a["bus"] & (~b["bus"] | dv)
    line = a["line"] & (~b["line"] | (a["loading"] - b["loading"] > 1e-5))
    trafo = a["trafo"] & (~b["trafo"] | (a["trafo_loading"] - b["trafo_loading"] > 1e-5))
    over_line = np.where(line, a["loading"] / ext.line_limit_pct[:, None], -np.inf)
    if side == "export":
        over_bus = np.where(bus, a["v"] - ext.v_max, -np.inf)
    else:
        over_bus = np.where(bus, ext.v_low[:, None] - a["v"], -np.inf)
    out = []
    for h in range(P.shape[1]):
        if a["nonconverged"][h]:
            out.append(_key(side, "nonconverged"))
        elif trafo[h]:
            out.append(_key(side, "trafo"))
        elif line[:, h].any():
            out.append(_key(side, "line", int(np.argmax(over_line[:, h]))))
        elif bus[:, h].any():
            out.append(_key(side, "bus", int(ext.check_rows[int(np.argmax(over_bus[:, h]))])))
        else:
            out.append(_key(side, "unknown"))
    return out


def room_year(ext, side: str, year: int, g: np.ndarray | None, hh: np.ndarray, room0: np.ndarray,
              p0: np.ndarray, q0: np.ndarray, cap: float, causes: dict, check: Callable[[], None]) -> YearRoom:
    """The room the grid leaves the point (the last customer of `ext`) in every hour of `year`, at the
    size `cap` (kW AC of solar, or of a battery's discharge, on "export"; kW of new load on top of the
    household on "import"), verified with the nonlinear power flow. `room0` is the linear room (kW of net
    export, or of import with the household), `p0`/`q0` the grid without the point; `causes` gathers
    the limits met, each key to its index."""
    from . import request
    from .newpoint import _q_of

    j = ext.C - 1
    H = len(hh)
    zeros = np.zeros(H)
    P0, Q0 = np.vstack([p0, zeros[None, :]]), np.vstack([q0, zeros[None, :]])
    if side == "export":
        d = {"pv": g * cap, "load": hh.copy(), "hp_s": zeros.copy(), "ev_s": zeros.copy(), "cap": cap}
        d["env"] = np.clip(room0, 0.0, cap)
        d["desired"] = np.clip(request._net(d), 0.0, None)
        checks = request._verify_export(ext, P0, Q0, j, d)
        want = d["desired"]
        room = np.minimum(d["env"], want)
        q_fixed = request._reactive(d)

        def state(x: np.ndarray, idx: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
            return x, q_fixed[idx]
    else:
        head = room0 - hh
        d = {"pv": zeros.copy(), "load": hh.copy(), "hp": np.full(H, cap),
             "hp_s": np.clip(np.minimum(cap, head), 0.0, None), "ev_want": zeros.copy(), "ev_s": zeros.copy(),
             "head": np.clip(head, 0.0, None)}
        checks = request._verify_import(ext, P0, Q0, j, d)
        want = np.full(H, float(cap))
        room = np.minimum(d["hp_s"], want)

        def state(x: np.ndarray, idx: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
            load = hh[idx] + x
            return -load, _q_of(load, np.zeros_like(load))

    cause = np.full(H, -1, dtype=int)
    idx = np.flatnonzero(want - room > TOL)
    refined = 0
    if len(idx):
        check()
        ref = ext.solve(P0[:, idx], Q0[:, idx])

        def at(x: np.ndarray, cols: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
            """The grid with the point using `x` kW in the hours `idx[cols]`."""
            P, Q = P0[:, idx[cols]].copy(), Q0[:, idx[cols]].copy()
            P[j], Q[j] = state(x, idx[cols])
            return P, Q

        def worse(x: np.ndarray, cols: np.ndarray) -> np.ndarray:
            P, Q = at(x, cols)
            return request._worse(ext, side, P, Q, P0[:, idx[cols]], Q0[:, idx[cols]], ref=request._columns(ref, cols))

        bad = worse(want[idx], np.arange(len(idx)))
        lo, hi = room[idx].copy(), want[idx].copy()
        lo[~bad] = hi[~bad]                       # the whole of it holds: the linear room was too low
        open_ = np.flatnonzero(bad)
        refined = int((~bad).sum())
        for _ in range(REFINE if len(open_) else 0):
            check()
            mid = (lo[open_] + hi[open_]) / 2.0
            failed = worse(mid, open_)
            lo[open_] = np.where(failed, lo[open_], mid)
            hi[open_] = np.where(failed, mid, hi[open_])
        room[idx] = lo
        if len(open_):
            # what a little more than the room breaks: the state at the top of each search, which fails
            P, Q = at(hi[open_], open_)
            keys = _cause(ext, ext.solve(P, Q), P, request._columns(ref, open_), P0[:, idx[open_]], side)
            for c, k in zip(idx[open_], keys):
                cause[c] = causes.setdefault(k, len(causes))
    held = want - room > TOL
    cause[~held] = -1
    return YearRoom(year=int(year), want=want, room=room, cause=cause, g=g, hh=hh,
                    checks={**{k: int(v) for k, v in checks.items()}, "hours_searched": int(len(idx)),
                            "hours_freed": refined}, q=q_fixed if side == "export" else None)


def floor(yr: YearRoom, side: str, firm: float) -> None:
    """The firm size holds in every hour (newpoint._largest verified it on the whole record): the room
    is never below what it uses, which the last halving of a search can leave it a hair under."""
    yr.room = np.maximum(yr.room, np.minimum(_use(yr, side, firm), yr.want))
    yr.cause[~(yr.want - yr.room > TOL)] = -1


# ------------------------------------------------------------------------------ the summary

def _use(yr: YearRoom, side: str, size: float) -> np.ndarray:
    """(H,) what the point would use at `size` (≤ the size searched)."""
    if side == "export":
        return np.clip(yr.g * size - yr.hh, 0.0, None)
    return np.full(len(yr.hh), float(size))


def held_at(yr: YearRoom, side: str, size: float, margin_pct: float = 0.0) -> np.ndarray:
    """(H,) kW held back at `size`, with the grid company keeping `margin_pct` % of each hour's room."""
    room = yr.room * (1.0 - margin_pct / 100.0)
    return np.maximum(_use(yr, side, size) - room, 0.0)


def spread(values) -> dict:
    v = np.asarray(list(values), dtype=float)
    if not len(v):
        return {"median": 0.0, "min": 0.0, "max": 0.0, "p10": 0.0, "p90": 0.0, "mean": 0.0}
    return {"median": float(np.median(v)), "min": float(v.min()), "max": float(v.max()),
            "p10": float(np.percentile(v, 10)), "p90": float(np.percentile(v, 90)), "mean": float(v.mean())}


def _runs(mask: np.ndarray) -> np.ndarray:
    """The lengths of the runs of True in `mask`, in order."""
    if not mask.any():
        return np.zeros(0, dtype=int)
    m = np.concatenate([[False], mask, [False]]).astype(np.int8)
    edges = np.flatnonzero(np.diff(m))
    return edges[1::2] - edges[0::2]


def _months(year: int, H: int) -> np.ndarray:
    """(H,) the month (1..12) of each hour of the study's year, on its clock (UTC+1, no summer time)."""
    from ..timeindex import local_standard, year_index

    return np.asarray(local_standard(year_index(int(year))).month)[:H]


def year_row(yr: YearRoom, side: str, asked: float, ef: float) -> dict:
    """One weather year at the size asked: hours, energy, how deep, how long and when."""
    held = held_at(yr, side, asked)
    use = _use(yr, side, asked)
    on = held > TOL
    stop = on & (held >= use - TOL)
    runs = _runs(on)
    H = len(held)
    days = int(len(np.unique(np.flatnonzero(on) // 24)))
    frac = np.where(use > TOL, 100.0 * held / np.maximum(use, TOL), 0.0)
    depth = [int((on & (frac <= DEPTH_EDGES[0])).sum())]
    for lo, hi in zip(DEPTH_EDGES, DEPTH_EDGES[1:] + (100.0,)):
        depth.append(int((on & (frac > lo) & (frac <= hi) & ~stop).sum()))
    depth.append(int(stop.sum()))
    months = _months(yr.year, H)
    wanted = float(ef * use.sum())
    return {"year": yr.year, "hours": int(on.sum()), "kwh": float(ef * held.sum()), "wanted_kwh": wanted,
            "share_pct": float(100.0 * ef * held.sum() / wanted) if wanted > 0 else 0.0,
            "stop_hours": int(stop.sum()), "max_held_kw": float(held.max()) if H else 0.0,
            "events": int(len(runs)), "longest_h": int(runs.max()) if len(runs) else 0, "days": days,
            "depth": depth, "events_by_length": [int(((runs >= a) & (runs <= b)).sum()) for a, b in EVENT_EDGES],
            "by_month": [{"hours": int(on[months == mo].sum()), "kwh": float(ef * held[months == mo].sum())}
                         for mo in range(1, 13)],
            "verified": True, "checks": yr.checks}


def _sizes(years: list[YearRoom], side: str, firm: float, cap: float, asked: float, ef: float) -> dict:
    """What a connection of each size between the firm one and the size searched is held back (median
    and worst year in ten), and the largest size that loses no more than each share of its energy."""
    def at(size: float) -> dict:
        share, hours, kwh = [], [], []
        for yr in years:
            held = held_at(yr, side, size)
            use = ef * _use(yr, side, size).sum()
            share.append(100.0 * ef * held.sum() / use if use > 0 else 0.0)
            hours.append(int((held > TOL).sum()))
            kwh.append(ef * held.sum())
        return {"kw": float(size), "hours": spread(hours), "kwh": spread(kwh), "share_pct": spread(share)}

    lo = max(float(firm), 0.0)
    grid = sorted({round(lo, 2), *(round(float(s), 2) for s in np.linspace(lo, cap, 9)[1:]), round(float(asked), 2)})
    rows = [at(s) for s in grid if s > 0]
    fine = np.linspace(lo, cap, 161)[1:]
    curve = [(float(s), at(s)) for s in fine]
    targets = []
    for t in LOSS_TARGETS:
        med = [s for s, r in curve if r["share_pct"]["median"] <= t + 1e-9]
        p90 = [s for s, r in curve if r["share_pct"]["p90"] <= t + 1e-9]
        targets.append({"loss_pct": t, "median_kw": max(med) if med else lo, "p90_kw": max(p90) if p90 else lo,
                        "beyond": bool(med and max(med) >= cap - 1e-6)})
    return {"rows": rows, "curve": [{"kw": s, "median_pct": r["share_pct"]["median"], "p90_pct": r["share_pct"]["p90"]}
                                    for s, r in [(lo, {"share_pct": {"median": 0.0, "p90": 0.0}})] + curve],
            "for_loss": targets}


def _margins(years: list[YearRoom], side: str, asked: float, cap: float, ef: float) -> list[dict]:
    """The size asked, with the grid company keeping back a share of each hour's room (a forecast's
    margin): read from the same hours as long as the share is within what the size searched leaves."""
    room_left = 100.0 * (1.0 - asked / cap) if cap > 0 else 0.0
    out = []
    for m in (0.0, *MARGINS):
        if m > room_left + 1e-9:
            continue
        share, hours, kwh = [], [], []
        for yr in years:
            held = held_at(yr, side, asked, m)
            use = ef * _use(yr, side, asked).sum()
            share.append(100.0 * ef * held.sum() / use if use > 0 else 0.0)
            hours.append(int((held > TOL).sum()))
            kwh.append(ef * held.sum())
        out.append({"margin_pct": m, "share_pct": spread(share), "hours": spread(hours), "kwh": spread(kwh)})
    return out


def _prices(years: list[YearRoom], side: str, asked: float, ef: float, flat: bool, price_of, central) -> dict | None:
    """The day-ahead prices of the hours held back, in the years that have them: what the energy held
    back was worth there, the price it would have fetched against the price of all it would have used,
    and how many of those hours lie in the cheapest (import) or dearest (export) hours of their day,
    the hours a battery would trade in."""
    rows = []
    for yr in years:
        try:
            p = price_of(yr.year)
        except Exception:  # noqa: BLE001 - a year without prices is left out, never an error of the study
            p = None
        if p is None:
            continue
        p = np.asarray(p, dtype=float)[: len(yr.room)]
        held = held_at(yr, side, asked)[: len(p)] * ef
        use = _use(yr, side, asked)[: len(p)] * ef
        on = held > TOL * ef
        days = len(p) // 24
        rank = np.argsort(np.argsort(p[: days * 24].reshape(days, 24), axis=1), axis=1).reshape(-1)
        best = (rank < PRICE_HOURS) if side == "import" else (rank >= 24 - PRICE_HOURS)
        on_d = on[: days * 24]
        rows.append({"year": yr.year, "value_sek": float((held * p).sum()), "wanted_value_sek": float((use * p).sum()),
                     "price_held": float((held * p).sum() / held.sum()) if held.sum() > 0 else None,
                     "price_wanted": float((use * p).sum() / use.sum()) if use.sum() > 0 else None,
                     "trade_share_pct": float(100.0 * (on_d & best).sum() / on_d.sum()) if on_d.sum() else None})
    if not rows:
        return None
    mid = [r for r in rows if r["year"] in set(central)] or rows

    def mean(key: str) -> float | None:
        v = [r[key] for r in mid if r[key] is not None]
        return float(np.mean(v)) if v else None

    return {"years": rows, "central_years": [r["year"] for r in mid],
            "central": {k: mean(k) for k in ("value_sek", "wanted_value_sek", "price_held", "price_wanted",
                                               "trade_share_pct")},
            "range": {k: [float(min(r[k] for r in rows if r[k] is not None)), float(max(r[k] for r in rows if r[k] is not None))]
                      if any(r[k] is not None for r in rows) else None for k in ("value_sek", "price_held")},
            "flat": flat, "trade_hours": PRICE_HOURS}


def summarise(years: list[YearRoom], side: str, asked: float, cap: float, firm: float, ef: float,
              causes: dict, ref: int, flat: bool = False, price_of=None, central=(), labels: Callable | None = None,
              detail: bool = True) -> dict:
    """The connection with conditions at the size asked, from the verified hours of every weather year
    (`room_year`): what newpoint's answer has said since V4 of the review of 8-12-2026 (`years`,
    `hours`, `kwh`, `share_pct`), and what the connection study adds. `detail` False leaves out what a
    smaller connection or a margin would change: where several connections share the room
    (engine/sharing.py) those hours do not say it, as another size changes what the others get."""
    rows = [year_row(yr, side, asked, ef) for yr in years]
    n = len(years)
    # when in the year and the day: the share of each month's hours of each hour of the day held back
    cells = np.zeros((12, 24))
    counts = np.zeros((12, 24))
    by_cause: dict[int, int] = {}
    for yr in years:
        on = held_at(yr, side, asked) > TOL
        months = _months(yr.year, len(on))
        hour = np.arange(len(on)) % 24
        np.add.at(cells, (months - 1, hour), on)
        np.add.at(counts, (months - 1, hour), 1)
        for c, k in zip(*np.unique(yr.cause[on], return_counts=True)):
            by_cause[int(c)] = by_cause.get(int(c), 0) + int(k)
    total = sum(by_cause.values())
    index = {i: k for k, i in causes.items()}
    cause_rows = sorted(({"index": int(c), "key": list(index.get(c, (side, "unknown", -1))) if c >= 0 else [side, "baseline", -1],
                         "hours_per_year": v / n, "share_pct": 100.0 * v / total if total else 0.0,
                         **((labels(index.get(c)) if labels and c >= 0 and c in index else {}))}
                        for c, v in by_cause.items()), key=lambda r: -r["hours_per_year"])
    out = {"asked_kw": float(asked), "cap_kw": float(cap), "firm_kw": float(firm), "side": side, "flat": bool(flat),
           "years": rows, "hours": spread(r["hours"] for r in rows), "kwh": spread(r["kwh"] for r in rows),
           "share_pct": spread(r["share_pct"] for r in rows), "stop_hours": spread(r["stop_hours"] for r in rows),
           "events": spread(r["events"] for r in rows), "longest_h": spread(r["longest_h"] for r in rows),
           "days": spread(r["days"] for r in rows), "wanted_kwh": spread(r["wanted_kwh"] for r in rows),
           "depth": [float(np.mean([r["depth"][i] for r in rows])) for i in range(len(DEPTH_EDGES) + 2)],
           "events_by_length": [float(np.mean([r["events_by_length"][i] for r in rows])) for i in range(len(EVENT_EDGES))],
           "months": [{"hours": float(np.mean([r["by_month"][mo]["hours"] for r in rows])),
                       "kwh": float(np.mean([r["by_month"][mo]["kwh"] for r in rows])),
                       "max_hours": int(max(r["by_month"][mo]["hours"] for r in rows))} for mo in range(12)],
           "month_hour_pct": (100.0 * cells / np.maximum(counts, 1)).round(2).tolist(),
           "causes": cause_rows, "sizes": _sizes(years, side, firm, cap, asked, ef) if detail else None,
           "margins": _margins(years, side, asked, cap, ef) if detail else None,
           "prices": _prices(years, side, asked, ef, flat, price_of, central) if price_of else None,
           "reference_year": int(ref), "foresight": "perfect", "refine_halvings": REFINE}
    for r in rows:
        r.pop("by_month", None)
    return out


def series(years: list[YearRoom], side: str, asked: float, ef: float) -> list[dict]:
    """Every hour held back at the size asked, for the hourly file: per year the hours (index of the
    study's year), what the point would use, what the grid leaves it, and the limit's index."""
    out = []
    for yr in years:
        held = held_at(yr, side, asked)
        on = np.flatnonzero(held > TOL)
        use = _use(yr, side, asked)
        out.append({"year": yr.year, "hour": on.tolist(), "use_kw": np.round(use[on], 3).tolist(),
                    "room_kw": np.round(np.minimum(yr.room[on], use[on]), 3).tolist(),
                    "cause": yr.cause[on].tolist()})
    return out
