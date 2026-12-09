"""A project's requests and its queue over the MV band (finding P5 of the review of 8-12-2026).

A project's capacity is the lower of the two ends of the MV band, so its requests are checked there
too: generation at both ends, consumption at the low one, each end on its own model and its own
grid (request.check), and an approval is verified at every end and leaves a grid state at each
(queue.decide with the model at each end). On the tiny grid, without data.
"""
from __future__ import annotations

import json
import shutil

import numpy as np
import pytest

from conftest import processed_at, synthetic_profiles

YEARS = synthetic_profiles.YEARS


@pytest.fixture(scope="module")
def band(tiny_processed, tmp_path_factory):
    """The tiny grid with its capacity, its hourly deployment and the request baselines at each end of
    the band, read until the module's last test: (models by end, hp, ev, the deployment)."""
    from kapacitet.engine import hourly, request as rq, run, run_extra

    folder = tmp_path_factory.mktemp("band-queue") / "processed"
    shutil.copytree(tiny_processed, folder)
    with processed_at(folder, YEARS):
        _, summary = run.capacity(YEARS, 3, 3.0, workers=1, envelopes=False)
        doc, state = hourly.compute(summary)
        hourly.write(doc, state)
        run_extra.request_baselines(YEARS, envelopes=False)
        models = {e: rq.model_at(e) for e in doc["mv_band_pu"]}
        hp, ev = run.background_masks(next(iter(models.values())).C)
        yield models, hp, ev, doc


@pytest.fixture()
def queue_dir(tmp_path, monkeypatch):
    from kapacitet.engine import queue as qu

    monkeypatch.setattr(qu, "folder", lambda: tmp_path / "queue")
    qu.reset()
    yield qu
    qu.reset()


def _checked(band, cid: int, kwp: float, contexts=None, baseline: str = "static") -> dict:
    from kapacitet.engine import request as rq

    models, hp, ev, doc = band
    r = rq.Request(cid=cid, pv_kwp=kwp, baseline=baseline)
    out = rq.check(r, hp, ev, (min(models), max(models)), name="static", contexts=contexts)
    return {"request": dict(r.__dict__), "result": json.loads(json.dumps(out["result"], default=float)),
            "by_end": out["by_end"]}


def _fitting_house(band, taken=(), contexts=None, baseline: str = "static") -> tuple[int, dict]:
    """A house without solar today whose small system the hourly study carries in every hour."""
    from kapacitet.engine import rules

    models, hp, ev, doc = band
    has = set(doc["static_cids"]) | set(taken)
    for cid in range(next(iter(models.values())).C):
        if cid in has:
            continue
        got = _checked(band, cid, 1.0, contexts, baseline)
        if not rules.held_hours(got["result"].get("per_year")):
            return cid, got
    pytest.skip("no house of the tiny grid takes one kilowatt more in every hour")


def test_the_baselines_at_each_end_hold_the_houses_the_capacity_screen_shows(band):
    from kapacitet.engine import request as rq
    from kapacitet.paths import processed

    models, hp, ev, doc = band
    assert list(models) == [0.98, 1.06]
    for e in models:
        name = rq.band_name("static", e)
        base = json.loads(processed("request", f"{name}.json").read_text(encoding="utf-8"))
        assert base["name"] == name and base["pv_cids"] == doc["static_cids"] == base["firm_cids"]
        assert all(processed("request", f"{name}_{y}.npz").exists() for y in YEARS)
        assert rq.baseline_definition(name)["pv_cids"] == doc["static_cids"]


def test_a_request_is_checked_at_both_ends_and_says_which_one_binds(band):
    models, hp, ev, doc = band
    cid, got = _fitting_house(band)
    res = got["result"]
    assert res["mv_band_pu"] == [0.98, 1.06] and set(got["by_end"]) == {"0.98", "1.06"}
    assert set(res["binding_mv_pu"]) == {"consumption", "static", "envelope"}
    assert res["binding_mv_pu"]["static"] in (0.98, 1.06)
    # the static study's verdict is the end that rejects, if either does
    verdicts = [got["by_end"][k]["static"]["pv"]["approved"] for k in ("0.98", "1.06")]
    assert res["static"]["pv"]["approved"] is all(verdicts)
    # nothing asked for but a charger: the low end alone, where consumption is at its worst
    from kapacitet.engine import request as rq

    out = rq.check(rq.Request(cid=cid, ev_kw=3.7, baseline="static"), hp, ev, (0.98, 1.06), name="static")
    assert set(out["by_end"]) == {"0.98"} and out["binding_mv_pu"] == {"consumption": 0.98}


def test_an_approval_is_verified_at_every_end_and_leaves_a_grid_state_at_each(band, queue_dir):
    from kapacitet.engine import request as rq

    qu = queue_dir
    models, hp, ev, doc = band
    cid, got = _fitting_house(band)
    record = {"id": "a00000000001", "request": got["request"], "result": got["result"]}
    item = qu.decide(models, hp, ev, record, "hourly", "firm by the hourly study")
    assert item["decision"] == "firm" and item["basis"] == "hourly"
    left = item["verification"]["all_years"]
    assert left["export_violations_after"] == 0 and item["summary"]

    q = qu.load()
    assert q["version"] == 1 and q["baseline"] == "static" and len(qu.approved(q)) == 1
    names = sorted(p.name for p in qu.folder().glob("state_*.npz"))
    assert names == sorted(f"state_mv{tag}_{y}.v1.npz" for tag in ("098", "106") for y in YEARS)
    assert (qu.folder() / "a00000000001.npz").exists()            # one injection, the same at every end

    ctxs = qu.band_contexts(models)
    assert set(ctxs) == {0.98, 1.06}
    for e, ctx in ctxs.items():
        assert ctx.name == rq.band_name("static", e) and cid in ctx.overrides and set(ctx.states) == set(YEARS)
        assert ctx.label == {"version": 1, "approved": 1, "baseline": "static"}
        for y in YEARS:
            # the state is the grid with the house in it, on that end's model, and inside its limits
            p, qq = ctx.pq(models[e], y, hp, ev)
            assert np.allclose(p[cid], ctx.overrides[cid]["p"][y])
            v = models[e].violations(models[e].solve(p, qq), p)
            assert not v.export_side.any(), (e, y)
            assert np.allclose(ctx.states[y]["pt"].astype(float), p.sum(axis=0), atol=1e-2)
    # the same house, the same injection at both ends
    assert all(np.array_equal(ctxs[0.98].overrides[cid]["p"][y], ctxs[1.06].overrides[cid]["p"][y]) for y in YEARS)
    # the queue on one model has no state of its own here, and says so rather than answer without one
    with pytest.raises(FileNotFoundError):
        qu.context()


def test_the_next_request_meets_the_queue_at_each_end_and_old_states_are_collected(band, queue_dir):
    qu = queue_dir
    models, hp, ev, doc = band
    first, got = _fitting_house(band)
    qu.decide(models, hp, ev, {"id": "b00000000001", "request": got["request"], "result": got["result"]}, "hourly")

    # an answer against the published baseline is refused once the queue holds an approval
    other, alone = _fitting_house(band, taken=(first,))
    with pytest.raises(qu.QueueError, match="evaluate against the queue"):
        qu.decide(models, hp, ev, {"id": "b00000000002", "request": alone["request"], "result": alone["result"]}, "hourly")

    second, after = _fitting_house(band, taken=(first,), contexts=qu.band_contexts(models), baseline="queue")
    assert after["result"]["queue"] == {"version": 1, "approved": 1, "baseline": "static"}
    item = qu.decide(models, hp, ev, {"id": "b00000000003", "request": after["request"], "result": after["result"]},
                     "hourly")
    assert item["decision"] == "firm" and qu.load()["version"] == 2
    names = sorted(p.name for p in qu.folder().glob("state_*.npz"))
    assert names == sorted(f"state_mv{tag}_{y}.v2.npz" for tag in ("098", "106") for y in YEARS)
    ctxs = qu.band_contexts(models)
    assert all({first, second} <= set(c.overrides) for c in ctxs.values())
    # the same house twice, and an answer from before the last approval, are refused
    with pytest.raises(qu.QueueError, match="already approved"):
        qu.decide(models, hp, ev, {"id": "b00000000004", "request": after["request"], "result": after["result"]}, "hourly")


def test_an_envelope_is_not_decided_over_the_band(band, queue_dir):
    qu = queue_dir
    models, hp, ev, doc = band
    cid, got = _fitting_house(band)
    with pytest.raises(qu.QueueError) as exc:
        qu.decide(models, hp, ev, {"id": "c00000000001", "request": got["request"], "result": got["result"]}, "nonfirm")
    assert exc.value.code == "band_firm_only"
    assert qu.load()["version"] == 0 and not list(qu.folder().glob("state_*.npz"))
    # a refusal is recorded and changes nothing in the grid, as on one model
    item = qu.decide(models, hp, ev, {"id": "c00000000002", "request": got["request"], "result": got["result"]},
                     "declined", "not this year")
    assert item["decision"] == "declined" and qu.load()["version"] == 0 and qu.band_contexts(models) != {}
    assert all(not c.overrides for c in qu.band_contexts(models).values())
