"""Where the maps' background comes from (finding U16 of the review of 8-12-2026), without data.

The browser asked a public tile server for every map, which does not work without internet and tells
that server which area is looked at. The installation decides (KAPACITET_MAP_TILES), and /meta says
it; the interface makes no map before it knows (web/src/lib/basemap.ts).
"""
from __future__ import annotations

import pytest

from kapacitet.api import main


@pytest.mark.parametrize("raw, basemap", [("", "openfreemap"), ("openfreemap", "openfreemap"), ("off", "off")])
def test_the_default_is_openfreemap_and_off_fetches_nothing(monkeypatch, raw, basemap):
    monkeypatch.setenv("KAPACITET_MAP_TILES", raw)
    out = main.map_basemap()
    assert out["basemap"] == basemap
    assert (out["styles"] is None) == (basemap == "off")
    if basemap == "openfreemap":
        assert out["styles"]["light"].startswith("https://tiles.openfreemap.org/")


def test_a_style_of_the_dsos_own_with_its_credit(monkeypatch):
    monkeypatch.setenv("KAPACITET_MAP_TILES", "https://karta.elnat.example/light.json|https://karta.elnat.example/dark.json")
    monkeypatch.setenv("KAPACITET_MAP_ATTRIBUTION", "© Elnät AB, Lantmäteriet")
    out = main.map_basemap()
    assert out == {"basemap": "custom", "styles": {"light": "https://karta.elnat.example/light.json",
                                                   "dark": "https://karta.elnat.example/dark.json"},
                   "attribution": "© Elnät AB, Lantmäteriet"}
    # one address serves both themes; a path here, and http on this machine, are allowed too
    for raw in ("/tiles/style.json", "http://localhost:8080/style.json", "http://127.0.0.1/style.json"):
        monkeypatch.setenv("KAPACITET_MAP_TILES", raw)
        out = main.map_basemap()
        assert out["basemap"] == "custom" and out["styles"]["dark"] == raw


@pytest.mark.parametrize("raw", ["http://tiles.example.org/style.json", "ftp://x/y", "//evil.example/style.json",
                                 "javascript:alert(1)"])
def test_an_address_the_browser_should_not_fetch_leaves_the_maps_without_a_background(monkeypatch, raw):
    monkeypatch.setenv("KAPACITET_MAP_TILES", raw)
    out = main.map_basemap()
    assert out["basemap"] == "off" and out["styles"] is None and out["error"] == "map_tiles_address"


def test_meta_says_it(monkeypatch):
    from fastapi.testclient import TestClient

    monkeypatch.setenv("KAPACITET_MAP_TILES", "off")
    assert TestClient(main.app).get("/api/v1/meta").json()["map"]["basemap"] == "off"
