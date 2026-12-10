"""The DSO's recent decisions set against the hourly study (V3 of the review of 8-12-2026).

Reading the DSO's file, the classification by its own rule without envelopes, how a decision and the
application's answer meet, and the route that assesses each request as the application does today. On
the tiny grid, without data, with its "existing" situation precomputed at both ends of the MV band.
"""
from __future__ import annotations

import pandas as pd
import pytest

from test_newpoint import ENDS, tiny_band  # noqa: F401 - the module fixture, built once here too

CUSTOMERS = pd.DataFrame({"cid": range(5), "osm_id": [f"K{i}" for i in range(5)]})


def test_the_file_is_read_with_its_problems_said_by_line():
    from kapacitet.engine import decisions

    text = ("customer_id;pv_kwp;ev_kw;heat_pump;fuse_a;decision;reference\n"
            "K1;6,5;;;;beviljad;2026-118\n"           # Swedish dialect: semicolons, a decimal comma
            "K2;;11;;;avslag;2026-119\n"
            "K9;5;;;;approved;x\n"                     # not a customer of this network
            "K3;5;;;;maybe;x\n"                        # not a decision
            "K4;;;;;refused;x\n")                      # asks for nothing
    rows, problems = decisions.read(text, CUSTOMERS)
    assert [(r.cid, r.decision, r.request["pv_kwp"], r.request["ev_kw"]) for r in rows] == [(1, "approved", 6.5, 0.0),
                                                                                          (2, "refused", 0.0, 11.0)]
    assert rows[0].reference == "2026-118" and rows[0].line == 2
    assert [(p["line"], p["code"]) for p in problems] == [(4, "customer"), (5, "decision"), (6, "nothing_asked")]
    by_cid, _ = decisions.read("cid,pv_kwp,decision\n3,4,conditions\n", CUSTOMERS)
    assert by_cid[0].cid == 3 and by_cid[0].decision == "conditions"


@pytest.mark.parametrize("text, code", [("customer_id,pv_kwp\nK1,5\n", "decisions_columns"),
                                        ("customer_id,decision\n", "decisions_empty"),
                                        ("customer_id,pv_kwp,decision\nK9,5,approved\n", "decisions_no_rows")])
def test_a_file_that_cannot_be_compared_is_refused_whole(text, code):
    from kapacitet.engine import decisions

    with pytest.raises(decisions.DecisionsError) as err:
        decisions.read(text, CUSTOMERS)
    assert err.value.code == code


def test_the_answer_is_classified_by_the_dsos_rule_and_set_against_the_decision():
    from kapacitet.engine import decisions

    static_yes = {"static": {"pv": {"approved": True}}, "per_year": [{"hours_limited": 0}], "verification": {}}
    hourly_yes = {"static": {"pv": {"approved": False}}, "per_year": [{"hours_limited": 0}, {"hours_limited": 0}],
                  "verification": {}}
    neither = {"static": {"pv": {"approved": False}}, "per_year": [{"hours_limited": 3}], "verification": {}}
    assert decisions.classify(static_yes)["outcome"] == "firm"
    assert decisions.classify(hourly_yes) | {"reasons": []} == {"outcome": "hourly", "static": False, "hourly": True,
                                                                "held_hours": 0, "reasons": [], "static_parts": {"pv": False}}
    assert decisions.classify(neither)["held_hours"] == 3 and not decisions.classify(neither)["hourly"]
    assert decisions.agreement("refused", decisions.classify(hourly_yes)) == "dso_no_hourly_yes"
    assert decisions.agreement("approved", decisions.classify(neither)) == "dso_yes_hourly_no"
    assert decisions.agreement("conditions", decisions.classify(static_yes)) == "both_yes"
    assert decisions.agreement("refused", decisions.classify(neither)) == "both_no"
    # every row assessed, the counts from them, and one that fails is said and does not stop the rest
    rows, _ = decisions.read("cid,pv_kwp,decision\n1,5,refused\n2,5,approved\n3,5,approved\n", CUSTOMERS)
    answers = {1: hourly_yes, 2: neither}

    def assess(d):
        if d.cid == 3:
            raise RuntimeError("no answer")
        return answers[d.cid]

    seen = []
    out = decisions.compare(rows, assess, emit=lambda s, p: seen.append(p["i"]))
    assert seen == [1, 2, 3] and out["assessed"] == 2 and out["failed"] == 1
    assert out["counts"] == {"both_yes": 0, "both_no": 0, "dso_no_hourly_yes": 1, "dso_yes_hourly_no": 1}
    table = decisions.table_bytes(out).decode("utf-8-sig")
    assert table.splitlines()[0].startswith("line;reference;customer_id") and "no answer" in table


def test_the_api_assesses_each_request_as_the_application_does(tiny_band, monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from kapacitet import paths
    from kapacitet.api import main

    monkeypatch.setattr(main, "request_band", lambda: ENDS)
    monkeypatch.setattr(paths, "DATA", tmp_path)             # where data/requests/decisions.json goes
    main._ENGINE.clear()
    client = TestClient(main.app)
    assert client.get("/api/v1/decisions").status_code == 404
    bad = client.post("/api/v1/decisions", json={"csv": "cid,pv_kwp\n1,5\n"})
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "decisions_columns"
    r = client.post("/api/v1/decisions", json={"csv": "cid,pv_kwp,ev_kw,decision\n1,3,,approved\n2,,11,refused\n99,3,,approved\n",
                                               "name": "beslut.csv"})
    assert r.status_code == 200, r.text
    assert r.json()["rows"] == 2 and [p["code"] for p in r.json()["problems"]] == ["customer"]
    job = main.POOL.wait(r.json()["id"], 600)
    assert job["status"] == "done", job.get("error")
    doc = client.get("/api/v1/decisions").json()
    assert doc["file"] == "beslut.csv" and doc["situation"] == "existing" and doc["assessed"] == 2
    assert {row["agreement"] for row in doc["rows"]} <= {"both_yes", "both_no", "dso_no_hourly_yes", "dso_yes_hourly_no"}
    assert all("app" in row for row in doc["rows"])
    csv = client.get("/api/v1/decisions.csv")
    assert csv.status_code == 200 and csv.text.lstrip("\ufeff").startswith("line;")


def test_the_report_carries_the_comparison_and_every_disagreement():
    from kapacitet.report import model
    from kapacitet.report.words import W

    def w(key, **values):
        return W[key]["en"].format(**values)

    def n(x, d=0):
        return model.number(x, d, "en")

    doc = {"assessed": 3, "dso_yes": 2, "static_yes": 1, "hourly_yes": 2, "compared_at": "2026-12-10T12:00:00+00:00",
           "counts": {"both_yes": 1, "both_no": 0, "dso_no_hourly_yes": 1, "dso_yes_hourly_no": 1},
           "rows": [{"line": 2, "cid": 1, "reference": "A-1", "address": "Gatan 1", "decision": "approved", "agreement": "both_yes",
                     "request": {"pv_kwp": 6.0}, "app": {"hourly": True, "held_hours": 0}},
                    {"line": 3, "cid": 2, "reference": "A-2", "address": "Gatan 2", "decision": "refused",
                     "agreement": "dso_no_hourly_yes", "request": {"ev_kw": 11.0}, "app": {"hourly": True, "held_hours": 0}},
                    {"line": 4, "cid": 3, "reference": "A-3", "address": "Gatan 3", "decision": "approved",
                     "agreement": "dso_yes_hourly_no", "request": {"pv_kwp": 10.0}, "app": {"hourly": False, "held_hours": 7}}]}
    blocks = model._decisions(doc, w, n)
    text = repr(blocks)
    assert "The DSO's recent decisions and the hourly study" in text and "the hourly study 2" in text
    assert "A-2" in text and "A-3" in text and "A-1" not in text          # only the disagreements are listed
    assert "7 h over a limit" in text and "11 kW charger" in text          # the report drops a trailing .0
    assert model._decisions({}, w, n) == []
