"""A new connection point (finding U13 of the review of 8-12-2026) and the hours a connection with
conditions would be held back there (V4).

On the tiny grid, without data, with its "existing" situation precomputed at both ends of the MV band:
the point is a new bus on a new service cable, it changes nothing while it takes nothing, and every
figure it gives holds in every hour of the record with the nonlinear power flow, a little more not.
"""
from __future__ import annotations

import numpy as np
import pytest

from conftest import synthetic_profiles, tiny_grid
from kapacitet.config import A

YEARS = synthetic_profiles.YEARS
ENDS = (0.98, 1.06)


@pytest.fixture(scope="module")
def tiny_band(tiny_processed, tmp_path_factory):
    import shutil

    from kapacitet import cache
    from kapacitet.engine import request as rq
    from kapacitet.engine.run import background_masks

    folder = tmp_path_factory.mktemp("newpoint") / "data" / "processed"
    shutil.copytree(tiny_processed, folder)
    with tiny_grid(folder):
        for e in ENDS:
            m = rq.model_at(e)
            hp, ev = background_masks(m.C)
            rq.precompute(m, rq.band_name("existing", e), YEARS, hp, ev)
        yield {"hp": hp, "ev": ev, "base": rq.model_at(ENDS[0])}
        cache.clear_all()


def _far_cabinet(m) -> int:
    from kapacitet.engine import newpoint

    cands = newpoint.candidates(m)
    return max((c for c in cands if c["kind"] == "cabinet"), key=lambda c: c["dist_m"])["bus"]


def test_the_point_connects_at_a_cabinet_and_refuses_what_it_cannot_assess(tiny_band):
    from kapacitet.engine import newpoint

    m = tiny_band["base"]
    cands = newpoint.candidates(m)
    customer_buses = set(int(b) for b in m.cust["bus"])
    assert cands and not ({c["bus"] for c in cands} & customer_buses)
    assert {"cabinet"} <= {c["kind"] for c in cands}
    with pytest.raises(newpoint.NewPointError) as err:
        newpoint.validate(m, newpoint.NewPoint(at_bus=int(m.cust["bus"].iloc[0])))
    assert err.value.code == "newpoint_bus_has_customers"
    for point, code in ((newpoint.NewPoint(at_bus=10_000), "newpoint_bus_unknown"),
                        (newpoint.NewPoint(at_bus=cands[0]["bus"], service_m=0), "newpoint_service_length"),
                        (newpoint.NewPoint(at_bus=cands[0]["bus"], fuse_a=5), "newpoint_fuse"),
                        (newpoint.NewPoint(at_bus=cands[0]["bus"], service_type="NOPE 4x1"), "newpoint_cable_unknown")):
        with pytest.raises(newpoint.NewPointError) as err:
            newpoint.validate(m, point)
        assert err.value.code == code


def test_a_point_that_takes_nothing_changes_nothing(tiny_band):
    from kapacitet.engine import newpoint
    from kapacitet.engine import request as rq

    m = tiny_band["base"]
    point = newpoint.NewPoint(at_bus=_far_cabinet(m), service_m=30.0)
    ext = newpoint.extend(m, point)
    assert ext.C == m.C + 1 and len(ext.lines) == len(m.lines) + 1
    assert ext.lines.iloc[-1]["from_bus"] == point.at_bus and ext.lines.iloc[-1]["std_type"] == A("service_cable_type")
    p0, q0 = rq.Context(rq.band_name("existing", 0.98)).pq(m, YEARS[0], tiny_band["hp"], tiny_band["ev"])
    H = p0.shape[1]
    a = m.solve(p0, q0)
    b = ext.solve(np.vstack([p0, np.zeros((1, H))]), np.vstack([q0, np.zeros((1, H))]))
    rows = [int(np.flatnonzero(ext.check_rows == r)[0]) for r in m.check_rows]
    assert np.abs(np.abs(a.v[m.check_rows]) - np.abs(b.v[ext.check_rows[rows]])).max() < 1e-5
    assert np.abs(a.trafo_loading - b.trafo_loading).max() < 1e-3


def _worse_hours(ext, side, years, pq, size, point, household_on=True):
    """Every hour of every year solved in full: the hours the point at `size` makes worse, with the
    tolerances of every later check (1e-6 pu, 1e-4 %): the search holds itself to none, so a state it
    settles exactly at a limit is not read past it by a solve of another batch."""
    from kapacitet.engine import newpoint

    out = 0
    for y in years:
        p0, q0 = pq(y)
        H = p0.shape[1]
        yr = newpoint._Year(year=y, hh=newpoint.household(point, y), g=newpoint.pv_per_kw(point, y))
        pn, qn = newpoint._injection(side, yr, size, np.arange(H), household_on)
        P, Q = np.vstack([p0, pn[None, :]]), np.vstack([q0, qn[None, :]])
        P0, Q0 = np.vstack([p0, np.zeros((1, H))]), np.vstack([q0, np.zeros((1, H))])
        out += int(ext.worsened(ext.solve(P, Q), P, ext.solve(P0, Q0), P0, side).sum())
    return out


def test_every_figure_holds_in_every_hour_and_a_little_more_does_not(tiny_band):
    from kapacitet.engine import newpoint
    from kapacitet.engine import request as rq

    m = tiny_band["base"]
    hp, ev = tiny_band["hp"], tiny_band["ev"]
    point = newpoint.NewPoint(at_bus=_far_cabinet(m), service_m=40.0, fuse_a=35, pv_kw_ac=60.0, load_kw=40.0,
                              annual_kwh=6000.0)
    ctxs = newpoint.contexts_for("existing", list(ENDS), band=True)
    seen = []
    out = newpoint.assess(point, hp, ev, ctxs, emit=lambda s, p: seen.append(s))
    assert seen[0] == "states" and seen[-1] == "done" and "production" in seen and "consumption" in seen
    prod, cons = out["production"], out["consumption"]
    assert cons["mv_pu"] == 0.98 and prod["mv_pu"] in ENDS
    assert 0.0 <= cons["room_with_household_kw"] <= cons["room_kw"] + 1e-6
    assert cons["static_with_household_kw"] <= cons["static_kw"] + 1e-6
    for side, room, end, alone in (("export", prod["room_kw"], prod["mv_pu"], True),
                                   ("import", cons["room_kw"], 0.98, False),
                                   ("import", cons["room_with_household_kw"], 0.98, True)):
        base = rq.model_at(end)
        ext = newpoint.extend(base, point)
        ctx = ctxs[end]

        def pq(y, ctx=ctx, base=base):
            return ctx.pq(base, y, hp, ev)

        if side == "import" and alone and not cons["household_fits"]:
            # the household alone breaks a limit: nothing fits on top of it, and the answer says so
            assert room == 0.0 and _worse_hours(ext, side, YEARS, pq, 0.0, point) > 0
            assert not cons["fits"]["hourly"]
            continue
        assert _worse_hours(ext, side, YEARS, pq, room, point, household_on=alone) == 0, (side, room)
        if room < newpoint.MAX_KW - 1:
            assert _worse_hours(ext, side, YEARS, pq, room + max(1.0, 0.05 * room), point, household_on=alone) > 0
    # the verdicts follow the figures
    assert prod["fits"]["hourly"] == (60.0 <= prod["room_kw"] + 1e-6)
    assert cons["fits"]["hourly"] == (40.0 <= cons["room_with_household_kw"] + 1e-6)
    entitlement = 3 * 230 * 35 / 1000 * A("load_power_factor")
    assert cons["entitlement_kw"] == pytest.approx(entitlement)
    assert cons["entitlement_fits"]["hourly"] == (entitlement <= cons["room_kw"] + 1e-6)
    # what does not fit in every hour is held back some hours with conditions, and the years are all there
    for part, asked in ((prod, 60.0), (cons, 40.0)):
        if asked > part["room_with_household_kw" if part is cons else "room_kw"] + 1e-6:
            cond = part["conditional"]
            assert [r["year"] for r in cond["years"]] == list(YEARS)
            # every year verified with the nonlinear power flow, as an approval is
            assert cond["hours"]["max"] > 0 and all(r["verified"] for r in cond["years"])
            # the year whose hour binds the firm figure holds a larger connection back in some hour:
            # a linear room left unverified said none (the first medium-voltage case)
            by_year = {r["year"]: r["hours"] for r in cond["years"]}
            if part.get("binding") and part["binding"].get("year") in by_year:
                assert by_year[part["binding"]["year"]] > 0, (part["binding"], by_year)
        else:
            assert "conditional" not in part


def test_a_grid_already_below_its_lower_limit_takes_no_new_load_and_says_why(tiny_band):
    """At 0.98 pu the tiny grid's weak feeder is below its lower voltage limit in some hours before
    anyone is added; a load anywhere deepens that drop through the transformer, so nothing fits."""
    from kapacitet.engine import newpoint

    m = tiny_band["base"]
    near = min((c for c in newpoint.candidates(m) if c["kind"] == "cabinet"), key=lambda c: c["dist_m"])["bus"]
    out = newpoint.assess(newpoint.NewPoint(at_bus=near, load_kw=5.0, annual_kwh=4000.0), tiny_band["hp"], tiny_band["ev"],
                          newpoint.contexts_for("existing", [0.98], band=True))
    cons = out["consumption"]
    assert sum(cons["baseline_hours"].values()) > 0
    assert cons["room_kw"] == 0.0 and not cons["household_fits"] and not cons["fits"]["hourly"]
    assert cons["binding"]["reason_code"] == "under_v"


def test_near_the_transformer_the_household_fits_and_the_load_on_top_holds(tiny_band):
    """At 1.06 pu the same grid breaks nothing before the point: the household fits near the
    transformer, and the load on top of it holds in every hour."""
    from kapacitet.engine import newpoint
    from kapacitet.engine import request as rq

    m = tiny_band["base"]
    near = min((c for c in newpoint.candidates(m) if c["kind"] == "cabinet"), key=lambda c: c["dist_m"])["bus"]
    point = newpoint.NewPoint(at_bus=near, service_m=15.0, fuse_a=25, load_kw=5.0, annual_kwh=4000.0)
    out = newpoint.assess(point, tiny_band["hp"], tiny_band["ev"], newpoint.contexts_for("existing", [1.06], band=True))
    cons = out["consumption"]
    assert sum(cons["baseline_hours"].values()) == 0
    assert cons["household_fits"] and 0.0 < cons["room_with_household_kw"] < cons["room_kw"]
    ext = newpoint.extend(rq.model_at(1.06), point)
    ctx = rq.Context(rq.band_name("existing", 1.06))

    def pq(y):
        return ctx.pq(rq.model_at(1.06), y, tiny_band["hp"], tiny_band["ev"])

    room = cons["room_with_household_kw"]
    assert _worse_hours(ext, "import", YEARS, pq, room, point) == 0
    if room < newpoint.MAX_KW - 1:
        assert _worse_hours(ext, "import", YEARS, pq, room + max(1.0, 0.05 * room), point) > 0


def test_a_larger_fuse_than_the_point_carries_is_said(tiny_band):
    from kapacitet.engine import newpoint

    m = tiny_band["base"]
    small = newpoint.assess(newpoint.NewPoint(at_bus=_far_cabinet(m), fuse_a=16, annual_kwh=0.0),
                            tiny_band["hp"], tiny_band["ev"], newpoint.contexts_for("existing", [0.98], band=True))
    assert "production" not in small and small["consumption"]["room_kw"] == small["consumption"]["room_with_household_kw"]
    big = newpoint.assess(newpoint.NewPoint(at_bus=_far_cabinet(m), fuse_a=400, annual_kwh=0.0),
                          tiny_band["hp"], tiny_band["ev"], newpoint.contexts_for("existing", [0.98], band=True))
    assert big["consumption"]["room_kw"] == pytest.approx(small["consumption"]["room_kw"])
    assert not big["consumption"]["entitlement_fits"]["hourly"]


def test_the_api_assesses_a_new_point_in_the_pool(tiny_band, monkeypatch):
    """The routes: the places and cables, a refusal at once, an assessment followed to its answer."""
    from fastapi.testclient import TestClient

    from kapacitet.api import main

    monkeypatch.setattr(main, "request_band", lambda: ENDS)
    main._ENGINE.clear()
    client = TestClient(main.app)
    places = client.get("/api/v1/newpoint/places").json()
    assert places["places"] and places["defaults"]["service_type"] == A("service_cable_type")
    assert A("service_cable_type") in places["cable_types"] and places["situation"] == "existing"
    m = tiny_band["base"]
    r = client.post("/api/v1/newpoint", json={"at_bus": int(m.cust["bus"].iloc[0])})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "newpoint_bus_has_customers"
    at = _far_cabinet(m)
    r = client.post("/api/v1/newpoint", json={"at_bus": at, "load_kw": 3.0, "annual_kwh": 0, "baseline": "existing"})
    assert r.status_code == 200, r.text
    jid = r.json()["id"]
    job = main.POOL.wait(jid, 300)
    assert job["status"] == "done", job.get("error")
    stream = client.get(f"/api/v1/newpoint/{jid}/events").text
    assert "event: states" in stream and "event: consumption" in stream and "event: end" in stream
    answer = client.get(f"/api/v1/newpoint/{jid}").json()
    assert answer["situation"] == "existing" and answer["point"]["at_bus"] == at
    assert answer["consumption"]["mv_pu"] == 0.98 and "production" not in answer
    # a write is JSON (api/guard.py), a DELETE too
    assert client.request("DELETE", f"/api/v1/newpoint/{jid}", json={}).status_code == 409
    assert client.get("/api/v1/newpoint/abcdefabcdef").status_code == 404


def _held_back(tiny_band):
    """A load far larger than the far cabinet takes in every hour: a connection with conditions."""
    from kapacitet.engine import newpoint

    m = tiny_band["base"]
    point = newpoint.NewPoint(at_bus=_far_cabinet(m), service_m=40.0, fuse_a=200, load_kw=200.0, annual_kwh=0.0)
    out = newpoint.assess(point, tiny_band["hp"], tiny_band["ev"], newpoint.contexts_for("existing", [0.98], band=True))
    return point, out


def test_a_connection_with_conditions_gets_the_grids_own_room_in_every_hour_held_back(tiny_band):
    """Each hour held back is given the room the grid has, verified: that much holds with the nonlinear
    power flow, and a little more breaks a limit (the linear room alone held a solar farm back more
    than the grid does, on the first medium-voltage case)."""
    from kapacitet.engine import newpoint
    from kapacitet.engine import request as rq

    point, out = _held_back(tiny_band)
    cons = out["consumption"]
    cond = cons["conditional"]
    assert cond["asked_kw"] == 200.0 and cond["cap_kw"] == pytest.approx(250.0)
    assert cond["firm_kw"] == pytest.approx(cons["room_with_household_kw"])
    base = rq.model_at(0.98)
    ext = newpoint.extend(base, point)
    ctx = rq.Context(rq.band_name("existing", 0.98))
    held = 0
    for yr in cond["series"]:
        if not yr["hour"]:
            continue
        p0, q0 = ctx.pq(base, yr["year"], tiny_band["hp"], tiny_band["ev"])
        idx = np.array(yr["hour"])
        room = np.array(yr["room_kw"])
        zero = np.zeros((1, len(idx)))
        P0, Q0 = np.vstack([p0[:, idx], zero]), np.vstack([q0[:, idx], zero])

        def worse(x):
            load = np.maximum(x, 0.0)
            P = np.vstack([p0[:, idx], -load[None, :]])
            Q = np.vstack([q0[:, idx], newpoint._q_of(load, np.zeros_like(load))[None, :]])
            return rq._worse(ext, "import", P, Q, P0, Q0)

        assert not worse(room - 1e-3).any(), yr["year"]                     # what it is given holds
        assert worse(room + 0.02 * cond["cap_kw"]).all(), yr["year"]          # and a little more does not
        # the firm size is never held back
        assert (room >= cond["firm_kw"] - 1e-6).all()
        held += len(idx)
    assert held == sum(r["hours"] for r in cond["years"]) > 0
    # what the report reads: sizes from the firm one up, a smaller size held back less
    curve = cond["sizes"]["curve"]
    assert curve[0]["kw"] == pytest.approx(cond["firm_kw"]) and curve[0]["median_pct"] == 0.0
    assert all(b["median_pct"] >= a["median_pct"] - 1e-12 for a, b in zip(curve, curve[1:]))
    assert cond["causes"] and all(c.get("kind") for c in cond["causes"])


def test_a_connection_study_is_kept_sealed_and_reported(tiny_band, monkeypatch):
    """The routes of a connection study: kept with its context and sealed, listed, its report as PDF
    and DOCX in both languages from what was kept, and its hours held back as a file."""
    import gzip
    import json

    from fastapi.testclient import TestClient

    from kapacitet import paths, seals
    from kapacitet.api import main
    from kapacitet.report import build, pdf
    from kapacitet.report.docx import text_of

    monkeypatch.setattr(main, "request_band", lambda: (0.98,))
    main._ENGINE.clear()
    client = TestClient(main.app)
    at = _far_cabinet(tiny_band["base"])
    r = client.post("/api/v1/newpoint", json={"at_bus": at, "load_kw": 200.0, "annual_kwh": 0, "fuse_a": 200,
                                              "baseline": "existing"})
    assert r.status_code == 200, r.text
    jid = r.json()["id"]
    job = main.POOL.wait(jid, 600)
    assert job["status"] == "done", job.get("error")
    kept = paths.DATA / "requests" / "newpoints" / f"{jid}.json.gz"
    assert kept.is_file()
    with gzip.open(kept, "rt", encoding="utf-8") as fh:
        rec = json.load(fh)
    assert rec["context"]["place"]["bus"] == at and rec["context"]["route"][0]["new"]
    assert seals.verify("newpoint", jid, rec)["ok"]
    listed = client.get("/api/v1/newpoint").json()["studies"]
    assert listed[-1 if len(listed) == 1 else 0]["id"] == jid
    # the answer without its hours, and from what was kept once the pool has let it go
    light = client.get(f"/api/v1/newpoint/{jid}").json()
    assert "series" not in light["consumption"]["conditional"] and light["saved"] and light["seal"]["digest"]
    main.POOL.jobs.pop(jid, None)
    again = client.get(f"/api/v1/newpoint/{jid}").json()
    assert again["consumption"]["conditional"]["share_pct"] == light["consumption"]["conditional"]["share_pct"]
    csv = client.get(f"/api/v1/newpoint/{jid}/hours.csv")
    assert csv.status_code == 200 and csv.text.startswith("side,weather_year,hour_of_year")
    assert len(csv.text.strip().splitlines()) - 1 == sum(r["hours"] for r in again["consumption"]["conditional"]["years"])
    for lang in ("en", "sv"):
        doc = client.get(f"/api/v1/newpoint/{jid}/report.docx?lang={lang}")
        assert doc.status_code == 200
        text = text_of(doc.content)
        assert "{" not in text and "None" not in text and f"KAP-NP-{jid.upper()}" in text
    if pdf.available():
        first = client.get(f"/api/v1/newpoint/{jid}/report.pdf?lang=en")
        assert first.status_code == 200 and first.content.startswith(b"%PDF")
        # the same kept study gives the same file, byte for byte
        assert build.point_pdf({**rec, "seal": light["seal"]}, "en") == first.content
    assert client.get("/api/v1/newpoint/abcdefabcdef/report.pdf").status_code == 404
