"""A capacity report as a document model: blocks in order, built from the files the engine wrote.

One model, two renderers (section 5.5 of the review of 8-12-2026): report/pdf.py draws it with
ReportLab and report/build.py writes it as DOCX, so the content is written, and tested, once. The
model computes nothing. Every figure is read from results/ (hosting_summary.json, hourly.json,
report_data.json, consumption.json, tornado.json, validation.json, protection.json, meta.json), from
the network's own summary and tables, and from the assumptions in force; a file that is missing
leaves its section out or says what is missing, never a gap with a number in it.

The blocks: `H` a heading, `P` a paragraph, `T` a table, `K` the row of key figures, `F` a figure
(a kind and the data it draws: report/figures.py), `S` the signature lines, `Break` a new page.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from .words import code, t as words

NBSP = " "


@dataclass
class H:
    text: str
    level: int = 2


@dataclass
class P:
    text: str
    style: str = "body"          # body | note | lead | warn


@dataclass
class T:
    head: list[str]
    rows: list[list[str]]
    widths: list[float] | None = None     # shares of the text width
    align: list[str] | None = None        # "l" or "r" per column
    verdict: int | None = None            # the column that holds a pass/fail word
    passed: list[bool] | None = None      # per row, for that column's colour
    small: bool = False


@dataclass
class KeyFigure:
    label: str
    value: str
    unit: str = ""
    note: str = ""
    tone: str = "neutral"        # neutral | good | accent | warning


@dataclass
class K:
    figures: list[KeyFigure]


@dataclass
class F:
    kind: str                    # bars | orders | heat | duration | plan | tornado
    data: dict
    caption: str = ""
    height_mm: float = 40.0


@dataclass
class S:
    roles: list[str]
    line: str


@dataclass
class Break:
    pass


@dataclass
class Report:
    lang: str
    name: str
    number: str
    kicker: str
    kind: str
    subtitle: str
    status: str
    computed: str                 # as text, UTC
    computed_epoch: int | None    # the PDF's date: the computation's, so the file is reproducible
    method: str
    version: str
    fingerprint: str
    footer: str
    note: str
    blocks: list = field(default_factory=list)
    heading: str = ""             # the document's own title, where it is not a project's capacity report
    # the DSO's own name and logo (its portal settings): its report carries them, with "computed with
    # Kapacitet+" in the foot; None for Kapacitet+'s own look (phase 3 of the report)
    brand: dict | None = None
    # the note in a few words, for a foot of one line that the whole note does not fit (the PDF's):
    # each sentence of the note is also in the body in full
    note_short: str = ""

    @property
    def title(self) -> str:
        return self.heading or f"{words(self.lang, 'doc.title')} – {self.name}"


# ------------------------------------------------------------------------------ the DSO's brand

def _brand() -> dict | None:
    """The DSO's name and logo as its settings have them (brand_name, data/requests/brand-logo.png):
    {"name", "logo"} with the logo's PNG bytes or None; None where neither is set or they cannot be
    read, and the report keeps Kapacitet+'s own look."""
    try:
        from .. import brand, dso

        name = (dso.load().brand_name or "").strip()
        logo = brand.load_logo()
    except Exception:  # noqa: BLE001 - a report is never refused for its letterhead
        return None
    if not name and logo is None:
        return None
    return {"name": name, "logo": logo.png if logo is not None else None}


# ------------------------------------------------------------------------------ reading

def _read(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    except (OSError, ValueError):
        return {}


def number(x, decimals: int = 0, lang: str = "sv") -> str:
    """A figure as the report prints it: the Swedish decimal comma or the English point, a
    no-break space for thousands, and an en dash for a value that is not there."""
    if x is None:
        return "–"
    try:
        v = float(x)
    except (TypeError, ValueError):
        return str(x)
    if v != v:                    # NaN
        return "–"
    if lang == "sv":
        from ..study.publish import sv

        return sv(v, decimals)
    s = f"{v:,.{decimals}f}".replace(",", NBSP)
    if decimals and "." in s:
        s = s.rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def fingerprint(data_dir: Path) -> str:
    """SHA-256 of what a project's figures were computed from: the network's tables, the assumptions
    in force and the DSO's method profile. Two reports with the same fingerprint and the same method
    version must give the same figures. "" for a folder without a network."""
    import hashlib

    from .. import method_profile
    from ..config import assumptions

    grid = Path(data_dir) / "processed" / "grid"
    files = [grid / name for name in ("net.json", "buses.parquet", "lines.parquet", "customers.parquet")]
    if not all(p.is_file() for p in files):
        return ""
    h = hashlib.sha256()
    for p in files:
        h.update(p.name.encode() + b"\0" + hashlib.sha256(p.read_bytes()).digest())
    values = {k: a.value for k, a in sorted(assumptions().items())}
    try:
        profile = method_profile.load(Path(data_dir)).model_dump(mode="json")
    except (OSError, ValueError):
        profile = {}
    h.update(json.dumps({"assumptions": values, "profile": profile, "record": record(data_dir)},
                        sort_keys=True, default=str).encode())
    return h.hexdigest()


def record(data_dir: Path) -> dict:
    """The record a project's capacity was computed over: its weather years and how many adoption
    orders (a quick computation takes one year and fewer orders, and is another computation)."""
    summary = _read(Path(data_dir) / "processed" / "results" / "hosting_summary.json")
    return {"years": list(summary.get("years") or []), "orders": summary.get("n_orders")}


def headline(data_dir: Path) -> dict:
    """A computation's three figures as numbers, for a list of the cases kept: the median static and
    hourly capacity for new solar (kW AC) and the median count of new chargers (on arrival)."""
    results = Path(data_dir) / "processed" / "results"
    m = _read(results / "hosting_summary.json").get("measures") or {}
    ev = ((_read(results / "consumption.json").get("devices") or {}).get("ev") or {})

    def kw(key: str) -> float | None:
        return ((m.get(key) or {}).get("kw_ac") or {}).get("median")

    return {"static_kw": kw("static"), "hourly_kw": kw("timeseries"),
            "chargers": (ev.get("adopters") or {}).get("median"), "charger_kw": ev.get("device_kw")}


def settings_of(data_dir: Path) -> dict:
    """What a computation's kept report says it was computed with, beside its fingerprint: the DSO's
    method profile (None for the default one), the record and the MV band."""
    from .. import method_profile

    try:
        path = method_profile.path(Path(data_dir))
        profile = method_profile.load(Path(data_dir)).model_dump(mode="json") if path.is_file() else None
    except (OSError, ValueError):
        profile = None
    summary = _read(Path(data_dir) / "processed" / "results" / "hosting_summary.json")
    return {"method_profile": profile, **record(data_dir), "mv_band_pu": summary.get("mv_band_pu")}


def report_number(computed_at: str | None, fp: str) -> str:
    """`KAP-<date of the computation>-<8 characters of the fingerprint>`: on every page's foot."""
    day = (computed_at or "")[:10].replace("-", "") or "00000000"
    return f"KAP-{day}-{(fp[:8] or '00000000').upper()}"


def _epoch(computed_at: str | None) -> int | None:
    try:
        return int(datetime.fromisoformat(str(computed_at)).astimezone(timezone.utc).timestamp())
    except (TypeError, ValueError):
        return None


def _local_hour(utc_iso: str, lang: str) -> str:
    """An hour of the study's clock (UTC+1, no summer time) as text."""
    from datetime import timedelta

    try:
        at = datetime.fromisoformat(utc_iso).astimezone(timezone.utc) + timedelta(hours=1)
    except (TypeError, ValueError):
        return "–"
    return at.strftime("%Y-%m-%d %H:00")


# ------------------------------------------------------------------------------ the project's report

CRITERIA = ("v_max_pu", "v_min_pu", "v_margin_pu", "thermal_limit_pct", "mv_voltage_band_pu",
            "pv_peak_losses_pct", "pv_system_losses_pct", "pv_wind_speed_ms", "pv_dc_ac_ratio", "ev_charger_kw",
            "voltage_resolution_margin", "conductor_temperature_c", "pv_power_factor", "overload_hours_per_year",
            "overload_cap_pct", "line_overload_hours_per_year", "line_overload_cap_pct", "static_consumption_rule",
            "static_velander_k1", "static_velander_k2", "static_ev_coincidence")


def project(data_dir: Path | None = None, lang: str = "sv") -> Report:
    """The capacity report of the project whose data folder is `data_dir` (the one in use by
    default), in `lang` ("sv" or "en")."""
    from .. import __version__, method_profile, paths
    from ..config import assumptions
    from ..language import NOT_REVIEWED_SV
    from ..study.config import METHOD_VERSION

    root = Path(data_dir or paths.DATA)
    base = root / "processed"
    res = base / "results"
    grid = _read(base / "grid" / "summary.json")
    meta = _read(res / "meta.json")
    hosting = _read(res / "hosting_summary.json")
    hourly = _read(res / "hourly.json")
    rep = _read(res / "report_data.json")
    consumption = _read(res / "consumption.json")
    validation = _read(res / "validation.json")
    tornado = _read(res / "tornado.json")
    protection = _read(res / "protection.json")
    site = _read(base / "site.json")

    def w(key: str, **values) -> str:
        return words(lang, key, **values)

    def n(x, d: int = 0) -> str:
        return number(x, d, lang)

    # a project made in the app carries the name it was given (dataset.json in its own folder); the
    # reference network and a folder computed from the command line, the name of their site
    name = (_read(root / "dataset.json").get("name") or grid.get("site") or meta.get("site")
            or ("Projekt" if lang == "sv" else "Project"))
    fp = fingerprint(root)
    computed_at = meta.get("computed_at")
    computed = str(computed_at or "–")[:19].replace("T", " ") + (" UTC" if computed_at else "")
    num = report_number(computed_at, fp)
    synthetic = bool(grid) and not grid.get("imported")
    out = Report(
        lang=lang, name=name, number=num, kicker=w("doc.kicker"), kind=w("doc.kind"),
        subtitle=w("doc.subtitle", customers=n(grid.get("customers")), feeders=n(grid.get("feeders")),
                   trafo=grid.get("trafo_type") or "–"),
        status=w("doc.draft"), computed=computed, computed_epoch=_epoch(computed_at),
        method=METHOD_VERSION, version=__version__, fingerprint=fp,
        footer=w("doc.footer", number=num, name=name, method=METHOD_VERSION, version=__version__),
        note=" ".join(x for x in (w("doc.synthetic") if synthetic else "", NOT_REVIEWED_SV if lang == "sv" else "") if x),
        note_short=" · ".join(x for x in (w("doc.synthetic.short") if synthetic else "",
                                          w("doc.notReviewed.short") if lang == "sv" else "") if x),
        brand=_brand(),
    )
    b = out.blocks
    m = hosting.get("measures") or {}
    years = meta.get("years") or hosting.get("years") or []
    static_def = hosting.get("static_definition") or {}
    band = hosting.get("mv_band_pu") or ([static_def["mv_voltage_pu"]] if static_def.get("mv_voltage_pu") else [])

    def kw(key: str, f: str = "median") -> float | None:
        return ((m.get(key) or {}).get("kw_ac") or {}).get(f)

    # ---------------------------------------------------------------- 1 summary
    gain = _gain(hosting.get("per_order") or [])
    devices = consumption.get("devices") or {}
    scenarios = (consumption.get("ev_charging") or {}).get("scenarios") or []
    figures = [
        KeyFigure(w("fig.static"), n(kw("static")), "kW",
                  w("fig.p1090", lo=n(kw("static", "p10")), hi=n(kw("static", "p90"))) if m else ""),
        KeyFigure(w("fig.hourly"), n(kw("timeseries")), "kW",
                  (w("fig.gain" if gain["median"] >= 0 else "fig.less", med=n(abs(gain["median"])), lo=n(gain["lo"]),
                     hi=n(gain["hi"])) if gain else ""), tone="good"),
    ]
    ev = devices.get("ev") or {}
    if ev:
        a = ev.get("adopters") or {}
        meds = [s["adopters"]["median"] for s in scenarios]
        figures.append(KeyFigure(
            w("fig.chargers", kw=n(ev.get("device_kw"))), n(a.get("median"), 1), w("unit.chargers"),
            " · ".join(x for x in (
                w("fig.chargersBy", lo=n(min(meds), 1), hi=n(max(meds), 1)) if len(meds) > 1 else "",
                w("fig.chargersNote", flat=n(((devices.get("flat") or {}).get("adopters") or {}).get("median"), 1),
                  lo=n(a.get("p10"), 1), hi=n(a.get("p90"), 1))) if x), tone="accent"))
    b.append(K(figures))
    if m.get("static") and m.get("timeseries"):
        b.append(F("bars", {"rows": [
            {"label": w("bars.static"), "value": kw("static"), "lo": kw("static", "p10"), "hi": kw("static", "p90"),
             "tone": "neutral"},
            {"label": w("bars.hourly"), "value": kw("timeseries"), "lo": kw("timeseries", "p10"),
             "hi": kw("timeseries", "p90"), "tone": "good"}], "unit": "kW"}, w("bars.caption"), 24.0))

    b.append(H(w("h.limits")))
    if hourly:
        nx = hourly.get("next") or {}
        if nx.get("fits_all"):
            b.append(P(w("limits.fitsAll")))
        elif nx.get("binding") in ("trafo", "line", "voltage"):
            b.append(P(w(f"limits.{nx['binding']}", n=n(nx.get("adopters")), h=n(nx.get("hours")), year=nx.get("year"),
                         mv=n(nx.get("mv_pu", hourly.get("binding_mv_pu")), 2))))
        else:
            b.append(P(w("limits.unknown", n=n(nx.get("adopters")))))
        rec = hourly.get("record")
        if rec and not rec.get("violation_hours") and len(band) > 1:
            b.append(P(w("limits.holds", houses=n(hourly.get("timeseries_adopters")), years=len(rec["years"]),
                         first=min(rec["years"]), last=max(rec["years"]), lo=n(band[0], 2), hi=n(band[-1], 2))))
        if hourly.get("static_only_cids"):
            b.append(P(w("limits.staticAbove", n=n(len(hourly["static_only_cids"])),
                         kw=n(hourly["static_kw_ac"] - hourly["timeseries_kw_ac"]),
                         h=n(hourly.get("static_violation_hours_record"))), "warn"))
    else:
        b.append(P(w("missing"), "note"))

    if hourly:
        b.append(H(w("h.verification")))
        b.extend(_verification(hourly, rep, w, n, assumptions()))

    b.append(H(w("h.identity")))
    b.append(T([w("t.item"), w("t.value"), w("t.item"), w("t.value")], [
        [w("id.number"), num, w("id.method"), METHOD_VERSION],
        [w("id.computed"), computed, w("id.software"), f"Kapacitet+ {__version__}"],
        [w("id.years"), (f"{min(years)}–{max(years)} ({len(years)})" if years else "–"),
         w("id.fingerprint"), (fp[:16] + "…") if fp else "–"],
        [w("id.orders"), n(hosting.get("n_orders")), w("id.status"), out.status],
    ], widths=[0.2, 0.3, 0.2, 0.3]))
    b.append(H(w("h.scope")))
    b.append(P(w("scope.text")))
    b.append(H(w("h.approval")))
    b.append(S([w("sign.prepared"), w("sign.checked"), w("sign.approved")], w("sign.line")))

    # ---------------------------------------------------------------- 2 inputs and criteria
    b.append(Break())
    b.append(H(w("h.inputs"), 1))
    b.append(H(w("h.network")))
    rows = [[w("net.customers"), n(grid.get("customers"))], [w("net.feeders"), n(grid.get("feeders"))],
            [w("net.cabinets"), n(grid.get("cabinets"))], [w("net.buses"), n(grid.get("buses"))],
            [w("net.lines"), n(grid.get("lines"))],
            [w("net.main"), f"{n(grid.get('main_cable_km'), 2)} km"],
            [w("net.farthest"), f"{n(grid.get('max_network_distance_m'))} m"],
            [w("net.trafo"), grid.get("trafo_type") or "–"],
            [w("net.years"), f"{min(years)}–{max(years)}" if years else "–"],
            [w("net.orders"), n(hosting.get("n_orders"))]]
    if grid.get("service_cable_km"):
        rows.insert(6, [w("net.service"), f"{n(grid.get('service_cable_km'), 2)} km"])
    if grid.get("existing_pv_kw"):
        rows.append([w("net.existing"), f"{n(grid['existing_pv_kw'], 1)} kW"])
    # two items to a row: the table is a list of facts, not a column of figures
    half = (len(rows) + 1) // 2
    paired = [rows[i] + (rows[i + half] if i + half < len(rows) else ["", ""]) for i in range(half)]
    b.append(T([w("t.item"), w("t.value"), w("t.item"), w("t.value")], paired, widths=[0.24, 0.26, 0.24, 0.26]))
    if site:
        st = site.get("station") or {}
        b.append(P(w("doc.site", lat=n(site.get("lat"), 3), lon=n(site.get("lon"), 3), station=st.get("name", "–"),
                     zone=(site.get("prices") or {}).get("zone", "–")), "note"))
    else:
        b.append(P(w("doc.reference"), "note"))

    b.append(H(w("h.criteria")))
    try:
        profile = method_profile.load(root)
    except (OSError, ValueError):
        profile = method_profile.MethodProfile()
    b.append(_criteria(static_def, profile, w, n, lang, (hourly or {}).get("limits") or {}))
    b.append(P(w("crit.profile", source=profile.source) if profile.source.strip() else w("crit.default"), "note"))
    b.append(P(w("crit.both"), "note"))
    plan = _plan(base, hourly, rep)
    if plan:
        b.append(H(w("h.plan")))
        b.append(F("plan", {**plan, "keys": {k: w(f"key.{k}") for k in ("static", "hourly", "none", "substation", "loading")}},
                   w("plan.caption", year=rep.get("year"), mv=n(rep.get("mv_pu"), 2)), 74.0))

    # ---------------------------------------------------------------- 3 generation
    b.append(H(w("h.generation"), 1))
    per = hosting.get("per_order") or []
    if per:
        b.append(H(w("h.orders")))
        b.append(F("orders", {
            "orders": sorted(({"order": r["order"], "static": r["static"]["kw_ac"], "hourly": r["timeseries"]["kw_ac"]}
                              for r in per), key=lambda r: r["hourly"]),
            "median": {"static": kw("static"), "hourly": kw("timeseries")},
            "labels": {"static": w("bars.static"), "hourly": w("bars.hourly")}},
            w("orders.caption", n=len(per)), 46.0))

        def spread(key: str) -> list[str]:
            k = (m.get(key) or {}).get("kw_ac") or {}
            return [n(k.get("median")), f"{n(k.get('p10'))}–{n(k.get('p90'))}", f"{n(k.get('min'))}–{n(k.get('max'))}",
                    n(((m.get(key) or {}).get("adopters") or {}).get("median"), 1)]

        b.append(T([w("t.measure"), w("t.median"), w("t.p1090"), w("t.minmax"), w("t.houses")],
                   [[w("row.static"), *spread("static")], [w("row.hourly"), *spread("timeseries")]],
                   widths=[0.4, 0.14, 0.16, 0.16, 0.14], align=["l", "r", "r", "r", "r"]))
        if len(band) > 1:
            hi_key = f"{float(band[-1]):.2f}"
            b.append(P(w("gen.band", lo=n(band[0], 2), hi=n(band[-1], 2),
                         a=(hosting.get("binding_orders") or {}).get(hi_key, 0), n=hosting.get("n_orders")), "note"))
        elif band:
            b.append(P(w("gen.single", v=n(band[0], 2)), "note"))
        if hourly:
            b.append(P(w("gen.shown", order=hourly.get("order"), s=n(hourly.get("static_adopters")),
                         h=n(hourly.get("timeseries_adopters"))), "note"))
    else:
        b.append(P(w("missing"), "note"))
    tr = rep.get("transformer") or {}
    if tr:
        b.append(H(w("h.trafoYear", year=rep.get("year"))))
        b.append(F("heat", {"grid": tr["loading_grid_pct"], "limit": (hourly.get("limits") or {}).get("loading_pct", 100.0)},
                   w("heat.caption", mv=n(rep.get("mv_pu"), 2)), 42.0))
        b.append(F("duration", {**tr["duration"], "x": w("duration.x"), "y": w("duration.y"),
                                "limit": (hourly.get("limits") or {}).get("loading_pct", 100.0)},
                   w("duration.caption"), 38.0))
    if rep.get("feeders"):
        b.append(H(w("h.feeders")))
        fused = any(f.get("fuse_a") for f in rep["feeders"])       # a column for the head fuses, where on record
        b.append(T([w("f.feeder"), w("f.customers"), w("f.length"), *([w("f.fuse")] if fused else []), w("f.static"),
                    w("f.hourly"), w("f.loading"), w("f.vmax"), w("f.vmin")],
                   [[str(f["feeder"] + 1), n(f["customers"]), n(f["main_cable_m"]),
                     *([n(f.get("fuse_a")) if f.get("fuse_a") else "–"] if fused else []), n(f["static_kw_ac"]),
                     n(f["hourly_kw_ac"]), n(f["max_section_loading_pct"], 1), n(f["max_voltage_pu"], 3),
                     n(f["min_voltage_pu"], 3)] for f in rep["feeders"]],
                   align=["l"] + ["r"] * (8 if fused else 7), small=True))
        if fused:
            b.append(P(w("f.fuse.note"), "note"))

    # ---------------------------------------------------------------- 4 detail, consumption, sensitivity
    b.append(H(w("h.detail"), 1))
    if tr.get("busiest"):
        bz = tr["busiest"]
        above = tr.get("hours_above_pct") or {}
        b.append(H(w("h.busiest")))
        b.append(T([w("t.item"), w("t.value"), w("t.item"), w("t.value")], [
            [w("b.when"), _local_hour(bz["utc"], lang), w("b.loading"), f"{n(bz['loading_pct'], 1)} %"],
            [w("b.power"), f"{n(abs(bz['p_kw']))} kW ({w('b.reverse') if bz['p_kw'] < 0 else w('b.forward')})",
             w("b.pv"), f"{n(bz['pv_kw'])} kW"],
            [w("b.load"), f"{n(bz['load_kw'])} kW", w("b.vrange"),
             f"{n(bz['min_voltage_pu'], 3)}–{n(bz['max_voltage_pu'], 3)} pu"],
            [w("b.above"), " · ".join(f"{n(above.get(k))} h" for k in ("50", "80", "90", "100")), "", ""],
        ], widths=[0.27, 0.23, 0.27, 0.23]))
    top_s = (rep.get("sections") or {}).get("top") or []
    if top_s:
        b.append(H(w("h.sections")))
        b.append(T([w("s.line"), w("f.feeder"), w("s.type"), w("s.length"), w("s.loading"), w("s.when")],
                   [[str(s["line"]), str(s["feeder"] + 1) if s["feeder"] >= 0 else "–", s.get("std_type") or "–",
                     n(s["length_m"]), n(s["loading_pct"], 1), _local_hour(s["utc"], lang)] for s in top_s],
                   align=["l", "l", "l", "r", "r", "r"], small=True))
    top_v = (rep.get("voltages") or {}).get("top") or []
    if top_v:
        b.append(H(w("h.voltages")))
        b.append(T([w("v.customer"), w("f.feeder"), w("v.dist"), w("v.voltage"), w("s.when")],
                   [[str(v["cid"]), str(v["feeder"] + 1) if v["feeder"] >= 0 else "–", n(v["dist_m"]),
                     n(v["voltage_pu"], 3), _local_hour(v["utc"], lang)] for v in top_v],
                   align=["l", "l", "r", "r", "r"], small=True))

    b.append(H(w("h.consumption")))
    if consumption.get("baseline_violates"):
        hours = sum((consumption.get("baseline_violation_hours") or {}).values())
        b.append(P(w("cons.baseline", h=n(hours)), "warn"))
    elif devices:
        b.append(P(w("cons.lead") + (" " + w("cons.mv", mv=n(consumption["mv_pu"], 2)) if consumption.get("mv_pu") else ""),
                   "note"))

        def adopters(key: str) -> str:
            return n(((devices.get(key) or {}).get("adopters") or {}).get("median"), 1)

        b.append(T([w("cons.device"), w("cons.hourly"), w("cons.convention")],
                   [[w("cons.ev"), adopters("ev"), adopters("flat")], [w("cons.hp"), adopters("hp"), "–"]],
                   widths=[0.5, 0.25, 0.25], align=["l", "r", "r"]))
        if scenarios:
            b.append(H(w("cons.by"), 3))
            kwc = (consumption.get("ev_charging") or {}).get("charger_kw")
            b.append(T([w("cons.how"), w("t.median"), w("t.p1090"), w("t.minmax")],
                       [[w(f"cons.{s['key']}", kw=n(s.get("kw_per_charger", kwc), 1)), n(s["adopters"]["median"], 1),
                         f"{n(s['adopters']['p10'], 1)}–{n(s['adopters']['p90'], 1)}",
                         f"{n(s['adopters']['min'])}–{n(s['adopters']['max'])}"]
                        for s in sorted(scenarios, key=lambda s: s["adopters"]["median"])],
                       widths=[0.55, 0.15, 0.15, 0.15], align=["l", "r", "r", "r"]))
            night = (consumption.get("ev_charging") or {}).get("night_load")
            b.append(P(w("cons.behaviour") + (" " + w("cons.night", sim=n(night["simulated_share_of_mean"] * 100),
                                                         real=n(night["measured_share_of_mean"] * 100)) if night else ""),
                       "note"))
    else:
        b.append(P(w("missing"), "note"))

    if tornado.get("cases"):
        b.append(H(w("h.sensitivity")))
        b.append(F("tornado", _tornado(tornado, w), w("sens.caption", order=tornado.get("order")),
                   10.0 + 5.2 * len({c["key"] for c in tornado["cases"]})))

    # the DSO's recent decisions set against the hourly study, where a comparison is kept (V3)
    b.extend(_decisions(_read(root / "requests" / "decisions.json"), w, n))

    # ---------------------------------------------------------------- 5 method, data, traceability
    b.append(H(w("h.method"), 1))
    b.append(H(w("h.methodShort")))
    for i in range(1, 5):
        b.append(P(w(f"m.{i}")))
    peak = validation.get("pv_peak") or {}
    if peak.get("fleet_peak_share") is not None:
        b.append(P(w("m.solar", peak=n(peak.get("peak_losses_pct"), 1), share=n(peak["fleet_peak_share"] * 100),
                     static=n(float(static_def.get("pv_factor", 1.0)) * 100), clip=n(peak.get("hours_with_clipping")),
                     hours=n(peak.get("hours"))), "note"))
    pf = validation.get("powerflow") or {}
    if pf.get("max_abs_dv_pu") is not None:
        b.append(P(w("m.flow", dv=f"{pf['max_abs_dv_pu']:.0e}", n=n(pf.get("cases"))), "note"))
    shape = validation.get("household_shape") or {}
    b.append(P(w("m.shape", year=shape.get("year", ""), corr=n(shape["corr_hour_of_day"], 3))
               if shape.get("corr_hour_of_day") is not None else w("m.noShape"), "note"))

    b.append(H(w("h.origin")))
    hh = validation.get("households") or {}
    b.append(T([w("o.datum"), w("o.source"), w("o.kind")], [
        [w("o.grid"), w("o.grid.imported") if grid.get("imported") else w("o.grid.reference"),
         w("o.real") if grid.get("imported") else w("o.synthetic")],
        [w("o.weather"), w("o.weather.source", first=min(years), last=max(years)) if years else "–", w("o.real")],
        [w("o.load"), w("o.load.source", kwh=n(hh.get("mean_kwh"))) if hh else "–", w("o.synthetic")],
        [w("o.pv"), w("o.pv.source"), w("o.model")],
        [w("o.ev"), w("o.ev.source"), w("o.model")],
    ], widths=[0.26, 0.58, 0.16]))

    b.append(H(w("h.notCovered")))
    for i in (1, 2, 3):
        b.append(P("– " + w(f"nc.{i}")))
    feeders = protection.get("feeders") or []
    if feeders:
        ok = sum(1 for f in feeders if f.get("ok"))
        b.append(P("– " + w("nc.4", ok=ok, n=len(feeders))))

    b.append(H(w("h.trace")))
    versions = meta.get("versions") or {}
    stamp = hosting.get("computed") or meta.get("computed") or {}
    rows = [[w("id.computed"), computed], [w("id.method"), METHOD_VERSION], ["Kapacitet+", __version__],
            [w("tr.libraries"), ", ".join(f"{k} {v}" for k, v in sorted(versions.items())) or "–"],
            [w("tr.fingerprint"), fp or "–"]]
    if stamp.get("commit"):
        rows.insert(3, [w("tr.commit"), str(stamp["commit"])])
    b.append(T([w("t.item"), w("t.value")], rows, widths=[0.3, 0.7]))
    b.append(P(w("tr.same"), "note"))
    b.append(P(w("tr.unsigned"), "note"))
    if lang == "sv":
        b.append(P(NOT_REVIEWED_SV, "note"))
    return out


def _gain(per_order: list[dict]) -> dict | None:
    """The hourly study over the static one, order by order, in per cent: median, lowest, highest."""
    pct = sorted((r["timeseries"]["kw_ac"] / r["static"]["kw_ac"] - 1.0) * 100.0
                 for r in per_order if r.get("static", {}).get("kw_ac", 0) > 0)
    if not pct:
        return None
    mid = len(pct) // 2
    return {"median": pct[mid] if len(pct) % 2 else (pct[mid - 1] + pct[mid]) / 2.0, "lo": pct[0], "hi": pct[-1]}


def _verification(hourly: dict, rep: dict, w, n, assumed: dict) -> list:
    """The checks of the hourly study's houses: the whole record at every end of the MV band where
    the deployment holds it, its reference year otherwise; each against the limit applied."""
    limits = hourly.get("limits") or {}
    v_max, loading = limits.get("v_max_pu"), limits.get("loading_pct")
    rec = hourly.get("record")
    V = rec or hourly.get("verification") or {}
    ok = w("ver.pass"), w("ver.fail")
    rows, passed = [], []

    def row(label: str, value: str, limit: str, good: bool) -> None:
        rows.append([label, value, limit, ok[0] if good else ok[1]])
        passed.append(good)

    hours = V.get("hours")
    row(w("ver.hours"), f"{n(V.get('violation_hours'))} h", w("ver.hoursOf", n=n(hours)), not V.get("violation_hours"))
    if loading is not None:
        row(w("ver.trafo"), f"{n(V.get('max_trafo_loading_pct'), 1)} %", f"{n(loading)} %",
            (V.get("max_trafo_loading_pct") or 0) <= loading + 1e-3)
        row(w("ver.line"), f"{n(V.get('max_line_loading_pct'), 1)} %", f"{n(loading)} %",
            (V.get("max_line_loading_pct") or 0) <= loading + 1e-3)
    if v_max is not None:
        row(w("ver.vmax"), f"{n(V.get('max_voltage_pu'), 3)} pu", f"{n(v_max, 2)} pu",
            (V.get("max_voltage_pu") or 0) <= v_max + 1e-6)
    lows = (rep.get("voltages") or {}).get("min_pu") or []
    if lows and limits.get("v_min_pu") is not None:
        row(w("ver.vmin", year=rep.get("year")), f"{n(min(lows), 3)} pu", f"{n(limits['v_min_pu'], 2)} pu",
            min(lows) >= limits["v_min_pu"] - 1e-6)
    out = [T([w("ver.check"), w("ver.result"), w("ver.limit"), w("ver.verdict")], rows,
             widths=[0.46, 0.18, 0.22, 0.14], align=["l", "r", "r", "r"], verdict=3, passed=passed)]
    raw = getattr(assumed.get("v_max_pu"), "value", None)
    out.append(P(w("ver.scope", years=len(rec["years"]), n=n(rec["hours"]), raw=n(raw, 2)) if rec
                 else w("ver.scopeYear", year=hourly.get("year")), "note"))
    return out


def _criteria(static_def: dict, profile, w, n, lang: str, limits: dict | None = None) -> T:
    """The criteria and assumptions the figures rest on, each with its value and its basis. `limits`
    is what the hourly study states it applied (hourly.json), for the margin it measured."""
    from ..config import assumptions

    a = assumptions()
    over = profile.overrides()

    def val(key: str):
        return over.get(key, a[key].value) if key in a else None

    def basis(key: str) -> str:
        """What a value rests on: the kind of basis, and for a regulation, a source or library data
        its citation as published (an assumption is said as one; its reasoning is in the program)."""
        if key in over:
            return f"{w('tag.dso')}: {profile.source}" if profile.source.strip() else w("tag.dso")
        tag = a[key].tag
        src = a[key].source if tag in ("regulation", "sourced", "library") else ""
        return f"{w(f'tag.{tag}')}: {src}" if src else w(f"tag.{tag}")

    rule = static_def.get("load_rule") or val("static_load_rule") or "min_daytime_summer"
    rise = static_def.get("v_rise_limit_pct") or val("static_v_rise_limit_pct")
    band = val("mv_voltage_band_pu") or []
    rows = [
        [w("crit.vband"), f"{n(val('v_min_pu'), 2)}–{n(val('v_max_pu'), 2)} pu", basis("v_max_pu")],
        [w("crit.vmargin"), f"{n(val('v_margin_pu'), 2)} pu", basis("v_margin_pu")],
        [w("crit.loading"), f"{n(min(float(val('thermal_limit_pct')), float(val('static_max_loading_pct'))))} %",
         basis("static_max_loading_pct") if "static_max_loading_pct" in over else basis("thermal_limit_pct")],
        [w("crit.mvband"), "–".join(n(v, 2) for v in band) + " pu", basis("mv_voltage_band_pu")],
        [w("crit.static_pv"), w("crit.static_pv.value", v=n(static_def.get("pv_factor", val("static_pv_factor")), 2)),
         basis("static_pv_factor")],
        [w("crit.static_load"), w(f"rule.{rule}"), basis("static_load_rule")],
        [w("crit.rise"), f"{n(rise, 1)} %" if rise else w("crit.rise.none"), basis("static_v_rise_limit_pct")],
        [w("crit.peakloss"), f"{n(val('pv_peak_losses_pct'), 2)} %", basis("pv_peak_losses_pct")],
        [w("crit.yearloss"), f"{n(val('pv_system_losses_pct'), 2)} %", basis("pv_system_losses_pct")],
        [w("crit.wind"), f"{n(val('pv_wind_speed_ms'), 1)} m/s", basis("pv_wind_speed_ms")],
        [w("crit.dcac"), n(val("pv_dc_ac_ratio"), 2), basis("pv_dc_ac_ratio")],
        [w("crit.charger"), f"{n(val('ev_charger_kw'), 1)} kW", basis("ev_charger_kw")],
    ]
    # the lower voltage limit's margin: measured point by point, or the fixed one
    low = (limits or {}).get("v_low_margin") or {}
    if str(low.get("basis", "")).startswith("measured"):
        rows.insert(2, [w("crit.vlow"), w("crit.vlow.measured", lo=n(100 * low["min_pu"], 2), hi=n(100 * low["max_pu"], 2)),
                        basis("voltage_resolution_margin")])
    elif low:
        rows.insert(2, [w("crit.vlow"), w("crit.vlow.fixed", v=n(val("v_margin_pu"), 2)), basis("voltage_resolution_margin")])
    # the DSO's options of a study, each said as it stands (off by default)
    temp = float(val("conductor_temperature_c"))
    rows.append([w("crit.conductor"), f"{n(temp)} °C", basis("conductor_temperature_c")])
    pf = float(val("pv_power_factor"))
    rows.append([w("crit.pvpf"), w("crit.pvpf.none") if pf >= 1.0 else w("crit.pvpf.value", v=n(pf, 2)),
                 basis("pv_power_factor")])
    hours, line_hours = int(val("overload_hours_per_year")), int(val("line_overload_hours_per_year"))
    if hours or line_hours:
        parts = ([w("crit.overload.trafo", h=n(hours), cap=n(val("overload_cap_pct")))] if hours else []) + \
                ([w("crit.overload.line", h=n(line_hours), cap=n(val("line_overload_cap_pct")))] if line_hours else [])
        rows.append([w("crit.overload"), "; ".join(parts), basis("overload_hours_per_year" if hours
                                                                 else "line_overload_hours_per_year")])
    else:
        rows.append([w("crit.overload"), w("crit.overload.none"), basis("overload_hours_per_year")])
    if str(val("static_consumption_rule")) == "velander":
        rows.append([w("crit.consrule"), w("crit.consrule.velander", k1=f"{float(val('static_velander_k1')):g}",
                                           k2=f"{float(val('static_velander_k2')):g}"), basis("static_consumption_rule")])
    else:
        rows.append([w("crit.consrule"), w("crit.consrule.peak"), basis("static_consumption_rule")])
    rows.append([w("crit.evco"), f"× {n(val('static_ev_coincidence'), 2)}", basis("static_ev_coincidence")])
    return T([w("t.criterion"), w("t.value"), w("t.basis")], rows, widths=[0.31, 0.2, 0.49], small=True)


def _decisions(doc: dict, w, n) -> list:
    """The comparison with the DSO's recent decisions (data/requests/decisions.json, api/decisions.py):
    the counts, and every request where the DSO and the hourly study disagree. Nothing without one."""
    rows = doc.get("rows") or []
    if not rows:
        return []
    c = doc.get("counts") or {}
    out = [H(w("h.decisions")),
           P(w("dec.summary", n=n(doc.get("assessed")), dso=n(doc.get("dso_yes")), st=n(doc.get("static_yes")),
               h=n(doc.get("hourly_yes")), date=str(doc.get("compared_at", ""))[:10])),
           T([w("dec.agreement"), w("t.count")],
             [[w(f"dec.agree.{k}"), n(c.get(k, 0))] for k in ("dso_no_hourly_yes", "dso_yes_hourly_no", "both_yes", "both_no")],
             widths=[0.85, 0.15], align=["l", "r"], small=True)]
    differ = [r for r in rows if r.get("agreement") in ("dso_no_hourly_yes", "dso_yes_hourly_no")]
    if differ:
        out.append(T([w("dec.case"), w("dec.house"), w("dec.asked"), w("dec.dso"), w("dec.hourly")],
                     [[r.get("reference") or str(r.get("line")), r.get("address") or r.get("customer_id") or str(r.get("cid")),
                       _asked(r.get("request") or {}, w, n), w(f"dec.decision.{r.get('decision')}"),
                       w("dec.fits") if (r.get("app") or {}).get("hourly") else
                       w("dec.held", h=n((r.get("app") or {}).get("held_hours")))] for r in differ],
                     widths=[0.16, 0.26, 0.26, 0.14, 0.18], align=["l", "l", "l", "l", "l"], small=True))
    out.append(P(w("dec.note"), "note"))
    return out


def _asked(r: dict, w, n) -> str:
    parts = []
    if r.get("pv_kwp"):
        parts.append(w("dec.ask.pv", kwp=n(r["pv_kwp"], 1)))
    if r.get("ev_kw"):
        parts.append(w("dec.ask.ev", kw=n(r["ev_kw"], 1)))
    if r.get("hp"):
        parts.append(w("dec.ask.hp"))
    if r.get("fuse_a"):
        parts.append(w("dec.ask.fuse", a=n(r["fuse_a"])))
    return ", ".join(parts)


def _tornado(tornado: dict, w) -> dict:
    """The sensitivity as the chart draws it: per input, the range of each study over its levels."""
    groups: dict[str, list[dict]] = {}
    for c in tornado["cases"]:
        groups.setdefault(c["key"], []).append(c)
    rows = []
    for key, cases in groups.items():
        label = w(f"tor.{key}") if f"tor.{key}" in _keys() else cases[0].get("label", key)
        rows.append({"label": label,
                     "static": [min(c["static_kw"] for c in cases), max(c["static_kw"] for c in cases)],
                     "hourly": [min(c["timeseries_kw"] for c in cases), max(c["timeseries_kw"] for c in cases)],
                     "levels": [c["level"].replace("(no load)", w("tor.noLoad")).replace("(the year's)", w("tor.theYears"))
                                .replace("h/yr, up to", w("tor.hoursUpTo")) for c in cases]})
    return {"rows": rows, "base": {"static": tornado["base"]["static_kw"], "hourly": tornado["base"]["timeseries_kw"]},
            "labels": {"static": w("bars.static"), "hourly": w("bars.hourly")}}


def _keys() -> set[str]:
    from .words import W

    return set(W)


def _plan(base: Path, hourly: dict, rep: dict) -> dict | None:
    """The network as the plan draws it: each section's route and highest loading, each house's
    place and the study that connects it, the substation. None without coordinates or results."""
    grid = base / "grid"
    if not hourly or not rep or not (grid / "lines.parquet").is_file():
        return None
    import pandas as pd

    lines = pd.read_parquet(grid / "lines.parquet")
    cust = pd.read_parquet(grid / "customers.parquet")
    buses = pd.read_parquet(grid / "buses.parquet")
    loading = dict(zip((rep.get("sections") or {}).get("line") or [], (rep.get("sections") or {}).get("max_loading_pct") or []))
    xy = {int(r.bus): (float(r.lon), float(r.lat)) for r in buses.itertuples()
          if pd.notna(r.lon) and pd.notna(r.lat)}
    segs = []
    for r in lines.itertuples():
        coords = None
        raw = getattr(r, "coords", None)
        if isinstance(raw, str):                     # the tables keep a section's route as JSON
            try:
                raw = json.loads(raw) if raw.strip() else None
            except ValueError:
                raw = None
        if raw is not None and len(raw) >= 2:
            coords = [[float(p[0]), float(p[1])] for p in raw]
        elif int(r.from_bus) in xy and int(r.to_bus) in xy:
            coords = [list(xy[int(r.from_bus)]), list(xy[int(r.to_bus)])]
        if coords:
            segs.append({"coords": coords, "loading": float(loading.get(int(r.line), 0.0)),
                         "main": str(getattr(r, "kind", "main")) == "main"})
    static, hourly_c = set(hourly.get("static_cids") or []), set(hourly.get("hourly_cids") or [])
    houses = [{"lon": float(r.lon), "lat": float(r.lat),
               "status": "static" if int(r.cid) in static else "hourly" if int(r.cid) in hourly_c else "none"}
              for r in cust.itertuples() if pd.notna(r.lon) and pd.notna(r.lat)]
    if not segs or not houses:
        return None
    sub = buses[buses["kind"].isin(["lv_busbar", "substation"])]
    at = sub.iloc[0] if len(sub) else None
    return {"lines": segs, "houses": houses,
            "substation": [float(at.lon), float(at.lat)] if at is not None and pd.notna(at.lon) else None}


# ------------------------------------------------------------------------------ a study's run

def study_run(study, run: str, lang: str = "sv") -> Report:
    """The report of a study's run (phase 2 of the report, section 5.9 of the review of 8-12-2026):
    each station's published figures, the limit that binds, its validation, the method, and who
    signed the run with its seal and how to verify it. One model, drawn as PDF and as DOCX."""
    import hashlib

    import pandas as pd

    from .. import __version__
    from ..language import NOT_REVIEWED_SV
    from ..study.config import METHOD_VERSION

    folder = study.runs / run
    stations = folder / "stations.parquet"
    if not stations.is_file():
        from ..study import StudyError

        raise StudyError("not_collected", quarter=run, path=str(study.root))
    rows = pd.read_parquet(stations).to_dict("records")
    signoff = _read(folder / "signoff.json")
    manifest = _read(folder / "publication" / "manifest.json")

    def w(key: str, **values) -> str:
        return words(lang, key, **values)

    def n(x, d: int = 0) -> str:
        return number(x, d, lang)

    digest = hashlib.sha256(stations.read_bytes() + json.dumps(signoff, sort_keys=True).encode()).hexdigest()
    name = study.config.dso.name or study.id
    when = str(signoff.get("signed_at") or manifest.get("created_at") or "")
    epoch = None
    if when:
        try:
            epoch = int(datetime.fromisoformat(when.replace("Z", "+00:00")).timestamp())
        except ValueError:
            epoch = None
    status = w("run.status.signed") if signoff else w("doc.draft")
    published = {"draft": "run.pub.draft", "signed": "run.pub.signed", "published": "run.pub.published"}.get(
        str(manifest.get("status")), "run.pub.none")
    blocks: list = [H(w("run.h.stations"), 1),
                    P(w("run.summary", n=n(len(rows)), c=n(sum(int(r.get("customers") or 0) for r in rows)))),
                    T([w("run.t.station"), w("run.t.customers"), w("run.t.generation"), w("run.t.consumption"),
                       w("run.t.limit"), w("run.t.validation")],
                      [[str(r.get("name") or r["station_id"]), n(r.get("customers")), n(r.get("published_generation_kw")),
                        n(r.get("published_consumption_kw")), code(lang, "limit", r.get("generation_limit")),
                        code(lang, "val", r.get("validation_status"))] for r in rows],
                      widths=[0.26, 0.11, 0.16, 0.16, 0.16, 0.15], align=["l", "r", "r", "r", "l", "l"], small=True),
                    H(w("run.h.method"), 1),
                    P(w("run.method", v=study.config.dso.method_version, code=METHOD_VERSION,
                        p=n(study.config.method.percentile), lo=n(study.config.mv.band_low_pu, 2),
                        hi=n(study.config.mv.band_high_pu, 2))),
                    H(w("run.h.signature"), 1)]
    if signoff:
        seal = signoff.get("seal") or {}
        blocks += [P(w("run.signed", by=signoff.get("by", "–"), at=str(signoff.get("signed_at", ""))[:19].replace("T", " "),
                       seal=seal.get("id") or "–", seq=str(seal.get("seq", "–")))),
                   P(w("run.verify", digest=str(seal.get("digest") or seal.get("hash") or "–")[:16]), "note")]
    else:
        blocks += [P(w("run.unsigned")), S([w("sign.prepared"), w("sign.checked"), w("sign.approved")], w("sign.line"))]
    blocks.append(P(w(published)))
    if lang == "sv":
        blocks.append(P(NOT_REVIEWED_SV, "note"))
    return Report(lang=lang, name=name, number=f"KAP-{run}-{digest[:8].upper()}", kicker=w("run.kicker"),
                  kind=w("run.kind", run=run), subtitle=w("run.subtitle", n=n(len(rows)), study=study.id),
                  status=status, computed=when[:19].replace("T", " ") or "–", computed_epoch=epoch,
                  method=study.config.dso.method_version, version=__version__, fingerprint=digest,
                  footer=w("run.footer", version=__version__, method=study.config.dso.method_version),
                  note=NOT_REVIEWED_SV if lang == "sv" else "", blocks=blocks,
                  note_short=w("doc.notReviewed.short") if lang == "sv" else "",
                  heading=w("run.title", run=run, name=name), brand=_brand())


# ------------------------------------------------------------------------------ a request's record

def request_record(rec: dict, lang: str = "sv") -> Report:
    """The record of one assessed request (phase 2 of the report): what was asked, the house, each
    study's verdict, the hours a limit would be exceeded in over the weather record, the
    verification, and the seal where the assessment was sealed. From the saved assessment
    (api/records.py); nothing is computed here."""
    from .. import __version__
    from ..language import NOT_REVIEWED_SV
    from ..engine.rules import held_hours

    res = rec.get("result") or {}
    req = res.get("request") or rec.get("request") or {}
    cust = res.get("customer") or {}

    def w(key: str, **values) -> str:
        return words(lang, key, **values)

    def n(x, d: int = 0) -> str:
        return number(x, d, lang)

    def yes(v) -> str:
        return w("rec.yes") if v else w("rec.no")

    when = str(rec.get("created") or rec.get("finished") or "")
    epoch = None
    try:
        epoch = int(float(when)) if when.replace(".", "", 1).isdigit() else int(
            datetime.fromisoformat(when.replace("Z", "+00:00")).timestamp())
    except ValueError:
        epoch = None
    stamp = datetime.fromtimestamp(epoch, tz=timezone.utc).strftime("%Y-%m-%d %H:%M") if epoch else "–"
    asked = []
    if req.get("pv_kwp"):
        asked.append(w("dec.ask.pv", kwp=n(req["pv_kwp"], 1)))
    if req.get("ev_kw"):
        asked.append(w("dec.ask.ev", kw=n(req["ev_kw"], 1)))
    if req.get("hp"):
        asked.append(w("dec.ask.hp"))
    if req.get("bat_kwh"):
        asked.append(w("rec.ask.bat", kwh=n(req["bat_kwh"], 1)))
    if req.get("fuse_a"):
        asked.append(w("dec.ask.fuse", a=n(req["fuse_a"])))
    static = res.get("static") or {}
    per_year = res.get("per_year") or []
    held = held_hours(per_year)

    def situation_words(name: str) -> str:
        """A baseline's name in words, as the screen gives it; "existing_mv098" is "existing" at one end of
        the MV band (engine/request.band_name). A name there is no word for is an en dash, never the code."""
        return code(lang, "base", re.sub(r"_mv\d{3}$", "", name)) if name else "–"

    situation = str(res.get("baseline") or req.get("baseline") or "")
    if situation == "queue":
        queued = res.get("queue") or {}
        situation_text = w("rec.base.queue", base=situation_words(str(queued.get("baseline") or "")),
                           n=n(queued.get("approved") or 0))
    else:
        situation_text = situation_words(situation)
    rows = [[w("rec.static"), ", ".join(f"{w('rec.part.' + k)}: {yes(p.get('approved'))}" for k, p in static.items()) or "–"],
            [w("rec.hourly"), w("rec.hourly.fits", n=n(len(per_year))) if held == 0 else w("rec.hourly.over", h=n(held), n=n(len(per_year)))]]
    if "fuse" in res:
        rows.append([w("rec.fuse"), yes((res.get("fuse") or {}).get("ok", True))])
    if res.get("phases") is not None:
        rows.append([w("rec.phases"), yes((res.get("phases") or {}).get("ok", True))])
    blocks: list = [H(w("rec.h.request"), 1),
                    T([w("t.measure"), w("t.value")],
                      [[w("rec.house"), str(cust.get("address") or cust.get("cid", "–"))],
                       [w("rec.asked"), ", ".join(asked) or "–"],
                       [w("rec.situation"), situation_text],
                       [w("rec.fuseNow"), f"{n(cust.get('fuse_a'))} A"],
                       [w("rec.feeder"), n((cust.get("feeder") or 0) + 1) if cust.get("feeder") is not None else "–"],
                       [w("rec.distance"), f"{n(cust.get('dist_m'))} m"]], widths=[0.35, 0.65], small=True),
                    H(w("rec.h.verdicts"), 1),
                    T([w("rec.study"), w("rec.verdict")], rows, widths=[0.35, 0.65])]
    if per_year:
        blocks += [H(w("rec.h.years")),
                   T([w("rec.year"), w("rec.pvHours"), w("rec.evHours"), w("rec.hpHours")],
                     [[str(e["year"]), n(e.get("hours_limited", 0)), n(e.get("ev_hours_limited", 0)),
                       n(e.get("hp_hours_limited", 0))] for e in per_year],
                     align=["l", "r", "r", "r"], small=True)]
    ver = res.get("verification") or {}
    if ver:
        blocks.append(P(w("rec.verified", years=", ".join(str(y) for y in ver.get("years_verified", [])) or "–",
                          checked=n(ver.get("hours_checked", 0)))))
    seal = rec.get("seal") or {}
    if seal:
        blocks += [H(w("rec.h.seal")),
                   P(w("rec.seal", seq=str(seal.get("seq", "–")), digest=str(seal.get("digest", "–"))[:16])),
                   P(w("rec.seal.verify"), "note")]
    else:
        blocks.append(P(w("rec.unsealed"), "note"))
    if lang == "sv":
        blocks.append(P(NOT_REVIEWED_SV, "note"))
    jid = str(rec.get("id", ""))[:12]
    return Report(lang=lang, name=str(cust.get("address") or w("rec.house")), number=f"KAP-REQ-{jid.upper()}",
                  kicker=w("rec.kicker"), kind=w("rec.kind"), subtitle=w("rec.subtitle", asked=", ".join(asked) or "–"),
                  status=w("rec.status.sealed") if seal else w("doc.draft"), computed=stamp, computed_epoch=epoch,
                  method="", version=__version__, fingerprint=str(seal.get("digest", "")),
                  footer=f"Kapacitet+ {__version__} · {jid}", note=NOT_REVIEWED_SV if lang == "sv" else "", blocks=blocks,
                  note_short=w("doc.notReviewed.short") if lang == "sv" else "",
                  heading=w("rec.title", house=str(cust.get("address") or cust.get("cid", "–"))), brand=_brand())



def point_hours_csv(rec: dict) -> str | None:
    """Every hour a kept connection study is held back (report/point.py), for api/newpoint."""
    from .point import point_hours_csv as hours

    return hours(rec)
