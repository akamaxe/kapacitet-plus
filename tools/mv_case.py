"""The first medium-voltage case (V5 of the review of 8-12-2026), synthetic and labelled so.

    python tools/mv_case.py [--source ../data] [--out ../../tmp/mv-case] [--quick] [--reports <dir>]

Makes a data folder of pandapower's CIGRE medium-voltage benchmark (feeder 1, 20 kV, grid/mv_example.py)
with the weather and the household pool of `--source`, computes its grid as it is today at both ends of
an HV band, and assesses three large new connections there as the application assesses a new
connection point (engine/newpoint.py): a 10 MW battery at the substation's busbar, a 2 MW charging hub
at the far end of the feeder and a 5 MW solar farm halfway. For each, what every hour of the weather
record takes and, for what it does not, the hours and the energy a connection with conditions would be
held back in each year: the question product B answers before a promoter signs.

The limits are a medium-voltage planning band of our own (MV_LIMITS), not a DSO's: they are written in
the results beside every figure. Writes docs/mv-first-case.json and docs/mv-first-case.md; the data
folder (`--out`) is a working copy and stays outside the repository. With `--reports`, each case's
connection study is also written there as the application writes it (report/point.py): its PDF report
in English and Swedish, its DOCX and its hours held back as CSV, every figure from the same answer.
The day-ahead prices are read from `--source`'s downloads (its raw/ folder), never fetched.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]

# our placeholders for a medium-voltage study, said in its results: the DSO's own replace them
# (the HV source held between 1.02 and 1.04 pu stands in for the substation's on-load tap changer, which
# holds its 20 kV busbar there: the benchmark's transformer has no tap changer of its own)
MV_LIMITS = {"v_min_pu": 0.95, "v_max_pu": 1.05, "v_margin_pu": 0.0, "voltage_resolution_margin": "fixed",
             "mv_voltage_band_pu": [1.02, 1.04], "thermal_limit_pct": 100.0}
CASES = [
    {"key": "battery", "label": "A 10 MW battery at the substation's 20 kV busbar", "bus_name": "Bus 1",
     "pv_kw_ac": 10000.0, "export_profile": "flat", "load_kw": 10000.0, "fuse_a": 300.0, "service_m": 50.0},
    {"key": "charging", "label": "A 2 MW charging hub at the far end of the feeder", "bus_name": "Bus 11",
     "pv_kw_ac": 0.0, "export_profile": "flat", "load_kw": 2000.0, "fuse_a": 63.0, "service_m": 200.0},
    {"key": "solar", "label": "A 5 MW solar farm halfway along the feeder", "bus_name": "Bus 6",
     "pv_kw_ac": 5000.0, "export_profile": "solar", "load_kw": 0.0, "fuse_a": 150.0, "service_m": 500.0},
]
SERVICE = "NA2XS2Y 1x240 RM/25 12/20 kV"
# who is held back first: the battery beside another connection that wants the same room, under each rule
# (engine/sharing.py). The first is the one its report carries.
SHARED = [
    {"key": "second-battery", "studied": "battery",
     "what": "a second battery of 5 MW at the same busbar",
     "others": [{"key": "second", "label": "Second battery, 5 MW", "bus_name": "Bus 1", "pv_kw_ac": 5000.0,
                 "export_profile": "flat", "load_kw": 5000.0, "fuse_a": 150.0, "service_m": 50.0}]},
    {"key": "charging-hub", "studied": "battery",
     "what": "a 1 MW charging hub at the far end of the feeder",
     "others": [{"key": "hub", "label": "Charging hub, 1 MW", "bus_name": "Bus 11", "pv_kw_ac": 0.0,
                 "export_profile": "flat", "load_kw": 1000.0, "fuse_a": 63.0, "service_m": 200.0}]},
]
STUDIED_LABEL = {"battery": "Battery, 10 MW"}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--source", default=str(HERE / "data"), help="a data folder with weather and the household pool")
    ap.add_argument("--out", default=str(HERE.parent / "tmp" / "mv-case"), help="the case's data folder (a working copy)")
    ap.add_argument("--quick", action="store_true", help="the reference year alone")
    ap.add_argument("--reports", default=None, help="a folder for each case's connection study (PDF, DOCX, CSV)")
    ap.add_argument("--no-sharing", action="store_true", help="leave out who is held back first (a few minutes)")
    args = ap.parse_args(argv)
    out = Path(args.out).resolve()
    # the engine reads its data folder when it is imported: the case's, before anything is imported; the
    # prices, from the source's downloads (read, never written)
    os.environ["KAPACITET_DATA_DIR"] = str(out)
    os.environ.setdefault("KAPACITET_RAW_DIR", str(Path(args.source).resolve() / "raw"))
    os.environ.setdefault("KAPACITET_WARM", "0")
    sys.path.insert(0, str(HERE / "src"))
    import warnings

    warnings.filterwarnings("ignore")
    from kapacitet import paths
    from kapacitet.cache import clear_all
    from kapacitet.config import set_overrides, settings
    from kapacitet.engine import newpoint
    from kapacitet.engine import request as rq
    from kapacitet.engine.run import background_masks
    from kapacitet.grid import mv_example

    assert Path(paths.DATA).resolve() == out, (paths.DATA, out)
    set_overrides(MV_LIMITS, layer="study")
    cfg = settings()
    src = Path(args.source).resolve()
    # the profiles of every weather year (the static snapshot reads them all); the grid as it is today,
    # and so the assessment, of the reference year alone with --quick
    every = [y for y in cfg.weather_years if (src / "processed" / "weather" / f"weather_{y}.parquet").exists()]
    years = [cfg.reference_year] if args.quick else every
    t0 = time.perf_counter()
    summary = mv_example.build(out, src, every, cfg.reference_year)
    clear_all()
    ends = sorted({float(e) for e in MV_LIMITS["mv_voltage_band_pu"]})
    for e in ends:
        m = rq.model_at(e)
        hp, ev = background_masks(m.C)
        rq.precompute(m, rq.band_name("existing", e), years, hp, ev)
    base = rq.model_at(ends[0])
    hp, ev = background_masks(base.C)
    by_name = {str(base.net.bus.at[b, "name"]): int(b) for b in base.net.bus.index}
    trafo_kva = float(base.pf.trafo_sn_mva) * 1000.0
    from kapacitet.engine import sharing

    def point_of(case: dict):
        return newpoint.NewPoint(at_bus=by_name[case["bus_name"]], service_m=case["service_m"], service_type=SERVICE,
                                 fuse_a=case["fuse_a"], pv_kw_ac=case["pv_kw_ac"], load_kw=case["load_kw"],
                                 annual_kwh=0.0, export_profile=case["export_profile"])

    # who is held back first, for the cases that have another connection set beside them
    shared = []
    places = {c["bus"]: c for c in newpoint.candidates(base)}
    by_key = {c["key"]: c for c in CASES}
    for sh in ([] if args.no_sharing else SHARED):
        members = [sharing.Member(sh["studied"], STUDIED_LABEL[sh["studied"]], point_of(by_key[sh["studied"]]))]
        members += [sharing.Member(o["key"], o["label"], point_of(o)) for o in sh["others"]]
        t1 = time.perf_counter()
        out = sharing.compare(members, hp, ev, newpoint.contexts_for("existing", ends, band=True), max_kw=trafo_kva)
        shared.append({"key": sh["key"], "what": sh["what"], "studied": sh["studied"],
                       "others": [{"key": o["key"], "label": o["label"], "bus_name": o["bus_name"],
                                   "place": {**places.get(by_name[o["bus_name"]], {}), "name": o["bus_name"]}}
                                  for o in sh["others"]], "result": out})
        print(f"who is held back first, {sh['key']}: done in {time.perf_counter() - t1:.0f} s")
    results = []
    for i, case in enumerate(CASES):
        point = point_of(case)
        res = newpoint.assess(point, hp, ev, newpoint.contexts_for("existing", ends, band=True), max_kw=trafo_kva)
        if args.reports:
            beside = next(({k: s[k] for k in ("studied", "others", "result")} for s in shared if s["studied"] == case["key"]),
                          None)
            write_reports(Path(args.reports).resolve(), case, i, point, {**res, "situation": "existing"},
                          newpoint.study_context(base, point, "existing", ends), beside)
        light = _without_series(res)          # the hours held back go to the reports' files, not to the docs
        results.append({**case, "result": json.loads(json.dumps(light, default=float))})
        print(f"{case['key']}: done in {res['seconds']:.0f} s")
    doc = {"what": "a first medium-voltage case, synthetic: pandapower's CIGRE MV benchmark, feeder 1",
           "network": summary, "limits": MV_LIMITS, "years": years, "trafo_kva": trafo_kva, "cases": results,
           "sharing": [json.loads(json.dumps({**s, "result": _brief(s["result"])}, default=float)) for s in shared],
           "seconds": time.perf_counter() - t0}
    (HERE / "docs" / "mv-first-case.json").write_text(json.dumps(doc, indent=1, default=float), encoding="utf-8")
    (HERE / "docs" / "mv-first-case.md").write_text(markdown(doc), encoding="utf-8")
    print(f"written docs/mv-first-case.json and .md ({doc['seconds']:.0f} s)")
    return 0


def _without_series(res: dict) -> dict:
    """The answer as the docs keep it: without the hours held back, the size curve's 160 points and the
    month-by-hour table, which the reports draw (`--reports`)."""
    from kapacitet.api.newpoint import _without_series as strip

    def light(part):
        cond = part.get("conditional") if isinstance(part, dict) else None
        if not isinstance(cond, dict):
            return part
        sizes = {k: v for k, v in (cond.get("sizes") or {}).items() if k != "curve"}
        return {**part, "conditional": {**{k: v for k, v in cond.items() if k != "month_hour_pct"}, "sizes": sizes}}

    out = {k: light(v) for k, v in strip(res).items()}
    if isinstance(out.get("by_end"), dict):
        out["by_end"] = {e: {k: light(v) for k, v in end.items()} for e, end in out["by_end"].items()}
    return out


def _brief(result: dict) -> dict:
    """A comparison as the docs keep it: each connection under each rule in a few figures (firm size,
    hours, energy and its share over the weather years), what they are held back together and each
    outcome's check. The year-by-year tables, the months, the causes and the hours are the reports'."""
    def block(b: dict) -> dict:
        h = b["held"]
        return {"asked_kw": b["asked_kw"], "firm_kw": b["firm_kw"], "room_kw": b["room_kw"], "fits": b["fits"],
                **({"place": b["place"]} if "place" in b else {}),
                "held": {k: h[k] for k in ("hours", "kwh", "share_pct", "longest_h", "days")}}

    def side(sd: dict) -> dict:
        out = {"mv_pu": sd["mv_pu"], "years": sd["years"], "members": sd["members"],
               "alone": {k: block(b) for k, b in sd["alone"].items()}}
        if "range" in sd:
            out["orders"] = [{"order": o["order"], "total": o["total"], "verified": o["verified"],
                              "members": {k: block(b) for k, b in o["members"].items()}} for o in sd["orders"]]
            out["equal"] = {"total": sd["equal"]["total"], "verified": sd["equal"]["verified"],
                            "share_steps": sd["equal"]["share_steps"],
                            "members": {k: block(b) for k, b in sd["equal"]["members"].items()}}
            out["range"] = sd["range"]
        return out

    return {"members": result["members"], "mv_band_pu": result["mv_band_pu"], "reference_year": result["reference_year"],
            "sides": {k: side(v) for k, v in result["sides"].items()}, "seconds": result["seconds"]}


def write_reports(folder: Path, case: dict, i: int, point, res: dict, context: dict, beside: dict | None = None) -> None:
    """A case's connection study as the application keeps and reports it: the PDF in English and in
    Swedish, the DOCX in English and the hours held back as CSV, named after the case. `beside`: who is
    held back first with another connection set beside it, which the report then carries."""
    import dataclasses
    from datetime import datetime, timezone

    from kapacitet.api.newpoint import make_record
    from kapacitet.report import build
    from kapacitet.report.point import point_hours_csv

    folder.mkdir(parents=True, exist_ok=True)
    # a fixed id and time per case, so the same computation writes the same files
    rec = make_record(f"{i + 1:02d}cafe0c{i + 1:04d}"[:12], datetime(2026, 12, 17, tzinfo=timezone.utc).timestamp(),
                      {**dataclasses.asdict(point), "baseline": "existing"}, res, context, sharing=beside)
    stem = f"connection-study_{case['key']}"
    for lang in ("en", "sv"):
        (folder / f"{stem}_{lang}.pdf").write_bytes(build.point_pdf(rec, lang))
    (folder / f"{stem}_en.docx").write_bytes(build.point_docx(rec, "en").to_bytes())
    hours = point_hours_csv(rec)
    if hours:
        (folder / f"{stem}_hours.csv").write_text(hours, encoding="utf-8")


def _kw(x) -> str:
    return f"{float(x) / 1000.0:,.2f} MW".replace(",", " ")


def markdown(doc: dict) -> str:
    """The case in words, every figure from the results."""
    net, lim = doc["network"], doc["limits"]
    lines = ["# A first medium-voltage case (synthetic)", "",
             "Written by `tools/mv_case.py` from `docs/mv-first-case.json`; every figure below is from that file.",
             "This is V5 of the review of 8 December 2026 at its smallest useful size: the engine on a 20 kV",
             "network, with large connections assessed as the application assesses a new connection point.", "",
             "## The network and what is assumed", "",
             f"- **Network:** {net['site']}: {net['buses']} buses and {net['lines']} cable sections behind one "
             f"{net['trafo_type']} transformer, radial as CIGRE leaves its switches. A reference network, not a DSO's.",
             f"- **Load:** {net['customers']} medium-voltage points, each the benchmark's peak there; its hourly load "
             "is a sum of the synthetic households of the pool, as many as an annual energy of peak × "
             f"{net['placeholders']['residential_hours']:.0f} h (residential) or × {net['placeholders']['commercial_hours']:.0f} h "
             f"(commercial), scaled so that its highest hour of {net['reference_year']} is the benchmark's peak. Commercial "
             "load takes the households' shape: a simplification.",
             f"- **Limits (our placeholders, not a DSO's):** customer voltages {lim['v_min_pu']}–{lim['v_max_pu']} pu at the "
             f"20 kV points, the HV source between {lim['mv_voltage_band_pu'][0]} and {lim['mv_voltage_band_pu'][1]} pu (each end "
             "checked; it stands in for the substation's on-load tap changer holding its 20 kV busbar, as the benchmark's "
             f"transformer has none), cables and transformer at {lim['thermal_limit_pct']:.0f} % of their ratings.",
             "- **The transformer** serves this feeder alone: the load the benchmark puts on its busbar, which stands for its "
             "other feeders, is left out, so the busbar is free for a new connection.",
             f"- **Weather years:** {len(doc['years'])} ({doc['years'][0]}–{doc['years'][-1]}).", "",
             "## Three large connections", "",
             "| Connection | Asked | Every hour takes | Static snapshot | Held back with conditions (median year, range; 1 year in 10) | What stops more |",
             "|---|---|---|---|---|---|"]
    for c in doc["cases"]:
        r = c["result"]
        for side, part, asked in (("export", r.get("production"), c["pv_kw_ac"]), ("import", r.get("consumption"), c["load_kw"])):
            if part is None or asked <= 0:
                continue
            room = part["room_kw"] if side == "export" else part["room_with_household_kw"]
            static = part["static_kw"] if side == "export" else part["static_with_household_kw"]
            cond = part.get("conditional")
            mwh = f"{cond['kwh']['median'] / 1000.0:,.0f}".replace(",", " ") if cond else ""
            held = (f"{cond['hours']['median']:.0f} h ({cond['hours']['min']:.0f}–{cond['hours']['max']:.0f}), "
                    f"{mwh} MWh, {cond['share_pct']['median']:.1f} % of its energy; "
                    f"{cond['share_pct']['p90']:.1f} %") if cond else "nothing: it fits every hour"
            b = part.get("binding") or {}
            stop = f"{b.get('reason_code', '–')} ({b.get('year', '–')})" if b else "–"
            what = "export" if side == "export" else "import"
            lines.append(f"| {c['label']} ({what}) | {_kw(asked)} | {_kw(room)} | {_kw(static)} | {held} | {stop} |")
    lines += _sharing_words(doc)
    lines += ["", "Every weather year of a connection with conditions is verified with the nonlinear power flow. The",
              "closed-form room alone counts the point's active power, and here the reactive power of a load through the",
              "110/20 kV transformer's reactance is most of the voltage drop: left to it, the battery's charging was held",
              "back in one year of eleven instead of in every one, which is why the new point verifies every year. And",
              "where the closed-form room is too low, each hour held back is searched upwards to the grid's own room",
              "(engine/curtailment.py): kept as it was, it held the solar farm back about 12 % more energy than the grid",
              "does at 1.04 pu, and three to four times more at 1.02 pu (measured on 17-12-2026). The share of the energy",
              "is of what the connection would deliver without conditions; a battery's is of running at full power every",
              "hour, its hardest case. `--reports` writes each case's connection study (PDF, DOCX, CSV).",
              "", "## What this shows, and what it does not", "",
              "- The engine needs nothing of low voltage to answer a medium-voltage question: the same power flow, the",
              "  same screens and the same verification, on a network at 20 kV behind a 110/20 kV transformer.",
              "- The far end of the feeder sits close to the lower voltage limit at peak load, so little new load fits",
              "  there firm; the busbar takes much more, and its limit is the far end's voltage too.",
              "- The answer a promoter of a battery or a charging hub signs against is the last two columns: the hours a",
              "  year a connection above what every hour takes would be held back, with the weather years' spread.",
              "- The same network is an example project in the app (*New project…*), with each bus's capacity and the new",
              "  connection point on its screens, and a DSO's own medium-voltage network comes in through the same contract",
              "  (docs/network-export-contract.md). Not done: the DSO's own limits and load profiles of large customers,",
              "  and validation against a DSO's network.",
              "  Each figure here is from a synthetic network and stays one until it is run on a DSO's."]
    return "\n".join(lines) + "\n"


def _sharing_words(doc: dict) -> list[str]:
    """Who is held back first, in words and a table per comparison, every figure from the results."""
    shared = doc.get("sharing") or []
    if not shared:
        return []
    labels = {c["key"]: c["label"] for c in doc["cases"]}
    solo = {c["key"]: c["result"] for c in doc["cases"]}

    def thousands(v: float) -> str:
        return f"{v:,.0f}".replace(",", " ")
    lines = ["", "## Who is held back first", "",
             "A connection study holds back only the connection it studies: everyone connected before it keeps what they",
             "have. With another connection with conditions wanting the same room, what each is held back depends on the",
             "grid company's rule (engine/sharing.py). Two rules, for the battery's charging beside another connection:",
             "the newest first (each takes the room the earlier ones leave; both orders are computed) and equal shares (in",
             "an hour without room for all, each keeps the same share of what it would use). Every connection at full use",
             "in every hour, so these are upper bounds; each rule's outcome is solved again as a whole against the grid",
             "without the connections."]
    for s in shared:
        res = s["result"]
        names = {m["key"]: m["label"] for m in res["members"]}
        for side, sd in res["sides"].items():
            rng = sd.get("range")
            if not rng:
                continue
            what = "charging" if side == "import" else "discharging"
            held = any(rng[k][r]["hours"]["median"] > 0 for k in rng for r in ("first", "equal", "last"))
            lines += ["", f"**{labels.get(s['studied'], s['studied'])} beside {s['what']} ({what}, at {sd['mv_pu']} pu).**"]
            if not held:
                lines += ["Every connection's size fits in every hour of the weather record under either rule: nothing is held back."]
                continue
            lines += ["", "| Connection | Rule | Firm, every hour | Hours a year | Of its energy (median year; 1 year in 10) |",
                      "|---|---|---|---|---|"]
            for k in [s["studied"]] + [m for m in sd["members"] if m != s["studied"]]:
                for r, word in (("first", "first in line"), ("equal", "equal shares"), ("last", "last in line")):
                    b = rng[k][r]
                    lines.append(f"| {names[k]} | {word} | {_kw(b['firm_kw'])} | {b['hours']['median']:.0f} | "
                                 f"{b['share_pct']['median']:.1f} %; {b['share_pct']['p90']:.1f} % |")
            totals = [(" then ".join(names[k] for k in o["order"]), o) for o in sd["orders"]] + [("equal shares", sd["equal"])]
            mwh = [o["total"]["kwh"]["median"] / 1000.0 for _, o in totals]
            same = max(mwh) <= 1.02 * min(mwh) + 0.001
            lines += ["", "Held back together in a median year: " + "; ".join(
                f"{thousands(v)} MWh ({name})" for (name, _), v in zip(totals, mwh)) + ". "
                + ("Here the rule decides who is held back, not how much: a kilowatt held back at either frees the same room. "
                   if same else
                   "Here the rule also decides how much: a kilowatt held back at one connection frees more room than at the "
                   "other, and equal shares is not the rule that holds back the least. ")
                + "Each outcome solved again as a whole: " + ", ".join(
                    f"{o['verified']['violations']} h worse of {thousands(o['verified']['hours_checked'])} checked"
                    for _, o in totals) + "."]
            # first in line is on the network with the other's cable built: said where it moves the figure
            part = (solo.get(s["studied"]) or {}).get("consumption" if side == "import" else "production") or {}
            alone = part.get("room_with_household_kw" if side == "import" else "room_kw")
            first = rng[s["studied"]]["first"]["firm_kw"]
            if alone and abs(first - alone) > 0.01 * alone and first < float(sd["alone"][s["studied"]]["asked_kw"]):
                lines += ["", f"First in line is the connection's own study on the network with the other's cable in place. "
                              f"Idle, that cable still moves the voltage at the limit a little: firm is {_kw(first)} here, "
                              f"against {_kw(alone)} in the study alone."]
    return lines


if __name__ == "__main__":
    raise SystemExit(main())
