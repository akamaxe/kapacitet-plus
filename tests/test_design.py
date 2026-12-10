"""The protection design of a network built here (finding P14 of the review of 8-12-2026).

On a copy of the tiny grid made to look as the builder lays a network (the sections between its
cabinets a feeder's main cable, the rest service cables), without data: the head fuse is on record
and the protection check reads it, a larger cable is laid where the fuse that clears a fault cannot
carry the feeder, a second run gives the same network and the same record, and a network fused
elsewhere is refused. The tiny grid's second feeder mixes two sizes of main cable.
"""
from __future__ import annotations

import json
import shutil

import numpy as np
import pandas as pd
import pandapower as pp
import pytest

from conftest import processed_at, synthetic_profiles
from kapacitet.config import set_overrides


@pytest.fixture
def built(tiny_processed, tmp_path):
    folder = tmp_path / "processed"
    shutil.copytree(tiny_processed, folder)
    buses = pd.read_parquet(folder / "grid" / "buses.parquet")
    cabinets = set(buses.loc[buses["kind"] == "cabinet", "bus"].astype(int))
    lines = pd.read_parquet(folder / "grid" / "lines.parquet")
    lines["kind"] = np.where(lines["to_bus"].astype(int).isin(cabinets), "main", "service")
    assert (lines["kind"] == "main").sum() >= 2
    lines.to_parquet(folder / "grid" / "lines.parquet", index=False)
    from kapacitet import cache

    with processed_at(folder, synthetic_profiles.YEARS):
        try:
            yield folder
        finally:
            set_overrides(None)
            cache.clear_all()


def _head(folder) -> pd.Series:
    """The head section of the feeder that starts with a 150 mm² cable all the way (cabinets KA)."""
    lines = pd.read_parquet(folder / "grid" / "lines.parquet")
    net = pp.from_json(str(folder / "grid" / "net.json"))
    busbar = int(net.trafo["lv_bus"].iloc[0])
    heads = lines[(lines["kind"] == "main") & (lines["from_bus"] == busbar)]
    for r in heads.itertuples():
        mains = lines[(lines["kind"] == "main") & (lines["feeder"] == r.feeder)]
        if len(mains) == 3:
            return lines.loc[r.Index]
    raise AssertionError("no feeder with three main sections")


def _feeder(out: dict, folder) -> dict:
    return next(f for f in out["feeders"] if f["feeder"] == int(_head(folder)["feeder"]))


def _r(folder, line: int) -> float:
    return float(pp.from_json(str(folder / "grid" / "net.json")).line.loc[line, "r_ohm_per_km"])


def test_the_head_fuse_is_on_record_and_the_check_reads_it(built):
    from kapacitet.engine import protection
    from kapacitet.grid import design
    from kapacitet.grid.builder import load_net, load_tables

    out = design.design_and_save()
    assert len(out["feeders"]) == 2
    f = _feeder(out, built)
    assert f["built_cable"] == f["cable"] == "NAYY 4x150 SE" and not f["upgraded"]
    assert f["clears"] and f["carries_peak"] and f["fuse_a"] >= f["needed_a"]
    assert _head(built)["fuse_a"] == f["fuse_a"]
    assert json.loads((built / "grid" / "design.json").read_text(encoding="utf-8")) == out
    _, lines, cust = load_tables()
    check = next(c for c in protection.assess(load_net(), lines, cust)["feeders"] if c["feeder"] == f["feeder"])
    assert check["fuse_a"] == f["fuse_a"] and check["fuse_source"] == "recorded" and check["ok"]
    # the mixed feeder is recorded as built, each section with its own cable
    sections = {s["line"]: s["std_type"] for s in out["built_sections"]}
    assert set(sections.values()) == {"NAYY 4x150 SE", "NAYY 4x50 SE"}


def test_a_larger_cable_where_the_clearing_fuse_cannot_carry_the_feeder_and_the_same_again(built):
    from kapacitet.grid import design

    first = design.design_and_save()
    f = _feeder(first, built)
    head = int(_head(built)["line"])
    r_built = _r(built, head)
    # a margin that asks the head fuse for more than the built cable allows (200 A) and less than
    # what the larger one allows (250 A): only the larger cable carries it
    set_overrides({"cable_design_utilisation": f["peak_a"] / 225.0})
    up = design.design_and_save()
    g = _feeder(up, built)
    assert g["upgraded"] and g["built_cable"] == "NAYY 4x150 SE" and g["cable"] == "AXQJ 4x240/72"
    assert g["fuse_a"] == 250.0 and g["carries_peak"] and g["clears"]
    assert _head(built)["std_type"] == "AXQJ 4x240/72" and _r(built, head) == pytest.approx(0.125)
    # again: back to the builder's cable first, so the same network and the same record
    assert design.design_and_save() == up
    assert _r(built, head) == pytest.approx(0.125)
    # and with the margin as it was, the built cable again
    set_overrides(None)
    assert design.design_and_save() == first
    assert _r(built, head) == pytest.approx(r_built) and _head(built)["std_type"] == "NAYY 4x150 SE"


def test_a_network_fused_elsewhere_is_refused(built):
    from kapacitet.grid import design

    lines = pd.read_parquet(built / "grid" / "lines.parquet")
    lines["fuse_a"] = np.where(lines["kind"] == "main", 160.0, np.nan)
    lines.to_parquet(built / "grid" / "lines.parquet", index=False)
    with pytest.raises(ValueError, match="no design record"):
        design.design_and_save()


def test_the_command_refuses_an_imported_network(built, capsys):
    from kapacitet import pipeline

    # the tiny grid came in through the import contract, and says so in its summary
    assert json.loads((built / "grid" / "summary.json").read_text(encoding="utf-8")).get("imported")
    with pytest.raises(SystemExit, match="imported"):
        pipeline.main(["design"])
    assert not (built / "grid" / "design.json").exists()
