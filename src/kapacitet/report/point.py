"""A connection study's report: a new connection point, what it takes firm in every hour, and what a
connection with conditions above that would be held back, as a developer and its lender read it.

Built from a kept study alone (api/newpoint.make_record: the request, the answer of
engine/newpoint.assess with its engine/curtailment.summarise blocks, and the context it was computed
against), so the same study gives the same report on any later day. Nothing is computed here but
sums and words; a figure that the study does not hold leaves its line out, never a gap with a number.
"""

from __future__ import annotations

import csv
import io
import re
from datetime import datetime, timedelta, timezone

from .model import Break, F, H, K, KeyFigure, P, Report, S, T, _brand, number
from .words import code, t as words

MONTHS = {"sv": ["jan", "feb", "mar", "apr", "maj", "jun", "jul", "aug", "sep", "okt", "nov", "dec"],
          "en": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]}
DEPTH = ("d1", "d2", "d3", "d4", "stop")
EVENTS = ("e1", "e2", "e3", "e4", "e5", "e6")


def _epoch(created: str | None) -> int | None:
    try:
        return int(datetime.fromisoformat(str(created).replace("Z", "+00:00")).timestamp())
    except (TypeError, ValueError):
        return None


def study_hour(year: int, hour: int) -> str:
    """An hour of a study's year on its clock (UTC+1 all year, no summer time) as text."""
    return (datetime(int(year), 1, 1) + timedelta(hours=int(hour))).strftime("%Y-%m-%d %H:00")


def _sides(res: dict) -> list[dict]:
    """Each side the point was asked for: what was asked, what fits firm, the static study, and the
    connection with conditions where it is above the firm size."""
    out = []
    prod = res.get("production")
    if prod:
        out.append({"side": "export", "asked": float(prod.get("asked_kw") or 0.0), "firm": float(prod.get("room_kw") or 0.0),
                    "static": prod.get("static_kw"), "cond": prod.get("conditional"), "part": prod,
                    "mv": prod.get("mv_pu")})
    cons = res.get("consumption") or {}
    if float(cons.get("asked_kw") or 0.0) > 0.0:
        out.append({"side": "import", "asked": float(cons["asked_kw"]), "firm": float(cons.get("room_with_household_kw") or 0.0),
                    "static": cons.get("static_with_household_kw"), "cond": cons.get("conditional"), "part": cons,
                    "mv": cons.get("mv_pu")})
    return out


def point_study(rec: dict, lang: str = "en") -> Report:
    """The report of a kept connection study (api/newpoint.make_record), in `lang` ("sv" or "en")."""
    from .. import __version__
    from ..language import NOT_REVIEWED_SV

    res = rec.get("result") or {}
    ctx = rec.get("context") or {}
    req = rec.get("request") or {}
    proj, place, lim = ctx.get("project") or {}, ctx.get("place") or {}, ctx.get("limits") or {}
    pt = res.get("point") or req
    seal = rec.get("seal") or {}

    def w(key: str, **values) -> str:
        return words(lang, key, **values)

    def n(x, d: int = 0) -> str:
        return number(x, d, lang)

    sides = _sides(res)
    sizes = [s["asked"] for s in sides] + [float(pt.get("pv_kw_ac") or 0.0), float(pt.get("load_kw") or 0.0)]
    big = max(sizes + [0.0]) >= 1000.0 or bool(proj.get("medium_voltage"))
    unit = "MW" if big else "kW"
    scale = 0.001 if big else 1.0

    def pw(kw, d: int | None = None) -> str:
        """A power in the report's unit: MW for a connection of megawatts, kW below."""
        if kw is None:
            return "–"
        return n(float(kw) * scale, (2 if big else 1) if d is None else d)

    def pwu(kw, d: int | None = None) -> str:
        return f"{pw(kw, d)} {unit}"

    def va(kva) -> str:
        """An apparent power (a rating) in kVA, or MVA for a connection of megawatts."""
        return f"{pw(kva)} {'MVA' if big else 'kVA'}" if kva is not None else "–"

    def en(kwh) -> str:
        """An energy in kWh or MWh, by its size."""
        if kwh is None:
            return "–"
        v = float(kwh)
        if abs(v) >= 10_000:
            return f"{n(v / 1000.0, 0 if abs(v) >= 100_000 else 1)} MWh"
        return f"{n(v)} kWh"

    def en_in(values) -> "callable":
        """An energy formatter with one unit for a whole table, chosen by its largest value."""
        top = max((abs(float(v)) for v in values if v is not None), default=0.0)
        if top >= 10_000:
            d = 0 if top >= 100_000 else 1
            return lambda kwh: "–" if kwh is None else f"{n(float(kwh) / 1000.0, d)} MWh"
        return lambda kwh: "–" if kwh is None else f"{n(kwh)} kWh"

    def side_name(s: dict) -> str:
        if s["side"] == "export":
            return w("np.side.battery" if pt.get("export_profile") == "flat" else "np.side.solar")
        return w("np.side.load")

    def limit_words(c: dict) -> str:
        """A limit a study met (curtailment's cause row, with newpoint.limit_label's words)."""
        kind = c.get("kind") or (c.get("key") or ["", ""])[1]
        side = (c.get("key") or ["export"])[0]
        if kind == "trafo":
            return w("np.cause.trafo", name=c.get("name") or "–", kva=va(c.get("rating_kva")),
                     pct=n(c.get("limit_pct")))
        if kind == "line":
            if c.get("new"):
                return w("np.cause.service", type=c.get("std_type") or "–", pct=n(c.get("limit_pct")))
            if c.get("fuse_a"):
                return w("np.cause.fuse", name=c.get("name") or "–", a=n(c.get("fuse_a")))
            return w("np.cause.line", name=c.get("name") or "–", type=c.get("std_type") or "–", m=n(c.get("length_m")),
                     pct=n(c.get("limit_pct")))
        if kind == "bus":
            where = w("np.cause.atPoint") if c.get("new") else c.get("name") or "–"
            return w("np.cause.over_v" if side == "export" else "np.cause.under_v", v=n(c.get("limit_pu"), 3), where=where)
        if kind == "nonconverged":
            return w("np.cause.nonconverged")
        return w("np.cause.unknown")

    def binding_words(b: dict | None) -> str:
        if not b or not b.get("reason_code"):
            return w("np.binding.none")
        code_ = b["reason_code"]
        pu = code_ in ("over_v", "under_v")
        val = b.get("reason_value")
        what = w(f"np.lim.{code_}", v=n(val, 3 if pu else 0) if val is not None else "–") if f"np.lim.{code_}" in _keys() \
            else w("np.binding.none")
        return w("np.binding", what=what, when=study_hour(b["year"], b["hour"]) if "hour" in b and "year" in b else "–")

    # who is held back first (engine/sharing.py), where the study was made with other connections beside it
    share = rec.get("sharing") or {}
    sres = share.get("result") or {}
    me = str(share.get("studied") or "")
    shared = {k: v for k, v in (sres.get("sides") or {}).items() if me in (v.get("range") or {})}
    # a side nobody is held back on under any rule is said in a line, and page 1 says nothing of it
    busy = {k for k, v in shared.items() if any(b[r]["hours"]["max"] > 0 for b in v["range"].values()
                                                for r in ("first", "equal", "last"))}
    mlabel = {m["key"]: str(m["label"]) for m in sres.get("members") or []}
    if me in mlabel:
        mlabel[me] = w("np.sh.this")
    mplace = {o["key"]: str((o.get("place") or {}).get("name") or "") for o in share.get("others") or []}
    share_sec = 4 + sum(1 for s in sides if s["cond"])

    def others_words(keys) -> str:
        return w("np.ask.and").join(w("np.sh.other", label=mlabel.get(k, k), place=mplace[k]) if mplace.get(k)
                                    else mlabel.get(k, k) for k in keys if k != me)

    # ---------------------------------------------------------------- the frame
    jid = str(rec.get("id", ""))[:12]
    num = f"KAP-NP-{jid.upper()}"
    created = str(rec.get("created") or "")
    computed = created[:19].replace("T", " ") + (" UTC" if created else "")
    what = [w("np.ask.solar" if pt.get("export_profile") != "flat" else "np.ask.battery", kw=pwu(pt.get("pv_kw_ac")))
            ] if float(pt.get("pv_kw_ac") or 0.0) > 0 else []
    if float(pt.get("load_kw") or 0.0) > 0:
        what.append(w("np.ask.load", kw=pwu(pt.get("load_kw"))))
    if float(pt.get("annual_kwh") or 0.0) > 0:
        what.append(w("np.ask.household", kwh=n(pt.get("annual_kwh"))))
    asked_text = w("np.ask.and").join(what) if what else w("np.ask.nothing")
    place_name = str(place.get("name") or pt.get("at_bus") or "–")
    years = (ctx.get("weather") or {}).get("years") or []
    situation = str(res.get("situation") or ctx.get("situation") or "")
    sit_words = code(lang, "base", re.sub(r"_mv\d{3}$", "", situation)) if situation else "–"
    synthetic = bool(proj.get("synthetic"))
    kind = proj.get("kind") or ("synthetic" if synthetic else "imported")
    out = Report(
        lang=lang, name=w("np.name", what=asked_text, place=place_name), number=num, kicker=w("np.kicker"),
        kind=w("np.kind"),
        subtitle=w("np.subtitle", project=proj.get("name") or "–", situation=sit_words, n=len(years)),
        status=w("rec.status.sealed") if seal else w("doc.draft"), computed=computed, computed_epoch=_epoch(created),
        method=str(ctx.get("method") or ""), version=str(rec.get("version") or __version__),
        fingerprint=str(seal.get("digest") or ctx.get("fingerprint") or ""),
        footer=w("np.footer", number=num, place=place_name, version=str(rec.get("version") or __version__)),
        note=" ".join(x for x in ((w("doc.synthetic") if kind == "reference" else w("np.synthetic")) if synthetic else "",
                                   NOT_REVIEWED_SV if lang == "sv" else "") if x),
        note_short=" · ".join(x for x in (w("doc.synthetic.short") if synthetic else "",
                                          w("doc.notReviewed.short") if lang == "sv" else "") if x),
        heading=w("np.title", place=place_name), brand=_brand())
    b = out.blocks

    # ---------------------------------------------------------------- 1 summary
    b.append(H(w("np.h.summary"), 1))
    for s in sides:
        c = s["cond"]
        b.append(H(side_name(s), 3))
        figs = [KeyFigure(w("np.k.firm"), pw(s["firm"]), unit,
                          w("np.k.firm.note", asked=pwu(s["asked"]), static=pwu(s["static"])), "good")]
        if c:
            figs += [KeyFigure(w("np.k.median"), n(c["share_pct"]["median"], 1), "%",
                               w("np.k.median.note", e=en(c["kwh"]["median"]), h=n(c["hours"]["median"])), "warning"),
                     KeyFigure(w("np.k.p90"), n(c["share_pct"]["p90"], 1), "%",
                               w("np.k.p90.note", worst=n(c["share_pct"]["max"], 1), n=len(c["years"])), "warning")]
            pr = c.get("prices") or {}
            if pr and s["side"] == "export" and not c.get("flat") and (pr.get("central") or {}).get("value_sek") is not None:
                figs.append(KeyFigure(w("np.k.value"), n(pr["central"]["value_sek"] / 1000.0), w("np.unit.ksekyr"),
                                      w("np.k.value.note", years=_span(pr.get("central_years") or [])), "accent"))
            else:
                figs.append(KeyFigure(w("np.k.hours"), n(c["hours"]["median"]), "h",
                                      w("np.k.hours.note", lo=n(c["hours"]["min"]), hi=n(c["hours"]["max"]),
                                        ev=n(c["events"]["median"]), long=n(c["longest_h"]["max"])), "accent"))
        else:
            figs.append(KeyFigure(w("np.k.fits"), pw(s["asked"]), unit, w("np.k.fits.note", n=len(years)), "good"))
        b.append(K(figs))
        if c:
            top = (c.get("causes") or [{}])[0]
            b.append(P(w("np.ans.cond", asked=pwu(s["asked"]), firm=pwu(s["firm"]), n=len(c["years"]),
                         h=n(c["hours"]["median"]), share=n(c["share_pct"]["median"], 1), e=en(c["kwh"]["median"]),
                         p90=n(c["share_pct"]["p90"], 1), cause=limit_words(top) if top else "–")))
            loss = {r["loss_pct"]: r for r in (c.get("sizes") or {}).get("for_loss") or []}
            if 1.0 in loss and 5.0 in loss:
                b.append(P(w("np.ans.size.beyond" if loss[5.0].get("beyond") else "np.ans.size",
                             one=_size_words(loss[1.0], pwu, w), five=pwu(loss[5.0]["median_kw"]),
                             p90=pwu(loss[1.0]["p90_kw"]))))
            if s["side"] in busy:
                rng = shared[s["side"]]["range"][me]
                b.append(P(w("np.ans.shared", others=others_words(shared[s["side"]]["members"]),
                             equal=n(rng["equal"]["share_pct"]["median"], 1), last=n(rng["last"]["share_pct"]["median"], 1),
                             k=share_sec)))
        else:
            b.append(P(w("np.ans.fits", asked=pwu(s["asked"]), firm=pwu(s["firm"]), n=len(years))))
        if s["static"]:
            gain = 100.0 * (s["firm"] / s["static"] - 1.0)
            b.append(P(w("np.ans.static" if gain >= 0.5 else ("np.ans.static.less" if gain <= -0.5 else "np.ans.static.same"),
                         static=pwu(s["static"]), more=n(abs(gain))), "note"))
    if not sides:
        b.append(P(w("np.ans.none")))

    # the checks: every hour of the record, and nothing over a limit with the conditions applied
    ver_rows, passed = [], []
    for s in sides:
        c = s["cond"]
        if not c:
            continue
        checks = [r.get("checks") or {} for r in c["years"]]
        after = sum(int(x.get("violations_after", 0)) for x in checks)
        base = sum(int(x.get("baseline_limited_hours", 0)) for x in checks)
        ver_rows.append([w("np.ver.checked", side=side_name(s)),
                         w("np.ver.checked.value", n=n(sum(int(x.get("hours_checked", 0)) for x in checks)),
                           y=len(checks)), w("np.ver.every"), w("ver.pass")])
        passed.append(True)
        ver_rows.append([w("np.ver.after", side=side_name(s)), f"{n(after)} h", "0 h",
                         w("ver.pass") if after == 0 else w("ver.fail")])
        passed.append(after == 0)
        ver_rows.append([w("np.ver.searched", side=side_name(s)),
                         w("np.ver.searched.value", n=n(sum(int(x.get("hours_searched", 0)) for x in checks)),
                           freed=n(sum(int(x.get("hours_freed", 0)) for x in checks)), k=c.get("refine_halvings", 10)),
                         w("np.ver.searched.limit"), w("ver.pass")])
        passed.append(True)
        if base:
            b.append(P(w("np.ver.baseline", h=n(base), side=side_name(s)), "warn"))
    if ver_rows:
        b.append(H(w("np.h.verification")))
        b.append(T([w("ver.check"), w("ver.result"), w("ver.limit"), w("ver.verdict")], ver_rows,
                   widths=[0.38, 0.3, 0.18, 0.14], align=["l", "r", "r", "r"], verdict=3, passed=passed))
    b.append(H(w("np.h.identity")))
    b.append(T([w("t.item"), w("t.value"), w("t.item"), w("t.value")], [
        [w("np.id.number"), num, w("np.id.project"), str(proj.get("name") or "–")],
        [w("id.computed"), computed or "–", w("np.id.situation"), sit_words],
        [w("id.years"), _span(years) + (f" ({len(years)})" if years else ""), w("id.software"),
         f"Kapacitet+ {rec.get('version') or __version__}"],
        [w("id.fingerprint"), (str(ctx.get("fingerprint") or "")[:16] + "…") if ctx.get("fingerprint") else "–",
         w("id.status"), out.status],
    ], widths=[0.2, 0.3, 0.2, 0.3]))
    b.append(H(w("np.h.reading")))
    b.append(P(w("np.reading")))
    b.append(H(w("h.approval")))
    b.append(S([w("sign.prepared"), w("sign.checked"), w("sign.approved")], w("sign.line")))

    # ---------------------------------------------------------------- 2 the connection and the grid
    b.append(Break())
    b.append(H(w("np.h.connection"), 1))
    cons = res.get("consumption") or {}
    feeder = place.get("feeder")
    rows = [[w("np.c.place"), f"{place_name} ({w('np.kind.' + str(place.get('kind') or 'bus')) if 'np.kind.' + str(place.get('kind') or 'bus') in _keys() else place.get('kind') or '–'})"],
            [w("np.c.feeder"), n(int(feeder) + 1) if feeder is not None and int(feeder) >= 0 else "–"],
            [w("np.c.distance"), f"{n(place.get('dist_m'))} m"],
            [w("np.c.voltage"), f"{n(place.get('vn_kv'), 1 if (place.get('vn_kv') or 0) < 1 else 0)} kV"],
            [w("np.c.service"), f"{res.get('service_type') or pt.get('service_type') or '–'}, {n(pt.get('service_m'))} m"],
            [w("np.c.fuse"), w("np.c.fuse.value", a=n(pt.get("fuse_a")), kva=va(cons.get("fuse_kva")))],
            [w("np.c.export"), (w("np.c.export.flat", kw=pwu(pt.get("pv_kw_ac"))) if pt.get("export_profile") == "flat" else
                               w("np.c.export.solar", kw=pwu(pt.get("pv_kw_ac")), az=n(pt.get("azimuth")), tilt=n(pt.get("tilt")),
                                 dcac=n(lim.get("pv_dc_ac_ratio"), 2)))
             if float(pt.get("pv_kw_ac") or 0.0) > 0 else w("np.none")],
            [w("np.c.load"), pwu(pt.get("load_kw")) if float(pt.get("load_kw") or 0.0) > 0 else w("np.none")],
            [w("np.c.household"), w("np.c.household.value", kwh=n(pt.get("annual_kwh"))) if float(pt.get("annual_kwh") or 0) > 0
             else w("np.none")],
            [w("np.c.situation"), sit_words],
            [w("np.c.band"), " · ".join(f"{n(e, 2)} pu" for e in (res.get("mv_band_pu") or ctx.get("mv_band_pu") or []))]]
    b.append(H(w("np.h.asked")))
    b.append(T([w("t.item"), w("t.value")], rows, widths=[0.34, 0.66]))

    route = ctx.get("route") or []
    tr = ctx.get("transformer") or {}
    if route:
        limiting = {}
        for s in sides:
            for c in (s["cond"] or {}).get("causes") or []:
                key = c.get("key") or []
                if len(key) == 3 and key[1] == "line":
                    limiting[int(key[2])] = limiting.get(int(key[2]), 0.0) + float(c.get("hours_per_year") or 0.0)
                if len(key) == 3 and key[1] == "trafo":
                    limiting["trafo"] = limiting.get("trafo", 0.0) + float(c.get("hours_per_year") or 0.0)
        path = list(reversed(route))          # from the substation outwards
        nodes = [w("np.route.substation")] + [r["to"] if not r.get("new") else w("np.route.point") for r in path]
        sections = [{"label": f"{r['std_type'] or '–'}", "sub": f"{n(r['length_m'])} m · {va(r['rating_kw'])}",
                     "new": bool(r.get("new")), "limits": int(r.get("line", -1)) in limiting} for r in path]
        b.append(H(w("np.h.route")))
        b.append(F("route", {"nodes": nodes, "sections": sections,
                             "trafo": w("np.route.trafo", name=tr.get("name") or "–", kva=va(tr.get("rating_kva")))},
                   w("np.route.caption"), 26.0))
        trows = [[w("np.route.trafo.row"), tr.get("name") or "–", "–", va(tr.get("rating_kva")), f"{n(tr.get('limit_pct'))} %",
                  _hours(limiting.get("trafo"), n)]]
        for r in path:
            trows.append([w("np.route.new") if r.get("new") else f"{r['from']} – {r['to']}", r.get("std_type") or "–",
                          n(r.get("length_m")), va(r.get("rating_kw")),
                          (w("np.route.fuse", a=n(r["fuse_a"])) if r.get("fuse_a") else f"{n(r.get('limit_pct'))} %"),
                          _hours(limiting.get(int(r.get("line", -1))), n)])
        b.append(T([w("np.route.section"), w("np.route.type"), w("np.route.length"), w("np.route.rating"),
                    w("np.route.limit"), w("np.route.limits")], trows, widths=[0.27, 0.24, 0.1, 0.13, 0.12, 0.14],
                   align=["l", "l", "r", "r", "r", "r"], small=True))
        b.append(P(w("np.route.note"), "note"))

    b.append(H(w("np.h.grid")))
    b.append(T([w("t.item"), w("t.value")], [
        [w("np.g.project"), str(proj.get("name") or "–")],
        [w("np.g.site"), str(proj.get("site") or "–")],
        [w("np.g.customers"), n(proj.get("customers"))],
        [w("np.g.trafo"), f"{proj.get('trafo_type') or '–'} ({n(proj.get('vn_hv_kv'))}/{n(proj.get('vn_lv_kv'), 1 if (proj.get('vn_lv_kv') or 0) < 1 else 0)} kV)"],
        [w("np.g.data"), w({"synthetic": "np.g.synthetic", "reference": "np.g.reference"}.get(kind, "np.g.imported"))],
        [w("np.g.weather"), w("np.g.weather.value", span=_span(years), n=len(years), lat=n((ctx.get("weather") or {}).get("lat"), 3),
                                 lon=n((ctx.get("weather") or {}).get("lon"), 3))],
        [w("np.g.prices"), w("np.g.prices.value", zone=(ctx.get("prices") or {}).get("zone") or "–",
                               span=_span((ctx.get("prices") or {}).get("years") or []),
                               central=_span((ctx.get("prices") or {}).get("central_years") or []))
         if (ctx.get("prices") or {}).get("years") else w("np.g.prices.none")],
    ], widths=[0.34, 0.66]))

    # ---------------------------------------------------------------- 3 what fits in every hour
    b.append(H(w("np.h.firm"), 1))
    by_end = res.get("by_end") or {}
    ends = sorted(by_end, key=float)
    frows = []
    if any("production" in by_end[e] for e in ends):
        frows.append([w("np.f.prodHourly")] + [pwu((by_end[e].get("production") or {}).get("room_kw")) if "production" in by_end[e]
                                               else "–" for e in ends])
        frows.append([w("np.f.prodStatic")] + [pwu((by_end[e].get("production") or {}).get("static_kw")) if "production" in by_end[e]
                                               else "–" for e in ends])
    for key, label in (("room_kw", "np.f.consAlone"), ("room_with_household_kw", "np.f.consWith"),
                       ("static_kw", "np.f.consStatic"), ("static_with_household_kw", "np.f.consStaticWith")):
        if key.endswith("household_kw") and not float(pt.get("annual_kwh") or 0.0) > 0:
            continue
        frows.append([w(label)] + [pwu((by_end[e].get("consumption") or {}).get(key)) if "consumption" in by_end[e] else "–"
                                   for e in ends])
    b.append(T([w("t.measure")] + [w("np.f.at", v=n(float(e), 2)) for e in ends], frows,
               widths=[0.5] + [0.5 / max(len(ends), 1)] * len(ends), align=["l"] + ["r"] * len(ends)))
    for s in sides:
        b.append(P(w("np.f.binding", side=side_name(s), firm=pwu(s["firm"]), mv=n(s["mv"], 2) if s["mv"] is not None else "–",
                     what=binding_words(s["part"].get("binding")))))
    already = sum((cons.get("baseline_hours") or {}).values()) if cons else 0
    if already:
        b.append(P(w("np.f.already.import", h=n(already), n=len(years)), "warn"))
    prod = res.get("production") or {}
    already = sum((prod.get("baseline_hours") or {}).values()) if prod else 0
    if already:
        b.append(P(w("np.f.already.export", h=n(already), n=len(years)), "warn"))
    if cons and not cons.get("household_fits", True):
        b.append(P(w("np.f.household"), "warn"))
    b.append(P(w("np.f.note"), "note"))

    # ---------------------------------------------------------------- 4 each connection with conditions
    sec = 4
    for s in sides:
        c = s["cond"]
        if not c:
            continue
        b.append(H(w("np.h.cond", k=sec, side=side_name(s)), 1))
        sec += 1
        b.append(P(w("np.c.lead", asked=pwu(s["asked"]), firm=pwu(s["firm"]), cap=pwu(c.get("cap_kw")), k=c.get("refine_halvings", 10)),
                   "lead"))
        # by weather year
        rows_y = c["years"]
        b.append(H(w("np.h.years")))
        b.append(F("yearbars", {"rows": [{"label": str(r["year"]), "value": float(r["share_pct"])} for r in rows_y],
                                "median": c["share_pct"]["median"], "p90": c["share_pct"]["p90"], "unit": "%",
                                "labels": {"median": w("np.fig.median", v=n(c["share_pct"]["median"], 1)),
                                           "p90": w("np.fig.p90", v=n(c["share_pct"]["p90"], 1))}},
                   w("np.fig.years.caption", flat=w("np.fig.flat") if s["side"] == "export" and c.get("flat") else ""), 40.0))
        ey = en_in([r["kwh"] for r in rows_y])
        b.append(T([w("np.y.year"), w("np.y.hours"), w("np.y.energy"), w("np.y.share"), w("np.y.stop"), w("np.y.events"),
                    w("np.y.longest"), w("np.y.days")],
                   [[str(r["year"]), n(r["hours"]), ey(r["kwh"]), n(r["share_pct"], 2), n(r.get("stop_hours")),
                     n(r.get("events")), n(r.get("longest_h")), n(r.get("days"))] for r in rows_y]
                   + [[w("np.y.median"), n(c["hours"]["median"]), ey(c["kwh"]["median"]), n(c["share_pct"]["median"], 2),
                       n(c["stop_hours"]["median"]), n(c["events"]["median"]), n(c["longest_h"]["median"]), n(c["days"]["median"])],
                      [w("np.y.p90"), n(c["hours"]["p90"]), ey(c["kwh"]["p90"]), n(c["share_pct"]["p90"], 2),
                       n(c["stop_hours"]["p90"]), n(c["events"]["p90"]), n(c["longest_h"]["p90"]), n(c["days"]["p90"])]],
                   widths=[0.12, 0.11, 0.15, 0.12, 0.12, 0.12, 0.13, 0.13], align=["l"] + ["r"] * 7, small=True))
        b.append(P(w("np.y.note", wanted=en(c["wanted_kwh"]["median"]), p90=n(c["share_pct"]["p90"], 1), n=len(rows_y)), "note"))
        # when
        b.append(H(w("np.h.when")))
        b.append(F("monthhour", {"grid": c["month_hour_pct"], "months": MONTHS[lang]}, w("np.fig.when.caption"), 52.0))
        months = c.get("months") or []
        em = en_in([m["kwh"] for m in months])
        b.append(T([w("np.m.month"), w("np.m.hours"), w("np.m.energy"), w("np.m.max")],
                   [[MONTHS[lang][i], n(m["hours"], 1), em(m["kwh"]), n(m["max_hours"])] for i, m in enumerate(months)],
                   widths=[0.25, 0.25, 0.25, 0.25], align=["l", "r", "r", "r"], small=True))
        # how deep and how long
        b.append(H(w("np.h.depth")))
        b.append(T([w("np.d.depth"), w("np.d.hours")],
                   [[w(f"np.d.{k}"), n(v, 1)] for k, v in zip(DEPTH, c.get("depth") or [])],
                   widths=[0.7, 0.3], align=["l", "r"], small=True))
        b.append(T([w("np.e.length"), w("np.e.count")],
                   [[w(f"np.e.{k}"), n(v, 1)] for k, v in zip(EVENTS, c.get("events_by_length") or [])],
                   widths=[0.7, 0.3], align=["l", "r"], small=True))
        b.append(P(w("np.d.note", ev=n(c["events"]["median"]), long=n(c["longest_h"]["median"]), longmax=n(c["longest_h"]["max"]),
                     days=n(c["days"]["median"]), stop=n(c["stop_hours"]["median"])), "note"))
        # what limits it
        causes = c.get("causes") or []
        if causes:
            b.append(H(w("np.h.causes")))
            b.append(T([w("np.cause.limit"), w("np.cause.hours"), w("np.cause.share")],
                       [[limit_words(x), n(x.get("hours_per_year"), 1), f"{n(x.get('share_pct'), 1)} %"] for x in causes],
                       widths=[0.66, 0.17, 0.17], align=["l", "r", "r"]))
            b.append(P(w("np.cause.note"), "note"))
        # the size
        sz = c.get("sizes") or {}
        if sz.get("curve"):
            b.append(H(w("np.h.sizes")))
            b.append(F("sizecurve", {"curve": sz["curve"], "firm": s["firm"], "asked": s["asked"], "scale": scale,
                                     "x": w("np.fig.size.x", unit=unit), "y": w("np.fig.size.y"),
                                     "labels": {"firm": w("np.fig.firm"), "asked": w("np.fig.asked"),
                                                "median_pct": w("np.fig.median.short"), "p90_pct": w("np.fig.p90.short")}},
                       w("np.fig.size.caption"), 48.0))
            es = en_in([r["kwh"]["median"] for r in sz.get("rows") or []])
            b.append(T([w("np.s.size", unit=unit), w("np.s.hours"), w("np.s.energy"), w("np.s.share"), w("np.s.p90")],
                       [[pw(r["kw"]) + (" *" if abs(r["kw"] - s["asked"]) < 0.01 else ""), n(r["hours"]["median"]),
                         es(r["kwh"]["median"]), n(r["share_pct"]["median"], 2), n(r["share_pct"]["p90"], 2)]
                        for r in sz.get("rows") or []],
                       widths=[0.2, 0.18, 0.22, 0.2, 0.2], align=["r"] * 5, small=True))
            b.append(T([w("np.s.loss"), w("np.s.median"), w("np.s.worst")],
                       [[w("np.s.atMost", v=n(r["loss_pct"], 1)), _size_words(r, pwu, w), pwu(r["p90_kw"])]
                        for r in sz.get("for_loss") or []],
                       widths=[0.3, 0.35, 0.35], align=["l", "r", "r"], small=True))
            b.append(P(w("np.s.note", cap=pwu(c.get("cap_kw"))), "note"))
        # a margin kept by the grid company
        margins = c.get("margins") or []
        if len(margins) > 1:
            b.append(H(w("np.h.margin")))
            b.append(T([w("np.mg.margin"), w("np.mg.share"), w("np.mg.p90"), w("np.mg.hours")],
                       [[f"{n(m['margin_pct'])} %", n(m["share_pct"]["median"], 2), n(m["share_pct"]["p90"], 2),
                         n(m["hours"]["median"])] for m in margins],
                       widths=[0.25, 0.25, 0.25, 0.25], align=["r"] * 4, small=True))
            b.append(P(w("np.mg.note"), "note"))
        # prices
        pr = c.get("prices") or {}
        if pr:
            b.append(H(w("np.h.prices")))
            cen = pr.get("central") or {}
            span = _span(pr.get("central_years") or [])
            if s["side"] == "export" and not c.get("flat"):
                rng = (pr.get("range") or {}).get("value_sek")
                b.append(P(w("np.p.solar", v=n((cen.get("value_sek") or 0) / 1000.0), years=span,
                             lo=n(rng[0] / 1000.0) if rng else "–", hi=n(rng[1] / 1000.0) if rng else "–",
                             held=n(cen.get("price_held"), 2), all=n(cen.get("price_wanted"), 2),
                             share=n(100.0 * (cen.get("value_sek") or 0.0) / cen["wanted_value_sek"], 1)
                             if cen.get("wanted_value_sek") else "–")))
            else:
                b.append(P(w("np.p.trade." + s["side"], share=n(cen.get("trade_share_pct"), 1), k=pr.get("trade_hours", 6),
                             years=span, held=n(cen.get("price_held"), 2), all=n(cen.get("price_wanted"), 2))))
            solar = s["side"] == "export" and not c.get("flat")
            held_of = {y["year"]: y["kwh"] for y in rows_y}
            ep = en_in(held_of.values())
            head = [w("np.p.year"), w("np.p.held"), w("np.p.value"), w("np.p.priceHeld"), w("np.p.priceAll")]
            prow = [[str(r["year"]), ep(held_of.get(r["year"])), n(r["value_sek"] / 1000.0, 1), n(r.get("price_held"), 2),
                     n(r.get("price_wanted"), 2)] for r in pr.get("years") or []]
            if not solar:
                head.append(w("np.p.trade"))
                for row, r in zip(prow, pr.get("years") or []):
                    row.append(f"{n(r.get('trade_share_pct'), 0)} %" if r.get("trade_share_pct") is not None else "–")
            b.append(T(head, prow, widths=[0.14, 0.2, 0.2, 0.23, 0.23] if solar else [0.12, 0.18, 0.17, 0.17, 0.17, 0.19],
                       align=["l"] + ["r"] * (len(head) - 1), small=True))
            b.append(P(w("np.p.note." + ("solar" if s["side"] == "export" and not c.get("flat") else "trade"),
                         zone=(ctx.get("prices") or {}).get("zone") or "–", k=pr.get("trade_hours", 6)), "note"))
        # the other end of the band
        if s["side"] == "export":
            for e, end in by_end.items():
                other = (end.get("production") or {}).get("conditional")
                if other and s["mv"] is not None and abs(float(e) - float(s["mv"])) > 1e-9:
                    b.append(P(w("np.c.otherEnd", v=n(float(e), 2), share=n(other["share_pct"]["median"], 2),
                                 h=n(other["hours"]["median"]), main=n(float(s["mv"]), 2)), "note"))

    # ---------------------------------------------------------------- who is held back first
    if shared:
        b.append(H(w("np.h.sharing", k=sec), 1))
        sec += 1
        b.append(P(w("np.sh.lead", others=others_words(mlabel)), "lead"))
        rules = ("first", "equal", "last")
        for side, sd in shared.items():
            keys = [me] + [k for k in sd["members"] if k != me]
            rng = sd["range"]
            if not any(rng[k][r]["hours"]["median"] > 0 or rng[k][r]["hours"]["max"] > 0 for k in keys for r in rules):
                b.append(P(w("np.sh.none", side=w("np.sh.side." + side))))
                continue
            b.append(H(w("np.sh.side", side=w("np.sh.side." + side), mv=n(sd.get("mv_pu"), 2))))
            b.append(F("rulebars", {"groups": [{"label": mlabel.get(k, k), "rows": [
                {"label": w("np.sh.rule." + r), "value": float(rng[k][r]["share_pct"]["median"]),
                 "text": f"{n(rng[k][r]['share_pct']['median'], 1)} %"} for r in rules]} for k in keys], "unit": "%"},
                w("np.sh.fig.caption"), 15.0 + 14.0 * len(keys)))
            ee = en_in([rng[k][r]["kwh"]["median"] for k in keys for r in rules])
            b.append(T([w("np.sh.t.connection"), w("np.sh.t.rule"), w("np.sh.t.firm"), w("np.sh.t.hours"), w("np.sh.t.energy"),
                        w("np.sh.t.share"), w("np.sh.t.p90")],
                       [[mlabel.get(k, k) if r == "first" else "",
                         w("np.sh.rule." + r), pwu(rng[k][r]["firm_kw"]), n(rng[k][r]["hours"]["median"]),
                         ee(rng[k][r]["kwh"]["median"]), f"{n(rng[k][r]['share_pct']['median'], 1)} %",
                         f"{n(rng[k][r]['share_pct']['p90'], 1)} %"] for k in keys for r in rules],
                       widths=[0.23, 0.13, 0.14, 0.11, 0.15, 0.11, 0.13], align=["l", "l"] + ["r"] * 5, small=True))
            mine = rng[me]
            b.append(P(w("np.sh.range", first=n(mine["first"]["share_pct"]["median"], 1),
                         equal=n(mine["equal"]["share_pct"]["median"], 1), last=n(mine["last"]["share_pct"]["median"], 1),
                         ffirst=pwu(mine["first"]["firm_kw"]), fequal=pwu(mine["equal"]["firm_kw"]),
                         flast=pwu(mine["last"]["firm_kw"]))))
            quiet = {k for o in sd.get("orders") or [] for k, blk in o["members"].items() if blk.get("smaller_may_not")}
            for k in keys:
                if k in quiet:
                    b.append(P(w("np.sh.smaller", label=mlabel.get(k, k)), "note"))
            # together, and each rule's outcome checked as a whole
            outcomes = [(w("np.sh.order", order=w("np.sh.then").join(mlabel.get(k, k) for k in o["order"])), o)
                        for o in sd.get("orders") or []] + [(w("np.sh.rule.equal"), sd["equal"])]
            et = en_in([o["total"]["kwh"]["median"] for _, o in outcomes])
            b.append(H(w("np.sh.h.together"), 3))
            b.append(T([w("np.sh.tot.rule"), w("np.sh.tot.energy"), w("np.sh.tot.share")],
                       [[name, et(o["total"]["kwh"]["median"]), f"{n(o['total']['share_pct']['median'], 1)} %"]
                        for name, o in outcomes], widths=[0.56, 0.24, 0.2], align=["l", "r", "r"], small=True))
            totals = [float(o["total"]["kwh"]["median"]) for _, o in outcomes]
            if max(totals) <= 1.02 * min(totals) + 1.0:
                b.append(P(w("np.sh.total.same"), "note"))
            else:
                b.append(P(w("np.sh.total.differs", lo=en(min(totals)), hi=en(max(totals))), "note"))
            checked = [o.get("verified") or {} for _, o in outcomes]
            b.append(T([w("ver.check"), w("ver.result"), w("ver.limit"), w("ver.verdict")],
                       [[w("np.sh.ver", rule=name), w("np.sh.ver.value", bad=n(v.get("violations")), n=n(v.get("hours_checked"))),
                         "0 h", w("ver.pass") if v.get("violations") == 0 else w("ver.fail")]
                        for (name, _), v in zip(outcomes, checked)],
                       widths=[0.56, 0.22, 0.1, 0.12], align=["l", "r", "r", "r"], verdict=3,
                       passed=[v.get("violations") == 0 for v in checked], small=True))
        b.append(P(w("np.sh.note.order"), "note"))
        b.append(P(w("np.sh.note.equal", unit=unit), "note"))
        b.append(P(w("np.sh.note.firm"), "note"))
        b.append(P(w("np.sh.note.full"), "note"))

    # ---------------------------------------------------------------- assumptions and limits
    b.append(H(w("np.h.assumptions", k=sec), 1))
    for i in range(1, 8):
        b.append(P("– " + w(f"np.a.{i}")))
    b.append(H(w("np.h.criteria")))
    band = lim.get("mv_voltage_band_pu") or []
    crit = [[w("crit.vband"), f"{n(lim.get('v_min_pu'), 2)}–{n(lim.get('v_max_pu'), 2)} pu"],
            [w("crit.vmargin"), f"{n(lim.get('v_margin_pu'), 3)} pu"],
            [w("crit.vlow"), str(lim.get("voltage_resolution_margin") or "–")],
            [w("np.cr.thermal"), f"{n(lim.get('thermal_limit_pct'))} %"],
            [w("crit.mvband"), "–".join(n(v, 2) for v in band) + " pu" if band else "–"],
            [w("crit.conductor"), f"{n(lim.get('conductor_temperature_c'))} °C"],
            [w("np.cr.loadpf"), n(lim.get("load_power_factor"), 2)],
            [w("crit.pvpf"), w("crit.pvpf.none") if float(lim.get("pv_power_factor") or 1.0) >= 1.0
             else w("crit.pvpf.value", v=n(lim.get("pv_power_factor"), 2))],
            [w("crit.dcac"), n(lim.get("pv_dc_ac_ratio"), 2)],
            [w("crit.peakloss"), f"{n(lim.get('pv_peak_losses_pct'), 2)} %"],
            [w("crit.yearloss"), f"{n(lim.get('pv_system_losses_pct'), 2)} %"]]
    b.append(T([w("t.criterion"), w("t.value")], crit, widths=[0.6, 0.4], small=True))
    b.append(P(w("np.cr.note"), "note"))

    # ---------------------------------------------------------------- method and traceability
    b.append(H(w("np.h.method", k=sec + 1), 1))
    for i in range(1, 6):
        b.append(P(w(f"np.m.{i}")))
    if shared:
        b.append(P(w("np.m.share")))
    b.append(H(w("h.origin")))
    b.append(T([w("o.datum"), w("o.source"), w("o.kind")], [
        [w("np.o.grid"), w({"synthetic": "np.o.grid.synthetic", "reference": "np.g.reference"}.get(kind, "np.o.grid.real")),
         w("o.synthetic") if synthetic else w("o.real")],
        [w("o.weather"), w("o.weather.source", first=min(years), last=max(years)) if years else "–", w("o.real")],
        [w("np.o.load"), w("np.o.load.source"), w("o.synthetic") if synthetic else w("o.model")],
        [w("np.o.point"), w("np.o.point.flat") if pt.get("export_profile") == "flat" else w("np.o.point.solar"), w("o.model")],
        [w("np.o.prices"), w("np.o.prices.source", zone=(ctx.get("prices") or {}).get("zone") or "–"), w("o.real")],
    ], widths=[0.26, 0.58, 0.16]))
    b.append(H(w("h.trace")))
    trace = [[w("np.id.number"), num], [w("np.t.record"), jid or "–"], [w("id.computed"), computed or "–"],
             [w("id.method"), str(ctx.get("method") or "–")], ["Kapacitet+", str(rec.get("version") or __version__)],
             [w("tr.fingerprint"), str(ctx.get("fingerprint") or "–")]]
    if seal:
        trace.append([w("np.t.seal"), w("np.t.seal.value", seq=str(seal.get("seq", "–")), digest=str(seal.get("digest", ""))[:16])])
    trace.append([w("np.t.hours"), f"/api/v1/newpoint/{jid}/hours.csv"])
    b.append(T([w("t.item"), w("t.value")], trace, widths=[0.3, 0.7]))
    b.append(P(w("np.t.note") if seal else w("np.t.unsealed"), "note"))
    if lang == "sv":
        b.append(P(NOT_REVIEWED_SV, "note"))
    return out


def _size_words(r: dict, pwu, w) -> str:
    """The largest size that loses no more than a share of its energy in the median year; at the
    largest size tried, "or more"."""
    return w("np.s.orMore", kw=pwu(r["median_kw"])) if r.get("beyond") else pwu(r["median_kw"])


def _span(years) -> str:
    ys = sorted(int(y) for y in years)
    if not ys:
        return "–"
    return str(ys[0]) if len(ys) == 1 else f"{ys[0]}–{ys[-1]}"


def _hours(v, n) -> str:
    return f"{n(v, 1)} h" if v else "–"


def _keys() -> set[str]:
    from .words import W

    return set(W)


def point_hours_csv(rec: dict) -> str | None:
    """Every hour a kept study's connection with conditions is held back, as a spreadsheet reads it;
    None where nothing is held back."""
    res = rec.get("result") or {}
    sides = [(s["side"], s["cond"]) for s in _sides(res) if s["cond"] and s["cond"].get("series")]
    if not sides:
        return None
    buf = io.StringIO()
    out = csv.writer(buf, lineterminator="\n")
    out.writerow(["side", "weather_year", "hour_of_year", "time_utc+1", "use_kw", "room_kw", "held_kw", "limit"])
    for side, cond in sides:
        names = {int(c["index"]): _limit_code(c) for c in cond.get("causes") or [] if "index" in c}
        for yr in cond["series"]:
            for h, use, room, cause in zip(yr["hour"], yr["use_kw"], yr["room_kw"], yr["cause"]):
                out.writerow([side, yr["year"], h, study_hour(yr["year"], h), f"{use:.3f}", f"{room:.3f}",
                              f"{max(use - room, 0.0):.3f}", names.get(int(cause), "")])
    return buf.getvalue()


def _limit_code(c: dict) -> str:
    """A limit in the hourly file, in words a spreadsheet keeps in one cell."""
    kind = c.get("kind") or ""
    if kind == "trafo":
        return f"transformer {c.get('name', '')}".strip()
    if kind == "line":
        return "new service cable" if c.get("new") else f"cable {c.get('name', '')}".strip()
    if kind == "bus":
        side = (c.get("key") or ["export"])[0]
        return f"{'overvoltage' if side == 'export' else 'undervoltage'} at {'the new point' if c.get('new') else c.get('name', '')}"
    return kind
