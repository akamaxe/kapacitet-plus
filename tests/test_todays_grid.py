"""Today's grid as the situation a request meets (finding U8 of the review of 8-12-2026).

"Today" on the request screen was a street filled to the static limit. Where a network comes with
its equipment records, the grid as it is today ("existing": the solar on record, and nobody added)
is a situation of its own, the one a request and an application meet first; a network without
records has no today to show and keeps the planning situation alone. These run without data.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest


@pytest.fixture
def stage(monkeypatch, tmp_path):
    """The requests stage with its work recorded instead of done."""
    from kapacitet.engine import request, run, run_extra, scenario

    made: list[str] = []
    (tmp_path / "results").mkdir()
    (tmp_path / "results" / "hourly.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(request, "precompute", lambda model, name, years, hp, ev: made.append(name))
    monkeypatch.setattr(run, "model", lambda: SimpleNamespace(C=3))
    monkeypatch.setattr(run, "background_masks", lambda customers: (None, None))
    monkeypatch.setattr(run, "band_models", lambda: {0.98: "low", 1.06: "high"})
    monkeypatch.setattr(run_extra, "processed", lambda *parts: tmp_path.joinpath(*parts))
    return SimpleNamespace(made=made, run=lambda **k: run_extra.request_baselines([2025], **k),
                           records=lambda yes: monkeypatch.setattr(scenario, "existing", lambda: {"recorded": yes}))


def test_todays_grid_is_computed_where_the_equipment_is_on_record(stage):
    stage.records(True)
    stage.run(envelopes=False)
    assert stage.made == ["static_mv098", "existing_mv098", "static_mv106", "existing_mv106", "static", "existing"]


def test_a_network_without_records_has_the_planning_situation_alone(stage):
    stage.records(False)
    stage.run(envelopes=False)
    assert stage.made == ["static_mv098", "static_mv106", "static"]
    stage.made.clear()
    stage.run(envelopes=True)                     # with the envelope studies, their scenario too
    assert stage.made == ["static_mv098", "static_mv106", "static", "doe"]


def test_an_application_meets_todays_grid_where_it_is_on_record(monkeypatch):
    from kapacitet import features
    from kapacitet.api import main

    monkeypatch.setattr(features, "on", lambda name: False)
    monkeypatch.setattr(main, "existing_computed", lambda: True)
    assert main.published_situation("static") == "existing"
    assert main.published_situation("doe") == "existing"       # no envelope scenario where they are off
    monkeypatch.setattr(main, "existing_computed", lambda: False)
    assert main.published_situation("static") == "static" == main.published_situation("doe")
    # the envelope scenario is the DSO's own choice where the envelopes are on
    monkeypatch.setattr(features, "on", lambda name: name == "envelopes")
    assert main.published_situation("doe") == "doe"
    monkeypatch.setattr(main, "existing_computed", lambda: True)
    assert main.published_situation("static") == "existing"


def test_the_request_names_todays_grid_and_a_folder_without_it_says_what_to_run(monkeypatch):
    from fastapi import HTTPException

    from kapacitet.api import main

    body = main.RequestIn(cid=0, pv_kwp=5.0, baseline="existing")
    assert body.engine_request().baseline == "existing"
    with pytest.raises(ValueError):
        main.RequestIn(cid=0, pv_kwp=5.0, baseline="tomorrow")
    monkeypatch.setattr(main, "_check_cid", lambda cid: None)
    monkeypatch.setattr(main, "existing_computed", lambda: False)
    with pytest.raises(HTTPException) as refused:
        main._check_request(body)
    assert refused.value.status_code == 404 and refused.value.detail["code"] == "not_computed"
    assert refused.value.detail["file"] == "request/existing.json"
