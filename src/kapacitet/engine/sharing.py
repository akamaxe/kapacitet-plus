"""Several connections with conditions on one network: who is held back first, and what it changes.

A connection study (engine/newpoint.py) holds back only the connection it studies: everyone connected
before it keeps what they have. A developer offered a connection with conditions asks the next
question: another connection wants the same room, so who is held back first? That is the grid
company's rule, and a developer rarely knows it when it signs. This module answers under the two rules
agreements use, for the same connections on the same network:

- **the newest first** (`orders`): the connections come in an order. Each takes the room the grid
  leaves it with the earlier ones using theirs. The first is as its own study; the last gets what is
  left, which in an hour the earlier ones are already held back is nothing. Every order is computed,
  as a developer does not know its place in the queue either.
- **equal shares** (`equal`): in an hour without room for all, every connection keeps the same share
  of what it would use, the largest share that breaks no limit. Not the same number of kW: a 10 MW
  connection and a 2 MW one both keep, say, 60 % of theirs.

So each connection gets a range: first in line (the best case), equal shares, and last in line (the
worst). Nothing is firm that the rule does not leave in every hour: with equal shares a connection's
firm size is smaller than on its own, as the share is of the whole of what each asked for.

How it is computed. The network is the project's with every connection's cable built. A place in an
order is a connection study of that connection on the grid the earlier ones have left
(newpoint._largest, curtailment.room_year: the same searches and the same verification with the
nonlinear power flow, every hour of every weather year), with the later ones' cables idle; "alone"
is the first place. The equal share is one number per hour: the screens name the hours where all at
full use may break a limit, the nonlinear power flow confirms them, and the share is searched there by
halving (`SHARE_STEPS`) from nothing used, keeping only states that hold. Both rules are held to the
grid without any of the connections: no limit broken that it does not break, none deepened. And each
rule's outcome is then checked as a whole (`verified`): every connection at what the rule leaves it, in
every hour the screens keep of every weather year, against the grid without them, with the nonlinear
power flow. An hour that fails there is counted, never hidden.

More of a connection is not always worse for the grid. Behind a solar farm held at its upper voltage
limit, a battery discharging a little at the busbar raises that voltage, and one discharging a lot
lowers it (the transformer's reactance). The searches go up from what holds, so there the size every
hour takes (`room_kw`) can be nothing while the size asked is held back in no hour: the block then
says the size asked fits as it is (`fits`, `smaller_may_not`).

Each connection is taken at full use in every hour (a battery charging or discharging at its size, a
load at its size, solar by the weather), on its side alone, as in its own study: the hardest case.
What a battery really does is less, so these figures are upper bounds of what it is held back.
Equal shares is not the rule that holds back the least energy: it also cuts a connection that hardly
moves the limit. A grid company may cut by each connection's effect instead; that is not modelled.
"""
from __future__ import annotations

import itertools
import time
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from ..config import settings
from . import curtailment, request
from . import newpoint as npt
from .netmodel import NetModel

MAX_MEMBERS = 3      # every order is computed: 2 connections are 2 orders, 3 are 6
SHARE_STEPS = 12     # halvings of the common share in an hour without room for all: 1/4096 of each one's use
SIDES = ("export", "import")


class SharingError(ValueError):
    """A comparison that cannot be made, with a code the API passes on (err.sharing_<code>)."""

    def __init__(self, code: str, **params):
        self.code, self.params = f"sharing_{code}", params
        super().__init__(MESSAGES[code].format(**params))


MESSAGES = {
    "members": "a comparison takes between 1 and {max} connections: {n} were given",
    "keys": "each connection needs a name of its own: {what} is given twice",
    "nothing": "no connection asks for anything: give each a size to export or to take",
}


@dataclass
class Member:
    """One connection of the comparison: a new connection point, with the name the results give it."""
    key: str
    label: str
    point: npt.NewPoint


def asked(m: Member, side: str) -> float:
    """What the connection asks for on `side`: kW AC of export, or kW of new load."""
    return float(m.point.pv_kw_ac if side == "export" else m.point.load_kw)


def network(base: NetModel, members: list[Member], last: int | None = None) -> NetModel:
    """`base` with every connection's cable and bus built, each named after its connection; `last`
    puts that connection last, where the searches of newpoint and curtailment look for the point."""
    order = [i for i in range(len(members)) if i != last] + ([last] if last is not None else [])
    ext = base
    for i in order:
        ext = npt.extend(ext, members[i].point, name=members[i].label)
    return ext


def _use(side: str, g: np.ndarray | None, hh: np.ndarray, size: float) -> np.ndarray:
    """(H,) what a connection of `size` would use: its net export, or its new load."""
    if side == "export":
        return np.clip(g * size - hh, 0.0, None)
    return np.full(len(hh), float(size))


def _rows(side: str, g: np.ndarray | None, hh: np.ndarray, size: float, x: np.ndarray,
          q: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
    """The (p, q) of a connection of `size` left to use `x` (H,): as curtailment.room_year writes the
    state it verifies. `q`: the reactive power its room was verified with, where it has one."""
    if side == "export":
        net = g * size - hh
        p = np.where(net > 0.0, np.minimum(net, x), net)
        return p, (q if q is not None else npt._q_of(hh, p + hh))
    load = hh + x
    return -load, npt._q_of(load, np.zeros_like(load))


def _label(ext: NetModel, key: tuple, members: list[Member]) -> dict:
    """A limit as the report names it (newpoint.limit_label), saying whose bus or cable it is where it
    is one of the connections' own."""
    out = npt.limit_label(ext, key)
    names = {m.label: m.key for m in members}
    if out.get("kind") == "bus":
        out["member"] = names.get(out.get("name"))
        out["new"] = out["member"] is not None
    elif out.get("kind") == "line":
        row = ext.lines.iloc[int(key[2])]
        b = ext.buses.set_index("bus")
        to = str(b.loc[int(row["to_bus"]), "name"]) if int(row["to_bus"]) in b.index else ""
        out["member"] = names.get(to) if str(row.get("kind", "")) == "service" else None
        out["new"] = out["member"] is not None
    return out


def _quiet(years: dict, side: str, size: float) -> list[curtailment.YearRoom]:
    """The hours of a connection nothing holds back, as curtailment reads them."""
    out = []
    for y in years.values():
        want = _use(side, y.g, y.hh, size)
        out.append(curtailment.YearRoom(year=int(y.year), want=want, room=want.copy(),
                                        cause=np.full(len(want), -1, dtype=int), g=y.g if side == "export" else None,
                                        hh=y.hh, checks={}))
    return out


def _stage(base: NetModel, members: list[Member], k: int, side: str, fixed: dict, base_pq, years_all, ref: int,
           check: Callable[[], None]) -> dict:
    """Connection `k` on the grid the connections of `fixed` have left ({index: {year: (p, q)}}; the
    others' cables idle): the size every hour takes, and at the size asked the hours and the energy
    held back, verified. Returns its block and what it is left to use each year (`rows`), for whoever
    comes after it."""
    from ..profiles.pv import energy_factor
    from . import economics

    t0 = time.perf_counter()
    m = members[k]
    ext = network(base, members, last=k)
    others = [i for i in range(len(members)) if i != k]
    cache: dict[int, tuple[np.ndarray, np.ndarray]] = {}

    def pq(y: int) -> tuple[np.ndarray, np.ndarray]:
        if y not in cache:
            if len(cache) >= 2:
                cache.pop(next(iter(cache)))
            p0, q0 = base_pq(y)
            H = p0.shape[1]
            rows = [fixed[i][y] if i in fixed else (np.zeros(H), np.zeros(H)) for i in others]
            cache[y] = (np.vstack([p0, *[r[0][None, :] for r in rows]]) if rows else p0,
                        np.vstack([q0, *[r[1][None, :] for r in rows]]) if rows else q0)
        return cache[y]

    years, already = npt._year_states(ext, m.point, years_all, pq, [side], check)
    if side == "export":
        start = min(float(np.min(np.where(y.g > 1e-3, (y.room_export + y.hh) / np.maximum(y.g, 1e-3), np.inf)))
                    for y in years.values())
        start = start if np.isfinite(start) else npt._max()
    else:
        start = min(float((y.room_import - y.hh).min()) for y in years.values())
    largest = npt._largest(ext, side, years, pq, start, check)
    size = asked(m, side)
    flat = side == "export" and m.point.export_profile == "flat"
    ef = energy_factor() if side == "export" and not flat else 1.0
    fits = size <= largest["kw"] + 1e-6
    rows: dict[int, tuple[np.ndarray, np.ndarray]] = {}
    kwargs = {"flat": flat, "price_of": npt._price_of, "central": economics.central_years()}
    if fits:
        rooms = _quiet(years, side, size)
        held = curtailment.summarise(rooms, side, size, size, size, ef, {}, ref, detail=False, **kwargs)
        for y in years.values():
            rows[int(y.year)] = _rows(side, y.g, y.hh, size, _use(side, y.g, y.hh, size))
    else:
        rooms, cap, ef, causes = npt._rooms(ext, side, years, pq, size, largest["kw"], check, flat)
        held = curtailment.summarise(rooms, side, size, cap, largest["kw"], ef, causes, ref,
                                     labels=lambda key: _label(ext, key, members), **kwargs)
        for yr in rooms:
            y = years[yr.year]
            x = np.minimum(curtailment._use(yr, side, size), yr.room)
            rows[int(yr.year)] = _rows(side, y.g, y.hh, size, x, q=yr.q)
    held["series"] = curtailment.series(rooms, side, size, ef)
    # held back in no hour at the size asked, though the search upwards stopped below it: more is not
    # always worse (the module's note), and the size asked fits as it is
    quiet = not any(r["hours"] for r in held["years"])
    block = {"key": m.key, "asked_kw": size, "room_kw": float(largest["kw"]),
             "firm_kw": float(size if quiet else min(largest["kw"], size)), "fits": bool(fits or quiet),
             "smaller_may_not": bool(quiet and not fits), "binding": largest["binding"],
             "zero_fits": bool(largest["zero_fits"]), "baseline_hours": already[side], "held": held,
             "seconds": time.perf_counter() - t0}
    return {"block": block, "rows": rows}


def _equal(base: NetModel, members: list[Member], side: str, base_pq, years_all, ref: int,
           check: Callable[[], None]) -> dict:
    """Every connection at the same share of what it would use, hour by hour: the largest share that
    makes no hour worse than the grid without any of them. Returns each connection's block."""
    from ..profiles.pv import energy_factor
    from . import economics

    t0 = time.perf_counter()
    ext = network(base, members)
    n = len(members)
    first = ext.C - n
    sizes = [asked(m, side) for m in members]
    screen = ext.screen_export if side == "export" else ext.screen_import
    causes: dict[tuple, int] = {}
    rooms: list[list[curtailment.YearRoom]] = [[] for _ in members]
    rows: list[dict] = [{} for _ in members]
    low = np.ones(n)                                  # the smallest share each is left in any hour it would use something
    for y in years_all:
        check()
        p0, q0 = base_pq(y)
        H = p0.shape[1]
        hh = [npt.household(m.point, y) for m in members]
        g = [npt.pv_per_kw(m.point, y) if side == "export" else None for m in members]
        want = [_use(side, g[i], hh[i], sizes[i]) for i in range(n)]
        P0, Q0 = np.vstack([p0, np.zeros((n, H))]), np.vstack([q0, np.zeros((n, H))])

        def state(share: np.ndarray, hours: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
            """The grid in `hours` with every connection at `share` of what it would use there."""
            P, Q = P0[:, hours].copy(), Q0[:, hours].copy()
            for i in range(n):
                P[first + i], Q[first + i] = _rows(side, None if g[i] is None else g[i][hours], hh[i][hours], sizes[i],
                                                   share * want[i][hours])
            return P, Q

        every = np.arange(H)
        P1, Q1 = state(np.ones(H), every)
        cand = np.asarray(screen(P1, Q1), dtype=int)
        bad = cand[request._worse(ext, side, P1[:, cand], Q1[:, cand], P0[:, cand], Q0[:, cand])] if len(cand) else cand
        share = np.ones(H)
        cause = np.full(H, -1, dtype=int)
        stuck = 0
        if len(bad):
            check()
            refres = ext.solve(P0[:, bad], Q0[:, bad])

            def worse(s: np.ndarray, cols: np.ndarray) -> np.ndarray:
                P, Q = state(s, bad[cols])
                return request._worse(ext, side, P, Q, P0[:, bad[cols]], Q0[:, bad[cols]],
                                      ref=request._columns(refres, cols))

            lo, hi = np.zeros(len(bad)), np.ones(len(bad))
            # with nothing used a connection's own household is still there: where that alone breaks a
            # limit the hour stays at nothing, and is counted
            none = worse(lo, np.arange(len(bad))) if any(float(h.max()) > 0.0 for h in hh) else np.zeros(len(bad), bool)
            stuck = int(none.sum())
            open_ = np.flatnonzero(~none)
            for _ in range(SHARE_STEPS if len(open_) else 0):
                check()
                mid = (lo[open_] + hi[open_]) / 2.0
                failed = worse(mid, open_)
                lo[open_] = np.where(failed, lo[open_], mid)
                hi[open_] = np.where(failed, mid, hi[open_])
            share[bad] = lo
            if len(open_):
                # what a little more than the share breaks: the state at the top of each search, which fails
                P, Q = state(hi[open_], bad[open_])
                keys = curtailment._cause(ext, ext.solve(P, Q), P, request._columns(refres, open_), P0[:, bad[open_]], side)
                for c, key in zip(bad[open_], keys):
                    cause[c] = causes.setdefault(key, len(causes))
        checks = {"hours_checked": int(len(cand)), "hours_tightened": int(len(bad)), "violations_after": stuck,
                  "hours_searched": int(len(bad)), "hours_freed": 0}
        for i in range(n):
            room = share * want[i]
            held = want[i] - room > curtailment.TOL
            rooms[i].append(curtailment.YearRoom(year=int(y), want=want[i], room=room, cause=np.where(held, cause, -1),
                                                 g=g[i], hh=hh[i], checks=checks))
            rows[i][int(y)] = _rows(side, g[i], hh[i], sizes[i], room)
            used = want[i] > curtailment.TOL
            if used.any():
                low[i] = min(low[i], float(share[used].min()))
    blocks = {}
    for i, m in enumerate(members):
        flat = side == "export" and m.point.export_profile == "flat"
        ef = energy_factor() if side == "export" and not flat else 1.0
        firm = float(low[i] * sizes[i])
        held = curtailment.summarise(rooms[i], side, sizes[i], sizes[i], firm, ef, causes, ref, flat=flat,
                                     price_of=npt._price_of, central=economics.central_years(),
                                     labels=lambda key: _label(ext, key, members), detail=False)
        held["series"] = curtailment.series(rooms[i], side, sizes[i], ef)
        blocks[m.key] = {"key": m.key, "asked_kw": sizes[i], "room_kw": firm, "firm_kw": firm,
                         "fits": not any(r["hours"] for r in held["years"]), "least_share_pct": 100.0 * float(low[i]),
                         "held": held}
    return {"members": blocks, "seconds": time.perf_counter() - t0, "share_steps": SHARE_STEPS, "rows": rows}


def _verified(base: NetModel, members: list[Member], side: str, rows: list[dict], base_pq, years_all,
              check: Callable[[], None]) -> dict:
    """A rule's outcome as a whole: every connection at what the rule leaves it (`rows`, per connection
    {year: (p, q)}), against the grid without any of them, in every hour the screen keeps of every year,
    with the tolerances of every later check. The hours that are worse are counted."""
    ext = network(base, members)
    n = len(members)
    first = ext.C - n
    screen = ext.screen_export if side == "export" else ext.screen_import
    checked = worse = 0
    for y in years_all:
        check()
        p0, q0 = base_pq(y)
        H = p0.shape[1]
        P0, Q0 = np.vstack([p0, np.zeros((n, H))]), np.vstack([q0, np.zeros((n, H))])
        P, Q = P0.copy(), Q0.copy()
        for i in range(n):
            P[first + i], Q[first + i] = rows[i][int(y)]
        cand = np.asarray(screen(P, Q), dtype=int)
        if len(cand):
            res, ref = ext.solve(P[:, cand], Q[:, cand]), ext.solve(P0[:, cand], Q0[:, cand])
            worse += int(ext.worsened(res, P[:, cand], ref, P0[:, cand], side).sum())
            checked += int(len(cand))
    return {"hours_checked": checked, "violations": worse, "years": len(list(years_all))}


def _total(blocks: dict) -> dict:
    """What the connections are held back together under a rule, per weather year: energy and what they
    would have used, as spreads over the years."""
    kwh: dict[int, float] = {}
    wanted: dict[int, float] = {}
    for b in blocks.values():
        for r in b["held"]["years"]:
            kwh[r["year"]] = kwh.get(r["year"], 0.0) + float(r["kwh"])
            wanted[r["year"]] = wanted.get(r["year"], 0.0) + float(r["wanted_kwh"])
    years = sorted(kwh)
    return {"kwh": curtailment.spread(kwh[y] for y in years), "wanted_kwh": curtailment.spread(wanted[y] for y in years),
            "share_pct": curtailment.spread(100.0 * kwh[y] / wanted[y] if wanted[y] > 0 else 0.0 for y in years)}


def _side(base: NetModel, members: list[Member], side: str, ctx: request.Context, hp: np.ndarray, ev: np.ndarray,
          years_all, ref: int, emit, check: Callable[[], None]) -> dict:
    """The comparison of one side at one end of the band, for the connections that ask for something
    there: each alone, every order of arrival, and equal shares."""
    cache: dict[int, tuple[np.ndarray, np.ndarray]] = {}

    def base_pq(y: int) -> tuple[np.ndarray, np.ndarray]:
        if y not in cache:
            if len(cache) >= 2:
                cache.pop(next(iter(cache)))
            cache[y] = ctx.pq(base, y, hp, ev)
        return cache[y]

    n = len(members)
    stages: dict[tuple, dict] = {}

    def stage(prefix: tuple, k: int) -> dict:
        if (prefix, k) not in stages:
            emit("sharing", {"side": side, "rule": "order", "member": members[k].key,
                             "after": [members[i].key for i in prefix]})
            fixed: dict = {}
            for j, i in enumerate(prefix):
                fixed[i] = stage(prefix[:j], i)["rows"]
            stages[(prefix, k)] = _stage(base, members, k, side, fixed, base_pq, years_all, ref, check)
        return stages[(prefix, k)]

    alone = {members[k].key: stage((), k)["block"] for k in range(n)}
    out: dict = {"members": [m.key for m in members], "alone": alone}
    if n < 2:
        return out
    orders = []
    for perm in itertools.permutations(range(n)):
        blocks = {members[k].key: {**stage(perm[:j], k)["block"], "place": j + 1} for j, k in enumerate(perm)}
        left = {k: stage(perm[:j], k)["rows"] for j, k in enumerate(perm)}
        orders.append({"order": [members[k].key for k in perm], "members": blocks, "total": _total(blocks),
                       "verified": _verified(base, members, side, [left[i] for i in range(n)], base_pq, years_all, check)})
    emit("sharing", {"side": side, "rule": "equal"})
    equal = _equal(base, members, side, base_pq, years_all, ref, check)
    equal["total"] = _total(equal["members"])
    equal["verified"] = _verified(base, members, side, equal.pop("rows"), base_pq, years_all, check)
    out.update(orders=orders, equal=equal, range={m.key: _range(m.key, alone, orders, equal) for m in members})
    return out


def _range(key: str, alone: dict, orders: list[dict], equal: dict) -> dict:
    """A connection's range: first in line, equal shares, and last in line (of the orders that put it
    last, the one that holds it back the most energy in the median year)."""
    last = max((o for o in orders if o["order"][-1] == key),
               key=lambda o: o["members"][key]["held"]["kwh"]["median"])

    def brief(b: dict) -> dict:
        h = b["held"]
        return {"firm_kw": b["firm_kw"], "hours": h["hours"], "kwh": h["kwh"], "share_pct": h["share_pct"],
                "stop_hours": h["stop_hours"], "longest_h": h["longest_h"], "days": h["days"]}

    return {"first": brief(alone[key]), "equal": brief(equal["members"][key]),
            "last": {**brief(last["members"][key]), "order": last["order"]}}


def compare(members: list[Member], hp: np.ndarray, ev: np.ndarray, contexts: dict[float, request.Context],
            models: dict[float, NetModel] | None = None, emit=None, check: Callable[[], None] | None = None,
            max_kw: float | None = None) -> dict:
    """The connections of `members` against the grid of `contexts` (one per MV voltage, as
    newpoint.assess), under each rule: export at every end of the band, import at the lowest. The side
    said first for export is the end that holds the connections back the most with equal shares."""
    token = npt._MAX.set(float(max_kw) if max_kw else npt.MAX_KW)
    try:
        return _compare(members, hp, ev, contexts, models or {}, emit or (lambda *_: None), check or (lambda: None))
    finally:
        npt._MAX.reset(token)


def _compare(members, hp, ev, contexts, models, emit, check) -> dict:
    import dataclasses

    if not 1 <= len(members) <= MAX_MEMBERS:
        raise SharingError("members", max=MAX_MEMBERS, n=len(members))
    for what in ("key", "label"):
        seen = [getattr(m, what) for m in members]
        twice = next((v for v in seen if seen.count(v) > 1), None)
        if twice is not None or any(not str(v).strip() for v in seen):
            raise SharingError("keys", what=twice if twice is not None else what)
    if not any(asked(m, s) > 0.0 for m in members for s in SIDES):
        raise SharingError("nothing")
    t0 = time.perf_counter()
    cfg = settings()
    ref = cfg.reference_year
    ends = sorted(contexts)
    low = ends[0]
    out: dict = {"members": [{"key": m.key, "label": m.label, "point": dataclasses.asdict(m.point),
                              "service_type": npt.service_type(m.point),
                              "asked_kw": {s: asked(m, s) for s in SIDES}} for m in members],
                 "mv_band_pu": ends, "reference_year": ref, "sides": {}}
    for side in SIDES:
        part = [m for m in members if asked(m, side) > 0.0]
        if not part:
            continue
        by_end = {}
        for e in (ends if side == "export" else [low]):
            check()
            base = models.get(e) or request.model_at(e)
            years_all = contexts[e].years(cfg.weather_years)
            if not years_all:
                raise npt.NewPointError("no_baseline", name=contexts[e].name)
            emit("sharing", {"side": side, "mv_pu": e, "members": [m.key for m in part]})
            by_end[e] = {"mv_pu": e, "years": [int(y) for y in years_all],
                         **_side(base, part, side, contexts[e], hp, ev, years_all, ref, emit, check)}

        def weight(b: dict) -> float:
            if "equal" in b:
                return float(b["equal"]["total"]["kwh"]["median"])
            return float(sum(v["held"]["kwh"]["median"] for v in b["alone"].values()))

        chosen = max(by_end, key=lambda e: (weight(by_end[e]), -e))
        out["sides"][side] = {**by_end[chosen], "by_end": {f"{e:.2f}": b for e, b in by_end.items()}}
    out["seconds"] = time.perf_counter() - t0
    emit("done", {"seconds": out["seconds"]})
    return out
