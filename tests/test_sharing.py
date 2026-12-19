"""Several connections with conditions on one network: who is held back first (engine/sharing.py).

On the tiny grid, without data, with its "existing" situation precomputed at both ends of the MV band.
One connection is its own study; in an order of arrival the first keeps its study and the last gets
what is left; with equal shares every connection keeps the same share of what it would use; and each
rule's outcome is solved again here from what it wrote, hour by hour, against the grid without the
connections: nothing it leaves breaks a limit, and a little more does.
"""
from __future__ import annotations

import numpy as np
import pytest

from conftest import synthetic_profiles, tiny_grid

YEARS = synthetic_profiles.YEARS
ENDS = (0.98, 1.06)


@pytest.fixture(scope="module")
def tiny_band(tiny_processed, tmp_path_factory):
    import shutil

    from kapacitet import cache
    from kapacitet.engine import request as rq
    from kapacitet.engine.run import background_masks

    folder = tmp_path_factory.mktemp("sharing") / "data" / "processed"
    shutil.copytree(tiny_processed, folder)
    with tiny_grid(folder):
        for e in ENDS:
            m = rq.model_at(e)
            hp, ev = background_masks(m.C)
            rq.precompute(m, rq.band_name("existing", e), YEARS, hp, ev)
        yield {"hp": hp, "ev": ev, "base": rq.model_at(ENDS[0])}
        cache.clear_all()


def _cabinets(m) -> list[int]:
    """The cabinets of the tiny grid, the furthest from the transformer first."""
    from kapacitet.engine import newpoint

    cands = [c for c in newpoint.candidates(m) if c["kind"] == "cabinet"]
    return [c["bus"] for c in sorted(cands, key=lambda c: -c["dist_m"])]


END = 1.06        # where the tiny grid breaks no limit before anyone is added (at 0.98 pu it does: the last test)


def _loads(tiny_band, kw=(60.0, 45.0)):
    """Two loads at the cabinet nearest the transformer, each more than it takes in every hour (about
    35 kW at 1.06 pu) and held back there some hours a year, not all."""
    from kapacitet.engine import newpoint, sharing

    near = _cabinets(tiny_band["base"])[-1]
    a = newpoint.NewPoint(at_bus=near, service_m=40.0, fuse_a=200, load_kw=kw[0], annual_kwh=0.0)
    b = newpoint.NewPoint(at_bus=near, service_m=25.0, fuse_a=160, load_kw=kw[1], annual_kwh=0.0)
    return [sharing.Member("a", f"Load A, {kw[0]:.0f} kW", a), sharing.Member("b", f"Load B, {kw[1]:.0f} kW", b)]


def _contexts(ends):
    from kapacitet.engine import request as rq

    return {e: rq.Context(rq.band_name("existing", e)) for e in ends}


@pytest.fixture(scope="module")
def two_loads(tiny_band):
    from kapacitet.engine import sharing

    members = _loads(tiny_band)
    return members, sharing.compare(members, tiny_band["hp"], tiny_band["ev"], _contexts([END]))


def test_one_connection_is_its_own_study(tiny_band):
    """With nobody to share with, every rule is the connection study of today: the same firm size and,
    year by year, the same hours and energy held back."""
    from kapacitet.engine import newpoint, sharing

    one = _loads(tiny_band)[:1]
    solo = newpoint.assess(one[0].point, tiny_band["hp"], tiny_band["ev"],
                           newpoint.contexts_for("existing", [END], band=True))["consumption"]
    out = sharing.compare(one, tiny_band["hp"], tiny_band["ev"], _contexts([END]))
    side = out["sides"]["import"]
    assert "orders" not in side and "equal" not in side and side["mv_pu"] == END
    block = side["alone"]["a"]
    assert block["room_kw"] == solo["room_with_household_kw"] and not block["fits"]
    assert block["firm_kw"] == solo["conditional"]["firm_kw"]
    mine = [(r["year"], r["hours"], r["kwh"]) for r in block["held"]["years"]]
    assert mine == [(r["year"], r["hours"], r["kwh"]) for r in solo["conditional"]["years"]]
    assert sum(h for _, h, _ in mine) > 0
    assert "export" not in out["sides"]


def test_the_first_in_line_keeps_its_study_and_the_last_gets_what_is_left(two_loads, tiny_band):
    from kapacitet.engine import newpoint

    members, out = two_loads
    side = out["sides"]["import"]
    assert [o["order"] for o in side["orders"]] == [["a", "b"], ["b", "a"]]
    for o in side["orders"]:
        first, last = o["order"]
        # the first is the connection alone, with the other's cable built and idle
        got, alone = o["members"][first], side["alone"][first]
        assert got["place"] == 1 and got["room_kw"] == alone["room_kw"]
        assert [r["kwh"] for r in got["held"]["years"]] == [r["kwh"] for r in alone["held"]["years"]]
        # the last is held back at least as much as alone, in every year, and nothing of it is firm
        # where the first is already held back in some hour
        behind, alone = o["members"][last], side["alone"][last]
        assert behind["place"] == 2 and behind["room_kw"] <= alone["room_kw"] + 1e-6
        for r, r0 in zip(behind["held"]["years"], alone["held"]["years"]):
            assert r["hours"] >= r0["hours"] and r["kwh"] >= r0["kwh"] - 1e-6
        assert behind["held"]["kwh"]["median"] > alone["held"]["kwh"]["median"]
        assert o["verified"]["violations"] == 0 and o["verified"]["years"] == len(YEARS)
    # on a low-voltage network the other's idle cable changes next to nothing: the first in line is
    # the study of today
    solo = newpoint.assess(members[0].point, tiny_band["hp"], tiny_band["ev"],
                           newpoint.contexts_for("existing", [END], band=True))["consumption"]
    assert side["alone"]["a"]["room_kw"] == pytest.approx(solo["room_with_household_kw"], rel=0.01, abs=0.05)
    assert side["alone"]["a"]["held"]["kwh"]["median"] == pytest.approx(solo["conditional"]["kwh"]["median"], rel=0.01)


def _allocation(tiny_band, members, block, year, side="import", margin=1e-3):
    """(H,) what the rule leaves a connection to use in `year`, from the hours its block wrote. The
    hours' file keeps 0.001 kW, and on a grid this weak half of that is more than a millionth of the
    voltage: a check takes `margin` off what it reads, as the connection study's own test does."""
    from kapacitet.engine import newpoint, sharing

    m = next(x for x in members if x.key == block["key"])
    hh = newpoint.household(m.point, year)
    g = newpoint.pv_per_kw(m.point, year) if side == "export" else None
    use = sharing._use(side, g, hh, block["asked_kw"])
    x = use.copy()
    rows = next(r for r in block["held"]["series"] if r["year"] == year)
    x[np.array(rows["hour"], dtype=int)] = np.clip(np.array(rows["room_kw"]) - margin, 0.0, None)
    return x, use, g, hh


def _worse_hours(tiny_band, members, blocks, end, side="import", more=0.0, only_held=False):
    """Every hour of every year solved in full with every connection at what `blocks` leave it (plus
    `more` of its size): how many are worse than the grid without the connections, with the tolerances
    of every later check. Returns (worse, hours looked at)."""
    from kapacitet.engine import request as rq
    from kapacitet.engine import sharing

    base = rq.model_at(end)
    ext = sharing.network(base, members)
    n = len(members)
    ctx = rq.Context(rq.band_name("existing", end))
    worse = looked = 0
    for y in YEARS:
        p0, q0 = ctx.pq(base, y, tiny_band["hp"], tiny_band["ev"])
        H = p0.shape[1]
        P0, Q0 = np.vstack([p0, np.zeros((n, H))]), np.vstack([q0, np.zeros((n, H))])
        P, Q = P0.copy(), Q0.copy()
        held = np.zeros(H, dtype=bool)
        for i, m in enumerate(members):
            x, use, g, hh = _allocation(tiny_band, members, blocks[m.key], y, side)
            held |= use - x > 1e-3
            P[ext.C - n + i], Q[ext.C - n + i] = sharing._rows(side, g, hh, blocks[m.key]["asked_kw"],
                                                              np.clip(x + more * blocks[m.key]["asked_kw"], 0.0, None))
        cols = np.flatnonzero(held) if only_held else np.arange(H)
        if not len(cols):
            continue
        res, ref = ext.solve(P[:, cols], Q[:, cols]), ext.solve(P0[:, cols], Q0[:, cols])
        worse += int(ext.worsened(res, P[:, cols], ref, P0[:, cols], side).sum())
        looked += len(cols)
    return worse, looked


def test_every_rule_holds_in_every_hour_solved_again_and_a_little_more_does_not(two_loads, tiny_band):
    """The check that does not trust what the engine wrote: each rule's outcome rebuilt from its hours
    and solved in full, every hour of every weather year. An hour without an answer counts as worse
    (NetModel.worsened)."""
    members, out = two_loads
    side = out["sides"]["import"]
    rules = [o["members"] for o in side["orders"]] + [side["equal"]["members"]]
    for blocks in rules:
        worse, looked = _worse_hours(tiny_band, members, blocks, END)
        assert worse == 0 and looked == sum(8760 if y % 4 else 8784 for y in YEARS)
        # in the hours it holds someone back, 2 % of each size more is worse in every one
        worse, looked = _worse_hours(tiny_band, members, blocks, END, more=0.02, only_held=True)
        assert looked > 0 and worse == looked


def test_equal_shares_leave_every_connection_the_same_share(two_loads, tiny_band):
    members, out = two_loads
    side = out["sides"]["import"]
    eq = side["equal"]
    assert eq["verified"]["violations"] == 0
    a, b = eq["members"]["a"], eq["members"]["b"]
    assert a["least_share_pct"] == pytest.approx(b["least_share_pct"])
    assert a["firm_kw"] == pytest.approx(a["asked_kw"] * a["least_share_pct"] / 100.0)
    held = 0
    for y in YEARS:
        xa, ua, *_ = _allocation(tiny_band, members, a, y, margin=0.0)
        xb, ub, *_ = _allocation(tiny_band, members, b, y, margin=0.0)
        # the same share of what each would use in every hour (the hours' file keeps 0.001 kW)
        assert np.abs(xa / ua - xb / ub).max() < 3e-5
        held += int((ua - xa > 1e-3).sum())
    assert held == sum(r["hours"] for r in a["held"]["years"]) > 0
    # shared room is not read for another size: that would change what the other gets
    assert a["held"]["sizes"] is None and a["held"]["margins"] is None
    # together they are held back what their blocks add up to
    for o in side["orders"] + [eq]:
        blocks = o["members"]
        total = sorted(sum(b["held"]["years"][i]["kwh"] for b in blocks.values()) for i in range(len(YEARS)))
        assert o["total"]["kwh"]["max"] == pytest.approx(total[-1]) and o["total"]["kwh"]["min"] == pytest.approx(total[0])


def test_a_connection_gets_its_range_from_first_to_last(two_loads):
    members, out = two_loads
    side = out["sides"]["import"]
    for m in members:
        r = side["range"][m.key]
        last = next(o for o in side["orders"] if o["order"][-1] == m.key)
        assert r["first"]["kwh"] == side["alone"][m.key]["held"]["kwh"]
        assert r["equal"]["kwh"] == side["equal"]["members"][m.key]["held"]["kwh"]
        assert r["last"]["kwh"] == last["members"][m.key]["held"]["kwh"] and r["last"]["order"] == last["order"]
        # two loads behind the same cabinet want the same room: first is the best case, last the worst
        assert r["first"]["kwh"]["median"] <= r["equal"]["kwh"]["median"] <= r["last"]["kwh"]["median"]
        assert r["first"]["firm_kw"] >= r["equal"]["firm_kw"] >= r["last"]["firm_kw"]


SOLAR = (150.0, 100.0)


def test_export_is_compared_at_every_end_of_the_band(tiny_band):
    """Two solar connections: every end of the band is computed, the one that holds them back the most
    is said first, and each rule's outcome holds there."""
    from kapacitet.engine import newpoint, sharing

    near = _cabinets(tiny_band["base"])[-1]
    members = [sharing.Member("s1", "Solar 1", newpoint.NewPoint(at_bus=near, service_m=40.0, fuse_a=200, pv_kw_ac=SOLAR[0],
                                                                 annual_kwh=0.0)),
               sharing.Member("s2", "Solar 2", newpoint.NewPoint(at_bus=near, service_m=30.0, fuse_a=160, pv_kw_ac=SOLAR[1],
                                                                 annual_kwh=0.0))]
    seen = []
    out = sharing.compare(members, tiny_band["hp"], tiny_band["ev"], _contexts(list(ENDS)), emit=lambda s, p: seen.append(s))
    assert seen[-1] == "done" and "sharing" in seen and "import" not in out["sides"]
    side = out["sides"]["export"]
    assert set(side["by_end"]) == {"0.98", "1.06"}
    totals = {e: b["equal"]["total"]["kwh"]["median"] for e, b in side["by_end"].items()}
    assert totals[f"{side['mv_pu']:.2f}"] == max(totals.values()) > 0
    for o in side["orders"] + [side["equal"]]:
        assert o["verified"]["violations"] == 0
    for blocks in [o["members"] for o in side["orders"]] + [side["equal"]["members"]]:
        worse, _ = _worse_hours(tiny_band, members, blocks, side["mv_pu"], side="export")
        assert worse == 0


def test_a_comparison_refuses_what_it_cannot_make(tiny_band):
    from kapacitet.engine import newpoint, sharing

    members = _loads(tiny_band)
    ctx = _contexts([END])
    hp, ev = tiny_band["hp"], tiny_band["ev"]
    with pytest.raises(sharing.SharingError) as err:
        sharing.compare([], hp, ev, ctx)
    assert err.value.code == "sharing_members"
    with pytest.raises(sharing.SharingError) as err:
        sharing.compare(members * 2, hp, ev, ctx)
    assert err.value.code == "sharing_members"
    twin = [members[0], sharing.Member("a", "Another name", members[1].point)]
    with pytest.raises(sharing.SharingError) as err:
        sharing.compare(twin, hp, ev, ctx)
    assert err.value.code == "sharing_keys" and err.value.params["what"] == "a"
    idle = [sharing.Member("x", "Nothing asked", newpoint.NewPoint(at_bus=members[0].point.at_bus, annual_kwh=0.0))]
    with pytest.raises(sharing.SharingError) as err:
        sharing.compare(idle, hp, ev, ctx)
    assert err.value.code == "sharing_nothing"


def test_where_the_grid_already_breaks_a_limit_nobody_is_left_anything_there(tiny_band):
    """At 0.98 pu the tiny grid's weak feeder is below its lower voltage limit in some hours before
    anyone is added. Any load deepens that through the transformer, so in those hours every rule leaves
    every connection nothing, nothing is firm, and the outcome still holds against that grid."""
    from kapacitet.engine import request as rq
    from kapacitet.engine import sharing

    members = _loads(tiny_band, kw=(20.0, 12.0))
    out = sharing.compare(members, tiny_band["hp"], tiny_band["ev"], _contexts([0.98]))
    side = out["sides"]["import"]
    assert side["mv_pu"] == 0.98 and all(sum(b["baseline_hours"].values()) > 0 for b in side["alone"].values())
    base = rq.model_at(0.98)
    ctx = rq.Context(rq.band_name("existing", 0.98))
    for blocks in [side["alone"], *[o["members"] for o in side["orders"]], side["equal"]["members"]]:
        assert all(b["firm_kw"] == 0.0 and not b["fits"] for b in blocks.values())
    for blocks in [o["members"] for o in side["orders"]] + [side["equal"]["members"]]:
        worse, _ = _worse_hours(tiny_band, members, blocks, 0.98)
        assert worse == 0
        for y in YEARS:
            p0, q0 = ctx.pq(base, y, tiny_band["hp"], tiny_band["ev"])
            broken = base.import_critical_hours(p0, q0)
            assert len(broken)
            for m in members:
                x, *_ = _allocation(tiny_band, members, blocks[m.key], y, margin=0.0)
                assert np.abs(x[broken]).max() < 1e-3


def test_a_study_with_another_connection_beside_it_is_kept_and_reported_with_the_comparison(tiny_band, monkeypatch):
    """Over HTTP: a connection study asked with another connection beside it keeps the comparison with
    the study, seals both together, gives it without its hours unless they are asked for, and its
    report says who is held back first in both languages."""
    import gzip
    import json

    from fastapi.testclient import TestClient

    from kapacitet import paths, seals
    from kapacitet.api import main
    from kapacitet.report import build, pdf
    from kapacitet.report.docx import text_of
    from kapacitet.report.words import t as words

    monkeypatch.setattr(main, "request_band", lambda: (END,))
    main._ENGINE.clear()
    client = TestClient(main.app)
    a, b = (m.point for m in _loads(tiny_band))
    body = {"at_bus": a.at_bus, "service_m": a.service_m, "fuse_a": a.fuse_a, "load_kw": a.load_kw, "annual_kwh": 0,
            "baseline": "existing",
            "beside": [{"label": "Load B", "at_bus": b.at_bus, "service_m": b.service_m, "fuse_a": b.fuse_a,
                        "load_kw": b.load_kw}]}
    # a name given twice, or the studied connection's own, is refused before any work
    twice = client.post("/api/v1/newpoint", json={**body, "beside": body["beside"] * 2})
    assert twice.status_code == 422 and twice.json()["detail"]["code"] == "sharing_keys"
    r = client.post("/api/v1/newpoint", json=body)
    assert r.status_code == 200, r.text
    jid = r.json()["id"]
    job = main.POOL.wait(jid, 900)
    assert job["status"] == "done", job.get("error")
    assert "sharing" in [e["stage"] for e in job["events"]]
    with gzip.open(paths.DATA / "requests" / "newpoints" / f"{jid}.json.gz", "rt", encoding="utf-8") as fh:
        rec = json.load(fh)
    assert seals.verify("newpoint", jid, rec)["ok"]
    side = rec["sharing"]["result"]["sides"]["import"]
    assert rec["sharing"]["studied"] == "studied" and side["members"] == ["studied", "other1"]
    assert rec["sharing"]["others"][0]["label"] == "Load B" and rec["sharing"]["others"][0]["place"]["bus"] == b.at_bus
    assert side["equal"]["members"]["studied"]["held"]["series"]
    assert all(o["verified"]["violations"] == 0 for o in side["orders"] + [side["equal"]])
    # the first in line is the study itself here: nothing of the other's idle cable shows at 400 V
    solo = rec["result"]["consumption"]
    assert side["range"]["studied"]["first"]["kwh"]["median"] == pytest.approx(solo["conditional"]["kwh"]["median"], rel=0.01)
    main.POOL.jobs.pop(jid, None)
    # the list of kept studies says what it was compared with
    assert next(s for s in client.get("/api/v1/newpoint").json()["studies"] if s["id"] == jid)["beside"] == ["Load B"]
    light = client.get(f"/api/v1/newpoint/{jid}").json()
    got = light["sharing"]["result"]["sides"]["import"]
    assert "series" not in got["equal"]["members"]["studied"]["held"] and got["range"] == side["range"]
    full = client.get(f"/api/v1/newpoint/{jid}?series=true").json()
    assert full["sharing"]["result"]["sides"]["import"]["equal"]["members"]["studied"]["held"]["series"]
    rng = side["range"]["studied"]
    for lang in ("en", "sv"):
        doc = client.get(f"/api/v1/newpoint/{jid}/report.docx?lang={lang}")
        assert doc.status_code == 200
        text = text_of(doc.content)
        assert "{" not in text and "None" not in text
        assert words(lang, "np.h.sharing", k=5) in text and words(lang, "np.sh.rule.equal") in text and "Load B" in text
        assert words(lang, "np.sh.this") in text and words(lang, "np.m.share")[:40] in text
    assert rng["first"]["kwh"]["median"] <= rng["equal"]["kwh"]["median"] <= rng["last"]["kwh"]["median"]
    if pdf.available():
        first = client.get(f"/api/v1/newpoint/{jid}/report.pdf?lang=en")
        assert first.status_code == 200 and first.content.startswith(b"%PDF")
        assert build.point_pdf({**rec, "seal": light["seal"]}, "en") == first.content
