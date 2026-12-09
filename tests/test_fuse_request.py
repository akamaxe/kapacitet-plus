"""Another main fuse in a connection request (finding U13 of the review of 8-12-2026): the commonest
request a DSO gets was not in the form. The request is assessed with the fuse it asks for, and the
answer says what the fuse itself adds against what the connection point can take.

These run without data: the customers table and the consumption study are stand-ins.
"""
from __future__ import annotations

import json

import pandas as pd
import pytest


@pytest.fixture
def house(tmp_path, monkeypatch):
    """One house on a 16 A fuse, and a consumption study that gives it 20 kW of room in every hour
    and 5 kW in the static snapshot."""
    from kapacitet.engine import request as rq

    cust = pd.DataFrame({"cid": [0, 1], "fuse_a": [16, 25], "fuse_kva": [11.04, 17.25]})
    monkeypatch.setattr(rq, "customers", lambda: cust)
    results = tmp_path / "results"
    results.mkdir()
    (results / "consumption.json").write_text(json.dumps(
        {"nodal": {"customers": [1, 0], "timeseries_kw": [40.0, 20.0], "static_kw": [9.0, 5.0]}}), encoding="utf-8")
    monkeypatch.setattr(rq, "processed", lambda *parts: tmp_path.joinpath(*parts))
    return rq


def test_a_request_is_assessed_with_the_fuse_it_asks_for(house):
    rq = house
    cust = rq.customers()
    assert rq.fuse_of(rq.Request(cid=0), cust.loc[0]) == (16.0, 11.04)
    a, kva = rq.fuse_of(rq.Request(cid=0, fuse_a=25.0), cust.loc[0])
    assert (a, kva) == (25.0, pytest.approx(17.25))
    # the solar a house may export is never above what its fuse carries: the one asked for
    big = rq.Request(cid=0, pv_kwp=30.0)
    assert rq.pv_cap(big, rq.fuse_of(big, cust.loc[0])[1]) == pytest.approx(11.04)
    bigger = rq.Request(cid=0, pv_kwp=30.0, fuse_a=35.0)
    assert rq.pv_cap(bigger, rq.fuse_of(bigger, cust.loc[0])[1]) == pytest.approx(3 * 230 * 35 / 1000)
    # the inverter's own rating, when it is given, in place of the panels' over the DC/AC ratio
    small = rq.Request(cid=0, pv_kwp=12.0, pv_kw_ac=8.0)
    assert rq.pv_cap(small, 11.04) == 8.0


def test_the_fuse_itself_is_set_against_what_the_connection_point_takes(house):
    rq = house
    assert rq.fuse_upgrade(rq.Request(cid=0, ev_kw=11.0)) is None          # no fuse asked for
    up = rq.fuse_upgrade(rq.Request(cid=0, fuse_a=25.0))
    assert (up["from_a"], up["to_a"]) == (16.0, 25.0)
    assert up["added_kva"] == pytest.approx(17.25 - 11.04)
    from kapacitet.config import A

    assert up["added_kw"] == pytest.approx((17.25 - 11.04) * A("load_power_factor"))
    # the house's own row of the study, whatever order the study lists the customers in
    assert (up["room_hourly_kw"], up["room_static_kw"]) == (20.0, 5.0)
    assert up["entitlement_fits_hourly"] is True and up["entitlement_fits_static"] is False
    # a fuse that adds more than the hourly room does not fit either way
    large = rq.fuse_upgrade(rq.Request(cid=0, fuse_a=63.0))
    assert large["entitlement_fits_hourly"] is False and large["entitlement_fits_static"] is False


def test_without_the_consumption_study_the_room_is_not_guessed(house, tmp_path):
    rq = house
    (tmp_path / "results" / "consumption.json").unlink()
    up = rq.fuse_upgrade(rq.Request(cid=0, fuse_a=25.0))
    assert up["room_hourly_kw"] is None and up["entitlement_fits_hourly"] is None
    assert up["room_static_kw"] is None and up["entitlement_fits_static"] is None
    assert up["added_kva"] == pytest.approx(6.21)


def test_the_api_takes_the_fuse_the_inverter_and_a_free_charger_power():
    from kapacitet.api.main import RequestIn

    body = RequestIn(cid=3, pv_kwp=12.0, pv_kw_ac=8.0, pv_phases=3, ev_kw=7.4, ev_phases=1, fuse_a=25)
    req = body.engine_request()
    assert (req.pv_kw_ac, req.pv_phases, req.ev_kw, req.ev_phases, req.fuse_a) == (8.0, 3, 7.4, 1, 25.0)
    from kapacitet.engine.queue import engine_request

    again = engine_request(body.model_dump(), "static")
    assert (again.fuse_a, again.pv_kw_ac, again.pv_phases) == (25.0, 8.0, 3)


def test_the_rule_sends_a_fuse_the_connection_point_cannot_carry_to_a_person():
    """The automatic rule never declines: an entitlement that does not fit, or one nobody computed the
    room for, goes to a person with the reason; a fuse alone that fits is firm (by the static
    snapshot) or by the hourly study."""
    from kapacitet.engine import rules

    th = rules.Thresholds(3.0, 5.0, 1.0)
    fits = {"added_kva": 6.21, "added_kw": 6.0, "room_hourly_kw": 20.0, "room_static_kw": 9.0,
            "entitlement_fits_hourly": True, "entitlement_fits_static": True}
    assert rules.verdict({"fuse_upgrade": fits}, th, envelopes=False) == {"outcome": "firm", "reasons": []}
    hourly = {**fits, "room_static_kw": 5.0, "entitlement_fits_static": False}
    assert rules.verdict({"fuse_upgrade": hourly}, th, envelopes=False)["outcome"] == "hourly"
    with_env = rules.verdict({"fuse_upgrade": hourly}, th, envelopes=True)
    assert with_env["outcome"] == "review" and with_env["reasons"][0]["code"] == "fuse_static"
    over = rules.verdict({"fuse_upgrade": {**fits, "room_hourly_kw": 4.0, "entitlement_fits_hourly": False},
                          "static": {"ev": {"approved": True}}}, th, envelopes=False)
    assert over["outcome"] == "review" and over["reasons"][0]["code"] == "fuse_entitlement"
    assert over["reasons"][0]["params"] == {"kw": 6.0, "room": 4.0}
    unknown = rules.verdict({"fuse_upgrade": {**fits, "room_hourly_kw": None, "entitlement_fits_hourly": None}}, th)
    assert unknown["outcome"] == "review" and unknown["reasons"][0]["code"] == "fuse_room_unknown"
    # a smaller fuse adds nothing to the network, and the devices with it are judged as ever
    smaller = {"added_kva": -6.21, "entitlement_fits_hourly": None}
    assert rules.verdict({"fuse_upgrade": smaller, "static": {"pv": {"approved": True}}}, th)["outcome"] == "firm"
    # no signed rule names a fuse, so the rule in force never decides one on its own
    assert "fuse" in rules.request_kinds({"cid": 1, "fuse_a": 25})
    signed = {"thresholds": {"curtailment_mean_pct": 3.0, "curtailment_p90_pct": 5.0, "ev_unserved_pct": 1.0},
              "valid_until": "2999-01-01", "request_kinds": ["pv", "ev", "hp", "battery"], "max_pv_kwp": 40}
    from datetime import date

    assert rules.scope(signed, {"cid": 1, "ev_kw": 11, "fuse_a": 25}, th, date(2026, 12, 9)) == "out_of_scope"
    assert rules.scope(signed, {"cid": 1, "ev_kw": 11}, th, date(2026, 12, 9)) is None
