"""The DSO's recent decisions on connection requests, set against what the hourly study would have
said (V3 of the review of 8-12-2026; what task 2.5 of the technical review left open).

A DSO judges a new tool by its own cases. It exports the requests it decided lately, one row each:

    customer_id   the customer as in its network export (or `cid`, the project's own house number)
    pv_kwp        solar panels, kWp (0 or blank: none)       pv_kw_ac   the inverter, kW (blank: the usual)
    ev_kw         a charger, kW (0 or blank: none)           heat_pump  1 for a new heat pump
    fuse_a        the main fuse asked for, A (blank: the house's own)
    decision      approved, refused or conditions (approved with conditions); in Swedish beviljad,
                  avslag or villkor
    decided_on    when (optional)                            reference  its case number (optional)

and each request is assessed as the application assesses one today (engine/request.check over the
MV band, against the situation a request meets), then classified by the DSO's own rule without
envelopes (engine/rules.verdict): firm by the static study, firm by the hourly study alone, or to a
person, with the reasons. The comparison that matters is where the two disagree: requests the DSO
refused that every hour of the record carries (capacity its method leaves), and requests it approved
that break a limit in some hour of the record (a risk its method does not see).

The file is checked before anything is assessed, and a row that cannot be read is said with its line
and left out; nothing is assessed twice for the same row.
"""

from __future__ import annotations

import io
import logging
from collections.abc import Callable
from dataclasses import dataclass

import pandas as pd

log = logging.getLogger(__name__)

MAX_ROWS = 500
DECISIONS = {"approved": "approved", "beviljad": "approved", "godkänd": "approved", "godkand": "approved",
             "refused": "refused", "avslag": "refused", "avslagen": "refused", "nekad": "refused",
             "conditions": "conditions", "villkor": "conditions", "approved with conditions": "conditions"}
COLUMNS = ("customer_id", "cid", "pv_kwp", "pv_kw_ac", "ev_kw", "heat_pump", "fuse_a", "decision", "decided_on",
           "reference")


class DecisionsError(ValueError):
    def __init__(self, code: str, **params):
        self.code, self.params = f"decisions_{code}", params
        super().__init__(MESSAGES[code].format(**params))


MESSAGES = {
    "empty": "the file has no rows",
    "too_many": "the file has {n} rows: at most {max} are compared at once",
    "columns": "the file needs a customer (customer_id or cid) and a decision column; it has {cols}",
    "no_rows": "no row of the file could be read: {detail}",
}


@dataclass
class Decided:
    line: int
    cid: int
    request: dict
    decision: str
    decided_on: str = ""
    reference: str = ""
    customer_id: str = ""


def _num(v, default: float = 0.0) -> float:
    if v is None or (isinstance(v, float) and pd.isna(v)) or str(v).strip() == "":
        return default
    return float(str(v).replace(",", ".").strip())


def read(text: str, customers: pd.DataFrame) -> tuple[list[Decided], list[dict]]:
    """The rows of a decisions file that can be assessed, and the problems of those that cannot
    ({line, code, detail}). Comma or semicolon separated, decimal point or comma (validate.read_table)."""
    from ..importer.validate import decode, read_text

    try:
        table = read_text(decode(text)[0] if isinstance(text, bytes) else text, {"customer_id": str, "reference": str})
    except Exception as exc:  # noqa: BLE001 - whatever is wrong with the file is said as the file's problem
        raise DecisionsError("no_rows", detail=str(exc)[:200]) from exc
    table.columns = [str(c).strip().lower() for c in table.columns]
    if not len(table):
        raise DecisionsError("empty")
    if len(table) > MAX_ROWS:
        raise DecisionsError("too_many", n=len(table), max=MAX_ROWS)
    if "decision" not in table.columns or not ({"customer_id", "cid"} & set(table.columns)):
        raise DecisionsError("columns", cols=", ".join(table.columns))
    by_id = {str(v): i for i, v in enumerate(customers["osm_id"].astype(str))} if "osm_id" in customers.columns else {}
    C = len(customers)
    rows: list[Decided] = []
    problems: list[dict] = []
    for i, r in enumerate(table.to_dict("records")):
        line = i + 2                    # the header is line 1
        try:
            if "cid" in r and str(r.get("cid", "")).strip() not in ("", "nan"):
                cid = int(_num(r["cid"], -1))
                cust_id = str(r.get("customer_id", "") or "")
            else:
                cust_id = str(r.get("customer_id", "")).strip()
                if cust_id not in by_id:
                    problems.append({"line": line, "code": "customer", "detail": cust_id})
                    continue
                cid = by_id[cust_id]
            if not 0 <= cid < C:
                problems.append({"line": line, "code": "customer", "detail": str(cid)})
                continue
            decision = DECISIONS.get(str(r.get("decision", "")).strip().lower())
            if decision is None:
                problems.append({"line": line, "code": "decision", "detail": str(r.get("decision", ""))})
                continue
            req = {"pv_kwp": _num(r.get("pv_kwp")), "pv_kw_ac": _num(r.get("pv_kw_ac")), "ev_kw": _num(r.get("ev_kw")),
                   "hp": bool(_num(r.get("heat_pump"))), "fuse_a": _num(r.get("fuse_a"))}
            if not (req["pv_kwp"] > 0 or req["ev_kw"] > 0 or req["hp"] or req["fuse_a"] > 0):
                problems.append({"line": line, "code": "nothing_asked", "detail": ""})
                continue
            if req["pv_kwp"] > 40 or req["ev_kw"] > 22 or req["pv_kw_ac"] > 40 or req["fuse_a"] > 250 or min(req["pv_kwp"], req["ev_kw"]) < 0:
                problems.append({"line": line, "code": "size", "detail": ""})
                continue
            rows.append(Decided(line=line, cid=cid, request=req, decision=decision, customer_id=cust_id,
                                decided_on=str(r.get("decided_on", "") or "").strip()[:40],
                                reference=str(r.get("reference", "") or "").strip()[:60]))
        except (TypeError, ValueError) as exc:
            problems.append({"line": line, "code": "number", "detail": str(exc)[:120]})
    if not rows:
        raise DecisionsError("no_rows", detail=f"{len(problems)} rows with problems")
    return rows, problems


def classify(result: dict) -> dict:
    """What the application says of one assessed request, by the DSO's rule without envelopes:
    {"outcome": firm | hourly | review, "static": bool, "hourly": bool, "held_hours", "reasons"}."""
    from . import rules

    # without envelopes the rule reads no curtailment threshold: firm by the static study, by the
    # hourly study, or a person
    v = rules.verdict(result, rules.Thresholds(100.0, 100.0, 100.0), envelopes=False)
    static = result.get("static") or {}
    return {"outcome": v["outcome"], "static": v["outcome"] == "firm", "hourly": v["outcome"] in ("firm", "hourly"),
            "held_hours": rules.held_hours(result.get("per_year")),
            "reasons": [r.get("code") for r in v.get("reasons", [])],
            "static_parts": {k: bool(p.get("approved")) for k, p in static.items()}}


def agreement(decision: str, app: dict) -> str:
    """How the DSO's decision and the application's answer meet:
    "both_yes", "both_no", "dso_no_hourly_yes" (capacity the DSO's method leaves), or
    "dso_yes_hourly_no" (a limit some hour of the record breaks). Conditions count as a yes."""
    yes = decision in ("approved", "conditions")
    if yes and app["hourly"]:
        return "both_yes"
    if not yes and not app["hourly"]:
        return "both_no"
    return "dso_no_hourly_yes" if not yes else "dso_yes_hourly_no"


def compare(rows: list[Decided], assess: Callable[[Decided], dict], emit=None, check=None) -> dict:
    """Assess every row with `assess` (one request's answer, as the application gives it) and set it
    against the DSO's decision. `emit("request", {i, n})` follows the work; `check()` may stop it."""
    emit = emit or (lambda *_: None)
    check = check or (lambda: None)
    out_rows = []
    for i, d in enumerate(rows, start=1):
        check()
        try:
            res = assess(d)
        except Exception as exc:  # noqa: BLE001 - one request that cannot be assessed does not stop the rest
            log.warning("decisions: line %d could not be assessed: %s", d.line, exc)
            out_rows.append({"line": d.line, "cid": d.cid, "customer_id": d.customer_id, "request": d.request,
                             "decision": d.decision, "reference": d.reference, "decided_on": d.decided_on,
                             "error": str(exc)[:200]})
            emit("request", {"i": i, "n": len(rows)})
            continue
        app = classify(res)
        out_rows.append({"line": d.line, "cid": d.cid, "customer_id": d.customer_id,
                         "address": (res.get("customer") or {}).get("address", ""), "request": d.request,
                         "decision": d.decision, "reference": d.reference, "decided_on": d.decided_on, "app": app,
                         "agreement": agreement(d.decision, app)})
        emit("request", {"i": i, "n": len(rows)})
    assessed = [r for r in out_rows if "app" in r]
    counts = {k: sum(1 for r in assessed if r["agreement"] == k)
              for k in ("both_yes", "both_no", "dso_no_hourly_yes", "dso_yes_hourly_no")}
    return {"rows": out_rows, "counts": counts, "assessed": len(assessed), "failed": len(out_rows) - len(assessed),
            "static_yes": sum(1 for r in assessed if r["app"]["static"]),
            "hourly_yes": sum(1 for r in assessed if r["app"]["hourly"]),
            "dso_yes": sum(1 for r in assessed if r["decision"] in ("approved", "conditions"))}


def table_bytes(result: dict) -> bytes:
    """The comparison as a CSV for the DSO's own records, in Excel's Swedish dialect (semicolons)."""
    rows = []
    for r in result["rows"]:
        app = r.get("app") or {}
        rows.append({"line": r["line"], "reference": r.get("reference", ""), "customer_id": r.get("customer_id", ""),
                     "cid": r["cid"], "pv_kwp": r["request"]["pv_kwp"], "ev_kw": r["request"]["ev_kw"],
                     "heat_pump": int(r["request"]["hp"]), "fuse_a": r["request"]["fuse_a"], "decision": r["decision"],
                     "static_study": app.get("static"), "hourly_study": app.get("hourly"),
                     "held_hours": app.get("held_hours"), "agreement": r.get("agreement", ""), "error": r.get("error", "")})
    buf = io.StringIO()
    pd.DataFrame(rows).to_csv(buf, sep=";", index=False, decimal=",")
    return buf.getvalue().encode("utf-8-sig")
